#!/usr/bin/env bash
# Tests for dev-workflow/scripts/intake-entry.sh: one case per row of the §5a
# entry table (14, incl. 5a/5b), each crash point X-a..X-i with the crashed
# thread stopped (live) and gone, built with the real intake-lock.sh
# claim/release; self rows (never FORWARD <self>), --unresponsive recompute,
# confirmed/unconfirmed, titles only by file (AC-3, AC-58, AC-68, AC-81).
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../scripts/intake-entry.sh"
LOCK="$HERE/../scripts/intake-lock.sh"

PASS=0
FAIL=0
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

ok()  { PASS=$((PASS + 1)); echo "ok: $1"; }
bad() { FAIL=$((FAIL + 1)); echo "FAIL: $1" >&2; }

N=0
R=""
# fresh <intake-root>; prior claimed gen in the Run log (0 = none)
fresh() {
  N=$((N + 1)); R="$TMP/r$N/pstack-intake"; mkdir -p "$R"
  if [ "${1:-0}" -gt 0 ]; then
    printf '# Run\n\n## Run log\n- 2026-12-30 10:00 | owner | claimed gen %s | head - | thread x\n' "$1" > "$R/run-state.md"
  fi
}
claim()   { bash "$LOCK" claim "$R" "$1" >/dev/null || bad "setup: claim $1"; }
release() { bash "$LOCK" release "$R" "$1" "$2" >/dev/null || bad "setup: release $1 $2"; }
# coord <Current> <Generation> <State> <Successor-title|-> <Lock|->
coord() {
  {
    echo "# Coordinator"; echo "Current: $1"; echo "Generation: $2"; echo "State: $3"
    [ "$4" = "-" ] || echo "Successor-title: $4"
    [ "$5" = "-" ] || echo "Lock: $5"
    echo "Slug: fix-github-mrg-auth"; echo "Title: Fix gh merge auth"
  } > "$R/coordinator.md"
}
# titles: lines `<id> <title>` for the titles file
titles() { mkdir -p "$R/entry"; : > "$R/entry/titles.md"; for l in "$@"; do printf '%s\n' "$l" >> "$R/entry/titles.md"; done; }
# dec <case> <want> <self-id> <self title> [args...]
dec() {
  local name="$1" want="$2" self="$3" title="$4"; shift 4
  mkdir -p "$R/entry/$self"
  printf '%s\n' "$title" > "$R/entry/$self/self-title.md"
  local tf=""
  [ -f "$R/entry/titles.md" ] && tf="--titles-file $R/entry/titles.md"
  # shellcheck disable=SC2086
  OUT="$(bash "$SCRIPT" "$R" "$self" --self-title-file "$R/entry/$self/self-title.md" "$@" $tf 2>&1)"; RC=$?
  if [ "$RC" -eq 0 ] && [ "$OUT" = "$want" ]; then ok "$name: $want"; else bad "$name: got rc $RC '$OUT', want '$want'"; fi
}

P=thrP; S=thrS; E=thrE
PT='GraphQL migration'
ST='GraphQL migration (2)'

echo "-- entry table rows"
fresh; claim $P; coord $P 1 active - -
dec "row 1" "COORDINATOR" $P "$PT" --live $P
fresh 1; claim $S; coord $P 1 handing-off "$ST" released
dec "row 2" "RESUME S3" $S "$ST" --live $S
fresh; claim $P; coord $P 1 handing-off "$ST" "left-held gen 1"; titles "$S $ST"
dec "row 3 (unconfirmed)" "FORWARD $S unconfirmed" $P "$PT" --live $P $S
fresh; claim $P; coord $P 1 handing-off "$ST" released
dec "row 4 released" "RESUME H4" $P "$PT" --live $P
fresh; claim $P; coord $P 1 handing-off "$ST" "left-held gen 1"
dec "row 4 left-held" "RESUME H5" $P "$PT" --live $P
titles "$S $ST"
dec "row 4 left-held, found S unresponsive" "RESUME H5 delete $S" $P "$PT" --live $P $S --unresponsive $S
fresh; claim $P; coord $P 1 active - -
dec "row 5 (unconfirmed)" "FORWARD $P unconfirmed" $E "gh merge queue (1)" --live $P $E
fresh; claim $P; coord $P 1 handing-off "$ST" "left-held gen 1"
dec "row 5a" "RESUME S2" $S "$ST" --live $S --gone $P
titles "$S $ST"
dec "row 5b ceiling window (unconfirmed, never STALE)" "FORWARD $S unconfirmed" $E "gh merge queue (1)" --live $S $E --gone $P
dec "row 5b, S passed unresponsive -> row 6" "STALE $P 1" $E "gh merge queue (1)" --live $S $E --gone $P --unresponsive $S
fresh; claim $P; coord $P 1 active - -
dec "row 6" "STALE $P 1" $E "x" --live $E --gone $P
fresh; mkdir "$R/owner.lock"
dec "row 6 owner unknown" "STALE unknown unknown" $E "x" --live $E
fresh; coord $P 1 handing-off "$ST" released
dec "row 7" "CLAIM" $S "$ST" --live $S --gone $P
titles "$S $ST"
dec "row 8 (unconfirmed)" "FORWARD $S unconfirmed" $P "$PT" --live $P $S
dec "row 8 -> 9 with S unresponsive" "RESUME H5 delete $S" $P "$PT" --live $P $S --unresponsive $S
fresh; coord $P 1 handing-off "$ST" released
dec "row 9" "RESUME H5" $P "$PT" --live $P
titles "$S $ST"
dec "row 10 (confirmed)" "FORWARD $S confirmed" $E "x" --live $S $E --gone $P
fresh; coord $P 1 handing-off "$ST" released
dec "row 11 (confirmed)" "FORWARD $P confirmed" $E "x" --live $P $E
dec "row 11 unresponsive -> row 12" "CLAIM" $E "x" --live $P $E --unresponsive $P
fresh
dec "row 12 absent" "CLAIM" $E "x" --live $E
coord $P 1 active - -
dec "row 12 active, no lock" "CLAIM" $E "x" --live $E

