#!/usr/bin/env python3
"""Context budget gate: hand off before a session's context outgrows its model's budget.

Context = input_tokens + cache_read_input_tokens + cache_creation_input_tokens +
output_tokens of the newest main-chain (non-sidechain) assistant record that has
`message.usage`, read backward from the tail of `transcript_path`. Records whose model
starts with `<` (`<synthetic>`: harness-written, all-zero usage) are skipped. The model
is that record's `message.model`; BUDGETS maps it to a trigger and a ceiling.

  * UserPromptSubmit: at or past the trigger, inject a short handoff warning.
  * PostToolUse: in the warn band (trigger <= context < ceiling), inject the same warning
    when the context first enters the band or crosses a new WARN_STEP boundary since the
    previous assistant message, so a long autonomous turn hears it without paying for it
    on every call.
  * PreToolUse: at or past the ceiling, deny every tool except the handoff set (see
    handoff_allowed).

Never fires inside a subagent: its hook payload carries the PARENT's transcript_path
(delegation-gate.py, Rule 3), so its own count is not readable there. A non-empty
`agent_id` (set only inside a subagent) or a /subagents/ transcript path exempts the call.
`agent_type` alone does not: a main session started with a settings agent carries it.
A T3 `delegate_task` child is its own session with its own transcript, so it is measured
like any main session.

Off switch: CLAUDE_CONTEXT_BUDGET_GATE=off. A missing or unreadable transcript, or one
with no usage record yet, is a silent no-op. Any other internal error after the payload
parsed prints `context-budget-gate: internal error, gate inactive: ...` and exits 1
(non-blocking: the call proceeds and the user sees it).
"""
import importlib.util
import json
import os
import shlex
import sys

GATE = "context-budget-gate"
OFF_ENV = "CLAUDE_CONTEXT_BUDGET_GATE"
# Extra directories the handoff may write at the ceiling (os.pathsep-separated, `~` ok),
# such as a notes vault's session folder.
WRITE_DIRS_ENV = "CLAUDE_CONTEXT_BUDGET_WRITE_DIRS"

# (model-id substring, trigger, ceiling); the first match wins. Substrings, so gateway
# and Bedrock prefixes still match.
BUDGETS = (
    ("haiku-5", 100_000, 100_000),  # Haiku 5.5 bills 5x above 100K: no overrun band
    ("4-5", 130_000, 130_000),      # the 4.5 models have 200K windows
)
DEFAULT_BUDGET = (200_000, 300_000)  # 1M-window models, and an unknown model
WARN_STEP = 10_000
USAGE_KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens",
              "output_tokens")
SCAN_CHUNK_BYTES = 65536

READ_TOOLS = frozenset(("Read", "Grep", "Glob", "ToolSearch", "TodoWrite",
                        "AskUserQuestion"))
T3_PREFIX = "mcp__t3-code__"
T3_TOOLS = frozenset(("t3_thread_launch", "t3_thread_update", "t3_thread_configure",
                      "t3_thread_organize", "t3_thread_read", "send_to_user",
                      "task_status", "task_cancel"))
WRITE_TOOLS = frozenset(("Write", "Edit", "MultiEdit"))
GIT_SUBCOMMANDS = frozenset(("status", "diff", "log", "add", "commit", "push", "stash"))
SHELL_OPERATOR_CHARS = set("();<>|&")

HANDOFF = ("write the handoff (vault-capture § Session mode, plus resume memory) and "
           "t3_thread_launch the continuation")

_PARSED = False


def budget(model):
    for needle, trigger, ceiling in BUDGETS:
        if needle in model:
            return trigger, ceiling
    return DEFAULT_BUDGET


