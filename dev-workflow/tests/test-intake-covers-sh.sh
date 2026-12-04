#!/usr/bin/env bash
# Tests for dev-workflow/scripts/intake-covers.sh: equal heads, doc-only commits
# ahead (all three doc copies), a non-doc commit, a near-miss doc name, a merge
# commit in the range, a rename onto a doc-copy name, a row head that is not an
# ancestor, and usage errors.
#
# Every case builds a throwaway git repo under a temp dir.
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../scripts/intake-covers.sh"

PASS=0
FAIL=0
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

ok()  { PASS=$((PASS + 1)); echo "ok: $1"; }
bad() { FAIL=$((FAIL + 1)); echo "FAIL: $1" >&2; }

export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com
export GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

K=demo-key

# new_case <name> — fresh repo at $TMP/<name> with one base commit; sets REPO, ROW.
new_case() {
  REPO="$TMP/$1"
  mkdir -p "$REPO"
  git -C "$REPO" init -q -b main
  echo base > "$REPO/README"
  git -C "$REPO" add -A
  git -C "$REPO" commit -q -m base
  ROW="$(git -C "$REPO" rev-parse HEAD)"
}

# commit_files <subject> <path>... — append to each path and commit.
commit_files() {
  subject="$1"; shift
  for p in "$@"; do
    mkdir -p "$REPO/$(dirname "$p")"
    echo "$subject $RANDOM" >> "$REPO/$p"
    git -C "$REPO" add -- "$p"
  done
  git -C "$REPO" commit -q -m "$subject"
}

run() { OUT="$(bash "$SCRIPT" "$@" 2>&1)"; RC=$?; }

expect() { # expect <name> <rc> <first-line regex>
  if [ "$RC" -eq "$2" ] && printf '%s\n' "$OUT" | head -1 | grep -Eq "$3"; then ok "$1"
  else bad "$1: want rc $2 and /$3/, got rc $RC: $OUT"; fi
}

has_line() { # has_line <name> <regex>
  if printf '%s\n' "$OUT" | grep -Eq "$2"; then ok "$1"; else bad "$1: no /$2/ in: $OUT"; fi
}

new_case equal
run "$REPO" "$K" "$ROW" HEAD
expect "equal heads cover" 0 "^intake-covers: COVERS 0 commits behind @$ROW$"

new_case docs-only
commit_files req "docs/specs/$K-requirements.md"
commit_files plan "docs/specs/$K-plan.md" "docs/specs/$K-amendments.md"
run "$REPO" "$K" "$ROW" HEAD
expect "doc-copy commits ahead cover" 0 '^intake-covers: COVERS 2 commits behind @'

new_case non-doc
commit_files req "docs/specs/$K-requirements.md"
commit_files fix src/app.sh
run "$REPO" "$K" "$ROW" HEAD
expect "a non-doc commit needs the delta" 1 '^intake-covers: DELTA 2 commits behind @'
has_line "delta names the file" '^file src/app.sh$'

new_case near-miss
commit_files notes "docs/specs/$K-notes.md" "docs/specs/other-$K-plan.md"
run "$REPO" "$K" "$ROW" HEAD
expect "other docs/specs names are not doc copies" 1 '^intake-covers: DELTA 1 commits behind @'

new_case merge
git -C "$REPO" checkout -q -b side
commit_files side "docs/specs/$K-plan.md"
git -C "$REPO" checkout -q main
commit_files main "docs/specs/$K-requirements.md"
git -C "$REPO" merge -q --no-ff -m merge side
run "$REPO" "$K" "$ROW" HEAD
expect "a merge in the range needs the delta" 1 '^intake-covers: DELTA 3 commits behind @'
has_line "delta names the merge" "^merge $(git -C "$REPO" rev-parse HEAD)$"

new_case rename
commit_files add src/spec.md
git -C "$REPO" commit -q --allow-empty -m noop
ROW="$(git -C "$REPO" rev-parse HEAD)"
mkdir -p "$REPO/docs/specs"
git -C "$REPO" mv src/spec.md "docs/specs/$K-plan.md"
git -C "$REPO" commit -q -m rename
run "$REPO" "$K" "$ROW" HEAD
expect "a rename onto a doc-copy name needs the delta" 1 '^intake-covers: DELTA 1 commits behind @'
has_line "delta names the rename source" '^file src/spec.md$'

new_case not-ancestor
git -C "$REPO" checkout -q -b other
commit_files other "docs/specs/$K-plan.md"
OTHER="$(git -C "$REPO" rev-parse HEAD)"
git -C "$REPO" checkout -q main
commit_files main "docs/specs/$K-plan.md"
run "$REPO" "$K" "$OTHER" main
expect "a row head off the branch is not on branch" 3 "^intake-covers: NOT_ON_BRANCH $OTHER is not an ancestor of "
if printf '%s\n' "$OUT" | grep -q 'behind'; then bad "not on branch reports a behind count"; else ok "not on branch has no behind count"; fi

new_case usage
run
expect "usage no args" 2 '^usage: '
run "$REPO" "$K" "$ROW"
expect "usage three args" 2 '^usage: '
run "$TMP/nope" "$K" "$ROW" HEAD
expect "usage not a repo" 2 '^usage: '
run "$REPO" "$K" no-such-rev HEAD
expect "usage bad rowHead" 2 '^usage: '
run "$REPO" "$K" "$ROW" no-such-rev
expect "usage bad head" 2 '^usage: '
run "$REPO" "a/b" "$ROW" HEAD
expect "usage docKey with slash" 2 '^usage: '
run "$REPO" "" "$ROW" HEAD
expect "usage empty docKey" 2 '^usage: '

echo "== test-intake-covers-sh: $PASS passed, $FAIL failed =="
[ "$FAIL" -eq 0 ]
