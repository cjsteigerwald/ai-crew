#!/usr/bin/env bash
# Tests for dev-workflow/scripts/intake-budget.py (AC-31, AC-32, AC-71): status,
# numbers and exit code per gate row (DEFAULT row TRIGGER at the trigger; the
# zero-overrun row TRIGGER at trigger - WARN_STEP and CEILING at the ceiling, two
# assertions, G4), unknown model -> DEFAULT_BUDGET, transcript found by session id,
# T3 fallback, UNAVAILABLE, gate lookup through installed_plugins.json, and a
# read-only DB connection that works on a 0444 file in a 0555 directory.
# HOME and CLAUDE_CONFIG_DIR point into a temp dir: the real ~/.t3 is never read.
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../scripts/intake-budget.py"
FIX="$HERE/fixtures/intake-budget"
FIX_GATE="$FIX/hooks/context-budget-gate.py"
REAL_GATE="$HERE/../../crew-gates/hooks/context-budget-gate.py"

PASS=0
FAIL=0
TMP="$(mktemp -d)"
trap 'chmod -R u+w "$TMP" 2>/dev/null; rm -rf "$TMP"' EXIT

ok()  { PASS=$((PASS + 1)); echo "ok: $1"; }
bad() { FAIL=$((FAIL + 1)); echo "FAIL: $1" >&2; }
# run: every case starts from a clean env; set overrides as VAR=value args. OUT is
# stdout; stderr (the UNAVAILABLE reason) goes to $TMP/err.
run() {
  OUT="$(env -u CLAUDE_CODE_SESSION_ID -u T3CODE_THREAD_ID -u INTAKE_BUDGET_GATE \
    -u INTAKE_BUDGET_TRANSCRIPT -u INTAKE_BUDGET_DB \
    HOME="$TMP/home" CLAUDE_CONFIG_DIR="$TMP/config" "$@" python3 "$SCRIPT" 2>"$TMP/err")"
  RC=$?
}
expect() {  # name rc exact-stdout
  if [ "$RC" -eq "$2" ] && [ "$OUT" = "$3" ]; then ok "$1"; else bad "$1: exit $RC (want $2). Output:
$OUT
stderr: $(cat "$TMP/err")
want: $3"; fi
}

mkdir -p "$TMP/home" "$TMP/config"

# transcript <file> <model> <used>: one user record, then one assistant record whose
# usage sums to <used>.
transcript() {
  printf '%s\n' '{"type":"user","message":{"role":"user","content":"hi"}}' > "$1"
  printf '{"type":"assistant","isSidechain":false,"message":{"id":"msg_1","model":"%s","usage":{"input_tokens":%d,"cache_read_input_tokens":0,"cache_creation_input_tokens":0,"output_tokens":0}}}\n' "$2" "$3" >> "$1"
}

# db <file> <thread> <used> <model>: a T3 state DB with the two tables the script reads.
db() {
  python3 - "$1" "$2" "$3" "$4" <<'EOF'
import json, sqlite3, sys
path, thread, used, model = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
con = sqlite3.connect(path)
con.execute("create table orchestration_v2_projection_provider_threads (provider_thread_id text primary key, thread_id text, updated_at text not null, payload_json text not null)")
con.execute("create table orchestration_v2_projection_threads (thread_id text primary key, payload_json text not null)")
rows = [("p-old", thread, "2026-12-01T00:00:00Z", {"contextUsage": {"usedTokens": 1, "maxTokens": 1000000}}),
        ("p-new", thread, "2026-12-02T00:00:00Z", {"contextUsage": {"usedTokens": used, "maxTokens": 1000000}}),
        ("p-none", thread, "2026-12-03T00:00:00Z", {"driver": "claudeAgent"}),
        ("p-other", "other", "2026-12-04T00:00:00Z", {"contextUsage": {"usedTokens": 999999, "maxTokens": 1000000}})]
for pid, tid, at, payload in rows:
    con.execute("insert into orchestration_v2_projection_provider_threads values (?,?,?,?)", (pid, tid, at, json.dumps(payload)))
con.execute("insert into orchestration_v2_projection_threads values (?,?)", (thread, json.dumps({"modelSelection": {"model": model}})))
con.commit()
con.close()
EOF
}

G="INTAKE_BUDGET_GATE=$FIX_GATE"
T="$TMP/t.jsonl"
L="intake-budget:"

