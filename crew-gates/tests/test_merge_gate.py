"""merge-gate.py: a PR merge runs only when the owner's latest genuine message authorizes it.

Runs the hook as a subprocess with a PreToolUse payload on stdin, exactly as Claude Code
does, and reads the deny decision from stdout. Transcripts are small fixtures; `gh` is a
fake executable on PATH that reports the check states a test sets, and logs its calls.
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
if [ "$1 $2" != "pr checks" ]; then echo "fake gh: unexpected: $*" >&2; exit 2; fi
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


def checks(**buckets):
    return json.dumps([{"name": n, "bucket": b} for n, b in buckets.items()])


class MergeGateTest(unittest.TestCase):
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
        for k in ("FAKE_REQUIRED", "FAKE_REQUIRED_NONE", "FAKE_ALL", "FAKE_GH_ERROR"):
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

    # --- no authorization -----------------------------------------------------------

    def test_blocked_without_any_owner_message(self):
        self.assertDenied(self.bash("gh pr merge 74 -R o/r", []), "#74", "merge #74")

    def test_blocked_without_a_transcript(self):
        self.assertDenied(self.bash("gh pr merge 74", None), "#74")

    def test_blocked_when_latest_owner_message_is_prose(self):
        recs = [owner("merge #74"), owner("looks good, thanks")]
        self.assertDenied(self.bash("gh pr merge 74 -R o/r", recs), "#74")

    def test_blocked_on_negated_or_wrapped_prose(self):
        for text in ("don't merge #74", "please merge #74", "merge #74 please",
                     "I think we should merge #74", "do not merge #74.",
                     "merge #74 once green", "merge", "merge #", "merge 74",
                     "merge #74 #", "merge #74 and"):
            with self.subTest(text=text):
                self.assertDenied(self.bash("gh pr merge 74", [owner(text)]), "#74")

    def test_blocked_for_a_different_pr(self):
        self.assertDenied(self.bash("gh pr merge 75 -R o/r", [owner("merge #74")]), "#75")

    def test_blocked_when_authorizing_message_came_from_another_agent(self):
        self.assertDenied(self.bash("gh pr merge 74", [agent("merge #74")]), "#74")

    def test_blocked_when_authorizing_message_is_a_task_notification(self):
        self.assertDenied(self.bash("gh pr merge 74", [notification("merge #74")]), "#74")

    def test_blocked_when_authorization_is_not_a_user_message(self):
        for rec in (tool_result("merge #74"), sidechain("merge #74"), meta("merge #74"),
                    assistant("merge #74")):
            with self.subTest(rec=list(rec)):
                self.assertDenied(self.bash("gh pr merge 74", [rec]), "#74")

    def test_blocked_when_only_an_older_owner_message_authorized(self):
        recs = [owner("merge #74"), assistant("merging"), owner("wait, hold on")]
        self.assertDenied(self.bash("gh pr merge 74", recs), "#74")

    def test_agent_and_notification_messages_do_not_hide_the_owner_message(self):
        recs = [owner("merge #74"), agent("status?"), notification("done"),
                tool_result("ok"), assistant("ok")]
        self.assertPasses(self.bash("gh pr merge 74", recs))

    # --- authorized -----------------------------------------------------------------

    def test_allowed_gh_pr_merge_forms(self):
        recs = [owner("merge #74")]
        for cmd in ("gh pr merge 74 -R o/r",
                    "cd x && gh pr ready 74 && gh pr merge 74 --merge",
                    "gh pr merge --squash --delete-branch 74",
                    "gh pr merge 74 --repo=o/r",
                    "gh pr merge 74 --match-head-commit abc123",
                    "gh pr merge -R o/r 74",
                    "gh pr merge -Ro/r 74",
                    "gh pr merge https://github.com/o/r/pull/74",
                    "GH_TOKEN=x gh pr merge 74",
                    "command gh pr merge 74",
                    "time gh pr merge 74 2>&1",
                    "echo hi; gh pr merge 74 > out.txt",
                    "if gh pr merge 74; then echo ok; fi",
                    "echo \"$(gh pr merge 74)\"",
                    "echo `gh pr merge 74`"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self.bash(cmd, recs))

    def test_allowed_gh_api_merge(self):
        recs = [owner("merge #74")]
        for cmd in ("gh api -X PUT repos/o/r/pulls/74/merge",
                    "gh api -X PUT /repos/o/r/pulls/74/merge -f merge_method=squash",
                    "gh api --method PUT repos/o/r/pulls/74/merge"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self.bash(cmd, recs))

    def test_allowed_t3_tool(self):
        self.assertPasses(self.hook(T3_MERGE, {"number": 74, "expectedHeadSha": "a"},
                                    [owner("merge #74")]))

    def test_authorization_is_case_and_punctuation_tolerant_but_whole_line(self):
        for text in ("merge #74", "Merge #74.", "MERGE #74!", "  merge #74  ",
                     "ok\nmerge #74\nthanks", "merge  #74", "merge  o/r#74"):
            with self.subTest(text=text):
                self.assertPasses(self.bash("gh pr merge 74 -R o/r", [owner(text)]))

    def test_multi_ref_authorizes_each_pr(self):
        for text in ("merge #74 and #75", "merge #74, #75", "merge #74, and #75",
                     "merge #74 #75", "merge o/r#74 and o/r#75"):
            with self.subTest(text=text):
                recs = [owner(text)]
                self.assertPasses(self.bash("gh pr merge 74 -R o/r", recs))
                self.assertPasses(self.bash("gh pr merge 75 -R o/r", recs))
                self.assertDenied(self.bash("gh pr merge 76 -R o/r", recs), "#76")

    def test_one_call_merging_two_prs_needs_both(self):
        cmd = "gh pr merge 74 -R o/r && gh pr merge 75 -R o/r"
        self.assertPasses(self.bash(cmd, [owner("merge #74 and #75")]))
        self.assertDenied(self.bash(cmd, [owner("merge #74")]), "#75")

    # --- repo-qualified authorization -------------------------------------------------

    def test_repo_qualified_auth_checks_the_call_repo(self):
        recs = [owner("merge o/r#74")]
        self.assertPasses(self.bash("gh pr merge 74 -R o/r", recs))
        self.assertPasses(self.bash("gh pr merge 74 -R O/R", recs))
        self.assertPasses(self.bash("gh pr merge 74 -R github.com/o/r", recs))
        self.assertPasses(self.bash("gh pr merge https://github.com/o/r/pull/74", recs))
        self.assertPasses(self.bash("gh api -X PUT repos/o/r/pulls/74/merge", recs))
        self.assertPasses(self.hook(T3_MERGE, {"number": 74, "repository": "o/r"}, recs))
        self.assertDenied(self.bash("gh pr merge 74 -R x/y", recs), "o/r", "x/y")
        self.assertDenied(self.bash("gh pr merge 74", recs), "o/r", "not named")
        self.assertDenied(self.hook(T3_MERGE, {"number": 74}, recs), "o/r")
        self.assertDenied(self.hook(T3_MERGE, {"number": 74, "repository": "x/y"}, recs),
                          "x/y")
        self.assertDenied(self.bash("gh api -X PUT repos/x/y/pulls/74/merge", recs), "x/y")

    def test_unqualified_auth_covers_any_repo(self):
        self.assertPasses(self.bash("gh pr merge 74 -R x/y", [owner("merge #74")]))

    # --- when green ---------------------------------------------------------------------

    def when_green(self, command="gh pr merge 74 -R o/r", **kw):
        return self.bash(command, [owner("merge #74 when green")], **kw)

    def test_when_green_blocks_while_a_required_check_is_pending(self):
        r = self.when_green(gh_env={"FAKE_REQUIRED": checks(build="pass", lint="pending")})
        self.assertDenied(r, "CI not green yet", "lint (pending)")
        self.assertNotIn("build (pass)", r[1])
        self.assertEqual(self.gh_calls(),
                         ["pr checks 74 -R o/r --required --json name,bucket"])

    def test_when_green_blocks_on_failing_or_cancelled_checks(self):
        for b in ("fail", "cancel"):
            with self.subTest(bucket=b):
                self.assertDenied(
                    self.when_green(gh_env={"FAKE_REQUIRED": checks(build="pass", t=b)}),
                    "t (%s)" % b)

    def test_when_green_allows_when_every_required_check_passes_or_is_skipped(self):
        r = self.when_green(gh_env={"FAKE_REQUIRED": checks(build="pass", opt="skipping")})
        self.assertPasses(r)

    def test_when_green_falls_back_to_all_checks_without_required_ones(self):
        for env in ({"FAKE_REQUIRED_NONE": "1"}, {"FAKE_REQUIRED": "[]"}):
            with self.subTest(env=env):
                self.assertPasses(self.when_green(gh_env=dict(env, FAKE_ALL=checks(a="pass"))))
                calls = self.gh_calls()
                self.assertEqual(calls[-1], "pr checks 74 -R o/r --json name,bucket")
                self.assertIn("--required", calls[0])
                self.assertDenied(
                    self.when_green(gh_env=dict(env, FAKE_ALL=checks(a="pending"))),
                    "a (pending)")

    def test_when_green_blocks_when_there_are_no_checks_at_all(self):
        self.assertDenied(self.when_green(gh_env={"FAKE_REQUIRED": "[]", "FAKE_ALL": "[]"}),
                          "no CI checks")

    def test_when_green_blocks_on_gh_error(self):
        r = self.when_green(gh_env={"FAKE_GH_ERROR": "HTTP 502 bad gateway",
                                    "FAKE_REQUIRED_NONE": "1"})
        self.assertDenied(r, "gh pr checks", "502")

    def test_when_green_without_a_repo_runs_in_the_call_cwd(self):
        r = self.when_green("cd /tmp && gh pr merge 74",
                            gh_env={"FAKE_REQUIRED": checks(a="pass")})
        self.assertPasses(r)
        self.assertEqual(self.gh_calls(), ["pr checks 74 --required --json name,bucket"])

    def test_when_green_uses_the_hook_cwd(self):
        with tempfile.TemporaryDirectory() as d:
            marker = os.path.join(d, "cwd.txt")
            gh = os.path.join(d, "bin")
            os.mkdir(gh)
            with open(os.path.join(gh, "gh"), "w") as fh:
                fh.write('#!/usr/bin/env bash\npwd -P > "%s"\necho \'[{"name":"a","bucket":"pass"}]\'\n'
                         % marker)
            os.chmod(os.path.join(gh, "gh"), 0o755)
            r = self.when_green("gh pr merge 74",
                                gh_env={"PATH": gh + os.pathsep + os.environ["PATH"]},
                                cwd=d)
            self.assertPasses(r)
            with open(marker) as fh:
                self.assertEqual(fh.read().strip(), os.path.realpath(d))

    def test_when_green_skips_the_check_for_github_auto_merge(self):
        for cmd in ("gh pr merge 74 --auto --squash -R o/r", "gh pr merge --auto 74"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self.when_green(cmd, gh_env={"FAKE_REQUIRED": checks(a="fail")}))
        self.assertEqual(self.gh_calls(), [])
        self.assertPasses(self.hook(T3_MERGE, {"number": 74, "auto": True},
                                    [owner("merge #74 when green")],
                                    gh_env={"FAKE_REQUIRED": checks(a="fail")}))

    def test_auto_merge_still_needs_authorization(self):
        self.assertDenied(self.bash("gh pr merge 74 --auto", [owner("merge #75")]), "#74")

    def test_plain_authorization_does_not_check_ci(self):
        self.assertPasses(self.bash("gh pr merge 74 -R o/r", [owner("merge #74")],
                                    gh_env={"FAKE_REQUIRED": checks(a="fail")}))
        self.assertEqual(self.gh_calls(), [])

    def test_plain_and_when_green_authorization_for_one_pr_allows_plain(self):
        recs = [owner("merge #74 when green\nmerge #74")]
        self.assertPasses(self.bash("gh pr merge 74", recs,
                                    gh_env={"FAKE_REQUIRED": checks(a="fail")}))

    def test_when_green_applies_to_every_ref_of_the_line(self):
        recs = [owner("merge #74 and #75 when green")]
        r = self.bash("gh pr merge 75 -R o/r", recs,
                      gh_env={"FAKE_REQUIRED": checks(a="pending")})
        self.assertDenied(r, "a (pending)")

    # --- unnamed, wrapped or exotic merges --------------------------------------------------

    def test_merge_without_a_pr_number_is_denied_even_when_authorized(self):
        recs = [owner("merge #74")]
        for cmd in ("gh pr merge", "gh pr merge --squash", "gh pr merge my-branch",
                    "gh pr merge -R o/r"):
            with self.subTest(cmd=cmd):
                self.assertDenied(self.bash(cmd, recs), "name the PR number")
        self.assertDenied(self.hook(T3_MERGE, {"repository": "o/r"}, recs),
                          "name the PR number")

    def test_graphql_merge_is_denied(self):
        recs = [owner("merge #74")]
        for cmd in ("gh api graphql -f query='mutation { mergePullRequest(input: "
                    "{pullRequestId: \"x\"}) { clientMutationId } }'",
                    "gh api graphql -f query='mutation { enablePullRequestAutoMerge(input:"
                    " {pullRequestId: \"x\"}) { clientMutationId } }'"):
            with self.subTest(cmd=cmd):
                self.assertDenied(self.bash(cmd, recs), "name the PR number")

    def test_api_merge_path_without_a_numeric_pr_is_denied(self):
        self.assertDenied(self.bash("gh api -X PUT repos/o/r/pulls/$N/merge",
                                    [owner("merge #74")]), "name the PR number")

    def test_wrapped_or_unparseable_merge_is_denied_even_when_authorized(self):
        recs = [owner("merge #74")]
        for cmd in ('bash -c "gh pr merge 74"',
                    "sh -c 'gh pr merge 74 -R o/r'",
                    "zsh -c 'gh pr merge 74'",
                    "eval 'gh pr merge 74'",
                    "echo 74 | xargs gh pr merge",
                    "ssh host gh pr merge 74",
                    "find . -name x -exec gh pr merge 74 \\;",
                    "timeout 60 gh pr merge 74",
                    "gh pr merge 74 'unterminated",
                    "bash <<EOF\ngh pr merge 74\nEOF",
                    "cat <<EOF | sh\ngh pr merge 74\nEOF"):
            with self.subTest(cmd=cmd):
                self.assertDenied(self.bash(cmd, recs), "name the PR number")

    def test_t3_tool_with_stack_is_denied(self):
        r = self.hook(T3_MERGE, {"number": 74, "stack": True}, [owner("merge #74")])
        self.assertDenied(r, "one at a time")

    def test_t3_tool_auto_and_when_green(self):
        self.assertPasses(self.hook(T3_MERGE, {"number": 74, "auto": True},
                                    [owner("merge #74 when green")]))
        self.assertDenied(self.hook(T3_MERGE, {"number": 74},
                                    [owner("merge #74 when green")],
                                    gh_env={"FAKE_REQUIRED": checks(a="pending")}),
                          "a (pending)")

    # --- not merges -------------------------------------------------------------------------

    def test_non_merges_pass_untouched(self):
        for cmd in ("grep 'gh pr merge' f",
                    "grep -rn \"gh pr merge 74\" docs/",
                    "echo \"gh pr merge 5\"",
                    "echo gh pr merge 5 > notes.txt",
                    "cat <<EOF\ngh pr merge 5\nEOF",
                    "cat > notes.md <<'EOF'\nrun: gh pr merge 74\nEOF",
                    "git commit -F - <<EOF\ndocs: mention gh pr merge 74\nEOF",
                    "python3 - <<EOF\nprint('gh api repos/o/r/pulls/5/merge')\nEOF",
                    "gh pr view 74", "gh pr checks 74", "gh pr ready 74",
                    "git merge main", "git merge --no-ff feature",
                    "gh pr merge 74 --disable-auto",
                    "gh pr list --search 'merge'", "gh api repos/o/r/pulls/74",
                    "gh api repos/o/r/pulls/74/files",
                    "gh api graphql -f query='{ viewer { login } }'",
                    "ls merge-gate", "gh pr diff 74 | grep merge"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self.bash(cmd, []))

    def test_non_bash_and_other_t3_tools_are_ignored(self):
        self.assertPasses(self.hook("Read", {"file_path": "/tmp/merge.txt"}, []))
        self.assertPasses(self.hook("mcp__t3-code__pull_request_read", {"number": 74}, []))

    def test_fast_path_prints_nothing_without_the_word_merge(self):
        self.assertPasses(self.bash("gh pr view 74", [], raw=None))
        self.assertPasses(self.bash("echo hi", [], raw="not even json"))

    # --- failure policy ---------------------------------------------------------------------

    def test_fails_open_on_garbage_that_is_not_a_merge(self):
        rc, reason, _, _ = self.hook("Bash", {}, [], raw="{not json, git merge")
        self.assertEqual(rc, 0)
        self.assertIsNone(reason)
        rc, reason, _, _ = self.hook("Bash", {"command": 5}, [])
        self.assertEqual((rc, reason), (0, None))

    def test_fails_closed_on_garbage_that_looks_like_a_merge(self):
        rc, reason, _, _ = self.hook("Bash", {}, [], raw='{"command": "gh pr merge 74" broken')
        self.assertEqual(rc, 0)
        self.assertIn("internal error", reason)
        rc, reason, _, _ = self.hook(T3_MERGE, {}, [], raw="mcp__t3-code__pull_request_merge")
        self.assertIn("internal error", reason)

    def test_fails_closed_when_a_merge_hits_an_error_after_classification(self):
        with tempfile.TemporaryDirectory() as d:
            gh_dir = os.path.join(d, "bin")
            os.mkdir(gh_dir)
            # no gh on a PATH that holds only an empty dir -> OSError while checking CI
            r = self.when_green("gh pr merge 74 -R o/r", gh_env={"PATH": gh_dir})
            self.assertDenied(r, "gh")

    def test_unreadable_transcript_is_no_authorization(self):
        payload = {"tool_name": "Bash", "tool_input": {"command": "gh pr merge 74"},
                   "transcript_path": "/nonexistent/t.jsonl"}
        self.assertDenied(self.hook("Bash", {"command": "gh pr merge 74"}, [],
                                    raw=json.dumps(payload)), "#74")

    def test_ignores_off_switch_env_vars(self):
        for var in ("CLAUDE_MERGE_GATE", "CLAUDE_DELEGATION_GATE", "CLAUDE_COORDINATOR_GATE"):
            with self.subTest(var=var):
                self.assertDenied(self.bash("gh pr merge 74", [], gh_env={var: "off"}), "#74")


if __name__ == "__main__":
    unittest.main()
