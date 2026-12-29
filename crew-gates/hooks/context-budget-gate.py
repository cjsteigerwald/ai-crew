#!/usr/bin/env python3
"""Context budget gate: hand off before a session's context outgrows its model's budget.

Context = input_tokens + cache_read_input_tokens + cache_creation_input_tokens +
output_tokens of the newest main-chain (non-sidechain) assistant record with a numeric
`message.usage` counter, read backward from the tail of `transcript_path` and stopping at
a `compact_boundary` system record (/compact). Records whose model starts with `<`
(`<synthetic>`: harness-written, all-zero usage) are skipped. The model is that record's
`message.model`; BUDGETS maps it to a trigger and a ceiling. The count lags one model
call: tool results written since that record are not in it yet.

  * UserPromptSubmit: at or past the trigger, inject a short handoff warning.
  * PostToolUse: inject the same warning when the context first crosses the trigger (even
    straight past the ceiling) or, below the ceiling, crosses a new WARN_STEP boundary
    since the previous assistant message; at most once per assistant message id (a
    per-session state file), so parallel calls of one message warn once.
  * PreToolUse: at or past the ceiling, deny every tool except the handoff set (see
    handoff_allowed).

Never fires inside a subagent: its hook payload carries the PARENT's transcript_path
(delegation-gate.py, Rule 3), so its own count is not readable there. A non-empty
`agent_id` (set only inside a subagent) or a transcript in a `subagents/` directory
(projects/<project>/<session>/subagents/agent-<id>.jsonl) exempts the call.
`agent_type` alone does not: a main session started with a settings agent carries it.
A T3 `delegate_task` child is its own session with its own transcript, so it is measured
like any main session.

Off switch: CLAUDE_CONTEXT_BUDGET_GATE=off. A missing or unreadable transcript, or one
with no usage record yet, is a silent no-op. Any other internal error after the payload
parsed prints `context-budget-gate: internal error, gate inactive: ...` and exits 1
(non-blocking: the call proceeds and the user sees it).
"""
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import shlex
import sys
import time

GATE = "context-budget-gate"
OFF_ENV = "CLAUDE_CONTEXT_BUDGET_GATE"
# Extra directories the handoff may write at the ceiling (os.pathsep-separated, `~` ok),
# such as a notes vault's session folder.
WRITE_DIRS_ENV = "CLAUDE_CONTEXT_BUDGET_WRITE_DIRS"
# Scripts the handoff may run at the ceiling as `python3 -I <exact path> <args>`
# (os.pathsep-separated absolute paths, `~` ok), such as a notes vault's hub writer.
SCRIPTS_ENV = "CLAUDE_CONTEXT_BUDGET_SCRIPTS"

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
                        "AskUserQuestion", "Skill"))
T3_PREFIX = "mcp__t3-code__"
T3_TOOLS = frozenset(("t3_thread_launch", "t3_thread_update", "t3_thread_configure",
                      "t3_thread_organize", "t3_thread_read", "t3_thread_send",
                      "t3_thread_list", "t3_thread_wait", "send_to_user",
                      "task_status", "task_cancel"))
WRITE_TOOLS = frozenset(("Write", "Edit", "MultiEdit"))
GIT_SUBCOMMANDS = frozenset(("status", "diff", "log", "add", "commit", "push", "stash"))
# Long options that write files, run programs or force a push. git accepts any unique
# prefix of a long option, so a word that abbreviates one of these is rejected too.
GIT_DENIED_LONG = ("output", "exec", "upload-pack", "receive-pack", "config-env",
                   "force", "force-with-lease")
