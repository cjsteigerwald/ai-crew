#!/usr/bin/env python3
"""PreToolUse gate on PR merges: a merge runs only when the owner authorized it.

Fires on Bash and T3's mcp__t3-code__pull_request_merge. There is no shell parser.

Bash may merge in exactly ONE form. The whole command (leading and trailing blanks
stripped) must match CANONICAL: single spaces, no other characters, flags in this order:

    [cd PATH && ]gh pr merge N -R owner/repo [--merge|--squash|--rebase]
                 [--match-head-commit <40 hex>] [--delete-branch]

PATH is absolute (`/...`) or home-relative (`~/...`).

Every other Bash command that mentions a merge is denied, owner authorization or not. A
command "mentions a merge" when its decoded text (backslash-newline removed; numeric
escapes `\\xHH`, `\\0nnn`, `\\nnn`, `\\uHHHH`, `\\UHHHHHHHH`, `%HH` decoded; the characters
' " ` \\ and $ dropped; lower-cased; gh's read-only fields mergeable, mergedAt, mergedBy,
mergeCommit, mergeStateStatus, autoMergeRequest dropped from `--json` lists, and
`--state merged` / `-s merged` dropped) holds the word `gh` and a word starting with `merge`, or
`graphql`, `mergepullrequest`, `enablepullrequestautomerge`, `pulls/` with `/merge`, or
`automerge`; or when it names `gh` or `merge` and has an unquoted brace expansion
(`{a,b}`, `{a..b}`). Accepted false positives: `git merge main && gh pr view 5`, grep for
merge text, `gh api graphql` reads. That is the price of a gate that shell syntax cannot fool.

Threat model: this stops cooperating agents from merging by mistake or by misreading the
owner. It is not a sandbox. Out of scope: text assembled at runtime (`p=mer; gh pr
${p}ge`, brace expansions that build both `gh` and `merge`), scripts on disk, `gh`
aliases made earlier, curl, and pushes to the default branch. GitHub Enterprise hosts are
not supported: `-R` takes owner/repo only and the CI check uses gh's default host.

The T3 tool needs an integer `number`, an explicit `repository` (owner/repo) and no `stack`.

Authorization comes from the owner's LATEST genuine message or dialog answer. Whether a
record is the owner is decided from its fields (`origin.kind`, `turnOrigin`,
`promptSource`, the meta/sidechain flags, tool-result blocks); text prefixes are an extra
exclusion only where the fields cannot tell (T3 writes an owner-typed message, a message
another agent sent, a scheduled task's prompt and its wake notices with identical fields).
Unless its fields mark it human, a record whose text starts with `[T3 Code: ` or an
automated harness tag (`<system-reminder>`, `<local-command`, `<task-notification>`)
neither authorizes nor revokes. Any other record whose text starts with `<` (`!` command
output, pasted content, a slash command with arguments) authorizes nothing but revokes,
whatever its fields say. Known limit:
an owner message that begins with text copied from a PR-watch notice is read as a notice
and does not revoke; notices must not revoke, or `when green` would end when CI finishes.

The approval grammar (typed refs, `when green`, bare approvals and the offer whose last
line, `Ready to merge: ...`, a bare approval binds to) is described once, in README.md
§ "PR merges"; the functions below point there. An AskUserQuestion answer authorizes
nothing, so it revokes: a model can answer a dialog through `t3_pending_request respond`
with fields identical to the owner's. Results of other tools are skipped.

A message sent while the agent's turn is running never counts: the harness records it
without a sender, so it could be another agent's report. The owner resends it after the
turn ends.

Per merge: no authorization for the PR number -> deny; an authorization naming a repo
must equal the merge's repo; `when green` -> `gh pr checks N -R owner/repo --required`
(else all checks), run in the `cd` directory or the hook cwd, needs at least one check and
every bucket pass or skipping.

Unlike the other crew gates this one fails CLOSED for a merge-related call (any error
denies) and fails open for everything else. No off switch.
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from typing import Optional

GATE = "merge-gate"
T3_MERGE_TOOL = "mcp__t3-code__pull_request_merge"
# A user-role record T3 itself wrote on someone else's behalf: another agent's message, a
# scheduled task's prompt, a note that a message came through T3's tools. Never the owner.
T3_NOTE_PREFIX = "[T3 Code: "
# An owner-side record that starts with a tag (`<bash-stdout>` from a `!` command,
# `<pasted_content>`, `<command-message>` of a slash command) authorizes nothing but still
# revokes. A real `<bash-stdout>` record carries turnOrigin "human", so this applies
# whatever the fields say. Automated tags (delegation-gate's HARNESS_PREFIXES) on a
# non-human record are skipped entirely.
TAGGED_RECORD_PREFIX = "<"
# T3's PR-watch notice: `Update on pull request #N (URL), which T3 Code is watching for you`.
# Matched by shape, not by the bare prefix, so an owner message that merely starts with
# "Update on pull request #74" is still the owner.
RE_PR_WATCH_NOTICE = re.compile(
    r"Update on pull request #\d+ \([^)\s]*\), which T3 Code is watching for you")
CHECKS_TIMEOUT_SECONDS = 10
GREEN_BUCKETS = frozenset(("pass", "skipping"))

# Absolute or home-relative only: a relative path, `-` or `~user` could resolve in bash
# (CDPATH, OLDPWD, another home) to a directory other than the one CI is checked in.
_PATH = r"(?:/|~/)[A-Za-z0-9_./~-]*"
_NAME = r"[A-Za-z0-9_.-]+"
CANONICAL = re.compile(
    rf"(?:cd (?P<path>{_PATH}) && )?gh pr merge (?P<pr>[1-9][0-9]{{0,6}}) "
    rf"-R (?P<repo>{_NAME}/{_NAME})"
    r"(?: --(?:merge|squash|rebase))?(?: --match-head-commit [0-9a-f]{40})?"
    r"(?: --delete-branch)?")
RE_REPO = re.compile(rf"{_NAME}/{_NAME}")

# ANSI-C / printf %b numeric escapes and URL percent-escapes, decoded to their character.
RE_NUMERIC_ESCAPE = re.compile(
    r"\\x(?P<x>[0-9a-fA-F]{1,2})|\\0(?P<o0>[0-7]{1,3})|\\(?P<o>[0-7]{3})"
    r"|\\u(?P<u>[0-9a-fA-F]{1,4})|\\U(?P<U>[0-9a-fA-F]{1,8})|%(?P<pct>[0-9a-fA-F]{2})")
ESCAPE_BASES = (("x", 16), ("o0", 8), ("o", 8), ("u", 16), ("U", 16), ("pct", 16))
# Read-only gh output that names merges: these JSON fields and the merged-state filter are
# dropped before the merge scan, so `gh pr view N --json state,mergeCommit` passes.
READ_ONLY_FIELDS = frozenset(("mergeable", "mergedat", "mergedby", "mergecommit",
                              "mergestatestatus", "automergerequest"))
RE_JSON_FIELDS = re.compile(r"(?<!\S)--json[ =]([a-z0-9_,]+)(?!\S)")
RE_MERGED_STATE = re.compile(r"(?<!\S)(?:--state|-s)[ =]merged(?!\S)")
# Backslash escapes and quoted strings, in bash's left-to-right order; what is left is the
# text bash would brace-expand.
RE_SHELL_QUOTED = re.compile(r"\\.|'[^']*'|\"(?:[^\"\\]|\\.)*\"", re.S)
RE_BRACE_EXPANSION = re.compile(r"(?<!\$)\{[^{}\s]*(?:,|\.\.)[^{}\s]*\}")
RE_GH = re.compile(r"\bgh\b")
RE_MERGE_WORD = re.compile(r"\bmerge")
MERGE_MARKERS = ("graphql", "mergepullrequest", "enablepullrequestautomerge", "automerge")

# The one PR ref pattern. The number is 1-9 ASCII digits, so a huge number is a clean
# non-match rather than an int() error. Owner lines take the short form; a Ready line also
# takes a github.com pull URL. Read refs through ref_of(), by group name.
_PR = r"[0-9]{1,9}"
_SHORT_REF = rf"(?:(?P<repo>{_NAME}/{_NAME}))?#(?P<pr>{_PR})"
_URL_REF = rf"https://github\.com/(?P<url_repo>{_NAME}/{_NAME})/pull/(?P<url_pr>{_PR})"


def _unnamed(pattern):
    """`pattern` with its named groups made plain, so it can repeat inside another one."""
    return re.sub(r"\(\?P<\w+>", "(?:", pattern)


RE_AUTH_REF = re.compile(_SHORT_REF)
RE_READY_REF = re.compile(rf"{_URL_REF}|{_SHORT_REF}")

ASK_TOOL = "AskUserQuestion"
SEND_TO_USER_TOOL = "mcp__t3-code__send_to_user"
# The agent's offer a bare approval binds to (README.md § "PR merges", Bare approval).
# Matched against the line with its trailing blanks stripped. Each blank run is followed by
# a fixed token (`,`, `and`, `.`, a ref), so no two runs can split the same blanks and the
# match runs in linear time (S3-1).
_READY_SEP = r"[ \t]*,[ \t]*(?:and[ \t]+)?|[ \t]+and[ \t]+"
_ANY_REF = _unnamed(RE_READY_REF.pattern)
RE_READY_LINE = re.compile(
    rf"Ready to merge:[ \t]*(?:{_ANY_REF})(?:(?:{_READY_SEP})(?:{_ANY_REF}))*(?:[ \t]*\.)?")
# Any raw HTML, comment, declaration or processing-instruction marker.
RE_HTML_MARKER = re.compile(r"<(?:[^\W\d_]|[!/?])")
FENCE_MARKERS = ("```", "~~~")

# `promptSource` values the harness sets on a message a person typed.
HUMAN_PROMPT_SOURCES = frozenset(("typed", "suggestion_accepted"))

BASH_FORM_MESSAGE = (
    "Bash may only merge with the exact form `gh pr merge N -R owner/repo "
    "[--merge|--squash|--rebase] [--match-head-commit SHA] [--delete-branch]`, optionally "
    "after `cd PATH && `; this command mentions a merge in another form, so it is "
    "blocked. Search with the Grep tool instead of Bash for text that mentions merges.")


@dataclass
class MergeRef:
    repo: str                      # "owner/name"
    pr: int
    cwd: Optional[str] = None      # directory `gh pr checks` runs in


@dataclass
class Auth:
    repo: Optional[str]            # lower-cased "owner/name" or None
    pr: int
    when_green: bool


@dataclass
class Bare:
    """An owner approval that names no PR; owner_auths binds it to the agent's offer."""
    when_green: bool


