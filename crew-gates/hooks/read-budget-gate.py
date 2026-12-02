#!/usr/bin/env python3
"""PreToolUse gate on Read|Grep|Glob|Bash: cap inline bulk reading in the main session.

Contract: in the window since the last TASK BOUNDARY -- a genuine user message (the
same rule as delegation-gate.py; task notifications do not reset it), a slash-command
invocation, or a Skill tool_use -- the main session may make at
most CLAUDE_READ_BUDGET_CALLS counted read calls (default 8) and pull less than
CLAUDE_READ_BUDGET_BYTES characters of read output (default 35000). A `solo: D<n>`
classification in the window (text line or the Bash ":" marker) raises the tier to
25 calls / 100000 characters. A `dispatching <lane>` token does NOT raise it: dispatching
means the lane reads, not the orchestrator. Exactly OVERDRAFT_CALLS (1) call is allowed
past the CALL cap so that a read small enough to be exempt can prove it -- see the
OVERDRAFT_CALLS comment. The byte cap has no overdraft.

Rules summary:
  * Read-shaped: Read, Grep, Glob; Bash where ANY pipeline stage is a counted read. The
    command is split into commands on unquoted && || ; & ( ) and newlines (heredoc
    bodies dropped, `2>&1`-style redirects kept intact), each command into pipeline
    stages on `|`. A stage's first word -- after VAR=x, env [-i|-u N], sudo [-u x ...],
    command, builtin, exec, nohup, time -- is a file-reading tool, `sed -n`, a read-only
    git subcommand, or git-read/gh-read. `sh|bash|zsh -c '<script>'` is recursed into.
    A stage that is NOT first in its pipeline and has no file operand (reads stdin
    only: `| head -200`, `| grep foo`, `| wc -l`, `| cat`) inherits its producer's
    classification -- so it is counted after `cat big` but not after `git diff`.
    NOT read-shaped: live cloud CLIs (kubectl az aws gcloud terraform -- by policy
    they stay in the main loop), `git diff` / `git status` and summary-only `git log`
    (`--oneline`/`--format`/`--pretty` without `-p`/`--patch`): the crew-gates README
    mandates the orchestrator's OWN diff inspection of delegated work, so gating them would block a
    required review step. Also not: `cat > file` (a write), the ":" marker.
    KNOWN GAP: interpreter one-liners (`python3 -c "open(f).read()"`, `perl -ne`, ...)
    and reads hidden behind variables/aliases/functions are not detected.
  * Call count: an earlier read-shaped call counts unless it is exempt, its result is
    is_error, or its result is <= SMALL_RESULT_CHARS (bulk-output budget: `grep -c`,
    short `ls`). The current call is allowed while call_no <= cap + OVERDRAFT_CALLS, so
    at most one oversized read slips through per block and small reads -- whose size is
    unknowable before execution -- stop being collateral damage.
  * Exempt from the call count (bytes still count): Read of a memory file
    (~/.claude/projects/*/memory/), Read of a file under 4096 bytes or not a regular
    file, and "re-read after edit" -- Read of a path that a SUCCESSFUL (non-is_error)
    Edit/Write/MultiEdit/NotebookEdit already touched in the window.
  * Byte total: every read-shaped result in the window, including exempt and is_error
    ones, EXCEPT denials by this gate or delegation-gate. Deny when total >= cap.
  * Byte bound before execution: a Read (not a memory file) whose estimated output --
    file size minus offset*~120, capped at limit*~120 when limit > 0 -- exceeds the
    tier's byte cap is denied.
  * Parallel calls: calls in the SAME assistant message are not on disk at PreToolUse
    time, so each allowed counted call is also reserved in a per-session ledger
    (CLAUDE_READ_BUDGET_STATE_DIR, default <config-dir>/state/read-budget/<session>.json
    where <config-dir> is $CLAUDE_CONFIG_DIR or ~/.claude, flock-serialized, keyed by
    the window's start record). Reservations not yet in the
    transcript count as large calls (erring to block). A reservation is released when
    its tool_use_id appears in the transcript, after RESERVATION_TTL seconds, or -- for
    a generated id (payload had no tool_use_id) -- once more transcript tool_uses with
    the same (name, input) exist than did at reservation time.
  * Read RUN (consecutive read-only calls): independent of the window budget, the main
    session may make at most CLAUDE_READ_BUDGET_RUN (default 2) read-shaped calls in a
    row; the next one is denied. Every read-shaped call is in the run REGARDLESS of its
    output size, error status, the call-count exemptions above (small file, re-read
    after edit), or any write in the same Bash command -- a Bash call with ANY read
    segment counts as a read and never resets. Two calls are NEUTRAL (neither counted
    nor resetting): a memory-file Read, and a call whose result is a hook denial
    (is_error AND the harness's "PreToolUse:<tool> hook error:" envelope naming a crew
    gate -- never a marker substring in ordinary output).
    The run is walked backwards over the window's main-session tool_uses (only those
    before the current call, when the harness already persisted it) and RESETS at:
      - the window start (user message, slash command, Skill launch -- the boundary
        above, so the run can never span a task boundary);
      - an Agent/Task dispatch, or an MCP delegate tool (`mcp__*__delegate_task`,
        `mcp__*__t3_thread_launch`);
      - an Edit/Write/MultiEdit/NotebookEdit;
      - a PURE Bash write: no read-shaped segment, and a project-file write per
        delegation-gate._bash_needs_classification (writes under /tmp etc. do NOT
        reset). The classifier finds POTENTIAL writes (`true || touch f`), so this is
        a heuristic: it accepts a cheap write-shaped call as a reset, but a read can
        never ride along with one.
    A reset tool_use whose result is is_error (Bash: a hook denial) did not happen and
    does not reset; one with no result yet (in flight) does. A pure Bash write also
    passes through this hook, which notes it in the ledger as a RESET NOTE so a reset
    whose transcript record lags (a parallel sibling) still counts. Every other tool --
    git diff/status, cloud CLIs, the ":" marker, tests/builds, MCP reads,
    AskUserQuestion, ToolSearch, TodoWrite -- is NEUTRAL: it neither extends nor breaks
    the run. That is the safe default: a neutral call cannot be used to launder a run of
    reads, and it never adds a block the user did not ask for. A `solo: D<n>`
    classification does NOT lift the run limit (it raises only the window budget);
    inline work resets the run by editing. Parallel calls count individually: each
    allowed run call is reserved in the same ledger, so the 3rd of three parallel reads
    is denied.

Design rules, same priority as delegation-gate.py:
  1. FAIL OPEN on unreadable input -- but VISIBLY (exit 1 + stderr line) once a valid
     payload with a transcript_path was parsed: missing/empty transcript, ledger I/O
     failure, sibling import failure, any exception.
  2. FAIL CLOSED when the transcript is readable and the budget is spent.
  3. NEVER fire inside a subagent. The subagent IS where bulk reading belongs.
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
import uuid

# Cap calibration (round 4), measured -- not estimated. 193 local transcripts, 1070
# windows containing a read, 4233 read results classified by this module's own
# is_read_shaped(): per-result size median 858 chars, mean 1909, p90 4228, p99 17329;
# 66% of results are at or under SMALL_RESULT_CHARS and so cost no call at all. Per
# window: counted calls median 1 / p95 5 / p99 11; read bytes median 2806 / p95 31638 /
# p99 60986.
#
# The old pairs made the CALL cap bind first and left the byte cap vestigial -- a real
# session was blocked at "call 11 of 10" with only 39537 of 80000 bytes used. Measured
# against the same corpus, the old default (3/20000) interrupted 13.6% of windows with
# calls binding first; the pairs below interrupt 4.4% with BYTES binding first (4.0% vs
# 2.0%), which is the intended order: bytes are what actually cost context.
#
# Solo is deliberately NOT set where it never binds. At 40/150000 it caught 0.1% of
# windows -- effectively unlimited, which makes the raised tier meaningless. 25/100000
# binds 0.2% and still clears the p99 window (11 calls / 60986 chars): a real ceiling
# that a normal solo stretch never touches.
#
# CAVEAT: the corpus was produced by sessions running under the old 3/20000 gate, so it
# is censored -- blocked and delegated reads are missing and true demand is higher.
# Re-measure before retuning: /tmp/calib.py in the round-4 session, or re-derive from
# is_read_shaped over ~/.claude/projects/*/*.jsonl.
DEFAULT_CALLS = 8
DEFAULT_BYTES = 35000
SOLO_CALLS = 25
SOLO_BYTES = 100000
# DEFECT 2 (round 4): the small-read exemption is decided from a result that does not
# exist yet at PreToolUse time, so at the cap even a 50-byte read was blocked before it
# could prove itself small. One call is allowed past the call cap; it is charged
# normally, so if it came back large it raises used_calls and the NEXT call hard-blocks,
# and if it came back small it costs nothing and the overdraft is available again. Two
# consecutive large overdrafts are therefore impossible. Bytes have no overdraft.
OVERDRAFT_CALLS = 1
SMALL_FILE_BYTES = 4096
SMALL_RESULT_CHARS = 1500  # prior results at or below this do not count as a call
CHARS_PER_LINE = 120       # estimate for Read offset/limit (lines) -> characters
RESERVATION_TTL = 600      # seconds; a ledger reservation older than this is dropped
# Read run: read-only calls allowed in a row before the next is denied. Mirrors the
# routing table's "at most 2 consecutive read-only calls; the 3rd is a violation".
DEFAULT_RUN = 2

# Set once stdin parsed into a payload; after that, an internal error is surfaced
# (exit 1, non-blocking) instead of passing silently.
_PARSED = False
# Set on the best-effort reset-note path, whose errors stay silent (it never gates).
_RESET_ONLY = False

READ_COMMANDS = frozenset((
    "cat", "head", "tail", "less", "more", "grep", "egrep", "fgrep", "rg", "find",
    "ls", "tree", "wc", "awk", "jq", "git-read", "gh-read",
))
# Read tools that read stdin when given no file operand (pipeline consumers).
# ls/find/tree never read stdin: as a consumer they still read the filesystem.
STDIN_READERS = frozenset(("cat", "head", "tail", "less", "more", "grep", "egrep",
                           "fgrep", "rg", "wc", "awk", "jq", "sed"))
# Per-tool flags that consume the NEXT word as their value (so it is not an operand).
VALUE_FLAGS = {
    "head": ("-n", "-c", "--lines", "--bytes"),
    "tail": ("-n", "-c", "--lines", "--bytes"),
    "grep": ("-e", "-f", "-A", "-B", "-C", "-m", "--regexp", "--file", "--max-count",
             "--context", "--after-context", "--before-context", "--label"),
    "rg": ("-e", "-f", "-A", "-B", "-C", "-m", "-g", "-t", "-T", "-M", "--regexp",
           "--file", "--glob", "--type", "--type-not", "--max-count", "--context"),
    "awk": ("-F", "-v", "-f"),
    "sed": ("-e", "-f", "--expression", "--file"),
    "jq": ("-f", "--from-file", "--indent"),
}
VALUE_FLAGS["egrep"] = VALUE_FLAGS["fgrep"] = VALUE_FLAGS["grep"]
# jq flags that consume TWO following words.
JQ_TWO_VALUE = ("--arg", "--argjson", "--slurpfile", "--rawfile")
# When none of these explicit-script flags is present, the first operand is the
# pattern/program/filter, not a file.
SCRIPT_FLAGS = {
    "grep": ("-e", "-f", "--regexp", "--file"), "rg": ("-e", "-f", "--regexp", "--file"),
    "awk": ("-f",), "sed": ("-e", "-f", "--expression", "--file"),
    "jq": ("-f", "--from-file"),
}
SCRIPT_FLAGS["egrep"] = SCRIPT_FLAGS["fgrep"] = SCRIPT_FLAGS["grep"]
# No diff/status: the orchestrator's own diff inspection must never be gated.
GIT_READ_SUBCOMMANDS = frozenset(("show", "log", "grep", "ls-files", "blame", "cat-file"))
# git global options that take a separate value argument (skipped to find the subcommand)
GIT_OPTS_WITH_VALUE = frozenset(("-C", "-c", "--git-dir", "--work-tree", "--namespace"))
SHELLS = frozenset(("sh", "bash", "zsh", "dash", "ksh"))
# Command prefixes stripped before the first word; value = flags that take an argument.
WRAPPERS = {
    "env": frozenset(("-u", "--unset", "-C", "--chdir", "-S", "--split-string")),
    "sudo": frozenset(("-u", "-g", "-U", "-C", "-D", "-h", "-p", "-r", "-t", "-T")),
    "command": frozenset(), "builtin": frozenset(), "nohup": frozenset(),
    "exec": frozenset(("-a",)), "time": frozenset(), "nice": frozenset(("-n",)),
    "!": frozenset(), "{": frozenset(), "then": frozenset(), "do": frozenset(),
    "else": frozenset(), "if": frozenset(), "while": frozenset(), "until": frozenset(),
}
EDIT_TOOLS = frozenset(("Edit", "Write", "MultiEdit", "NotebookEdit"))
DENIAL_MARKERS = ("BLOCKED by read-budget-gate", "BLOCKED by delegation-gate")
# A denied call never ran, so it neither extends nor resets the read run. Recognised only
# by the harness's hook-denial ENVELOPE on an is_error result -- never by a marker
# substring, which a successful read of this file (or a planted one) would carry. Shape
# taken from local transcripts: an exit-2 hook renders as
#   "PreToolUse:Read hook error: [python3 .../read-budget-gate.py]: BLOCKED by ..."
# and coordinator-gate's permissionDecision deny as
#   "PreToolUse:Bash hook error: coordinator-gate: this session is a coordinator ..."
RE_HOOK_DENIAL = re.compile(
    r"^PreToolUse:[\w.-]+ hook error: (?:\[[^\n]*?\]: )?"
    r"(?:BLOCKED by read-budget-gate|BLOCKED by delegation-gate"
    r"|coordinator-gate: this session is a coordinator)")
# Tools that hand work to a lane; a successful (or in-flight) one resets the read run.
DELEGATE_TOOLS = frozenset(("Agent", "Task"))
DELEGATE_MCP_SUFFIXES = ("__delegate_task", "__t3_thread_launch")
RE_MEMORY = re.compile(r"/\.claude/projects/[^/]+/memory/")
RE_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
RE_HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)\s*(['\"]?)([A-Za-z_][\w-]*)\2")
RE_SESSION = re.compile(r"^[\w.-]{1,128}$")
# DEFECT 4 (round 4): a slash command is a multi-phase TASK (read ticket -> read source
# -> implement -> verify) that runs inside ONE user message, so a per-message budget
# starves it. Both invocation shapes are literal in the transcript and were confirmed
# against 935 local transcripts: the harness injects a `type:"user"` record whose
# message.content is a plain string wrapping `<command-name>/implement</command-name>`,
# and a skill launched by the model is an assistant `tool_use` block named "Skill".
# ANCHORED at the start of the content, deliberately: a task-notification is also a
# user record with string content, and its <result> element carries a subagent's own
# authored text VERBATIM. An unanchored search would let a lane be told to emit the
# wrapper and reset the orchestrator's budget on the completion notification. Every
# real invocation record begins with the wrapper, so the anchor costs nothing.
RE_COMMAND_NAME = re.compile(r"^\s*<command-name>\s*[^<>\s][^<>]*</command-name>")

ADVICE = (
    "Bulk reading belongs in a lane: dispatch claude-crew:claude-scout (locate) or "
    "claude-crew:claude-reader (digest) and use its conclusion. If this read is genuinely "
    "inline work, classify first with `solo: D<n>` (raises the budget to 25 calls / 100KB). "
    "Reads of files you are about to edit: dispatch the edit to a lane, or classify solo "
    "first. If the gate is wrong here, ask the user to relaunch with CLAUDE_READ_BUDGET=off."
)


def _env_int(name, default):
    try:
        v = int(os.environ.get(name, ""))
        return v if v > 0 else default
    except ValueError:
        return default


def _now():
    # READ_BUDGET_NOW exists for tests only (TTL expiry without sleeping).
    try:
        return float(os.environ["READ_BUDGET_NOW"])
    except (KeyError, ValueError):
        return time.time()


def allow(reason=""):
    if reason and os.environ.get("READ_BUDGET_DEBUG"):
        print(f"[read-budget-gate] allow: {reason}", file=sys.stderr)
    sys.exit(0)


def block(message):
    print(message, file=sys.stderr)
    sys.exit(2)  # exit 2 == deny the tool call, surface stderr to the model


def inactive(reason):
    print(f"read-budget-gate: internal error, gate inactive: {reason}", file=sys.stderr)
    sys.exit(1)  # non-blocking error: the call proceeds, the user sees it


def _load_sibling():
    """Reuse delegation-gate.py's token regex and record helpers so the solo-token and
    marker semantics cannot drift. Its main() is guarded by __name__, so exec is inert."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "delegation-gate.py")
    spec = importlib.util.spec_from_file_location("delegation_gate", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --- Bash classification ---------------------------------------------------------------

def _strip_heredocs(cmd):
    """Drop heredoc bodies: their lines are data, not commands."""
    out, pending = [], []
    for line in cmd.split("\n"):
        if pending:
            if line.strip() == pending[0]:
                pending.pop(0)
            continue
        out.append(line)
        pending.extend(m.group(3) for m in RE_HEREDOC.finditer(line))
    return "\n".join(out)


def _pipelines(cmd):
    """Split into pipelines on unquoted && || ; & ( ) and newlines, and each pipeline into
    stages on | (and |&). Quote/backslash aware. An `&` touching a redirect (`2>&1`,
    `&>f`, `>&2`) is part of the redirect, not a separator."""
    pipes, stages, cur, q, i, n = [], [], [], None, 0, len(cmd)

    def end_stage():
        stages.append("".join(cur))
        cur.clear()

    def end_pipe():
        end_stage()
        pipes.append([s for s in stages if s.strip()])
        stages.clear()

    while i < n:
        c = cmd[i]
        nxt = cmd[i + 1] if i + 1 < n else ""
        if q:
            cur.append(c)
            if c == q:
                q = None
            elif c == "\\" and q == '"' and nxt:
                cur.append(nxt)
                i += 1
        elif c in "'\"":
            q = c
            cur.append(c)
        elif c == "\\" and nxt:
            cur.append(c + nxt)
            i += 1
        elif c == "|" and nxt == "|":
            end_pipe()
            i += 1
        elif c == "|":
            end_stage()
            if nxt == "&":
                i += 1
        elif c == "&" and (nxt == ">" or (cur and cur[-1] in "<>")):
            cur.append(c)
        elif c == "&" and nxt == "&":
            end_pipe()
            i += 1
        elif c in ";\n&()":
            end_pipe()
        else:
            cur.append(c)
        i += 1
    end_pipe()
    return [p for p in pipes if p]


def _split(cmd):
    try:
        return shlex.split(cmd)
    except ValueError:  # unbalanced quotes etc.
        return cmd.split()


def _normalize(stage):
    """(first_word, args) after stripping wrappers, or None when the stage is inert."""
    words = _split(stage)
    i = 0
    while i < len(words):
        w = words[i]
        if RE_ASSIGN.match(w):
            i += 1
            continue
        if w not in WRAPPERS:
            break
        if w == "command" and i + 1 < len(words) and words[i + 1] in ("-v", "-V"):
            return None  # `command -v cat` looks a name up, reads nothing
        takes_value = WRAPPERS[w]
        i += 1
        while i < len(words) and words[i].startswith("-") and words[i] != "-":
            if words[i] == "--":
                i += 1
                break
            i += 2 if words[i] in takes_value else 1
        if w == "env":
            while i < len(words) and (RE_ASSIGN.match(words[i]) or words[i] == "-"):
                i += 1
    if i >= len(words):
        return None
    return os.path.basename(words[i]), words[i + 1:]


def _file_operands(first, args):
    """Operands of a stdin-capable reader that name files (pattern/program excluded)."""
    vflags = VALUE_FLAGS.get(first, ())
    sflags = SCRIPT_FLAGS.get(first, ())
    ops, has_script_flag, j = [], False, 0
    while j < len(args):
        a = args[j]
        if a == "--":
            ops.extend(args[j + 1:])
            break
        if re.match(r"^(\d*[<>]|&>)", a):
            # bare operator (`>`, `2>`, `<`) takes the next word as target; attached
            # forms (`2>/dev/null`, `2>&1`, `>out`) are one word.
            j += 2 if re.fullmatch(r"\d*(>>?|<)|&>>?", a) else 1
            continue
        if a.startswith("-") and a != "-":
            if a in sflags or any(a.startswith(f + "=") for f in sflags if f.startswith("--")):
                has_script_flag = True
            if first == "jq" and a in JQ_TWO_VALUE:
                j += 3
                continue
            j += 2 if a in vflags else 1
            continue
        ops.append(a)
        j += 1
    if first in SCRIPT_FLAGS and not has_script_flag and ops:
        ops = ops[1:]  # first operand is the pattern / program / filter
    return [o for o in ops if o != "-"]


def _stdin_only(norm):
    if not norm:
        return False
    first, args = norm
    return first in STDIN_READERS and not _file_operands(first, args)


def _stage_is_read(norm, depth):
    if not norm:
        return False
    first, args = norm
    if first == "cat":
        # `cat > f` / `cat >> f` is a write (typically a heredoc), not a read.
        return not any(a.startswith(">") for a in args)
    if first in READ_COMMANDS:
        return True
    if first == "sed":
        return any(a in ("--quiet", "--silent") or re.match(r"^-[A-Za-z]*n[A-Za-z]*$", a)
                   for a in args)
    if first == "git":
        j = 0
        while j < len(args) and args[j].startswith("-"):
            j += 2 if args[j] in GIT_OPTS_WITH_VALUE else 1
        if j >= len(args) or args[j] not in GIT_READ_SUBCOMMANDS:
            return False
        if args[j] == "log":
            rest = args[j + 1:]
            patch = any(a in ("-p", "-u", "--patch") for a in rest)
            summary = any(a == "--oneline" or a.startswith("--format")
                          or a.startswith("--pretty") for a in rest)
            return patch or not summary  # summary-only log is never gated
        return True
    if first in SHELLS and depth < 3:
        for j, a in enumerate(args):
            if re.match(r"^-[A-Za-z]*c[A-Za-z]*$", a) and j + 1 < len(args):
                return bash_is_read(args[j + 1], depth + 1)
    return False


def bash_is_read(cmd, depth=0):
    if not isinstance(cmd, str) or not cmd.strip():
        return False
    for stages in _pipelines(_strip_heredocs(cmd)):
        prev = False
        for k, stage in enumerate(stages):
            norm = _normalize(stage)
            # A stdin-only consumer inherits its producer: `git diff | head` is free,
            # `cat big | head` is counted.
            cur = prev if (k > 0 and _stdin_only(norm)) else _stage_is_read(norm, depth)
            if cur:
                return True
            prev = cur
    return False


def is_read_shaped(name, inp):
    if name in ("Read", "Grep", "Glob"):
        return True
    if name == "Bash" and isinstance(inp, dict):
        return bash_is_read(inp.get("command"))
    return False


def _norm(p):
    return os.path.normpath(os.path.expanduser(p)) if isinstance(p, str) and p else ""


def read_exempt(name, inp, edited):
    """Call-count exemptions; they apply to the Read tool only."""
    if name != "Read" or not isinstance(inp, dict):
        return False
    p = _norm(inp.get("file_path"))
    if not p:
        return True  # malformed: let the tool error normally
    if RE_MEMORY.search(p):
        return True
    if p in edited:
        return True  # re-read after a successful edit
    try:
        st = os.stat(p)
    except OSError:
        return True  # missing/unstatable: the tool errors normally
    if not os.path.isfile(p):
        return True  # directory etc.: Read errors on it
    return st.st_size < SMALL_FILE_BYTES


def _pos_int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def oversized_read(inp, max_bytes):
    """(path, size, estimate) when a Read would pull more than max_bytes, else None.
    Estimate = size - offset*CPL, capped at limit*CPL when limit > 0 (limit=0: no cap)."""
    p = _norm(inp.get("file_path")) if isinstance(inp, dict) else ""
    if not p or RE_MEMORY.search(p) or not os.path.isfile(p):
        return None
    size = os.path.getsize(p)
    est = max(0, size - _pos_int(inp.get("offset")) * CHARS_PER_LINE)
    limit = _pos_int(inp.get("limit"))
    if limit:
        est = min(est, limit * CHARS_PER_LINE)
    return (p, size, est) if est > max_bytes else None


def _result_text(content):
    if isinstance(content, str):
        return content
    parts = []
    for blk in content if isinstance(content, list) else []:
        if isinstance(blk, dict) and isinstance(blk.get("text"), str):
            parts.append(blk["text"])
        elif isinstance(blk, str):
            parts.append(blk)
    return "".join(parts)


# --- Reservation ledger ------------------------------------------------------------------

def _ledger_path(payload, transcript):
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    base = (os.environ.get("CLAUDE_READ_BUDGET_STATE_DIR")
            or os.path.join(config_dir, "state", "read-budget"))
    sid = payload.get("session_id")
    if not isinstance(sid, str) or not RE_SESSION.match(sid):
        sid = "t-" + hashlib.sha256(transcript.encode()).hexdigest()[:32]
    return base, os.path.join(base, sid + ".json")


def _skill_ok(tid, idx, records, content_of):
    """True unless a LATER tool_result for this Skill tool_use is an error. An absent
    result means the launch is still in flight -- treated as a boundary, matching the
    window semantics for the invocation the model just made."""
    if not isinstance(tid, str) or not tid:
        return True
    for rec in records[idx + 1:]:
        if rec.get("type") != "user" or rec.get("isSidechain"):
            continue
        blocks = content_of(rec)
        for blk in blocks if isinstance(blocks, list) else []:
            if (isinstance(blk, dict) and blk.get("type") == "tool_result"
                    and blk.get("tool_use_id") == tid):
                return blk.get("is_error") is not True
    return True


def _sig(name, inp):
    """Canonical (name, input) signature for matching a generated-id reservation."""
    blob = json.dumps([name, inp], sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


# --- Read run ------------------------------------------------------------------------------

def _memory_read(name, inp):
    return (name == "Read" and isinstance(inp, dict)
            and bool(RE_MEMORY.search(_norm(inp.get("file_path")))))


def _is_delegate(name):
    return isinstance(name, str) and (
        name in DELEGATE_TOOLS
        or (name.startswith("mcp__") and name.endswith(DELEGATE_MCP_SUFFIXES)))


def _bash_write(dg, inp, cwd):
    """True when delegation-gate would gate this Bash command as a project-file write --
    the same classifier, so 'a write' cannot drift between the two gates."""
    cmd = inp.get("command") if isinstance(inp, dict) else None
    if not isinstance(cmd, str) or cmd.strip() == dg.MARKER_COMMAND:
        return False
    return bool(dg._bash_needs_classification(cmd, cwd if isinstance(cwd, str) else None))


def read_run(uses, results, window, dg, cur_id):
    """Read-shaped main-session calls since the last reset, walking backwards. When the
    current call is already persisted (parallel siblings are written together), only the
    tool_uses BEFORE it are walked: a sibling persisted after it is not yet "before" it,
    whether it is a read (would over-count) or a dispatch (would launder the run).
    results[tid][4] marks a hook denial (the call never ran)."""
    if cur_id:
        for k, use in enumerate(uses):
            if use[3] == cur_id:
                uses = uses[:k]
                break
    run = 0
    for i, name, inp, tid in reversed(uses):
        r = results.get(tid) if tid else None
        denied = bool(r and r[4])
        if _is_delegate(name) or name in EDIT_TOOLS:
            # An errored Edit ("String not found") or a denied dispatch did not happen.
            if not r or not (r[1] or denied):
                break
            continue
        if denied or _memory_read(name, inp):
            continue  # neutral
        if is_read_shaped(name, inp):
            # ANY read segment counts, even beside a write: delegation-gate's classifier
            # finds POTENTIAL writes (`cat f; true || touch g`), which is no evidence that
            # an edit happened, so a mixed command can never escape or reset the run.
            run += 1
            continue
        if name == "Bash" and _bash_write(dg, inp, window[i].get("cwd")):
            # A PURE write (no read segment) resets. is_error on Bash is only a non-zero
            # exit -- the write may well have run (`sed -i ... && make test` failing) --
            # so only a hook denial cancels it.
            break
    return run


def _ordinal(n):
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def main():
    if os.environ.get("CLAUDE_READ_BUDGET", "").lower() == "off":
        allow("disabled via CLAUDE_READ_BUDGET=off")

    try:
        raw = sys.stdin.read()
    except Exception:
        allow("stdin unreadable")
    if not raw or not raw.strip():
        allow("empty stdin")
    try:
        payload = json.loads(raw)
    except Exception:
        allow("stdin not JSON")
    if not isinstance(payload, dict):
        allow("payload not an object")
    global _PARSED
    _PARSED = True

    # Rule 3: DELIBERATE divergence from delegation-gate.py (lines ~264-271), which needs
    # BOTH keys. Here EITHER non-empty agent_id OR agent_type counts as a subagent:
    # blocking a lane's reads (where bulk reading belongs) is worse than missing one
    # main-loop read if a main payload ever gains one of these keys.
    transcript = payload.get("transcript_path")
    agent_id = payload.get("agent_id")
    agent_type = payload.get("agent_type")
    if ((isinstance(agent_id, str) and agent_id)
            or (isinstance(agent_type, str) and agent_type)):
        allow("subagent invocation (agent_id or agent_type present)")
    if isinstance(transcript, str) and "/subagents/" in transcript:
        allow("subagent transcript path")

    tool = payload.get("tool_name")
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        tool_input = {}
    # A pure Bash write (not read-shaped, a project-file write per delegation-gate) is
    # never gated here, but it RESETS the read run. Its transcript record lands only after
    # it runs, so it is noted in the ledger now (see RESET NOTE below). That path is best
    # effort: it never blocks and never surfaces an error -- a lost note only errs toward
    # a false run block, which the transcript corrects once the write lands.
    reset_only = False
    if not is_read_shaped(tool, tool_input):
        if tool != "Bash" or not isinstance(transcript, str) or not os.path.isfile(transcript):
            allow(f"not read-shaped: {tool}")
        try:
            dg = _load_sibling()
            is_write = _bash_write(dg, tool_input, payload.get("cwd"))
        except Exception:
            allow("not read-shaped: Bash (write classification failed)")
        if not is_write:
            allow("not read-shaped: Bash")
        reset_only = True
        global _RESET_ONLY
        _RESET_ONLY = True
    # Every failure below is surfaced for a gated read; for a reset note it stays silent.
    fail = (lambda why: allow(f"reset note skipped: {why}")) if reset_only else inactive

    if transcript is None or transcript == "":
        allow("no transcript_path in payload")  # harness gave none: silent
    if not isinstance(transcript, str) or not os.path.isfile(transcript):
        inactive(f"transcript missing: {transcript!r}")

    if not reset_only:
        dg = _load_sibling()
    _content = dg._content

    try:
        with open(transcript, "r", errors="ignore") as fh:
            lines = fh.readlines()
    except Exception as exc:
        fail(f"transcript unreadable: {type(exc).__name__}: {exc}")
    records = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if isinstance(obj, dict):
            records.append(obj)
    if not records:
        fail(f"no parseable records in {transcript}")

    # Window start: boundary 1 is copied from delegation-gate.py main() lines ~313-344
    # (inline there, not importable) and its semantics MUST stay identical: skip
    # sidechain, non-string content, isMeta, and promptSource=="system" records carrying
    # a harness prefix. Boundaries 2 and 3 are a DELIBERATE divergence (DEFECT 4): this
    # gate's budget is per TASK, and a slash command or a Skill launch starts one.
    start = 0
    for i, rec in enumerate(records):
        if rec.get("isSidechain"):
            continue
        rtype = rec.get("type")
        content = _content(rec)
        # Boundary 2 (DEFECT 4): a slash-command invocation. Recognised regardless of
        # isMeta/promptSource (a real invocation carries either), but ONLY when the
        # record opens with the wrapper and does not open with a harness envelope --
        # belt-and-braces against forged content reaching a user record (see
        # RE_COMMAND_NAME).
        if rtype == "user" and isinstance(content, str):
            stripped = content.lstrip()
            if (RE_COMMAND_NAME.match(stripped)
                    and not any(stripped.startswith(h) for h in dg.HARNESS_PREFIXES)):
                start = i
                continue
        # Boundary 3 (DEFECT 4): the model launching a skill via the Skill tool. The
        # launch must have SUCCEEDED -- an errored/denied Skill call is not a task
        # boundary (same rule as the solo ":" marker below). NOTE, by explicit user
        # decision: the model emits this itself, so a skill launch resets the budget at
        # will. The byte and call caps still bind inside each window; the README records
        # this as a deliberate property.
        if rtype == "assistant" and isinstance(content, list):
            if any(isinstance(b, dict) and b.get("type") == "tool_use"
                   and b.get("name") == "Skill"
                   and _skill_ok(b.get("id"), i, records, _content) for b in content):
                start = i
            continue
        # Boundary 1: a genuine user message (identical to delegation-gate.py).
        if rtype != "user" or not isinstance(content, str):
            continue
        if rec.get("isMeta"):
            continue
        stripped = content.lstrip()
        if rec.get("promptSource") == "system" and any(
                stripped.startswith(p) for p in dg.HARNESS_PREFIXES):
            continue
        start = i
    window = records[start:]
    wkey = records[start].get("uuid")
    if not isinstance(wkey, str) or not wkey:
        wkey = f"idx:{start}"

    # One pass: main-session tool_uses, tool_results, solo tokens.
    uses = []          # (index, name, input, id)
    results = {}       # tool_use_id -> (index, is_error, length, is_gate_denial)
    solo = False
    for i, rec in enumerate(window):
        if rec.get("isSidechain"):
            continue
        content = _content(rec)
        if not isinstance(content, list):
            continue
        rtype = rec.get("type")
        for blk in content:
            if not isinstance(blk, dict):
                continue
            btype = blk.get("type")
            if rtype == "assistant" and btype == "text":
                text = blk.get("text")
                if isinstance(text, str) and dg.RE_SOLO.search(text):
                    solo = True
            elif rtype == "assistant" and btype == "tool_use":
                inp = blk.get("input") if isinstance(blk.get("input"), dict) else {}
                uses.append((i, blk.get("name"), inp, blk.get("id")))
            elif rtype == "user" and btype == "tool_result":
                tid = blk.get("tool_use_id")
                if tid and tid not in results:
                    text = _result_text(blk.get("content"))
                    results[tid] = (i, blk.get("is_error") is True, len(text),
                                    any(m in text for m in DENIAL_MARKERS),
                                    blk.get("is_error") is True
                                    and bool(RE_HOOK_DENIAL.match(text.lstrip())))

    # Re-read after edit: only paths a SUCCESSFUL edit touched.
    edited = set()
    for i, name, inp, tid in uses:
        if name not in EDIT_TOOLS:
            continue
        r = results.get(tid) if tid else None
        if r and r[0] > i and not r[1]:
            p = _norm(inp.get("file_path") or inp.get("notebook_path"))
            if p:
                edited.add(p)

    # Solo via the Bash ":" marker: same shape as delegation-gate.marker_found, but the
    # description must carry a SOLO token (a dispatching marker does not raise the budget).
    if not solo:
        for i, name, inp, tid in uses:
            if name != "Bash":
                continue
            cmd, desc = inp.get("command"), inp.get("description")
            if not isinstance(cmd, str) or cmd.strip() != dg.MARKER_COMMAND:
                continue
            if not isinstance(desc, str) or not dg.RE_SOLO.search(desc):
                continue
            r = results.get(tid) if tid else None
            if r and r[0] > i and not r[1]:
                solo = True
                break

    if solo:
        max_calls, max_bytes = SOLO_CALLS, SOLO_BYTES
    else:
        max_calls = _env_int("CLAUDE_READ_BUDGET_CALLS", DEFAULT_CALLS)
        max_bytes = _env_int("CLAUDE_READ_BUDGET_BYTES", DEFAULT_BYTES)
    tier = "solo tier" if solo else "default tier"

    if tool == "Read":
        big = oversized_read(tool_input, max_bytes)
        if big:
            p, size, est = big
            block(f"BLOCKED by read-budget-gate: {p} is {size} bytes and this Read would "
                  f"return ~{est} chars, over the {max_bytes}-char cap ({tier}). Pass "
                  f"offset/limit to read only the part you need, or dispatch "
                  f"claude-crew:claude-reader to digest it and use its conclusion.\n"
                  + ADVICE)

    if _memory_read(tool, tool_input):
        allow("memory-file read: exempt from the call count and the read run")

    # The other call-count exemptions (small file, re-read after edit, unstatable path)
    # still take part in the read run; they skip only the call and byte checks, as before.
    # A read-shaped call is always in the run, even when it also writes (see read_run).
    call_counted = not reset_only and not read_exempt(tool, tool_input, edited)
    run_counted = not reset_only
    max_run = _env_int("CLAUDE_READ_BUDGET_RUN", DEFAULT_RUN)

    cur_id = payload.get("tool_use_id")
    generated = not isinstance(cur_id, str) or not cur_id
    if generated:
        cur_id = "gen-" + uuid.uuid4().hex
    run_used = read_run(uses, results, window, dg, None if generated else cur_id)

    used_calls, used_bytes = 0, 0
    for i, name, inp, tid in uses:
        if not is_read_shaped(name, inp):
            continue
        r = results.get(tid) if tid else None
        if r and not r[3]:
            used_bytes += r[2]  # every read's output, except gate denials
        if read_exempt(name, inp, edited):
            continue
        if r and (r[1] or r[2] <= SMALL_RESULT_CHARS):
            continue  # errored, or small output: not a call
        used_calls += 1

    # Reservation ledger (parallel calls): serialize the decision under an flock.
    seen = {tid for _, _, _, tid in uses if tid}
    sig_counts = {}
    for _, name, inp, _ in uses:
        s = _sig(name, inp)
        sig_counts[s] = sig_counts.get(s, 0) + 1
    now = _now()

    def live(e):
        if not isinstance(e, dict) or not isinstance(e.get("tool_use_id"), str):
            return False
        ts = e.get("ts")
        # abs(): a clock that jumped backwards must not pin a reservation forever.
        if not isinstance(ts, (int, float)) or abs(now - ts) > RESERVATION_TTL:
            return False
        if e["tool_use_id"] in seen:
            return False  # landed: the transcript is authoritative
        sig, was = e.get("sig"), e.get("seen")
        if isinstance(sig, str) and isinstance(was, int) and sig_counts.get(sig, 0) > was:
            return False  # generated id: a matching call has landed since reservation
        return True

    try:
        base, lpath = _ledger_path(payload, transcript)
        os.makedirs(base, exist_ok=True)
        fd = os.open(lpath, os.O_RDWR | os.O_CREAT, 0o600)
        with os.fdopen(fd, "r+") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                data = json.loads(fh.read() or "{}")
            except ValueError:
                data = {}  # corrupt ledger: start over
            entries = data.get("entries") if isinstance(data, dict) else None
            if not isinstance(entries, list) or data.get("window") != wkey:
                entries = []  # prune other windows
            entries = [e for e in entries if live(e)]
            seq = data.get("seq") if isinstance(data, dict) else None
            seq = seq if isinstance(seq, int) and data.get("window") == wkey else 0
            # "call"/"run" say which limit a reservation holds a slot in; entries
            # written before the run existed lack both and were counted calls (reads).
            others = [e for e in entries if e["tool_use_id"] != cur_id]
            inflight = sum(1 for e in others if e.get("call", True) and not e.get("reset"))
            call_no = used_calls + inflight + 1
            # RESET NOTE (pure Bash write still in flight): everything before it -- the
            # transcript run and older run reservations -- is discarded; only run
            # reservations made after it count. "seq" orders reservations; one without a
            # seq predates the note. Once the write lands, the note is released like any
            # reservation and the transcript decides (a denied write then resets nothing).
            notes = [e.get("seq", 0) for e in others if e.get("reset")]
            after = max(notes) if notes else -1
            run_no = ((0 if notes else run_used)
                      + sum(1 for e in others if e.get("run", True) and not e.get("reset")
                            and (not notes or e.get("seq", 0) > after))
                      + 1)
            # One-call overdraft (DEFECT 2): charged normally, so a large overdraft
            # pushes used_calls past the cap and the next call hard-blocks.
            budget_ok = (not call_counted
                         or (call_no <= max_calls + OVERDRAFT_CALLS
                             and used_bytes < max_bytes))
            run_ok = not run_counted or run_no <= max_run
            ok = budget_ok and run_ok
            if ok and not any(e["tool_use_id"] == cur_id for e in entries):
                seq += 1
                entry = {"tool_use_id": cur_id, "bytes_unknown": True, "ts": now,
                         "call": call_counted, "run": run_counted, "seq": seq}
                if reset_only:
                    entry["reset"] = True
                if generated:
                    s = _sig(tool, tool_input)
                    entry.update(sig=s, seen=sig_counts.get(s, 0))
                entries.append(entry)
            fh.seek(0)
            fh.truncate()
            json.dump({"window": wkey, "entries": entries, "seq": seq}, fh)
            fh.flush()
    except OSError as exc:
        fail(f"ledger I/O failed: {type(exc).__name__}: {exc}")

    if reset_only:
        allow("pure Bash write: read run reset noted")

    if ok:
        allow(f"within budget: call {call_no}/{max_calls}, {used_bytes}/{max_bytes} chars, "
              f"run {run_no}/{max_run}")

    if not run_ok:
        block(
            f"BLOCKED by read-budget-gate: {_ordinal(run_no)} read-only call in a row — "
            f"dispatch claude-crew:claude-scout (search) or claude-crew:claude-reader "
            f"(digest), or declare solo: D<n> and edit. At most {max_run} read-only calls "
            f"may run back to back ({run_no - 1} since the last edit, dispatch or task "
            f"boundary, {run_no - 1 - run_used} of them in flight). A `solo: D<n>` "
            f"classification does not lift this limit; an edit (Edit/Write or a Bash "
            f"command that only writes), an Agent/Task or MCP delegate dispatch, a Skill "
            f"launch, a slash command or a new user message resets it. If the gate is "
            f"wrong here, ask "
            f"the user to relaunch with CLAUDE_READ_BUDGET=off."
        )

    over_bytes = used_bytes >= max_bytes
    why = (f"{used_bytes} of {max_bytes} characters of read output already used"
           if over_bytes else
           f"the {max_calls}-call cap and its {OVERDRAFT_CALLS}-call overdraft are both "
           f"spent ({used_bytes} of {max_bytes} characters used)")
    block(
        f"BLOCKED by read-budget-gate: this would be read call {call_no} of {max_calls} "
        f"({tier}; {inflight} in flight); {why} since the last task boundary.\n" + ADVICE
    )


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:  # Rule 1: fail open, always -- but surfaced once parsed
        if _PARSED and not _RESET_ONLY:
            print(f"read-budget-gate: internal error, gate inactive: "
                  f"{type(exc).__name__}: {exc}", file=sys.stderr)
            sys.exit(1)
        sys.exit(0)
