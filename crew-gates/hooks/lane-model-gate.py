#!/usr/bin/env python3
"""PreToolUse gate on Agent|Task and T3's child-starting tools: model-tier rules.

Rules for Agent|Task (see the crew-gates README, § Worker lane ladder):
  - model == FRONTIER (alias or full id)  -> deny unless subagent_type is EXEMPT
  - model == "opus"                        -> deny unless the prompt has a line
                                              starting `escalate:` (the reason)
  - model absent                           -> effective model = agent definition's
                                              frontmatter model, else
                                              CLAUDE_CODE_SUBAGENT_MODEL, else the
                                              parent's model; deny only when that is the
                                              parent's FRONTIER (Fable must be explicit),
                                              unless subagent_type is EXEMPT. Built-ins
                                              pinned in Claude Code (statusline-setup,
                                              claude-code-guide) and Explore (capped at
                                              opus on first-party) pass; a `fork` always
                                              runs on the parent's model, `model` or not
  - anything else (haiku/sonnet)           -> allow
Tier ALIASES only; never a dated model id.

Rules for T3's mcp__t3-code__delegate_task, mcp__t3-code__t3_thread_launch and
mcp__t3-code__create_threads ("Fable must be explicit"):
  - the child names a model                -> allow, Fable included: an explicit choice
                                              is visible in the transcript
  - the child names `default` / `best` on  -> deny: an alias that can resolve to the
    the Claude provider                       frontier tier is not an explicit choice
  - no model, another provider named       -> allow: that provider's default runs, not
                                              the parent's model
  - no model, Claude (or no) provider      -> the child runs on the parent's model: deny
                                              when that is FRONTIER, else allow. Parent
                                              model = newest main-session assistant
                                              `message.model` in the transcript; unknown
                                              -> allow (fail open)
Fails open on any internal error.
Off switch: CLAUDE_LANE_MODEL_GATE=off.
"""
import glob
import json
import os
import re
import sys

FRONTIER = "fable"                       # tier alias; full ids look like claude-fable-*
DEFAULT_VERIFIER = "fresh-verifier"      # exempt by name; its frontmatter pins the model
RE_ESCALATE = re.compile(r"^\s*escalate:\s*\S", re.I | re.M)

# T3 Code's child-starting tools.
DELEGATE_TASK = "mcp__t3-code__delegate_task"
THREAD_LAUNCH = "mcp__t3-code__t3_thread_launch"
CREATE_THREADS = "mcp__t3-code__create_threads"
# Aliases that resolve per account on the Claude provider and can land on the frontier
# tier. Other providers use `default` as a real model id, so only Claude is checked.
FLOATING_ALIASES = {"default", "best"}
OTHER_DRIVERS = ("codex", "cursor", "grok", "opencode", "antigravity", "fx", "kiro",
                 "muse", "pi")
# An instance id names another driver only as the whole id or followed by a separator
# or digit (`codex`, `codex-2`), so `pinned-account` is not `pi`.
RE_OTHER_INSTANCE = re.compile(r"^(?:%s)(?:$|[-_.:\d])" % "|".join(OTHER_DRIVERS))
SCAN_CHUNK_BYTES = 1024 * 1024           # parent-model scan reads backward in chunks


def load_exempt():
    """EXEMPT lanes: the verifier lane from the crew config file (see the crew-gates
    README, § Crew config), falling back to DEFAULT_VERIFIER on any failure -- missing
    file, bad JSON, missing/non-string `lanes.verifier`. Never raises."""
    verifier = DEFAULT_VERIFIER
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    path = os.path.join(config_dir, "plugins", "data", "crew", "config.json")
    try:
        with open(path, "r") as fh:
            data = json.load(fh)
        lanes = data.get("lanes")
        if isinstance(lanes, dict):
            value = lanes.get("verifier")
            if isinstance(value, str) and value.strip():
                verifier = value.strip()
    except Exception:
        pass
    return {verifier}


def is_exempt(lane: str, exempt: set) -> bool:
    """A lane running inside a plugin arrives as '<plugin>:<name>'. A plugin-qualified
    exempt entry (contains ':') must match the full lane string exactly. An unqualified
    exempt entry (e.g. the default 'fresh-verifier') matches the lane exactly OR as the
    suffix after a ':' (so 'dev-workflow:fresh-verifier' passes under the default) --
    but never as a substring: 'other:fresh-verifier-x' must NOT match 'fresh-verifier'."""
    for entry in exempt:
        if ":" in entry:
            if lane == entry:
                return True
        elif lane == entry or lane.endswith(f":{entry}"):
            return True
    return False


def deny(reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))


# --- T3 child-starting tools ------------------------------------------------------

