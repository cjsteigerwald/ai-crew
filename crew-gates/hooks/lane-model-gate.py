#!/usr/bin/env python3
"""PreToolUse gate on Agent|Task and T3's delegate_task: no lane runs on the frontier tier.

Rules for Agent|Task (see the crew-gates README, § Worker lane ladder):
  - model == FRONTIER (alias or full id)  -> deny unless subagent_type is EXEMPT
  - model == "opus"                        -> deny unless the prompt has a line
                                              starting `escalate:` (the reason)
  - anything else (haiku/sonnet/absent)    -> allow; the env default and lane
                                              frontmatter pick the tier
Tier ALIASES only; never a dated model id.
Rules for mcp__t3-code__delegate_task:
  - no `target.model`                      -> deny (child would inherit the parent model)
  - `target.model` names FRONTIER          -> deny, whatever the provider fields say
  - anything else (opus, other providers)  -> allow
Fails open on any internal error.
Off switch: CLAUDE_LANE_MODEL_GATE=off.
"""
import json
import os
import re
import sys

FRONTIER = "fable"                       # tier alias; full ids look like claude-fable-*
DEFAULT_VERIFIER = "fresh-verifier"      # exempt by name; its frontmatter pins the model
DELEGATE_TASK = "mcp__t3-code__delegate_task"   # T3 Code's child-agent tool
# Aliases that resolve per account and can land on the frontier tier; delegate_task
# must name a fixed model instead.
FLOATING_ALIASES = {"default", "best"}
RE_ESCALATE = re.compile(r"^\s*escalate:\s*\S", re.I | re.M)


def load_exempt():
    """EXEMPT lanes: the verifier lane from the crew config file (see the crew-gates
    README, § Crew config), falling back to DEFAULT_VERIFIER on any failure -- missing
    file, bad JSON, missing/non-string `lanes.verifier`. Never raises."""
    verifier = DEFAULT_VERIFIER
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    path = os.path.join(config_dir, "plugins", "data", "crew", "config.json")
    try:
        with open(path, "r") as fh:
            data = json.load(fh)
        lanes = data.get("lanes")
        if isinstance(lanes, dict):
            value = lanes.get("verifier")
            if isinstance(value, str) and value.strip():
                verifier = value.strip()
    except Exception:
        pass
    return {verifier}


def is_exempt(lane: str, exempt: set) -> bool:
    """A lane running inside a plugin arrives as '<plugin>:<name>'. A plugin-qualified
    exempt entry (contains ':') must match the full lane string exactly. An unqualified
    exempt entry (e.g. the default 'fresh-verifier') matches the lane exactly OR as the
    suffix after a ':' (so 'dev-workflow:fresh-verifier' passes under the default) --
    but never as a substring: 'other:fresh-verifier-x' must NOT match 'fresh-verifier'."""
    for entry in exempt:
        if ":" in entry:
            if lane == entry:
                return True
        elif lane == entry or lane.endswith(f":{entry}"):
            return True
    return False


def deny(reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))


def gate_delegate_task(ti: dict) -> None:
    """T3 `delegate_task`: `target` is an object, or the same object JSON-encoded as a
    string (T3 accepts both), whose `model` is a free string (schema:
    target.{model, providerInstanceId, driverKind, options, environmentId, projectId}).
    With no `target.model` the child silently inherits the parent's model, so require
    one. Full model ids are checked here, not tier aliases: any model naming the frontier
    tier is denied whatever the provider says; every other model (opus, sonnet, other
    providers' models) is allowed."""
    target = ti.get("target")
    if isinstance(target, str):
        try:
            target = json.loads(target)
        except ValueError:
            target = None
    model = target.get("model") if isinstance(target, dict) else None
    model = model.strip() if isinstance(model, str) else ""
    if not model:
        deny("lane-model-gate: `delegate_task` needs an explicit `target.model`; without "
             "it the child inherits this session's model. Add `target: {model: "
             "\"claude-opus-5-5\"}` (or the provider's model id from "
             "`orchestrator_capabilities`, e.g. sonnet or a Codex model). The frontier "
             f"tier (`{FRONTIER}`) is not allowed.")
        return
    if FRONTIER in model.lower() or model.lower() in FLOATING_ALIASES:
        deny(f"lane-model-gate: `delegate_task` may not start a child on the frontier "
             f"tier, or on an alias that can resolve to it (`{model}`). Set "
             f"`target.model` to a fixed Opus or lower model, e.g. `claude-opus-5-5`, "
             f"or another provider's model.")


def main() -> int:
    if os.environ.get("CLAUDE_LANE_MODEL_GATE", "").lower() == "off":
        return 0
    payload = json.loads(sys.stdin.read() or "{}")
    tool = payload.get("tool_name")
    if tool == DELEGATE_TASK:
        ti = payload.get("tool_input")
        gate_delegate_task(ti if isinstance(ti, dict) else {})
        return 0
    if tool not in ("Agent", "Task"):
        return 0
    ti = payload.get("tool_input") or {}
    model = str(ti.get("model") or "").strip().lower()
    lane = str(ti.get("subagent_type") or "").strip()
    if not model:
        return 0
    if model == FRONTIER or model.startswith(f"claude-{FRONTIER}"):
        if is_exempt(lane, load_exempt()):
            return 0
        deny(f"lane-model-gate: `{lane or 'general-purpose'}` may not run on the "
             f"session tier (`{model}`). Drop the model parameter (env default = sonnet), "
             f"or use `model: opus` with an `escalate: <reason>` first line.")
        return 0
    if model == "opus" and not RE_ESCALATE.search(str(ti.get("prompt") or "")):
        deny("lane-model-gate: `model: opus` needs an `escalate: <reason>` line at the "
             "start of the prompt so the escalation is visible in the transcript.")
        return 0
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:               # never block on a broken gate
        sys.stderr.write(f"lane-model-gate: internal error: {exc}\n")
        sys.exit(0)
