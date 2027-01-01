#!/usr/bin/env bash
# Tests for dev-workflow/scripts/intake-readback.sh: a formatted markdown
# comment confirms against its plain rendered read-back; an edited comment
# does not; whitespace and CRLF differences confirm; usage errors.
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../scripts/intake-readback.sh"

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

cat > "$TMP/written.md" <<'EOF'
## Status

- **Draft PR** opened: [#12](https://github.com/o/r/pull/12)
- Runs `make test` and _passes_

> Next: review
EOF
printf 'Status\r\nDraft PR opened: #12\r\nRuns make test and passes\r\n\r\nNext:   review\r\n' > "$TMP/plain.md"
run comment "$TMP/written.md" "$TMP/plain.md"
expect_rc "formatted comment vs plain read-back" 0
expect_line "confirmed line" '^intake-readback: CONFIRMED$'

printf 'Status\nDraft PR opened: #13\nRuns make test and passes\nNext: review\n' > "$TMP/edited.md"
run comment "$TMP/written.md" "$TMP/edited.md"
expect_rc "edited comment" 1
expect_line "not confirmed line" '^intake-readback: NOT_CONFIRMED$'
expect_line "diff shows the change" '^\+Draft PR opened: #13$'

# wiki markup read-back
printf 'h2. Status\n* *Draft PR* opened: [#12|https://github.com/o/r/pull/12]\n* Runs {{make test}} and _passes_\nbq. x\n' > "$TMP/wiki.md"
printf 'Status\nDraft PR opened: #12\nRuns make test and passes\nbq. x\n' > "$TMP/wiki-plain.md"
run comment "$TMP/wiki.md" "$TMP/wiki-plain.md"
expect_rc "wiki comment" 0

# edit and state compare text only after whitespace canonicalization
printf 'In Review\n' > "$TMP/s1"; printf '  In   Review  \r\n' > "$TMP/s2"
run state "$TMP/s1" "$TMP/s2"
expect_rc "state whitespace" 0
printf 'Done\n' > "$TMP/s3"
run state "$TMP/s1" "$TMP/s3"
expect_rc "state differs" 1
# edit keeps markdown markers: a dropped ** is a change
printf '**bold** body\n' > "$TMP/e1"; printf 'bold body\n' > "$TMP/e2"
run edit "$TMP/e1" "$TMP/e2"
expect_rc "edit keeps markers" 1

run bogus "$TMP/s1" "$TMP/s2"
expect_rc "bad kind" 2
run state "$TMP/s1"
expect_rc "missing argument" 2
run state "$TMP/s1" "$TMP/nope"
expect_rc "missing file" 2

echo "== test-intake-readback-sh: $PASS passed, $FAIL failed =="
[ "$FAIL" -eq 0 ]