class Denied(Exception):
    """A merge-related call that is not allowed; the message is the reason."""


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": f"{GATE}: {reason}"}}))
    return 0


# --- Sibling gates (shared helpers, never copied) ----------------------------------------


def _load_sibling(filename):
    """Each crew gate guards main() by __name__, so exec is inert."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
    spec = importlib.util.spec_from_file_location(filename[:-3].replace("-", "_"), path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Siblings:
    """delegation-gate: record content. coordinator-gate: the
    not-genuine record flags and wake prefixes. lane-model-gate: the backward reader."""

    def __init__(self):
        self.dg = _load_sibling("delegation-gate.py")
        self.cg = _load_sibling("coordinator-gate.py")
        self.lm = _load_sibling("lane-model-gate.py")


# --- Classification ---------------------------------------------------------------------


def _numeric_escape(m):
    for name, base in ESCAPE_BASES:
        if m.group(name):
            try:
                return chr(int(m.group(name), base))
            except ValueError:
                return m.group(0)
    return m.group(0)


def decode(text):
    """Text for marker detection, lower-cased: backslash-newline removed, numeric escapes
    (`\\xHH`, `\\0nnn`, `\\nnn`, `\\uHHHH`, `\\UHHHHHHHH`, `%HH`) decoded, then quote
    characters, backslashes and `$` dropped (so `g$""h` and `$'merge'` read as `gh` and
    `merge`)."""
    text = text.replace("\\\r\n", "").replace("\\\n", "")
    text = RE_NUMERIC_ESCAPE.sub(_numeric_escape, text)
    return text.translate({ord(c): None for c in "'\"`\\$"}).lower()


def drop_read_only(decoded):
    """Decoded text without gh's read-only merge fields in `--json` lists and without a
    `--state merged` / `-s merged` filter."""
    def fields(m):
        kept = [f for f in m.group(1).split(",") if f not in READ_ONLY_FIELDS]
        return "--json " + ",".join(kept)
    return RE_MERGED_STATE.sub(" ", RE_JSON_FIELDS.sub(fields, decoded))


def brace_built(command, decoded):
    """Unquoted brace expansion (`{a,b}`, `{a..b}`) in a command that names gh or merge:
    bash could assemble a merge from it that no text check sees."""
    return bool((RE_GH.search(decoded) or "merge" in decoded)
                and RE_BRACE_EXPANSION.search(RE_SHELL_QUOTED.sub("x", command)))


def mentions_merge(decoded):
    return (bool(RE_GH.search(decoded) and RE_MERGE_WORD.search(decoded))
            or any(m in decoded for m in MERGE_MARKERS)
            or ("pulls/" in decoded and "/merge" in decoded))


def worth_scanning(text):
    decoded = decode(text)
    return "merge" in decoded or "graphql" in decoded or brace_built(text, decoded)


def classify_bash(command, cwd):
    """[MergeRef] for the canonical merge, [] for a command that mentions no merge; raises
    Denied for any other command that does."""
    m = CANONICAL.fullmatch(command.strip(" \t\n"))
    if m:
        base = cwd or os.getcwd()
        if m.group("path"):
            base = os.path.normpath(os.path.join(base, os.path.expanduser(m.group("path"))))
        return [MergeRef(m.group("repo"), int(m.group("pr")), cwd=base)]
    decoded = decode(command)
    # The brace check sees the full text, so a read-only field cannot hide `merge` from it.
    if mentions_merge(drop_read_only(decoded)) or brace_built(command, decoded):
        raise Denied(BASH_FORM_MESSAGE)
    return []


def classify_t3(ti, cwd):
    ti = ti if isinstance(ti, dict) else {}
    number, repo = ti.get("number"), ti.get("repository")
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise Denied("the merge tool needs an integer `number`")
    if ti.get("stack"):
        raise Denied("stack merges are not authorized; merge PRs one at a time, naming "
                     "each number, once the owner replied `merge #N`")
    if not isinstance(repo, str) or not RE_REPO.fullmatch(repo):
        raise Denied("pass repository explicitly as owner/repo")
    return [MergeRef(repo, number, cwd=cwd)]


# --- Authorization ----------------------------------------------------------------------


# A ref token is not glued to a word, `#`, `/` or `.` on either side (`pr#93`, `#93abc`,
# `95.5` are not refs) and holds at most 9 digits. The `#` is optional on an owner line:
# `merge 95` names #95 just as `merge #95` does: _auth_tokens rewrites a bare number that
# matched here (group `num`) to `#95`. Digits that fail the lookarounds (`pr95`,
# `1234567890`) fall to `\S` one character at a time and are never refs. A bare number
# has no leading 0 and is not joined to another number by a glued `,` `+` `&`
# (`1,000`, `95+1` name nothing).
RE_AUTH_TOKEN = re.compile(
    rf"(?<![\w#/.])(?:{_unnamed(_SHORT_REF)}(?![#\w/.])"
    r"|(?<![0-9][,+&])(?P<num>[1-9][0-9]{0,8})(?![#\w/.]|[,+&][0-9]))"
    r"|[a-z]+|[,&+]|\S")
AUTH_CONNECTORS = frozenset((",", "and", "&", "+", "then"))
# Skipped right after each `merge` that refs follow; the longest match wins.
REF_FILLERS = (("pull", "request", "number"), ("pull", "request"), ("pr", "number"),
               ("pr",), ("number",))
# What may follow a bare `merge` (no ref) on a line of its own.
BARE_OBJECTS = frozenset(((), ("it",), ("prs",), ("them",), ("all",), ("the", "prs"),
                          ("pull", "request"), ("pr",)))
# One leading word dropped from an owner line before the grammar applies:
# `please merge 95`, `yes, merge #95`, `ok merge`, `go ahead and merge`.
RE_LEAD_WORDS = re.compile(r"^(?:please|yes|ok|okay|go ahead(?: and)?)\b[\s,]*")
# Whole-line synonyms of a bare `merge`.
BARE_SYNONYMS = frozenset(("do the merge",))


def ref_of(m):
    """(lower-cased repo or None, pr) of a RE_AUTH_REF or RE_READY_REF match."""
    names = m.groupdict()
    repo = names.get("url_repo") or names.get("repo")
    return (repo.lower() if repo else None), int(names.get("url_pr") or names["pr"])


def _lines(text):
    """`text` split on `\\n` only (never splitlines(): U+2028, form feeds and the like do
    not start a line), each line's trailing `\\r` stripped."""
    return [ln.rstrip("\r") for ln in text.split("\n")]


