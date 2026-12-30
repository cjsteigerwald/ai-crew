"""context-budget-gate.py: warn past the model's trigger, block all but the handoff tools
at its ceiling.

Runs the hook as a subprocess with a hook payload on stdin, exactly as Claude Code does,
and reads its stdout. The context size comes from a fixture transcript's usage records.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hooks",
                    "context-budget-gate.py")
OPUS, HAIKU55, SONNET45 = ("claude-opus-5-5", "us.anthropic.claude-haiku-5-5",
                           "claude-sonnet-4-5-20250929")
T3 = "mcp__t3-code__"
# T3CODE_THREAD_ID shapes seen on 2026-12-03 (test-read-budget-gate.sh, the same values).
T3_THREAD = {"T3CODE_THREAD_ID": "mcp:launch:b4a913ba06e1"}
T3_CHILD = {"T3CODE_THREAD_ID": "thread:delegated-task:command%3Amcp%3Ax%3Adelegate-task%3Ay"}
COMPACT = {"type": "system", "subtype": "compact_boundary", "content": "Conversation compacted",
           "isSidechain": False, "compactMetadata": {"trigger": "manual", "preTokens": 400_000}}


ORIGIN = '[remote "origin"]\n\turl = https://example.invalid/r.git\n'
GIT_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
           "GIT_OBJECT_DIRECTORY", "GIT_CONFIG", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM",
           "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS")


def bare_repo(g):
    for d in ("objects", "refs"):
        os.makedirs(os.path.join(g, d), exist_ok=True)
    with open(os.path.join(g, "HEAD"), "w") as fh:
        fh.write("ref: refs/heads/main\n")
    return g


def git_repo(path, config=ORIGIN):
    """A minimal repo git accepts at `path` (.git/HEAD, objects/, refs/) with `config`."""
    g = bare_repo(os.path.join(path, ".git"))
    with open(os.path.join(g, "config"), "w") as fh:
        fh.write(config)
    return path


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
        # The default cwd: a dir that holds no config entry, unlike td.name (it holds home).
        self.work = os.path.join(self.td.name, "work")
        os.makedirs(self.work)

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
        # A fresh session per call unless the test names one: PostToolUse keeps a
        # per-session record of the message it last warned for.
        payload = {"hook_event_name": event, "transcript_path": transcript,
                   "session_id": "s-" + uuid.uuid4().hex, "cwd": self.work}
        if tool is not None:
            payload["tool_name"] = tool
            payload["tool_input"] = tool_input or {}
        payload.update(fields)
        env = dict(os.environ)
        for k in ("CLAUDE_CONTEXT_BUDGET_GATE", "CLAUDE_CONTEXT_BUDGET_WRITE_DIRS",
                  "CLAUDE_CONTEXT_BUDGET_SCRIPTS", "CREW_CONFIG_FILE", "T3CODE_THREAD_ID",
                  *GIT_ENV):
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
        text = self.assertWarned(self.run_hook("UserPromptSubmit", t, env_extra=T3_THREAD),
                                 "UserPromptSubmit")
        for want in ("250,000", "200,000", "Finish the current pass", "resume memory",
                     "t3_thread_launch"):
            self.assertIn(want, text)
        self.assertLess(len(text.split()), 60)
        self.assertIsNone(self.pre(t, "Bash", {"command": "rm -rf build"}))
        self.assertIsNone(self.pre(t, "Agent", {"prompt": "x"}))

    def test_warning_names_the_recovery_for_this_session_kind(self):
        t = self.transcript(250_000)
        warn = lambda env: self.assertWarned(
            self.run_hook("UserPromptSubmit", t, env_extra=env), "UserPromptSubmit")
        child = warn(T3_CHILD)
        self.assertIn("final reply to the parent and stop", child)
        self.assertNotIn("t3_thread_launch", child)
        terminal = warn({})
        self.assertIn("tell the user to start a new session", terminal)
        self.assertNotIn("t3_thread_launch", terminal)
        for text in (child, terminal):
            self.assertLess(len(text.split()), 60)

    def test_post_tool_use_warns_on_entering_band_and_each_step(self):
        post = lambda t: self.run_hook("PostToolUse", t, "Bash", {"command": "ls"})
        self.assertWarned(post(self.transcript(190_000, 205_000)), "PostToolUse")
        self.assertWarned(post(self.transcript(205_000)), "PostToolUse")
        self.assertWarned(post(self.transcript(248_000, 251_000)), "PostToolUse")
        self.assertIsNone(post(self.transcript(251_000, 259_000)))
        self.assertIsNone(post(self.transcript(305_000, 310_000)))

    def test_post_tool_use_warns_when_one_call_crosses_trigger_and_ceiling(self):
        post = lambda t: self.run_hook("PostToolUse", t, "Bash", {"command": "ls"})
        text = self.assertWarned(post(self.transcript(195_000, 305_000)), "PostToolUse")
        self.assertIn("300,000 ceiling", text)
        text = self.assertWarned(post(self.transcript(99_000, 101_000, model=HAIKU55)),
                                 "PostToolUse")
        self.assertIn("100,000 ceiling", text)
        # Already past the trigger and over the ceiling: PreToolUse carries the reason.
        self.assertIsNone(post(self.transcript(290_000, 305_000)))

    def test_post_tool_use_warns_once_per_assistant_message(self):
        # Parallel calls of one assistant message each fire PostToolUse.
        t = self.transcript(190_000, 205_000)
        post = lambda sid: self.run_hook("PostToolUse", t, "Bash", {"command": "ls"},
                                         session_id=sid)
        self.assertWarned(post("a"), "PostToolUse")
        self.assertIsNone(post("a"))
        self.assertIsNone(post("a"))
        self.assertWarned(post("b"), "PostToolUse")  # another session warns on its own
        # The next message that crosses a step warns again in the same session.
        t2 = self.transcript(190_000, 205_000, 212_000)
        self.assertWarned(self.run_hook("PostToolUse", t2, "Bash", {"command": "ls"},
                                        session_id="a"), "PostToolUse")

    def test_post_tool_use_warns_on_first_message_over_trigger_after_a_model_switch(self):
        # The previous message is judged against its own model's trigger.
        post = lambda t: self.run_hook("PostToolUse", t, "Bash", {"command": "ls"})
        for prev, cur in (((150_000, OPUS), (150_000, HAIKU55)),
                          ((150_000, OPUS), (150_000, SONNET45)),
                          ((90_000, HAIKU55), (205_000, OPUS)),
                          ((150_000, HAIKU55), (205_000, OPUS)),
                          ((120_000, SONNET45), (205_000, OPUS)),
                          ((140_000, SONNET45), (205_000, OPUS))):
            t = self.transcript(prev[0], model=prev[1],
                                extra=[usage_record(cur[0], cur[1], "msg_new")])
            self.assertWarned(post(t), "PostToolUse")

    def test_post_tool_use_warns_on_a_switch_to_a_lower_budget_past_its_trigger(self):
        post = lambda t: self.run_hook("PostToolUse", t, "Bash", {"command": "ls"})
        t = self.transcript(250_000, model=OPUS,
                            extra=[usage_record(250_000, HAIKU55, "msg_new")])
        self.assertIn("100,000 ceiling", self.assertWarned(post(t), "PostToolUse"))

    def test_post_tool_use_prunes_week_old_state_files(self):
        state = os.path.join(self.config, "state", "context-budget")
        os.makedirs(state)
        old, fresh = os.path.join(state, "old.json"), os.path.join(state, "fresh.json")
        for p in (old, fresh):
            with open(p, "w") as fh:
                fh.write('{"warned": "msg_x"}')
        week_ago = time.time() - 8 * 86400
        os.utime(old, (week_ago, week_ago))
        self.assertWarned(self.run_hook("PostToolUse", self.transcript(190_000, 205_000),
                                        "Bash", {"command": "ls"}, session_id="s1"),
                          "PostToolUse")
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(fresh))
        self.assertTrue(os.path.exists(os.path.join(state, "s1.json")))

    def test_ceiling_blocks_a_tool_outside_the_handoff_set(self):
        t = self.transcript(300_000)
        reason = self.assertDenied(self.pre(t, "Bash", {"command": "rm -rf build"}))
        for want in ("300,000", "ceiling", "t3_thread_launch", "resume memory",
                     "final reply to the parent and stop",
                     "tell the user to start a new session", "a terminal session",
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

    def test_deny_reason_leads_with_this_session_kind(self):
        t = self.transcript(300_000)
        for env, first in ((T3_THREAD, "t3_thread_launch"),
                           (T3_CHILD, "final reply to the parent"),
                           ({}, "tell the user to start a new session")):
            reason = self.assertDenied(self.pre(t, "Bash", {"command": "make"},
                                                env_extra=env))
            paths = reason.split("Hand off now", 1)[1]
            firsts = [paths.find(w) for w in ("t3_thread_launch", "final reply to the parent",
                                              "tell the user to start a new session")]
            self.assertEqual(paths.find(first), min(firsts), (env, reason))

    def test_usage_without_a_numeric_counter_is_skipped(self):
        for bad in ({}, {"input_tokens": None, "output_tokens": "9"}):
            rec = {"type": "assistant", "message": {"id": "msg_x", "model": OPUS,
                                                    "content": [], "usage": bad}}
            t = self.transcript(310_000, extra=[rec])
            self.assertDenied(self.pre(t, "Bash", {"command": "make"}))

    def test_compact_boundary_ends_the_scan(self):
        # Right after /compact no assistant record follows the boundary yet: the
        # pre-compaction count must not block. One after it is measured as usual.
        t = self.transcript(400_000, extra=[COMPACT])
        self.assertIsNone(self.pre(t, "Bash", {"command": "make"}))
        self.assertIsNone(self.run_hook("UserPromptSubmit", t))
        t = self.transcript(400_000, extra=[COMPACT, usage_record(310_000, OPUS, "after")])
        self.assertDenied(self.pre(t, "Bash", {"command": "make"}))
        # A sidechain boundary is not this session's compaction.
        side = dict(COMPACT, isSidechain=True)
        self.assertDenied(self.pre(self.transcript(400_000, extra=[side]), "Bash",
                                   {"command": "make"}))

    def test_huge_trailing_record_scans_in_linear_time(self):
        # A 32 MiB record after the usage record (one big tool result).
        t = self.transcript(310_000)
        with open(t, "a") as fh:
            fh.write(json.dumps({"type": "user", "message": {
                "role": "user", "content": "x" * (32 << 20)}}) + "\n")
        start = time.monotonic()
        self.assertDenied(self.pre(t, "Bash", {"command": "make"}))
        self.assertLess(time.monotonic() - start, 1.0)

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
        git_repo(self.work)  # git push needs a repo whose remote it can judge

    def allowed(self, tool, inp=None, **kw):
        self.assertIsNone(self.pre(self.t, tool, inp, **kw), (tool, inp))

    def denied(self, tool, inp=None, **kw):
        self.assertDenied(self.pre(self.t, tool, inp, **kw))

    def test_read_and_bookkeeping_tools(self):
        for tool in ("Read", "Grep", "Glob", "ToolSearch", "TodoWrite", "AskUserQuestion",
                     "Skill"):
            self.allowed(tool, {})

    def test_t3_thread_tools(self):
        # t3_thread_send/list/wait: a coordinator's resume protocol re-points its children.
        for name in ("t3_thread_launch", "t3_thread_update", "t3_thread_configure",
                     "t3_thread_organize", "t3_thread_read", "t3_thread_send",
                     "t3_thread_list", "t3_thread_wait", "send_to_user",
                     "task_status", "task_cancel"):
            self.allowed(T3 + name)
        self.denied(T3 + "t3_thread_launch_x")
        self.denied("mcp__other__t3_thread_launch")

    def test_memory_writes_under_any_claude_config_dir(self):
        os.makedirs(os.path.join(self.home, ".claude-personal"))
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

    def test_hidden_write_dirs_are_ignored(self):
        # A root that is, or lies in, or resolves into a `.` dir could open a config dir.
        notes = os.path.join(self.home, "notes")
        os.makedirs(notes)
        link = os.path.join(self.home, "link")
        os.symlink(self.config, link)
        for root, f in (("~/.claude", "settings.json"), (self.config, "settings.json"),
                        ("~/.claude/plugins", "plugins/installed_plugins.json"),
                        ("~/.config/notes", "../.config/notes/a.md"),
                        (link, "../link/settings.json")):
            env = {"CLAUDE_CONTEXT_BUDGET_WRITE_DIRS": root}
            self.denied("Write", {"file_path": os.path.normpath(os.path.join(
                self.config, f))}, env_extra=env)
        self.crew_config(handoffs_dir="~/.claude/handoffs")
        self.denied("Write", {"file_path": os.path.join(self.config, "handoffs", "h.md")})
        # A plain root and a memory dir still take handoff writes.
        env = {"CLAUDE_CONTEXT_BUDGET_WRITE_DIRS": "~/.claude" + os.pathsep + notes}
        self.allowed("Write", {"file_path": os.path.join(notes, "a.md")}, env_extra=env)
        self.allowed("Write", {"file_path": os.path.join(
            self.config, "projects", "-p", "memory", "m.md")}, env_extra=env)

    def test_symlink_below_a_root_cannot_leave_it(self):
        notes = os.path.join(self.home, "notes")
        os.makedirs(os.path.join(notes, "real"))
        os.symlink(self.config, os.path.join(notes, "cfg"))
        os.symlink(os.path.join(self.config, "settings.json"), os.path.join(notes, "s.json"))
        os.symlink(os.path.join(notes, "real"), os.path.join(notes, "inner"))
        os.symlink(self.config, os.path.join(self.home, "clink"))
        env = {"CLAUDE_CONTEXT_BUDGET_WRITE_DIRS": notes}
        for p in ("cfg/settings.json", "cfg/plugins/installed_plugins.json", "s.json"):
            self.denied("Write", {"file_path": os.path.join(notes, p)}, env_extra=env)
        self.allowed("Write", {"file_path": os.path.join(notes, "inner", "a.md")},
                     env_extra=env)
        # A root that holds a symlink into a `.` dir: the resolved path is checked.
        other = os.path.join(self.td.name, "other")
        os.makedirs(other)
        os.symlink(self.config, os.path.join(other, "clink"))
        env = {"CLAUDE_CONTEXT_BUDGET_WRITE_DIRS": other,
               "CLAUDE_CONFIG_DIR": os.path.join(self.td.name, "elsewhere")}
        self.denied("Write", {"file_path": os.path.join(other, "clink", "settings.json")},
                    env_extra=env)
        self.allowed("Write", {"file_path": os.path.join(other, "a.md")}, env_extra=env)
        # A root that holds a `.claude*` dir, such as $HOME, is ignored.
        env["CLAUDE_CONTEXT_BUDGET_WRITE_DIRS"] = "~"
        self.denied("Write", {"file_path": os.path.join(self.home, "a.md")}, env_extra=env)

    def test_config_dir_without_a_dot_is_never_a_write_root(self):
        cfg = os.path.join(self.td.name, "cfgplain")
        notes = os.path.join(cfg, "notes")
        os.makedirs(notes)
        memory = os.path.join(cfg, "projects", "-p", "memory")
        for root, p in ((cfg, "settings.json"), (notes, "notes/n.md"),
                        (self.td.name, "settings.json"), (self.td.name, "a.md")):
            env = {"CLAUDE_CONFIG_DIR": cfg, "CLAUDE_CONTEXT_BUDGET_WRITE_DIRS": root}
            self.denied("Write", {"file_path": os.path.join(cfg, p)}, env_extra=env)
            self.allowed("Write", {"file_path": os.path.join(memory, "m.md")}, env_extra=env)
        os.makedirs(memory)
        for cwd in (memory, os.path.join(cfg, "projects", "-p", "MEMORY")):
            self.denied("Bash", {"command": "git status"}, cwd=cwd,
                        env_extra={"CLAUDE_CONFIG_DIR": cfg})

    def test_symlinked_memory_dir_cannot_open_a_config_dir(self):
        # P88-P91: a memory dir that is, holds or lies in a config dir takes no write;
        # git there stays denied.
        cfg = os.path.join(self.td.name, "cfgplain")
        personal = os.path.join(self.home, ".claude-personal")
        for d in (os.path.join(self.config, "projects", "-a", "memory"),
                  os.path.join(self.config, "plugins"), os.path.join(cfg, "projects", "-r"),
                  os.path.join(personal, "projects", "-p"),
                  os.path.join(self.home, ".docker"), os.path.join(self.home, "vault", "mem")):
            os.makedirs(d)
        for name, target in (("-q", self.config), ("-l", os.path.join(self.config, "plugins")),
                             ("-h", self.home), ("-d", os.path.join(self.home, ".docker")),
                             ("-x", os.path.join(self.config, "projects", "-a")),
                             ("-v", os.path.join(self.home, "vault", "mem")),
                             ("-m", os.path.join(self.config, "projects", "-a", "memory"))):
            os.makedirs(os.path.join(self.config, "projects", name), exist_ok=True)
            os.symlink(target, os.path.join(self.config, "projects", name, "memory"))
        os.symlink(self.td.name, os.path.join(cfg, "projects", "-r", "memory"))
        os.symlink(personal, os.path.join(personal, "projects", "-p", "memory"))
        mem = os.path.join(self.config, "projects", "{}", "memory")
        for p in (mem.format("-q") + "/settings.json",
                  mem.format("-q") + "/plugins/installed_plugins.json",
                  mem.format("-l") + "/installed_plugins.json",
                  mem.format("-h") + "/notes.md",
                  mem.format("-d") + "/config.json",
                  mem.format("-x") + "/settings.json",
                  os.path.join(personal, "projects", "-p", "memory", "settings.json")):
            self.denied("Write", {"file_path": p})
        self.denied("Write", {"file_path": os.path.join(
            cfg, "projects", "-r", "memory", "cfgplain", "settings.json")},
            env_extra={"CLAUDE_CONFIG_DIR": cfg})
        self.denied("Bash", {"command": f"git -C {mem.format('-q')} status"})
        self.denied("Bash", {"command": "git status"}, cwd=mem.format("-q"))
        # A memory dir that resolves to another memory dir or a plain dir still takes them.
        self.allowed("Write", {"file_path": mem.format("-m") + "/resume.md"})
        self.allowed("Write", {"file_path": mem.format("-v") + "/resume.md"})

    def test_paths_the_os_cannot_take_are_denied(self):
        # P95, P96: a lone surrogate or a NUL is denied, not an internal error.
        memory = os.path.join(self.config, "projects", "-p", "memory")
        for p in (os.path.join(self.config, "settings\ud800.json"),
                  os.path.join(memory, "r\ud800.md"),
                  os.path.join(self.config, "settings.json\x00.md"),
                  os.path.join(memory, "r.md\x00"), 12, None, ["x.md"]):
            for tool in ("Write", "Edit"):
                self.denied(tool, {"file_path": p})
        for cwd in (self.td.name + "\ud800", self.td.name + "\x00"):
            self.denied("Bash", {"command": "git status"}, cwd=cwd)
        # A surrogate-escaped byte is a real path: it is judged like any other.
        self.allowed("Write", {"file_path": os.path.join(memory, "r\udcff.md")})

    def test_an_error_while_deciding_denies_the_call(self):
        out = self.pre(self.t, ["Write"], {"file_path": "/tmp/x.md"})
        self.assertIn("context-budget-gate: internal error, call denied: TypeError",
                      self.assertDenied(out))

    def test_case_variants_match_write_roots_and_memory_dirs(self):
        memory = os.path.join(self.config, "projects", "-p", "memory")
        sessions = os.path.join(self.home, "vault", "Sessions")
        os.makedirs(memory)
        os.makedirs(sessions)
        env = {"CLAUDE_CONTEXT_BUDGET_WRITE_DIRS": sessions}
        # Memory names match case-insensitively on any file system.
        for p in ("projects/-p/MEMORY", "PROJECTS/-p/Memory"):
            self.denied("Bash", {"command": f"git -C {self.config}/{p} status"})
        variant = os.path.join(self.home, "vault", "SESSIONS")
        if not os.path.exists(variant):
            return  # a case-sensitive file system: the variant is another dir
        self.denied("Bash", {"command": "git status"}, cwd=variant, env_extra=env)
        self.denied("Bash", {"command": f"git -C {variant} status"}, env_extra=env)
        self.denied("Bash", {"command": "git status"},
                    cwd=os.path.join(self.home, ".CLAUDE", "projects", "-p", "MEMORY"))
        self.allowed("Write", {"file_path": os.path.join(variant, "s.md")}, env_extra=env)
        self.denied("Write", {"file_path": os.path.join(variant, ".GIT", "x.md")},
                    env_extra=env)

    def test_bash_handoff_commands(self):
        for cmd in (":", "  :  ", "git status", "git diff --stat", "git log --oneline -3",
                    "git add -A", "git commit -m 'wip; handoff && more'", "git push -u origin topic",
                    "git -C /repo status", "git log --oneline --format=%h",
                    "git commit -m 'issue #12 fixed'", "git push origin topic",
                    "git push --set-upstream origin topic", "git diff --stat --cached"):
            self.allowed("Bash", {"command": cmd})
        for cmd in ("git status; rm -rf x", "git status && make", "git diff > out.txt",
                    "git log | tee f", "git statusx", "git checkout main", "git log $(rm x)",
                    "git log `rm x`", "git status\nrm x", "sqlite3 db 'delete from t'",
                    "cd /repo && git status", "rm -rf build", "git -C /repo reset --hard",
                    "git commit -m 'unterminated",
                    # a mid-word `#` is not a bash comment
                    "git status a#;touch /tmp/x", "git log a#|sh", "git status a#&&rm -rf ~/x",
                    # sqlite3 dot-commands run shell commands and write files
                    "sqlite3 -readonly db.sqlite 'select 1'",
                    "sqlite3 -readonly db '.shell touch /tmp/x'",
                    "sqlite3 -readonly -cmd '.system id' db"):
            self.denied("Bash", {"command": cmd})

    def test_bash_delete_predecessor_thread(self):
        # A handoff continuation must delete its predecessor first, even at the ceiling.
        for cmd in ("t3-delete-thread mcp:launch:0016fd", "/p/bin/t3-delete-thread mcp:7e70-a1",
                    "~/.claude/plugins/cache/x/bin/t3-delete-thread 'mcp:launch:ab%3A1'"):
            self.allowed("Bash", {"command": cmd})
        for cmd in ("t3-delete-thread mcp:a; rm -rf x", "t3-delete-thread mcp:a && make",
                    "t3-delete-thread mcp:a mcp:b", "t3-delete-thread --allow-unsettled mcp:a",
                    "t3-delete-thread", "t3-delete-thread '-rf'", "t3-delete-thread ../x",
                    "t3-delete-thread $(id)", "t3-delete-thread mcp:a > /tmp/o",
                    "t3-delete-threadx mcp:a", "t3 thread delete mcp:a"):
            self.denied("Bash", {"command": cmd})

    def test_bash_git_argument_escapes(self):
        for cmd in ("git diff --output /tmp/x", "git diff --output=/tmp/x",
                    "git log --outp=/tmp/x", "git log -p --output=x",
                    "git -c core.pager=sh status", "git -C /r -c alias.x=!sh status",
                    "git diff -c", "git log -cp",
                    "git push --exec=/tmp/x origin topic", "git push --upload-pack=x origin topic",
                    "git push --receive-pack=x origin topic", "git push --receive-p=x origin topic",
                    "git push -f origin topic", "git push -uf origin topic", "git push --force",
                    "git push --force-with-lease origin topic",
                    "git push --force-with-lease=b:abc origin topic", "git push --forc origin topic",
                    "git push origin +topic", "git status --config-env=core.pager=X"):
            self.denied("Bash", {"command": cmd})

    def test_bash_git_shell_expansion_is_denied(self):
        # bash and zsh expand these into --output=X or --force before git sees them.
        for cmd in ("git diff ${IFS}--output=X", "git diff $'--output=X'",
                    "git diff {--output=X,}", "git push {--force,} origin main",
                    "git diff ?-output=X", "git diff *", "git log [-]-output=X",
                    "git -C $HOME status", "git -C {/a,/b} status", "git diff ?-output",
                    "git log -m '{--output=X,}'", "git commit -a ${IFS}--output=X"):
            self.denied("Bash", {"command": cmd})
        for arg in ("-m --output=X", "--message=--output=X", "-m=--output=X"):
            self.denied("Bash", {"command": f"git commit {arg}"})
        for cmd in ("git commit -m 'fix: a message with spaces'",
                    "git commit -am 'fix: a message with spaces'",
                    "git commit --message 'fix: a message with spaces'",
                    "git commit --message='fix: a message with spaces'",
                    "git log --format=%h@%an -1",
                    "git -C ~/repo diff HEAD~1 -- a/b.py"):
            self.allowed("Bash", {"command": cmd})

    def test_bash_git_stash_is_denied_in_every_form(self):
        # stash rewrites work-tree files; ~/.claude/CLAUDE.md can be a symlink to one.
        self.allowed("Bash", {"command": "git status"})
        for cmd in ("git stash", "git stash -u", "git stash -m 'wip'", "git stash push",
                    "git stash push -m 'wip a'", "git stash save 'wip'", "git stash pop",
                    "git stash pop 1", "git stash apply", "git stash drop",
                    "git stash list", "git stash show -p", "git stash branch b",
                    "git stash clear", "git stash create", "git stash store abc",
                    "git -C /repo stash pop", "git -C ~/repo stash apply"):
            self.denied("Bash", {"command": cmd})

    def test_bash_git_push_that_deletes_or_overwrites_remote_refs(self):
        for cmd in ("git push --mirror origin", "git push --mir origin",
                    "git push --delete origin topic", "git push --del origin topic",
                    "git push -d origin topic", "git push -ud origin topic",
                    "git push --prune origin", "git push origin :main",
                    "git push origin :", "git push origin +main:main"):
            self.denied("Bash", {"command": cmd})
        for cmd in ("git push origin main:main", "git push --dry-run origin topic",
                    "git push -u origin topic"):
            self.allowed("Bash", {"command": cmd})

    def test_git_push_rejects_hex_sources_in_every_refspec(self):
        zeros = "0" * 40
        for args in (f"origin {zeros}:victim", f"origin HEAD:refs/heads/x {zeros}:victim",
                     f"--atomic origin {zeros}:refs/heads/victim", f"origin {'0' * 64}:victim",
                     "origin aBc123:x", "origin deadbeef", "origin b"):
            self.denied("Bash", {"command": f"git push {args}"})
        for args in ("origin HEAD", "origin HEAD:refs/heads/x", "-u origin feat/x",
                     "origin main", "origin main:x", "origin main:abc HEAD:refs/heads/y"):
            self.allowed("Bash", {"command": f"git push {args}"})
        git_repo(self.work, ORIGIN.replace("origin", "abc"))
        self.allowed("Bash", {"command": "git push abc HEAD"})

    def test_git_push_rejects_push_options_that_shift_the_destination(self):
        for opt in ("-o", "-qo", "-u -o", "--push-option", "--push-opt", "--pu"):
            cmd = f"git push {opt} origin {self.config}/repo HEAD:refs/heads/pwn"
            self.denied("Bash", {"command": cmd})
        for opt in ("--push-option=x", "--push-o=x", "-ox", "-qou"):
            self.denied("Bash", {"command": f"git push {opt} origin HEAD"})

    def test_bash_listed_scripts(self):
        hub = os.path.join(self.home, "vault", "scheduler", "hub_append.py")
        env = {"CLAUDE_CONTEXT_BUDGET_SCRIPTS": "/opt/x.py" + os.pathsep + hub}
        for cmd in (f"python3 -I {hub} --vault /v 'Hub.md' '- 2026-12-29 [[a|b]]'",
                    "python3 -I ~/vault/scheduler/hub_append.py --vault ~/v 'H.md' 'line'",
                    "python3 -I '/opt/x.py'"):
            self.allowed("Bash", {"command": cmd}, env_extra=env)
        env_tilde = {"CLAUDE_CONTEXT_BUDGET_SCRIPTS": "~/vault/scheduler/hub_append.py"}
        self.allowed("Bash", {"command": f"python3 -I {hub} a"}, env_extra=env_tilde)
        for cmd in (f"python3 {hub} a", f"python3 -I {hub}x a", f"python3 -I {hub} a; id",
                    f"python3 -I {hub} a > /tmp/o", f"python3 -I {hub} $(id)",
                    f"python3 -I {hub} a#;id", f"python3 -c 'import os' {hub}",
                    "python3 -I x.py", f"python -I {hub} a"):
            self.denied("Bash", {"command": cmd}, env_extra=env)
        self.denied("Bash", {"command": f"python3 -I {hub} a"})  # nothing listed

    def test_bash_raw_command_outside_the_shared_grammar_is_denied(self):
        # Each of these is read differently by bash/zsh and shlex, or expands in the shell.
        hub = os.path.join(self.home, "vault", "hub.py")
        env = {"CLAUDE_CONTEXT_BUDGET_SCRIPTS": hub}
        for arg in ("$'x\\' '; touch /tmp/X; ' $'\\' 'y'", '"$HOME"', "${IFS}x", "$(id)",
                    "`id`", '"double quoted"', "a\\ b", "a\\;id", "x # c", "x#c", "'a",
                    "a'", "x!y", "''", "'a''b'", "=python3", "~root/x", "~+/x", "~-",
                    "~'x'", "a=~/x", "a:~/x", "^zz", "HEAD^", "x^y",
                    "a==ls", "a=b:=ls", "x\ty", "'a\nb'", "'a\x00b'", "a\u00a0b",
                    "é", "*", "?", "[a]", "{a,b}", "x;", "x|y", "x&", "<x", ">x", "(x)"):
            self.denied("Bash", {"command": f"python3 -I {hub} {arg}"}, env_extra=env)
        for cmd in (f"python3 -I '{hub}/../hub.py' a", f"python3 -I {hub}/ a",
                    f"python3 -I '~{hub[len(self.home):]}' a"):
            self.denied("Bash", {"command": cmd}, env_extra=env)

    def test_bash_single_quoted_text_is_literal(self):
        hub = os.path.join(self.home, "vault", "hub.py")
        env = {"CLAUDE_CONTEXT_BUDGET_SCRIPTS": hub}
        for cmd in ("git commit -m 'fix(crew-gates): wip handoff; with semicolon'",
                    "git commit -m '$(rm -rf x)'",
                    "git commit -m 'a `id` b'", "git commit -m 'pick {a,b} *'",
                    "git commit --message='$HOME'",
                    "git -C ~/repo diff HEAD~1 -- a/b.py", "git -C ~/repo status",
                    "git log -1 'HEAD^'", "git diff 'HEAD^' HEAD~2", "git log 'a=b:=c' x=y",
                    f"python3 -I {hub} plain-arg 'quoted arg with spaces'",
                    f"python3 -I {hub} --vault ~/v 'H.md' '- 2026-12-29 — [[a|b]] $x'"):
            self.allowed("Bash", {"command": cmd}, env_extra=env)

    def test_bash_words_match_what_bash_and_zsh_pass(self):
        # The gate's words are the shell's words for every command it reads.
        gate = load_gate()
        hub = os.path.join(os.path.expanduser("~"), "vault", "hub.py")
        # bash and zsh -f with the glob options that turn plain characters into patterns.
        zsh_opts = ("extendedglob", "kshglob", "magicequalsubst", "globsubst", "braceccl",
                    "rcexpandparam", "globdots", "nullglob", "equals", "bareglobqual",
                    "histsubstpattern", "numericglobsort", "globassign", "shfileexpansion")
        shells = [["bash"], ["bash", "-O", "extglob", "-O", "failglob", "-O", "nocaseglob",
                             "-O", "dotglob"]]
        if shutil.which("zsh"):
            shells += [["zsh"], ["zsh", "-f"], ["zsh", "-f", "-o", "extendedglob"],
                       ["zsh", "-f"] + [w for o in zsh_opts for w in ("-o", o)]]
        # File names a glob could match, such as a planted option-named handoff file.
        for name in ("zz", "main", "HEAD", "a", "--force", "--receive-pack=touch X;:.md"):
            open(os.path.join(self.td.name, name), "w").close()
        for cmd in ("git commit -m 'fix(crew-gates): wip handoff; with semicolon'",
                    "git commit -m '$(id) `id` ${IFS} {a,b} * ? [x] ! # \\ \" ~'",
                    "git -C ~/repo diff HEAD~1 'HEAD^' -- a/b.py", "git -C ~ log --format=%h@%an",
                    "git push 'main^0' main~1 main~zz a~b~c origin", "git log 'a==b' x'=:='y",
                    "git commit --message='two  spaces'",
                    f"python3 -I {hub} plain-arg 'quoted arg with spaces' x'y z'w",
                    "  git   status  ", "git log a=b c:d e,f +g %h"):
            words = gate.shell_words(cmd)
            self.assertIsNotNone(words, cmd)
            for sh in shells:
                out = subprocess.run(sh + ["-c", "set -- " + cmd + "; printf '%s\\0' \"$@\""],
                                     capture_output=True, text=True, timeout=30,
                                     cwd=self.td.name,
                                     env=dict(os.environ, HOME=os.path.expanduser("~")))
                self.assertEqual(out.stdout.split("\0")[:-1], words, (sh, cmd, out.stderr))

    def test_ceiling_writes_are_handoff_shaped(self):
        memory = os.path.join(self.config, "projects", "-p", "memory")
        sessions = os.path.join(self.home, "vault", "Notes", "Sessions")
        env = {"CLAUDE_CONTEXT_BUDGET_WRITE_DIRS": sessions}
        for p in (os.path.join(memory, "resume.md"), os.path.join(memory, "state.json"),
                  os.path.join(self.handoffs, "slug.md"),
                  os.path.join(sessions, "2026-12-29 slug", "2026-12-29 slug.md")):
            for tool in ("Write", "Edit", "MultiEdit"):
                self.allowed(tool, {"file_path": p}, env_extra=env)
        for root in (memory, self.handoffs, sessions):
            for rel in ("HEAD", "config", "packed-refs", "commondir", "gitdir", "x.py",
                        "x.md.sh", "x.MD", ".git", ".gitattributes", ".mcp.json",
                        ".git/HEAD.md", ".git/x.json", ".GIT/x.md", ".claude/settings.json",
                        ".hidden/x.md", "notes/objects/.keep", "notes/refs/heads/main",
                        "notes/objects/x.md/.."):
                self.denied("Write", {"file_path": os.path.join(root, rel)}, env_extra=env)
        self.denied("Write", {"file_path": memory + ".md"}, env_extra=env)
        self.denied("Write", {"file_path": memory}, env_extra=env)

    def test_must1_planted_git_metadata_never_runs(self):
        # The probe chains: plant git metadata (core.fsmonitor runs a program) in a
        # memory dir, then run git there. Every step stops at the gate.
        memory = os.path.join(self.home, ".claude", "projects", "-p", "memory")
        sessions = os.path.join(self.home, "vault", "Sessions")
        env = {"CLAUDE_CONTEXT_BUDGET_WRITE_DIRS": sessions}
        for root in (memory, sessions, self.handoffs):
            for rel in (".git/HEAD", ".git/config", ".git/objects/.keep", ".git/refs/.keep",
                        "notes/HEAD", "notes/config", "notes/objects/.keep",
                        "notes/refs/.keep"):
                self.denied("Write", {"file_path": os.path.join(root, rel)}, env_extra=env)
            os.makedirs(os.path.join(root, "notes"))
            for cmd, cwd in ((f"git -C {root} status", self.td.name),
                             (f"git -C {root}/notes status", self.td.name),
                             (f"git -C {root}/notes/.. diff", self.td.name),
                             ("git status", root), ("git -C notes status", root),
                             ("git -C . log", os.path.join(root, "notes")),
                             ("git -C .. status", os.path.join(root, "notes")),
                             (f"git -C {self.td.name} status", root),
                             (f"git -C {self.td.name} push origin main", root),
                             (f"git -C {self.td.name} log", os.path.join(root, "notes"))):
                self.denied("Bash", {"command": cmd}, env_extra=env, cwd=cwd)
        self.denied("Bash", {"command": "git -C ~/.claude/projects/-p/memory status"})
        link = os.path.join(self.td.name, "link")
        os.symlink(memory, link)
        self.denied("Bash", {"command": f"git -C {link} status"})
        self.denied("Bash", {"command": "git status"}, cwd=link)
        # zsh EXTENDED_GLOB: `^zz` would expand to a planted `--receive-pack=<cmd>;:.md`.
        planted = os.path.join(sessions, "--receive-pack=touch PWNED;:.md")
        self.allowed("Write", {"file_path": planted}, env_extra=env)
        for cmd, cwd in ((f"git -C {self.td.name} push ^zz origin main", sessions),
                         (f"git -C {self.td.name} push x^zz origin main", self.td.name),
                         (f"git -C {self.td.name} push {sessions}/^zz origin main",
                          self.td.name)):
            self.denied("Bash", {"command": cmd}, env_extra=env, cwd=cwd)
        # Outside every write root and config entry git still runs.
        for cmd, cwd in (("git status", self.work), (f"git -C {self.work} log", self.work)):
            self.allowed("Bash", {"command": cmd}, env_extra=env, cwd=cwd)
        self.denied("Bash", {"command": f"git -C {os.path.dirname(memory)} status"})

    def test_hard_link_to_a_config_file_is_never_written(self):
        # P126-P128: a hard link in a memory dir or write root is the config file itself.
        memory = os.path.join(self.config, "projects", "-p", "memory")
        sessions = os.path.join(self.home, "vault", "Sessions")
        env = {"CLAUDE_CONTEXT_BUDGET_WRITE_DIRS": sessions}
        for d in (memory, sessions, self.handoffs):
            os.makedirs(d)
        settings = os.path.join(self.config, "settings.json")
        claude_json = os.path.join(self.home, ".claude.json")
        for p in (settings, claude_json):
            with open(p, "w") as fh:
                fh.write("{}")
        for src, link in ((settings, os.path.join(memory, "hl.json")),
                          (claude_json, os.path.join(sessions, "hl.json")),
                          (settings, os.path.join(self.handoffs, "hl.json"))):
            os.link(src, link)
            for tool in ("Write", "Edit", "MultiEdit"):
                self.denied(tool, {"file_path": link}, env_extra=env)
        # A plain file there, existing or new, still takes the write.
        with open(os.path.join(memory, "resume.md"), "w") as fh:
            fh.write("x")
        for p in (os.path.join(memory, "resume.md"), os.path.join(sessions, "new.md")):
            self.allowed("Write", {"file_path": p}, env_extra=env)

    def test_dotdot_after_a_symlink_is_denied(self):
        # P129-P131: the OS applies `..` after the symlink before it, so
        # WR/projlink/../settings.json is ~/.claude/settings.json, not WR/settings.json.
        memory = os.path.join(self.config, "projects", "-p", "memory")
        sessions = os.path.join(self.home, "vault", "Sessions")
        env = {"CLAUDE_CONTEXT_BUDGET_WRITE_DIRS": sessions}
        for d in (memory, sessions, os.path.join(sessions, "sub")):
            os.makedirs(d, exist_ok=True)
        projects = os.path.join(self.config, "projects")
        os.symlink(projects, os.path.join(sessions, "projlink"))
        os.symlink(projects, os.path.join(memory, "plink"))
        for p in (os.path.join(sessions, "projlink", "..", "settings.json"),
                  os.path.join(memory, "plink", "..", "settings.json"),
                  os.path.join(sessions, "projlink", "-p", "memory", "..", "..", "..",
                               "settings.json"),
                  os.path.join(sessions, "sub", "..", "a.md")):
            self.denied("Write", {"file_path": p}, env_extra=env)
        self.allowed("Write", {"file_path": os.path.join(sessions, "sub", "a.md")},
                     env_extra=env)

    def test_memory_write_never_creates_a_claude_entry(self):
        # P136: memory under a profile that does not exist yet would create ~/.claude-new.
        for name in (".claude-new", ".Claude-Late"):
            self.denied("Write", {"file_path": os.path.join(
                self.home, name, "projects", "p", "memory", "x.md")})
        self.denied("Write", {"file_path": os.path.join(
            self.td.name, "nocfg", "projects", "p", "memory", "x.md")},
            env_extra={"CLAUDE_CONFIG_DIR": os.path.join(self.td.name, "nocfg")})

    def test_git_never_runs_where_it_reaches_config(self):
        # P200-P206, M1: git in, or in a repo that holds or points into, a config entry.
        personal = os.path.join(self.home, ".claude-personal")
        mkt = os.path.join(self.config, "plugins", "marketplaces", "mkt")
        for d in (os.path.join(self.config, ".git"), os.path.join(mkt, ".git"),
                  os.path.join(personal, ".git"), os.path.join(self.home, "notes")):
            os.makedirs(d)
        for cmd, cwd in (("git -C ~/.claude add settings.json", self.work),
                         (f"git -C {self.config} add -A", self.work),
                         ("git add -A", self.config),
                         (f"git -C {self.config} diff", self.work),
                         (f"git -C {self.config} commit -am x", self.work),
                         (f"git -C {mkt} add -A", self.work),
                         ("git commit --allow-empty -m x", personal),
                         ("git -C ~ status", self.work)):
            self.denied("Bash", {"command": cmd}, cwd=cwd)
        # A repo whose work tree holds a config entry ($HOME as a dotfiles repo).
        os.makedirs(os.path.join(self.home, ".git"))
        self.denied("Bash", {"command": "git add -A"}, cwd=os.path.join(self.home, "notes"))
        # A repo outside config whose git metadata leads into config or cannot be judged.
        cases = {"gitfile": ("file", f"gitdir: {self.config}/x.git\n"),
                 "worktree": ("config", f"[core]\n\tworktree = {self.config}\n"),
                 "include": ("config", "[include]\n\tpath = /x/y\n"),
                 "fifo": ("commondir", None)}
        for name, (meta, text) in cases.items():
            repo = os.path.join(self.work, name)
            if meta == "file":
                os.makedirs(repo)
                with open(os.path.join(repo, ".git"), "w") as fh:
                    fh.write(text)
            else:
                git_repo(repo, "")  # a valid repo, so only `meta` can deny
                p = os.path.join(repo, ".git", meta)
                if text is None:
                    os.mkfifo(p)
                else:
                    with open(p, "w") as fh:
                        fh.write(text)
            self.denied("Bash", {"command": "git add -A"}, cwd=repo)
        # A plain repo outside config still runs git.
        repo = git_repo(os.path.join(self.work, "plain"), "[core]\n\tbare = false\n" + ORIGIN)
        for cmd in ("git add -A", "git commit -m 'handoff'", "git push origin topic"):
            self.allowed("Bash", {"command": cmd}, cwd=repo)
        self.allowed("Bash", {"command": f"git -C {repo} status"},
                     cwd=os.path.join(self.home, "notes"))

    def test_one_line_core_worktree_is_denied(self):
        # NIT-1 (P238-P241): a section header and its key on one line move the work tree.
        for name, line in (("spaced", f"[core] worktree = {self.config}"),
                           ("tight", f"[core]worktree={self.config}"),
                           ("upper", f"[Core]\tWorkTree={self.config}"),
                           ("include", "[remote \"x\"] url = y [include] path = /z")):
            repo = git_repo(os.path.join(self.work, name), line + "\n")
            for cmd in ("git status --short", "git add -A", "git commit -qam x"):
                self.denied("Bash", {"command": cmd}, cwd=repo)

    def test_git_environment_is_denied(self):
        # P259/P260: a GIT_* variable the hook inherits moves git where the cwd does not
        # show; inline assignments never pass the word grammar.
        for var in GIT_ENV:
            self.denied("Bash", {"command": "git status"},
                        env_extra={var: os.path.join(self.config, ".git")})
        for cmd in (f"GIT_DIR={self.config}/.git git status",
                    f"env GIT_DIR={self.config}/.git git status",
                    f"GIT_WORK_TREE={self.config} git add -A"):
            self.denied("Bash", {"command": cmd})
        self.allowed("Bash", {"command": "git status"})

    def test_invalid_git_dir_is_never_walked_past(self):
        # P292-P293: git skips a .git that is no git dir and walks up to $HOME's repo,
        # whose work tree holds ~/.claude.
        git_repo(self.home)
        notes = os.path.join(self.home, "notes")
        cases = {"empty-dir": None, "empty-file": "", "not-gitdir": "worktree: /x\n",
                 "bad-head": "HEAD"}
        for name, text in cases.items():
            d = os.path.join(notes, name)
            if text is None:
                os.makedirs(os.path.join(d, ".git"))
            elif text == "HEAD":
                git_repo(d)
                with open(os.path.join(d, ".git", "HEAD"), "w") as fh:
                    fh.write("garbage\n")
            else:
                os.makedirs(d)
                with open(os.path.join(d, ".git"), "w") as fh:
                    fh.write(text)
            for cmd in ("git status --short", "git add :/.claude"):
                self.denied("Bash", {"command": cmd}, cwd=d)

    def test_git_push_goes_only_to_a_named_remote_outside_config(self):
        # SHOULD-1 (P284-P290): the repository argument, and every push URL the repo
        # config can send to, must not lead into a config entry or a write root.
        mkt = git_repo(os.path.join(self.config, "plugins", "marketplaces", "mkt"), "")
        memory = git_repo(os.path.join(self.config, "projects", "-p", "memory"), "")
        os.symlink(self.config, os.path.join(self.home, "clink"))
        os.symlink(mkt, os.path.join(self.work, "mk"))
        for dest in (mkt, "~/.claude/plugins/marketplaces/mkt", f"file://{mkt}",
                     f"{self.home}/clink/plugins/marketplaces/mkt", self.config, memory,
                     "mk", "./mk", "ext::sh", "o/x"):
            self.denied("Bash", {"command": f"git push {dest} main:refs/heads/x"})
        for cmd in (f"git push --repo={mkt}", f"git push --repo {mkt} main",
                    "git push --rep=x", "git push --recurse-submodules=on-demand origin main",
                    "git push --recurse-sub=only origin main", "git push -- origin main",
                    f"git push --receive-pack={mkt} origin main", "git push -o x origin main"):
            self.denied("Bash", {"command": cmd})
        encoded = mkt.replace("/.claude/", "/%2e%63laude/")
        planted = (f'[remote "origin"]\n\turl = {mkt}\n',
                   f'[remote "origin"]\n\turl = file://{encoded}\n',
                   f'[remote "origin"]\n\turl = file://localhost{mkt}\n',
                   '[remote "origin"]\n\turl = ~/.claude/plugins/marketplaces/mkt\n',
                   ORIGIN + f"\tpushurl = {mkt}\n",
                   ORIGIN + "\turl = ../mk\n",
                   ORIGIN + f'\turl = "{mkt}"\n',
                   f'[remote.origin]\n\turl = {mkt}\n',
                   f'\ufeff[remote "origin"]\n\turl = {mkt}\n',
                   ORIGIN + f'[url "{mkt}"]\n\tpushInsteadOf = https://example.invalid/\n',
                   ORIGIN + f'[branch "main"]\n\tremote = {mkt}\n',
                   ORIGIN + f"[remote]\n\tpushDefault = {mkt}\n",
                   ORIGIN + '[branch "main"]\n\tpushRemote = mk\n',
                   ORIGIN + "[submodule]\n\trecurse = true\n",
                   ORIGIN + "[push]\n\trecurseSubmodules = on-demand\n")
        for i, config in enumerate(planted):
            repo = git_repo(os.path.join(self.work, f"r{i}"), config)
            self.denied("Bash", {"command": "git push"}, cwd=repo)
            if "pushDefault" not in config and "branch" not in config:
                self.denied("Bash", {"command": "git push origin main"}, cwd=repo)
        # A normal remote, and a local bare repo outside config, stay allowed.
        bare = bare_repo(os.path.join(self.td.name, "remote.git"))
        for config in (ORIGIN, f'[remote "origin"]\n\turl = {bare}\n',
                       ORIGIN + '[branch "main"]\n\tremote = origin\n\tmerge = refs/heads/main\n'
                       '[branch "dev"]\n\tremote = .\n'):
            repo = git_repo(os.path.join(self.work, "ok"), config)
            for cmd in ("git push", "git push origin main", "git push -u origin topic",
                        "git push --no-recurse-submodules origin main:main"):
                self.allowed("Bash", {"command": cmd}, cwd=repo)

    def test_git_push_rejects_extra_text_after_config_headers(self):
        mkt = os.path.join(self.config, "plugins", "marketplaces", "m")
        push = f"pushurl = {mkt}"
        for text in (f'[remote "decoy"][remote "origin"]\n\t{push}',
                     f'[remote "decoy"] [remote "origin"]\n\t{push}',
                     f'[remote "decoy"]\t[remote "origin"] {push}',
                     f'[user][url "{mkt}"]\n\tinsteadOf = https://example.invalid/',
                     f'[user][remote.origin]\n\t{push}',
                     '[user] name = a', '[user] # note', '[user];note'):
            with self.subTest(text=text):
                git_repo(self.work, ORIGIN + text + "\n")
                self.denied("Bash", {"command": "git push origin HEAD:refs/heads/x"})
        git_repo(self.work)
        with open(os.path.join(self.work, ".git", "config.worktree"), "w") as fh:
            fh.write(f'[user][remote "origin"]\n\tpushurl = {mkt}\n')
        self.denied("Bash", {"command": "git push origin HEAD:refs/heads/x"})

    def test_git_push_rejects_unsupported_config_even_in_unrelated_sections(self):
        for line in ("pushurl = x\0:y", "url = x\0:y", "# note\0", "[user\0]",
                     "[user]\nname = A B", '[user]\nname = "A"', "name = A\tB",
                     "name = A # note", "name = A;note", "name = [A]", "name = A\x1f",
                     "name = A\u00a0", ' [branch "a\\\\b"]', "\ufeff[user]", "1key = x"):
            with self.subTest(line=line):
                git_repo(self.work, ORIGIN + line + "\n")
                self.denied("Bash", {"command": "git push origin HEAD:refs/heads/x"})

    def test_git_push_allows_clone_config(self):
        bare = bare_repo(os.path.join(self.td.name, "remote.git"))
        for url in (bare, "https://github.com/owner/repo.git", "git@github.com:owner/repo.git"):
            with self.subTest(url=url):
                git_repo(self.work, "[core]\n\trepositoryformatversion = 0\n\tfilemode = true\n"
                         "\tbare = false\n\tlogallrefupdates = true\n\tignorecase = true\n"
                         "\tprecomposeunicode = true\n\tsymlinks = false\n"
                         f'[remote "origin"]\n\turl = {url}\n'
                         "\tfetch = +refs/heads/*:refs/remotes/origin/*\n"
                         '[branch "main"]\n\tremote = origin\n\tmerge = refs/heads/main\n')
                self.allowed("Bash", {"command": "git push"})
                self.allowed("Bash", {"command": "git push origin HEAD:refs/heads/x"})

    def test_git_push_allows_identity_and_branch_metadata(self):
        git_repo(self.work, ORIGIN + "\tgh-resolved = base\n"
                 "[user]\n\tname = A\n\temail = a@example.invalid\n"
                 '[Branch "feat/x"]\n\tRebase = true\n\tvscode-merge-base = origin/main\n'
                 "\tgh-merge-base = main\n\tt3-merge-base = abc\n\tt3-merge-base-ref = main\n")
        self.allowed("Bash", {"command": "git push origin main"})

    def test_git_push_preserves_quoted_remote_case_and_folds_dotted_names(self):
        for header, name, other in (('[Remote "Origin"]', "Origin", "origin"),
                                    ("[Remote.Origin]", "origin", "Origin")):
            with self.subTest(header=header):
                git_repo(self.work, header + "\n\tURL = https://example.invalid/r.git\n")
                self.allowed("Bash", {"command": f"git push {name} main"})
                self.denied("Bash", {"command": f"git push {other} main"})

    def test_git_push_rejects_unlisted_config_keys_even_with_safe_values(self):
        for entry in ('[url "https://example.invalid/"]\ninsteadOf = example:',
                      '[URL "x"]\nPushInsteadOf = example:',
                      '[remote "origin"]\npush = main:main', '[remote.o]\npush = main',
                      '[remote "origin"]\nmirror = true', '[Remote "o"]\nMirror',
                      '[remote "origin"]\npushurl = https://example.invalid/r.git',
                      '[remote "origin"]\nreceivepack = git-receive-pack',
                      '[remote "origin"]\nuploadpack = git-upload-pack',
                      '[remote "origin"]\nvcs = git', '[remote "origin"]\nproxy = none',
                      '[remote]\npushDefault = origin', '[branch "main"]\npushRemote = origin',
                      '[core]\nhooksPath = hooks', '[Core]\nSSHCommand = ssh',
                      '[core]\ngitProxy = none', '[core]\nfsmonitor = false',
                      '[core]\naskPass = ask', '[core]\nworktree = .',
                      '[include]\npath = extra', '[includeIf "gitdir:x"]\npath = extra',
                      '[extensions]\nworktreeConfig = true', '[push]\ndefault = simple',
                      '[submodule]\nrecurse = false', '[credential]\nhelper = store',
                      '[http]\nsslVerify = true', '[protocol "file"]\nallow = never',
                      '[core]\nunknown = true', '[unknown]\nurl = origin'):
            with self.subTest(entry=entry):
                git_repo(self.work, ORIGIN + entry + "\n")
                self.denied("Bash", {"command": "git push"})
                self.denied("Bash", {"command": "git push origin main"})

    def test_git_push_rejects_metadata_symlinks_into_config(self):
        for name in ("config", "config.worktree", "HEAD", "packed-refs", "refs",
                     "refs/remotes", "refs/remotes/origin", "logs", "logs/refs",
                     "logs/refs/remotes/origin", "logs/refs/remotes/origin/main"):
            with self.subTest(name=name):
                repo = git_repo(os.path.join(self.work, name.replace("/", "-")))
                path = os.path.join(repo, ".git", name)
                target = os.path.join(self.config, name.replace("/", "-"))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                if os.path.exists(path):
                    os.rename(path, target)
                elif name in ("config.worktree", "packed-refs") or name.endswith("/main"):
                    open(target, "w").close()
                else:
                    os.mkdir(target)
                os.symlink(target, path)
                for cmd in ("git push origin main", "git push -u origin main"):
                    self.denied("Bash", {"command": cmd}, cwd=repo)

    def test_git_push_allows_local_clone_and_linked_worktree(self):
        env = {"HOME": self.home, "PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1"}

        def git(*args):
            proc = subprocess.run(
                ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                cwd=self.td.name, env=env, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, (args, proc.stderr))

        git("init", "-b", "main", "source")
        git("-C", "source", "commit", "--allow-empty", "-m", "initial")
        git("clone", "source", "clone")
        clone = os.path.join(self.td.name, "clone")
        objects = os.path.join(clone, ".git", "objects")
        self.assertTrue(any(os.stat(os.path.join(root, name)).st_nlink > 1
                            for root, _, files in os.walk(objects) for name in files))
        for cmd in ("git push origin main:topic", "git push -u origin main:topic"):
            self.allowed("Bash", {"command": cmd}, cwd=clone)
        linked = os.path.join(self.td.name, "linked")
        git("-C", clone, "worktree", "add", "-b", "topic", linked)
        self.allowed("Bash", {"command": "git push origin topic"}, cwd=linked)

    def test_git_push_rejects_hard_linked_metadata(self):
        dest = git_repo(os.path.join(self.td.name, "dest"))
        git_repo(self.work, f'[remote "origin"]\n\turl = {dest}\n')
        cmd = {"command": "git push -u origin main:topic"}
        self.allowed("Bash", cmd)
        target = os.path.join(self.config, "shared")
        for repo, name in ((self.work, "logs/refs/remotes/origin/topic"),
                           (dest, "logs/refs/heads/topic"), (self.work, "config"),
                           (self.work, "refs/heads/main")):
            path = os.path.join(repo, ".git", name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "a").close()
            os.link(path, target)
            with self.subTest(repo=repo, name=name):
                self.denied("Bash", cmd)
            os.unlink(target)

    def test_git_push_checks_source_and_local_remote_objects(self):
        bare = bare_repo(os.path.join(self.td.name, "remote.git"))
        git_repo(self.work, f'[remote "origin"]\n\turl = {bare}\n')
        cmd = {"command": "git push origin main"}
        self.allowed("Bash", cmd)
        for gitdir in (os.path.join(self.work, ".git"), bare):
            for name in ("ab", "pack", "info"):
                path = os.path.join(gitdir, "objects", name)
                os.symlink(self.config, path)
                with self.subTest(gitdir=gitdir, name=name):
                    self.denied("Bash", cmd)
                os.unlink(path)
        objects = os.path.join(bare, "objects")
        pack = os.path.join(objects, "pack")
        os.mkdir(pack)
        shared = os.path.join(self.td.name, "shared.pack")
        open(shared, "w").close()
        os.link(shared, os.path.join(pack, "test.pack"))
        self.allowed("Bash", cmd)
        # The same directory reached via refs still needs the hard-link check.
        heads = os.path.join(bare, "refs", "heads")
        os.symlink(pack, heads)
        self.denied("Bash", cmd)
        os.unlink(heads)
        os.mkdir(os.path.join(objects, "info"))
        for name in ("alternates", "http-alternates"):
            path = os.path.join(objects, "info", name)
            open(path, "w").close()
            with self.subTest(name=name):
                self.denied("Bash", cmd)
            os.unlink(path)

    def test_git_push_checks_links_in_local_remote(self):
        bare = bare_repo(os.path.join(self.td.name, "remote.git"))
        git_repo(self.work, f'[remote "origin"]\n\turl = {bare}\n')
        cmd = {"command": "git push origin main"}
        heads = os.path.join(bare, "refs", "heads")
        os.mkdir(os.path.join(bare, "branches-dir"))
        os.symlink("../branches-dir", heads)
        self.allowed("Bash", cmd)
        os.symlink(self.config, os.path.join(heads, "topic"))
        self.denied("Bash", cmd)

    def test_git_push_checks_linked_worktree_and_common_metadata(self):
        common = os.path.join(self.work, ".git")
        pack = os.path.join(common, "objects", "pack")
        os.makedirs(pack)
        for ext in ("pack", "idx", "rev"):
            open(os.path.join(pack, f"pack-{'a' * 40}.{ext}"), "w").close()
        gitdir = os.path.join(common, "worktrees", "linked")
        linked = os.path.join(self.td.name, "linked")
        os.makedirs(gitdir)
        os.mkdir(linked)
        with open(os.path.join(linked, ".git"), "w") as fh:
            fh.write(f"gitdir: {gitdir}\n")
        with open(os.path.join(gitdir, "HEAD"), "w") as fh:
            fh.write("ref: refs/heads/topic\n")
        with open(os.path.join(gitdir, "commondir"), "w") as fh:
            fh.write("../..\n")
        for cmd in ("git push origin main", "git push -u origin main"):
            self.allowed("Bash", {"command": cmd}, cwd=self.work)
            self.allowed("Bash", {"command": cmd}, cwd=linked)
        for root, name in ((gitdir, "commondir"), (common, "config")):
            path = os.path.join(root, name)
            target = os.path.join(self.config, name)
            os.rename(path, target)
            os.symlink(target, path)
            self.denied("Bash", {"command": "git push -u origin main"}, cwd=linked)
            os.unlink(path)
            os.rename(target, path)

    def test_git_push_checks_keys_in_common_and_linked_worktree_configs(self):
        cmd = {"command": "git push origin main"}
        for location in ("common", "linked"):
            for name in ("config", "config.worktree"):
                with self.subTest(location=location, name=name):
                    root = os.path.join(self.work, location + "-" + name)
                    common = git_repo(os.path.join(root, "common"))
                    linked = git_repo(os.path.join(root, "linked"), "")
                    with open(os.path.join(linked, ".git", "commondir"), "w") as fh:
                        fh.write(os.path.join(common, ".git") + "\n")
                    self.allowed("Bash", cmd, cwd=linked)
                    with open(os.path.join(root, location, ".git", name), "a") as fh:
                        fh.write('[Remote "origin"]\nMirror\n')
                    self.denied("Bash", cmd, cwd=linked)
                    self.allowed("Bash", {"command": "git status"}, cwd=linked)

    def test_git_push_allows_simple_config_lines(self):
        git_repo(self.work, "\ufeff \t# note\n\t; another note\n \t\n [remote.ORIGIN] \t\n"
                 "\turl\t= git@github.com:owner/repo.git \t\n[core]\n\tfilemode\n"
                 "[user]\n\tname = \t\n\temail = @%+=:,./~^*_-\n")
        self.allowed("Bash", {"command": "git push origin main"})

    def test_git_push_rejects_non_git_line_breaks_in_config(self):
        # P478-P483: git keeps the decoy header in the comment, so pushurl belongs to origin.
        mkt = os.path.join(self.config, "plugins", "marketplaces", "m")
        for sep in ("\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"):
            with self.subTest(sep=sep):
                config = ORIGIN + f'# note{sep}[remote "decoy"]\n\tpushurl = {mkt}\n'
                repo = git_repo(os.path.join(self.work, "comment"), config)
                self.denied("Bash", {"command": "git push origin HEAD:refs/heads/pwncm"}, cwd=repo)

    def test_git_push_allows_crlf_config(self):
        repo = git_repo(os.path.join(self.work, "crlf"), ORIGIN.replace("\n", "\r\n"))
        self.allowed("Bash", {"command": "git push origin main"}, cwd=repo)

    def test_git_push_rejects_continued_config_lines(self):
        # Backslashes are forbidden in values. Comments still get the continuation check.
        for name, prefix, count, check in (("config", "foo = a", 1, self.denied),
                                           ("config.worktree", "foo = a", 3, self.denied),
                                           ("config", "foo = a", 2, self.denied),
                                           ("config", "# note", 1, self.denied),
                                           ("config", "# note", 2, self.allowed)):
            repo = git_repo(os.path.join(self.work, f"continued{count}"))
            with open(os.path.join(repo, ".git", name), "w") as fh:
                fh.write(ORIGIN + prefix + "\\" * count + "\n")
                fh.write(f'[remote "other"]\n\turl = {self.config}/repo\n')
            check("Bash", {"command": "git push origin HEAD:refs/heads/x"}, cwd=repo)
            self.allowed("Bash", {"command": "git status"}, cwd=repo)

    def test_git_push_rejects_legacy_remote_files(self):
        for name in ("remotes", "branches"):
            repo = git_repo(os.path.join(self.work, name), "")
            legacy = os.path.join(repo, ".git", name)
            os.makedirs(legacy)
            self.allowed("Bash", {"command": "git push"}, cwd=repo)
            with open(os.path.join(legacy, "origin"), "w") as fh:
                fh.write(("URL: " if name == "remotes" else "") + self.config + "/repo\n")
            self.denied("Bash", {"command": "git push"}, cwd=repo)
            self.allowed("Bash", {"command": "git status"}, cwd=repo)
            git_repo(repo)
            self.denied("Bash", {"command": "git push origin HEAD"}, cwd=repo)
            linked = git_repo(os.path.join(self.work, name + "-linked"), "")
            with open(os.path.join(linked, ".git", "commondir"), "w") as fh:
                fh.write(os.path.join(repo, ".git") + "\n")
            self.denied("Bash", {"command": "git push origin HEAD"}, cwd=linked)

    def test_deep_json_never_switches_the_gate_off(self):
        # P170-P173, M2: a model-shaped value nested past the json recursion limit, in the
        # newest transcript record or in the hook payload, still leaves the gate on.
        deep = "[" * 100_000 + "]" * 100_000
        rec = json.dumps(usage_record(400_000, OPUS, "msg_deep"))
        rec = rec.replace('"content": []', '"content": [{"type": "tool_use", "input": '
                          '{"v": ' + deep + '}}]')
        self.assertIn(deep, rec)
        # The deep record is the only one past the ceiling: it is read, not skipped.
        t = self.transcript(250_000, name="deep.jsonl")
        with open(t, "a") as fh:
            fh.write(rec + "\n")
        self.assertDenied(self.pre(t, "Bash", {"command": "touch x"}))
        self.assertDenied(self.pre(t, "Write", {"file_path": os.path.join(
            self.config, "settings.json")}))
        # A deep tool_input in the payload: the call is judged with no input.
        payload = json.dumps({"hook_event_name": "PreToolUse", "transcript_path": self.t,
                              "session_id": "s-deep", "cwd": self.work,
                              "tool_name": "Bash", "tool_input": {"command": "git status"}})
        payload = payload[:-2] + ', "z": ' + deep + "}}"
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("CLAUDE_CONTEXT_BUDGET") and k != "T3CODE_THREAD_ID"}
        env.update(HOME=self.home, CLAUDE_CONFIG_DIR=self.config)
        # Python 3.14's C decoder can parse all 100,000 levels on a large stack,
        # leaving "git status" intact and correctly allowed. Use the stdlib Python
        # decoder here so the payload hits the recursion limit on every runner.
        runner = ('import runpy, sys\n'
                  'sys.modules["_json"] = None\n'
                  'runpy.run_path(sys.argv[1], run_name="__main__")')
        proc = subprocess.run([sys.executable, "-S", "-c", runner, HOOK], input=payload,
                              capture_output=True, text=True, timeout=60, env=env)
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))
        self.assertTrue(proc.stdout.strip(), "expected a denial for unreadable tool_input")
        self.assertDenied(json.loads(proc.stdout)["hookSpecificOutput"])


def load_gate():
    spec = importlib.util.spec_from_file_location("context_budget_gate", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestExemptions(Base):
    def test_subagent_is_never_measured_by_the_parents_count(self):
        t = self.transcript(400_000)
        self.assertIsNone(self.pre(t, "Bash", {"command": "make"}, agent_id="a1",
                                   agent_type="claude-crew:claude-scout"))
        self.assertIsNone(self.run_hook("PostToolUse", t, "Bash", {"command": "make"},
                                        agent_id="a1"))
        sub = self.transcript(400_000, name="p/s/subagents/agent-a1.jsonl")
        self.assertIsNone(self.pre(sub, "Bash", {"command": "make"}))
        # `subagents` higher up the path is not a subagent transcript.
        main = self.transcript(400_000, name="subagents/projects/p/s.jsonl")
        self.assertDenied(self.pre(main, "Bash", {"command": "make"}))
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
        # At the ceiling, a sibling gate it reuses is missing: the Write is denied and the
        # reason names the internal error.
        t = self.transcript(400_000)
        hooks = os.path.join(self.td.name, "hooks")
        os.makedirs(hooks)
        with open(HOOK) as src, open(os.path.join(hooks, "context-budget-gate.py"), "w") as dst:
            dst.write(src.read())
        payload = {"hook_event_name": "PreToolUse", "transcript_path": t,
                   "tool_name": "Write", "tool_input": {"file_path": "/tmp/x.md"}}
        proc = subprocess.run([sys.executable, os.path.join(hooks, "context-budget-gate.py")],
                              input=json.dumps(payload), capture_output=True, text=True,
                              env=dict(os.environ, HOME=self.home), timeout=30)
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))
        out = json.loads(proc.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("context-budget-gate: internal error, call denied",
                      out["permissionDecisionReason"])
        # Before the context is known there is nothing to block on: a transcript path the
        # OS cannot open exits 1 with the internal-error line and the call proceeds.
        payload["transcript_path"] = t + "\x00"
        proc = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                              capture_output=True, text=True,
                              env=dict(os.environ, HOME=self.home), timeout=30)
        self.assertEqual((proc.returncode, proc.stdout), (1, ""))
        self.assertIn("context-budget-gate: internal error, gate inactive", proc.stderr)


if __name__ == "__main__":
    unittest.main()