# Push long options that delete or overwrite remote refs (prefixes rejected the same way).
GIT_PUSH_DENIED_LONG = ("mirror", "delete", "prune")
# Every git word but a commit or stash message: no quoting, expansion or glob character
# can appear, so the shell passes it to git as written.
RE_GIT_WORD = re.compile(r"^[\w@%+=:,./~^-]+$")
MESSAGE_DENIED_CHARS = set("$`{}")
RE_MESSAGE_FLAG = re.compile(r"^(-[A-Za-z]*m|--message)$")
SHELL_OPERATOR_CHARS = set("();<>|&")
RE_SESSION = re.compile(r"^[\w.-]{1,128}$")  # same as read-budget-gate.py
STATE_MAX_AGE = 7 * 86400

# T3CODE_THREAD_ID prefix of a T3 `delegate_task` child (read-budget-gate.py, the same).
T3_DELEGATE_CHILD_PREFIX = "thread:delegated-task:"
HANDOFF = {
    "t3-thread": ("write the handoff and resume memory, then t3_thread_launch the "
                  "continuation"),
    "t3-child": "put the handoff in your final reply to the parent and stop",
    "terminal": ("write the handoff file, then tell the user to start a new session "
                 "from it"),
}
SESSION_NAMES = {"t3-thread": "a T3 thread", "t3-child": "a T3 delegate_task child",
                 "terminal": "a terminal session with no T3 tools"}

_PARSED = False


def budget(model):
    for needle, trigger, ceiling in BUDGETS:
        if needle in model:
            return trigger, ceiling
    return DEFAULT_BUDGET


def session_kind():
    tid = os.environ.get("T3CODE_THREAD_ID", "")
    if tid.startswith(T3_DELEGATE_CHILD_PREFIX):
        return "t3-child"
    return "t3-thread" if tid else "terminal"


def _lines_backward(path):
    """Complete lines of `path`, newest first, read backward in chunks. The chunks of a
    line longer than one chunk are joined once, so a huge record scans in linear time."""
    with open(path, "rb") as fh:
        pos = fh.seek(0, os.SEEK_END)
        pending = []  # chunks of the oldest, still incomplete line, newest chunk first
        while pos > 0:
            step = min(SCAN_CHUNK_BYTES, pos)
            pos -= step
            fh.seek(pos)
            parts = fh.read(step).split(b"\n")
            pending.append(parts[-1])
            if len(parts) == 1:
                continue
            lines = [b"".join(reversed(pending))] + parts[-2:0:-1]
            pending = [parts[0]]
            for line in lines:
                if line.strip():
                    yield line
        line = b"".join(reversed(pending))
        if line.strip():
            yield line


def recent_usage(path, want):
    """[(context, model)] for the newest `want` distinct main-chain assistant messages
    with usage, newest first. A message streamed as several records (one message.id) is
    counted once, from its newest record."""
    out, seen = [], set()
    for raw in _lines_backward(path):
        boundary = b'"compact_boundary"' in raw
        if not boundary and (b'"usage"' not in raw or b'"assistant"' not in raw):
            continue
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(rec, dict) or rec.get("isSidechain"):
            continue
        if rec.get("type") == "system" and rec.get("subtype") == "compact_boundary":
            break  # /compact: older records are not in the context any more
        if rec.get("type") != "assistant":
            continue
        msg = rec.get("message")
        usage = msg.get("usage") if isinstance(msg, dict) else None
        if not isinstance(usage, dict):
            continue
        model = msg.get("model") if isinstance(msg.get("model"), str) else ""
        if model.startswith("<"):
            continue
        counts = [v for v in (usage.get(k) for k in USAGE_KEYS)
                  if isinstance(v, int) and not isinstance(v, bool)]
        if not counts:
            continue  # `usage: {}` or no numeric counter: not a measurement
        mid = msg.get("id")
        if mid is not None and mid in seen:
            continue
        seen.add(mid)
        out.append((sum(counts), model, mid))
        if len(out) >= want:
            break
    return out


def is_subagent_transcript(path):
    """A subagent's own transcript: projects/<project>/<session>/subagents/<id>.jsonl."""
    return os.path.basename(os.path.dirname(path)) == "subagents"