def _lines_backward(path):
    """Complete lines of `path`, newest first, read backward in chunks."""
    with open(path, "rb") as fh:
        pos = fh.seek(0, os.SEEK_END)
        carry = b""
        while pos > 0:
            step = min(SCAN_CHUNK_BYTES, pos)
            pos -= step
            fh.seek(pos)
            parts = (fh.read(step) + carry).split(b"\n")
            carry = parts[0]
            for line in reversed(parts[1:]):
                if line.strip():
                    yield line
        if carry.strip():
            yield carry


def recent_usage(path, want):
    """[(context, model)] for the newest `want` distinct main-chain assistant messages
    with usage, newest first. A message streamed as several records (one message.id) is
    counted once, from its newest record."""
    out, seen = [], set()
    for raw in _lines_backward(path):
        if b'"usage"' not in raw or b'"assistant"' not in raw:
            continue
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(rec, dict) or rec.get("type") != "assistant" \
                or rec.get("isSidechain"):
            continue
        msg = rec.get("message")
        usage = msg.get("usage") if isinstance(msg, dict) else None
        if not isinstance(usage, dict):
            continue
        model = msg.get("model") if isinstance(msg.get("model"), str) else ""
        if model.startswith("<"):
            continue
        mid = msg.get("id")
        if mid is not None and mid in seen:
            continue
        seen.add(mid)
        ctx = sum(v for v in (usage.get(k) for k in USAGE_KEYS)
                  if isinstance(v, int) and not isinstance(v, bool))
        out.append((ctx, model))
        if len(out) >= want:
            break
    return out


