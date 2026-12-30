#!/usr/bin/env python3
"""thread-lineage-gate: a T3 handoff continuation deletes its predecessor first,
and is titled "<name> (N+1)".

PreToolUse  t3_thread_launch: a launch whose prompt carries the line
            `predecessor-thread: <id>` is a handoff. Deny unless <id> is this thread and
            the title is this thread's base name plus " (N+1)" (a plain title is N=0).
            A launch without that line is denied when it still looks like a handoff:
            a title ending in " (N)" or "(continued)", or continuation wording in the
            prompt ("continuation of", "continue <slug>", "handed off", or a line
            starting "Resume:", "Predecessor thread:" or "Predecessor-thread:").
            Each create_threads item gets the same checks.
PostToolUse t3_thread_launch: for a handoff, write a marker mapping the new thread id
            to its predecessor.
            The marker overrides an earlier "no predecessor" (done) decision.
PreToolUse  any tool: with no marker yet, read this thread's first prompt once for the
            `predecessor-thread:` line and write the marker from it (the parent's
            PostToolUse can land after the child's first call); the line counts only
            when this thread's title is the predecessor's title plus " (N+1)".
            Without that strict line, an unfenced "Predecessor thread:" line naming a
            live thread by id, URL or Markdown link needs unfenced continuation wording
            or a handoff title.
            While T3 shows no first message yet, deny side-effecting tools with a retry reason;
            after UNKNOWN_MAX_CHECKS checks or UNKNOWN_MAX_SECONDS, fail open with a
            stderr line. In a thread with a marker, deny every tool except reading,
            settling and deleting the predecessor until `t3 thread show` reports it
            gone; then mark it done.
Does nothing outside T3 (no T3CODE_THREAD_ID). Off switch: CLAUDE_THREAD_LINEAGE_GATE=off.
"""
import contextlib
import glob
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time

T3 = "mcp__t3-code__"
LAUNCH = T3 + "t3_thread_launch"
CREATE_THREADS = T3 + "create_threads"
# Held while T3 shows no first message yet: file writes, the shell and launches.
SIDE_EFFECTS = {"Edit", "Write", "NotebookEdit", "Bash", LAUNCH, CREATE_THREADS}
UNKNOWN_MAX_CHECKS = 5
UNKNOWN_MAX_SECONDS = 60
MARK_RE = re.compile(r"^[ \t]*predecessor-thread:[ \t]*(\S+)[ \t]*$", re.M)
LOOSE_MARK_RE = re.compile(
    r"^[ \t]*(?:(?:[-*>]|#+)[ \t]*)?(?P<bold>\*\*|__)?"
    r"predecessor thread(?P=bold)?:(?P=bold)?[ \t]*(?P<value>\S.*)$", re.I | re.M)
THREAD_URL = re.compile(r"t3-thread://v\d+/[^\s)>\]`]+", re.I)
NUM_RE = re.compile(r"^(.*?) \((\d+)\)$")
# A launch without the marker that still reads like a handoff is denied.
LOOKS_HANDOFF_TITLE = re.compile(r" \(\d+\)\s*$|\(continued\)\s*$", re.I)
HANDOFF_WORDS = re.compile(r"\bcontinuation of\b|\bcontinue [a-z0-9]+(?:-[a-z0-9]+)+\b"
                           r"|\bhanded off\b|^[ \t]*Resume:", re.I | re.M)
LOOKS_HANDOFF_PROMPT = re.compile(HANDOFF_WORDS.pattern + r"|^[ \t]*predecessor[ -]thread:",
                                  re.I | re.M)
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


def loose_predecessor(prompt, title):
    # Fence lines alternate between opening and closing a code example.
    prose = "\n".join(re.split(r"^[ \t>]*```.*$", prompt, flags=re.M)[::2])
    if not (HANDOFF_WORDS.search(prose) or LOOKS_HANDOFF_TITLE.search(title)):
        return ""
    loose = LOOSE_MARK_RE.search(prose)
    if not loose:
        return ""
    value = loose["value"]
    url = THREAD_URL.search(value)
    if url:
        return url.group().rsplit("/", 1)[-1]
    token = value.split()[0]
    wrapped = re.match(r"[`<]+([^`>]+)[`>]", token)
    return wrapped[1] if wrapped else token.strip("`<>")


def first_prompt_predecessor(self_id):
    """The predecessor named by this thread's first user message: its id, "" when that
    message names none, or None when T3 shows no first user message yet (ask again later).
    Messages come oldest first, so ask for all of them and take the first user one.
    A strict marker counts only when this thread is titled the predecessor's title plus
    " (N+1)", as check_launch requires, so a quoted example does not name a predecessor."""
    d = t3_json(self_id, messages=ALL_MESSAGES) or {}
    first = next((m for m in d.get("messages") or [] if m.get("role") == "user"), None)
    if first is None:
        return None
    prompt = str(first.get("text") or "")
    title = str((d.get("thread") or {}).get("title") or "").strip()
    m = MARK_RE.search(prompt)
    if not m:
        tid = loose_predecessor(prompt, title)
        # A leading "-" would reach the t3 CLI as a flag and fail closed on every tool.
        ok = tid and not tid.startswith("-") and tid != self_id
        return tid if ok and t3_show(tid) is not None else ""
    if m.group(1) == self_id:
        return ""
    pred = t3_show(m.group(1))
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
        path = marker_path(found[0])
        with open(path, "w") as f:
            f.write(self_id)
        # The child may already have decided "no predecessor" (a title read before T3
        # had it, or the unknown-history cap); the parent's record overrides that. If the
        # predecessor is gone by then, the child's next call writes done again.
        for stale in (path + ".done", path + ".unknown"):
            with contextlib.suppress(FileNotFoundError):
                os.remove(stale)