def _blank(line):
    return not line.strip(" \t")


def _has_fence(lines):
    return any(ln.lstrip().startswith(FENCE_MARKERS) for ln in lines)


def _line_auths(line):
    """[Auth, ...] or [Bare] for one plain line, or [] when any word is unknown. The
    grammar is in README.md § "PR merges"."""
    s = RE_LEAD_WORDS.sub("", re.sub(r"[.!]$", "", line.strip().lower()))
    for synonym in BARE_SYNONYMS:
        if s == synonym or s == synonym + " when green":
            s = "merge" + s[len(synonym):]
    tokens = ["#" + m.group("num") if m.group("num") else m.group(0)
              for m in RE_AUTH_TOKEN.finditer(s)]
    if not re.match(r"merge(?:\s|$)", s) or not tokens or tokens[0] != "merge":
        return []
    rest = tokens[1:]
    green = rest[-2:] == ["when", "green"]
    if tuple(rest[:-2] if green else rest) in BARE_OBJECTS:
        return [Bare(green)]
    out, i, n = [], 1, len(tokens)
    while True:
        i += next((len(f) for f in REF_FILLERS if tuple(tokens[i:i + len(f)]) == f), 0)
        refs, end = [], i
        while i < n:
            r = RE_AUTH_REF.fullmatch(tokens[i])
            if r:
                refs.append(ref_of(r))
                i += 1
                end = i
            elif refs and tokens[i] in AUTH_CONNECTORS:
                i += 1
            else:
                break
        if not refs:
            return []
        i = end                       # a connector run counts only if a `merge` follows
        green = tokens[i:i + 2] == ["when", "green"]
        i += 2 if green else 0
        out.extend(Auth(repo, pr, green) for repo, pr in refs)
        if i == n:
            return out
        while i < n and tokens[i] in AUTH_CONNECTORS:
            i += 1
        if i >= n or tokens[i] != "merge":
            return []
        i += 1