def _load_coordinator_gate():
    """coordinator-gate.py's crew-config reader, so the handoffs dir and its validation
    cannot drift. Its main() is guarded by __name__, so exec is inert."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "coordinator-gate.py")
    spec = importlib.util.spec_from_file_location("coordinator_gate", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _under(path, root):
    root = os.path.normpath(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _memory_file(path):
    """A file in a `memory/` dir of a project under a Claude config dir:
    ~/.claude*/projects/<project>/memory/... or $CLAUDE_CONFIG_DIR/projects/<project>/memory/..."""
    bases = []
    home = os.path.expanduser("~")
    if _under(path, home):
        parts = os.path.relpath(path, home).split(os.sep)
        if parts[0].startswith(".claude"):
            bases.append(os.path.join(home, parts[0]))
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        bases.append(os.path.normpath(os.environ["CLAUDE_CONFIG_DIR"]))
    for base in bases:
        if _under(path, base):
            parts = os.path.relpath(path, base).split(os.sep)
            if len(parts) >= 4 and parts[0] == "projects" and parts[2] == "memory":
                return True
    return False


def _write_roots():
    cg = _load_coordinator_gate()
    roots = [cg.load_layout()["handoffs_dir"]]
    try:
        with open(cg._crew_config_file(), "r") as fh:
            delivery = json.load(fh).get("delivery_dir")
    except Exception:
        delivery = None
    delivery = cg._valid_layout_value(delivery)
    if delivery:
        roots.append(delivery)
    for d in os.environ.get(WRITE_DIRS_ENV, "").split(os.pathsep):
        d = d.strip()
        if d:
            roots.append(cg._expand_tilde(d))
    return [r for r in roots if os.path.isabs(r)]


def _write_allowed(file_path):
    if not isinstance(file_path, str) or not file_path:
        return False
    path = os.path.normpath(os.path.expanduser(file_path))
    if not os.path.isabs(path):
        return False
    return _memory_file(path) or any(_under(path, r) for r in _write_roots())


def _bash_allowed(cmd):
    """`:` alone, or ONE simple git status/diff/log/add/commit/push/stash (optionally
    `git -C <dir> ...`) or `sqlite3 -readonly` command: no operators, redirects,
    substitutions or newlines."""
    if not isinstance(cmd, str):
        return False
    cmd = cmd.strip()
    if cmd == ":":
        return True
    if "\n" in cmd or "\r" in cmd or "`" in cmd or "$(" in cmd:
        return False
    try:
        lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        words = list(lex)
    except ValueError:
        return False
    if any(w and set(w) <= SHELL_OPERATOR_CHARS for w in words):
        return False
    if len(words) >= 2 and words[0] == "sqlite3" and words[1] == "-readonly":
        return True
    if words[:1] != ["git"]:
        return False
    rest = words[1:]
    if len(rest) >= 2 and rest[0] == "-C":
        rest = rest[2:]
    return bool(rest) and rest[0] in GIT_SUBCOMMANDS


def handoff_allowed(tool, tool_input):
    if tool in READ_TOOLS:
        return True
    if isinstance(tool, str) and tool.startswith(T3_PREFIX):
        return tool[len(T3_PREFIX):] in T3_TOOLS
    if tool in WRITE_TOOLS:
        return _write_allowed(tool_input.get("file_path"))
    if tool == "Bash":
        return _bash_allowed(tool_input.get("command"))
    return False


def warning(ctx, model, trigger, ceiling):
    text = (f"{GATE}: context {ctx:,} tokens, at or past the {trigger:,} trigger for "
            f"{model or 'an unknown model'}. Finish the current pass only; start no new "
            f"pass, PR or fix round. Then {HANDOFF}.")
    if ctx >= ceiling:
        text += f" The {ceiling:,} ceiling is reached: only handoff tools run."
    return text


def emit_context(event, text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event,
                                             "additionalContext": text}}))
    sys.exit(0)


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))
    sys.exit(0)


def main():
    if os.environ.get(OFF_ENV, "").lower() == "off":
        sys.exit(0)
    try:
        payload = json.loads(sys.stdin.read())
    except Exception:
        sys.exit(0)
    if not isinstance(payload, dict):
        sys.exit(0)
    global _PARSED
    _PARSED = True

    transcript = payload.get("transcript_path")
    agent_id = payload.get("agent_id")
    if isinstance(agent_id, str) and agent_id:
        sys.exit(0)  # subagent: only the parent's transcript is visible here
    if not isinstance(transcript, str) or not transcript:
        sys.exit(0)
    if "/subagents/" in transcript:
        sys.exit(0)

    event = payload.get("hook_event_name")
    want = 2 if event == "PostToolUse" else 1
    try:
        usages = recent_usage(transcript, want)
    except OSError:
        sys.exit(0)  # missing or unreadable transcript
    if not usages:
        sys.exit(0)
    ctx, model = usages[0]
    trigger, ceiling = budget(model)
    if ctx < trigger:
        sys.exit(0)

    if event == "UserPromptSubmit":
        emit_context(event, warning(ctx, model, trigger, ceiling))
    if event == "PostToolUse":
        if ctx >= ceiling:
            sys.exit(0)  # PreToolUse denies with the full reason
        prev = usages[1][0] if len(usages) > 1 else None
        if prev is None or prev < trigger or prev // WARN_STEP < ctx // WARN_STEP:
            emit_context(event, warning(ctx, model, trigger, ceiling))
        sys.exit(0)
    if event == "PreToolUse" and ctx >= ceiling:
        tool = payload.get("tool_name")
        tool_input = payload.get("tool_input")
        if handoff_allowed(tool, tool_input if isinstance(tool_input, dict) else {}):
            sys.exit(0)
        deny(f"BLOCKED by {GATE}: context {ctx:,} tokens is at or past the {ceiling:,} "
             f"ceiling for {model or 'an unknown model'}. Only handoff tools run now: "
             f"Read/Grep/Glob, memory and handoff writes, git status/diff/log/add/commit/"
             f"push/stash, and T3 thread tools. Recovery: {HANDOFF}. Off switch: relaunch "
             f"with {OFF_ENV}=off.")
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException as exc:  # fail open, surfaced once the payload parsed
        if _PARSED:
            try:
                print(f"{GATE}: internal error, gate inactive: {type(exc).__name__}: {exc}",
                      file=sys.stderr)
            except BaseException:
                pass
            sys.exit(1)
        sys.exit(0)