echo "-- crash points (stopped = live, and gone)"
# X-a / X-b: P holds gen 1 (H1/H2 active; H3 handing-off released)
fresh; claim $P; coord $P 1 active - -
dec "X-a P stopped: entrant" "FORWARD $P unconfirmed" $E x --live $P $E
dec "X-a P stopped: P itself" "COORDINATOR" $P "$PT" --live $P
dec "X-a P gone: entrant" "STALE $P 1" $E x --live $E --gone $P
coord $P 1 handing-off "$ST" released
dec "X-b P stopped: P itself" "RESUME H4" $P "$PT" --live $P
dec "X-b P stopped: entrant" "FORWARD $P unconfirmed" $E x --live $P $E
dec "X-b P gone: entrant" "STALE $P 1" $E x --live $E --gone $P
# X-c / X-d: after H4 release, no successor
release $P 1
dec "X-c P stopped: P itself" "RESUME H5" $P "$PT" --live $P
dec "X-c P stopped: entrant" "FORWARD $P confirmed" $E x --live $P $E
dec "X-c P gone: entrant" "CLAIM" $E x --live $E --gone $P
dec "X-d launch failed, P stopped: P itself" "RESUME H5" $P "$PT" --live $P
dec "X-d P gone: entrant" "CLAIM" $E x --live $E --gone $P
# X-e / X-f: S launched (S1 running or crashed)
titles "$S $ST"
dec "X-e S live: entrant" "FORWARD $S confirmed" $E x --live $P $S $E
dec "X-e S itself (restarted after S1)" "CLAIM" $S "$ST" --live $S --gone $P
dec "X-f S gone, P live: P itself" "RESUME H5" $P "$PT" --live $P --gone $S
dec "X-f S gone, P live: entrant" "FORWARD $P confirmed" $E x --live $P $E --gone $S
dec "X-f S stopped, P live: P itself (P gets a prompt while S is in S1)" "FORWARD $S unconfirmed" $P "$PT" --live $P $S
dec "X-f S stopped, P gone: entrant" "FORWARD $S confirmed" $E x --live $S $E --gone $P
dec "X-f both gone: entrant" "CLAIM" $E x --live $E --gone $P $S
# X-g: S claimed gen 2, S3 not written
printf '# Run\n\n## Run log\n- 2026-12-30 10:00 | owner | claimed gen 1 | head - | thread x\n' > "$R/run-state.md"
claim $S
dec "X-g S stopped: S itself" "RESUME S3" $S "$ST" --live $S
dec "X-g S stopped: entrant" "FORWARD $S unconfirmed" $E x --live $S $E
dec "X-g S gone: entrant" "STALE $S 2" $E x --live $E --gone $S
# X-h / X-i: S3 written (and S4 mid-drain)
coord $S 2 active - -
for X in X-h X-i; do
  dec "$X S stopped: S itself" "COORDINATOR" $S "$ST" --live $S
  dec "$X S stopped: entrant" "FORWARD $S unconfirmed" $E x --live $S $E
  dec "$X S gone: entrant" "STALE $S 2" $E x --live $E --gone $S
done

echo "-- self and negative cases"
fresh; coord $P 1 handing-off "$ST" released
dec "self = Current, no lock, successor not live: never FORWARD self" "RESUME H5" $P "$PT" --live $P $E
titles "$S $ST"
dec "negative: handing-off, no lock, live successor: entrant gets FORWARD, never CLAIM" "FORWARD $S confirmed" $E x --live $S $E
dec "successor found but not in --live is not live" "FORWARD $P confirmed" $E x --live $P $E
titles "thrZ some other title"
dec "a live thread under another title is not the successor" "FORWARD $P confirmed" $E x --live $P $E thrZ

echo "-- titles only by file"
fresh
OUT="$(bash "$SCRIPT" "$R" $E --self-title 'gh merge queue (1)' --live $E 2>&1)"; RC=$?
[ "$RC" -eq 2 ] && ok "a raw --self-title argument is refused (exit 2)" || bad "raw title: rc $RC $OUT"
OUT="$(bash "$SCRIPT" "$R" $E --live $E 2>&1)"; RC=$?
[ "$RC" -eq 2 ] && ok "missing --self-title-file: exit 2" || bad "no self-title-file: rc $RC"

echo "intake-entry: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