def parse_auths(text):
    """Auth and Bare values on the plain lines of an owner message; the rules are in
    README.md § "PR merges"."""
    lines = _lines(text)
    if _has_fence(lines):
        return []
    out = []
    for ln in lines:
        if ln and not ln[0].isspace() and not ln.startswith(">"):
            out.extend(_line_auths(ln))
    if sum(not _blank(ln) for ln in lines) > 1:
        out = [a for a in out if not isinstance(a, Bare)]   # a bare approval stands alone
    return out


def _blocks(rec, sib):
    content = sib.dg._content(rec)
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _is_text(block):
    return block.get("type") == "text" and isinstance(block.get("text"), str)


def _is_result(block):
    return block.get("type") == "tool_result"


def _texts(blocks):
    return [b["text"] for b in blocks if _is_text(b)]


def _record_texts(rec, sib):
    """The texts of one record: its plain-string content (none when empty), else the
    text of each of its text blocks."""
    content = sib.dg._content(rec)
    if isinstance(content, str):
        return [content] if content else []
    return _texts(_blocks(rec, sib))


def _genuine(rec, sib):
    return not any(rec.get(f) for f in sib.cg.NOT_GENUINE_FLAGS)


def _record_text(rec, sib):
    """The text of a plain-string or non-empty block record, or None for any other
    content and for a record with any tool_result block (id or not: fail closed)."""
    content = sib.dg._content(rec)
    if isinstance(content, str):
        return content
    blocks = _blocks(rec, sib)
    if not isinstance(content, list) or not content or any(map(_is_result, blocks)):
        return None
    return "\n".join(_texts(blocks))