# --- DEFAULT row (1M-window model): trigger 200000, ceiling 300000 ---
transcript "$T" claude-opus-5-5 150000
run "$G" INTAKE_BUDGET_TRANSCRIPT="$T"
expect "DEFAULT row under" 0 "$L UNDER used 150000 trigger 200000 ceiling 300000 model claude-opus-5-5 source transcript"
transcript "$T" claude-opus-5-5 199999
run "$G" INTAKE_BUDGET_TRANSCRIPT="$T"
expect "DEFAULT row one below the trigger" 0 "$L UNDER used 199999 trigger 200000 ceiling 300000 model claude-opus-5-5 source transcript"
transcript "$T" claude-opus-5-5 200000
run "$G" INTAKE_BUDGET_TRANSCRIPT="$T"
expect "DEFAULT row TRIGGER at the trigger" 1 "$L TRIGGER used 200000 trigger 200000 ceiling 300000 model claude-opus-5-5 source transcript"
transcript "$T" claude-opus-5-5 300000
run "$G" INTAKE_BUDGET_TRANSCRIPT="$T"
expect "DEFAULT row CEILING at the ceiling" 3 "$L CEILING used 300000 trigger 200000 ceiling 300000 model claude-opus-5-5 source transcript"

# --- zero-overrun row (haiku-5: trigger = ceiling = 100000): early trigger 90000 ---
transcript "$T" claude-haiku-5-5 89999
run "$G" INTAKE_BUDGET_TRANSCRIPT="$T"
expect "zero-overrun row one below the early trigger" 0 "$L UNDER used 89999 trigger 90000 ceiling 100000 model claude-haiku-5-5 source transcript"
transcript "$T" claude-haiku-5-5 90000
run "$G" INTAKE_BUDGET_TRANSCRIPT="$T"
expect "zero-overrun row TRIGGER at trigger - WARN_STEP (assertion 1)" 1 "$L TRIGGER used 90000 trigger 90000 ceiling 100000 model claude-haiku-5-5 source transcript"
transcript "$T" claude-haiku-5-5 100000
run "$G" INTAKE_BUDGET_TRANSCRIPT="$T"
expect "zero-overrun row CEILING at the ceiling (assertion 2)" 3 "$L CEILING used 100000 trigger 90000 ceiling 100000 model claude-haiku-5-5 source transcript"

# --- unknown model -> DEFAULT_BUDGET ---
transcript "$T" some-future-model 250000
run "$G" INTAKE_BUDGET_TRANSCRIPT="$T"
expect "unknown model uses DEFAULT_BUDGET" 1 "$L TRIGGER used 250000 trigger 200000 ceiling 300000 model some-future-model source transcript"

# --- transcript located by CLAUDE_CODE_SESSION_ID under <config>/projects/*/ ---
mkdir -p "$TMP/config/projects/-some-project"
transcript "$TMP/config/projects/-some-project/sess-1.jsonl" claude-opus-5-5 120000
run "$G" CLAUDE_CODE_SESSION_ID=sess-1
expect "transcript found by session id" 0 "$L UNDER used 120000 trigger 200000 ceiling 300000 model claude-opus-5-5 source transcript"

# --- no transcript -> T3 source (newest contextUsage row of this thread, its model) ---
mkdir -p "$TMP/t3"
db "$TMP/t3/state.sqlite" thread-a 210000 claude-opus-5-5
run "$G" CLAUDE_CODE_SESSION_ID=no-such-session T3CODE_THREAD_ID=thread-a INTAKE_BUDGET_DB="$TMP/t3/state.sqlite"
expect "no transcript falls back to T3" 1 "$L TRIGGER used 210000 trigger 200000 ceiling 300000 model claude-opus-5-5 source t3"
db "$TMP/t3/haiku.sqlite" thread-h 100000 claude-haiku-5-5
run "$G" T3CODE_THREAD_ID=thread-h INTAKE_BUDGET_DB="$TMP/t3/haiku.sqlite"
expect "T3 source uses the thread's model row" 3 "$L CEILING used 100000 trigger 90000 ceiling 100000 model claude-haiku-5-5 source t3"
printf '%s\n' '{"type":"user","message":{"role":"user","content":"hi"}}' > "$TMP/empty.jsonl"
run "$G" INTAKE_BUDGET_TRANSCRIPT="$TMP/empty.jsonl" T3CODE_THREAD_ID=thread-a INTAKE_BUDGET_DB="$TMP/t3/state.sqlite"
expect "transcript with no usage record falls back to T3" 1 "$L TRIGGER used 210000 trigger 200000 ceiling 300000 model claude-opus-5-5 source t3"

