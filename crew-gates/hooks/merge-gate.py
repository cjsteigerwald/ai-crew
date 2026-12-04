#!/usr/bin/env python3
"""PreToolUse gate on PR merges: a merge runs only when the owner authorized it.

Fires on Bash and T3's mcp__t3-code__pull_request_merge. A call is a merge when it is
`gh pr merge`, `gh api .../pulls/N/merge`, a `gh api graphql` mutation that merges
(`mergePullRequest`, `enablePullRequestAutoMerge`), or the T3 merge tool. Bash is parsed
as shell, so text that only mentions a merge (`grep 'gh pr merge' f`, a heredoc body,
`echo "gh pr merge 5"`) is not a merge.

Authorization comes from the owner's LATEST genuine message in the transcript (tool
results, task and wake notifications, hook/system/meta records, subagent hand-backs and
messages another agent sent through T3 are not the owner). A line of that message
authorizes when the whole trimmed line, case-insensitive, is

    merge <refs>[ when green][.!]        <refs> = #N or owner/name#N, separated by
                                          spaces, commas or "and"

Nothing else authorizes: "looks good", "don't merge #74" and any prose do not.

Per merge call, every ref must pass:
  - no PR number (a branch, no argument, graphql, a wrapped shell) -> deny
  - no authorization for that PR number                            -> deny
  - authorization names a repo and the call's repo differs/unknown -> deny
  - `when green` and the call is not GitHub auto-merge             -> `gh pr checks`
    must report at least one required check (else any check), all pass or skipping
  - T3 tool with stack=true                                        -> deny

Unlike the other crew gates this one fails CLOSED for a call that is a merge (any error
after classification denies) and fails OPEN for everything else. No off switch.
"""
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass
from typing import List, Optional

GATE = "merge-gate"
T3_MERGE_TOOL = "mcp__t3-code__pull_request_merge"
# A user-role record another agent sent into this thread through T3 (not the owner).
AGENT_MESSAGE_PREFIX = "[T3 Code: the agent in T3 thread"
CHECKS_TIMEOUT_SECONDS = 10
GREEN_BUCKETS = frozenset(("pass", "skipping"))

# Raw text that can only be a merge: used for the fast path of the fail-closed rules.
RE_MARKER = re.compile(
    r"gh\s+pr\s+merge|mergePullRequest|enablePullRequestAutoMerge|pulls/[^\s/]*/merge",
    re.I)
RE_API_PATH = re.compile(
    r"(?:^|/)repos/([^/\s]+)/([^/\s]+)/pulls/([^/\s]+)/merge(?:$|[?#])", re.I)
RE_PR_URL = re.compile(r"github\.com/([^/\s]+)/([^/\s]+)/pull/(\d+)", re.I)
RE_GRAPHQL_MERGE = re.compile(r"mergePullRequest|enablePullRequestAutoMerge")
# An opening line that feeds its heredoc to a shell (`bash <<EOF`, `cat <<EOF | sh`).
RE_SHELL_FEED = re.compile(
    r"(?<![\w./-])(?:bash|sh|zsh|dash|ksh|ssh|xargs|eval|source)(?![\w.-])")
# Commands that run another command line as text: a merge inside is not parsed, so it
# is treated as a merge nobody can attribute (denied).
OPAQUE_RUNNERS = frozenset((
    "bash", "sh", "zsh", "dash", "ksh", "eval", "xargs", "ssh", "find", "parallel",
    "timeout", "watch", "su", "source", ".", "setsid", "script"))
RE_REDIRECT_OP = re.compile(r"^(?:\d*|&)(?:>>?|<|>&|<&)$")
RE_REDIRECT_ATTACHED = re.compile(r"^(?:\d*|&)(?:>>?|<|>&|<&)\S")
MERGE_VALUE_FLAGS = frozenset((
    "--repo", "--body", "--body-file", "--subject", "--author-email",
    "--match-head-commit"))
MAX_SUBSTITUTION_DEPTH = 4

RE_AUTH_REF = re.compile(r"(?:([\w.-]+/[\w.-]+))?#(\d+)")
RE_AUTH_SEP = re.compile(r"\s*,\s*(?:and\s+)?|\s+and\s+|\s+")


