"""lane-model-gate.py: Agent|Task rules plus the T3 child-starting tool rules
("Fable must be explicit") for delegate_task, t3_thread_launch and create_threads.

Runs the hook as a subprocess with a PreToolUse payload on stdin, exactly as Claude Code
does, and reads the deny decision from stdout. The parent session's model comes from a
fixture transcript.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hooks",
                    "lane-model-gate.py")
DT = "mcp__t3-code__delegate_task"
TL = "mcp__t3-code__t3_thread_launch"
CT = "mcp__t3-code__create_threads"
FABLE, OPUS = "claude-fable-5-2", "claude-opus-5-5"


class Fixture:
    td = None

    @classmethod
    def setup(cls):
        cls.td = tempfile.TemporaryDirectory()

    @classmethod
    def transcript(cls, *models, sidechain_model=None, name="t.jsonl"):
        """A transcript whose main-session assistant records use `models` in order
        (the last is the newest). An optional newer sidechain record must be ignored."""
        path = os.path.join(cls.td.name, name)
        recs = [{"type": "user", "message": {"role": "user", "content": "hi"}}]
        for m in models:
            recs.append({"type": "assistant", "message": {"model": m, "content": []}})
        if sidechain_model:
            recs.append({"type": "assistant", "isSidechain": True,
                         "message": {"model": sidechain_model, "content": []}})
        with open(path, "w") as fh:
            fh.write("\n".join(json.dumps(r) for r in recs) + "\n")
        return path


def run(payload, env_extra=None, raw=None):
    env = dict(os.environ)
    env.pop("CLAUDE_LANE_MODEL_GATE", None)
    env.pop("CLAUDE_CODE_SUBAGENT_MODEL", None)
    env["CLAUDE_CONFIG_DIR"] = Fixture.td.name   # no crew config -> default verifier lane
    env.update(env_extra or {})
    stdin = raw if raw is not None else json.dumps(payload)
    proc = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True,
                          text=True, env=env, timeout=30)
    reason = None
    if proc.stdout.strip():
        out = json.loads(proc.stdout)["hookSpecificOutput"]
        if out.get("permissionDecision") == "deny":
            reason = out["permissionDecisionReason"]
    return proc.returncode, reason, proc.stderr


def call(tool, ti, parent=None):
    """Payload for `tool`; `parent` is the parent session's model (None: no transcript)."""
    payload = {"tool_name": tool, "tool_input": ti}
    if parent is not None:
        payload["transcript_path"] = Fixture.transcript(parent)
    return payload


def delegate(target=..., parent=None, **extra):
    ti = {"task": "do the thing", **extra}
    if target is not ...:
        ti["target"] = target
    return call(DT, ti, parent)


def launch(selection=..., parent=None):
    ti = {"title": "t", "message": "go"}
    if selection is not ...:
        ti["modelSelection"] = selection
    return call(TL, ti, parent)


def create(*targets, parent=None):
    threads = [({"prompt": "go"} if t is ... else {"prompt": "go", "target": t})
               for t in targets]
    return call(CT, {"threads": threads}, parent)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Fixture.setup()

    @classmethod
    def tearDownClass(cls):
        Fixture.td.cleanup()

    def assertDenied(self, payload, needle=None, **kw):
        rc, reason, err = run(payload, **kw)
        self.assertEqual(rc, 0, err)
        self.assertIsNotNone(reason, f"expected deny for {payload}")
        if needle:
            self.assertIn(needle, reason)
        return reason

    def assertAllowed(self, payload, **kw):
        rc, reason, err = run(payload, **kw)
        self.assertEqual(rc, 0, err)
        self.assertIsNone(reason, f"expected allow for {payload}: {reason}")