def over_ceiling(transcript):
    """True when this gate is on and the session at `transcript` is at or past its
    model's ceiling. read-budget-gate.py calls it so the handoff's reads are not denied."""
    if os.environ.get(OFF_ENV, "").lower() == "off" or not isinstance(transcript, str) \
            or not transcript or is_subagent_transcript(transcript):
        return False
    try:
        usages = recent_usage(transcript, 1)
    except OSError:
        return False
    return bool(usages) and usages[0][0] >= budget(usages[0][1])[1]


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


def _allowed_script(word):
    path = os.path.normpath(os.path.expanduser(word))
    if not os.path.isabs(path):
        return False
    for s in os.environ.get(SCRIPTS_ENV, "").split(os.pathsep):
        s = os.path.expanduser(s.strip())
        if s and os.path.isabs(s) and os.path.normpath(s) == path:
            return True
    return False


def _git_arg_denied(word, push):
    """An argument that writes a file, runs a program, sets config, or on push forces,
    deletes, mirrors or prunes remote refs, also as an attached value (`--message=--output=X`,
    `-m=--output=X`)."""
    if word.startswith("--"):
        name, _, value = word[2:].partition("=")
        denied = GIT_DENIED_LONG + (GIT_PUSH_DENIED_LONG if push else ())
        if name and any(f.startswith(name) for f in denied):
            return True
        return value.startswith("-") and _git_arg_denied(value, push)
    if word.startswith("-") and len(word) > 1:
        flags = word[1:]
        if "c" in flags or (push and ("f" in flags or "d" in flags)):
            return True
        return "--" in flags and _git_arg_denied(flags[flags.index("--"):], push)
    return push and word.startswith(("+", ":"))  # +<refspec> forces, :<ref> deletes


def _git_words_denied(words, message_ok):
    """A word that is not plain (RE_GIT_WORD), or a denied argument. With `message_ok`,
    the word after -m/--message, or a --message= word, is free text without
    MESSAGE_DENIED_CHARS that is not a denied argument."""
    push = words[0] == "push"
    message_next = False
    for w in words[1:]:
        if message_next or (message_ok and w.startswith("--message=")):
            message_next = False
            if MESSAGE_DENIED_CHARS & set(w) or _git_arg_denied(w, push):
                return True
            continue
        if not RE_GIT_WORD.match(w) or _git_arg_denied(w, push):
            return True
        message_next = message_ok and bool(RE_MESSAGE_FLAG.match(w))
    return False


def _bash_allowed(cmd):
    """`:` alone, or ONE simple command: git status/diff/log/add/commit/push/stash
    (optionally `git -C <dir> ...`) of plain words (_git_words_denied) with no
    file-writing, program-running, config or remote-ref-overwriting argument, or
    `python3 -I <script listed in SCRIPTS_ENV> <args>`. No operators, redirects,
    substitutions or newlines; a `#` is a literal."""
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
        lex.commenters = ""  # bash's `#` starts a comment only at a word start
        words = list(lex)
    except ValueError:
        return False
    if any(w and set(w) <= SHELL_OPERATOR_CHARS for w in words):
        return False
    if len(words) >= 3 and words[:2] == ["python3", "-I"]:
        return _allowed_script(words[2])
    if words[:1] != ["git"]:
        return False
    rest = words[1:]
    if len(rest) >= 2 and rest[0] == "-C":
        if not RE_GIT_WORD.match(rest[1]):
            return False
        rest = rest[2:]
    if not rest or rest[0] not in GIT_SUBCOMMANDS:
        return False
    # -m takes a message on commit and stash push/save, and on a bare `git stash [-<opt>]`,
    # which git runs as push. stash list/show hand -m to log/diff, where it takes none.
    message_ok = rest[0] == "commit" or (rest[0] == "stash" and (
        len(rest) == 1 or rest[1] in ("push", "save") or rest[1].startswith("-")))
    return not _git_words_denied(rest, message_ok)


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
            f"pass, PR or fix round. Then {HANDOFF[session_kind()]}.")
    if ctx >= ceiling:
        text += f" The {ceiling:,} ceiling is reached: only handoff tools run."
    return text