def _as_object(value):
    """T3 accepts a target either as an object or as the same object JSON-encoded as a
    string. Returns the object, or None for anything else."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    return value if isinstance(value, dict) else None


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def child_specs(tool: str, ti: dict):
    """(model, provider) for each child the call would start; "" when not given.
    Schemas (read from the loaded T3 tools, 2026-12-03):
      delegate_task  target: {model, providerInstanceId, driverKind, options, ...}
      create_threads threads[]: {target: <same as delegate_task>, prompt, title, ...}
      t3_thread_launch modelSelection: {model (required), provider, instanceId, options}
    An absent target / modelSelection means the child inherits the parent's model."""
    if tool == THREAD_LAUNCH:
        sel = _as_object(ti.get("modelSelection")) or {}
        return [(_text(sel.get("model")),
                 (_text(sel.get("provider")), _text(sel.get("instanceId"))))]
    if tool == CREATE_THREADS:
        threads = ti.get("threads")
        items = threads if isinstance(threads, list) else []
        targets = [(_as_object(t.get("target")) if isinstance(t, dict) else None)
                   for t in items] or [None]
    else:
        targets = [_as_object(ti.get("target"))]
    specs = []
    for target in targets:
        target = target or {}
        specs.append((_text(target.get("model")),
                      (_text(target.get("driverKind")), _text(target.get("providerInstanceId")))))
    return specs


def is_claude_provider(provider) -> bool:
    """`provider` is (driver, instance): driverKind / modelSelection.provider and
    providerInstanceId / modelSelection.instanceId, each "" when absent. Errs toward
    Claude, since a wrong "Claude" only means the parent-model check runs:
      - any field naming claude                      -> Claude
      - a driver named, not claude                   -> other provider
      - only an instance id: other provider only when it names a known non-Claude
        driver (a custom Claude instance id such as `work-account` stays Claude)
      - nothing named                                -> the parent's, i.e. Claude
    T3 driver kinds seen in orchestrator_capabilities, 2026-12-03: claudeAgent, codex,
    cursor, grok, opencode, antigravity, fx, kiro, muse, pi."""
    driver, instance = (f.lower() for f in provider)
    if "claude" in driver or "claude" in instance:
        return True
    if driver:
        return False
    return not RE_OTHER_INSTANCE.match(instance)


def parent_model(transcript) -> str:
    """Model of the session making the call: the newest main-session (non-sidechain)
    record that names it -- an assistant record's `message.model` or an `api-request`
    record's `params.model` (written before the call, so it also covers a session's
    first tool call and a /model switch). "" when unknown.
    ANTHROPIC_MODEL is NOT used: a probe on 2026-12-03 showed a haiku delegate_task
    child with ANTHROPIC_MODEL=claude-opus-5-5."""
    if not isinstance(transcript, str):
        return ""
    # A subagent's own transcript (<proj>/<session>/subagents/agent-*.jsonl) holds only
    # sidechain records; T3 children inherit the THREAD's model, so read the parent
    # session's transcript, <proj>/<session>.jsonl, beside the subagents directory.
    head, sep, _ = transcript.rpartition(os.sep + "subagents" + os.sep)
    if sep:
        transcript = head + ".jsonl"
    if not os.path.isfile(transcript):
        return ""
    for raw in _lines_backward(transcript):
        if b'"assistant"' not in raw and b'"api-request"' not in raw:
            continue
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(rec, dict) or rec.get("isSidechain"):
            continue
        # The assistant record that carries a session's FIRST tool_use is written only
        # after PreToolUse runs (live check, Claude Code 2.1.333), so also read the
        # `api-request` record written before the call: its params.model is the
        # session's model (matched the assistant model in 60 of 60 recent transcripts).
        if rec.get("type") == "assistant":
            msg = rec.get("message")
            model = msg.get("model") if isinstance(msg, dict) else None
        elif rec.get("type") == "api-request":
            params = rec.get("params")
            model = params.get("model") if isinstance(params, dict) else None
        else:
            continue
        if isinstance(model, str) and model.strip() and not model.startswith("<"):
            return model.strip()
    return ""


def _lines_backward(path):
    """Complete lines of `path`, newest first, read backward in chunks so a record of
    any size is seen whole and the whole file can be scanned if needed."""
    with open(path, "rb") as fh:
        pos = fh.seek(0, os.SEEK_END)
        carry = b""
        while pos > 0:
            step = min(SCAN_CHUNK_BYTES, pos)
            pos -= step
            fh.seek(pos)
            parts = (fh.read(step) + carry).split(b"\n")
            carry = parts[0]                 # may be cut; completed by the next chunk
            for line in reversed(parts[1:]):
                if line.strip():
                    yield line
        if carry.strip():
            yield carry


