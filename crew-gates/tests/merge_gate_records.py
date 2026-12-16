"""Shared fixtures for the merge-gate tests: transcript record builders and a
harness that runs the hook as a subprocess with a PreToolUse payload on stdin, exactly
as Claude Code does, and reads the deny decision from stdout. `gh` is a fake executable
on PATH that reports the check states a test sets, and logs its calls.
"""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hooks",
                    "merge-gate.py")
T3_MERGE = "mcp__t3-code__pull_request_merge"
AGENT_MSG = ('[T3 Code: the agent in T3 thread "mcp:launch:abc" sent this message, '
             'not the user.]\n')

FAKE_GH = """#!/usr/bin/env bash
echo "$*" >> "$FAKE_GH_LOG"
if [ -n "${FAKE_PWD_LOG:-}" ]; then pwd -P >> "$FAKE_PWD_LOG"; fi
case "$1 $2" in
  "repo view")
    if [ -n "${FAKE_REPO:-}" ]; then printf '{"nameWithOwner":"%s"}' "$FAKE_REPO"; exit 0; fi
    echo "fake gh: not a git repository" >&2; exit 1 ;;
  "pr checks") ;;
  *) echo "fake gh: unexpected: $*" >&2; exit 2 ;;
esac
case " $* " in
  *" --required "*)
    if [ -n "${FAKE_REQUIRED_NONE:-}" ]; then
      echo "no required checks reported on the 'x' branch" >&2; exit 1
    fi
    [ -n "${FAKE_REQUIRED+x}" ] && { printf '%s' "$FAKE_REQUIRED"; exit 0; } ;;
esac
if [ -n "${FAKE_GH_ERROR:-}" ]; then echo "$FAKE_GH_ERROR" >&2; exit 1; fi
printf '%s' "${FAKE_ALL:-[]}"
"""


def owner(text):
    return {"type": "user", "userType": "external",
            "message": {"role": "user", "content": text}}


def agent(text):
    return {"type": "user", "promptSource": "sdk", "userType": "external",
            "message": {"role": "user", "content": AGENT_MSG + text}}


def human(text):
    """A message typed by a person in the CLI / desktop / VS Code: the harness marks it."""
    return {"type": "user", "userType": "external", "promptSource": "typed",
            "turnOrigin": "human", "origin": {"kind": "human"},
            "message": {"role": "user", "content": text}}


def t3_typed(text):
    """T3 writes an owner-typed message, an agent message and a watch notice alike."""
    return {"type": "user", "userType": "external", "entrypoint": "t3-code",
            "promptSource": "sdk", "turnOrigin": "sdk", "rowSource": "local",
            "message": {"role": "user", "content": text}}


def with_origin(text, **fields):
    rec = {"type": "user", "userType": "external",
           "message": {"role": "user", "content": text}}
    rec.update(fields)
    return rec


def notification(text):
    return {"type": "user", "message": {"role": "user", "content": (
        "<task-notification>\n<summary>done</summary>\n" + text + "\n</task-notification>")}}


def tool_result(text):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t1", "content": text}]}}


def sidechain(text):
    return {"type": "user", "isSidechain": True,
            "message": {"role": "user", "content": text}}


def meta(text):
    return {"type": "user", "isMeta": True, "message": {"role": "user", "content": text}}


def assistant(text):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "text", "text": text}]}}


def said(text, mid="m1"):
    """One text block of the agent's message `mid` (a message can span several records)."""
    return {"type": "assistant", "message": {"id": mid, "role": "assistant", "content": [
        {"type": "text", "text": text}]}}


def tool_use(name, use_id, mid="m9", **tool_input):
    return {"type": "assistant", "message": {"id": mid, "role": "assistant", "content": [
        {"type": "tool_use", "id": use_id, "name": name, "input": tool_input}]}}