def deny_reason(ctx, model, ceiling):
    kind = session_kind()
    paths = " ".join(f"In {SESSION_NAMES[k]}: {HANDOFF[k]}."
                     for k in sorted(HANDOFF, key=lambda k: k != kind))
    return (f"BLOCKED by {GATE}: context {ctx:,} tokens is at or past the {ceiling:,} "
            f"ceiling for {model or 'an unknown model'}. Only handoff tools run now: "
            f"Read/Grep/Glob/Skill, memory and handoff writes, git status/diff/log/add/"
            f"commit/push/stash, scripts listed in {SCRIPTS_ENV}, and T3 thread tools. "
            f"Hand off now; this looks like {SESSION_NAMES[kind]}. {paths} "
            f"Off switch: relaunch with {OFF_ENV}=off.")


def _first_warning_for(payload, transcript, mid):
    """True once per assistant message id per session: records `mid` in a per-session
    state file (the read-budget-gate.py ledger layout), flock-serialized so parallel
    calls of one message race safely. A message without an id, or a state file that
    cannot be used, always warns."""
    if mid is None:
        return True
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    base = os.path.join(config_dir, "state", "context-budget")
    sid = payload.get("session_id")
    if not isinstance(sid, str) or not RE_SESSION.match(sid):
        sid = "t-" + hashlib.sha256(transcript.encode()).hexdigest()[:32]
    try:
        os.makedirs(base, exist_ok=True)
        fd = os.open(os.path.join(base, sid + ".json"), os.O_RDWR | os.O_CREAT, 0o600)
        with os.fdopen(fd, "r+") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                last = json.loads(fh.read() or "{}").get("warned")
            except (ValueError, AttributeError):
                last = None
            if last == mid:
                return False
            fh.seek(0)
            fh.truncate()
            json.dump({"warned": mid}, fh)
    except OSError:
        return True
    _prune_state(base)
    return True


def _prune_state(base):
    """Remove state files untouched for STATE_MAX_AGE; errors are ignored."""
    cutoff = time.time() - STATE_MAX_AGE
    try:
        with os.scandir(base) as entries:
            for e in entries:
                try:
                    if e.is_file(follow_symlinks=False) and \
                            e.stat(follow_symlinks=False).st_mtime < cutoff:
                        os.unlink(e.path)
                except OSError:
                    pass
    except OSError:
        pass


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
    if is_subagent_transcript(transcript):
        sys.exit(0)

    event = payload.get("hook_event_name")
    want = 2 if event == "PostToolUse" else 1
    try:
        usages = recent_usage(transcript, want)
    except OSError:
        sys.exit(0)  # missing or unreadable transcript
    if not usages:
        sys.exit(0)
    ctx, model, mid = usages[0]
    trigger, ceiling = budget(model)
    if ctx < trigger:
        sys.exit(0)

    if event == "UserPromptSubmit":
        emit_context(event, warning(ctx, model, trigger, ceiling))
    if event == "PostToolUse":
        prev = usages[1][0] if len(usages) > 1 else None
        crossed = prev is None or prev < trigger or budget(usages[1][1]) != (trigger, ceiling)
        if (crossed or (ctx < ceiling and prev // WARN_STEP < ctx // WARN_STEP)) \
                and _first_warning_for(payload, transcript, mid):
            emit_context(event, warning(ctx, model, trigger, ceiling))
        sys.exit(0)
    if event == "PreToolUse" and ctx >= ceiling:
        tool = payload.get("tool_name")
        tool_input = payload.get("tool_input")
        if handoff_allowed(tool, tool_input if isinstance(tool_input, dict) else {}):
            sys.exit(0)
        deny(deny_reason(ctx, model, ceiling))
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
