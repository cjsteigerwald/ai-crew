"""thread-lineage-gate: handoff titles are "<name> (N+1)", and a continuation can do
nothing but delete its predecessor until the predecessor is gone.

Runs the hook the way Claude Code does (JSON on stdin) against a fake `t3` CLI whose
threads live in a JSON file. A missing thread answers like the real CLI does for a
deleted one: "Thread <id> is no longer available." and exit 1."""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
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
                import json, sys
                tid = sys.argv[3]
                threads = json.load(open({self.threads!r}))
                if tid not in threads:
                    print(f"Thread {{tid}} is no longer available.", file=sys.stderr)
                    sys.exit(1)
                print(json.dumps({{"thread": {{"title": threads[tid]}}}}))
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
        return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecisionReason"] \
            if r.stdout.strip() else None

    def launch(self, me, title, marker=None, event="PreToolUse", response=None):
        msg = "Do exactly two things: A and B. Do nothing else; do not widen scope."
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
                          ("Bash", {"command": f"t3-delete-thread {PRED} && rm -rf /x"})):
            self.assertIn(f"continues {PRED}", self.tool(CONT, name, **inp), name)
        # Reading, settling and deleting the predecessor stay open.
        self.assertIsNone(self.tool(CONT, "mcp__t3-code__t3_thread_organize",
                                    action="settle", threadId=PRED))
        self.assertIsNone(self.tool(CONT, "Bash", command=f"/p/bin/t3-delete-thread {PRED}"))
        # Once T3 reports it gone, work proceeds and the marker is cleared.
        self.set_threads({CONT: "Delete SPN secrets (1)"})
        self.assertIsNone(self.tool(CONT, "Edit", file_path="/x"))
        self.assertEqual(os.listdir(os.path.join(self.tmp, "crew-gates", "predecessors")), [])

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
