#!/usr/bin/env python3
"""PreToolUse gate on Agent|Task: counts Codex review rounds in the review ledger
and, from round 4 on, denies unless the brief declares an override.

Warning accounting, not enforcement (review-policy skill, Codex cap). Only
subagent_type codex-adversary, dev-workflow:codex-adversary and
codex-crew:codex-reviewer are looked at; every other call exits 0 silently.

The brief (tool_input.prompt) must carry one line, outside ``` fences
(fenced lines are ignored; repeats of the same value are fine)
    ledger: <repo-path>[ | plan:<ticket>]
The key is derived, never chosen: branch:<name> from
`git -C <repo-path> symbolic-ref --short -q HEAD`, or plan:<ticket> when the
line names one -- allowed only on the default branch (origin/HEAD, else main or
master) or a detached HEAD. A relative <repo-path> is taken from the payload cwd.

At the cap the calling thread decides, not a human prompt: it stops (the
recommendation), or re-dispatches with one more line, outside fences,
    cap-override: <trigger>
naming the review-policy trigger. The gate never answers "ask": a T3 worker
thread cannot relay a permission prompt, so an ask stalls it until someone
opens that thread. Every session kind (T3 child, T3 coordinator, terminal)
gets the same decision.

Outcomes:
  - deny (caller's to fix), with the ledger's `show` for recovery: no ledger
    line; two different ledger lines; path missing or not a git repo; plan: on a feature branch; detached HEAD
    without plan:.
  - count below 3: record decision allow, exit 0 silently (normal permission flow).
  - count 3 or more with a non-empty `cap-override:` line: record decision
    override with the reason, exit 0 silently.
  - count 3 or more without one: deny recommending stop; nothing is recorded,
    since the dispatch never runs.
  - internal error (corrupt ledger, failed lock, any other git failure, bad input):
    deny, reason "codex-cap-gate: ledger error <detail>; count unknown. ...".
    A `cap-override:` line does not lift it: an uncounted round would break the
    count. Only if no JSON can be written: stderr + exit 1.
No tool_use_id in the payload: gen:<session_id>:<ts>:<sha256(brief)[:12]> is
recorded with id_source generated, and the call goes on.
Off switch: CLAUDE_CODEX_CAP_GATE=off.
"""
import datetime
import hashlib
import json
import os
import re
import shlex
import sys

CODEX_AGENTS = {"codex-adversary", "dev-workflow:codex-adversary", "codex-crew:codex-reviewer"}
PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER_CLI = os.path.join(PLUGIN_ROOT, "scripts", "review-ledger.sh")
RE_LEDGER = re.compile(r"^[ \t]*ledger:[ \t]*(.*?)[ \t]*$")
RE_OVERRIDE = re.compile(r"^[ \t]*cap-override:[ \t]*(.*?)[ \t]*$")
RE_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
RE_PLAN = re.compile(r"^plan:(\S+)$")
LEDGER_FORMAT = "`ledger: <repo-path>` (or `ledger: <repo-path> | plan:<ticket>` on the default branch or a detached HEAD)"


def emit(decision, reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": reason,
    }}))


def ledger_error(detail):
    emit("deny", f"codex-cap-gate: ledger error {detail}; count unknown. This dispatch was not "
                 f"counted and did not run. Your call: retry if the lock was busy; otherwise fix the "
                 f"ledger (`{LEDGER_CLI} -C <repo> show`) or go on without this Codex pass and report "
                 f"the error. A `cap-override:` line does not lift a ledger error.")


def load_ledger():
    sys.dont_write_bytecode = True         # no __pycache__ in the plugin tree
    sys.path.insert(0, os.path.join(PLUGIN_ROOT, "scripts"))
    import review_ledger                   # noqa: E402  (sibling script, stdlib only)
    return review_ledger


def branch_of(rl, repo):
    """Checked-out branch at <repo>, or '' on a detached HEAD."""
    rc, out = rl.git(repo, "symbolic-ref", "--short", "-q", "HEAD")
    if rc == 0:
        return out
    if rc == 1:
        return ""
    raise rl.LedgerError(f"git symbolic-ref HEAD failed in {repo} (exit {rc})")


def is_default(rl, repo, branch):
    rc, out = rl.git(repo, "symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD")
    if rc == 0 and out.startswith("origin/"):
        return branch == out[len("origin/"):]
    return branch in ("main", "master")


def show_for(rl, repo, key):
    """`review-ledger.sh show` for the recovery message; never raises."""
    try:
        if repo is None or rl.common_dir(repo) is None:
            return "(no git repository to show a ledger for)"
        return rl.show(rl.ledger_dir(repo), key or None)
    except Exception as exc:
        return f"(could not read the ledger: {exc})"


def deny(rl, problem, repo, key):
    cmd = f"{LEDGER_CLI} -C {shlex.quote(repo)} show{' ' + shlex.quote(key) if key else ''}" if repo else f"{LEDGER_CLI} show"
    emit("deny", f"codex-cap-gate: {problem}. Put {LEDGER_FORMAT} on its own line in the brief and "
                 f"dispatch again; reuse the key below rather than inventing a new one.\n"
                 f"$ {cmd}\n{show_for(rl, repo, key)}")