@dataclass
class MergeRef:
    repo: Optional[str]            # "owner/name" or None when the call names none
    pr: Optional[int]              # None when the call does not name a PR number
    auto: bool = False             # GitHub auto-merge (waits for required checks itself)
    cwd: Optional[str] = None      # directory the command runs in
    reason: Optional[str] = None   # a deny decided at classification time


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
    """delegation-gate: record/substitution helpers. read-budget-gate: heredoc and shell
    splitting. coordinator-gate: the genuine-user-message test. lane-model-gate: the
    backward transcript reader."""

    def __init__(self):
        self.dg = _load_sibling("delegation-gate.py")
        self.rb = _load_sibling("read-budget-gate.py")
        self.cg = _load_sibling("coordinator-gate.py")
        self.lm = _load_sibling("lane-model-gate.py")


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


def _classify_t3(ti):
    if not isinstance(ti, dict):
        ti = {}
    if ti.get("stack") is True:
        return [MergeRef(None, None, reason=(
            "stack merges are not authorized; merge PRs one at a time, naming each "
            "number, once the owner replied `merge #N`"))]
    return [MergeRef(_norm_repo(ti.get("repository")), _pr_number(ti.get("number")),
                     auto=ti.get("auto") is True)]


def _strip_redirects(words):
    out, skip = [], False
    for w in words:
        if skip:
            skip = False
        elif RE_REDIRECT_OP.match(w):
            skip = True
        elif not RE_REDIRECT_ATTACHED.match(w):
            out.append(w)
    return out


def _gh_pr_merge(rest, env_repo, cwd):
    """MergeRef for the args after `gh pr merge`, or None for `--disable-auto` (it
    cancels a merge rather than making one)."""
    repo, auto, disable, pos, i = env_repo, False, False, [], 0
    while i < len(rest):
        a = rest[i]
        if a == "--":
            pos.extend(rest[i + 1:])
            break
        if a.startswith("--"):
            name, eq, val = a.partition("=")
            if name == "--auto":
                auto = True
            elif name == "--disable-auto":
                disable = True
            elif name in MERGE_VALUE_FLAGS:
                if not eq:
                    i += 1
                    val = rest[i] if i < len(rest) else ""
                if name == "--repo":
                    repo = val
        elif a.startswith("-") and len(a) > 1:
            for j, c in enumerate(a[1:], 1):
                if c in "RbFtA":              # short flags that take a value
                    val = a[j + 1:]
                    if not val:
                        i += 1
                        val = rest[i] if i < len(rest) else ""
                    if c == "R":
                        repo = val
                    break
        else:
            pos.append(a)
        i += 1
    if disable and not auto:
        return None
    repo, pr = _norm_repo(repo), None
    if pos:
        m = RE_PR_URL.search(pos[0])
        if m:
            repo, pr = f"{m.group(1)}/{m.group(2)}", int(m.group(3))
        else:
            pr = _pr_number(pos[0])
    return MergeRef(repo, pr, auto=auto, cwd=cwd)


def _gh_api(args, env_repo, cwd):
    """MergeRefs for `gh api ...` args: a pulls/N/merge path or a merging mutation."""
    refs = []
    if "graphql" in args and any(RE_GRAPHQL_MERGE.search(a) for a in args):
        refs.append(MergeRef(None, None, cwd=cwd))
    for a in args:
        m = RE_API_PATH.search(a)
        if m:
            repo = _norm_repo(f"{m.group(1)}/{m.group(2)}") or env_repo
            refs.append(MergeRef(repo, _pr_number(m.group(3)), cwd=cwd))
    return refs


def _classify_stage(stage, cwd, sib):
    """MergeRefs for one simple command's text."""
    marker = bool(RE_MARKER.search(stage))
    try:
        words = shlex.split(stage)
    except ValueError:
        return [MergeRef(None, None, cwd=cwd)] if marker else []
    env_repo = None
    for w in words:
        if not sib.rb.RE_ASSIGN.match(w):
            break
        if w.startswith("GH_REPO="):
            env_repo = _norm_repo(w.split("=", 1)[1])
    norm = sib.rb._normalize(stage)
    if norm is None:
        return []
    first, args = norm
    args = _strip_redirects(args)
    if first == "gh" and len(args) >= 2 and args[0] == "pr" and args[1] == "merge":
        ref = _gh_pr_merge(args[2:], env_repo, cwd)
        return [ref] if ref else []
    if first == "gh" and args and args[0] == "api":
        return _gh_api(args[1:], env_repo, cwd)
    if first in OPAQUE_RUNNERS and marker:
        return [MergeRef(None, None, cwd=cwd)]
    return []


