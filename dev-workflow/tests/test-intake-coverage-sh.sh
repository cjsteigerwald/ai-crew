#!/usr/bin/env bash
# Tests for dev-workflow/scripts/intake-coverage.sh: a passing plan, an active
# AC in two slices, an active AC in none, a deferred and a dropped AC in a slice,
# a slice with no Verification block, an incomplete Verification block, an AC
# its slice's AC map does not name, an AC map naming another slice's AC, an
# unknown AC id, multi-line AC maps, an escaped pipe in the Text cell, the
# Disposition column read by header position, CRLF files, AC ranges (spaced
# hyphens included), AC ids inside proof paths that are not criterion
# references, UTF-8 text next to AC ids under a UTF-8 locale, and usage errors.
#
# Every case writes its files under a temp dir.
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../scripts/intake-coverage.sh"

PASS=0
FAIL=0
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

ok()  { PASS=$((PASS + 1)); echo "ok: $1"; }
bad() { FAIL=$((FAIL + 1)); echo "FAIL: $1" >&2; }

REQ="$TMP/requirements.md"
PLAN="$TMP/plan.md"

cat > "$REQ" <<'EOF'
# demo-key: Demo

## Scope
- AC-9 is mentioned in prose and is not a row.

## Acceptance criteria
| Id | Text | Disposition | Verification method |
|---|---|---|---|
| AC-1 | Given a, when b, then c | active | automated: `make test \| grep ok` |
| AC-2 | Given d, when e, then f | active | manual by user |
| AC-3 | Given g, when h, then i | deferred (user) 2026-12-01 | post-merge |
| AC-4 | Given j, when k, then l | dropped | automated: `true` |

## Decision log
- none
EOF

# slice <id> <ac line> <ac map line> — a slice with a full Verification block.
slice() {
  printf '## %s: goal\n- AC: %s\n- Files: `a.sh`\n- Tests paths: none\n\n### Verification\n- Tests: t.sh: proves it\n- Live check: run a; pass when ok\n- Perf: n/a: tiny\n- AC map: %s\n\n' "$1" "$2" "$3"
}

plan() { { echo "# demo-key plan"; echo; cat; echo "## Coverage check"; echo "AC-1, AC-2: pass"; } > "$PLAN"; }

run() { OUT="$(bash "$SCRIPT" "$@" 2>&1)"; RC=$?; }

expect() { # expect <name> <rc> <first-line regex>
  if [ "$RC" -eq "$2" ] && printf '%s\n' "$OUT" | head -1 | grep -Eq "$3"; then ok "$1"
  else bad "$1: want rc $2 and /$3/, got rc $RC: $OUT"; fi
}

has_line() { # has_line <name> <regex>
  if printf '%s\n' "$OUT" | grep -Eq "$2"; then ok "$1"; else bad "$1: no /$2/ in: $OUT"; fi
}

{ slice S1 "AC-1" "AC-1: t.sh (automated)"; slice S2 "AC-2" "AC-2: live check (manual by user)"; } | plan
run "$REQ" "$PLAN"
expect "passing plan" 0 '^intake-coverage: PASS 0 problems$'

{ slice S1 "AC-1, AC-2" "AC-1: t.sh (automated); AC-2: live check (manual by user)"; } | plan
run "$REQ" "$PLAN"
expect "one slice with both AC passes" 0 '^intake-coverage: PASS 0 problems$'

{ printf '## S1: goal\n- AC: AC-1, AC-2\n\n### Verification\n- Tests: t.sh\n- Live check: x; pass when y\n- Perf: n/a: tiny\n- AC map:\n  - AC-1: t.sh (automated)\n  - AC-2: live check (manual by user)\n\n'; } | plan
run "$REQ" "$PLAN"
expect "multi-line AC map passes" 0 '^intake-coverage: PASS 0 problems$'

{ slice S1 "AC-1" "AC-1: t.sh (automated)"; slice S2 "AC-1, AC-2" "AC-1: t (automated); AC-2: l (manual by user)"; } | plan
run "$REQ" "$PLAN"
expect "AC in two slices fails" 1 '^intake-coverage: FAIL 1 problems$'
has_line "names the two slices" '^FAIL MULTI_SLICE AC-1 in S1, S2$'

{ slice S1 "AC-1" "AC-1: t.sh (automated)"; } | plan
run "$REQ" "$PLAN"
expect "active AC in no slice fails" 1 '^intake-coverage: FAIL 1 problems$'
has_line "names the unplanned AC" '^FAIL UNPLANNED AC-2$'