def owner_text(rec, sib):
    """Text of a record that is the owner's message, or None.

    Decided from record fields. A human origin (`origin.kind` / `turnOrigin` "human", or
    `promptSource` "typed") IS the owner whatever the text says. Excluded by field: the
    meta/sidechain/summary flags, `promptSource` "system" (and any value we do not know),
    an `origin.kind` other than human (peer, observer, task-notification, ...) and a
    `turnOrigin` other than human/sdk (task_notification, peer, scheduled). T3 writes an
    owner-typed message, a message another agent sent through t3_thread_send, a
    delegated-task report and a PR-watch notice with the same fields (`promptSource` sdk,
    `turnOrigin` sdk, no origin), so there only the text can tell, and the exclusions
    below are text checks: T3's `[T3 Code: ` note prefix, the automated harness tags, T3's
    wake prefixes and the shape of its PR-watch notice. Any other tagged record
    (`<bash-stdout>`, `<pasted_content>`, `<command-message>`, ...) returns "" whatever
    its fields: it authorizes nothing but revokes. `!` command output carries turnOrigin
    "human", so this check cannot sit behind the human-origin fields."""
    if rec.get("type") != "user" or not _genuine(rec, sib):
        return None
    origin = rec.get("origin")
    kind = origin.get("kind") if isinstance(origin, dict) else None
    turn_origin, source = rec.get("turnOrigin"), rec.get("promptSource")
    if kind not in (None, "human") or turn_origin not in ("human", "sdk", None):
        return None
    if source is not None and source not in HUMAN_PROMPT_SOURCES and source != "sdk":
        return None
    text = _record_text(rec, sib)
    if text is None:
        return None
    head = text.lstrip()
    if not (kind == "human" or turn_origin == "human" or source in HUMAN_PROMPT_SOURCES):
        if head.startswith(T3_NOTE_PREFIX) or head.startswith(tuple(sib.dg.HARNESS_PREFIXES)):
            return None
        first = next((ln.strip() for ln in _lines(text) if ln.strip()), "")
        wake = tuple(p for p in sib.cg.T3_WAKE_PREFIXES
                     if not p.startswith("Update on pull request #"))
        if first.startswith(wake) or RE_PR_WATCH_NOTICE.match(first):
            return None
    if head.startswith(TAGGED_RECORD_PREFIX):
        return ""        # the owner's side, but tagged: authorizes nothing, still revokes
    return text


