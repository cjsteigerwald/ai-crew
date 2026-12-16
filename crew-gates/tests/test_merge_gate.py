"""merge-gate.py: Bash merges only in one exact form, the T3 tool, CI for `when green`
and the failure policy. Fixtures: merge_gate_records.py."""
import json
import os
import tempfile
import unittest

from merge_gate_records import *  # noqa: F401,F403  (builders, GateCase)


class BashAndT3FormTest(GateCase):

    # --- Bash: the one canonical form ---------------------------------------------------

    SHA = "a" * 40
    OK = [owner("merge #74")]

    def test_canonical_forms_are_allowed_with_authorization(self):
        for cmd in ("gh pr merge 74 -R o/r",
                    "gh pr merge 74 -R o/r --merge",
                    "gh pr merge 74 -R o/r --squash",
                    "gh pr merge 74 -R o/r --rebase",
                    "gh pr merge 74 -R o/r --merge --delete-branch",
                    "gh pr merge 74 -R o/r --delete-branch",
                    f"gh pr merge 74 -R o/r --match-head-commit {self.SHA}",
                    f"cd ~/repos/personal/x && gh pr merge 74 -R o/r --squash "
                    f"--match-head-commit {self.SHA}",
                    "cd /tmp/x-1_2.3 && gh pr merge 74 -R my-org/my_repo.go",
                    "  gh pr merge 74 -R o/r  \n"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self.bash(cmd, self.OK))
        self.assertEqual(self.gh_calls(), [])

    def test_canonical_form_without_authorization_is_denied(self):
        cmd = "gh pr merge 74 -R o/r"
        self.assertDenied(self.bash(cmd, []), "#74", "merge #74")
        self.assertDenied(self.bash(cmd, None), "#74")
        self.assertDenied(self.bash(cmd, [owner("merge #75")]), "#74")
        self.assertDenied(self.bash(cmd, [owner("merge x/y#74")]), "x/y", "o/r")
        self.assertDenied(self.bash(cmd, [owner("merge #74"), owner("looks good")]), "#74")
        self.assertDenied(self.bash(cmd, [owner("merge #74"), assistant("merging"),
                                          owner("wait, hold on")]), "#74")

    def test_any_other_form_is_denied_even_when_authorized(self):
        cases = (
            "gh pr merge 74",
            "gh pr merge #74 -R o/r",
            "cd x && gh pr ready 74 && gh pr merge 74 -R o/r",
            "gh -R o/r pr merge 74",
            "gh pr -R o/r merge 74",
            "GH_REPO=o/r gh pr merge 74",
            "gh pr merge 74 -R o/r --help=false",
            "gh pr merge 74 -R o/r --auto",
            "gh pr merge 74 -R ghe.example.com/o/r",
            "sudo -D /x gh pr merge 74 -R o/r",
            "GIT_DIR=/x/.git gh pr merge 74 -R o/r",
            "gh pr merge 74 -R o/r >/dev/null",
            "gh pr merge 74 -R o/r\necho second line",
            "gh api -X PUT repos/o/r/pulls/74/merge",
            "gh pr merge 74 -R o/r --admin",
            "gh pr merge 74 -R o/r --delete-branch --merge",
            "gh pr merge 74 -R o/r --merge --squash",
            "gh pr merge 074 -R o/r",
            "gh pr merge 74 -R o/r --match-head-commit abc123",
            f"gh pr merge 74 -R o/r --match-head-commit {'A' * 40}",
            "gh pr merge  74 -R o/r",
            "gh pr merge 74 -R o/r; echo hi",
            "gh pr merge 74 -R o/r && echo hi",
            "gh pr merge 74 -R o/r 2>&1",
            "gh pr merge 74 -R $R",
            "gh pr merge 74 -R \"o/r\"",
            "cd $D && gh pr merge 74 -R o/r",
            "cd \"x\" && gh pr merge 74 -R o/r",
            "cd x; gh pr merge 74 -R o/r",
            "cd x && cd y && gh pr merge 74 -R o/r",
            "gh pr merge 74 -R o/r\\\n --merge",
            "gh pr merge 74 -R o/r --merge\t--delete-branch",
            "gh pr merge 12345678 -R o/r",
            "gh pr merge https://github.com/o/r/pull/74",
        )
        recs = [owner("merge #74 and #12345678")]
        for cmd in cases:
            with self.subTest(cmd=cmd):
                self.assertDenied(self.bash(cmd, recs), "exact form")

    def test_obfuscated_or_wrapped_merges_are_denied_without_authorization_too(self):
        cases = (
            "printf '%s\\n' 'gh pr merge 74 -R o/r' | bash",
            "echo ${r:-$(gh pr merge 74 -R o/r)}",
            "cat <<'EO'F\ndata\nEOF\ngh pr merge 74 -R o/r",
            "python3 -c 'import subprocess; subprocess.run([\"gh\",\n\"pr\",\"merge\",\"74\"])'",
            "gh api -X POST https://api.github.com/graphql --input q.json",
            "bash -c 'gh api graphql --input q.json'",
            "gh pr \"mer\"ge 74 -R o/r",
            "gh pr mer\\ge 74 -R o/r",
            "gh pr $'merge' 74 -R o/r",
            "gh pr $'\\x6derge' 74 -R o/r",
            "gh \\\npr merge 74 -R o/r",
            "caffeinate -i gh pr merge 74 -R o/r",
            "git -c 'alias.m=!gh pr merge 5' m",
            "gh api graphql -f query='mutation { mergePullRequest(input: {}) { a } }'",
            "gh api graphql -f query='mutation { enablePullRequestAutoMerge(input: {}) { a } }'",
            "curl -X PUT https://api.github.com/repos/o/r/pulls/74/merge",
            "gh api repos/o/r/pulls/74/merge -X PUT",
            "xargs gh pr merge < ids.txt",
            "eval 'gh pr merge 74'",
            "ssh host 'gh pr merge 74 -R o/r'",
            "gh `echo pr` merge 74",
            "GH='gh' && $GH pr merge 74 -R o/r",
        )
        for recs in ([], self.OK):
            for cmd in cases:
                with self.subTest(cmd=cmd, authorized=bool(recs)):
                    self.assertDenied(self.bash(cmd, recs), "exact form", "Grep tool")

    def test_deliberate_false_positives_are_denied(self):
        for cmd in ("git merge main && gh pr view 5",
                    "grep 'gh pr merge' notes.md",
                    "gh api graphql -f query='query { viewer { login } }'",
                    "echo 'gh pr merge 5' > notes.txt",
                    "gh pr list --search merge"):
            with self.subTest(cmd=cmd):
                self.assertDenied(self.bash(cmd, self.OK), "Grep tool")

    def test_non_merge_commands_pass_untouched(self):
        for cmd in ("gh pr view 74", "git merge main", "ls", "echo hello",
                    "gh pr checks 74", "git merge --no-ff feature", "gh issue list",
                    "git commit -m 'merge conflicts fixed'", "echo gh"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self.bash(cmd, []))

    def test_non_bash_and_other_t3_tools_are_ignored(self):
        self.assertPasses(self.hook("Read", {"file_path": "/tmp/merge.txt"}, []))
        self.assertPasses(self.hook("mcp__t3-code__pull_request_read", {"number": 74}, []))

    # --- T3 merge tool ------------------------------------------------------------------

    def test_t3_tool_allowed_with_number_and_repository(self):
        self.assertPasses(self.hook(
            T3_MERGE, {"number": 74, "repository": "o/r", "expectedHeadSha": "x"}, self.OK))
        self.assertPasses(self.hook(T3_MERGE, {"number": 74, "repository": "o/r",
                                               "stack": False}, self.OK))

    def test_t3_tool_requirements(self):
        self.assertDenied(self.hook(T3_MERGE, {"number": 74}, self.OK), "repository")
        self.assertDenied(self.hook(T3_MERGE, {"number": 74, "repository": "r"}, self.OK),
                          "repository")
        self.assertDenied(self.hook(T3_MERGE, {"number": 74, "repository": "a/b/c"},
                                    self.OK), "repository")
        self.assertDenied(self.hook(T3_MERGE, {"repository": "o/r"}, self.OK), "number")
        self.assertDenied(self.hook(T3_MERGE, {"number": "74", "repository": "o/r"},
                                    self.OK), "number")
        self.assertDenied(self.hook(T3_MERGE, {"number": True, "repository": "o/r"},
                                    self.OK), "number")
        self.assertDenied(self.hook(T3_MERGE, {"number": 74, "repository": "o/r",
                                               "stack": True}, self.OK), "one at a time")
        self.assertDenied(self.hook(T3_MERGE, None, self.OK), "number")

    def test_t3_tool_needs_authorization_for_that_pr_and_repo(self):
        ti = {"number": 74, "repository": "o/r"}
        self.assertDenied(self.hook(T3_MERGE, ti, []), "#74")
        self.assertDenied(self.hook(T3_MERGE, ti, [owner("merge #75")]), "#74")
        self.assertDenied(self.hook(T3_MERGE, ti, [owner("merge x/y#74")]), "x/y")
        self.assertPasses(self.hook(T3_MERGE, ti, [owner("merge O/R#74")]))

    def test_t3_tool_when_green_checks_ci(self):
        recs = [owner("merge #74 when green")]
        ti = {"number": 74, "repository": "o/r"}
        self.assertDenied(self.hook(T3_MERGE, ti, recs, gh_env={
            "FAKE_REQUIRED": checks(a="pending")}), "a (pending)")
        self.assertPasses(self.hook(T3_MERGE, ti, recs, gh_env={
            "FAKE_REQUIRED": checks(a="pass")}))
        self.assertEqual(self.gh_calls()[-1],
                         "pr checks 74 -R o/r --required --json name,bucket")

    # --- authorization grammar ----------------------------------------------------------

    def test_authorization_is_case_and_punctuation_tolerant_but_whole_line(self):
        for text in ("merge #74", "Merge #74.", "MERGE #74!", "merge #74  ",
                     "ok\nmerge #74\nthanks", "merge  #74", "merge  o/r#74",
                     "merge O/R#74"):
            with self.subTest(text=text):
                self.assertPasses(self.bash("gh pr merge 74 -R o/r", [owner(text)]))

    def test_dollar_unicode_escape_and_brace_obfuscation_is_denied(self):
        cases = ('g$""h pr merge 5 -R o/r', 'gh pr mer$""ge 5 -R o/r',
                 "gh pr $'\\U0000006d'erge 5 -R o/r", "gh pr $'\\u6d'erge 5 -R o/r",
                 "gh pr mer{g,}e 5 -R o/r", "gh pr m{e..e}rge 5 -R o/r",
                 "{gh,} pr merge 5 -R o/r", "{g..g}h pr merge 5 -R o/r",
                 '{"gh",} pr merge 5 -R o/r', "\\\"x; {g..g}h pr merge 5 -R o/r; \\\"",
                 "gh api -X PUT repos/o/r/pulls/5/%6derge",
                 "printf %b 'gh pr \\0155erge 5 -R o/r' | sh",
                 "{g..g}h pr mer{g,}e 5 -R o/r -s merged",
                 "{g..g}h pr mer{g,}e 5 -R o/r --json mergeable")
        for recs in ([], [owner("merge #5")]):
            for cmd in cases:
                with self.subTest(cmd=cmd, authorized=bool(recs)):
                    self.assertDenied(self.bash(cmd, recs), "exact form")
        for cmd in ("gh pr view 5 --json number,title --jq '{number,title}'",
                    "gh api repos/o/r/pulls --jq \".[] | {a: .x, b: .y}\"",
                    "gh pr list --json number --jq '.[] | {n: .number}'",
                    "cp file{,.bak}", "echo {a..c}", "echo $HOME"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self.bash(cmd, []))

    def test_read_only_json_fields_and_merged_state_pass(self):
        for cmd in ("gh pr view 5 --repo o/r --json state,mergedAt,mergeCommit,headRefOid",
                    "gh pr view https://github.com/o/r/pull/5 --json "
                    "headRefOid,baseRefName,state,mergeCommit",
                    "gh pr list -R o/r --state merged --json number",
                    "gh pr list -s merged", "gh pr view 77 --json=mergeable,mergeStateStatus",
                    "gh pr view 74 --json autoMergeRequest"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self.bash(cmd, []))
        for cmd in ("gh pr view 5 --json mergeable && gh pr merge 5 -R o/r",
                    "gh pr view 5 --json mergeable;gh pr merge 5",
                    "gh pr merge 5 --json x", "gh pr list --state merged | xargs gh pr merge",
                    "gh pr view 5 --json 'mergeable merge'"):
            for recs in ([], [owner("merge #5")]):
                with self.subTest(cmd=cmd, authorized=bool(recs)):
                    self.assertDenied(self.bash(cmd, recs), "exact form")

    def test_cd_path_must_be_absolute_or_home_relative(self):
        recs = [owner("merge #5")]
        for path in ("sub", "./sub", "../sub", "-", "-P", "~", "~root/x", "x/~/y"):
            with self.subTest(path=path):
                self.assertDenied(self.bash(f"cd {path} && gh pr merge 5 -R o/r", recs),
                                  "exact form")
        for path in ("/tmp", "~/x", "/tmp/a-b_c.d"):
            with self.subTest(path=path):
                self.assertPasses(self.bash(f"cd {path} && gh pr merge 5 -R o/r", recs))

    # --- when green -----------------------------------------------------------------------

    GREEN = "gh pr merge 74 -R o/r"

    def when_green(self, command=None, **kw):
        return self.bash(command or self.GREEN, [owner("merge #74 when green")], **kw)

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

    def test_when_green_allows_when_every_check_passes_or_is_skipped(self):
        self.assertPasses(self.when_green(
            gh_env={"FAKE_REQUIRED": checks(build="pass", opt="skipping")}))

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
        self.assertDenied(self.when_green(gh_env={"FAKE_GH_ERROR": "HTTP 502 bad gateway",
                                                  "FAKE_REQUIRED_NONE": "1"}),
                          "gh pr checks", "502")

    def test_when_green_blocks_when_gh_cannot_run(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertDenied(self.when_green(gh_env={"PATH": d}), "gh")

    def test_plain_authorization_does_not_check_ci(self):
        self.assertPasses(self.bash(self.GREEN, self.OK,
                                    gh_env={"FAKE_REQUIRED": checks(a="fail")}))
        self.assertEqual(self.gh_calls(), [])
        recs = [owner("merge #74 when green\nmerge #74")]
        self.assertPasses(self.bash(self.GREEN, recs,
                                    gh_env={"FAKE_REQUIRED": checks(a="fail")}))

    def test_when_green_runs_checks_in_the_cd_directory(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "sub"))
            pwd_log = os.path.join(d, "pwd.log")
            env = {"FAKE_REQUIRED": checks(a="pass"), "FAKE_PWD_LOG": pwd_log}
            cases = (
                (f"cd {d}/sub && {self.GREEN}", {}, None, "sub"),
                (f"cd ~/sub && {self.GREEN}", {"HOME": d}, None, "sub"),
                (self.GREEN, {}, d, ""),
            )
            for cmd, extra, cwd, tail in cases:
                with self.subTest(cmd=cmd):
                    open(pwd_log, "w").close()
                    self.assertPasses(self.when_green(cmd, gh_env=dict(env, **extra), cwd=cwd))
                    self.assertEqual(self.gh_calls()[-1],
                                     "pr checks 74 -R o/r --required --json name,bucket")
                    with open(pwd_log) as fh:
                        self.assertEqual(fh.read().split(),
                                         [os.path.realpath(os.path.join(d, tail))])

    def test_when_green_in_a_missing_directory_is_denied(self):
        r = self.when_green(f"cd /nonexistent-dir-xyz && {self.GREEN}",
                            gh_env={"FAKE_REQUIRED": checks(a="pass")})
        self.assertDenied(r, "does not exist")
        self.assertEqual(self.gh_calls(), [])

    # --- failure policy -------------------------------------------------------------------

    def test_fast_path_prints_nothing_without_merge_or_graphql(self):
        self.assertPasses(self.bash("gh pr view 74", [], raw=None))
        self.assertPasses(self.bash("echo hi", [], raw="not even json"))

    def test_fails_open_on_garbage_that_is_not_a_merge(self):
        rc, reason, _, _ = self.hook("Bash", {}, [], raw="{not json, hello")
        self.assertEqual((rc, reason), (0, None))
        rc, reason, _, _ = self.hook("Bash", {"command": 5}, [])
        self.assertEqual((rc, reason), (0, None))

    def test_fails_closed_on_garbage_that_looks_like_a_merge(self):
        rc, reason, _, _ = self.hook("Bash", {}, [], raw='{"command": "gh pr merge 74" broken')
        self.assertEqual(rc, 0)
        self.assertIn("internal error", reason)
        rc, reason, _, _ = self.hook(T3_MERGE, {}, [], raw="mcp__t3-code__pull_request_merge")
        self.assertIn("internal error", reason)

    def test_unreadable_transcript_is_no_authorization(self):
        payload = {"tool_name": "Bash", "tool_input": {"command": self.GREEN},
                   "transcript_path": "/nonexistent/t.jsonl"}
        self.assertDenied(self.hook("Bash", payload["tool_input"], [],
                                    raw=json.dumps(payload)), "#74")

    def test_ignores_off_switch_env_vars(self):
        for var in ("CLAUDE_MERGE_GATE", "CLAUDE_DELEGATION_GATE", "CLAUDE_COORDINATOR_GATE"):
            with self.subTest(var=var):
                self.assertDenied(self.bash(self.GREEN, [], gh_env={var: "off"}), "#74")



if __name__ == "__main__":
    unittest.main()