# --- neither -> UNAVAILABLE, exit 2 ---
UNAV="$L UNAVAILABLE used - trigger - ceiling - model - source -"
run "$G" CLAUDE_CODE_SESSION_ID=no-such-session T3CODE_THREAD_ID=thread-a INTAKE_BUDGET_DB="$TMP/t3/missing.sqlite"
expect "no transcript and no DB: UNAVAILABLE" 2 "$UNAV"
run "$G" T3CODE_THREAD_ID=thread-unknown INTAKE_BUDGET_DB="$TMP/t3/state.sqlite"
expect "DB without this thread: UNAVAILABLE" 2 "$UNAV"
run "$G"
expect "no session id, no thread id: UNAVAILABLE" 2 "$UNAV"
run INTAKE_BUDGET_GATE="$TMP/nope.py" INTAKE_BUDGET_TRANSCRIPT="$T"
expect "gate missing: UNAVAILABLE" 2 "$UNAV"
run INTAKE_BUDGET_TRANSCRIPT="$T"
expect "no installed gate under the config home: UNAVAILABLE" 2 "$UNAV"

# --- DB opened read-only ---
if grep -qF 'mode=ro' "$SCRIPT"; then ok "DB connect URI has mode=ro"; else bad "no mode=ro in $SCRIPT"; fi
mkdir -p "$TMP/ro"
db "$TMP/ro/state.sqlite" thread-r 50000 claude-opus-5-5
chmod 0444 "$TMP/ro/state.sqlite"
chmod 0555 "$TMP/ro"
run "$G" T3CODE_THREAD_ID=thread-r INTAKE_BUDGET_DB="$TMP/ro/state.sqlite"
expect "0444 DB in a 0555 dir reads" 0 "$L UNDER used 50000 trigger 200000 ceiling 300000 model claude-opus-5-5 source t3"
chmod 0755 "$TMP/ro"

# --- gate located through <config>/plugins/installed_plugins.json ---
P="$TMP/config/plugins"
mkdir -p "$P/cache/cjs-plugins/crew-gates/0.0.1/hooks"
cp "$FIX_GATE" "$P/cache/cjs-plugins/crew-gates/0.0.1/hooks/"
cat > "$P/installed_plugins.json" <<EOF
{"version": 2, "plugins": {"crew-gates@cjs-plugins": [
  {"scope": "project", "installPath": "$TMP/no-such-dir", "version": "9.9.9"},
  {"scope": "user", "installPath": "$FIX", "version": "0.1.13"}]}}
EOF
transcript "$T" claude-opus-5-5 150000
run INTAKE_BUDGET_TRANSCRIPT="$T"
expect "gate from the user-scope installPath" 0 "$L UNDER used 150000 trigger 200000 ceiling 300000 model claude-opus-5-5 source transcript"
printf '%s\n' '{"version": 2, "plugins": {}}' > "$P/installed_plugins.json"
run INTAKE_BUDGET_TRANSCRIPT="$T"
expect "gate from the plugins cache when no install entry" 0 "$L UNDER used 150000 trigger 200000 ceiling 300000 model claude-opus-5-5 source transcript"

# --- usage ---
OUT="$(python3 "$SCRIPT" extra 2>&1)"; RC=$?
if [ "$RC" -eq 64 ]; then ok "an argument is a usage error (64)"; else bad "argument: exit $RC, want 64: $OUT"; fi

# --- the real gate in this repo: its recent_usage reads a Claude Code transcript ---
if [ -f "$REAL_GATE" ]; then
  R="$TMP/real.jsonl"
  {
    printf '%s\n' '{"type":"assistant","isSidechain":false,"message":{"id":"m1","model":"claude-opus-5-5","usage":{"input_tokens":10,"cache_read_input_tokens":100000,"cache_creation_input_tokens":2000,"output_tokens":500}}}'
    printf '%s\n' '{"type":"assistant","isSidechain":false,"message":{"id":"m2","model":"claude-opus-5-5","usage":{"input_tokens":20,"cache_read_input_tokens":200000,"cache_creation_input_tokens":3000,"output_tokens":700}}}'
    printf '%s\n' '{"type":"assistant","isSidechain":true,"message":{"id":"s1","model":"claude-haiku-5-5","usage":{"input_tokens":5,"output_tokens":5}}}'
    printf '%s\n' '{"type":"assistant","isSidechain":false,"message":{"id":"x","model":"<synthetic>","usage":{"input_tokens":0,"output_tokens":0}}}'
  } > "$R"
  run INTAKE_BUDGET_GATE="$REAL_GATE" INTAKE_BUDGET_TRANSCRIPT="$R"
  if [ "$RC" -le 3 ] && printf '%s\n' "$OUT" | grep -qE "^$L (UNDER|TRIGGER|CEILING) used 203720 trigger [0-9]+ ceiling [0-9]+ model claude-opus-5-5 source transcript$"; then
    ok "real gate: newest main-chain usage, sidechain and <synthetic> skipped"
  else
    bad "real gate: exit $RC. Output:
$OUT
stderr: $(cat "$TMP/err")"
  fi
else
  echo "skip: real gate not at $REAL_GATE"
fi

echo "== test-intake-budget-sh: $PASS passed, $FAIL failed =="
[ "$FAIL" -eq 0 ]
