"""Fixture stand-in for crew-gates hooks/context-budget-gate.py: only the names
intake-budget.py uses, with the installed gate's table (crew-gates 0.1.13). The
transcript format is one JSON record per line, as Claude Code writes it."""
import json

BUDGETS = (
    ("haiku-5", 100_000, 100_000),  # zero-overrun row
    ("4-5", 130_000, 130_000),
)
DEFAULT_BUDGET = (200_000, 300_000)
WARN_STEP = 10_000


def budget(model):
    for needle, trigger, ceiling in BUDGETS:
        if needle in model:
            return trigger, ceiling
    return DEFAULT_BUDGET


def recent_usage(path, want):
    out = []
    with open(path) as f:
        lines = f.read().splitlines()
    for line in reversed(lines):
        rec = json.loads(line)
        if rec.get("type") != "assistant" or rec.get("isSidechain"):
            continue
        msg = rec["message"]
        out.append((sum(msg["usage"].values()), msg.get("model", ""), msg.get("id")))
        if len(out) >= want:
            break
    return out


if __name__ == "__main__":
    raise SystemExit("fixture gate: import only")