class DelegateTask(Base):
    # --- explicit model: allowed, Fable included ------------------------------
    def test_explicit_fable_allowed(self):
        self.assertAllowed(delegate({"model": FABLE}, parent=OPUS))
        self.assertAllowed(delegate({"model": "fable"}, parent=FABLE))

    def test_explicit_opus_under_fable_parent_allowed(self):
        self.assertAllowed(delegate({"model": OPUS}, parent=FABLE))

    def test_other_provider_allowed(self):
        self.assertAllowed(delegate({"model": "gpt-6-astra", "providerInstanceId": "codex",
                                     "options": {"effort": "medium"}}, parent=FABLE))

    def test_encoded_target_explicit_model_allowed(self):
        self.assertAllowed(delegate(json.dumps({"model": FABLE}), parent=FABLE))

    # --- floating aliases on the Claude provider: denied ----------------------
    def test_floating_aliases_denied_on_claude(self):
        for target in ({"model": "default"}, {"model": " Best "},
                       {"model": "default", "providerInstanceId": "claudeAgent"}):
            self.assertDenied(delegate(target, parent=OPUS), "Name the model")

    def test_default_on_other_provider_allowed(self):
        self.assertAllowed(delegate({"model": "default", "providerInstanceId": "kiro"},
                                    parent=FABLE))

    # --- no model: the child inherits the parent's model ----------------------
    def test_no_target_under_opus_parent_allowed(self):
        self.assertAllowed(delegate(parent=OPUS))

    def test_no_target_under_fable_parent_denied(self):
        reason = self.assertDenied(delegate(parent=FABLE), "Fable must be explicit")
        self.assertIn("target.model", reason)
        self.assertIn(FABLE, reason)

    def test_model_less_target_under_fable_parent_denied(self):
        for target in ({"providerInstanceId": "claudeAgent", "options": {"effort": "high"}},
                       {"model": "  "}, {"model": 5}, "{not json", ["x"],
                       json.dumps({"providerInstanceId": "claudeAgent"})):
            self.assertDenied(delegate(target, parent=FABLE), "Fable must be explicit")

    def test_no_model_other_provider_under_fable_parent_allowed(self):
        self.assertAllowed(delegate({"providerInstanceId": "codex"}, parent=FABLE))
        self.assertAllowed(delegate({"driverKind": "codex"}, parent=FABLE))

    def test_parent_model_is_newest_main_session_record(self):
        path = Fixture.transcript(FABLE, OPUS, name="newest.jsonl")
        self.assertAllowed({"tool_name": DT, "tool_input": {"task": "x"},
                            "transcript_path": path})
        path = Fixture.transcript(OPUS, FABLE, name="newest2.jsonl")
        self.assertDenied({"tool_name": DT, "tool_input": {"task": "x"},
                           "transcript_path": path}, "Fable must be explicit")

    def test_first_call_reads_api_request_record(self):
        # Live check: before the first tool call there is no assistant record yet, only
        # an `api-request` record whose params.model is the session's model.
        path = os.path.join(Fixture.td.name, "first.jsonl")
        with open(path, "w") as fh:
            fh.write(json.dumps({"type": "user", "message": {"content": "go"}}) + "\n")
            fh.write(json.dumps({"type": "api-request", "querySource": "sdk",
                                 "params": {"model": FABLE}}) + "\n")
        self.assertDenied({"tool_name": DT, "tool_input": {"task": "x"},
                           "transcript_path": path}, "Fable must be explicit")
        self.assertDenied({"tool_name": "Agent", "transcript_path": path,
                           "tool_input": {"subagent_type": "general-purpose", "prompt": "p"}},
                          "Fable must be explicit")

    def test_newer_api_request_wins_after_model_switch(self):
        # /model switch mid-session: the newest record decides (re-review, informational 3).
        path = os.path.join(Fixture.td.name, "switch.jsonl")
        with open(path, "w") as fh:
            fh.write(json.dumps({"type": "assistant", "message": {"model": OPUS}}) + "\n")
            fh.write(json.dumps({"type": "api-request", "params": {"model": FABLE}}) + "\n")
        self.assertDenied({"tool_name": DT, "tool_input": {"task": "x"},
                           "transcript_path": path}, "Fable must be explicit")
        with open(path, "a") as fh:
            fh.write(json.dumps({"type": "api-request", "params": {"model": OPUS}}) + "\n")
        self.assertAllowed({"tool_name": DT, "tool_input": {"task": "x"},
                            "transcript_path": path})

    def test_sidechain_record_ignored(self):
        path = Fixture.transcript(OPUS, sidechain_model=FABLE, name="side.jsonl")
        self.assertAllowed({"tool_name": DT, "tool_input": {"task": "x"},
                            "transcript_path": path})

    def test_custom_claude_instance_id_is_claude(self):
        # Adversary finding: a custom Claude instance id must not count as another provider.
        for target in ({"providerInstanceId": "work-account"},
                       {"providerInstanceId": "work-account", "driverKind": "claudeAgent"},
                       {"providerInstanceId": "codexish", "driverKind": "claude"},
                       {"providerInstanceId": "pinned-account"},
                       {"providerInstanceId": "pipeline"}, {"providerInstanceId": "fxy"}):
            self.assertDenied(delegate(target, parent=FABLE), "Fable must be explicit")
        self.assertDenied(delegate({"model": "best", "providerInstanceId": "work-account"},
                                   parent=OPUS), "Name the model")

    def test_other_driver_with_custom_instance_allowed(self):
        self.assertAllowed(delegate({"driverKind": "codex", "providerInstanceId": "work"},
                                    parent=FABLE))
        for instance in ("codex", "codex-2", "codex2", "pi", "kiro_work"):
            self.assertAllowed(delegate({"providerInstanceId": instance}, parent=FABLE))

    def test_oversized_newest_record_still_read(self):
        # Adversary finding: a record larger than any fixed tail must not hide the model.
        path = os.path.join(Fixture.td.name, "big.jsonl")
        big = {"type": "assistant", "message": {"model": FABLE, "content": [
            {"type": "text", "text": "x" * (3 * 1024 * 1024)}]}}
        with open(path, "w") as fh:
            fh.write(json.dumps({"type": "user", "message": {"content": "hi"}}) + "\n")
            fh.write(json.dumps(big) + "\n")
        self.assertDenied({"tool_name": DT, "tool_input": {"task": "x"},
                           "transcript_path": path}, "Fable must be explicit")

    def test_model_far_back_in_transcript_still_read(self):
        path = os.path.join(Fixture.td.name, "long.jsonl")
        with open(path, "w") as fh:
            fh.write(json.dumps({"type": "assistant", "message": {"model": FABLE}}) + "\n")
            line = json.dumps({"type": "user", "message": {"content": "y" * 1000}}) + "\n"
            fh.write(line * 3000)            # ~3 MB of non-assistant records after it
        self.assertDenied({"tool_name": DT, "tool_input": {"task": "x"},
                           "transcript_path": path}, "Fable must be explicit")

    def test_subagent_transcript_reads_parent_session(self):
        # Verifier finding: a subagent's own transcript has only sidechain records.
        sess = os.path.join(Fixture.td.name, "sess")
        os.makedirs(os.path.join(sess, "subagents"), exist_ok=True)
        with open(sess + ".jsonl", "w") as fh:
            fh.write(json.dumps({"type": "assistant", "message": {"model": FABLE}}) + "\n")
        sub = os.path.join(sess, "subagents", "agent-a.jsonl")
        with open(sub, "w") as fh:
            fh.write(json.dumps({"type": "assistant", "isSidechain": True,
                                 "message": {"model": OPUS}}) + "\n")
        self.assertDenied({"tool_name": DT, "tool_input": {"task": "x"},
                           "transcript_path": sub, "agent_id": "a", "agent_type": "x"},
                          "Fable must be explicit")

    def test_unknown_parent_model_fails_open(self):
        self.assertAllowed(delegate())   # no transcript_path
        self.assertAllowed({"tool_name": DT, "tool_input": {"task": "x"},
                            "transcript_path": "/nonexistent/t.jsonl"})

    def test_null_tool_input_under_fable_parent_denied(self):
        self.assertDenied(call(DT, None, parent=FABLE), "Fable must be explicit")

    def test_anthropic_model_env_not_used(self):
        self.assertAllowed(delegate(parent=OPUS), env_extra={"ANTHROPIC_MODEL": FABLE})

    # --- switches and failure behaviour ---------------------------------------
    def test_off_switch(self):
        self.assertAllowed(delegate(parent=FABLE),
                           env_extra={"CLAUDE_LANE_MODEL_GATE": "OFF"})

    def test_fails_open_on_bad_json(self):
        rc, reason, err = run(None, raw="{not json")
        self.assertEqual(rc, 0)
        self.assertIsNone(reason)
        self.assertIn("internal error", err)

    def test_other_mcp_tool_untouched(self):
        self.assertAllowed(call("mcp__t3-code__task_status", {}, parent=FABLE))


