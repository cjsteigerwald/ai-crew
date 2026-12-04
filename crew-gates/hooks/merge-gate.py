#!/usr/bin/env python3
"""PreToolUse gate on PR merges: a merge runs only when the owner authorized it.

Fires on Bash and T3's mcp__t3-code__pull_request_merge. A call is a merge when it is
`gh pr merge`, `gh api .../pulls/N/merge`, a `gh api graphql` mutation that merges
(`mergePullRequest`, `enablePullRequestAutoMerge`), or the T3 merge tool.

Threat model: this stops cooperating agents from merging by mistake or by misreading the
owner. It is not a sandbox against a deliberately evasive agent. So for Bash the gate
fails CLOSED on anything merge-shaped that it cannot prove is either a fully parsed
`gh` merge or plain data (see Bash classification below). Out of scope, by design: merge
text assembled at runtime from pieces (`p=mer; ${p}ge`, string concatenation inside
another language), scripts on disk run by name, `gh` aliases created earlier, curl and
other HTTP clients, and pushes to the default branch.

Bash classification. The command is decoded for marker detection (quote characters,
backslashes and `$'` dropped, backslash-newline joined), so `mer""ge`, `mer\\ge` and
`$'merge'` read as `merge`; with neither `merge` nor `graphql` in the decoded text the call
is not looked at further. Comments are stripped the way bash does (a word starting with `#` begins one),
so `gh pr merge #5` is a bare `gh pr merge` with no PR number. Each simple command whose
decoded text carries a merge marker (the words `gh`..`merge`, `mergePullRequest`,
`enablePullRequestAutoMerge` or a `pulls/<n>/merge` path) is
  - a MergeRef when it is a fully parsed `gh pr merge` / `gh api` merge,
  - plain data when its command is one of DATA_COMMANDS (grep, cat, echo, ...), or a
    literal `gh` command that is not a merge (`gh pr list --search merge`),
  - otherwise a MergeRef with no PR number (denied): `python -c`, `xargs`, `env -S`,
    `bash -c`, `$G pr merge`, `gh $p merge`, `gh alias set`, `$(...)` as the command.
A heredoc body that carries a marker is data only when its delimiter is quoted and every
command on the opener line is a data command or `tee`; otherwise it is a denied merge.
Accepted false positives (put such text in a file instead): `xargs grep 'gh pr merge'`,
`git commit -m 'docs: gh pr merge'`, a python or `git commit -F - <<EOF` heredoc that
mentions it.

Authorization comes from the owner's LATEST genuine message in the transcript. Whether a
record is the owner is decided from its fields (`origin.kind`, `turnOrigin`,
`promptSource`, the meta/sidechain flags, tool-result blocks); text prefixes are an extra
exclusion only where the fields cannot tell (T3 writes an owner-typed message, a message
another agent sent and its wake notices with identical fields). A line of that message
authorizes when the whole trimmed line, case-insensitive, is

    merge <refs>[ when green][.!]        <refs> = #N or owner/name#N, separated by
                                          spaces, commas or "and"

Lines inside a fenced code block or starting with `>` never authorize. Nothing else
authorizes: "looks good", "don't merge #74" and any prose do not.

Per merge call, every ref must pass:
  - no PR number (a branch, `#5`, a partial URL, graphql, a wrapped shell)  -> deny
  - no authorization for that PR number                                     -> deny
  - authorization names a repo and the call's repo differs or is unknown   -> deny
  - `when green` (always, whatever flags the call passes) -> `gh pr checks -R repo` must
    report at least one required check (else any check), all pass or skipping
  - T3 tool with stack=true                                                 -> deny

Unlike the other crew gates this one fails CLOSED for a call that is a merge (any error
after classification denies) and fails OPEN for everything else. No off switch.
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
# A user-role record another agent sent into this thread through T3 (not the owner).
AGENT_MESSAGE_PREFIX = "[T3 Code: the agent in T3 thread"
# T3's PR-watch notice: `Update on pull request #N (URL), which T3 Code is watching for you`.
# Matched by shape, not by the bare prefix, so an owner message that merely starts with
# "Update on pull request #74" is still the owner.
RE_PR_WATCH_NOTICE = re.compile(
    r"Update on pull request #\d+ \([^)\s]*\), which T3 Code is watching for you")
CHECKS_TIMEOUT_SECONDS = 10
GREEN_BUCKETS = frozenset(("pass", "skipping"))

# Commands that only read or print their arguments: text carrying a merge marker is data
# for them. Small and read-only on purpose; everything else with a marker is a merge.
DATA_COMMANDS = frozenset((
    "grep", "egrep", "fgrep", "rg", "ag", "cat", "echo", "printf", "head", "tail", "wc",
    "less"))
HEREDOC_CONSUMERS = DATA_COMMANDS | {"tee"}

# A stage that can be a merge: the words gh..merge in one command, or a merge API name.
RE_API_MARKER = re.compile(
    r"mergePullRequest|enablePullRequestAutoMerge|pulls/[^\s/]*/merge", re.I)
RE_MARKER = re.compile(r"\bgh\b[^\n]*merge|" + RE_API_MARKER.pattern, re.I)
RE_API_PATH = re.compile(
    r"(?:^|/)repos/([^/\s]+)/([^/\s]+)/pulls/([^/\s]*)/merge(?:$|[?#])", re.I)
RE_PR_URL = re.compile(r"^https?://github\.com/([^/\s]+)/([^/\s]+)/pull/(\d+)/?$", re.I)
RE_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
MAX_SUBSTITUTION_DEPTH = 4

# `gh pr merge` flags that take a value (long names, and the short letters).
MERGE_VALUE_FLAGS = frozenset((
    "--repo", "--body", "--body-file", "--subject", "--author-email",
    "--match-head-commit"))
MERGE_SHORT_VALUE_FLAGS = "RbFtA"
# Commands that run their remaining words as another command; value = flags taking a word.
WRAPPERS = {
    "env": frozenset(("-u", "--unset", "-C", "--chdir", "-S", "--split-string")),
    "sudo": frozenset(("-u", "-g", "-U", "-C", "-D", "-h", "-p", "-r", "-t", "-T")),
    "command": frozenset(), "builtin": frozenset(), "nohup": frozenset(),
    "exec": frozenset(("-a",)), "time": frozenset(), "nice": frozenset(("-n",)),
    "!": frozenset(), "{": frozenset(), "then": frozenset(), "do": frozenset(),
    "else": frozenset(), "elif": frozenset(), "if": frozenset(), "while": frozenset(),
    "until": frozenset(),
}
DIR_COMMANDS = frozenset(("cd", "pushd", "popd"))
# gh command groups that can define or run another command line.
GH_INDIRECT_GROUPS = frozenset(("alias", "extension", "ext", "config"))

RE_AUTH_REF = re.compile(r"(?:([\w.-]+/[\w.-]+))?#(\d+)")
RE_AUTH_SEP = re.compile(r"\s*,\s*(?:and\s+)?|\s+and\s+|\s+")

# `promptSource` values the harness sets on a message a person typed.
HUMAN_PROMPT_SOURCES = frozenset(("typed", "suggestion_accepted"))

NAME_PR_MESSAGE = (
    "name the PR number explicitly as plain digits, e.g. `gh pr merge 74 -R owner/repo` "
    "(a `#` starts a shell comment) or as a full https://github.com/OWNER/REPO/pull/74 "
    "URL; a merge without one, or one the gate cannot read, cannot be matched to the "
    "owner's authorization")


@dataclass
class MergeRef:
    repo: Optional[str]            # "owner/name" or None when the call names none
    pr: Optional[int]              # None when the call does not name a PR number
    cwd: Optional[str] = None      # directory the command runs in
    dir_ok: bool = True            # False: the directory cannot be determined
    repo_unresolved: bool = False  # a repo was given but cannot be read (`-R "$R"`)
    source: str = "bash"           # "bash" or "t3"
    env_repo_used: bool = False    # the merge stage has a GH_REPO=... prefix
    reason: Optional[str] = None   # a deny decided at classification time
    resolved: Optional[str] = None


@dataclass
class Auth:
    repo: Optional[str]            # lower-cased "owner/name" or None
    pr: int
    when_green: bool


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
    """delegation-gate: record content and harness prefixes. coordinator-gate: the
    not-genuine record flags and wake prefixes. lane-model-gate: the backward reader."""

    def __init__(self):
        self.dg = _load_sibling("delegation-gate.py")
        self.cg = _load_sibling("coordinator-gate.py")
        self.lm = _load_sibling("lane-model-gate.py")


_shell = _load_sibling("shell-scan.py")
Word, Stage, Heredoc = _shell.Word, _shell.Stage, _shell.Heredoc


# --- Decoding -----------------------------------------------------------------------------


def _worth_parsing(text):
    """False when the decoded text names neither a merge nor graphql (a graphql call can
    merge through a query the gate cannot read, so it is classified even without the
    word `merge`)."""
    low = _shell.decode(text).lower()
    return "merge" in low or "graphql" in low


def _has_marker(text):
    return bool(RE_MARKER.search(_shell.decode(text)))


# --- Classification ---------------------------------------------------------------------


def _norm_repo(value):
    """"owner/name" from `owner/name`, `HOST/owner/name` or a URL; None when it is not."""
    if not isinstance(value, str):
        return None
    parts = [p for p in value.strip().split("/") if p]
    if len(parts) < 2 or any(p.startswith("{") or "$" in p for p in parts[-2:]):
        return None
    return "/".join(parts[-2:])


def _pr_number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and re.fullmatch(r"#?\d+", value.strip()):
        return int(value.strip().lstrip("#"))
    return None


def _classify_t3(ti, cwd):
    if not isinstance(ti, dict):
        ti = {}
    if ti.get("stack") is True:
        return [MergeRef(None, None, source="t3", reason=(
            "stack merges are not authorized; merge PRs one at a time, naming each "
            "number, once the owner replied `merge #N`"))]
    given = ti.get("repository")
    repo = _norm_repo(given)
    return [MergeRef(repo, _pr_number(ti.get("number")), cwd=cwd, source="t3",
                     repo_unresolved=bool(given) and repo is None)]


def _undecided(ctx, **kw):
    """A merge nobody can attribute: always denied."""
    return MergeRef(None, None, cwd=ctx[0], dir_ok=ctx[1], **kw)


def _normalize(stage):
    """(name, dynamic, args, env_repo word or None, dir_changed) after assignments and
    wrapper commands, or None when the stage runs no command."""
    ws, i = stage.words, 0
    env_repo, dir_changed = None, False
    while i < len(ws):
        w = ws[i]
        if RE_ASSIGN.match(w.text):
            if w.text.startswith("GH_REPO="):
                env_repo = Word(w.text.split("=", 1)[1], w.dyn)
            i += 1
            continue
        if w.dyn or w.text not in WRAPPERS:
            break
        if w.text == "command" and i + 1 < len(ws) and ws[i + 1].text in ("-v", "-V"):
            return None
        name, takes_value = w.text, WRAPPERS[w.text]
        i += 1
        while i < len(ws) and ws[i].text.startswith("-") and ws[i].text != "-":
            t = ws[i].text
            if t == "--":
                i += 1
                break
            if name == "env" and (t.startswith("-S") or t.startswith("--split-string")):
                return "env -S", False, ws[i + 1:], env_repo, dir_changed
            if name == "env" and (t.startswith("-C") or t.startswith("--chdir")):
                dir_changed = True
            i += 2 if t in takes_value else 1
        if name == "env":
            while i < len(ws) and (RE_ASSIGN.match(ws[i].text) or ws[i].text == "-"):
                if ws[i].text.startswith("GH_REPO="):
                    env_repo = Word(ws[i].text.split("=", 1)[1], ws[i].dyn)
                i += 1
    if i >= len(ws):
        return None
    first = ws[i]
    name = first.text if first.dyn else os.path.basename(first.text)
    return name, first.dyn, ws[i + 1:], env_repo, dir_changed


def _repo_flag(args, i, found):
    """Words consumed by a -R/--repo flag at args[i] (their values appended to found), or 0."""
    t = args[i].text
    if t in ("-R", "--repo"):
        val = args[i + 1] if i + 1 < len(args) else Word("")
        found.append(val)
        return 2
    if t.startswith("--repo="):
        found.append(Word(t.split("=", 1)[1], args[i].dyn))
        return 1
    if t.startswith("-R") and not t.startswith("--"):
        found.append(Word(t[2:], args[i].dyn))
        return 1
    return 0


def _repo_of(word):
    """(repo, unresolved) of a repo word."""
    repo = None if word.dyn else _norm_repo(word.text)
    return repo, repo is None


def _build_ref(pr, repo_words, pr_url_repo, env_repo, ctx, st_has_env):
    """MergeRef from the repos named in the call; denies when they conflict."""
    repos, unresolved = [], False
    for w in repo_words:
        repo, bad = _repo_of(w)
        unresolved |= bad
        if repo:
            repos.append(repo)
    if pr_url_repo:
        repos.append(pr_url_repo)
    if env_repo is not None:
        repo, bad = _repo_of(env_repo)
        unresolved |= bad
        if repo:
            repos.append(repo)
    distinct = {r.lower() for r in repos}
    ref = MergeRef(repos[0] if repos else None, pr, cwd=ctx[0], dir_ok=ctx[1],
                   repo_unresolved=unresolved, env_repo_used=st_has_env)
    if len(distinct) > 1:
        ref.reason = ("the call names more than one repository (" +
                      ", ".join(sorted(distinct)) + "); name exactly one")
    return ref


def _gh_pr_merge(rest, repo_words, env_repo, ctx, has_env, help_seen):
    """MergeRefs for the words after `gh pr [-R x] merge`, [] for --help."""
    pos, repo_words, i, dd = [], list(repo_words), 0, False
    while i < len(rest):
        w = rest[i]
        t = w.text
        if dd or not (t.startswith("-") and len(t) > 1):
            pos.append(w)
        elif t == "--":
            dd = True
        elif t.startswith("--"):
            name, eq, val = t.partition("=")
            if name == "--help":
                help_seen = True
            elif name in MERGE_VALUE_FLAGS:
                if not eq:
                    i += 1
                    nxt = rest[i] if i < len(rest) else Word("")
                    val, dyn = nxt.text, nxt.dyn
                else:
                    dyn = w.dyn
                if name == "--repo":
                    repo_words.append(Word(val, dyn))
        else:
            for j, c in enumerate(t[1:], 1):
                if c == "h":
                    help_seen = True
                if c in MERGE_SHORT_VALUE_FLAGS:
                    val, dyn = t[j + 1:], w.dyn
                    if not val:
                        i += 1
                        nxt = rest[i] if i < len(rest) else Word("")
                        val, dyn = nxt.text, nxt.dyn
                    if c == "R":
                        repo_words.append(Word(val, dyn))
                    break
        i += 1
    if help_seen:
        return []
    pr, url_repo = None, None
    if len(pos) == 1 and not pos[0].dyn:
        arg = pos[0].text
        m = RE_PR_URL.match(arg)
        if m:
            url_repo, pr = f"{m.group(1)}/{m.group(2)}", int(m.group(3))
        elif re.fullmatch(r"\d+", arg):
            pr = int(arg)
    return [_build_ref(pr, repo_words, url_repo, env_repo, ctx, has_env)]


def _field_values(args):
    """(key, value Word) of every `-f/-F/--field/--raw-field` argument."""
    out, i = [], 0
    while i < len(args):
        t = args[i].text
        val = None
        if t in ("-f", "-F", "--field", "--raw-field"):
            i += 1
            val = args[i] if i < len(args) else Word("")
        elif t.startswith(("--field=", "--raw-field=")):
            val = Word(t.split("=", 1)[1], args[i].dyn)
        elif re.match(r"-[fF][^-]", t):
            val = Word(t[2:], args[i].dyn)
        if val is not None:
            key, _, rest = val.text.partition("=")
            out.append((key, Word(rest, val.dyn), val))
        i += 1
    return out


def _graphql_unreadable(args, decoded):
    """True when a `gh api graphql` call may merge and the gate cannot tell."""
    if any(a.text == "--input" or a.text.startswith("--input=") for a in args):
        return True
    for key, value, whole in _field_values(args):
        if value.text.startswith("@") or whole.text.startswith("@"):
            return True
        if key == "query" and whole.dyn:
            return True
    return bool(RE_API_MARKER.search(decoded))


def _gh_api(args, env_repo, ctx, has_env, decoded):
    refs = []
    if any(a.text.strip("/").lower() == "graphql" for a in args):
        if _graphql_unreadable(args, decoded):
            refs.append(_undecided(ctx))
    for a in args:
        m = RE_API_PATH.search(a.text)
        if m:
            owner_name = f"{m.group(1)}/{m.group(2)}"
            words = [] if "{" in owner_name else [Word(owner_name, "$" in owner_name)]
            refs.append(_build_ref(_pr_number(m.group(3)), words, None, env_repo, ctx, has_env))
    if not refs and RE_API_MARKER.search(decoded) and not any(
            a.text.strip("/").lower() == "graphql" for a in args):
        refs.append(_undecided(ctx))
    return refs


def _gh_stage(args, env_repo, ctx, marker, decoded):
    """MergeRefs for a literal `gh` command."""
    has_env = env_repo is not None
    repo_words, group, sub, help_seen, i, dd = [], None, None, False, 0, False
    while i < len(args):
        w = args[i]
        t = w.text
        if not dd and t == "--":
            dd = True
        elif not dd and t.startswith("-") and len(t) > 1:
            used = _repo_flag(args, i, repo_words)
            if used:
                i += used
                continue
            if t in ("-h", "--help"):
                help_seen = True
        elif group is None:
            group = w
        else:
            sub = w
            i += 1
            break
        i += 1
    rest = args[i:]
    if group is None or group.dyn:
        return [_undecided(ctx)] if marker else []
    g = group.text.lower()
    if g == "api":
        return _gh_api(args, env_repo, ctx, has_env, decoded)
    if g in GH_INDIRECT_GROUPS:
        return [_undecided(ctx)] if marker else []
    if g != "pr":
        return []
    if sub is None or sub.dyn:
        return [_undecided(ctx)] if marker else []
    if sub.text.lower() != "merge":
        return []
    return _gh_pr_merge(rest, repo_words, env_repo, ctx, has_env, help_seen)


def _stage_refs(stage, ctx):
    decoded = _shell.decode(stage.raw)
    marker = bool(RE_MARKER.search(decoded))
    norm = _normalize(stage)
    if norm is None:
        # No command (an assignment, a bare redirect): judge only the text that is not
        # inside a substitution; those are classified on their own.
        outer = " ".join(w.text for w in stage.words)
        return [_undecided(ctx)] if RE_MARKER.search(_shell.decode(outer)) else []
    name, dyn, args, env_repo, _ = norm
    if name == "gh" and not dyn:
        return _gh_stage(args, env_repo, ctx, marker, decoded)
    if marker or ((dyn or name == "env -S") and "merge" in decoded.lower()):
        if not dyn and name in DATA_COMMANDS:
            return []
        return [_undecided(ctx)]
    return []


def _is_data_stage(stage):
    norm = _normalize(stage)
    if norm is None or norm[1]:
        return False
    return norm[0] in HEREDOC_CONSUMERS and not stage.procsub


def _heredoc_refs(heredoc, code_lines, ctx):
    """A heredoc body that carries a merge marker is data only for a quoted delimiter
    whose opener line runs nothing but data commands."""
    if not _has_marker(heredoc.body.replace("\\\n", "")):
        return []
    try:
        stages = _shell.tokenize(code_lines[heredoc.line])
    except ValueError:
        stages = []
    if heredoc.quoted and stages and all(_is_data_stage(s) for s in stages):
        return []
    return [_undecided(ctx)]


def _cd_target(stage, cwd):
    """Directory after a plain `cd DIR`, or None when it cannot be resolved."""
    args = [w for w in stage.words[1:] if not (w.text.startswith("-") and w.text != "-")]
    if len(args) != 1 or args[0].dyn or args[0].text in ("-", "") or "$" in args[0].text:
        return None
    return os.path.normpath(os.path.join(cwd or os.getcwd(),
                                         os.path.expanduser(args[0].text)))


def _directory(stages, ctx):
    """(cwd, ok, first stage after the leading `cd DIR &&` chain). Only a chain of plain
    top-level `cd DIR &&` stages at the very start moves the directory; any other cd, in
    a subshell, a brace group, after the merge or conditional, leaves it unresolved."""
    cwd, ok = ctx
    idx = 0
    while (idx + 1 < len(stages) and stages[idx].depth == 0
           and stages[idx].sep in ("", "&&") and stages[idx + 1].sep == "&&"
           and stages[idx].words and stages[idx].words[0].text == "cd"
           and not stages[idx].words[0].dyn):
        target = _cd_target(stages[idx], cwd)
        if target is None:
            ok = False
        else:
            cwd = target
        idx += 1
    for st in stages[idx:]:
        norm = _normalize(st)
        if norm is not None and (norm[0] in DIR_COMMANDS or norm[4]):
            ok = False
    return cwd, ok


def _classify_code(code, ctx, depth=0):
    try:
        code, heredocs, code_lines = _shell.prepare(code)
        stages = _shell.tokenize(code)
    except ValueError:
        return [_undecided(ctx)] if _has_marker(code) else []
    cwd, ok = _directory(stages, ctx)
    ctx = (cwd, ok)
    refs = []
    for hd in heredocs:
        refs.extend(_heredoc_refs(hd, code_lines, ctx))
    for st in stages:
        refs.extend(_stage_refs(st, ctx))
        for inner in st.subs:
            if depth < MAX_SUBSTITUTION_DEPTH:
                refs.extend(_classify_code(inner, ctx, depth + 1))
            elif _has_marker(inner):
                refs.append(_undecided(ctx))
    return refs


def classify_bash(command, cwd):
    decoded = _shell.decode(command)
    if not _worth_parsing(command):
        return []
    refs = _classify_code(command, (cwd, True))
    gh_repo_mentions = decoded.count("GH_REPO")
    if refs and gh_repo_mentions > sum(r.env_repo_used for r in refs):
        for r in refs:
            r.reason = r.reason or (
                "GH_REPO is set somewhere other than directly in front of the merge "
                "command, so the repository cannot be determined; pass -R OWNER/REPO "
                "and remove it")
    return refs


# --- Authorization ----------------------------------------------------------------------


def _line_auths(line):
    s = re.sub(r"[.!]$", "", line.strip().lower())
    when_green = s.endswith(" when green")
    if when_green:
        s = s[:-len(" when green")]
    m = re.fullmatch(r"merge\s+(.+)", s)
    if not m:
        return []
    out = []
    for part in RE_AUTH_SEP.split(m.group(1).strip()):
        r = RE_AUTH_REF.fullmatch(part)
        if not r:
            return []
        out.append(Auth(r.group(1), int(r.group(2)), when_green))
    return out


def parse_auths(text):
    """Authorizations on the plain lines of a message: a line inside a fenced code block
    or starting with `>` (a quote) never authorizes."""
    out, fence = [], None
    for line in text.splitlines():
        stripped = line.strip()
        marker = stripped[:3]
        if fence:
            if stripped.startswith(fence):
                fence = None
            continue
        if marker in ("```", "~~~"):
            fence = marker
            continue
        if stripped.startswith(">"):
            continue
        out.extend(_line_auths(line))
    return out


def _record_text(rec, dg):
    content = dg._content(rec)
    if isinstance(content, str):
        return content
    if isinstance(content, list) and content:
        blocks = [b for b in content if isinstance(b, dict)]
        if any(b.get("type") == "tool_result" for b in blocks):
            return None
        return "\n".join(b.get("text") for b in blocks
                         if b.get("type") == "text" and isinstance(b.get("text"), str))
    return None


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
    below are text checks: the agent-message prefix, T3's wake prefixes and the shape of
    its PR-watch notice, plus the harness tags."""
    if rec.get("type") != "user" or any(rec.get(f) for f in sib.cg.NOT_GENUINE_FLAGS):
        return None
    origin = rec.get("origin")
    kind = origin.get("kind") if isinstance(origin, dict) else None
    turn_origin, source = rec.get("turnOrigin"), rec.get("promptSource")
    if kind not in (None, "human") or turn_origin not in ("human", "sdk", None):
        return None
    if source is not None and source not in HUMAN_PROMPT_SOURCES and source != "sdk":
        return None
    text = _record_text(rec, sib.dg)
    if text is None:
        return None
    if kind == "human" or turn_origin == "human" or source in HUMAN_PROMPT_SOURCES:
        return text
    head = text.lstrip()
    if head.startswith(AGENT_MESSAGE_PREFIX) or any(
            head.startswith(p) for p in sib.dg.HARNESS_PREFIXES):
        return None
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    wake = tuple(p for p in sib.cg.T3_WAKE_PREFIXES
                 if not p.startswith("Update on pull request #"))
    if first.startswith(wake) or RE_PR_WATCH_NOTICE.match(first):
        return None
    return text


