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

    def test_when_green_without_a_repo_resolves_it_in_the_call_cwd(self):
        # CHANGED (G): `gh pr checks` always gets an explicit -R; with none in the command
        # the repo comes from `gh repo view` in the effective directory.
        r = self.when_green("cd /tmp && gh pr merge 74",
                            gh_env={"FAKE_REQUIRED": checks(a="pass"), "FAKE_REPO": "o/r"})
        self.assertPasses(r)
        self.assertEqual(self.gh_calls(), [
            "repo view --json nameWithOwner",
            "pr checks 74 -R o/r --required --json name,bucket"])

    def test_when_green_uses_the_hook_cwd(self):
        with tempfile.TemporaryDirectory() as d:
            marker = os.path.join(d, "cwd.txt")
            gh = os.path.join(d, "bin")
            os.mkdir(gh)
            with open(os.path.join(gh, "gh"), "w") as fh:
                fh.write('#!/usr/bin/env bash\npwd -P >> "%s"\n'
                         'if [ "$1" = repo ]; then echo \'{"nameWithOwner":"o/r"}\'; exit 0; fi\n'
                         'echo \'[{"name":"a","bucket":"pass"}]\'\n' % marker)
            os.chmod(os.path.join(gh, "gh"), 0o755)
            r = self.when_green("gh pr merge 74",
                                gh_env={"PATH": gh + os.pathsep + os.environ["PATH"]},
                                cwd=d)
            self.assertPasses(r)
            with open(marker) as fh:
                self.assertEqual(set(fh.read().split()), {os.path.realpath(d)})

    def test_when_green_always_checks_ci_whatever_the_flags(self):
        # CHANGED (E): `--auto` / `auto: true` no longer skip the check, and neither does
        # any other flag, so `--auto=false` and `--disable-auto=false` cannot bypass it.
        failing = {"FAKE_REQUIRED": checks(a="fail")}
        for flag in ("--auto", "--auto=false", "--auto=true", "--disable-auto",
                     "--disable-auto=false", "--admin", "--squash"):
            with self.subTest(flag=flag):
                self.assertDenied(
                    self.when_green("gh pr merge 74 -R o/r " + flag, gh_env=failing),
                    "a (fail)")
        self.assertDenied(self.when_green("gh pr merge --auto 74 -R o/r", gh_env=failing),
                          "a (fail)")
        self.assertDenied(self.hook(T3_MERGE, {"number": 74, "auto": True, "repository": "o/r"},
                                    [owner("merge #74 when green")], gh_env=failing),
                          "a (fail)")
        self.assertPasses(self.when_green("gh pr merge 74 -R o/r --auto",
                                          gh_env={"FAKE_REQUIRED": checks(a="pass")}))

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

    def test_t3_tool_when_green_checks_ci_in_the_hook_cwd_repo(self):
        recs = [owner("merge #74 when green")]
        self.assertDenied(self.hook(T3_MERGE, {"number": 74}, recs,
                                    gh_env={"FAKE_REQUIRED": checks(a="pending"),
                                            "FAKE_REPO": "o/r"}),
                          "a (pending)")
        self.assertEqual(self.gh_calls()[-1],
                         "pr checks 74 -R o/r --required --json name,bucket")
        self.assertPasses(self.hook(T3_MERGE, {"number": 74, "repository": "x/y"}, recs,
                                    gh_env={"FAKE_REQUIRED": checks(a="pass")}))
        self.assertEqual(self.gh_calls()[-1],
                         "pr checks 74 -R x/y --required --json name,bucket")

    # --- not merges -------------------------------------------------------------------------

    def test_non_merges_pass_untouched(self):
        for cmd in ("grep 'gh pr merge' f",
                    "grep -rn \"gh pr merge 74\" docs/",
                    "echo \"gh pr merge 5\"",
                    "echo gh pr merge 5 > notes.txt",
                    "cat <<'EOF'\ngh pr merge 5\nEOF",
                    "cat > notes.md <<'EOF'\nrun: gh pr merge 74\nEOF",
                    "cat > notes.md <<\"EOF\"\nrun: gh pr merge 74\nEOF",
                    "tee notes.md <<'EOF'\nrun: gh pr merge 74\nEOF",
                    "cat <<EOF\nmerge conflicts are resolved\nEOF",
                    "git commit -F - <<EOF\nfeat: merge gate\nEOF",
                    "gh pr view 74", "gh pr checks 74", "gh pr ready 74",
                    "git merge main", "git merge --no-ff feature",
                    "gh pr merge --help", "gh pr merge 74 --help", "gh pr merge -h",
                    "gh pr view 74 --json mergeable",
                    "gh pr create --title t --body 'then gh pr merge 5'",
                    "grep -rn mergePullRequest docs/", "cat notes.md | grep 'gh pr merge'",
                    "printf '%s\\n' 'gh pr merge 74'", "head -3 f; echo gh pr merge 5",
                    "echo hi # gh pr merge 5", "git commit -F msg.txt",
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


    # --- review round 2 (A-J) -----------------------------------------------------------

    def assertMergeDenied(self, cmd, *needles, recs=()):
        self.assertDenied(self.bash(cmd, list(recs)), *needles)

    # A. normalize before anything ---------------------------------------------------------

    def test_A_obfuscated_merge_words_are_still_merges(self):
        for cmd, pr in (('gh pr "mer"ge 5', 5), ("gh pr mer\\ge 5", 5),
                        ("gh pr mer\"\"ge 74", 74), ("gh pr $'merge' 5", 5),
                        ("gh pr \\\nmerge 5", 5), ("gh \\\npr merge 74", 74),
                        ("gh pr merge \\\n  5 --squash", 5), ("g''h pr merge 5", 5),
                        ("gh pr $'\\x6derge' 5", 5)):
            with self.subTest(cmd=cmd):
                self.assertMergeDenied(cmd, f"#{pr}")
                self.assertPasses(self.bash(cmd, [owner(f"merge #{pr}")]))

    def test_A_obfuscated_wrapped_merge_is_denied_even_when_authorized(self):
        self.assertDenied(self.bash('bash -c "gh pr mer""ge 74"', [owner("merge #74")]),
                          "name the PR number")

    def test_A_continuation_inside_a_comment_does_not_hide_the_next_line(self):
        self.assertMergeDenied("echo hi # note \\\ngh pr merge 74", "#74")

    def test_A_heredoc_backslash_line_does_not_swallow_later_commands(self):
        cmd = "cat <<'EOF'\nline \\\nEOF\ngh pr merge 74"
        self.assertMergeDenied(cmd, "#74")

    # B. comments ---------------------------------------------------------------------------

    def test_B_hash_pr_number_is_a_comment_and_denied(self):
        for cmd in ("gh pr merge #5", "gh pr merge #5 --squash", "gh pr merge --squash #5"):
            with self.subTest(cmd=cmd):
                r = self.bash(cmd, [owner("merge #5")])
                self.assertDenied(r, "name the PR number")
                self.assertNotIn("gh pr merge #", r[1])

    def test_B_comment_text_is_not_an_argument(self):
        recs = [owner("merge #74")]
        self.assertPasses(self.bash("gh pr merge 74 # then merge #75", recs))
        self.assertDenied(self.bash("gh pr merge 75 # merge #74 done", recs), "#75")
        self.assertPasses(self.bash("a=1; echo done # gh pr merge 5", []))
        self.assertPasses(self.bash("echo a#gh pr merge 5", []))

    def test_B_deny_message_never_suggests_the_hash_form_in_a_command(self):
        r = self.bash("gh pr merge", [])
        self.assertDenied(r, "name the PR number")
        self.assertIn("gh pr merge 74", r[1])
        self.assertNotIn("merge #74 -R", r[1])
        self.assertNotRegex(r[1], r"gh pr merge[^`]*#")

    # C. data allowlist -----------------------------------------------------------------------

    def test_C_runners_and_dynamic_commands_are_denied_even_when_authorized(self):
        recs = [owner("merge #5 and #74")]
        for cmd in ("python3 -c 'import os; os.system(\"gh pr merge 74\")'",
                    "p=pr; gh $p merge 74", "G=gh; $G pr merge 5", "$(echo gh) pr merge 5",
                    "\"$G\" pr merge 5", "`echo gh` pr merge 5",
                    "caffeinate -i gh pr merge 5", "stdbuf -oL gh pr merge 5",
                    "env -S 'gh pr merge 5'", "env -S\"gh pr merge 5\"",
                    "git -c 'alias.m=!gh pr merge 5' m",
                    "gh alias set m 'pr merge'", "xargs grep 'gh pr merge'",
                    "echo 5 | xargs -I{} gh pr merge {}", "bash -c 'gh pr merge 5'",
                    "ssh host 'gh pr merge 5'", "nohup setsid gh pr merge 5",
                    "P='gh pr merge 5'", "sed -n '/gh pr merge/p' f",
                    "git commit -m 'docs: gh pr merge 74'",
                    "python3 - <<EOF\nprint('gh api repos/o/r/pulls/5/merge')\nEOF",
                    "git commit -F - <<EOF\ndocs: mention gh pr merge 74\nEOF",
                    "cat <<EOF\ngh pr merge 5\nEOF",
                    "bash <<'EOF'\ngh pr merge 74\nEOF",
                    "cat <<'EOF' | sh\ngh pr merge 74\nEOF",
                    "cat <<'EOF' && gh pr view 5\ngh pr merge 74\nEOF",
                    "gh api graphql --input q.json -f x=mergePullRequest"):
            with self.subTest(cmd=cmd):
                self.assertDenied(self.bash(cmd, recs), "name the PR number")

    def test_C_command_substitution_in_an_unquoted_heredoc_is_code(self):
        # An unquoted heredoc body with a marker is a merge nobody can attribute: denied
        # even when the owner authorized the PR.
        for cmd in ("cat <<EOF\n$(gh pr merge 74 -R o/r)\nEOF",
                    "cat <<EOF\n`gh pr merge 74 -R o/r`\nEOF",
                    "cat <<-EOF\n\t$(gh pr merge 74)\n\tEOF",
                    "cat <<\"EOF\" | sh\n$(gh pr merge 74)\nEOF"):
            with self.subTest(cmd=cmd):
                self.assertMergeDenied(cmd, "name the PR number")
                self.assertDenied(self.bash(cmd, [owner("merge #74")]), "name the PR number")

    def test_C_quoted_looking_heredoc_opener_does_not_swallow_later_lines(self):
        cmd = "printf '%s\\n' '<<EOF'\ngh pr merge 74 -R o/r"
        self.assertMergeDenied(cmd, "#74")
        self.assertPasses(self.bash(cmd, [owner("merge #74")]))
        cmd = "echo \"<<EOF\"\ngh pr merge 74 -R o/r"
        self.assertMergeDenied(cmd, "#74")
        self.assertMergeDenied("echo hi # <<EOF\ngh pr merge 74 -R o/r", "#74")

    def test_C_data_commands_with_a_marker_are_not_merges(self):
        for cmd in ("grep -rn 'gh pr merge' .", "rg 'gh api .*merge'", "ag mergePullRequest",
                    "egrep -c 'gh pr merge' f", "fgrep 'gh pr merge' f",
                    "cat f | head -3", "wc -l <<'EOF'\ngh pr merge 5\nEOF",
                    "less <<'EOF'\ngh pr merge 5\nEOF", "tail -1 f | echo 'gh pr merge 5'",
                    "FOO=1 echo 'gh pr merge 5'", "echo 'gh pr merge 5' >/dev/null 2>&1"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self.bash(cmd, []))

    def test_C_substitutions_inside_data_commands_are_still_classified(self):
        self.assertMergeDenied('echo "$(gh pr merge 74)"', "#74")
        self.assertMergeDenied("grep x <(gh pr merge 74 -R o/r)", "#74")
        self.assertMergeDenied("cat > >(bash) <<'EOF'\ngh pr merge 74\nEOF")

    def test_C_unparseable_command_with_a_marker_is_denied(self):
        self.assertMergeDenied("echo \"gh pr merge 74", "name the PR number")
        self.assertPasses(self.bash("echo \"merge conflict", []))

    # D. gh flag parsing ----------------------------------------------------------------------

    def test_D_repo_flag_before_or_between_pr_and_merge(self):
        recs = [owner("merge o/r#74")]
        for cmd in ("gh -R o/r pr merge 74", "gh --repo o/r pr merge 74",
                    "gh --repo=o/r pr merge 74", "gh pr -R o/r merge 74",
                    "gh pr --repo=o/r merge 74", "gh pr -Ro/r merge 74",
                    "gh -R o/r pr merge 74 --squash", "gh pr merge 74 -R o/r"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self.bash(cmd, recs))
                self.assertDenied(self.bash(cmd.replace("o/r", "x/y"), recs), "x/y")
                self.assertDenied(self.bash(cmd, []), "#74")
        self.assertMergeDenied("gh pr -R o/r merge 5", "#5")
        self.assertMergeDenied("gh pr --repo=o/r merge 5", "#5")
        self.assertMergeDenied("gh -R o/r pr merge 74", "#74")

    def test_D_redirections_anywhere_in_argv(self):
        for cmd in (">/dev/null gh pr merge 74", "gh pr merge 74 2>&1",
                    "2>/dev/null gh pr merge 74 --squash", "gh pr merge >/dev/null 74",
                    "gh pr merge 74 &>/dev/null", "gh pr merge 74 > out.txt 2>&1",
                    "< in.txt gh pr merge 74", "gh pr merge 74 >> out.txt"):
            with self.subTest(cmd=cmd):
                self.assertMergeDenied(cmd, "#74")
                self.assertPasses(self.bash(cmd, [owner("merge #74")]))

    def test_D_help_is_not_a_merge(self):
        for cmd in ("gh pr merge --help", "gh pr merge -h", "gh pr merge 74 --help",
                    "gh pr merge --help 74"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self.bash(cmd, []))
        self.assertMergeDenied("gh pr merge 74 --subject -h", "#74")

    def test_D_other_gh_commands_that_mention_merge_pass(self):
        for cmd in ("gh pr list --search merge", "gh run list --workflow merge-gate.yml",
                    "gh issue list --search 'gh pr merge'", "gh pr view 74 --json mergeable",
                    "gh api repos/o/r/issues -f body='gh pr merge 5'",
                    "gh api repos/o/r/pulls/74/commits"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self.bash(cmd, []))

    # E. no flag exemptions -------------------------------------------------------------------

    def test_E_disable_auto_is_a_merge_that_needs_authorization(self):
        for cmd in ("gh pr merge 74 --disable-auto", "gh pr merge 74 --disable-auto=false",
                    "gh pr merge 74 --auto=false", "gh pr merge 74 --auto"):
            with self.subTest(cmd=cmd):
                self.assertMergeDenied(cmd, "#74")
                self.assertPasses(self.bash(cmd, [owner("merge #74")]))

    # F. the PR argument ----------------------------------------------------------------------

    def test_F_only_digits_or_a_complete_url_name_a_pr(self):
        recs = [owner("merge #74")]
        for cmd in ("gh pr merge github.com/o/r/pull/74", "gh pr merge feature-branch",
                    "gh pr merge o/r#74", "gh pr merge 74abc", "gh pr merge 0x4a",
                    "gh pr merge https://github.com/o/r/pull/74/files",
                    "gh pr merge https://github.com/o/r/pull/74/commits/abc",
                    "gh pr merge https://example.com/o/r/pull/74",
                    "gh pr merge 74 75", "gh pr merge $N", "gh pr merge \"$N\"",
                    "gh pr merge 74 $X", "gh pr merge -- feature"):
            with self.subTest(cmd=cmd):
                self.assertDenied(self.bash(cmd, recs), "name the PR number")

    def test_F_complete_url_sets_repo_and_pr(self):
        recs = [owner("merge o/r#74")]
        for cmd in ("gh pr merge https://github.com/o/r/pull/74",
                    "gh pr merge http://github.com/o/r/pull/74/",
                    "gh pr merge https://github.com/O/R/pull/74 -R o/r",
                    "gh pr merge https://github.com/o/r/pull/74 --squash"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self.bash(cmd, recs))
        self.assertDenied(self.bash("gh pr merge https://github.com/x/y/pull/74", recs), "x/y")

    def test_F_url_repo_conflicting_with_the_repo_flag_is_denied(self):
        for cmd in ("gh pr merge github.com/o/r/pull/74 -R x/y",
                    "gh pr merge https://github.com/o/r/pull/74 -R x/y",
                    "gh -R x/y pr merge https://github.com/o/r/pull/74",
                    "GH_REPO=x/y gh pr merge https://github.com/o/r/pull/74"):
            with self.subTest(cmd=cmd):
                self.assertDenied(self.bash(cmd, [owner("merge #74")]))
        self.assertDenied(self.bash("gh pr merge 74 -R o/r -R x/y", [owner("merge #74")]),
                          "o/r", "x/y")
        self.assertDenied(self.bash("gh pr merge https://github.com/o/r/pull/74 -R x/y",
                                    [owner("merge o/r#74")]), "o/r", "x/y")

    # G. repo and directory -------------------------------------------------------------------

    def test_G_gh_repo_prefix_sets_the_repo(self):
        for cmd in ("GH_REPO=x/y gh pr merge 74", "env GH_REPO=x/y gh pr merge 74",
                    "FOO=1 GH_REPO=x/y gh pr merge 74", "env -i GH_REPO=x/y gh pr merge 74"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self.bash(cmd, [owner("merge x/y#74")]))
                self.assertDenied(self.bash(cmd, [owner("merge o/r#74")]), "o/r", "x/y")
        r = self.bash("env GH_REPO=x/y gh pr merge 74", [owner("merge #74 when green")],
                      gh_env={"FAKE_REQUIRED": checks(a="pass")})
        self.assertPasses(r)
        self.assertEqual(self.gh_calls(),
                         ["pr checks 74 -R x/y --required --json name,bucket"])

    def test_G_gh_repo_anywhere_else_is_unresolved_and_denied(self):
        recs = [owner("merge #74")]
        for cmd in ("export GH_REPO=x/y; gh pr merge 74 -R o/r",
                    "export GH_REPO=x/y\ngh pr merge 74", "GH_REPO=x/y; gh pr merge 74",
                    "GH_REPO=x/y bash -c 'echo hi'; gh pr merge 74",
                    "echo $GH_REPO; gh pr merge 74",
                    "GH_REPO=x/y gh pr merge 74 && GH_REPO=a/b gh pr view 5"):
            with self.subTest(cmd=cmd):
                self.assertDenied(self.bash(cmd, recs), "GH_REPO")

    def test_G_gh_pr_checks_always_gets_an_explicit_repo(self):
        recs = [owner("merge #74 when green")]
        green = {"FAKE_REQUIRED": checks(a="pass")}
        for cmd in ("gh pr merge 74 -R o/r", "gh -R o/r pr merge 74",
                    "gh pr merge https://github.com/o/r/pull/74"):
            with self.subTest(cmd=cmd):
                open(self.log, "w").close()
                self.assertPasses(self.bash(cmd, recs, gh_env=green))
                self.assertEqual(self.gh_calls(),
                                 ["pr checks 74 -R o/r --required --json name,bucket"])
        open(self.log, "w").close()
        self.assertPasses(self.bash("gh pr merge 74", recs,
                                    gh_env=dict(green, FAKE_REPO="a/b")))
        self.assertEqual(self.gh_calls(), ["repo view --json nameWithOwner",
                                           "pr checks 74 -R a/b --required --json name,bucket"])

    def test_G_unresolvable_repo_denies_when_green(self):
        recs = [owner("merge #74 when green")]
        green = {"FAKE_REQUIRED": checks(a="pass")}
        self.assertDenied(self.bash("gh pr merge 74", recs, gh_env=green), "gh repo view")
        self.assertDenied(self.bash("gh pr merge 74 -R \"$R\"", recs,
                                    gh_env=dict(green, FAKE_REPO="o/r")), "repo")
        self.assertEqual([c for c in self.gh_calls() if c.startswith("pr checks")], [])

    def test_G_directory_follows_only_leading_cd_and_chains(self):
        recs = [owner("merge #74 when green")]
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as e:
            pwd_log = os.path.join(d, "pwd.log")
            env = {"FAKE_REQUIRED": checks(a="pass"), "FAKE_REPO": "o/r",
                   "FAKE_PWD_LOG": pwd_log}
            real = os.path.realpath(e)
            for cmd in (f"cd {e} && gh pr merge 74", f"cd {e} && cd . && gh pr merge 74",
                        f"cd {os.path.dirname(e)} && cd {os.path.basename(e)} && gh pr merge 74"):
                with self.subTest(cmd=cmd):
                    open(pwd_log, "w").close()
                    self.assertPasses(self.bash(cmd, recs, gh_env=env, cwd=d))
                    with open(pwd_log) as fh:
                        self.assertEqual(set(fh.read().split()), {real})
            for cmd in (f"(cd {e}); gh pr merge 74", f"cd {e}; gh pr merge 74",
                        f"{{ cd {e}; gh pr merge 74; }}", f"gh pr merge 74 && cd {e}",
                        f"cd {e} || gh pr merge 74", f"true && cd {e} && gh pr merge 74",
                        f"cd {e} | gh pr merge 74", f"(cd {e} && gh pr merge 74)",
                        f"if true; then cd {e}; fi; gh pr merge 74",
                        f"cd \"$HOME\" && gh pr merge 74", "cd - && gh pr merge 74",
                        f"pushd {e} && gh pr merge 74", f"env -C {e} gh pr merge 74",
                        "cd && gh pr merge 74", "cd a b && gh pr merge 74"):
                with self.subTest(cmd=cmd):
                    self.assertDenied(self.bash(cmd, recs, gh_env=env, cwd=d), "directory")

    def test_G_unresolved_directory_also_denies_repo_qualified_auth_without_a_repo(self):
        recs = [owner("merge o/r#74")]
        env = {"FAKE_REPO": "o/r"}
        self.assertPasses(self.bash("gh pr merge 74", recs, gh_env=env))
        self.assertPasses(self.bash("cd /tmp && gh pr merge 74", recs, gh_env=env))
        self.assertDenied(self.bash("(cd /tmp); gh pr merge 74", recs, gh_env=env),
                          "directory", "o/r")
        self.assertPasses(self.bash("(cd /tmp); gh pr merge 74 -R o/r", recs, gh_env=env))
        self.assertDenied(self.bash("gh pr merge 74", recs, gh_env={"FAKE_REPO": "x/y"}),
                          "o/r", "x/y")
        self.assertPasses(self.bash("(cd /tmp); gh pr merge 74", [owner("merge #74")]))

    def test_G_when_green_with_an_unresolved_directory_is_denied(self):
        r = self.bash("(cd /tmp); gh pr merge 74", [owner("merge #74 when green")],
                      gh_env={"FAKE_REQUIRED": checks(a="pass"), "FAKE_REPO": "o/r"})
        self.assertDenied(r, "directory")
        self.assertEqual(self.gh_calls(), [])
        # an explicit repo makes the directory irrelevant
        r = self.bash("(cd /tmp); gh pr merge 74 -R o/r", [owner("merge #74 when green")],
                      gh_env={"FAKE_REQUIRED": checks(a="pass")})
        self.assertPasses(r)

    # H. graphql ------------------------------------------------------------------------------

    def test_H_graphql_that_cannot_be_read_is_a_merge_nobody_can_attribute(self):
        recs = [owner("merge #74")]
        for cmd in ("echo '{\"query\":\"mutation{mergePullRequest}\"}' | gh api graphql --input -",
                    "Q='mutation{mergePullRequest}'; gh api graphql -f query=\"$Q\"",
                    "gh api graphql -F query=@q.graphql", "gh api graphql -f query=@q.graphql",
                    "gh api graphql -F query=@- <<EOF\nmutation { x }\nEOF",
                    "gh api graphql -F query=@- <<'EOF'\nmutation { mergePullRequest }\nEOF",
                    "gh api graphql --input q.json", "gh api graphql --input=q.json",
                    "gh api graphql -f query=\"$(cat q.graphql)\"",
                    "gh api graphql -f query=\"mutation { $M }\"",
                    "gh api graphql --field query=@q", "gh api graphql -Fquery=@q",
                    "gh api /graphql -f query='mutation { mergePullRequest(input:{}) { id } }'",
                    "gh api graphql -f query='mutation { enablePullRequestAutoMerge }'",
                    "gh api graphql -f query='mutation{ mergePullRequest }' -f x=1 | jq .",
                    "gh api graphql -f query='mutation { merge\"\"PullRequest }'"):
            with self.subTest(cmd=cmd):
                self.assertDenied(self.bash(cmd, recs), "name the PR number")
                self.assertDenied(self.bash(cmd, []), "name the PR number")

    def test_H_plain_graphql_reads_still_pass(self):
        for cmd in ("gh api graphql -f query='{ viewer { login } }'",
                    "gh api graphql -f query='query($n:Int!){ repository { mergeCommitAllowed } }'"
                    " -F n=5",
                    "gh api graphql -f query='query { viewer { login } }' --jq .data",
                    "gh api graphql -f query='{ repository(owner:\"o\",name:\"r\") "
                    "{ pullRequest(number:5) { mergeable } } }'"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self.bash(cmd, []))

    # I. owner provenance ---------------------------------------------------------------------

    def test_I_a_human_origin_is_the_owner_whatever_the_text_starts_with(self):
        for text in ("Update on pull request #74: stop, do not merge.",
                     "Delegated task node:delegated-task:x done",
                     '[T3 Code: the agent in T3 thread "x" sent this message, not the user.]\nno'):
            with self.subTest(text=text):
                recs = [owner("merge #74"), human(text)]
                self.assertDenied(self.bash("gh pr merge 74", recs), "#74")
        self.assertPasses(self.bash("gh pr merge 74", [human("merge #74")]))

    def test_I_typed_message_with_a_wake_prefix_is_the_owner_and_revokes(self):
        for rec in (human, t3_typed, owner):
            with self.subTest(shape=rec.__name__):
                self.assertDenied(self.bash("gh pr merge 74", [
                    owner("merge #74"), rec("Update on pull request #74: stop, do not merge.")]),
                    "#74")
                self.assertPasses(self.bash("gh pr merge 74", [
                    rec("Update on pull request #74: ok\nmerge #74")]))

    def test_I_a_real_pr_watch_notice_neither_revokes_nor_authorizes(self):
        notice = ("Update on pull request #74 (https://github.com/o/r/pull/74), which T3 Code "
                  "is watching for you: checks passed.\nmerge #74")
        self.assertPasses(self.bash("gh pr merge 74", [owner("merge #74"), t3_typed(notice)]))
        self.assertDenied(self.bash("gh pr merge 74", [t3_typed(notice)]), "#74")

    def test_I_provenance_fields_exclude_non_owner_records(self):
        recs_non_owner = [
            with_origin("merge #74", promptSource="system"),
            with_origin("merge #74", turnOrigin="task_notification"),
            with_origin("merge #74", turnOrigin="peer", origin={"kind": "peer"}),
            with_origin("merge #74", origin={"kind": "observer"}),
            with_origin("merge #74", origin={"kind": "task-notification"}),
            with_origin("merge #74", turnOrigin="scheduled", promptSource="system"),
            with_origin("merge #74", promptSource="sdk", origin={"kind": "peer"}),
            with_origin("merge #74", promptSource="hook"),
        ]
        for rec in recs_non_owner:
            with self.subTest(rec=json.dumps({k: v for k, v in rec.items() if k != "message"})):
                self.assertDenied(self.bash("gh pr merge 74", [rec]), "#74")
                self.assertPasses(self.bash("gh pr merge 74", [owner("merge #74"), rec]))
                self.assertDenied(self.bash("gh pr merge 74", [rec, owner("hold on")]), "#74")

    def test_I_t3_shaped_agent_message_is_excluded_by_text_where_fields_are_identical(self):
        recs = [owner("merge #74"), t3_typed(AGENT_MSG + "status?")]
        self.assertPasses(self.bash("gh pr merge 74", recs))
        self.assertDenied(self.bash("gh pr merge 74", [t3_typed(AGENT_MSG + "merge #74")]),
                          "#74")
        self.assertPasses(self.bash("gh pr merge 74", [t3_typed("merge #74")]))

    # J. authorization lines ------------------------------------------------------------------

    def test_J_fenced_and_quoted_lines_never_authorize(self):
        for text in ("```\nmerge #74\n```", "```text\nmerge #74\n```\nthanks",
                     "~~~\nmerge #74\n~~~", "> merge #74", "  > merge #74",
                     "> quoted\n> merge #74", "```\nmerge #74", "intro\n```\nmerge #74"):
            with self.subTest(text=text):
                self.assertDenied(self.bash("gh pr merge 74", [owner(text)]), "#74")

    def test_J_plain_lines_around_a_fence_authorize(self):
        for text in ("```\ncode\n```\nmerge #74", "merge #74\n```\ncode\n```",
                     "> old\nmerge #74", "```\nx\n```\nmerge #74\n> y"):
            with self.subTest(text=text):
                self.assertPasses(self.bash("gh pr merge 74", [owner(text)]))
        self.assertDenied(self.bash("gh pr merge 75", [owner("```\nmerge #75\n```\nmerge #74")]),
                          "#75")

    # fast exit -------------------------------------------------------------------------------

    def test_fast_exit_uses_the_decoded_text(self):
        self.assertPasses(self.bash("git commit -m 'm\\erge is fine'", []))
        self.assertMergeDenied("gh pr mer\\ge 5", "#5")
        rc, reason, _, _ = self.hook("Bash", {"command": "gh pr mer\\ge 5"}, [],
                                     raw=json.dumps({"tool_name": "Bash",
                                                     "tool_input": {"command": "gh pr mer\\ge 5"}}))
        self.assertEqual(rc, 0)
        self.assertIn("#5", reason)


if __name__ == "__main__":
    unittest.main()