def _records_backward(path, sib):
    for line in sib.lm._lines_backward(path):
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            yield rec


def _message_id(rec):
    mid = rec["message"].get("id") if isinstance(rec.get("message"), dict) else None
    return mid if isinstance(mid, str) else None


def _sent_message(block):
    """The `message` of a send_to_user tool call, else None."""
    ti = block.get("input")
    if (block.get("type") == "tool_use" and block.get("name") == SEND_TO_USER_TOOL
            and isinstance(ti, dict) and isinstance(ti.get("message"), str)):
        return ti["message"]
    return None


def ready_refs(message):
    """(repo or None, pr) for each ref on the Ready line that ends the offer `message`, or
    [] when the offer binds nothing. The rules are in README.md § "PR merges", Bare
    approval."""
    lines = _lines(message)
    if RE_HTML_MARKER.search(message) or _has_fence(lines):
        return []
    filled = [i for i, ln in enumerate(lines) if not _blank(ln)]
    if not filled:
        return []
    last = filled[-1]
    if len(filled) > 1 and filled[-2] == last - 1:
        return []                                  # not its own paragraph
    line = lines[last].rstrip(" \t")
    if not RE_READY_LINE.fullmatch(line):
        return []
    return [ref_of(m) for m in RE_READY_REF.finditer(line)]


def _results(blocks):
    """The tool_result blocks the walk can match to a call: those with a string id."""
    return [b for b in blocks if _is_result(b) and isinstance(b.get("tool_use_id"), str)]


def _asks(blocks):
    return any(b.get("type") == "tool_use" and b.get("name") == ASK_TOOL for b in blocks)


def _has_text(block):
    return _is_text(block) and bool(block["text"].strip())


# Where a genuine tool result lies: newer than the owner's message, or between the offer
# and the owner's message.
NEWER_THAN_OWNER = "owner"
NEWER_THAN_OFFER = "offer"


class _Walk:
    """The transcript read backward once; owner_auths' phases share it. A phase files the
    tool results it passes under a place; when the walk later reaches the call a filed
    result answers, an AskUserQuestion call adds that place to `asked`. Records that
    _offer_message reads past the offer are never filed (it says why); the walk still
    matches the calls in them."""

    def __init__(self, path, sib):
        self.sib, self._recs = sib, _records_backward(path, sib)
        self.pending = {}         # tool_use id -> place of its result
        self.errored = set()      # tool_use ids whose result is an error
        self.asked = set()        # places holding an AskUserQuestion answer

    def __iter__(self):
        return self

    def __next__(self):
        rec = next(self._recs)
        blocks = _blocks(rec, self.sib)
        if rec.get("type") == "assistant":
            for b in blocks:
                uid = b.get("id")
                if b.get("type") == "tool_use" and isinstance(uid, str) and uid in self.pending:
                    place = self.pending.pop(uid)
                    if b.get("name") == ASK_TOOL:
                        self.asked.add(place)
        return rec, blocks

    def file(self, blocks, place):
        """Files the tool results of any record, genuine or not: a filed result can only
        revoke or void (an AskUserQuestion answer, an errored send_to_user), never approve,
        so filing more is fail closed."""
        for b in _results(blocks):
            self.pending[b["tool_use_id"]] = place
            if b.get("is_error") is True:
                self.errored.add(b["tool_use_id"])

    def settle(self, places):
        """Read on until no result filed under `places` waits for its call."""
        while not places.isdisjoint(self.pending.values()):
            if next(self, None) is None:
                return