def owner_auths(transcript_path, sib):
    """Authorizations in the owner's latest genuine message (none when there is none)."""
    if not isinstance(transcript_path, str) or not os.path.isfile(transcript_path):
        return []
    for line in sib.lm._lines_backward(transcript_path):
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        text = owner_text(rec, sib)
        if text is None:
            continue
        return parse_auths(text)
    return []


# --- Decision ---------------------------------------------------------------------------


def _parse_checks(stdout):
    try:
        data = json.loads(stdout)
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    return [c for c in data if isinstance(c, dict)]


def _run_gh(cmd, cwd):
    """(stdout, error message): `gh` run in cwd with a timeout."""
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                              timeout=CHECKS_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return None, f"`{' '.join(cmd[:3])}` timed out after {CHECKS_TIMEOUT_SECONDS}s; retry"
    except OSError as exc:
        return None, f"could not run `{' '.join(cmd[:3])}`: {exc}"
    return proc, None


def resolve_repo(ref, allow_cwd_for_t3):
    """(repo, why not): the repo the call acts on. From the call itself; otherwise, for a
    Bash call, `gh repo view` in the effective directory (never when that directory or a
    repo flag is unresolved)."""
    if ref.repo:
        return ref.repo, None
    if ref.repo_unresolved:
        return None, "its repo flag, URL or GH_REPO is not a plain owner/name"
    if ref.source == "t3" and not allow_cwd_for_t3:
        return None, "the tool's repository field is empty"
    if not ref.dir_ok:
        return None, ("the directory it runs in cannot be determined: only a leading "
                      "`cd DIR &&` is followed, any other cd leaves it unresolved")
    if ref.resolved:
        return ref.resolved, None
    proc, err = _run_gh(["gh", "repo", "view", "--json", "nameWithOwner"], ref.cwd)
    if err:
        return None, err
    try:
        repo = _norm_repo(json.loads(proc.stdout).get("nameWithOwner"))
    except (ValueError, AttributeError):
        repo = None
    if not repo:
        detail = (proc.stderr or proc.stdout or "").strip()[:200]
        return None, f"`gh repo view` found none: {detail or f'exit {proc.returncode}'}"
    ref.resolved = repo
    return repo, None


