#!/usr/bin/env python3
"""thread-lineage-gate: a T3 handoff continuation deletes its predecessor first,
and is titled "<name> (N+1)".

PreToolUse  t3_thread_launch: a launch whose prompt carries the line
            `predecessor-thread: <id>` is a handoff. Deny unless <id> is this thread and
            the title is this thread's base name plus " (N+1)" (a plain title is N=0).
            A launch without that line is denied when it still looks like a handoff:
            a title ending in " (N)" or "(continued)", or continuation wording in the
            prompt ("continuation of", "continue <slug>", "handed off", or a line
            starting "Resume:"). Each create_threads item gets the same checks.
PostToolUse t3_thread_launch: for a handoff, write a marker mapping the new thread id
            to its predecessor.
PreToolUse  any tool: with no marker yet, read this thread's first prompt once for the
            `predecessor-thread:` line and write the marker from it (the parent's
            PostToolUse can land after the child's first call); the line counts only
            when this thread's title is the predecessor's title plus " (N+1)". In a thread with a
            marker, deny every tool except reading, settling and deleting the
            predecessor until `t3 thread show` reports it gone; then mark it done.
Does nothing outside T3 (no T3CODE_THREAD_ID). Off switch: CLAUDE_THREAD_LINEAGE_GATE=off.
"""
import contextlib
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys

T3 = "mcp__t3-code__"
LAUNCH = T3 + "t3_thread_launch"
CREATE_THREADS = T3 + "create_threads"
MARK_RE = re.compile(r"^[ \t]*predecessor-thread:[ \t]*(\S+)[ \t]*$", re.M)
NUM_RE = re.compile(r"^(.*?) \((\d+)\)$")
# A launch without the marker that still reads like a handoff is denied.
LOOKS_HANDOFF_TITLE = re.compile(r" \(\d+\)\s*$|\(continued\)\s*$", re.I)
LOOKS_HANDOFF_PROMPT = re.compile(r"\bcontinuation of\b|\bcontinue [a-z0-9]+(?:-[a-z0-9]+)+\b"
                                  r"|\bhanded off\b|^[ \t]*Resume:", re.I | re.M)
ORGANIZE = T3 + "t3_thread_organize"
READ_ONLY = {T3 + n for n in ("t3_thread_read", "t3_thread_wait", "t3_thread_list",
                              "task_status")} | {"ToolSearch"}
GONE_RE = re.compile(r"^Thread .* is no longer available", re.M)
ALL_MESSAGES = 1000000
STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                     "crew-gates", "predecessors")


def split_title(title):
    m = NUM_RE.match(title.strip())
    return (m.group(1), int(m.group(2))) if m else (title.strip(), 0)


def next_title(title):
    base, n = split_title(title)
    return f"{base} ({n + 1})"


def marker_path(tid):
    return os.path.join(STATE, hashlib.sha256(tid.encode()).hexdigest())


def t3_json(tid, messages=1):
    """`t3 thread show --json` output, or None when T3 no longer has the thread.
    Raises RuntimeError otherwise."""
    cli = os.environ.get("T3CODE_CLI_PATH") or "t3"
    r = subprocess.run([cli, "thread", "show", tid, "--json", "--messages", str(messages)],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        # A deleted thread prints "Thread <id> is no longer available." on stderr and
        # exits nonzero; any other failure is an error, not a deletion.
        if GONE_RE.search(r.stderr or ""):
            return None
        raise RuntimeError(f"`t3 thread show {tid}` failed: {(r.stderr or '').strip()[:200]}")
    return json.loads(r.stdout)


def t3_show(tid):
    """The thread dict, or None when T3 no longer has it."""
    d = t3_json(tid)
    return d["thread"] if d else None


def first_prompt_predecessor(self_id):
    """The predecessor named by this thread's first user message: its id, "" when that
    message names none, or None when T3 shows no first user message yet (ask again later).
    Messages come oldest first, so ask for all of them and take the first user one.
    A marker counts only when this thread is titled exactly the predecessor's title plus
    " (N+1)", as check_launch requires, so a quoted example does not name a predecessor."""
    d = t3_json(self_id, messages=ALL_MESSAGES) or {}
    first = next((m for m in d.get("messages") or [] if m.get("role") == "user"), None)
    if first is None:
        return None
    m = MARK_RE.search(str(first.get("text") or ""))
    if not m or m.group(1) == self_id:
        return ""
    pred = t3_show(m.group(1))
    title = str((d.get("thread") or {}).get("title") or "").strip()
    if pred is None or title != next_title(str(pred.get("title") or "")):
        return ""
    return m.group(1)


def deny(reason):
    """Print one deny decision and stop: a second JSON object on stdout may be ignored."""
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))
    sys.exit(0)


def own_title(self_id):
    """This thread's title; deny when it has none, since " (1)" names nothing."""
    title = ((t3_show(self_id) or {}).get("title") or "").strip()
    if not title:
        deny("BLOCKED by thread-lineage-gate: this thread has no title, so its handoff "
             "continuation cannot be named \"<name> (N+1)\". Give this thread a title "
             "first, then relaunch.")
    return title