def delete_tool():
    """The absolute path of the newest installed dev-workflow `t3-delete-thread`, found
    next to this hook (the plugin cache keeps <plugin>/<version>/ side by side; a source
    checkout keeps dev-workflow/bin/ beside crew-gates/), so the deny can name an exact
    command: the agent cannot list directories while the gate holds it."""
    here = os.path.dirname(os.path.realpath(__file__))
    cache = glob.glob(os.path.join(here, "..", "..", "..", "dev-workflow", "*", "bin",
                                   "t3-delete-thread"))

    def version(p):
        v = os.path.basename(os.path.dirname(os.path.dirname(p)))
        return tuple(int(x) if x.isdigit() else -1 for x in v.split("."))
    for p in sorted(cache, key=version, reverse=True) + glob.glob(
            os.path.join(here, "..", "..", "dev-workflow", "bin", "t3-delete-thread")):
        if os.access(p, os.X_OK):
            return os.path.realpath(p)
    return "<dev-workflow plugin dir>/bin/t3-delete-thread"


def finishing_command(cmd, pred):
    """True only for `<dir>/t3-delete-thread [--json] PRED` or `t3 thread show <id> ...`.
    With pred None only the show form passes. Globs are refused: a wildcard path can
    expand to several installed copies, which the delete tool reads as extra ids."""
    if any(c in cmd for c in ";&|`$()<>\n*?[{"):
        return False
    try:
        words = shlex.split(cmd)
    except ValueError:
        return False
    if not words:
        return False
    if os.path.basename(words[0]) == "t3-delete-thread":
        return pred is not None and words[1:] in ([pred], ["--json", pred])
    t3_clis = {"t3", os.environ.get("T3CODE_CLI_PATH") or "t3"}
    return words[0] in t3_clis and words[1:3] == ["thread", "show"] and len(words) >= 4


def unknown_lineage(path, done, tool, tool_input):
    """T3 shows no first message yet, so this thread may still be a continuation. Hold
    side-effecting tools with a retry deny. After UNKNOWN_MAX_CHECKS checks or
    UNKNOWN_MAX_SECONDS, fail open (write done, log to stderr) so a thread whose history
    never shows up is not stuck; a later parent record still overrides that."""
    unknown = path + ".unknown"
    now = time.time()
    try:
        with open(unknown) as f:
            first, count = json.load(f)
    except (FileNotFoundError, ValueError, TypeError):
        first, count = now, 0
    count += 1
    if count > UNKNOWN_MAX_CHECKS or now - first >= UNKNOWN_MAX_SECONDS:
        print(f"thread-lineage-gate: no first message visible after {count} checks and "
              f"{int(now - first)}s; failing open for this thread", file=sys.stderr)
        open(done, "w").close()
        with contextlib.suppress(FileNotFoundError):
            os.remove(unknown)
        return
    with open(unknown, "w") as f:
        json.dump([first, count], f)
    if tool not in SIDE_EFFECTS:
        return
    if tool == "Bash" and finishing_command(str(tool_input.get("command") or ""), None):
        return
    deny("BLOCKED by thread-lineage-gate: T3 does not show this thread's first message "
         "yet, so the gate cannot tell whether this thread continues another one. Retry "
         "this call in a moment; read-only tools work meanwhile.")


def check_continuation(self_id, tool, tool_input):
    path = marker_path(self_id)
    done = path + ".done"  # this thread has no live predecessor: never look again
    if os.path.exists(done):
        if not os.path.exists(path):
            return
        # Both exist only when the parent's record landed while this thread was writing
        # done (the delete path below removes the marker before writing done): the
        # marker wins.
        with contextlib.suppress(FileNotFoundError):
            os.remove(done)
    os.makedirs(STATE, exist_ok=True)
    if not os.path.exists(path):
        # The parent writes the marker in its PostToolUse, which can land after this
        # thread's first tool call, so the first prompt is read here too.
        pred = first_prompt_predecessor(self_id)
        if pred is None:
            unknown_lineage(path, done, tool, tool_input)
            return
        with contextlib.suppress(FileNotFoundError):
            os.remove(path + ".unknown")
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
        with contextlib.suppress(FileNotFoundError):
            os.remove(path)
        open(done, "w").close()
        return
    if tool in READ_ONLY:
        return
    if tool == ORGANIZE and tool_input.get("action") == "settle" \
            and tool_input.get("threadId") == pred:
        return
    if tool == "Bash" and finishing_command(str(tool_input.get("command") or ""), pred):
        return
    deny(f"BLOCKED by thread-lineage-gate: this thread continues {pred}, which still exists. "
         f"Delete it before any other work, whatever the brief's scope says. Only these "
         f"calls work until it is gone; skills and file reads are blocked, so do not load "
         f"a skill for this. 1) t3_thread_wait threadId {pred}, repeated until it is idle. "
         f"2) t3_thread_organize action settle, threadId {pred}. "
         f"3) Bash: `{delete_tool()} {pred}`. "
         f"4) Confirm it is gone: t3_thread_read threadId {pred} returns thread_not_found. "
         f"If t3-delete-thread refuses it and waiting does not help, ask the owner to "
         f"delete {pred}, or to relaunch this thread with CLAUDE_THREAD_LINEAGE_GATE=off.")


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
