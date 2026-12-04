#!/usr/bin/env bash
# intake-covers.sh — the pstack-intake **covers** predicate (stages/validate.md,
# Freshness rules): does a review, verify or conformance row recorded at
# <rowHead> still cover <head>?
#
# usage: intake-covers.sh <worktree> <docKey> <rowHead> <head>
#
# Covers when <rowHead> equals <head>, or <rowHead> is an ancestor of <head>
# (checked first) AND every commit in <rowHead>..<head> touches only the doc
# copies docs/specs/<docKey>-requirements.md, -plan.md and -amendments.md
# (exact names; `git log --no-renames` lists a rename's source too, so a file
# renamed onto a doc-copy name fails) AND none of them is a merge
# (`git rev-list --merges`; git log lists no paths for a merge).
#
# Output, first line:
#   intake-covers: COVERS <n> commits behind @<head>
#   intake-covers: DELTA <n> commits behind @<head>
#   intake-covers: NOT_ON_BRANCH <rowHead> is not an ancestor of <head>
# then, for DELTA, one line per cause: `merge <sha>` or `file <path>`.
#
# Exit 0 covers; 1 needs the delta (rowHead..head re-review, verify on head);
# 3 not on branch (fresh full review, never a behind count); 2 usage or git
# error, never a pass.
#
# Bash 3.2 compatible.
set -eu

usage() {
  echo "usage: intake-covers.sh <worktree> <docKey> <rowHead> <head>" >&2
  [ $# -gt 0 ] && echo "intake-covers: $1" >&2
  exit 2
}

[ $# -eq 4 ] || usage "expected 4 arguments, got $#"
WT="$1"; KEY="$2"; ROW_REF="$3"; HEAD_REF="$4"
case "$KEY" in ''|*/*|*[[:space:]]*) usage "docKey must be one word with no /: '$KEY'" ;; esac
git -C "$WT" rev-parse --git-dir >/dev/null 2>&1 || usage "not a git repository: $WT"
ROW="$(git -C "$WT" rev-parse --verify --quiet "$ROW_REF^{commit}")" || usage "unknown rowHead: $ROW_REF"
HEAD="$(git -C "$WT" rev-parse --verify --quiet "$HEAD_REF^{commit}")" || usage "unknown head: $HEAD_REF"

if [ "$ROW" = "$HEAD" ]; then
  echo "intake-covers: COVERS 0 commits behind @$HEAD"
  exit 0
fi

rc=0
git -C "$WT" merge-base --is-ancestor "$ROW" "$HEAD" || rc=$?
case "$rc" in
  0) ;;
  1) echo "intake-covers: NOT_ON_BRANCH $ROW is not an ancestor of $HEAD"; exit 3 ;;
  *) usage "git merge-base --is-ancestor failed ($rc)" ;;
esac

N="$(git -C "$WT" rev-list --count "$ROW..$HEAD")" || usage "git rev-list failed"
MERGES="$(git -C "$WT" rev-list --merges "$ROW..$HEAD")" || usage "git rev-list --merges failed"
FILES="$(git -C "$WT" log --no-renames --format= --name-only "$ROW..$HEAD")" || usage "git log failed"

OTHER="$(printf '%s\n' "$FILES" | awk -v k="docs/specs/$KEY" '
  $0 == "" { next }
  $0 == k "-requirements.md" || $0 == k "-plan.md" || $0 == k "-amendments.md" { next }
  !seen[$0]++ { print }
')"

if [ -z "$MERGES" ] && [ -z "$OTHER" ]; then
  echo "intake-covers: COVERS $N commits behind @$HEAD"
  exit 0
fi
echo "intake-covers: DELTA $N commits behind @$HEAD"
[ -z "$MERGES" ] || printf '%s\n' "$MERGES" | sed 's/^/merge /'
[ -z "$OTHER" ] || printf '%s\n' "$OTHER" | sed 's/^/file /'
exit 1