def ci_problem(ref, repo):
    """None when CI is green; otherwise why it is not."""
    base = ["gh", "pr", "checks", str(ref.pr), "-R", repo]
    cwd = ref.cwd if ref.cwd and os.path.isdir(ref.cwd) else None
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
    if ref.reason:
        return ref.reason
    if ref.pr is None:
        return NAME_PR_MESSAGE
    same = [a for a in auths if a.pr == ref.pr]
    if not same:
        return (f"owner has not authorized merging #{ref.pr} in this thread; ask them "
                f"to reply `merge #{ref.pr}` or `merge #{ref.pr} when green`")
    fits = [a for a in same if a.repo is None]
    qualified = [a for a in same if a.repo]
    if qualified:
        call_repo, why = resolve_repo(ref, allow_cwd_for_t3=False)
        if call_repo:
            fits += [a for a in qualified if a.repo == call_repo.lower()]
        if not fits:
            named = ", ".join(sorted({a.repo for a in qualified}))
            if call_repo:
                return (f"the owner authorized #{ref.pr} on {named}, but this call's repo "
                        f"is {call_repo}")
            return (f"the owner authorized #{ref.pr} on {named}, but this call's repo is "
                    f"not named and could not be resolved ({why}); name it with "
                    f"-R/--repo or the tool's repository field")
    if any(not a.when_green for a in fits):
        return None
    repo, why = resolve_repo(ref, allow_cwd_for_t3=True)
    if not repo:
        return (f"the owner asked for `when green` on #{ref.pr}, but the repo to check "
                f"cannot be determined: {why}; name it with -R/--repo")
    return ci_problem(ref, repo)


