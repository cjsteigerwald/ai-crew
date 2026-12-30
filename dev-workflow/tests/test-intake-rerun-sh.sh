#!/usr/bin/env bash
# Tests for dev-workflow/scripts/intake-rerun.sh: NONE, DELTA, FULL first, one
# case per trigger (a)(b)(c)(d)(e)(f)(g), and a WARN REVERTED that resolves a
# prior FAIL OUT_OF_PLAN is not a new line.
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../scripts/intake-rerun.sh"

PASS=0
FAIL=0
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

ok()  { PASS=$((PASS + 1)); echo "ok: $1"; }
bad() { FAIL=$((FAIL + 1)); echo "FAIL: $1" >&2; }

export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com
export GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

# new_case <name> — repo with a base commit and one S1 commit; docdir demo-key
# with plan.md. Sets REPO, DOC, BASE, H1.
new_case() {
  REPO="$TMP/$1/repo"; DOC="$TMP/$1/demo-key"
  mkdir -p "$REPO" "$DOC"
  git -C "$REPO" init -q -b main
  echo base > "$REPO/README"; git -C "$REPO" add -A; git -C "$REPO" commit -q -m base
  BASE="$(git -C "$REPO" rev-parse HEAD)"
  printf '# plan\n\n## S1: tool\n- Files: src/\n' > "$DOC/plan.md"
  commit S1 src/a.sh
  H1="$(git -C "$REPO" rev-parse HEAD)"
}
commit() { # commit <slice> <path>
  mkdir -p "$REPO/$(dirname "$2")"; echo "$RANDOM" >> "$REPO/$2"
  git -C "$REPO" add -A; git -C "$REPO" commit -q -m "c $2" -m "Slice: $1"
}
# row <base> <head> <fail/warn set> <extra record text> — writes run-state.md.
row() {
  printf '# run\n\n## Chain artifacts\n| Stage | Base | Head | Record | Date |\n|---|---|---|---|---|\n| conformance | %s | %s | `plan-conformance: PASS 0 deviations @%s`; %s; coverage PASS; %s | 2026-12-03 |\n\n## Run log\n- 2026-12-02 09:00 | step-8 | started | head -\n' \
    "$1" "$2" "$2" "$3" "$4" > "$DOC/run-state.md"
}
STD='reviewer interrogate: S1 matches; amendments none'
expect() { # expect <name> <want regex>
  OUT="$(bash "$SCRIPT" "$DOC" "$REPO" "$BASE" HEAD 2>&1)"; RC=$?
  if [ "$RC" -eq 0 ] && printf '%s\n' "$OUT" | grep -qE -- "$2"; then ok "$1: $OUT"
  else bad "$1: want /$2/, got rc $RC: $OUT"; fi
}

new_case none; row "$BASE" "$H1" none "$STD"
expect "NONE" '^intake-rerun: NONE$'

new_case delta; row "$BASE" "$H1" none "$STD"; commit S1 src/b.sh
expect "DELTA" "^intake-rerun: DELTA $H1\$"

new_case first; printf '# run\n' > "$DOC/run-state.md"
expect "FULL first" '^intake-rerun: FULL first$'

new_case a; row "$BASE" "$H1" none "$STD"
printf '| plan pass | - | plan.md sha256 000000000000 | interrogate | 2026-12-01 |\n' >> "$DOC/run-state.md"
expect "(a) plan pass hash differs" '^intake-rerun: FULL \(a\)$'
printf '| plan pass | - | plan.md sha256 %s | interrogate | 2026-12-01 |\n' "$(shasum -a 256 < "$DOC/plan.md" | cut -c1-12)" >> "$DOC/run-state.md"
expect "(a) plan pass hash equal" '^intake-rerun: NONE$'
mkdir -p "$DOC/approvals/1"; printf 'older plan\n' > "$DOC/approvals/1/plan.md"
expect "(a) approval snapshot copy differs" '^intake-rerun: FULL \(a\)$'

new_case b; row "$BASE" "$H1" none "$STD"
printf 'A-1: S1 +src/c.sh: AC-1 needs it (owner, 2026-12-03)\n' > "$DOC/amendments.md"
expect "(b) amendments appeared" '^intake-rerun: FULL \(b\)$'
row "$BASE" "$H1" none "reviewer interrogate: S1 matches; amendments A-1, sha256 $(shasum -a 256 < "$DOC/amendments.md" | cut -c1-12)"
expect "(b) amendments hash equal" '^intake-rerun: NONE$'

new_case c; row "$BASE" "$H1" none "$STD"
printf -- '- 2026-12-04 10:00 | freshness | requirements change AC-2 reopened | head -\n' >> "$DOC/run-state.md"
expect "(c) requirements change after the row" '^intake-rerun: FULL \(c\)$'

new_case d; git -C "$REPO" checkout -q -b side "$BASE"; commit S1 src/b.sh
SIDE="$(git -C "$REPO" rev-parse HEAD)"; git -C "$REPO" checkout -q main
row "$BASE" "$SIDE" none "$STD"
expect "(d) row head not on branch" '^intake-rerun: FULL \(d\)$'

new_case e; row "$BASE" "$H1" none "$STD"; commit S1 lib/x.sh
expect "(e) new FAIL line" '^intake-rerun: FULL \(e\)$'

new_case rev; commit S1 lib/x.sh; HX="$(git -C "$REPO" rev-parse HEAD)"
row "$BASE" "$HX" "FAIL OUT_OF_PLAN lib/x.sh (commit abc1234, Slice: S1)" "$STD"
git -C "$REPO" rm -q lib/x.sh; git -C "$REPO" commit -q -m "revert x" -m "Slice: S1"
expect "REVERTED resolves OUT_OF_PLAN: not new" "^intake-rerun: DELTA $HX\$"

new_case f; row "$H1" "$H1" none "$STD"
expect "(f) base moved" '^intake-rerun: FULL \(f\)$'

new_case g; row "$BASE" "$H1" none "reviewer n/a (Exempt); amendments none"
expect "(g) Exempt row" '^intake-rerun: FULL \(g\)$'

new_case usage
OUT="$(bash "$SCRIPT" "$DOC" "$REPO" "$BASE" 2>&1)"; RC=$?
[ "$RC" -eq 2 ] && ok "usage: exit 2" || bad "usage: exit $RC"

echo "== test-intake-rerun-sh: $PASS passed, $FAIL failed =="
[ "$FAIL" -eq 0 ]