def _owner_message(walk):
    """parse_auths of the owner's latest genuine message, or None when there is none."""
    for rec, blocks in walk:
        walk.file(blocks, NEWER_THAN_OWNER)
        text = owner_text(rec, walk.sib)
        if text is not None:
            return parse_auths(text)
    return None


def _offer(walk):
    """The text of the agent's offer before the owner's message, or None when there is
    none or it binds nothing (README.md § "PR merges", Bare approval)."""
    for rec, blocks in walk:
        walk.file(blocks, NEWER_THAN_OFFER)
        if rec.get("type") != "assistant":
            if owner_text(rec, walk.sib) is not None:
                return None                    # an earlier owner message: no offer since
            continue
        if not _genuine(rec, walk.sib):
            continue
        if _asks(blocks):
            return None                        # A-8 / A-11
        content = walk.sib.dg._content(rec)
        if isinstance(content, str) and content:
            return _offer_message(walk, rec)            # a plain-string message (K1)
        for b in reversed(blocks):
            sent = _sent_message(b)
            if sent is not None:
                if b.get("id") in walk.errored or _offer_message(walk, rec) is None:
                    return None
                return sent
            if _has_text(b):
                return _offer_message(walk, rec)
    return None


def _offer_message(walk, rec):
    """The offer whose newest record is `rec`, or None when its message holds an
    AskUserQuestion call (A-8). The offer is every text of the consecutive genuine agent
    records sharing `rec`'s message id, each its own paragraph (A-4). The send_to_user
    caller in `_offer` uses only the None result (the A-8 Ask check) and discards the text.

    The older records of that message are looked for past any record that is not a genuine
    agent record (tool results, system or non-genuine records, owner messages included) up
    to the first genuine agent record of another message: an Ask call in any of them voids
    the offer, but text after such a gap is not collected. The results in records read here are not filed: they are older than
    the offer, so an Ask they answer was answered before it."""
    collected = _record_texts(rec, walk.sib)
    mid, consecutive = _message_id(rec), True
    while mid is not None:
        older = next(walk, None)
        if older is None:
            break
        rec, blocks = older
        if rec.get("type") != "assistant" or not _genuine(rec, walk.sib):
            consecutive = False
            continue
        if _message_id(rec) != mid:
            break
        if _asks(blocks):
            return None
        if consecutive:
            collected[:0] = _record_texts(rec, walk.sib)
    return "\n\n".join(collected)


def owner_auths(transcript_path, sib):
    """Authorizations from the owner's latest interaction (none when there is none).

    Phases over one backward walk: the owner's latest genuine message; for a bare approval,
    the agent's offer before it; then the calls of the tool results passed on the way, so
    an AskUserQuestion answered after the owner's message revokes everything and one
    answered after the offer voids it. README.md § "PR merges" has the rules."""
    if not isinstance(transcript_path, str) or not os.path.isfile(transcript_path):
        return []
    walk = _Walk(transcript_path, sib)
    found = _owner_message(walk)
    if found is None:
        return []
    bare = [a for a in found if isinstance(a, Bare)]
    offer = _offer(walk) if bare else None
    walk.settle({NEWER_THAN_OWNER} | ({NEWER_THAN_OFFER} if offer else set()))
    if NEWER_THAN_OWNER in walk.asked:
        return []
    refs = ready_refs(offer) if offer and NEWER_THAN_OFFER not in walk.asked else []
    return ([a for a in found if isinstance(a, Auth)]
            + [Auth(repo, pr, b.when_green) for b in bare for repo, pr in refs])


# --- Decision ---------------------------------------------------------------------------