def run(raw):
    sib = Siblings()
    payload = json.loads(raw)
    tool = payload.get("tool_name")
    ti = payload.get("tool_input")
    cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else None
    if tool == T3_MERGE_TOOL:
        refs = _classify_t3(ti, cwd)
    elif tool == "Bash" and isinstance(ti, dict) and isinstance(ti.get("command"), str):
        refs = classify_bash(ti["command"], cwd)
    else:
        return 0
    if not refs:
        return 0
    try:
        auths = owner_auths(payload.get("transcript_path"), sib)
        reasons = []
        for ref in refs:
            why = problem(ref, auths)
            if why and why not in reasons:
                reasons.append(why)
    except Exception as exc:                   # a merge: fail closed
        return deny(f"merge-gate internal error: {exc}")
    return deny("; ".join(reasons)) if reasons else 0


def _scan_text(raw):
    """The text the fast exit looks at: a Bash call's command (so JSON escapes cannot
    hide a word), else the raw payload."""
    try:
        payload = json.loads(raw)
        ti = payload.get("tool_input")
        if payload.get("tool_name") == "Bash" and isinstance(ti, dict) and isinstance(
                ti.get("command"), str):
            return ti["command"]
    except (ValueError, AttributeError):
        pass
    return raw


def main():
    raw = sys.stdin.read()
    if not _worth_parsing(_scan_text(raw)):
        return 0
    try:
        return run(raw)
    except Exception as exc:
        # Before classification finished: fail closed only when the call looks like a merge.
        if T3_MERGE_TOOL in raw or _has_marker(raw):
            return deny(f"merge-gate internal error: {exc}")
        sys.stderr.write(f"{GATE}: internal error, gate inactive: {exc}\n")
        return 0


if __name__ == "__main__":
    sys.exit(main())
