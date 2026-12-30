#!/usr/bin/env bash
# intake-adopt.sh — adopt an old-layout pstack-intake run in place (AC-50, AC-76).
#
# usage: intake-adopt.sh <docdir> <coord-dir>
#
# <docdir> is the old run's <handoffs_dir>/<docKey>/; its basename is the
# exact docKey (upper case and a `gh` word kept). Nothing in <docdir> is moved,
# renamed or written. Steps:
#   1. `intake-config.sh safe-dir <parent of docdir> <docKey> --existing` must
#      pass (a run dir with run-state.md or requirements.md, not a symlink).
#   2. Refuse a held lock: when <docdir>/owner.lock exists, print
#      `intake-adopt: HELD <owner line>` and exit 3 (Stale lock recovery
#      decides, never this script).
#   3. Legacy amendments through: the highest `A-<n>:` ID in
#      <docdir>/amendments.md, else `none`. Every conformance call for the item
#      then passes `--legacy-through A-<k>` (AC-36); `none` exempts nothing.
#   4. Append to <coord-dir>/registry.md (created when missing) the row
#      `| <docKey> | adopted | <docdir> | Legacy amendments through: A-<k>|none |`
#      (temp file, then mv). A docKey that already has a row is not added again.
#
# Output: `intake-adopt: ADOPTED <docKey> Legacy amendments through: <A-k|none>`
# or `intake-adopt: ALREADY <docKey>`. Exit 0 adopted or already; 1 refused by
# safe-dir; 3 held lock; 2 usage.
#
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"

usage() {
  echo "usage: intake-adopt.sh <docdir> <coord-dir>" >&2
  [ $# -gt 0 ] && echo "intake-adopt: $1" >&2
  exit 2
}

[ $# -eq 2 ] || usage "expected 2 arguments, got $#"
DOC="${1%/}"; COORD="${2%/}"
[ -d "$COORD" ] || usage "coord-dir is not a directory: $COORD"
[ -n "$DOC" ] || usage "empty docdir"
KEY="$(basename "$DOC")"
PARENT="$(dirname "$DOC")"
[ -d "$PARENT" ] || usage "no parent directory: $PARENT"

REAL="$(bash "$HERE/intake-config.sh" safe-dir "$PARENT" "$KEY" --existing 2>&1)" || {
  rc=$?; printf '%s\n' "$REAL"; [ "$rc" -eq 1 ] && exit 1; exit 2; }

if [ -e "$DOC/owner.lock" ]; then
  owner="$(tr '\n' ' ' < "$DOC/owner.lock/owner" 2>/dev/null | sed 's/ *$//')"
  echo "intake-adopt: HELD ${owner:-owner unknown}"
  exit 3
fi

THROUGH=none
if [ -f "$DOC/amendments.md" ]; then
  k="$(tr -d '\r' < "$DOC/amendments.md" | sed -nE 's/^A-([0-9]+):.*/\1/p' | sort -n | tail -1)"
  [ -z "$k" ] || THROUGH="A-$k"
fi

REG="$COORD/registry.md"
if [ -f "$REG" ] && grep -qF -- "| $KEY |" "$REG" && awk -v k="$KEY" -F'|' '{ gsub(/^ +| +$/, "", $2) } $2 == k { f = 1 } END { exit !f }' "$REG"; then
  echo "intake-adopt: ALREADY $KEY"
  exit 0
fi

TMPF="$(mktemp "$COORD/.registry.XXXXXX")" || exit 1
trap 'rm -f "$TMPF"' EXIT
{
  if [ -f "$REG" ]; then cat "$REG"; fi
  printf '| %s | adopted | %s | Legacy amendments through: %s |\n' "$KEY" "$REAL" "$THROUGH"
} > "$TMPF" || exit 1
mv "$TMPF" "$REG" || exit 1
trap - EXIT
echo "intake-adopt: ADOPTED $KEY Legacy amendments through: $THROUGH"