class ThreadLaunch(Base):
    def test_explicit_fable_allowed(self):
        self.assertAllowed(launch({"model": FABLE}, parent=OPUS))

    def test_no_selection_under_opus_parent_allowed(self):
        self.assertAllowed(launch(parent=OPUS))

    def test_no_selection_under_fable_parent_denied(self):
        reason = self.assertDenied(launch(parent=FABLE), "Fable must be explicit")
        self.assertIn("modelSelection.model", reason)

    def test_other_provider_without_model_allowed(self):
        self.assertAllowed(launch({"provider": "codex"}, parent=FABLE))
        self.assertAllowed(launch({"instanceId": "codex"}, parent=FABLE))

    def test_floating_alias_denied(self):
        self.assertDenied(launch({"model": "default"}, parent=OPUS), "Name the model")

    def test_custom_claude_instance_without_model_denied(self):
        self.assertDenied(launch({"instanceId": "work-account"}, parent=FABLE),
                          "Fable must be explicit")
        self.assertDenied(launch({"provider": "claudeAgent", "instanceId": "codex"},
                                 parent=FABLE), "Fable must be explicit")


class CreateThreads(Base):
    def test_all_explicit_allowed(self):
        self.assertAllowed(create({"model": FABLE}, {"model": OPUS}, parent=FABLE))

    def test_one_inheriting_child_under_fable_parent_denied(self):
        reason = self.assertDenied(create({"model": OPUS}, ..., parent=FABLE),
                                   "Fable must be explicit")
        self.assertIn("threads[1].target.model", reason)

    def test_custom_claude_instance_child_denied(self):
        self.assertDenied(create({"model": OPUS}, {"providerInstanceId": "work-account"},
                                 parent=FABLE), "threads[1].target.model")

    def test_inheriting_children_under_opus_parent_allowed(self):
        self.assertAllowed(create(..., {}, parent=OPUS))

    def test_floating_alias_denied(self):
        self.assertDenied(create({"model": OPUS}, {"model": "best"}, parent=OPUS),
                          "Name the model")

    def test_empty_or_bad_threads_under_fable_parent_denied(self):
        self.assertDenied(call(CT, {"threads": []}, parent=FABLE), "Fable must be explicit")
        self.assertDenied(call(CT, {"threads": "x"}, parent=FABLE), "Fable must be explicit")