def line_values(brief, pattern=RE_LEDGER):
    """Distinct non-empty values of <pattern> lines (`ledger:` by default)
    outside ``` / ~~~ fenced blocks, in order of appearance. A quoted example
    inside a fence never charges a key or overrides the cap."""
    values, fence = [], None              # fence: the opening run, e.g. "````"
    for line in brief.splitlines():
        f = RE_FENCE.match(line)
        if f:
            run, rest = f.group(1), f.group(2)
            if fence is None:
                fence = run
                continue
            # CommonMark: only a run of the same character, at least as long, with
            # nothing after it closes; a shorter inner fence is quoted content.
            if run[0] == fence[0] and len(run) >= len(fence) and not rest.strip():
                fence = None
                continue
        if fence is not None:
            continue
        m = pattern.match(line)
        if m and m.group(1) and m.group(1) not in values:
            values.append(m.group(1))
    return values


def cwd_key(rl, cwd):
    """Best-effort key for the session cwd, for recovery messages only."""
    try:
        if rl.common_dir(cwd) is None:
            return None, None
        branch = branch_of(rl, cwd)
        return cwd, (f"branch:{branch}" if branch else None)
    except Exception:
        return None, None


def main():
    if os.environ.get("CLAUDE_CODEX_CAP_GATE", "").lower() == "off":
        return 0
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        if not isinstance(payload, dict):
            raise ValueError("not an object")
    except ValueError as exc:
        ledger_error(f"unreadable hook input ({exc})")
        return 0
    if payload.get("tool_name") not in ("Agent", "Task"):
        return 0
    ti = payload.get("tool_input")
    if ti is None:
        ti = {}
    if not isinstance(ti, dict):
        ledger_error(f"malformed hook input (tool_input is {type(ti).__name__}, not an object)")
        return 0
    agent = str(ti.get("subagent_type") or "").strip()
    if agent not in CODEX_AGENTS:
        return 0

    try:
        rl = load_ledger()
    except Exception as exc:
        ledger_error(f"cannot load review_ledger.py ({exc})")
        return 0

    try:
        brief = str(ti.get("prompt") or "")
        cwd = str(payload.get("cwd") or os.getcwd())
        values = line_values(brief)
        if not values:
            repo, key = cwd_key(rl, cwd)
            deny(rl, "the brief has no `ledger:` line outside code fences", repo, key)
            return 0
        if len(values) > 1:
            repo, key = cwd_key(rl, cwd)
            listed = "; ".join(f"`ledger: {v}`" for v in values)
            deny(rl, f"the brief has {len(values)} different `ledger:` lines outside code fences "
                     f"({listed}); keep exactly one, and put any example inside a ``` fence", repo, key)
            return 0
        spec, plan = values[0], None
        if "|" in spec:
            left, right = spec.rsplit("|", 1)
            pm = RE_PLAN.match(right.strip())
            if pm:
                spec, plan = left.strip(), pm.group(1)
        if spec.startswith("`") and spec.endswith("`") and len(spec) > 1:
            spec = spec[1:-1]
        repo = os.path.join(cwd, os.path.expanduser(spec))   # an absolute spec wins
        if rl.common_dir(repo) is None:
            c_repo, c_key = cwd_key(rl, cwd)
            deny(rl, f"`ledger:` path {repo!r} is not inside a git repository", c_repo, c_key)
            return 0
        branch = branch_of(rl, repo)
        if plan is not None:
            if branch and not is_default(rl, repo, branch):
                deny(rl, f"`plan:{plan}` is only for the default branch or a detached HEAD, but "
                         f"{repo!r} has feature branch {branch!r} checked out: drop `| plan:{plan}` "
                         f"so the round counts under branch:{branch}", repo, f"branch:{branch}")
                return 0
            key = f"plan:{plan}"
        elif branch:
            key = f"branch:{branch}"
        else:
            deny(rl, f"{repo!r} is on a detached HEAD, so there is no branch key: add "
                     f"`| plan:<ticket>`", repo, None)
            return 0

        tool_use_id, id_source = payload.get("tool_use_id"), "payload"
        if not isinstance(tool_use_id, str) or not tool_use_id:
            ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
            session = str(payload.get("session_id") or "nosession")
            digest = hashlib.sha256(brief.encode("utf-8")).hexdigest()[:12]
            tool_use_id, id_source = f"gen:{session}:{ts}:{digest}", "generated"

        override = "; ".join(v for v in line_values(brief, RE_OVERRIDE) if v.strip()) or None
        decision, n = rl.record(rl.ledger_dir(repo), key, tool_use_id, id_source, agent,
                                override=override)
    except Exception as exc:            # LedgerError, git failure, anything unforeseen
        ledger_error(str(exc) or type(exc).__name__)
        return 0

    if decision != "deny":                 # allow, override, or an older row's ask
        return 0
    emit("deny", f"codex-cap-gate: the Codex cap is reached: this would be round {n + 1} for {key} "
                 f"(cap {rl.CAP}, counted across sessions in this clone's review ledger); not counted. "
                 f"Your call, no human prompt. Recommended: stop -- run a bounded fresh-verifier on the "
                 f"remaining fix, or hand to human review if it is not bounded-eligible. Only for a "
                 f"named review-policy trigger, dispatch again with a line `cap-override: <trigger>` "
                 f"outside code fences; the round is then counted with that reason.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:               # emit() itself failed: no JSON possible
        sys.stderr.write(f"codex-cap-gate: ledger error {exc}; count unknown\n")
        sys.exit(1)