{ slice S1 "AC-1, AC-3" "AC-1: t.sh (automated); AC-3: x (post-merge)"; slice S2 "AC-2, AC-4" "AC-2: l (manual by user); AC-4: y (automated)"; } | plan
run "$REQ" "$PLAN"
expect "deferred and dropped AC in slices fail" 1 '^intake-coverage: FAIL 2 problems$'
has_line "names the deferred AC" '^FAIL INACTIVE AC-3 \(deferred\) in S1$'
has_line "names the dropped AC" '^FAIL INACTIVE AC-4 \(dropped\) in S2$'

{ printf '## S1: goal\n- AC: AC-1\n- Files: `a.sh`\n\n'; slice S2 "AC-2" "AC-2: l (manual by user)"; } | plan
run "$REQ" "$PLAN"
expect "slice without Verification fails" 1 '^intake-coverage: FAIL'
has_line "names the slice without Verification" '^FAIL NO_VERIFICATION S1$'
has_line "its AC is unmapped too" '^FAIL UNMAPPED AC-1 in S1$'

{ printf '## S1: goal\n- AC: AC-1, AC-2\n\n### Verification\n- Tests: t.sh\n- AC map: AC-1: t.sh (automated); AC-2: t.sh (automated)\n\n'; } | plan
run "$REQ" "$PLAN"
expect "incomplete Verification fails" 1 '^intake-coverage: FAIL 2 problems$'
has_line "names the missing Live check" '^FAIL INCOMPLETE S1 missing Live check$'
has_line "names the missing Perf" '^FAIL INCOMPLETE S1 missing Perf$'

{ slice S1 "AC-1" "t.sh proves the change (automated)"; slice S2 "AC-2" "AC-2: l (manual by user)"; } | plan
run "$REQ" "$PLAN"
expect "AC not named in AC map fails" 1 '^intake-coverage: FAIL 1 problems$'
has_line "names the unmapped AC" '^FAIL UNMAPPED AC-1 in S1$'

{ slice S1 "AC-1" "AC-1: t (automated); AC-2: l (manual by user)"; slice S2 "AC-2" "AC-2: l (manual by user)"; } | plan
run "$REQ" "$PLAN"
expect "AC map naming another slice's AC fails" 1 '^intake-coverage: FAIL 1 problems$'
has_line "names the AC outside its slice" '^FAIL MAP_OUTSIDE AC-2 in S1$'

{ slice S1 "AC-1, AC-12" "AC-1: t (automated); AC-12: x (automated)"; slice S2 "AC-2" "AC-2: l (manual by user)"; } | plan
run "$REQ" "$PLAN"
expect "unknown AC id fails" 1 '^intake-coverage: FAIL 1 problems$'
has_line "names the unknown AC" '^FAIL UNKNOWN AC-12 in S1$'

{ printf '## S1: goal\n- Files: `a.sh`\n\n### Verification\n- Tests: t\n- Live check: x\n- Perf: n/a\n- AC map: AC-1: t (automated)\n\n'; slice S2 "AC-1, AC-2" "AC-1: t (automated); AC-2: l (manual by user)"; } | plan
run "$REQ" "$PLAN"
expect "slice with no AC line fails" 1 '^intake-coverage: FAIL'
has_line "names the slice with no AC line" '^FAIL NO_AC_LINE S1$'

{ slice S1 "AC-1" "AC-1: t (automated)"; slice S1 "AC-2" "AC-2: l (manual by user)"; } | plan
run "$REQ" "$PLAN"
expect "duplicate slice id fails" 1 '^intake-coverage: FAIL'
has_line "names the duplicate slice" '^FAIL DUPLICATE S1$'

cp "$REQ" "$TMP/req-nodisp.md"
printf '| AC-5 | Given m, when n, then o | | manual by user |\n' > "$TMP/row"
awk -v row="$(cat "$TMP/row")" '{ print } /^\| AC-4 /{ print row }' "$REQ" > "$TMP/req-nodisp.md"
{ slice S1 "AC-1" "AC-1: t (automated)"; slice S2 "AC-2" "AC-2: l (manual by user)"; } | plan
run "$TMP/req-nodisp.md" "$PLAN"
expect "AC row without disposition fails" 1 '^intake-coverage: FAIL 1 problems$'
has_line "names the AC with no disposition" '^FAIL NO_DISPOSITION AC-5$'

