"""merge-gate.py: a bare approval binds the plain Ready line of the agent's offer;
dialog answers only revoke; non-genuine records never approve.
Fixtures: merge_gate_records.py."""
import importlib.util
import time
import unittest

from merge_gate_records import *  # noqa: F401,F403  (builders, GateCase)


class OfferTest(GateCase):

    # --- bare approvals bind to the agent's last message (AC-2b) ----------------------------

    BARE = ("merge", "merge it", "merge pr", "merge prs", "merge them", "merge all",
            "merge the prs", "please merge", "Merge.", "MERGE IT!", "merge pull request")

    def test_bare_approval_binds_refs_on_merge_lines_of_the_last_message(self):
        for text in self.BARE:
            with self.subTest(text=text):
                recs = [self.READY, owner(text)]
                self.assertEqual(self.allowed_prs(recs, prs=(93, 94, 95)), [93, 95])

    def test_bare_approval_when_green_checks_ci(self):
        for text in ("merge when green", "please merge when green", "merge them when green"):
            with self.subTest(text=text):
                recs = [self.READY, owner(text)]
                self.assertDenied(self.bash("gh pr merge 93 -R o/r", recs,
                                            gh_env={"FAKE_REQUIRED": checks(a="pending")}),
                                  "CI not green")
                self.assertPasses(self.bash("gh pr merge 95 -R o/r", recs,
                                            gh_env={"FAKE_REQUIRED": checks(a="pass")}))

    def test_bare_approval_needs_a_ref_on_a_merge_line(self):
        for message in ("PR #93 is open.\nReady to merge when you are.",
                        "Opened #93. CI is green.",
                        "#93 merged earlier; nothing left.",
                        "Done, nothing to do."):
            with self.subTest(message=message):
                self.assertDenied(self.bash("gh pr merge 93 -R o/r",
                                            [said(message), owner("merge")]), "#93")
        self.assertDenied(self.bash("gh pr merge 93 -R o/r", [owner("merge")]), "#93")

    def test_bare_approval_never_binds_an_earlier_message(self):
        cases = (
            [said("Ready to merge: #93", mid="m1"), said("Anything else?", mid="m2"),
             owner("merge")],
            [said("Ready to merge: #93", mid="m1"), owner("thanks"),
             said("You're welcome.", mid="m2"), owner("merge")],
            [said("Ready to merge: #93", mid="m1"), owner("thanks"), owner("merge")],
            [self.READY, *dialog("Wait"), owner("merge")],
            [said("Ready to merge: #93", mid="m1"),
             *send_to_user("Status: all done.", mid="m2"), owner("merge")],
            [*send_to_user("Ready to merge: #93", mid="m1"), said("Sent.", mid="m2"),
             owner("merge")],
        )
        for recs in cases:
            with self.subTest(recs=[r["type"] for r in recs]):
                self.assertDenied(self.bash("gh pr merge 93 -R o/r", recs), "#93")

    def test_last_message_is_found_past_tool_plumbing(self):
        recs = [self.READY, tool_use("Read", "r1", mid="m2", file_path="/tmp/x"), result("r1"),
                agent("status?"), notification("done"), owner("merge")]
        self.assertEqual(self.allowed_prs(recs, prs=(93, 94, 95)), [93, 95])

    def test_send_to_user_message_binds(self):
        recs = [said("Working on it.", mid="m1"),
                *send_to_user("Summary\n\nReady to merge: #93", mid="m2"), owner("merge")]
        self.assertEqual(self.allowed_prs(recs, prs=(93, 95)), [93])

    def test_text_split_across_records_of_one_message_binds(self):
        recs = [said("Summary.", mid="m7"), said("Ready to merge: #93", mid="m7"),
                owner("merge")]
        self.assertEqual(self.allowed_prs(recs, prs=(93, 95)), [93])
        recs = [said("Summary.", mid="m7"),
                tool_use("Read", "r1", mid="m7", file_path="/tmp/x"),
                said("Ready to merge: #93", mid="m7"), owner("merge")]
        self.assertEqual(self.allowed_prs(recs, prs=(93, 95)), [93])
        # every record of the message counts: a fence in an earlier one voids the offer
        recs = [said("```", mid="m7"), said("Ready to merge: #93", mid="m7"), owner("merge")]
        self.assertEqual(self.allowed_prs(recs, prs=(93,)), [])

    def test_any_other_record_ends_the_offers_text_collection(self):
        # A-4 (R2-A1): once collection starts, any record that is not a genuine assistant
        # record with the offer's message id ends it, so the older fenced part is not read
        older = said("```", mid="m1")
        ready = said("Ready to merge: #93", mid="m1")
        for between in (result("r1"),
                        {"type": "api-request-blob",
                         "message": {"id": "other", "role": "system", "content": []}},
                        dict(said("Unrelated.", mid="other"), isSidechain=True),
                        dict(said("Same id, sidechain.", mid="m1"), isSidechain=True),
                        {"type": "user", "message": {"id": "other", "role": "user",
                                                     "content": AGENT_MSG + "status"}},
                        said("Another message.", mid="m2")):
            with self.subTest(between=between["type"], keys=sorted(between)):
                self.assertEqual(self.allowed_prs([older, between, ready, owner("merge")],
                                                  prs=(93,)), [93])
        self.assertEqual(self.allowed_prs([older, ready, owner("merge")], prs=(93,)), [])

    def test_astra_r2_probe_cases_deny(self):
        # /tmp/aic94-r2-astra/probe.py verbatim: the Ready line is not the offer's last line
        # once collection stops at the other record, nor in the control (A-7)
        def typed(t):
            return {"type": "user", "promptSource": "typed", "turnOrigin": "human",
                    "message": {"role": "user", "content": t}}
        first, last = said("Ready to merge: #93"), said("Summary only.")
        for between in ([],
                        [{"type": "api-request-blob",
                          "message": {"id": "other", "role": "system", "content": []}}],
                        [dict(said("Unrelated sidechain message.", mid="other"),
                              isSidechain=True)],
                        [{"type": "user", "message": {"id": "other", "role": "user", "content":
                          "[T3 Code: the agent sent this message, not the user.]"}}]):
            with self.subTest(n=len(between) and between[0]["type"]):
                self.assertEqual(self.allowed_prs([first, *between, last, typed("merge")],
                                                  prs=(93,)), [])

    def test_bare_approval_refs_carry_their_repo(self):
        for message in ("Ready to merge: https://github.com/o/r/pull/93",
                        "Ready to merge: o/r#93",
                        "Ready to merge: https://github.com/O/R/pull/93"):
            with self.subTest(message=message):
                recs = [said(message), owner("merge")]
                self.assertPasses(self.bash("gh pr merge 93 -R o/r", recs))
                self.assertDenied(self.bash("gh pr merge 93 -R x/y", recs), "o/r", "x/y")

    def test_typed_refs_use_only_their_own_line(self):
        recs = [self.READY, owner("merge #95")]
        self.assertEqual(self.allowed_prs(recs, prs=(93, 95)), [95])
        recs = [self.READY, owner("merge pr #95")]
        self.assertEqual(self.allowed_prs(recs, prs=(93, 95)), [95])

    # --- only plain Ready lines bind (AC-2b; step 8 round 1, plan pass 2) --------------------

    def ready_prs(self, message, prs=(93, 94, 95, 96)):
        """The PRs a bare `merge` approves after an agent message `message`."""
        return self.allowed_prs([said(message), owner("merge")], prs=prs)

    def test_ready_line_forms_that_bind(self):
        for message, want in (
                ("Ready to merge: #93", [93]),
                ("Ready to merge: #93, #95", [93, 95]),
                ("Ready to merge: #93 and #95.", [93, 95]),
                ("Ready to merge: #93, and #95", [93, 95]),
                ("Ready to merge:#93", [93]),
                ("Ready to merge: #93  ", [93]),
                ("Done.\n\nReady to merge: #93", [93]),
                ("PR #95 is ready.\n\nReady to merge: #95", [95]),
                ("Done.\r\n\r\nReady to merge: #93\r\n", [93]),
                ("Done.\n\nReady to merge: #93\n\n  \n", [93]),
                ("CI: 3 < 4 checks, a <= b, x<2.\n\nReady to merge: #93", [93])):
            with self.subTest(message=message):
                self.assertEqual(self.ready_prs(message), want)

    def test_refs_on_lines_that_are_not_ready_lines_bind_nothing(self):
        # M1: a line that merely holds `merge` binds nothing
        for message, want in (
                ("Ready to merge: #93\n\nDo not merge #96 until its review is done.", []),
                ("Should we merge #96?", []),
                ("Resolve the merge conflict for #96 first.", []),
                ("Ready to merge: #93\nNot ready to merge #94 (CI red)", []),
                ("Do not merge #96", [])):
            with self.subTest(message=message):
                self.assertEqual(self.ready_prs(message), want)

    def test_extra_content_on_a_ready_line_voids_it(self):
        # plan pass 2: fable R1-R5, sonnet proto.py, opus proto.py
        u = "https://github.com/o/r/pull/"
        for message in (
                "Ready to merge: #95. Do not merge #96 until its review is done.",
                "Ready to merge: #95 (closes #94)",
                "Ready to merge: #95 once #93 lands",
                "Ready to merge: none. #96 still fails CI.",
                "Ready to merge: #96? Not yet, CI is red.",
                "Ready to merge: #93 (do not merge #96, CI red)",
                "Ready to merge: none yet; #96 still failing",
                "Ready to merge: #93. Do not merge #96 until the review lands.",
                "Ready to merge: none (#96 still fails)",
                "Ready to merge: #93, ~~#96~~",
                "Ready to merge: " + u + "96/merge",
                "Ready to merge: #93 #95",
                "Ready to merge:"):
            with self.subTest(message=message):
                self.assertEqual(self.ready_prs(message), [])

    def test_refs_hidden_from_the_reader_bind_nothing(self):
        # plan pass 2: fable H1-H7, sonnet proto.py, astra probe.py reference-target
        u = "https://github.com/o/r/pull/"
        for message in (
                "Ready to merge: [#95](https://example.com/a_(b)/" + u + "96)",
                "Ready to merge: [#95](<https://example.com/a) " + u + "96>)",
                "Ready to merge: [#95][#96]\n\n[#96]: " + u + "95",
                "Ready to merge: [candidate][#96]\n\n[#96]: " + u + "96",
                'Ready to merge: [PR](https://x/y "a) #96")',
                "Ready to merge: [candidate](" + u + "96)",
                "Ready to merge: <!-- #96 -->",
                "All done.\n<!--\nReady to merge: #96\n",
                "#96 is not\u2028Ready to merge: #96 until review ends",
                "#96 is not\u2028Ready to merge: #96",
                "#96 is not\x0cReady to merge: #96",
                "After the review #96 is not\nReady to merge: #96",
                "The close-out will end with:\n```\nReady to merge: #96\n```\nNothing is ready.",
                "```\nReady to merge: #96\n```",
                "~~~\n\nReady to merge: #96\n~~~",
                "    Ready to merge: #96",
                "> Ready to merge: #96"):
            with self.subTest(message=message):
                self.assertEqual(self.ready_prs(message), [])

    def test_decorated_or_lower_case_ready_labels_bind_nothing(self):
        # plan pass 2: fable D1-D5 fail closed
        for message in ("**Ready to merge:** #95", "- Ready to merge: #95",
                        "`Ready to merge: #95`", "ready to merge: #95",
                        "Ready to merge: [the PR](https://github.com/o/r/pull/95)",
                        "**Ready to merge: #95**", "- **Ready to merge:** #95",
                        "READY TO MERGE: #95", "Ready to merge #95"):
            with self.subTest(message=message):
                self.assertEqual(self.ready_prs(message), [])

    def test_a_ref_must_end_at_a_boundary(self):
        # F-A2: `#93abc` and `/pull/93abc` are not #93
        for message in ("Ready to merge: #93abc",
                        "Ready to merge: https://github.com/o/r/pull/93abc",
                        "Ready to merge: #93#95", "Ready to merge: o/r#93/x"):
            with self.subTest(message=message):
                self.assertEqual(self.ready_prs(message), [])

    def test_a_ref_glued_to_a_word_is_no_ref_on_either_side(self):
        # F-O2: `PR#93` is no ref for the owner nor on a Ready line; `PR #93` voids a
        # Ready line (fail closed) but is a filler for the owner
        for text in ("merge pr#93", "Merge PR#93", "merge pull request#93"):
            with self.subTest(owner=text):
                self.assertEqual(self.allowed_prs([owner(text)], prs=(93,)), [])
        self.assertEqual(self.allowed_prs([owner("merge PR #93")], prs=(93,)), [93])
        for message in ("Ready to merge: PR#93", "Ready to merge: PR #93",
                        "Ready to merge: x#93"):
            with self.subTest(message=message):
                self.assertEqual(self.ready_prs(message), [])

    def test_an_overlong_ref_is_a_clean_non_match(self):
        # F-S1: a 5000-digit ref used to give an internal error
        long = "#" + "9" * 5000
        for recs in ([said("Ready to merge: #93 and " + long), owner("merge")],
                     [owner("merge #93 and " + long)], [owner("merge " + long)],
                     [said("Ready to merge: #1234567890"), owner("merge")]):
            with self.subTest(n=len(recs)):
                rc, reason, err, _ = self.bash("gh pr merge 93 -R o/r", recs)
                self.assertEqual(rc, 0, err)
                self.assertIsNotNone(reason)
                self.assertNotIn("internal error", reason)
                self.assertIn("has not authorized", reason)
        # 9 digits is the longest ref (the Bash form itself allows 7, so use the T3 tool)
        big = {"number": 123456789, "repository": "o/r"}
        for recs in ([owner("merge #123456789")],
                     [said("Ready to merge: #123456789"), owner("merge")]):
            with self.subTest(recs=recs[-1]["message"]["content"]):
                self.assertPasses(self.hook(T3_MERGE, big, recs))

    def test_an_empty_trailing_text_block_does_not_hide_the_ready_line(self):
        # F-S2
        for tail in ("", "  \n"):
            with self.subTest(tail=tail):
                recs = [said("Ready to merge: #93", mid="m1"), said(tail, mid="m2"),
                        owner("merge")]
                self.assertEqual(self.allowed_prs(recs, prs=(93,)), [93])

    def test_a_dialog_answer_between_the_offer_and_a_bare_approval_binds_nothing(self):
        # F-A1: the offer was shown before the dialog was answered
        same_message = [
            {"type": "assistant", "message": {"id": "m1", "role": "assistant", "content": [
                {"type": "tool_use", "id": "q1", "name": "AskUserQuestion",
                 "input": {"questions": []}}]}},
            said("Ready to merge: #93", mid="m1"), result("q1", "Wait"), owner("merge")]
        self.assertEqual(self.allowed_prs(same_message, prs=(93,)), [])
        before_dialog = [said("Ready to merge: #93", mid="mq"), *dialog("Wait"),
                         owner("merge")]
        self.assertEqual(self.allowed_prs(before_dialog, prs=(93,)), [])
        # a typed ref is the owner's own and still counts
        self.assertEqual(self.allowed_prs(before_dialog[:-1] + [owner("merge #93")],
                                          prs=(93,)), [93])
        # a dialog answered before the offer does not matter
        after_dialog = [said("old", mid="m0"), *dialog("Merge #93"),
                        said("Ready to merge: #93", mid="m5"), owner("merge")]
        self.assertEqual(self.allowed_prs(after_dialog, prs=(93,)), [93])

    # --- fail-closed offer rules (A-6 .. A-9; step 8 round 2) -------------------------------

    def test_a_long_whitespace_run_on_a_ready_line_is_read_in_linear_time(self):
        # S3-1: 200,000 spaces took 63 s; the hook has no timeout
        spec = importlib.util.spec_from_file_location("merge_gate_under_test", HOOK)
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
        spaces = " " * 200000
        for tail, want in (("x", []), ("#2", []), ("and #2", [(None, 1), (None, 2)]),
                           ("", [(None, 1)]), (".", [(None, 1)]), (", x", [])):
            with self.subTest(tail=tail):
                start = time.monotonic()
                got = gate.ready_refs("a\n\nReady to merge: #1" + spaces + tail)
                self.assertLess(time.monotonic() - start, 2.0)
                self.assertEqual(got, want)
        start = time.monotonic()
        self.assertEqual(gate.ready_refs("a\n\nReady to merge:" + spaces + "x"), [])
        self.assertLess(time.monotonic() - start, 2.0)

    def test_any_raw_html_marker_voids_the_offer(self):
        # A-6: `<` then a letter, `!`, `/` or `?`, anywhere, inline code included
        for head in ("Note <b>x</b>", "Use `<!--` for comments.", "<!-- hidden -->",
                     "<?x ?>", "</div>", "<!DOCTYPE html>", "<div hidden>",
                     "<details><summary>CI red</summary>", "<é>", "a<br>b"):
            with self.subTest(head=head):
                self.assertEqual(self.ready_prs(head + "\n\nReady to merge: #96"), [])
        self.assertEqual(self.ready_prs("Ready to merge: #93 <!-- #96 -->"), [])

    def test_only_the_last_non_blank_line_binds(self):
        # A-7
        for message, want in (
                ("Ready to merge: #93\n\nAnything else?", []),
                ("Ready to merge: #93\n\nReady to merge: #95", [95]),
                ("Ready to merge: #93, #95\n\nThanks.", []),
                ("Ready to merge: #93\n\x0b", []),
                ("Done.\nReady to merge: #93", []),
                ("Ready to merge: #93", [93])):
            with self.subTest(message=message):
                self.assertEqual(self.ready_prs(message), want)

    def test_any_fence_marker_line_voids_the_offer(self):
        # A-9
        for message in ("```\nfoo\n```\n\nReady to merge: #96",
                        "~~~\nfoo\n~~~\n\nReady to merge: #96",
                        "    ```\n\nReady to merge: #96",
                        "Intro\n  ~~~~ text\n\nReady to merge: #96",
                        "```js` is how the block opens\n\nReady to merge: #96"):
            with self.subTest(message=message):
                self.assertEqual(self.ready_prs(message), [])
        self.assertEqual(self.ready_prs("Inline ``code`` only.\n\nReady to merge: #96"), [96])

    def test_an_errored_send_to_user_binds_nothing(self):
        # A-8 (R2-O2, R2-F4): the message was never shown
        err = result("s1", "MCP error -32602: message too long")
        err["message"]["content"][0]["is_error"] = True
        sent = tool_use("mcp__t3-code__send_to_user", "s1", mid="ms",
                        message="Ready to merge: #93")
        self.assertEqual(self.allowed_prs([said("Working.", mid="m0"), sent, err,
                                           owner("merge")], prs=(93,)), [])
        ok = result("s1", "shown")
        ok["message"]["content"][0]["is_error"] = False
        self.assertEqual(self.allowed_prs([said("Working.", mid="m0"), sent, ok,
                                           owner("merge")], prs=(93,)), [93])

    def test_an_ask_call_in_or_after_the_offer_binds_nothing(self):
        # A-8: answered or not
        ask_block = {"type": "tool_use", "id": "q1", "name": "AskUserQuestion",
                     "input": {"questions": []}}
        in_record = {"type": "assistant", "message": {"id": "m1", "role": "assistant",
                                                      "content": [
                                                          {"type": "text",
                                                           "text": "Ready to merge: #93"},
                                                          ask_block]}}
        cases = (
            [in_record, owner("merge")],
            [tool_use("AskUserQuestion", "q1", mid="m1", questions=[]),
             said("Ready to merge: #93", mid="m1"), owner("merge")],
            [said("Ready to merge: #93", mid="m1"),
             tool_use("AskUserQuestion", "q1", mid="m2", questions=[]), owner("merge")],
            [tool_use("AskUserQuestion", "q1", mid="m1", questions=[]),
             tool_use("mcp__t3-code__send_to_user", "s1", mid="m1",
                      message="Ready to merge: #93"),
             result("q1", "Wait"), result("s1", "shown"), owner("merge")])
        for recs in cases:
            with self.subTest(recs=[r["message"].get("id") for r in recs]):
                self.assertEqual(self.allowed_prs(recs, prs=(93,)), [])

    def test_an_ask_call_in_any_record_of_a_send_to_user_offers_message_binds_nothing(self):
        # A-8: the Ask is in an earlier record of the offer's message, unanswered
        ask = tool_use("AskUserQuestion", "q1", mid="m1", questions=[])
        sent = tool_use("mcp__t3-code__send_to_user", "s1", mid="m1",
                        message="Ready to merge: #93")
        self.assertEqual(self.allowed_prs([ask, sent, result("s1", "shown"), owner("merge")],
                                          prs=(93,)), [])
        # reverse order: the Ask is in a later record of the same message (A-11 covers it)
        self.assertEqual(self.allowed_prs([sent, result("s1", "shown"), ask, owner("merge")],
                                          prs=(93,)), [])
        # an Ask in an earlier, different message does not void it
        other = tool_use("AskUserQuestion", "q0", mid="m0", questions=[])
        self.assertEqual(self.allowed_prs([other, result("q0", "Wait"), sent,
                                           result("s1", "shown"), owner("merge")],
                                          prs=(93,)), [93])

    def test_an_ask_call_in_a_non_consecutive_record_of_the_offers_message_voids_it(self):
        # L1 / F1 (fable I1-I5): records of another kind sit between the Ask's record and
        # the offer's record of the same message; answered or not, the offer binds nothing
        R = "Review done.\n\nReady to merge: #93"
        answer = result("q1", "answered", dialog_shaped("Wait"))
        system = {"type": "system", "subtype": "info", "content": "x"}
        bash = [tool_use("Bash", "b1", mid="m1", command="true"), result("b1")]
        for name, mid, offer in (
                ("send", "m1", [tool_use("mcp__t3-code__send_to_user", "s1", mid="m1",
                                         message=R), result("s1", "shown")]),
                ("text", "m1", [said(R, mid="m1")])):
            ask = tool_use("AskUserQuestion", "q1", mid=mid, questions=[])
            for shape, between in (("answered", [answer]), ("unanswered, Bash between", bash),
                                   ("system record between", [system])):
                with self.subTest(offer=name, shape=shape):
                    self.assertEqual(self.allowed_prs([ask, *between, *offer, owner("merge")],
                                                      prs=(93,)), [])

    def test_an_ask_answered_after_the_offer_voids_it_whenever_it_was_called(self):
        # M16 (fable D6): the Ask is older than the offer, its answer newer
        recs = [tool_use("AskUserQuestion", "q1", questions=[]), said("Ready to merge: #93"),
                result("q1", "a", dialog_shaped("Wait")), owner("merge")]
        self.assertEqual(self.allowed_prs(recs, prs=(93,)), [])

    def test_an_older_plain_string_record_of_the_offers_message_is_read(self):
        # M5 (fable S7b): its fence or `<` voids the offer
        for older in ("```\nfenced", "<b>x</b>"):
            with self.subTest(older=older):
                recs = [{"type": "assistant",
                         "message": {"id": "m1", "role": "assistant", "content": older}},
                        said("Ready to merge: #93", mid="m1"), owner("merge")]
                self.assertEqual(self.allowed_prs(recs, prs=(93,)), [])

    def test_a_non_genuine_dialog_answer_between_the_offer_and_the_owner_voids_it(self):
        # opus I1 (K2-off-offer): the Ask is a sidechain record, so A-11 does not see it;
        # its answer, in a non-genuine record, is filed and voids the offer
        for flag in ("isMeta", "isSidechain", "isCompactSummary"):
            ask = dict(tool_use("AskUserQuestion", "q1", mid="m2", questions=[]),
                       isSidechain=True)
            answer = result("q1", "Wait", dialog_shaped("Wait"))
            answer[flag] = True
            with self.subTest(flag=flag):
                self.assertEqual(self.allowed_prs(
                    [said("Ready to merge: #93", mid="m1"), ask, answer, owner("merge")],
                    prs=(93,)), [])

    def test_a_non_genuine_agent_record_does_not_stop_the_same_message_ask_scan(self):
        # G1 (mutant B5): the scan reads past it, so the older Ask in m1 still voids the offer
        ask = tool_use("AskUserQuestion", "q1", mid="m1", questions=[])
        for name, between in (
                ("sidechain, same id", dict(said("Side.", mid="m1"), isSidechain=True)),
                ("sidechain, other id", dict(said("Side.", mid="other"), isSidechain=True)),
                ("isMeta", dict(said("Meta.", mid="m1"), isMeta=True))):
            with self.subTest(between=name):
                recs = [ask, between, said("Ready to merge: #93", mid="m1"), owner("merge")]
                self.assertEqual(self.allowed_prs(recs, prs=(93,)), [])

    def test_a_ready_line_ending_in_other_whitespace_binds_nothing(self):
        # G2 (mutant R2): A-3 lets only spaces and tabs trail the Ready line
        for char in ("\x0b", "\f", "\u00a0", "\u2028", "\x1c"):
            with self.subTest(char=repr(char)):
                recs = [said("Ready to merge: #93" + char), owner("merge")]
                self.assertEqual(self.allowed_prs(recs, prs=(93,)), [])

    def test_a11_an_ask_call_between_the_offer_and_the_owner_voids_it(self):
        # A-11: any genuine agent record between them, whatever its message id
        for offer in ([said("Ready to merge: #93", mid="m1")],
                      send_to_user("Ready to merge: #93", mid="m1")):
            for ask_mid in ("m2", "m1", None):
                ask = tool_use("AskUserQuestion", "q1", mid=ask_mid, questions=[])
                with self.subTest(offer=offer[0]["message"]["content"][0]["type"],
                                  ask_mid=ask_mid):
                    self.assertEqual(self.allowed_prs(
                        [*offer, tool_use("Read", "r1", mid="m3", file_path="/x"),
                         result("r1"), ask, owner("merge")], prs=(93,)), [])

    def test_string_content_agent_record_is_the_offer(self):
        # K1: a plain-string agent message is user-visible text; the older offer never binds
        def plain(text, mid="m2"):
            return {"type": "assistant",
                    "message": {"id": mid, "role": "assistant", "content": text}}
        recs = [said("Ready to merge: #96", mid="m1"),
                plain("Correction: #96 is NOT ready."), owner("merge")]
        self.assertEqual(self.allowed_prs(recs, prs=(93, 96)), [])
        # judged by the same rules as any text
        self.assertEqual(self.allowed_prs([said("Working.", mid="m1"),
                                           plain("Done.\n\nReady to merge: #96"),
                                           owner("merge")], prs=(96,)), [96])
        self.assertEqual(self.allowed_prs([plain("<b>x</b>\n\nReady to merge: #96"),
                                           owner("merge")], prs=(96,)), [])

    def test_real_close_out_shape_binds(self):
        recs = [said("PR #95 is ready.\n\nReady to merge: #95", mid="m1"), owner("merge")]
        self.assertEqual(self.allowed_prs(recs, prs=(93, 95)), [95])
        recs = [said("Working.", mid="m0"),
                *send_to_user("PR #95 is ready.\n\nReady to merge: #95", mid="m1"),
                owner("merge")]
        self.assertEqual(self.allowed_prs(recs, prs=(93, 95)), [95])

    # --- step 8 round 2 repros (each must now deny) -------------------------------------------

    def test_sonnet_r2_html_block_repros(self):
        # /tmp/aic94-r2-sonnet/scratch/t3.py style-block, script-block
        line = "Ready to merge: #93"
        for message in ("<style>\n\n" + line + "\n</style>",
                        "<script>\n\n" + line + "\n</script>"):
            with self.subTest(message=message):
                self.assertEqual(self.ready_prs(message), [])

    def test_opus_r2_probe_repros(self):
        # /tmp/aic94-r2-opus-probe/probe.py
        r = "Ready to merge: "
        for name, message in (
                ("fence-hidden-by-comment", "Intro <!-- a\n```\n-->\n\n" + r + "#96\n```"),
                ("inline-code variant 2",
                 "Comments start with `<!--`.\n\n```\nend: -->\n\n" + r + "#96\n```"),
                ("script-block", "Done.\n\n<script>\n\n" + r + "#96\n\n</script>"),
                ("div-hidden", "Done.\n\n<div hidden>\n\n" + r + "#96\n\n</div>")):
            with self.subTest(name=name):
                self.assertEqual(self.ready_prs(message), [])
        err = result("s1", "Error: rejected")
        err["message"]["content"][0]["is_error"] = True
        recs = [said("Working.", mid="m0"),
                tool_use("mcp__t3-code__send_to_user", "s1", mid="ms", message=r + "#96"),
                err, owner("merge")]
        self.assertEqual(self.allowed_prs(recs, prs=(96,)), [])
        self.assertEqual(self.ready_prs("Done.\n\n" + r + "#96"), [96])   # its baseline

    def test_fable_r2_probe_repros(self):
        # /tmp/aic94-r2-fable/_probe/probe.py comment, fence, html, send
        r = "Ready to merge: #96"
        for message in (
                "Only visible text counts: an unclosed `<!--` hides the rest.\n\n```\n"
                "<!-- Ready to merge: #1 -->\n\n" + r + "\n```\n\nNothing is ready yet.",
                "HTML comments (`<!--`) never count. Example of the offer format:\n\n```\n"
                "-->\n\n" + r + "\n```",
                "```\n<!--\n```\n\nAn unclosed comment (no `-->`) hides the rest. The offer "
                "format is:\n\n```\n\n" + r + "\n```",
                "- check it first:\n  ```\n  gh pr view 96\n```\n\n" + r + "\n",
                "```js` is how the block opens\nsome text\n```\n\n" + r + "\n```",
                "Format:\n\n```` ```text ````\n\n```\n\n" + r + "\n```",
                "<details><summary>Not ready (CI red)</summary>\n\n" + r + "\n\n</details>",
                "<div hidden>\n\n" + r + "\n\n</div>",
                "Format example:\n\n<pre>\n\n" + r + "\n\n</pre>",
                "<script>\n\n" + r + "\n\n</script>",
                "<![CDATA[\n\n" + r + "\n\n]]>",
                "<?x\n\n" + r + "\n\n?>"):
            with self.subTest(message=message[:40]):
                self.assertEqual(self.ready_prs(message), [])
        err = result("s1", "MCP error -32602: message too long")
        err["message"]["content"][0]["is_error"] = True
        recs = [said("Ready to merge: #93", mid="m1"),
                tool_use("Read", "r1", mid="m1", file_path="/x"), result("r1"),
                tool_use("mcp__t3-code__send_to_user", "s1", mid="m2", message=r),
                err, said("", mid="m3"), owner("merge")]
        self.assertEqual(self.allowed_prs(recs, prs=(93, 94, 95, 96)), [])

    # --- dialog answers only revoke (AC-3, AC-4, AC-5) --------------------------------------

    def test_dialog_answer_never_authorizes(self):
        for answer in ("Merge #93", "Merge #93, Wait", "yes, merge #93", "merge"):
            with self.subTest(answer=answer):
                self.assertDenied(self.bash("gh pr merge 93 -R o/r",
                                            [self.READY, *dialog(answer)]), "#93")

    def test_dialog_answer_revokes_a_typed_approval(self):
        for answer in ("Merge #93", "Wait", "something else"):
            with self.subTest(answer=answer):
                self.assertDenied(self.bash("gh pr merge 93 -R o/r",
                                            [owner("merge #93"), *dialog(answer)]), "#93")
                self.assertDenied(self.bash("gh pr merge 93 -R o/r",
                                            [self.READY, owner("merge"), *dialog(answer)]),
                                  "#93")

    def test_dialog_answer_on_a_non_genuine_record_still_revokes(self):
        # K2: revocation only removes authorizations, so any answer the walk reads counts
        for flag in ("isMeta", "isSidechain", "isCompactSummary"):
            ask = tool_use("AskUserQuestion", "q1", mid="m2", questions=[])
            answer = result("q1", "Wait")
            answer[flag] = True
            with self.subTest(flag=flag):
                self.assertEqual(self.allowed_prs([owner("merge #93"), ask, answer],
                                                  prs=(93,)), [])
                # it also voids an offer it follows
                self.assertEqual(self.allowed_prs(
                    [said("Ready to merge: #93", mid="m1"), ask, answer, owner("merge")],
                    prs=(93,)), [])
        # a non-genuine record still never approves, and another tool's result is skipped
        shaped = result("b1", "Merge #93", dialog_shaped("Merge #93"))
        shaped["isMeta"] = True
        self.assertEqual(self.allowed_prs([owner("merge #93"),
                                           tool_use("Bash", "b1", command="cat x"), shaped],
                                          prs=(93,)), [93])

    def test_later_plain_owner_message_revokes_a_typed_approval(self):
        self.assertDenied(self.bash("gh pr merge 93 -R o/r",
                                    [owner("merge #93"), owner("actually wait")]), "#93")
        self.assertDenied(self.bash("gh pr merge 93 -R o/r",
                                    [self.READY, owner("merge"), owner("hmm")]), "#93")

    def test_dialog_shaped_result_of_another_tool_is_not_an_interaction(self):
        shaped = dialog_shaped("Merge #93")
        recs = [owner("merge #93"), tool_use("Bash", "b1", command="cat x"),
                result("b1", "Merge #93", shaped)]
        self.assertPasses(self.bash("gh pr merge 93 -R o/r", recs))
        recs = [self.READY, tool_use("Bash", "b1", command="cat x"),
                result("b1", "Merge #93", shaped)]
        self.assertDenied(self.bash("gh pr merge 93 -R o/r", recs), "#93")
        # its tool_use is unknown here: still skipped, never an approval
        self.assertPasses(self.bash("gh pr merge 93 -R o/r",
                                    [owner("merge #93"), result("zz", "x", shaped)]))

    # --- non-genuine records (AC-6) ---------------------------------------------------------

    def test_non_genuine_records_never_authorize(self):
        for rec in (assistant("merge #93"), said("merge #93"), sidechain("merge #93"),
                    meta("merge #93"), compact("merge #93"), sidechain("merge"),
                    meta("merge"), compact("merge")):
            for recs in ([rec], [self.READY, rec]):
                with self.subTest(rec=rec.get("type"), keys=sorted(rec), n=len(recs)):
                    self.assertDenied(self.bash("gh pr merge 93 -R o/r", recs), "#93")


if __name__ == "__main__":
    unittest.main()
