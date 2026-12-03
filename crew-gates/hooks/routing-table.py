#!/usr/bin/env python3
"""UserPromptSubmit hook: inject the delegation routing table every turn.

Why this exists: routing policy documented only in a README or CLAUDE.md is NOT
auto-loaded into context on every turn, and pointing at a file is not loading it -- a
cost-aware model skips the read. This puts the decision table in front of the model
directly, at a cost of roughly 250 tokens per prompt instead of a large file read that
never happened.

Lane names are read from the crew config file (see the crew-gates README, § Crew
config) and fall back to the defaults below when the file or key is absent or
malformed.

Fails open (emits nothing, exit 0) on any error.
"""
import json
import os
import sys

DEFAULT_LANES = {
    "scout": "claude-crew:claude-scout",
    "reader": "claude-crew:claude-reader",
    "implementer_haiku": "claude-crew:claude-implementer-haiku",
    "implementer_sonnet": "claude-crew:claude-implementer-sonnet",
    "implementer_opus": "claude-crew:claude-implementer-opus",
    "writer": "code-writer",
    "verifier": "fresh-verifier",
    "adversary": "codex-adversary",
}


def load_lanes():
    """Read the `lanes` object from the crew config file. Any failure -- missing
    file, bad JSON, non-dict `lanes`, non-string values -- falls back to the
    defaults for the affected keys only. Never raises."""
    lanes = dict(DEFAULT_LANES)
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    path = os.path.join(config_dir, "plugins", "data", "crew", "config.json")
    try:
        with open(path, "r") as fh:
            data = json.load(fh)
        overrides = data.get("lanes")
        if isinstance(overrides, dict):
            for key, value in overrides.items():
                if key in lanes and isinstance(value, str) and value.strip():
                    lanes[key] = value.strip()
    except Exception:
        pass
    return lanes


# T3CODE_THREAD_ID is set in every T3 Code session; a `delegate_task` child's id starts
# with this prefix (probed 2026-12-03; see delegation-gate.py, Rule 3).
T3_DELEGATE_CHILD_PREFIX = "thread:delegated-task:"

TERMINAL_DISPATCH = """DISPATCH (no deliberation, no cost analysis):
- read-only search/inventory -> {scout}
- digest logs/docs/many files -> {reader}
- mechanical exact-recipe edits -> {implementer_haiku}
- routine well-specified impl -> {implementer_sonnet}
- intricate/correctness-critical within one bounded task -> {implementer_opus}
- needs repo conventions / judgment beyond spec -> {writer}
- full-tier review -> {verifier} + {adversary} in ONE message"""

T3_DISPATCH = """DISPATCH in T3 Code (follow t3-pstack poteto-mode):
- writers, panels, reviewers, swarm workers -> delegate_task, `target.model` from the
  model sheet (~/.config/t3-pstack/models.md); Fable only when named explicitly
- quick read-only lookup/inventory -> {scout} (Agent lane)
- quick digest of logs/docs/many files -> {reader} (Agent lane)
- full-tier review -> {verifier} + {adversary} in ONE message; in a pstack-intake run
  its interrogate + thermos (+ blast-radius) review is the full tier"""

T3_LEAF = """<delegation-routing>
You are a T3 delegate_task child: a leaf worker. Do the work yourself; start no
subagent or delegate_task unless your task says to. delegation-gate and
read-budget-gate do not apply here.
EVIDENCE: state a fact only with its evidence inline (file:line, or command + output
line). A NEGATIVE claim needs a command whose output enumerates the search space.
</delegation-routing>"""


def session_kind():
    """'leaf' (T3 delegate_task child), 't3' (other T3 Code thread) or 'terminal'."""
    thread = os.environ.get("T3CODE_THREAD_ID", "")
    if thread.startswith(T3_DELEGATE_CHILD_PREFIX):
        return "leaf"
    return "t3" if thread else "terminal"


def build_table(lanes, kind="terminal"):
    if kind == "leaf":
        return T3_LEAF
    dispatch = (T3_DISPATCH if kind == "t3" else TERMINAL_DISPATCH).format(**lanes)
    return """<delegation-routing>
Delegation is the DEFAULT. Route by shape, then classify: first line of your first message
this turn -- edit in a LATER step. Or emit a Bash `:` marker (description = the token) as
its own call, edit after its NON-ERROR result returns; this also recovers after a block.

{dispatch}
Hard budget (read-budget-gate denies the 3rd): at most 2 read-only Read/Grep/Glob/Bash
calls in a row, any output size. Only an Edit/Write edit, an agent dispatch, a skill or
slash command, or a new user message resets it -- never Bash; solo: D<n> does not.

SOLO only by naming one disqualifier verbatim as "solo: D<n>":
  D1 single file, under ~40 changed lines
  D2 files share mutable state or a contract changing in this task
  D3 needs live cloud reads interleaved with edits
  D4 needs a user decision mid-task
"Cohesive"/"interdependent"/"faster inline" are NOT disqualifiers unless they reduce
to D2 with the shared contract named. The cost tradeoff is settled -- do not re-derive it.

EVIDENCE: state a fact only with its evidence inline (file:line, or command + output
line). A NEGATIVE claim needs a command whose output enumerates the search space.
Never establish a fact through --jq / 2>/dev/null (discards the error channel).
Memory files and docs are UNVERIFIED until re-checked: documented-as-shipped != built.
</delegation-routing>""".replace("{dispatch}", dispatch)


def main():
    try:
        sys.stdin.read()  # drain payload; content not needed
    except Exception:
        pass
    table = build_table(load_lanes(), session_kind())
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": table,
        }
    }))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