def _next_cwd(stage, cwd, sib):
    """cwd after a `cd DIR` simple command; unchanged when DIR cannot be resolved."""
    try:
        shlex.split(stage)
    except ValueError:
        return cwd
    norm = sib.rb._normalize(stage)
    if norm is None or norm[0] != "cd":
        return cwd
    args = [a for a in _strip_redirects(norm[1]) if not a.startswith("-")]
    if len(args) != 1 or "$" in args[0] or args[0] == "~-":
        return cwd
    return os.path.normpath(os.path.join(cwd or os.getcwd(), os.path.expanduser(args[0])))


def _classify_code(code, cwd, sib, depth=0):
    refs = []
    for pipeline in sib.rb._pipelines(code):
        for stage in pipeline:
            refs.extend(_classify_stage(stage, cwd, sib))
            if depth < MAX_SUBSTITUTION_DEPTH:
                for inner in sib.dg._substitutions(stage):
                    refs.extend(_classify_code(inner, cwd, sib, depth + 1))
            cwd = _next_cwd(stage, cwd, sib)
    return refs


def classify_bash(command, cwd, sib):
    code, bodies = sib.rb._heredocs(command)
    refs = []
    for opening_line, body in bodies:
        # A heredoc is data, unless a shell reads it as a script.
        if RE_SHELL_FEED.search(opening_line) and RE_MARKER.search(body):
            refs.append(MergeRef(None, None, cwd=cwd))
    refs.extend(_classify_code(code, cwd, sib))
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
    return [a for line in text.splitlines() for a in _line_auths(line)]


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
        text = sib.cg._genuine_user_text(rec, sib.dg)
        if text is None or text.lstrip().startswith(AGENT_MESSAGE_PREFIX):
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


def ci_problem(ref):
    """None when CI is green; otherwise why it is not."""
    base = ["gh", "pr", "checks", str(ref.pr)] + (["-R", ref.repo] if ref.repo else [])
    for required in (True, False):
        cmd = base + (["--required"] if required else []) + ["--json", "name,bucket"]
        try:
            proc = subprocess.run(cmd, cwd=ref.cwd, capture_output=True, text=True,
                                  timeout=CHECKS_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            return f"`gh pr checks` timed out after {CHECKS_TIMEOUT_SECONDS}s; retry"
        except OSError as exc:
            return f"could not run `gh pr checks`: {exc}"
        checks = _parse_checks(proc.stdout)
        if checks is None:
            err = (proc.stderr or proc.stdout or "").strip()
            if required and "no required checks" in err.lower():
                continue
            return f"`gh pr checks` failed: {err[:300] or f'exit {proc.returncode}'}"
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
        return ("name the PR number explicitly, e.g. `gh pr merge 74 -R owner/repo`; a "
                "merge without one cannot be matched to the owner's authorization")
    same = [a for a in auths if a.pr == ref.pr]
    if not same:
        return (f"owner has not authorized merging #{ref.pr} in this thread; ask them "
                f"to reply `merge #{ref.pr}` or `merge #{ref.pr} when green`")
    call_repo = ref.repo.lower() if ref.repo else None
    fits = [a for a in same if a.repo is None or a.repo == call_repo]
    if not fits:
        named = ", ".join(sorted({a.repo for a in same if a.repo}))
        return (f"the owner authorized #{ref.pr} on {named}, but this call's repo is "
                f"{ref.repo or 'not named'}; name it with -R/--repo or the tool's "
                f"repository field")
    if ref.auto or any(not a.when_green for a in fits):
        return None
    return ci_problem(ref)


def run(raw):
    sib = Siblings()
    payload = json.loads(raw)
    tool = payload.get("tool_name")
    ti = payload.get("tool_input")
    cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else None
    if tool == T3_MERGE_TOOL:
        refs = _classify_t3(ti)
    elif tool == "Bash" and isinstance(ti, dict) and isinstance(ti.get("command"), str):
        refs = classify_bash(ti["command"], cwd, sib)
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


def main():
    raw = sys.stdin.read()
    if "merge" not in raw.lower():
        return 0
    try:
        return run(raw)
    except Exception as exc:
        # Before classification finished: fail closed only when the call looks like a merge.
        if T3_MERGE_TOOL in raw or RE_MARKER.search(raw):
            return deny(f"merge-gate internal error: {exc}")
        sys.stderr.write(f"{GATE}: internal error, gate inactive: {exc}\n")
        return 0


if __name__ == "__main__":
    sys.exit(main())