def _run_gh(cmd, cwd):
    """(completed process, error message): `gh` run in cwd with a timeout."""
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                              timeout=CHECKS_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return None, f"`{' '.join(cmd[:3])}` timed out after {CHECKS_TIMEOUT_SECONDS}s; retry"
    except OSError as exc:
        return None, f"could not run `{' '.join(cmd[:3])}`: {exc}"
    return proc, None


def _parse_checks(stdout):
    try:
        data = json.loads(stdout)
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    return [c for c in data if isinstance(c, dict)]


def ci_problem(ref, repo):
    """None when CI is green; otherwise why it is not."""
    base = ["gh", "pr", "checks", str(ref.pr), "-R", repo]
    cwd = ref.cwd
    if cwd and not os.path.isdir(cwd):
        return f"the directory {cwd} does not exist, so CI cannot be checked there"
    for required in (True, False):
        cmd = base + (["--required"] if required else []) + ["--json", "name,bucket"]
        proc, err = _run_gh(cmd, cwd)
        if err:
            return err
        checks = _parse_checks(proc.stdout)
        if checks is None:
            msg = (proc.stderr or proc.stdout or "").strip()
            if required and "no required checks" in msg.lower():
                continue
            return f"`gh pr checks` failed: {msg[:300] or f'exit {proc.returncode}'}"
        if not checks:
            if required:
                continue
            return f"no CI checks reported for #{ref.pr}; wait and retry"
        bad = [f"{c.get('name', '?')} ({c.get('bucket', '?')})"
               for c in checks if c.get("bucket") not in GREEN_BUCKETS]
        if bad:
            return "CI not green yet; wait and retry: " + ", ".join(bad)
        return None
    return f"no CI checks reported for #{ref.pr}; wait and retry"


def problem(ref, auths):
    """Why this merge is not authorized, or None."""
    same = [a for a in auths if a.pr == ref.pr]
    if not same:
        return (f"owner has not authorized merging #{ref.pr} in this thread; ask them to "
                f"type `merge {ref.pr}` (or `merge {ref.pr} when green`) as its own "
                f"message after your turn ends. The other forms, and the `Ready to merge:` "
                f"line a bare `merge` binds to, are in crew-gates README.md § \"PR merges\".")
    fits = [a for a in same if a.repo is None or a.repo == ref.repo.lower()]
    if not fits:
        named = ", ".join(sorted({a.repo for a in same}))
        return (f"the owner authorized #{ref.pr} on {named}, but this call's repo is "
                f"{ref.repo}")
    if any(not a.when_green for a in fits):
        return None
    return ci_problem(ref, ref.repo)


def run(raw):
    payload = json.loads(raw)
    tool, ti = payload.get("tool_name"), payload.get("tool_input")
    cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else None
    try:
        if tool == T3_MERGE_TOOL:
            refs = classify_t3(ti, cwd)
        elif tool == "Bash" and isinstance(ti, dict) and isinstance(ti.get("command"), str):
            refs = classify_bash(ti["command"], cwd)
        else:
            return 0
        if not refs:
            return 0
        auths = owner_auths(payload.get("transcript_path"), Siblings())
        reasons = []
        for ref in refs:
            why = problem(ref, auths)
            if why and why not in reasons:
                reasons.append(why)
    except Denied as exc:
        return deny(str(exc))
    except Exception as exc:                   # a merge: fail closed
        return deny(f"merge-gate internal error: {exc}")
    return deny("; ".join(reasons)) if reasons else 0


def _scan_text(raw):
    """The text the fast exit looks at: a Bash call's command (so JSON escapes cannot
    hide a word), else the raw payload."""
    try:
        payload = json.loads(raw)
        ti = payload.get("tool_input")
        if payload.get("tool_name") == T3_MERGE_TOOL:
            return "merge"
        if payload.get("tool_name") == "Bash" and isinstance(ti, dict) and isinstance(
                ti.get("command"), str):
            return ti["command"]
    except (ValueError, AttributeError):
        pass
    return raw


def main():
    raw = sys.stdin.read()
    try:
        if not worth_scanning(_scan_text(raw)):
            return 0
        return run(raw)
    except Exception as exc:
        # Fail closed only when the call looks like a merge.
        if T3_MERGE_TOOL in raw or "merge" in raw.lower() or "graphql" in raw.lower():
            return deny(f"merge-gate internal error: {exc}")
        sys.stderr.write(f"{GATE}: internal error, gate inactive: {exc}\n")
        return 0


if __name__ == "__main__":
    sys.exit(main())