class AgentInheritFable(Base):
    """Agent|Task with no `model` param: the effective model is the agent definition's
    frontmatter `model`, else CLAUDE_CODE_SUBAGENT_MODEL, else the parent's model.
    Fable must be explicit: deny when that resolves to the parent's Fable."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        root = Fixture.td.name
        cache = os.path.join(root, "plugins", "cache", "mkt")
        cls.agent_md(os.path.join(cache, "claude-crew", "0.1.2", "agents",
                                  "claude-scout.md"), "haiku")
        cls.agent_md(os.path.join(cache, "dev-workflow", "0.2.14", "agents",
                                  "fresh-verifier-high.md"), "fable")
        cls.agent_md(os.path.join(cache, "dev-workflow", "0.2.14", "agents",
                                  "free-lane.md"), "inherit")
        cls.agent_md(os.path.join(cache, "dev-workflow", "0.2.14", "agents",
                                  "no-pin.md"), None)
        cls.agent_md(os.path.join(root, "agents", "my-user-agent.md"), "sonnet")
        # Odd but valid YAML frontmatter (adversary pass 3).
        for name, raw in (("folded-inherit", "model: >-\n  inherit"),
                          ("empty-model", "model:\ndescription: z"),
                          ("quoted-key", '"model": sonnet'),
                          ("quoted-value", "model: 'haiku'  # cheap"),
                          ("dup-model", "model: sonnet\nmodel: inherit")):
            cls.agent_md(os.path.join(cache, "odd", "1.0", "agents", name + ".md"), raw=raw)
        # Installed-plugin metadata names the active install; a newer stale copy must
        # not decide (adversary pass 3).
        meta = os.path.join(cache, "mkt", "meta-plugin")
        cls.agent_md(os.path.join(meta, "1.0", "agents", "lane.md"), "inherit")
        cls.agent_md(os.path.join(meta, "9.9-stale", "agents", "lane.md"), "sonnet")
        cls.agent_md(os.path.join(meta, "1.0", "agents", "pinned.md"), "haiku")
        cls.agent_md(os.path.join(meta, "9.9-stale", "agents", "pinned.md"), "inherit")
        later = os.path.getmtime(os.path.join(meta, "1.0", "agents", "lane.md")) + 100
        os.utime(os.path.join(meta, "9.9-stale", "agents", "lane.md"), (later, later))
        os.utime(os.path.join(meta, "9.9-stale", "agents", "pinned.md"), (later, later))
        with open(os.path.join(root, "plugins", "installed_plugins.json"), "w") as fh:
            json.dump({"version": 2, "plugins": {
                "meta-plugin@mkt": [{"scope": "user", "installPath": os.path.join(meta, "1.0")}],
                "claude-crew@mkt": [{"scope": "user", "installPath":
                                     os.path.join(cache, "claude-crew", "0.1.2")}],
                "dev-workflow@mkt": [{"scope": "user", "installPath":
                                      os.path.join(cache, "dev-workflow", "0.2.14")}],
                "odd@odd": [{"scope": "user", "installPath": os.path.join(cache, "odd", "1.0")}],
            }}, fh)

    @staticmethod
    def agent_md(path, model=None, raw=None):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        lines = ["---", "name: x", "description: y"]
        if model:
            lines.append(f"model: {model}")
        if raw:
            lines.append(raw)
        with open(path, "w") as fh:
            fh.write("\n".join(lines + ["---", "body", "model: fable", ""]))

    def agent(self, lane, parent, model=None):
        ti = {"subagent_type": lane, "prompt": "p", "description": "d"}
        if model:
            ti["model"] = model
        return call("Agent", ti, parent)

    def test_builtin_lane_inheriting_fable_denied(self):
        for lane in ("general-purpose", "Plan", ""):
            self.assertDenied(self.agent(lane, FABLE), "Fable must be explicit")

    def test_explore_capped_at_opus_on_first_party(self):
        # Claude Code 2.1.333 caps Explore at opus on first-party providers (verifier fv-1).
        self.assertAllowed(self.agent("Explore", FABLE))
        for env in ({"CLAUDE_CODE_DISABLE_EXPLORE_INHERIT_CAP": "1"},
                    {"CLAUDE_CODE_USE_BEDROCK": "1"}, {"CLAUDE_CODE_USE_VERTEX": "1"},
                    {"CLAUDE_CODE_USE_FOUNDRY": "1"}):
            self.assertDenied(self.agent("Explore", FABLE), "Fable must be explicit",
                              env_extra=env)

    def test_builtin_pinned_lanes_allowed(self):
        # Pins read from the Claude Code 2.1.333 binary (verifier fv-6).
        self.assertAllowed(self.agent("statusline-setup", FABLE))
        self.assertAllowed(self.agent("claude-code-guide", FABLE))

    def test_custom_agent_named_like_builtin_is_checked(self):
        # A user agent overriding statusline-setup with no model must not pass on the
        # built-in's pin (bounded re-review, informational 2).
        path = os.path.join(Fixture.td.name, "agents", "statusline-setup.md")
        self.agent_md(path)
        try:
            self.assertDenied(self.agent("statusline-setup", FABLE), "Fable must be explicit")
        finally:
            os.remove(path)
        self.assertAllowed(self.agent("statusline-setup", FABLE))

    def test_model_key_needs_space_after_colon(self):
        # `model:sonnet` is a plain YAML string, not a key (verifier fv-7).
        self.agent_md(os.path.join(Fixture.td.name, "agents", "nospace.md"), raw="model:sonnet")
        self.assertDenied(self.agent("nospace", FABLE), "Fable must be explicit")

    def test_subagent_model_env_inherit_is_unset(self):
        # The binary treats CLAUDE_CODE_SUBAGENT_MODEL=inherit as unset (verifier fv-2).
        for value in ("inherit", "INHERIT", "  "):
            self.assertDenied(self.agent("general-purpose", FABLE), "Fable must be explicit",
                              env_extra={"CLAUDE_CODE_SUBAGENT_MODEL": value})

    def test_fork_runs_on_parent_model(self):
        # A fork ignores `model` and always runs on the parent's model (verifier fv-3).
        reason = self.assertDenied(self.agent("fork", FABLE, model="sonnet"), "fork")
        self.assertIn("Fable must be explicit", reason)
        self.assertDenied(self.agent("fork", FABLE), "fork")
        self.assertAllowed(self.agent("fork", OPUS, model="sonnet"))
        self.assertAllowed(self.agent("fork", OPUS))

    def test_project_agent_shadows_plugins(self):
        proj = os.path.join(Fixture.td.name, "proj")
        self.agent_md(os.path.join(proj, ".claude", "agents", "proj-lane.md"), "haiku")
        payload = self.agent("proj-lane", FABLE)
        payload["cwd"] = proj
        self.assertAllowed(payload)
        payload["cwd"] = Fixture.td.name
        self.assertDenied(payload, "Fable must be explicit")

    def test_unreadable_definition_fails_open(self):
        # A definition that exists but cannot be read: the gate fails open.
        path = os.path.join(Fixture.td.name, "agents", "broken.md")
        self.agent_md(path, "haiku")
        os.chmod(path, 0)
        try:
            if os.access(path, os.R_OK):
                self.skipTest("running as a user that ignores file modes")
            rc, reason, err = run(self.agent("broken", FABLE))
        finally:
            os.chmod(path, 0o644)
        self.assertEqual(rc, 0)
        self.assertIsNone(reason)
        self.assertIn("internal error", err)

    def test_agent_from_subagent_reads_parent_transcript(self):
        sess = os.path.join(Fixture.td.name, "asess")
        os.makedirs(os.path.join(sess, "subagents"), exist_ok=True)
        with open(sess + ".jsonl", "w") as fh:
            fh.write(json.dumps({"type": "assistant", "message": {"model": FABLE}}) + "\n")
        sub = os.path.join(sess, "subagents", "agent-b.jsonl")
        with open(sub, "w") as fh:
            fh.write(json.dumps({"type": "assistant", "isSidechain": True,
                                 "message": {"model": OPUS}}) + "\n")
        self.assertDenied({"tool_name": "Agent", "transcript_path": sub,
                           "tool_input": {"subagent_type": "general-purpose", "prompt": "p"}},
                          "Fable must be explicit")

    def test_builtin_lane_under_opus_parent_allowed(self):
        self.assertAllowed(self.agent("general-purpose", OPUS))

    def test_definition_pinned_lane_allowed(self):
        self.assertAllowed(self.agent("claude-crew:claude-scout", FABLE))
        self.assertAllowed(self.agent("my-user-agent", FABLE))

    def test_definition_pinning_fable_allowed(self):
        self.assertAllowed(self.agent("dev-workflow:fresh-verifier-high", OPUS))
        self.assertAllowed(self.agent("dev-workflow:fresh-verifier-high", FABLE))

    def test_unpinned_or_inherit_definition_denied(self):
        # `inherit`, or no frontmatter model (a `model: fable` in the body is ignored).
        self.assertDenied(self.agent("dev-workflow:free-lane", FABLE), "Fable must be explicit")
        self.assertDenied(self.agent("dev-workflow:no-pin", FABLE), "Fable must be explicit")

    def test_odd_yaml_frontmatter(self):
        for lane in ("odd:folded-inherit", "odd:empty-model", "odd:dup-model"):
            self.assertDenied(self.agent(lane, FABLE), "Fable must be explicit")
        self.assertAllowed(self.agent("odd:quoted-key", FABLE))
        self.assertAllowed(self.agent("odd:quoted-value", FABLE))

    def test_installed_metadata_beats_newer_stale_copy(self):
        self.assertDenied(self.agent("meta-plugin:lane", FABLE), "Fable must be explicit")
        self.assertAllowed(self.agent("meta-plugin:pinned", FABLE))

    def test_unreadable_metadata_falls_back_to_cache_all_must_pin(self):
        meta = os.path.join(Fixture.td.name, "plugins", "installed_plugins.json")
        os.rename(meta, meta + ".bak")
        try:
            self.assertAllowed(self.agent("claude-crew:claude-scout", FABLE))
            # Both cached copies of meta-plugin:pinned must pin; the stale one inherits.
            self.assertDenied(self.agent("meta-plugin:pinned", FABLE), "Fable must be explicit")
        finally:
            os.rename(meta + ".bak", meta)

    def test_path_traversal_lane_is_not_a_definition(self):
        self.assertDenied(self.agent("claude-crew:../../agents/my-user-agent", FABLE),
                          "Fable must be explicit")

    def test_unknown_lane_inheriting_fable_denied(self):
        self.assertDenied(self.agent("nowhere:ghost", FABLE), "Fable must be explicit")

    def test_explicit_model_allowed(self):
        self.assertAllowed(self.agent("general-purpose", FABLE, model="sonnet"))
        self.assertAllowed(self.agent("Explore", FABLE, model="haiku"))

    def test_subagent_model_env_allowed(self):
        self.assertAllowed(self.agent("general-purpose", FABLE),
                           env_extra={"CLAUDE_CODE_SUBAGENT_MODEL": "sonnet"})

    def test_verifier_exemption_kept(self):
        self.assertAllowed(self.agent("dev-workflow:fresh-verifier", FABLE))
        self.assertAllowed(self.agent("fresh-verifier", FABLE))

    def test_task_tool_same_rule(self):
        self.assertDenied(call("Task", {"subagent_type": "general-purpose", "prompt": "p"},
                               FABLE), "Fable must be explicit")

    def test_unknown_parent_fails_open(self):
        self.assertAllowed(self.agent("general-purpose", None))

    def test_off_switch(self):
        self.assertAllowed(self.agent("general-purpose", FABLE),
                           env_extra={"CLAUDE_LANE_MODEL_GATE": "off"})


class AgentTaskRegression(Base):
    def test_agent_without_model_allowed(self):
        self.assertIsNone(run({"tool_name": "Agent",
                               "tool_input": {"subagent_type": "x", "prompt": "p"}})[1])

    def test_agent_fable_denied(self):
        self.assertIsNotNone(run({"tool_name": "Agent", "tool_input": {
            "subagent_type": "claude-scout", "model": "fable", "prompt": "p"}})[1])

    def test_agent_fable_verifier_allowed(self):
        self.assertIsNone(run({"tool_name": "Task", "tool_input": {
            "subagent_type": "dev-workflow:fresh-verifier", "model": "fable",
            "prompt": "p"}})[1])

    def test_agent_opus_needs_escalate(self):
        self.assertIsNotNone(run({"tool_name": "Agent", "tool_input": {
            "subagent_type": "x", "model": "opus", "prompt": "do it"}})[1])
        self.assertIsNone(run({"tool_name": "Agent", "tool_input": {
            "subagent_type": "x", "model": "opus", "prompt": "escalate: hard\ndo it"}})[1])


if __name__ == "__main__":
    unittest.main()