def result(use_id, text="ok", tool_use_result=None):
    rec = {"type": "user", "userType": "external", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": use_id, "content": text}]}}
    if tool_use_result is not None:
        rec["toolUseResult"] = tool_use_result
    return rec


def dialog_shaped(answer):
    """A toolUseResult with AskUserQuestion's keys; the answer is the label or free text."""
    q = "Which next step?"
    return {"questions": [{"question": q, "header": "Next", "multiSelect": False,
                           "options": [{"label": "Merge #93", "description": "a"},
                                       {"label": "Wait", "description": "b"}]}],
            "answers": {q: answer}}


def dialog(answer, use_id="q1"):
    """The agent asks with AskUserQuestion; the answer comes back as a tool result."""
    return [tool_use("AskUserQuestion", use_id, mid="mq",
                     questions=dialog_shaped(answer)["questions"]),
            result(use_id, f'Your questions have been answered: "Which next step?"="{answer}".',
                   dialog_shaped(answer))]


def send_to_user(message, use_id="s1", mid="ms"):
    return [tool_use("mcp__t3-code__send_to_user", use_id, mid=mid, message=message),
            result(use_id, "shown")]


def compact(text):
    return {"type": "user", "isCompactSummary": True,
            "message": {"role": "user", "content": text}}


def mid_turn(text, trailer=True, role="system", rtype="api-request-blob"):
    """What the harness stores for a message the owner sent while the turn ran."""
    body = "The user sent a new message while you were working:\n" + text
    if trailer:
        body += ("\n\nThis is how Claude Code surfaces messages the user sends mid-turn "
                 "— within the running turn. Address it.\n\nUserPromptSubmit hook "
                 "additional context: merge #999")
    return {"type": rtype, "hash": "h", "message": {"role": role, "content": [
        {"type": "text", "text": body}]}}


def checks(**buckets):
    return json.dumps([{"name": n, "bucket": b} for n, b in buckets.items()])


class GateCase(unittest.TestCase):
    """Base class with the hook harness; holds no tests."""

    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory()
        cls.bin = os.path.join(cls.td.name, "bin")
        os.mkdir(cls.bin)
        gh = os.path.join(cls.bin, "gh")
        with open(gh, "w") as fh:
            fh.write(FAKE_GH)
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IXUSR)
        cls.log = os.path.join(cls.td.name, "gh.log")
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        cls.td.cleanup()

    def setUp(self):
        open(self.log, "w").close()

    def transcript(self, *recs):
        type(self).n += 1
        path = os.path.join(self.td.name, f"t{self.n}.jsonl")
        with open(path, "w") as fh:
            fh.write("\n".join(json.dumps(r) for r in recs) + "\n")
        return path

    def gh_calls(self):
        with open(self.log) as fh:
            return [ln.strip() for ln in fh if ln.strip()]

    def hook(self, tool, ti, recs, gh_env=None, raw=None, cwd=None):
        """(returncode, deny reason or None, stderr, stdout)."""
        payload = {"tool_name": tool, "tool_input": ti,
                   "transcript_path": self.transcript(*recs) if recs is not None else None}
        if cwd:
            payload["cwd"] = cwd
        env = dict(os.environ)
        env["PATH"] = self.bin + os.pathsep + env["PATH"]
        env["FAKE_GH_LOG"] = self.log
        for k in ("FAKE_REQUIRED", "FAKE_REQUIRED_NONE", "FAKE_ALL", "FAKE_GH_ERROR",
                  "FAKE_REPO", "FAKE_PWD_LOG"):
            env.pop(k, None)
        env.update(gh_env or {})
        proc = subprocess.run([sys.executable, HOOK],
                              input=raw if raw is not None else json.dumps(payload),
                              capture_output=True, text=True, env=env, timeout=60)
        reason = None
        if proc.stdout.strip():
            out = json.loads(proc.stdout)["hookSpecificOutput"]
            self.assertEqual(out["hookEventName"], "PreToolUse")
            self.assertEqual(out["permissionDecision"], "deny")
            reason = out["permissionDecisionReason"]
        return proc.returncode, reason, proc.stderr, proc.stdout

    def bash(self, command, recs, **kw):
        return self.hook("Bash", {"command": command}, recs, **kw)

    def assertDenied(self, result, *needles):
        rc, reason, err, _ = result
        self.assertEqual(rc, 0, err)
        self.assertIsNotNone(reason, "expected a deny, got none")
        self.assertTrue(reason.startswith("merge-gate: "), reason)
        for n in needles:
            self.assertIn(n, reason)

    def assertPasses(self, result):
        rc, reason, err, out = result
        self.assertEqual(rc, 0, err)
        self.assertIsNone(reason, reason)
        self.assertEqual(out.strip(), "", "an allow must print nothing")

    READY = said("Review done, CI green.\n\nReady to merge: #93, #95")

    def allowed_prs(self, recs, prs=(46, 118, 7)):
        """The PRs among `prs` the hook lets merge in o/r after `recs`."""
        return [pr for pr in prs
                if self.bash(f"gh pr merge {pr} -R o/r", recs)[1] is None]
