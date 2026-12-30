#!/usr/bin/env python3
"""intake-budget.py: this thread's context use against the installed context-budget-gate.

Usage: intake-budget.py            (no arguments)

Measures as the hook does: the installed crew-gates `hooks/context-budget-gate.py` is
loaded with importlib (its `__main__` guard keeps it inert) and its own `recent_usage`
reads the newest main-chain usage of this session's transcript
(`<config>/projects/*/$CLAUDE_CODE_SESSION_ID.jsonl`, `<config>` = $CLAUDE_CONFIG_DIR, else
~/.claude). `budget(model)` gives the trigger and ceiling. Where the gate's trigger equals
its ceiling (a zero-overrun row), TRIGGER fires early, at trigger - the gate's WARN_STEP.

Fallback when the transcript gives no reading: T3's `contextUsage.usedTokens` for
$T3CODE_THREAD_ID from ~/.t3/userdata/statev2.sqlite, opened read-only (`mode=ro`); the
model is that thread's `modelSelection.model`.

The gate is the `installPath` of `crew-gates@cjs-plugins` in
`<config>/plugins/installed_plugins.json` (the user-scope entry, else the highest version);
fallback: the highest `<config>/plugins/cache/cjs-plugins/crew-gates/<version>/`.

Prints one line and exits:
  intake-budget: UNDER|TRIGGER|CEILING|UNAVAILABLE used <n> trigger <t> ceiling <c> model <m> source transcript|t3
  UNDER 0, TRIGGER 1, UNAVAILABLE 2, CEILING 3; usage error 64. On UNAVAILABLE every
  value is `-` and the reason goes to stderr. <t> is the effective (early) trigger.

Test overrides only: INTAKE_BUDGET_GATE (gate file), INTAKE_BUDGET_TRANSCRIPT (transcript
file), INTAKE_BUDGET_DB (T3 state DB file).
"""
import glob
import importlib.util
import json
import os
import sqlite3
import sys
import urllib.parse

GATE_REL = os.path.join("hooks", "context-budget-gate.py")
PLUGIN_KEY = "crew-gates@cjs-plugins"
EXIT = {"UNDER": 0, "TRIGGER": 1, "UNAVAILABLE": 2, "CEILING": 3}
# ct: Context budget query, with the thread id bound as a parameter.
USAGE_SQL = ("select json_extract(payload_json,'$.contextUsage.usedTokens') "
             "from orchestration_v2_projection_provider_threads where thread_id=? "
             "and json_extract(payload_json,'$.contextUsage') is not null "
             "order by updated_at desc limit 1")
MODEL_SQL = ("select json_extract(payload_json,'$.modelSelection.model') "
             "from orchestration_v2_projection_threads where thread_id=?")


class Unavailable(Exception):
    pass


def config_home():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")


def version_key(text):
    parts = []
    for p in str(text).split("."):
        parts.append(int(p) if p.isdigit() else -1)
    return parts


def find_gate():
    override = os.environ.get("INTAKE_BUDGET_GATE")
    if override:
        return override
    plugins = os.path.join(config_home(), "plugins")
    try:
        with open(os.path.join(plugins, "installed_plugins.json")) as f:
            entries = json.load(f).get("plugins", {}).get(PLUGIN_KEY) or []
    except (OSError, ValueError, AttributeError):
        entries = []
    entries = [e for e in entries if isinstance(e, dict) and e.get("installPath")]
    user = [e for e in entries if e.get("scope") == "user"]
    pick = user or sorted(entries, key=lambda e: version_key(e.get("version", "")))[-1:]
    for entry in pick:
        path = os.path.join(entry["installPath"], GATE_REL)
        if os.path.isfile(path):
            return path
    cached = glob.glob(os.path.join(plugins, "cache", "cjs-plugins", "crew-gates", "*", GATE_REL))
    if cached:
        return max(cached, key=lambda p: version_key(p.split(os.sep)[-3]))
    raise Unavailable("no installed crew-gates context-budget-gate.py under " + plugins)