# Escaped pipes in the Text cell are text: they never shift the Disposition.
awk '{ print } /^\| AC-4 /{ print "| AC-6 | Given active \\| dropped, when p, then q | active | manual by user |" }' "$REQ" > "$TMP/req-pipe.md"
grep -q 'active \\| dropped' "$TMP/req-pipe.md" || bad "fixture lacks the escaped pipe"
{ slice S1 "AC-1" "AC-1: t (automated)"; slice S2 "AC-2" "AC-2: l (manual by user)"; } | plan
run "$TMP/req-pipe.md" "$PLAN"
expect "escaped pipe in Text: active AC missing from plan fails" 1 '^intake-coverage: FAIL 1 problems$'
has_line "names the unplanned AC with an escaped pipe" '^FAIL UNPLANNED AC-6$'
{ slice S1 "AC-1" "AC-1: t (automated)"; slice S2 "AC-2, AC-6" "AC-2: l (manual by user); AC-6: l (manual by user)"; } | plan
run "$TMP/req-pipe.md" "$PLAN"
expect "escaped pipe in Text: planned AC passes" 0 '^intake-coverage: PASS 0 problems$'

# The Disposition column is found by its header, wherever it sits.
printf '## Acceptance criteria
| Id | Disposition | Text | Verification method |
|---|---|---|---|
| AC-1 | active | Given a, when b, then dropped | automated |
| AC-2 | dropped | Given active, when e, then f | manual by user |
' > "$TMP/req-cols.md"
{ slice S1 "AC-1" "AC-1: t (automated)"; } | plan
run "$TMP/req-cols.md" "$PLAN"
expect "Disposition read by header position" 0 '^intake-coverage: PASS 0 problems$'
printf '## Acceptance criteria
| Id | Text | State |
|---|---|---|
| AC-1 | Given a | active |
' > "$TMP/req-nohdr.md"
run "$TMP/req-nohdr.md" "$PLAN"
expect "no Disposition column is a usage error" 2 '^intake-coverage: no Disposition column'

# CRLF files read the same as LF files.
sed 's/$/\r/' "$REQ" > "$TMP/req-crlf.md"
{ slice S1 "AC-1" "AC-1: t.sh (automated)"; slice S2 "AC-2" "AC-2: live check (manual by user)"; } | plan
sed 's/$/\r/' "$PLAN" > "$TMP/plan-crlf.md"
grep -q "$(printf '\r')" "$TMP/plan-crlf.md" || bad "CRLF fixture has no CR"
run "$TMP/req-crlf.md" "$TMP/plan-crlf.md"
expect "CRLF requirements and plan pass" 0 '^intake-coverage: PASS 0 problems$'

# AC ranges are refused, not read as their two ends.
{ slice S1 "AC-1..AC-2" "AC-1: t (automated); AC-2: l (manual by user)"; } | plan
run "$REQ" "$PLAN"
expect "AC range in the AC line fails" 1 '^intake-coverage: FAIL'
has_line "names the range" '^FAIL RANGE AC-1\.\.AC-2 in S1$'
{ slice S1 "AC-1, AC-2" "AC-1–AC-2: t (automated)"; } | plan
run "$REQ" "$PLAN"
expect "AC range in the AC map fails" 1 '^intake-coverage: FAIL'
has_line "names the en-dash range" '^FAIL RANGE AC-1–AC-2 in S1$'
{ slice S1 "AC-1-2" "AC-1: t (automated); AC-2: l (manual by user)"; } | plan
run "$REQ" "$PLAN"
has_line "names the hyphen range" '^FAIL RANGE AC-1-2 in S1$'
{ slice S1 "AC-1 - AC-2" "AC-1: t (automated); AC-2: l (manual by user)"; } | plan
run "$REQ" "$PLAN"
expect "spaced hyphen range fails" 1 '^intake-coverage: FAIL'
has_line "names the spaced hyphen range" '^FAIL RANGE AC-1 - AC-2 in S1$'
{ slice S1 "AC-1, AC-2" "AC-1- AC-2: t (automated)"; } | plan
run "$REQ" "$PLAN"
expect "hyphen range with a space after fails" 1 '^intake-coverage: FAIL'
has_line "names the hyphen range with a space after" '^FAIL RANGE AC-1- AC-2 in S1$'

# AC ids inside a proof command or path are not criterion references.
printf '## Acceptance criteria\n| Id | Text | Disposition |\n|---|---|---|\n| AC-1 | Given a | active |\n' > "$TMP/req-one.md"
{ slice S1 "AC-1" "AC-1: ./tests/AC-1-2026.sh (automated)"; } | plan
run "$TMP/req-one.md" "$PLAN"
expect "a proof path holding AC-1-2026 passes" 0 '^intake-coverage: PASS 0 problems$'
{ slice S1 "AC-1" "AC-1: tests/AC-2.sh and AC-1-3.bats (automated)"; } | plan
run "$TMP/req-one.md" "$PLAN"
expect "ids inside file names are neither mapped nor ranges" 0 '^intake-coverage: PASS 0 problems$'

