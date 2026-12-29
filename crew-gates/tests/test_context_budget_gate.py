"""context-budget-gate.py: warn past the model's trigger, block all but the handoff tools
at its ceiling.

Runs the hook as a subprocess with a hook payload on stdin, exactly as Claude Code does,
and reads its stdout. The context size comes from a fixture transcript's usage records.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hooks",
                    "context-budget-gate.py")
OPUS, HAIKU55, SONNET45 = ("claude-opus-5-5", "us.anthropic.claude-haiku-5-5",
                           "claude-sonnet-4-5-20250929")
T3 = "mcp__t3-code__"


def usage_record(ctx, model, mid, sidechain=False):
    """An assistant record whose four usage counters sum to `ctx`."""
    msg = {"id": mid, "role": "assistant", "content": [],
           "usage": {"input_tokens": 2, "cache_creation_input_tokens": 1111,
                     "cache_read_input_tokens": ctx - 1913, "output_tokens": 800}}
    if model is not None:
        msg["model"] = model
    rec = {"type": "assistant", "message": msg}
    if sidechain:
        rec["isSidechain"] = True
    return rec


class Base(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.td.name, "home")
        self.config = os.path.join(self.home, ".claude")
        os.makedirs(self.config)
        self.handoffs = os.path.join(self.home, "repos", "work", "handoffs")

    def tearDown(self):
        self.td.cleanup()

    def transcript(self, *sizes, model=OPUS, extra=(), name="t.jsonl"):
        """Main-chain assistant records with the given context sizes, oldest first,
        followed by any `extra` records."""
        recs = [{"type": "user", "message": {"role": "user", "content": "hi"}}]
        recs += [usage_record(n, model, f"msg_{i}") for i, n in enumerate(sizes)]
        recs += list(extra)
        path = os.path.join(self.td.name, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write("\n".join(json.dumps(r) for r in recs) + "\n")
        return path

    def crew_config(self, **keys):
        d = os.path.join(self.config, "plugins", "data", "crew")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "config.json"), "w") as fh:
            json.dump(keys, fh)

    def run_hook(self, event, transcript, tool=None, tool_input=None, env_extra=None,
                 **fields):
        payload = {"hook_event_name": event, "transcript_path": transcript,
                   "session_id": "s", "cwd": self.td.name}
        if tool is not None:
            payload["tool_name"] = tool
            payload["tool_input"] = tool_input or {}
        payload.update(fields)
        env = dict(os.environ)
        for k in ("CLAUDE_CONTEXT_BUDGET_GATE", "CLAUDE_CONTEXT_BUDGET_WRITE_DIRS",
                  "CREW_CONFIG_FILE"):
            env.pop(k, None)
        env["HOME"] = self.home
        env["CLAUDE_CONFIG_DIR"] = self.config
        env.update(env_extra or {})
        proc = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                              capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        return json.loads(proc.stdout)["hookSpecificOutput"] if proc.stdout.strip() else None

    def pre(self, transcript, tool, tool_input=None, **kw):
        return self.run_hook("PreToolUse", transcript, tool, tool_input, **kw)

    def assertDenied(self, out):
        self.assertIsNotNone(out)
        self.assertEqual(out["permissionDecision"], "deny")
        return out["permissionDecisionReason"]

    def assertWarned(self, out, event):
        self.assertIsNotNone(out)
        self.assertEqual(out["hookEventName"], event)
        self.assertNotIn("permissionDecision", out)
        return out["additionalContext"]


class TestBudgets(Base):
    def test_below_trigger_is_silent_on_every_event(self):
        t = self.transcript(150_000, 199_999)
        self.assertIsNone(self.run_hook("UserPromptSubmit", t))
        self.assertIsNone(self.run_hook("PostToolUse", t, "Bash", {"command": "ls"}))
        self.assertIsNone(self.pre(t, "Bash", {"command": "rm -rf build"}))

    def test_warn_band_warns_on_prompt_and_allows_tools(self):
        t = self.transcript(250_000)
        text = self.assertWarned(self.run_hook("UserPromptSubmit", t), "UserPromptSubmit")
        for want in ("250,000", "200,000", "Finish the current pass", "vault-capture",
                     "t3_thread_launch"):
            self.assertIn(want, text)
        self.assertLess(len(text.split()), 80)
        self.assertIsNone(self.pre(t, "Bash", {"command": "rm -rf build"}))
        self.assertIsNone(self.pre(t, "Agent", {"prompt": "x"}))

    def test_post_tool_use_warns_on_entering_band_and_each_step(self):
        post = lambda t: self.run_hook("PostToolUse", t, "Bash", {"command": "ls"})
        self.assertWarned(post(self.transcript(190_000, 205_000)), "PostToolUse")
        self.assertWarned(post(self.transcript(205_000)), "PostToolUse")
        self.assertWarned(post(self.transcript(248_000, 251_000)), "PostToolUse")
        self.assertIsNone(post(self.transcript(251_000, 259_000)))
        self.assertIsNone(post(self.transcript(305_000, 310_000)))

    def test_ceiling_blocks_a_tool_outside_the_handoff_set(self):
        t = self.transcript(300_000)
        reason = self.assertDenied(self.pre(t, "Bash", {"command": "rm -rf build"}))
        for want in ("300,000", "ceiling", "t3_thread_launch",
                     "CLAUDE_CONTEXT_BUDGET_GATE=off"):
            self.assertIn(want, reason)
        for tool, inp in (("Agent", {"prompt": "x"}), (T3 + "delegate_task", {}),
                          (T3 + "pull_request_create", {}), ("WebFetch", {}),
                          ("Write", {"file_path": "/tmp/x.py"}),
                          ("NotebookEdit", {"notebook_path": self.handoffs + "/n.ipynb"})):
            self.assertDenied(self.pre(t, tool, inp))

    def test_ceiling_prompt_warning_names_the_ceiling(self):
        text = self.assertWarned(self.run_hook("UserPromptSubmit", self.transcript(320_000)),
                                 "UserPromptSubmit")
        self.assertIn("300,000 ceiling", text)

    def test_haiku_5_5_trigger_and_ceiling_are_100k(self):
        self.assertIsNone(self.pre(self.transcript(99_999, model=HAIKU55), "Bash",
                                   {"command": "make"}))
        t = self.transcript(100_000, model=HAIKU55)
        self.assertIn("100,000", self.assertDenied(self.pre(t, "Bash", {"command": "make"})))
        self.assertWarned(self.run_hook("UserPromptSubmit", t), "UserPromptSubmit")

    def test_4_5_models_trigger_and_ceiling_are_130k(self):
        self.assertIsNone(self.run_hook("UserPromptSubmit",
                                        self.transcript(129_999, model=SONNET45)))
        t = self.transcript(130_000, model=SONNET45)
        self.assertIn("130,000", self.assertDenied(self.pre(t, "Edit",
                                                            {"file_path": "/tmp/a"})))

    def test_unknown_or_missing_model_uses_the_1m_row(self):
        for model in (None, "some-new-model"):
            self.assertWarned(self.run_hook("UserPromptSubmit",
                                            self.transcript(250_000, model=model)),
                              "UserPromptSubmit")
            self.assertIsNone(self.pre(self.transcript(250_000, model=model), "Bash",
                                       {"command": "make"}))
            self.assertDenied(self.pre(self.transcript(300_000, model=model), "Bash",
                                       {"command": "make"}))

    def test_newest_main_chain_message_counts(self):
        # A newer sidechain record and a harness <synthetic> record are not the session's
        # context; a /compact drop to a small newest record lifts the block.
        t = self.transcript(150_000, extra=[usage_record(900_000, OPUS, "side", True)])
        self.assertIsNone(self.pre(t, "Bash", {"command": "make"}))
        t = self.transcript(400_000, extra=[usage_record(1913, "<synthetic>", "syn")])
        self.assertDenied(self.pre(t, "Bash", {"command": "make"}))
        self.assertIsNone(self.pre(self.transcript(400_000, 40_000), "Bash",
                                   {"command": "make"}))


class TestHandoffAllowlist(Base):
    def setUp(self):
        super().setUp()
        self.t = self.transcript(400_000)

    def allowed(self, tool, inp=None, **kw):
        self.assertIsNone(self.pre(self.t, tool, inp, **kw), (tool, inp))

    def denied(self, tool, inp=None, **kw):
        self.assertDenied(self.pre(self.t, tool, inp, **kw))

    def test_read_and_bookkeeping_tools(self):
        for tool in ("Read", "Grep", "Glob", "ToolSearch", "TodoWrite", "AskUserQuestion"):
            self.allowed(tool, {})

    def test_t3_thread_tools(self):
        for name in ("t3_thread_launch", "t3_thread_update", "t3_thread_configure",
                     "t3_thread_organize", "t3_thread_read", "send_to_user",
                     "task_status", "task_cancel"):
            self.allowed(T3 + name)
        self.denied(T3 + "t3_thread_launch_x")
        self.denied("mcp__other__t3_thread_launch")

    def test_memory_writes_under_any_claude_config_dir(self):
        for base in (".claude", ".claude-personal"):
            p = os.path.join(self.home, base, "projects", "-p", "memory", "resume.md")
            for tool in ("Write", "Edit", "MultiEdit"):
                self.allowed(tool, {"file_path": p})
        self.denied("Write", {"file_path": os.path.join(
            self.home, ".claude", "projects", "-p", "notes.md")})
        self.denied("Write", {"file_path": os.path.join(
            self.home, ".claude", "projects", "-p", "memory", "..", "..", "x.md")})
        self.denied("Write", {"file_path": os.path.join(
            self.home, ".claude", "settings.json")})

    def test_handoffs_dir_default_and_from_crew_config(self):
        self.allowed("Write", {"file_path": os.path.join(self.handoffs, "h.md")})
        self.denied("Write", {"file_path": self.handoffs + "-x/h.md"})
        notes = os.path.join(self.home, "notes")
        self.crew_config(handoffs_dir="~/notes/handoffs", delivery_dir="~/notes/out")
        self.allowed("Write", {"file_path": os.path.join(notes, "handoffs", "h.md")})
        self.allowed("Edit", {"file_path": os.path.join(notes, "out", "d.md")})
        self.denied("Write", {"file_path": os.path.join(self.handoffs, "h.md")})

    def test_extra_write_dirs_from_env(self):
        sessions = os.path.join(self.home, "vault", "Sessions")
        env = {"CLAUDE_CONTEXT_BUDGET_WRITE_DIRS": "~/vault/Sessions" + os.pathsep + "/x/y"}
        self.allowed("Write", {"file_path": sessions + "/s.md"}, env_extra=env)
        self.allowed("Write", {"file_path": "/x/y/z.md"}, env_extra=env)
        self.denied("Write", {"file_path": sessions + "/s.md"})

    def test_bash_handoff_commands(self):
        for cmd in (":", "  :  ", "git status", "git diff --stat", "git log --oneline -3",
                    "git add -A", "git commit -m 'wip; handoff && more'", "git push -u origin b",
                    "git stash", "git -C /repo status", "sqlite3 -readonly db.sqlite 'select 1'"):
            self.allowed("Bash", {"command": cmd})
        for cmd in ("git status; rm -rf x", "git status && make", "git diff > out.txt",
                    "git log | tee f", "git statusx", "git checkout main", "git log $(rm x)",
                    "git log `rm x`", "git status\nrm x", "sqlite3 db 'delete from t'",
                    "cd /repo && git status", "rm -rf build", "git -C /repo reset --hard",
                    "git commit -m 'unterminated"):
            self.denied("Bash", {"command": cmd})


class TestExemptions(Base):
    def test_subagent_is_never_measured_by_the_parents_count(self):
        t = self.transcript(400_000)
        self.assertIsNone(self.pre(t, "Bash", {"command": "make"}, agent_id="a1",
                                   agent_type="claude-crew:claude-scout"))
        self.assertIsNone(self.run_hook("PostToolUse", t, "Bash", {"command": "make"},
                                        agent_id="a1"))
        sub = self.transcript(400_000, name="s/subagents/agent-a1.jsonl")
        self.assertIsNone(self.pre(sub, "Bash", {"command": "make"}))
        # agent_type alone is a main session started with a settings agent: still gated.
        self.assertDenied(self.pre(t, "Bash", {"command": "make"}, agent_type="custom"))

    def test_off_switch(self):
        t = self.transcript(400_000)
        env = {"CLAUDE_CONTEXT_BUDGET_GATE": "off"}
        self.assertIsNone(self.pre(t, "Bash", {"command": "make"}, env_extra=env))
        self.assertIsNone(self.run_hook("UserPromptSubmit", t, env_extra=env))

    def test_missing_or_empty_transcript_is_a_no_op(self):
        missing = os.path.join(self.td.name, "nope.jsonl")
        self.assertIsNone(self.pre(missing, "Bash", {"command": "make"}))
        self.assertIsNone(self.run_hook("UserPromptSubmit", missing))
        self.assertIsNone(self.pre("", "Bash", {"command": "make"}))
        self.assertIsNone(self.pre(self.transcript(), "Bash", {"command": "make"}))

    def test_non_json_stdin_is_a_no_op(self):
        proc = subprocess.run([sys.executable, HOOK], input="not json",
                              capture_output=True, text=True, timeout=30)
        self.assertEqual((proc.returncode, proc.stdout), (0, ""))

    def test_internal_error_is_surfaced_not_silent(self):
        # A sibling gate it reuses is missing: exit 1 with the internal-error line.
        t = self.transcript(400_000)
        hooks = os.path.join(self.td.name, "hooks")
        os.makedirs(hooks)
        with open(HOOK) as src, open(os.path.join(hooks, "context-budget-gate.py"), "w") as dst:
            dst.write(src.read())
        payload = {"hook_event_name": "PreToolUse", "transcript_path": t,
                   "tool_name": "Write", "tool_input": {"file_path": "/tmp/x"}}
        proc = subprocess.run([sys.executable, os.path.join(hooks, "context-budget-gate.py")],
                              input=json.dumps(payload), capture_output=True, text=True,
                              env=dict(os.environ, HOME=self.home), timeout=30)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("context-budget-gate: internal error", proc.stderr)
        self.assertEqual(proc.stdout, "")


if __name__ == "__main__":
    unittest.main()
