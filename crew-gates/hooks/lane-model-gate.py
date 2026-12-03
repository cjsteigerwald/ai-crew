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
                                              unless subagent_type is EXEMPT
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
    assistant record's `message.model` in the transcript tail. "" when unknown.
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
        if b'"assistant"' not in raw:
            continue
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(rec, dict) or rec.get("type") != "assistant" or rec.get("isSidechain"):
            continue
        msg = rec.get("message")
        model = msg.get("model") if isinstance(msg, dict) else None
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

RE_FRONTMATTER_MODEL = re.compile(r"^model:\s*[\"']?([^\"'\s#]+)", re.M)


def agent_definition(lane: str, cwd) -> str:
    """Path of the agent definition file for `lane`, or "" when none is found (built-in
    lanes such as general-purpose / Explore have none). A '<plugin>:<name>' lane is
    looked up in the installed plugin cache, newest file first; an unqualified one in
    the project's .claude/agents, then the user's agents dir, then any plugin."""
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    cache = os.path.join(config_dir, "plugins", "cache")
    plugin, sep, name = lane.rpartition(":")
    if not name or os.sep in name or name.startswith("."):
        return ""
    if sep:
        candidates = glob.glob(os.path.join(glob.escape(cache), "*", glob.escape(plugin),
                                            "*", "agents", glob.escape(name) + ".md"))
    else:
        for base in ((cwd, ".claude", "agents") if isinstance(cwd, str) and cwd else None,
                     (config_dir, "agents")):
            if base:
                path = os.path.join(*base, name + ".md")
                if os.path.isfile(path):
                    return path
        candidates = glob.glob(os.path.join(glob.escape(cache), "*", "*", "*", "agents",
                                            glob.escape(name) + ".md"))
    return max(candidates, key=os.path.getmtime) if candidates else ""


def definition_model(path: str) -> str:
    """The frontmatter `model:` of an agent definition, "" when absent or `inherit`.
    Only the leading `---` ... `---` block counts, never the body."""
    if not path:
        return ""
    with open(path, "r", errors="replace") as fh:
        text = fh.read(64 * 1024)
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return ""
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return ""
    match = RE_FRONTMATTER_MODEL.search("\n".join(lines[1:end]))
    model = match.group(1).strip() if match else ""
    return "" if model.lower() == "inherit" else model


def gate_agent_inherit(lane: str, transcript, cwd) -> None:
    """Fable must be explicit for Agent|Task too. With no `model` param the effective
    model is the agent definition's frontmatter model, else CLAUDE_CODE_SUBAGENT_MODEL,
    else the parent's model. A definition pin or the env var is an explicit choice and
    passes (fresh-verifier-high pins Fable that way). Deny only when the lane would
    inherit a frontier-tier parent; the verifier lane stays exempt."""
    if definition_model(agent_definition(lane, cwd)):
        return
    if os.environ.get("CLAUDE_CODE_SUBAGENT_MODEL", "").strip():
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
    if not model:
        gate_agent_inherit(lane, payload.get("transcript_path"), payload.get("cwd"))
        return 0
    if model == FRONTIER or model.startswith(f"claude-{FRONTIER}"):
        if is_exempt(lane, load_exempt()):
            return 0
        deny(f"lane-model-gate: `{lane or 'general-purpose'}` may not run on the "
             f"session tier (`{model}`). Drop the model parameter (env default = sonnet), "
             f"or use `model: opus` with an `escalate: <reason>` first line.")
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
