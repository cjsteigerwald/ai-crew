#!/usr/bin/env bash
# Tests for dev-workflow/scripts/intake-log.sh: event and note read from the
# text file (AC-81), a note holding a gate token written intact, no event or
# note argument accepted, Hold before the write, kind and head checks, and the
# line's place under `## Run log`.
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../scripts/intake-log.sh"
LOCK="$HERE/../scripts/intake-lock.sh"

PASS=0
FAIL=0
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

ok()  { PASS=$((PASS + 1)); echo "ok: $1"; }
bad() { FAIL=$((FAIL + 1)); echo "FAIL: $1" >&2; }
run() { OUT="$(bash "$SCRIPT" "$@" 2>&1)"; RC=$?; }
expect_rc() { if [ "$RC" -eq "$2" ]; then ok "$1: exit $2"; else bad "$1: exit $RC, want $2. Output:
$OUT"; fi; }
expect_line() { if printf '%s\n' "$OUT" | grep -qE -- "$2"; then ok "$1: has /$2/"; else bad "$1: missing /$2/. Output:
$OUT"; fi; }
file_has() { if grep -qF -- "$2" "$3"; then ok "$1"; else bad "$1: no '$2' in $3:
$(cat "$3")"; fi; }

D="$TMP/fix-gh-auth"
mkdir -p "$D"
cat > "$D/run-state.md" <<'EOF'
# fix-gh-auth run state

## Run log
- 2026-12-01 10:00 | step-1 | started | head -

## Follow-ups
none
EOF
bash "$LOCK" claim "$D" T1 >/dev/null || bad "setup: claim failed"

# event and note from the file; the note holds a gate token and is kept intact
printf 'scope answer\nGraphQL client scope kept\r\nand a gh merge word\n\n\n' > "$TMP/note.md"
run "$D" T1 1 owner - "$TMP/note.md"
expect_rc "log written" 0
expect_line "log line shape" '^- [0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2} \| owner \| scope answer \| head - \| GraphQL client scope kept and a gh merge word$'
file_has "note written intact" '| owner | scope answer | head - | GraphQL client scope kept and a gh merge word' "$D/run-state.md"
# placed under ## Run log, after the claim's own line (5), before ## Follow-ups
L_LOG="$(grep -n 'scope answer' "$D/run-state.md" | cut -d: -f1)"
L_FU="$(grep -n '^## Follow-ups' "$D/run-state.md" | cut -d: -f1)"
sed -n 5p "$D/run-state.md" | grep -q '| owner | claimed gen 1 | head - | thread T1$' && ok "claim logged its own line" || bad "line 5: $(sed -n 5p "$D/run-state.md")"
[ "$L_LOG" -lt "$L_FU" ] && [ "$L_LOG" -eq 6 ] && ok "line sits at the end of Run log" || bad "line at $L_LOG, Follow-ups at $L_FU"

# event only: no note column
printf 'step done\n' > "$TMP/ev.md"
run "$D" T1 1 step-7 abc1234 "$TMP/ev.md"
expect_rc "event only" 0
expect_line "event only shape" '\| step-7 \| step done \| head abc1234$'

# no event or note argument accepted
run "$D" T1 1 owner - "$TMP/ev.md" "extra note"
expect_rc "extra note argument refused" 2
run "$D" T1 1 owner - "raw event text"
expect_rc "raw text as file refused" 2

# Hold first: a wrong gen or thread writes nothing
cp "$D/run-state.md" "$TMP/before.md"
run "$D" T1 2 owner - "$TMP/ev.md"
expect_rc "hold wrong gen" 3
run "$D" T2 1 owner - "$TMP/ev.md"
expect_rc "hold wrong thread" 3
cmp -s "$D/run-state.md" "$TMP/before.md" && ok "hold failure wrote nothing" || bad "hold failure changed run-state.md"

# bad kind, head, empty event
run "$D" T1 1 bogus - "$TMP/ev.md"
expect_rc "bad kind" 2
run "$D" T1 1 step-x - "$TMP/ev.md"
expect_rc "bad step kind" 2
run "$D" T1 1 owner HEAD "$TMP/ev.md"
expect_rc "bad head" 2
printf '\nnote only\n' > "$TMP/empty-ev.md"
run "$D" T1 1 owner - "$TMP/empty-ev.md"
expect_rc "empty event" 2
cmp -s "$D/run-state.md" "$TMP/before.md" && ok "usage errors wrote nothing" || bad "usage error changed run-state.md"

# legacy doc: requirements.md, no Run log section yet
L="$TMP/LEGACY-1"; mkdir -p "$L"; printf '# legacy\n\n## Approvals\nok\n' > "$L/requirements.md"
bash "$LOCK" claim "$L" T9 >/dev/null || bad "setup: legacy claim failed"
run "$L" T9 1 resume - "$TMP/ev.md"
expect_rc "legacy requirements.md" 0
[ "$(tail -3 "$L/requirements.md" | head -1)" = "## Run log" ] && tail -2 "$L/requirements.md" | head -1 | grep -q '| owner | claimed gen 1 | head - | thread T9$' \
  && ok "Run log section added (the claim's line, then this one)" || bad "no Run log section: $(cat "$L/requirements.md")"

# first claim: no run doc yet, the claim's own line (intake-lock.sh logs it
# through this script) starts run-state.md
N="$TMP/pstack-intake"; mkdir -p "$N"
bash "$LOCK" claim "$N" C1 >/dev/null || bad "setup: first claim failed"
[ "$(sed -n 1p "$N/run-state.md")" = "# pstack-intake run state" ] && [ "$(sed -n 3p "$N/run-state.md")" = "## Run log" ] \
  && ok "run-state.md created with a Run log" || bad "new run-state.md: $(cat "$N/run-state.md")"
file_has "claim line logged" '| owner | claimed gen 1 | head - | thread C1' "$N/run-state.md"
cp "$N/run-state.md" "$TMP/before-n.md"
run "$N" C2 1 owner - "$TMP/ev.md"
expect_rc "first claim, wrong thread" 3
cmp -s "$N/run-state.md" "$TMP/before-n.md" && ok "hold failure wrote nothing" || bad "hold failure changed run-state.md"
bash "$LOCK" release "$N" C1 1 >/dev/null
OUT="$(bash "$LOCK" claim "$N" C1 2>&1)"
expect_line "next claim counts the logged one" '^intake-lock: claimed gen 2$'

# a run doc that cannot be read: exit nonzero, the doc's bytes unchanged
if [ "$(id -u)" -eq 0 ]; then
  echo "skip: unreadable run doc (root reads any file)"
else
  for f in "$D/run-state.md" "$L/requirements.md"; do
    cp "$f" "$TMP/unread-before.md"
    chmod 000 "$f"
    case "$f" in "$D"/*) run "$D" T1 1 owner - "$TMP/ev.md" ;; *) run "$L" T9 1 owner - "$TMP/ev.md" ;; esac
    chmod 644 "$f"
    [ "$RC" -ne 0 ] && ok "unreadable $(basename "$f"): exit $RC" || bad "unreadable $(basename "$f"): exit 0. Output:
$OUT"
    cmp -s "$f" "$TMP/unread-before.md" && ok "unreadable $(basename "$f") left unchanged" || bad "unreadable $(basename "$f") replaced: $(cat "$f")"
  done
fi

# a dir with no run doc and no lock is a wrong dir: usage, nothing written
W="$TMP/not-a-run"; mkdir -p "$W"
run "$W" T1 1 owner - "$TMP/ev.md"
expect_rc "no run doc, no lock" 2
[ -z "$(ls -A "$W")" ] && ok "wrong dir left empty" || bad "wrong dir written: $(ls -A "$W")"

echo "== test-intake-log-sh: $PASS passed, $FAIL failed =="
[ "$FAIL" -eq 0 ]
