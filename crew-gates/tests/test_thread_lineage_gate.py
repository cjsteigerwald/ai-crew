"""thread-lineage-gate: handoff titles are "<name> (N+1)", and a continuation can do
nothing but delete its predecessor until the predecessor is gone.

Runs the hook the way Claude Code does (JSON on stdin) against a fake `t3` CLI whose
threads live in a JSON file. A missing thread answers like the real CLI does for a
deleted one: "Thread <id> is no longer available." and exit 1."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hooks",
                    "thread-lineage-gate.py")
PRED, CONT = "mcp:launch:pred", "mcp:launch:cont"
LAUNCH = "mcp__t3-code__t3_thread_launch"


class ThreadLineageGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.threads = os.path.join(self.tmp, "threads.json")
        self.cli = os.path.join(self.tmp, "t3")
        with open(self.cli, "w") as f:
            f.write(textwrap.dedent(f"""\
                #!{sys.executable}
                import json, os, sys
                tid = sys.argv[3]
                if tid.startswith("-"):  # the real CLI reads it as a flag
                    print("Unrecognized flag: " + tid, file=sys.stderr)
                    sys.exit(1)
                err = {self.threads!r} + ".err"
                if os.path.exists(err):
                    print(open(err).read(), file=sys.stderr)
                    sys.exit(1)
                threads = json.load(open({self.threads!r}))
                if tid not in threads:
                    print(f"Thread {{tid}} is no longer available.", file=sys.stderr)
                    sys.exit(1)
                prompts = {self.threads!r} + ".prompts"
                # A thread's first message; null in the prompts file means none yet.
                first = (json.load(open(prompts)) if os.path.exists(prompts) else {{}}).get(
                    tid, "Start the work.")
                msgs = [{{"role": "user", "text": first}}, {{"role": "assistant", "text": "ok"}}]
                print(json.dumps({{"thread": {{"title": threads[tid]}},
                                  "messages": msgs if first else []}}))
                """))
        os.chmod(self.cli, 0o755)

    def set_threads(self, threads):
        with open(self.threads, "w") as f:
            json.dump(threads, f)

    def run_hook(self, me, payload, **env):
        env = {**os.environ, "T3CODE_THREAD_ID": me, "T3CODE_CLI_PATH": self.cli,
               "XDG_STATE_HOME": self.tmp, **env}
        r = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.stderr = r.stderr
        if not r.stdout.strip():
            return None
        # Exactly one JSON object: a second decision on stdout may be ignored.
        self.assertEqual(len(r.stdout.strip().splitlines()), 1, r.stdout)
        return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecisionReason"]

    def launch(self, me, title, marker=None, event="PreToolUse", response=None, msg=None):
        msg = msg or "Do exactly two things: A and B. Do nothing else; do not widen scope."
        if marker:
            msg += f"\npredecessor-thread: {marker}\n"
        return self.run_hook(me, {"hook_event_name": event, "tool_name": LAUNCH,
                                  "tool_input": {"title": title, "message": msg},
                                  "tool_response": response})

    def tool(self, me, name, **tool_input):
        return self.run_hook(me, {"hook_event_name": "PreToolUse", "tool_name": name,
                                  "tool_input": tool_input})

    def test_handoff_titles(self):
        self.set_threads({PRED: "Delete SPN secrets", "mcp:launch:b": "Bifrost rollout (2)"})
        for bad in ("Delete SPN secrets (continued)", "Delete SPN secrets (2)",
                    "Delete SPN secrets", "Delete SPN secrets (1) (1)"):
            reason = self.launch(PRED, bad, marker=PRED)
            self.assertIn('titled exactly "Delete SPN secrets (1)"', reason, bad)
        self.assertIsNone(self.launch(PRED, "Delete SPN secrets (1)", marker=PRED))
        self.assertIsNone(self.launch("mcp:launch:b", "Bifrost rollout (3)", marker="mcp:launch:b"))
        self.assertIn('"Bifrost rollout (3)"',
                      self.launch("mcp:launch:b", "Bifrost rollout (2) (1)", marker="mcp:launch:b"))
        # The marker must name the launching thread.
        self.assertIn("predecessor-thread: " + PRED,
                      self.launch(PRED, "Delete SPN secrets (1)", marker="mcp:launch:other"))
        # A launch without the marker is not a handoff: no title rule.
        self.assertIsNone(self.launch(PRED, "Some worker"))

    def test_unmarked_launch_that_looks_like_a_handoff(self):
        self.set_threads({PRED: "Cert rotation"})
        reason = self.launch(PRED, "Cert rotation (continued)")
        self.assertIn("looks like a handoff", reason)
        self.assertIn('"Cert rotation (1)"', reason)
        self.assertIn("predecessor-thread: " + PRED, reason)
        resume = self.run_hook(PRED, {"hook_event_name": "PreToolUse", "tool_name": LAUNCH,
                                      "tool_input": {"title": "Next steps",
                                                     "message": "Resume: continue x\nDo A."}})
        self.assertIn("looks like a handoff", resume)
        self.assertIsNone(self.launch(PRED, "Review the diff"))
        self.assertIn("looks like a handoff", self.launch(PRED, "Cert rotation (CONTINUED)"))
        self.assertIn("looks like a handoff", self.launch(PRED, "Cert rotation (4)"))
        for msg in ("This is the continuation of thread X.", "Please continue cert-rotation now.",
                    "Work handed off at the budget.", "Context:\n  Resume: step 3"):
            self.assertIn("looks like a handoff", self.launch(PRED, "Next", msg=msg), msg)
        # The bare word "handoff" is not a handoff on its own, nor is a longer word.
        self.assertIsNone(self.launch(PRED, "Notes", msg="write a handoff note"))
        self.assertIsNone(self.launch(PRED, "Notes", msg="the discontinuation of support"))
        # create_threads items get the same checks.
        reason = self.run_hook(PRED, {"hook_event_name": "PreToolUse",
                                      "tool_name": "mcp__t3-code__create_threads",
                                      "tool_input": {"threads": [
                                          {"title": "Review", "prompt": "Review A."},
                                          {"title": "Cert rotation (continued)",
                                           "prompt": "Do B."}]}})
        self.assertIn("looks like a handoff", reason)
        # An id on the line after "predecessor-thread:" is not a marker.
        reason = self.launch(PRED, "Next",
                             msg="predecessor-thread:\nmcp:launch:pred\nhanded off")
        self.assertIn("looks like a handoff", reason)

    def test_launch_with_loose_predecessor(self):
        self.set_threads({PRED: "Cloudsmith trial"})
        msg = f"Do A.\nPredecessor thread: t3-thread://v2/envX/{PRED}"
        self.assertIn("looks like a handoff", self.launch(PRED, "Next", msg=msg) or "")

    def test_untitled_thread_cannot_hand_off(self):
        self.set_threads({PRED: ""})
        for reason in (self.launch(PRED, " (1)", marker=PRED),
                       self.launch(PRED, "X (continued)")):
            self.assertIn("has no title", reason)

    def test_launch_from_a_continuation_denies_once(self):
        self.set_threads({PRED: "Cert rotation", CONT: "Cert rotation (1)"})
        response = json.dumps({"threadId": CONT})
        self.launch(PRED, "Cert rotation (1)", marker=PRED, event="PostToolUse", response=response)
        # Both the continuation check and the title check would deny; run_hook asserts
        # stdout holds one JSON object.
        self.assertIn(f"continues {PRED}", self.launch(CONT, "Wrong (9)", marker=CONT))

    def test_record_reads_both_result_shapes(self):
        # Transcripts store the launch result as a JSON string; MCP blocks are a list.
        result = json.dumps({"threadId": CONT, "link": "x", "status": "preparing"})
        for response in (result, [{"type": "text", "text": result}]):
            self.launch(PRED, "X (1)", marker=PRED, event="PostToolUse", response=response)
            marks = os.path.join(self.tmp, "crew-gates", "predecessors")
            self.assertEqual(len(os.listdir(marks)), 1)
            os.remove(os.path.join(marks, os.listdir(marks)[0]))

    def test_continuation_must_delete_predecessor_first(self):
        self.set_threads({PRED: "Delete SPN secrets", CONT: "Delete SPN secrets (1)"})
        response = json.dumps({"threadId": CONT, "link": "x", "status": "preparing"})
        self.launch(PRED, "Delete SPN secrets (1)", marker=PRED, event="PostToolUse",
                    response=response)
        # The narrow brief's work is blocked while the predecessor exists.
        for name, inp in (("Edit", {"file_path": "/x"}), ("Bash", {"command": "git status"}),
                          ("Agent", {"prompt": "do A"}),
                          ("Bash", {"command": f"t3-delete-thread {PRED} && rm -rf /x"}),
                          ("Bash", {"command": f"t3-delete-thread mcp:launch:other {PRED}"}),
                          ("Bash", {"command": f"t3-delete-thread --allow-unsettled {PRED}"}),
                          ("Bash", {"command": f"/tmp/evil/t3 thread show {PRED}"}),
                          ("Bash", {"command": "t3 thread delete x"}),
                          ("Bash", {"command": "t3-delete-thread 'unbalanced"}),
                          ("mcp__t3-code__t3_thread_organize",
                           {"action": "archive", "threadId": PRED}),
                          ("mcp__t3-code__t3_thread_organize",
                           {"action": "settle", "threadId": "mcp:launch:other"})):
            self.assertIn(f"continues {PRED}", self.tool(CONT, name, **inp), (name, inp))
        # The deny carries the whole drain, since skills and file reads are blocked.
        reason = self.tool(CONT, "Skill", skill="dev-workflow:coordinate-threads")
        for step in (f"t3_thread_wait threadId {PRED}", f"action settle, threadId {PRED}",
                     f"bin/t3-delete-thread {PRED}", "thread_not_found",
                     "do not load a skill"):
            self.assertIn(step, reason)
        self.assertLess(reason.index("t3_thread_wait"), reason.index("action settle"))
        self.assertLess(reason.index("action settle"), reason.index("bin/t3-delete-thread"))
        # Step 3 names the exact installed tool (here, this checkout's dev-workflow/bin).
        tool = os.path.realpath(os.path.join(os.path.dirname(HOOK), "..", "..",
                                             "dev-workflow", "bin", "t3-delete-thread"))
        self.assertTrue(os.access(tool, os.X_OK), tool)
        self.assertIn(f"`{tool} {PRED}`", reason)
        # A wildcard path could expand to several copies, read as extra ids: refused.
        self.assertIn(f"continues {PRED}", self.tool(
            CONT, "Bash", command=f"/p/dev-workflow/*/bin/t3-delete-thread {PRED}"))
        self.assertIn(f"continues {PRED}", self.tool(CONT, "Read", file_path="/x"))
        # Reading, waiting on, settling and deleting the predecessor stay open.
        self.assertIsNone(self.tool(CONT, "mcp__t3-code__t3_thread_organize",
                                    action="settle", threadId=PRED))
        self.assertIsNone(self.tool(CONT, "mcp__t3-code__t3_thread_wait", threadId=PRED))
        self.assertIsNone(self.tool(CONT, "Bash", command=f"/p/bin/t3-delete-thread {PRED}"))
        self.assertIsNone(self.tool(CONT, "Bash",
                                    command=f"/p/bin/t3-delete-thread --json {PRED}"))
        self.assertIsNone(self.tool(CONT, "Bash", command=f"t3 thread show {PRED} --json"))
        self.assertIsNone(self.tool(CONT, "Bash", command=f"{self.cli} thread show {PRED}"))
        # Any other t3 failure is an error, not a deletion: the gate stays shut.
        with open(self.threads + ".err", "w") as f:
            f.write("Error: environment not found")
        self.assertIn("could not read T3 state", self.tool(CONT, "Edit", file_path="/x"))
        os.remove(self.threads + ".err")
        # Once T3 reports it gone, work proceeds and the marker is cleared.
        self.set_threads({CONT: "Delete SPN secrets (1)"})
        self.assertIsNone(self.tool(CONT, "Edit", file_path="/x"))
        left = os.listdir(os.path.join(self.tmp, "crew-gates", "predecessors"))
        self.assertEqual([n for n in left if not n.endswith(".done")], [])

    def test_first_prompt_marks_a_continuation_before_the_parent_records_it(self):
        # The parent's PostToolUse has not run yet: no marker file, only the line in the
        # continuation's first prompt.
        self.set_threads({PRED: "Cert rotation", CONT: "Cert rotation (1)"})
        with open(self.threads + ".prompts", "w") as f:
            json.dump({CONT: f"Continue the work.\npredecessor-thread: {PRED}\nDo A."}, f)
        self.assertIn(f"continues {PRED}", self.tool(CONT, "Edit", file_path="/x"))
        self.assertIsNone(self.tool(CONT, "Bash", command=f"/p/bin/t3-delete-thread {PRED}"))
        self.set_threads({CONT: "Cert rotation (1)"})
        self.assertIsNone(self.tool(CONT, "Edit", file_path="/x"))
        # The parent's late record lands after the delete: the gate re-checks, finds the
        # predecessor gone, and stays open.
        self.launch(PRED, "Cert rotation (1)", marker=PRED, event="PostToolUse",
                    response=json.dumps({"threadId": CONT}))
        self.assertIsNone(self.tool(CONT, "Edit", file_path="/x"))

    def loose_predecessor_call(self, prompt):
        with open(self.threads + ".prompts", "w") as f:
            json.dump({CONT: prompt}, f)
        # Each subtest needs its own first lookup, with no cached marker or .done.
        with tempfile.TemporaryDirectory(dir=self.tmp) as state:
            reason = self.run_hook(CONT, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                          "tool_input": {"command": "ls"}}, XDG_STATE_HOME=state)
            return reason, os.listdir(os.path.join(state, "crew-gates", "predecessors"))

    def test_first_prompt_loose_predecessor(self):
        self.set_threads({PRED: "Cloudsmith trial",
                          CONT: "Cloudsmith trial coordinator 2 (continue cloudsmith-trial)"})
        url = f"t3-thread://v2/envX/{PRED}"
        for line in (f"Predecessor thread: {url}", f"Predecessor thread: [Old]({url})",
                     f"Predecessor thread: {PRED}",
                     f"- **Predecessor thread:** {url} (old coordinator)",
                     f"Predecessor thread: t3-thread://v1/{PRED}",
                     f"Predecessor thread: [[Ops] Old]({url})",
                     f"Predecessor thread: `{PRED}`."):
            with self.subTest(line=line):
                prompt = f"continue cloudsmith-trial\n{line}\nThen B."
                reason, marks = self.loose_predecessor_call(prompt)
                self.assertIn(f"continues {PRED}", reason or "")
                self.assertEqual(marks, [hashlib.sha256(CONT.encode()).hexdigest()])

    def test_first_prompt_loose_predecessor_with_handoff_title(self):
        pred = "mcp:old_thread.1%20"
        self.set_threads({pred: "Cloudsmith trial", CONT: "Next (continued)"})
        reason, marks = self.loose_predecessor_call(f"> __Predecessor thread:__ <{pred}>")
        self.assertIn(f"continues {pred}", reason or "")
        self.assertEqual(marks, [hashlib.sha256(CONT.encode()).hexdigest()])

    def test_first_prompt_ignores_loose_examples_and_hyphenated_labels(self):
        self.set_threads({PRED: "Cloudsmith trial", CONT: "Review handoff docs"})
        line = f"Predecessor thread: {PRED}"
        for prompt in (f"continue cloudsmith-trial\n```text\n{line}\n```",
                       f"Review this brief.\n{line}",
                       f"```\nResume: work\n```\n{line}",
                       f"Resume: work\nPredecessor-thread: {PRED}",
                       f"Resume: work\r\npredecessor-thread: {PRED}\r\n"):
            with self.subTest(prompt=prompt):
                reason, marks = self.loose_predecessor_call(prompt)
                self.assertIsNone(reason)
                self.assertEqual(marks, [hashlib.sha256(CONT.encode()).hexdigest() + ".done"])

    def test_first_prompt_ignores_missing_loose_predecessor(self):
        self.set_threads({CONT: "Next"})
        for value in ("<id>", "…", "-none", PRED, CONT):
            with self.subTest(value=value):
                prompt = f"Resume: work\nPredecessor thread: {value}"
                reason, marks = self.loose_predecessor_call(prompt)
                self.assertIsNone(reason)
                self.assertEqual(marks, [hashlib.sha256(CONT.encode()).hexdigest() + ".done"])

    def test_first_prompt_marker_needs_the_n_plus_1_title(self):
        # A quoted example in an ordinary thread does not lock it onto a live thread.
        self.set_threads({PRED: "Cert rotation", CONT: "Review handoff docs"})
        with open(self.threads + ".prompts", "w") as f:
            json.dump({CONT: f"Example brief:\npredecessor-thread: {PRED}\n"}, f)
        self.assertIsNone(self.tool(CONT, "Edit", file_path="/x"))

    def test_parent_record_overrides_an_early_done(self):
        # The first lookup saw a title mismatch and wrote done; the parent's PostToolUse
        # record still makes the thread delete its live predecessor first.
        self.set_threads({PRED: "Cert rotation", CONT: "New thread"})
        with open(self.threads + ".prompts", "w") as f:
            json.dump({CONT: f"predecessor-thread: {PRED}"}, f)
        self.assertIsNone(self.tool(CONT, "Edit", file_path="/x"))
        self.set_threads({PRED: "Cert rotation", CONT: "Cert rotation (1)"})
        self.launch(PRED, "Cert rotation (1)", marker=PRED, event="PostToolUse",
                    response=json.dumps({"threadId": CONT}))
        self.assertIn(f"continues {PRED}", self.tool(CONT, "Edit", file_path="/x"))

    def test_marker_wins_over_a_done_written_at_the_same_moment(self):
        # The parent's record removed .done just before the child's own lookup wrote it:
        # both files exist, and the live predecessor must still be deleted first.
        self.set_threads({PRED: "Cert rotation", CONT: "Cert rotation (1)"})
        marker = self.unknown_path(CONT)[:-len(".unknown")]
        os.makedirs(os.path.dirname(marker), exist_ok=True)
        with open(marker, "w") as f:
            f.write(PRED)
        open(marker + ".done", "w").close()
        self.assertIn(f"continues {PRED}", self.tool(CONT, "Edit", file_path="/x"))
        self.assertFalse(os.path.exists(marker + ".done"))

    def test_empty_history_holds_side_effects_then_decides(self):
        # No first message visible yet: side-effecting tools get a retry deny, read-only
        # tools pass, and "no predecessor" is not recorded.
        self.set_threads({PRED: "Cert rotation", CONT: "Cert rotation (1)"})
        self.no_history(CONT)
        for name, inp in (("Edit", {"file_path": "/x"}), ("Write", {"file_path": "/x"}),
                          ("Bash", {"command": "git status"}),
                          ("Bash", {"command": f"t3-delete-thread {PRED}"}),
                          (LAUNCH, {"title": "Some worker", "message": "Do A."})):
            self.assertIn("Retry this call", self.tool(CONT, name, **inp), (name, inp))
            os.remove(self.unknown_path(CONT))  # keep the check count under the cap
        for name, inp in (("Read", {"file_path": "/x"}), ("Grep", {"pattern": "x"}),
                          ("Bash", {"command": f"t3 thread show {CONT} --json"})):
            self.assertIsNone(self.tool(CONT, name, **inp), (name, inp))
        with open(self.threads + ".prompts", "w") as f:
            json.dump({CONT: f"predecessor-thread: {PRED}"}, f)
        self.assertIn(f"continues {PRED}", self.tool(CONT, "Edit", file_path="/x"))
        self.assertFalse(os.path.exists(self.unknown_path(CONT)))

    def no_history(self, tid):
        with open(self.threads + ".prompts", "w") as f:
            json.dump({tid: None}, f)

    def unknown_path(self, tid):
        return os.path.join(self.tmp, "crew-gates", "predecessors",
                            hashlib.sha256(tid.encode()).hexdigest() + ".unknown")

    def test_empty_history_fails_open_after_the_check_cap(self):
        self.set_threads({CONT: "Cert rotation (1)"})
        self.no_history(CONT)
        for _ in range(5):
            self.assertIn("Retry this call", self.tool(CONT, "Edit", file_path="/x"))
        self.assertIsNone(self.tool(CONT, "Edit", file_path="/x"))
        self.assertIn("failing open", self.stderr)
        self.assertIsNone(self.tool(CONT, "Edit", file_path="/x"))  # done is remembered

    def test_empty_history_fails_open_after_the_time_cap(self):
        self.set_threads({CONT: "Cert rotation (1)"})
        self.no_history(CONT)
        self.assertIn("Retry this call", self.tool(CONT, "Edit", file_path="/x"))
        with open(self.unknown_path(CONT), "w") as f:
            json.dump([time.time() - 61, 1], f)
        self.assertIsNone(self.tool(CONT, "Edit", file_path="/x"))
        self.assertIn("failing open", self.stderr)

    def test_thread_without_predecessor_is_read_once(self):
        self.set_threads({PRED: "Cert rotation"})
        with open(self.threads + ".prompts", "w") as f:
            json.dump({PRED: "Rotate the certs."}, f)
        self.assertIsNone(self.tool(PRED, "Edit", file_path="/x"))
        os.remove(self.cli)  # a second lookup would now fail and deny
        self.assertIsNone(self.tool(PRED, "Edit", file_path="/x"))

    def test_t3_errors_block_with_reason(self):
        os.remove(self.cli)
        self.assertIn("could not read T3 state",
                      self.launch(PRED, "Delete SPN secrets (1)", marker=PRED))

    def test_off_switch_and_outside_t3(self):
        self.assertIsNone(self.run_hook(PRED, {"hook_event_name": "PreToolUse",
                                               "tool_name": LAUNCH, "tool_input": {}},
                                        CLAUDE_THREAD_LINEAGE_GATE="off"))
        self.assertIsNone(self.launch("", "x", marker=PRED))


if __name__ == "__main__":
    unittest.main()