def gate_t3_child(tool: str, ti: dict, transcript) -> None:
    """Fable must be explicit: deny only a child that would reach the frontier tier
    without naming it."""
    short = tool.rsplit("__", 1)[-1]
    inherited = None                     # parent model, read at most once
    specs = child_specs(tool, ti)
    for index, (model, provider) in enumerate(specs):
        where = f"threads[{index}]." if tool == CREATE_THREADS else ""
        if model:
            if is_claude_provider(provider) and model.lower() in FLOATING_ALIASES:
                deny(f"lane-model-gate: `{short}` {where}names `{model}`, an alias that can "
                     f"resolve to the frontier tier. Name the model, e.g. "
                     f"`claude-opus-5-5` (or `claude-fable-5-2` if you mean Fable).")
                return
            continue
        if not is_claude_provider(provider):
            continue                     # that provider's default, not the parent's model
        if inherited is None:
            inherited = parent_model(transcript)
        if FRONTIER in inherited.lower():
            field = "modelSelection.model" if tool == THREAD_LAUNCH else f"{where}target.model"
            deny(f"lane-model-gate: `{short}` names no model, so the child would inherit "
                 f"this session's frontier-tier model (`{inherited}`). Fable must be "
                 f"explicit: set `{field}`, e.g. `claude-opus-5-5`, or `{inherited}` if "
                 f"you mean it.")
            return


# --- Agent|Task with no `model` param ------------------------------------------------

RE_MODEL_KEY = re.compile(r"""^(["']?)model\1[ \t]*:(?=[ \t]|$)(.*)$""")
# Built-in agents with a model pinned inside Claude Code itself (no definition file);
# read from the 2.1.333 binary. general-purpose / Plan are `inherit`; Explore is
# handled by explore_capped().
BUILTIN_PINS = {"statusline-setup": "sonnet", "claude-code-guide": "haiku"}
RE_PLAIN_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/\[\]-]*")
UNPINNED_VALUES = {"inherit", "null", "~"}


def _installed_paths(config_dir: str, plugin: str):
    """installPath of every install of `plugin` (any marketplace, any scope) recorded in
    <config>/plugins/installed_plugins.json (version 2: {"plugins": {"name@mkt":
    [{"scope", "installPath", ...}]}}). None when the file is missing or unreadable."""
    path = os.path.join(config_dir, "plugins", "installed_plugins.json")
    try:
        with open(path, "r") as fh:
            plugins = json.load(fh).get("plugins")
    except Exception:
        return None
    if not isinstance(plugins, dict):
        return None
    paths = []
    for key, entries in plugins.items():
        if not isinstance(key, str) or (plugin and key.split("@", 1)[0] != plugin):
            continue
        for entry in entries if isinstance(entries, list) else []:
            install = entry.get("installPath") if isinstance(entry, dict) else None
            if isinstance(install, str) and install:
                paths.append(install)
    return paths


def agent_definitions(lane: str, cwd):
    """Every definition file that could back `lane`; [] when none (built-in lanes such
    as general-purpose / Explore have none). A project or user agent shadows plugins
    for an unqualified lane. Plugin agents come from the installs recorded in
    installed_plugins.json (all scopes, since which one applies isn't knowable here),
    falling back to every cached version only when that metadata is unreadable."""
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    plugin, sep, name = lane.rpartition(":")
    if not name or "/" in name or os.sep in name or name.startswith("."):
        return []
    if not sep:
        for base in ((cwd, ".claude", "agents") if isinstance(cwd, str) and cwd else None,
                     (config_dir, "agents")):
            if base and os.path.isfile(os.path.join(*base, name + ".md")):
                return [os.path.join(*base, name + ".md")]
    installs = _installed_paths(config_dir, plugin if sep else "")
    if installs is None:
        cache = glob.escape(os.path.join(config_dir, "plugins", "cache"))
        installs = glob.glob(os.path.join(cache, "*", glob.escape(plugin) if sep else "*", "*"))
    files = (os.path.join(i, "agents", name + ".md") for i in installs)
    return sorted({f for f in files if os.path.isfile(f)})


def definition_model(path: str) -> str:
    """The frontmatter `model:` of an agent definition, "" when it pins none. Only the
    leading `---` ... `---` block counts, never the body. Without a YAML parser this
    accepts exactly one top-level `model:` key (quoted or not) whose value is a plain
    or quoted scalar model name; anything else -- block scalars (`>-`, `|`), anchors,
    lists, empty, duplicate keys, inherit/null -- counts as no pin, so the inherit check
    still runs (erring toward a deny the caller fixes by passing `model`)."""
    with open(path, "r", errors="replace") as fh:
        lines = fh.read(64 * 1024).splitlines()
    if not lines or lines[0].strip() != "---":
        return ""
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return ""
    values = [m.group(2) for m in map(RE_MODEL_KEY.match, lines[1:end]) if m]
    if len(values) != 1:
        return ""
    value = re.sub(r"\s+#.*$", "", values[0]).strip()
    if len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0]:
        value = value[1:-1].strip()
    if not RE_PLAIN_MODEL.fullmatch(value) or value.lower() in UNPINNED_VALUES:
        return ""
    return value


