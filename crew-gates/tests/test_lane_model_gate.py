"""lane-model-gate.py: Agent|Task rules plus the T3 `mcp__t3-code__delegate_task` rules.

Runs the hook as a subprocess with a PreToolUse payload on stdin, exactly as Claude Code
does, and reads the deny decision from stdout.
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


def run(payload, env_extra=None, raw=None):
    env = dict(os.environ)
    env.pop("CLAUDE_LANE_MODEL_GATE", None)
    env.pop("CLAUDE_LANE_MODEL_GATE_REQUIRE_MODEL", None)
    env["CLAUDE_CONFIG_DIR"] = run.cfg   # no crew config -> default verifier lane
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


def delegate(target=..., **extra):
    ti = {"task": "do the thing", **extra}
    if target is not ...:
        ti["target"] = target
    return {"tool_name": DT, "tool_input": ti}


class DelegateTask(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._td = tempfile.TemporaryDirectory()
        run.cfg = cls._td.name

    @classmethod
    def tearDownClass(cls):
        cls._td.cleanup()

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

    # --- rule 1: frontier tier denied whatever the provider says --------------
    def test_fable_full_id_denied(self):
        self.assertDenied(delegate({"model": "claude-fable-5-2"}), "frontier tier")

    def test_fable_alias_denied(self):
        self.assertDenied(delegate({"model": "fable"}), "frontier tier")

    def test_fable_case_and_whitespace_denied(self):
        self.assertDenied(delegate({"model": "  Claude-FABLE-5-2 "}), "frontier tier")

    def test_fable_with_other_provider_fields_denied(self):
        self.assertDenied(delegate({"model": "claude-fable-5-2",
                                    "providerInstanceId": "codex",
                                    "driverKind": "codex"}), "frontier tier")

    def test_fable_with_context_suffix_denied(self):
        self.assertDenied(delegate({"model": "claude-fable-5-2[1m]"}), "frontier tier")

    def test_floating_aliases_denied(self):
        for alias in ("default", "Best", " DEFAULT "):
            self.assertDenied(delegate({"model": alias}), "frontier tier")

    def test_fable_not_exempt_for_verifier_title(self):
        self.assertDenied(delegate({"model": "fable"}, title="fresh-verifier",
                                   role="review"), "frontier tier")

    # --- rule 2: explicit target.model required --------------------------------
    def test_no_target_denied_with_fix(self):
        reason = self.assertDenied(delegate(), "target.model")
        self.assertIn("claude-opus-5-5", reason)

    def test_target_without_model_denied(self):
        self.assertDenied(delegate({"providerInstanceId": "claude",
                                    "options": {"effort": "high"}}), "target.model")

    def test_empty_model_denied(self):
        self.assertDenied(delegate({"model": "   "}), "target.model")

    def test_non_string_model_denied(self):
        self.assertDenied(delegate({"model": 5}), "target.model")

    def test_non_object_target_denied(self):
        self.assertDenied(delegate("claude-opus-5-5"), "target.model")
        self.assertDenied(delegate(["claude-opus-5-5"]), "target.model")

    # --- target JSON-encoded as a string (T3 accepts this form too) ------------
    def test_encoded_opus_allowed(self):
        self.assertAllowed(delegate(json.dumps({"model": "claude-opus-5-5"})))

    def test_encoded_other_provider_allowed(self):
        self.assertAllowed(delegate(json.dumps({"model": "gpt-6-astra",
                                                "providerInstanceId": "codex"})))

    def test_encoded_fable_denied(self):
        self.assertDenied(delegate(json.dumps({"model": "claude-fable-5-2"})),
                          "frontier tier")

    def test_encoded_without_model_denied(self):
        self.assertDenied(delegate(json.dumps({"providerInstanceId": "claude"})),
                          "target.model")

    def test_encoded_bad_json_denied(self):
        self.assertDenied(delegate("{not json"), "target.model")

    def test_encoded_non_object_denied(self):
        self.assertDenied(delegate(json.dumps(["claude-opus-5-5"])), "target.model")

    def test_null_tool_input_denied(self):
        self.assertDenied({"tool_name": DT, "tool_input": None}, "target.model")

    # --- rule 2 toggle: CLAUDE_LANE_MODEL_GATE_REQUIRE_MODEL=off ---------------
    REQ_OFF = {"CLAUDE_LANE_MODEL_GATE_REQUIRE_MODEL": "off"}

    def test_require_model_off_allows_missing_model(self):
        self.assertAllowed(delegate(), env_extra=self.REQ_OFF)
        self.assertAllowed(delegate({"providerInstanceId": "claude"}),
                           env_extra=self.REQ_OFF)
        self.assertAllowed(delegate("{not json"),
                           env_extra={"CLAUDE_LANE_MODEL_GATE_REQUIRE_MODEL": "OFF"})

    def test_require_model_off_still_denies_frontier(self):
        self.assertDenied(delegate({"model": "claude-fable-5-2"}), "frontier tier",
                          env_extra=self.REQ_OFF)
        self.assertDenied(delegate(json.dumps({"model": "default"})), "frontier tier",
                          env_extra=self.REQ_OFF)

    def test_require_model_other_values_keep_rule(self):
        self.assertDenied(delegate(), "target.model",
                          env_extra={"CLAUDE_LANE_MODEL_GATE_REQUIRE_MODEL": "on"})

    # --- rule 3: Opus and every non-frontier model allowed ---------------------
    def test_opus_allowed(self):
        self.assertAllowed(delegate({"model": "claude-opus-5-5"}))

    def test_opus_alias_allowed_without_escalate(self):
        self.assertAllowed(delegate({"model": "opus"}))

    def test_sonnet_allowed(self):
        self.assertAllowed(delegate({"model": "claude-sonnet-5-5"}))

    def test_other_provider_allowed(self):
        self.assertAllowed(delegate({"model": "gpt-6-astra", "providerInstanceId": "codex",
                                     "options": {"effort": "medium"}}))

    # --- switches and failure behaviour -----------------------------------------
    def test_off_switch(self):
        self.assertAllowed(delegate(), env_extra={"CLAUDE_LANE_MODEL_GATE": "off"})
        self.assertAllowed(delegate({"model": "fable"}),
                           env_extra={"CLAUDE_LANE_MODEL_GATE": "OFF"})

    def test_fails_open_on_bad_json(self):
        rc, reason, err = run(None, raw="{not json")
        self.assertEqual(rc, 0)
        self.assertIsNone(reason)
        self.assertIn("internal error", err)

    def test_other_mcp_tool_untouched(self):
        self.assertAllowed({"tool_name": "mcp__t3-code__t3_thread_launch",
                            "tool_input": {"modelSelection": {"model": "claude-fable-5-2"}}})


class AgentTaskRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._td = tempfile.TemporaryDirectory()
        run.cfg = cls._td.name

    @classmethod
    def tearDownClass(cls):
        cls._td.cleanup()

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