def load_gate(path):
    if not os.path.isfile(path):
        raise Unavailable("gate not found: " + path)
    sys.dont_write_bytecode = True  # never write __pycache__ into the plugin cache
    spec = importlib.util.spec_from_file_location("intake_budget_gate", path)
    gate = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(gate)
    except Exception as exc:  # the gate is an internal API: any failure is UNAVAILABLE
        raise Unavailable("cannot load gate %s: %s" % (path, exc))
    for name in ("recent_usage", "budget", "WARN_STEP"):
        if not hasattr(gate, name):
            raise Unavailable("gate %s has no %s" % (path, name))
    return gate


def find_transcript():
    override = os.environ.get("INTAKE_BUDGET_TRANSCRIPT")
    if override:
        return override if os.path.isfile(override) else None
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        return None
    hits = glob.glob(os.path.join(config_home(), "projects", "*", glob.escape(session) + ".jsonl"))
    return max(hits, key=os.path.getmtime) if hits else None


def from_transcript(gate, reasons):
    path = find_transcript()
    if not path:
        reasons.append("no transcript for this session")
        return None
    try:
        rows = gate.recent_usage(path, 1)
    except Exception as exc:
        reasons.append("transcript %s unreadable: %s" % (path, exc))
        return None
    if not rows:
        reasons.append("transcript %s has no usage record" % path)
        return None
    used, model = rows[0][0], rows[0][1]
    return used, model, "transcript"


def from_t3(reasons):
    thread = os.environ.get("T3CODE_THREAD_ID")
    if not thread:
        reasons.append("T3CODE_THREAD_ID unset")
        return None
    db = os.environ.get("INTAKE_BUDGET_DB") or os.path.expanduser("~/.t3/userdata/statev2.sqlite")
    if not os.path.isfile(db):
        reasons.append("no T3 state DB at " + db)
        return None
    uri = "file:" + urllib.parse.quote(os.path.abspath(db)) + "?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True)
        try:
            row = con.execute(USAGE_SQL, (thread,)).fetchone()
            try:
                mrow = con.execute(MODEL_SQL, (thread,)).fetchone()
            except sqlite3.Error:
                mrow = None
        finally:
            con.close()
    except sqlite3.Error as exc:
        reasons.append("T3 state DB %s: %s" % (db, exc))
        return None
    if not row or not isinstance(row[0], int) or isinstance(row[0], bool):
        reasons.append("no T3 contextUsage for thread " + thread)
        return None
    model = mrow[0] if mrow and isinstance(mrow[0], str) else ""
    return row[0], model, "t3"


def classify(gate, used, model):
    trigger, ceiling = gate.budget(model)
    if trigger == ceiling:  # zero-overrun row: the hook is silent below it, so warn early
        trigger = ceiling - gate.WARN_STEP
    if used >= ceiling:
        return "CEILING", trigger, ceiling
    if used >= trigger:
        return "TRIGGER", trigger, ceiling
    return "UNDER", trigger, ceiling


def main(argv):
    if argv in (["-h"], ["--help"]):
        print(__doc__.strip())
        return 0
    if argv:
        sys.stderr.write("intake-budget: usage: intake-budget.py (no arguments)\n")
        return 64
    reasons = []
    try:
        gate = load_gate(find_gate())
        reading = from_transcript(gate, reasons) or from_t3(reasons)
        if not reading:
            raise Unavailable("; ".join(reasons))
        used, model, source = reading
        status, trigger, ceiling = classify(gate, used, model)
    except Exception as exc:  # the gate and T3 schema are internal APIs: never a traceback
        print("intake-budget: UNAVAILABLE used - trigger - ceiling - model - source -")
        sys.stderr.write("intake-budget: %s\n" % exc)
        return EXIT["UNAVAILABLE"]
    print("intake-budget: %s used %d trigger %d ceiling %d model %s source %s"
          % (status, used, trigger, ceiling, model or "-", source))
    return EXIT[status]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