THIRD_PARTY_ENV = ("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
                   "CLAUDE_CODE_USE_FOUNDRY")


def explore_capped() -> bool:
    """Claude Code (read in the 2.1.333 binary) caps the built-in Explore agent at opus
    when it would inherit a higher parent, on first-party providers, unless
    CLAUDE_CODE_DISABLE_EXPLORE_INHERIT_CAP is set."""
    if os.environ.get("CLAUDE_CODE_DISABLE_EXPLORE_INHERIT_CAP", "").strip():
        return False
    return not any(os.environ.get(v, "").strip() for v in THIRD_PARTY_ENV)


def gate_fork(transcript) -> None:
    """A `fork` ignores the `model` param and always runs on the parent's model, so a
    fork of a frontier-tier session runs Fable without naming it."""
    inherited = parent_model(transcript)
    if FRONTIER in inherited.lower():
        deny(f"lane-model-gate: a `fork` always runs on this session's model "
             f"(`{inherited}`) and ignores `model`. Fable must be explicit: dispatch a "
             f"named lane with `model: sonnet` (or `model: opus` with an `escalate:` "
             f"line) instead of forking.")


def gate_agent_inherit(lane: str, transcript, cwd) -> None:
    """Fable must be explicit for Agent|Task too. With no `model` param the effective
    model is the agent definition's frontmatter model, else CLAUDE_CODE_SUBAGENT_MODEL,
    else the parent's model. A definition pin or the env var is an explicit choice and
    passes (fresh-verifier-high pins Fable that way). Deny only when the lane would
    inherit a frontier-tier parent; the verifier lane stays exempt."""
    definitions = agent_definitions(lane, cwd)
    if definitions:                      # a custom agent overrides a same-named built-in
        if all(definition_model(p) for p in definitions):
            return
    elif lane in BUILTIN_PINS:
        return
    env_model = os.environ.get("CLAUDE_CODE_SUBAGENT_MODEL", "").strip()
    if env_model and env_model.lower() != "inherit":    # the binary treats inherit as unset
        return
    if lane == "Explore" and explore_capped():
        return
    inherited = parent_model(transcript)
    if FRONTIER not in inherited.lower() or is_exempt(lane, load_exempt()):
        return
    deny(f"lane-model-gate: `{lane or 'general-purpose'}` has no `model` and its "
         f"definition pins none, so it would inherit this session's frontier-tier model "
         f"(`{inherited}`). Fable must be explicit: pass `model: sonnet` (or haiku, or "
         f"`model: opus` with an `escalate:` line).")


def main() -> int:
    if os.environ.get("CLAUDE_LANE_MODEL_GATE", "").lower() == "off":
        return 0
    payload = json.loads(sys.stdin.read() or "{}")
    tool = payload.get("tool_name")
    if tool in (DELEGATE_TASK, THREAD_LAUNCH, CREATE_THREADS):
        ti = payload.get("tool_input")
        gate_t3_child(tool, ti if isinstance(ti, dict) else {}, payload.get("transcript_path"))
        return 0
    if tool not in ("Agent", "Task"):
        return 0
    ti = payload.get("tool_input") or {}
    model = str(ti.get("model") or "").strip().lower()
    lane = str(ti.get("subagent_type") or "").strip()
    if lane == "fork":
        gate_fork(payload.get("transcript_path"))
        return 0
    if not model:
        gate_agent_inherit(lane, payload.get("transcript_path"), payload.get("cwd"))
        return 0
    if model == FRONTIER or model.startswith(f"claude-{FRONTIER}"):
        if is_exempt(lane, load_exempt()):
            return 0
        deny(f"lane-model-gate: `{lane or 'general-purpose'}` may not run on the "
             f"session tier (`{model}`). Pass `model: sonnet` (or haiku), drop it for a "
             f"lane whose definition pins a model, or use `model: opus` with an "
             f"`escalate: <reason>` first line.")
        return 0
    if model == "opus" and not RE_ESCALATE.search(str(ti.get("prompt") or "")):
        deny("lane-model-gate: `model: opus` needs an `escalate: <reason>` line at the "
             "start of the prompt so the escalation is visible in the transcript.")
        return 0
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:               # never block on a broken gate
        sys.stderr.write(f"lane-model-gate: internal error: {exc}\n")
        sys.exit(0)
