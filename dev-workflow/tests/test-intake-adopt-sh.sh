#!/usr/bin/env bash
# Tests for dev-workflow/scripts/intake-adopt.sh (AC-50, AC-76): the registry
# row is added with the legacy amendment ID, the run dir's tree is unchanged,
# a held lock refuses, an upper-case docKey is kept, a non-run dir refuses.
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../scripts/intake-adopt.sh"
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
tree_hash() { (cd "$1" && find . -print | LC_ALL=C sort | while IFS= read -r p; do
  if [ -f "$p" ]; then printf '%s %s\n' "$p" "$(shasum -a 256 < "$p" | cut -d' ' -f1)"; else printf '%s\n' "$p"; fi
done) | shasum -a 256 | cut -d' ' -f1; }

H="$TMP/handoffs"; C="$H/coord"
mkdir -p "$C"
# The adopted item dir is made directly, not by `intake-config.sh safe-dir
# --new`: an adopted docKey may hold a `gh` word, which only --new refuses.
D="$H/PROJ-571-fix-gh-auth"
mkdir -p "$D"
printf '# PROJ-571\n\n## Approvals\nOK (owner, 2026-12-01)\n' > "$D/requirements.md"
printf '# plan\n\n## S1: do it\n- Files: src/a.sh\n' > "$D/plan.md"
printf '# Amendments\n\nA-1: S1 +src/extra.sh: why (owner, 2026-12-03)\n' > "$D/amendments.md"
BEFORE="$(tree_hash "$D")"

run "$D" "$C"
expect_rc "adopt" 0
expect_line "adopt output" '^intake-adopt: ADOPTED PROJ-571-fix-gh-auth Legacy amendments through: A-1$'
if grep -qE '^\| PROJ-571-fix-gh-auth \| adopted \| .*/handoffs/PROJ-571-fix-gh-auth \| Legacy amendments through: A-1 \|$' "$C/registry.md"; then
  ok "registry row with exact docKey and A-1"
else bad "registry row missing: $(cat "$C/registry.md" 2>/dev/null)"; fi
[ "$(tree_hash "$D")" = "$BEFORE" ] && ok "tree hash unchanged" || bad "adopt changed the run dir"
ls "$H" | grep -qx PROJ-571-fix-gh-auth && ok "upper-case docKey kept in place" || bad "dir moved or renamed"

run "$D" "$C"
expect_rc "adopt twice" 0
expect_line "adopt twice output" '^intake-adopt: ALREADY PROJ-571-fix-gh-auth$'
[ "$(grep -c 'PROJ-571-fix-gh-auth' "$C/registry.md")" = 1 ] && ok "one row only" || bad "row added twice"

# highest amendment id; no amendments -> none
D2="$H/OLD-2"; mkdir -p "$D2"; printf '# r\n' > "$D2/run-state.md"
printf 'A-3: S1 +x: why (owner, d)\nA-12: S1 +y: why (owner, d)\nA-7: S1 +z: why (owner, d)\n' > "$D2/amendments.md"
run "$D2" "$C"
expect_line "highest amendment id" 'Legacy amendments through: A-12$'
D3="$H/OLD-3"; mkdir -p "$D3"; printf '# r\n' > "$D3/requirements.md"
run "$D3" "$C"
expect_line "no amendments" 'Legacy amendments through: none$'

# held lock refuses, writes nothing
D4="$H/OLD-4"; mkdir -p "$D4"; printf '# r\n' > "$D4/requirements.md"
bash "$LOCK" claim "$D4" T7 >/dev/null || bad "setup: claim failed"
cp "$C/registry.md" "$TMP/reg-before"
run "$D4" "$C"
expect_rc "held lock refuses" 3
expect_line "held lock names owner" '^intake-adopt: HELD thread T7 generation 1$'
cmp -s "$C/registry.md" "$TMP/reg-before" && ok "held lock wrote no row" || bad "held lock changed the registry"

# non-run dir and symlink refuse
mkdir -p "$H/not-a-run"
run "$H/not-a-run" "$C"
expect_rc "non-run dir refuses" 1
ln -s "$D3" "$H/link"
run "$H/link" "$C"
expect_rc "symlink refuses" 1

run "$D"
expect_rc "usage" 2

echo "== test-intake-adopt-sh: $PASS passed, $FAIL failed =="
[ "$FAIL" -eq 0 ]