# UTF-8 text next to an id: macOS awk under a UTF-8 locale fails on a byte cut
# from a multibyte character unless the script scans bytes (LC_ALL=C).
if locale -a 2>/dev/null | grep -qix 'en_US.UTF-8'; then
  { slice S1 "“AC-1”" "AC-1: t — “ok” (automated)"; } | plan
  OUT="$(LC_ALL=en_US.UTF-8 bash "$SCRIPT" "$TMP/req-one.md" "$PLAN" 2>&1)"; RC=$?
  expect "curly quotes around an id pass under en_US.UTF-8" 0 '^intake-coverage: PASS 0 problems$'
  { slice S1 "“AC-1”, AC-2" "AC-1: t (automated)"; } | plan
  OUT="$(LC_ALL=en_US.UTF-8 bash "$SCRIPT" "$TMP/req-one.md" "$PLAN" 2>&1)"; RC=$?
  expect "UTF-8 text still reports problems under en_US.UTF-8" 1 '^intake-coverage: FAIL 1 problems$'
  has_line "names the unknown id next to UTF-8 text" '^FAIL UNKNOWN AC-2 in S1$'
  { slice S1 "AC-1–AC-2" "AC-1: t (automated)"; } | plan
  OUT="$(LC_ALL=en_US.UTF-8 bash "$SCRIPT" "$TMP/req-one.md" "$PLAN" 2>&1)"; RC=$?
  has_line "an en dash range is still a range under en_US.UTF-8" '^FAIL RANGE AC-1–AC-2 in S1$'
else
  echo "skip: UTF-8 cases (no en_US.UTF-8 locale)"
fi

run
expect "usage no args" 2 '^usage: '
run "$REQ" "$TMP/nope.md"
expect "usage missing plan" 2 '^usage: '
printf '# plan\n\nno slices\n' > "$PLAN"
run "$REQ" "$PLAN"
expect "usage no slices" 2 '^intake-coverage: no '
printf '# req\n\n## Acceptance criteria\nnone yet\n' > "$TMP/req-empty.md"
{ slice S1 "AC-1" "AC-1: t (automated)"; } | plan
run "$TMP/req-empty.md" "$PLAN"
expect "usage no AC rows" 2 '^intake-coverage: no AC rows'

# --- R7 unit sections (AC-18) ---------------------------------------------------
unit() { # unit <id> <ac map> [omit-label]
  printf '## %s. goal\n- [ ] Depends on: none.\n- [ ] Files: `a.sh`\n' "$1"
  [ "${3:-}" = Unit ] || printf -- '- [ ] Unit: t.sh\n'
  [ "${3:-}" = Live ] || printf -- '- [x] Live: run a; pass when ok\n'
  [ "${3:-}" = Perf ] || printf -- '- [ ] Perf: n/a\n'
  printf -- '- AC map: %s\n\n' "$2"
}
{ unit U1 "AC-1 (slug step)"; unit U2 "AC-2"; } | plan
run "$REQ" "$PLAN"
expect "r7 units pass" 0 '^intake-coverage: PASS 0 problems$'
{ unit U1 "AC-1, AC-2"; unit U2 "AC-2"; } | plan
run "$REQ" "$PLAN"
expect "r7 AC in two units" 1 '^intake-coverage: FAIL 1 problems$'
has_line "r7 AC in two units names both" '^FAIL MULTI_SLICE AC-2 in U1, U2$'
{ unit U1 "AC-1" Live; unit U2 "AC-2, AC-3"; } | plan
run "$REQ" "$PLAN"
expect "r7 missing Live and inactive AC" 1 '^intake-coverage: FAIL 2 problems$'
has_line "r7 missing Live" '^FAIL INCOMPLETE U1 missing Live$'
has_line "r7 inactive AC" '^FAIL INACTIVE AC-3 \(deferred\) in U2$'
{ unit U1 "AC-1"; } | plan
run "$REQ" "$PLAN"
has_line "r7 unplanned AC" '^FAIL UNPLANNED AC-2$'

# --- short packet: AC table + `## Files` as S1, one file for both arguments (AC-17)
PK="$TMP/packet.md"
printf '# demo-key approval packet\n\n## Acceptance criteria\n| Id | Text |\n|---|---|\n| AC-1 | the tool runs |\n| AC-2 | the doc says so |\n\n## Files\n- `src/a.sh`\n' > "$PK"
run "$PK" "$PK"
expect "packet passes" 0 '^intake-coverage: PASS 0 problems$'
printf '# demo-key approval packet\n\n## Acceptance criteria\n| Id | Text |\n|---|---|\n| AC-1 | the tool runs |\n' > "$PK"
run "$PK" "$PK"
expect "packet without Files is usage" 2 '^intake-coverage: no Disposition column'

echo "== test-intake-coverage-sh: $PASS passed, $FAIL failed =="
[ "$FAIL" -eq 0 ]