def check_launch(self_id, title, prompt):
    title, prompt = str(title or ""), str(prompt or "")
    m = MARK_RE.search(prompt)
    if not m:
        if LOOKS_HANDOFF_TITLE.search(title) or LOOKS_HANDOFF_PROMPT.search(prompt):
            want = next_title(own_title(self_id))
            deny(f"BLOCKED by thread-lineage-gate: this looks like a handoff. Add the line "
                 f"`predecessor-thread: {self_id}` to the prompt and title it exactly "
                 f"\"{want}\". If it is not a handoff, reword the title or prompt.")
        return  # an ordinary launch, not a handoff
    current = own_title(self_id)
    want = next_title(current)
    if title.strip() != want or m.group(1) != self_id:
        deny(f"BLOCKED by thread-lineage-gate: a handoff continuation of \"{current}\" "
             f"must be titled exactly \"{want}\" and its prompt must carry the line "
             f"`predecessor-thread: {self_id}`. Relaunch with that title and line.")


def record_launch(self_id, payload):
    m = MARK_RE.search(str((payload.get("tool_input") or {}).get("message") or ""))
    if not m or m.group(1) != self_id:
        return
    found = []

    def walk(v):
        if isinstance(v, dict):
            for k, x in v.items():
                if k == "threadId" and isinstance(x, str) and x != self_id:
                    found.append(x)
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, str) and v.lstrip().startswith("{"):
            try:
                walk(json.loads(v))
            except ValueError:
                pass
    walk(payload.get("tool_response"))
    if found:
        os.makedirs(STATE, exist_ok=True)
        with open(marker_path(found[0]), "w") as f:
            f.write(self_id)


def finishing_command(cmd, pred):
    """True only for `<dir>/t3-delete-thread [--json] PRED` or `t3 thread show <id> ...`."""
    if any(c in cmd for c in ";&|`$()<>\n"):
        return False
    try:
        words = shlex.split(cmd)
    except ValueError:
        return False
    if not words:
        return False
    if os.path.basename(words[0]) == "t3-delete-thread":
        return words[1:] in ([pred], ["--json", pred])
    t3_clis = {"t3", os.environ.get("T3CODE_CLI_PATH") or "t3"}
    return words[0] in t3_clis and words[1:3] == ["thread", "show"] and len(words) >= 4


def check_continuation(self_id, tool, tool_input):
    path = marker_path(self_id)
    done = path + ".done"  # this thread has no live predecessor: never look again
    if os.path.exists(done):
        return
    os.makedirs(STATE, exist_ok=True)
    if not os.path.exists(path):
        # The parent writes the marker in its PostToolUse, which can land after this
        # thread's first tool call, so the first prompt is read here too.
        pred = first_prompt_predecessor(self_id)
        if pred is None:
            return  # no first message visible yet: decide on a later call
        if not pred:
            open(done, "w").close()
            return
        with open(path, "w") as f:
            f.write(pred)
    try:
        pred = open(path).read().strip()
    except FileNotFoundError:
        return  # a parallel call found the predecessor gone and wrote done first
    if t3_show(pred) is None:
        open(done, "w").close()
        with contextlib.suppress(FileNotFoundError):
            os.remove(path)
        return
    if tool in READ_ONLY:
        return
    if tool == ORGANIZE and tool_input.get("action") == "settle" \
            and tool_input.get("threadId") == pred:
        return
    if tool == "Bash" and finishing_command(str(tool_input.get("command") or ""), pred):
        return
    deny(f"BLOCKED by thread-lineage-gate: this thread continues {pred}, which still exists. "
         f"Delete it before any other work, whatever the brief's scope says: settle it "
         f"(t3_thread_organize action settle, threadId {pred}), wait until it is idle "
         f"(t3_thread_wait), then run `t3-delete-thread {pred}` from the dev-workflow "
         f"plugin's bin/. If t3-delete-thread refuses it and waiting does not help, ask "
         f"the owner to delete {pred}, or to relaunch this thread with "
         f"CLAUDE_THREAD_LINEAGE_GATE=off.")


def main():
    if os.environ.get("CLAUDE_THREAD_LINEAGE_GATE", "").lower() == "off":
        return
    self_id = os.environ.get("T3CODE_THREAD_ID")
    if not self_id:
        return
    payload = json.load(sys.stdin)
    tool, tool_input = payload.get("tool_name"), payload.get("tool_input") or {}
    try:
        if payload.get("hook_event_name") == "PostToolUse":
            if tool == LAUNCH:
                record_launch(self_id, payload)
            return
        check_continuation(self_id, tool, tool_input)
        if tool == LAUNCH:
            check_launch(self_id, tool_input.get("title"), tool_input.get("message"))
        elif tool == CREATE_THREADS:
            for spec in tool_input.get("threads") or []:
                if isinstance(spec, dict):
                    check_launch(self_id, spec.get("title"), spec.get("prompt"))
    except Exception as exc:  # never fail silently: block and say why
        deny(f"BLOCKED by thread-lineage-gate: could not read T3 state ({exc}). "
             f"Fix the t3 CLI, or the owner can set CLAUDE_THREAD_LINEAGE_GATE=off.")


if __name__ == "__main__":
    main()
