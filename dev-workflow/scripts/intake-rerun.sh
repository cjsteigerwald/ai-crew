#!/usr/bin/env bash
# intake-rerun.sh — full or delta conformance rerun for a pstack-intake run.
#
# usage: intake-rerun.sh <docdir> <worktree> <base> <head>
#
# <docdir> holds the run doc (run-state.md, or requirements.md for a legacy
# run), the plan (plan.md, or packet.md for a short item) and amendments.md
# when there is one; its basename is the docKey. <base> is today's
# `git -C <worktree> merge-base origin/<default> <head>`.
#
# The prior row is the last `| conformance | <Base> | <Head> | <Record> | <Date> |`
# row of the run doc. With none: `intake-rerun: FULL first`.
# Full-rerun triggers (moved here from stages/validate.md, Full-rerun triggers):
#   (a) the plan's sha256 (first 12 hex) differs from the approval record: the
#       plan copy in the highest `approvals/<k>/`, else the last `| plan pass |`
#       row's `plan.md sha256 <12 hex>`. No record: not a trigger.
#   (b) amendments.md's sha256 (first 12 hex), or its presence, differs from the
#       row's `amendments ... sha256 <12 hex>` / `amendments none`.
#   (c) a requirements change: a Run log line `- <date> | freshness |
#       requirements...` dated after the row's Date (string compare).
#   (d) `intake-covers.sh` returns NOT_ON_BRANCH for the row's Head.
#   (e) `plan-conformance.sh` on <base>..<head> prints a FAIL/WARN line whose
#       first three words the row's set (the text between the verdict's closing
#       "`; " and "; coverage") lacks. A `WARN REVERTED <path>` whose path was a
#       `FAIL OUT_OF_PLAN <path>` in the row's set is a resolution, not new.
#   (f) <base> differs from the row's Base, or `intake-covers.sh` lists a
#       `merge` line for <rowHead>..<head>.
#   (g) the row has no reviewer verdicts (`reviewer n/a (Exempt)`).
#
# Output: `intake-rerun: FULL <(x)...>`, `intake-rerun: NONE` (no trigger and
# the row covers <head>) or `intake-rerun: DELTA <rowHead>` (no trigger; review
# <rowHead>..<head>). Exit 0 decided, 2 error (usage, git, a script error).
#
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"

usage() {
  echo "usage: intake-rerun.sh <docdir> <worktree> <base> <head>" >&2
  [ $# -gt 0 ] && echo "intake-rerun: $1" >&2
  exit 2
}

[ $# -eq 4 ] || usage "expected 4 arguments, got $#"
DOC="${1%/}"; WT="$2"; BASE_REF="$3"; HEAD_REF="$4"
[ -d "$DOC" ] || usage "not a directory: $DOC"
KEY="$(basename "$DOC")"
if [ -f "$DOC/run-state.md" ]; then RUN="$DOC/run-state.md"
elif [ -f "$DOC/requirements.md" ]; then RUN="$DOC/requirements.md"
else usage "no run-state.md or requirements.md in $DOC"; fi
if [ -f "$DOC/plan.md" ]; then PLAN="$DOC/plan.md"
elif [ -f "$DOC/packet.md" ]; then PLAN="$DOC/packet.md"
else usage "no plan.md or packet.md in $DOC"; fi
AMEND=-; [ -f "$DOC/amendments.md" ] && AMEND="$DOC/amendments.md"
git -C "$WT" rev-parse --git-dir >/dev/null 2>&1 || usage "not a git worktree: $WT"
BASE="$(git -C "$WT" rev-parse --verify --quiet "$BASE_REF^{commit}")" || usage "bad base: $BASE_REF"
HEAD="$(git -C "$WT" rev-parse --verify --quiet "$HEAD_REF^{commit}")" || usage "bad head: $HEAD_REF"

sha12() { shasum -a 256 < "$1" | cut -c1-12; }
trim() { sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//'; }

ROW="$(tr -d '\r' < "$RUN" | grep -E '^\|[[:space:]]*conformance[[:space:]]*\|' | tail -1)"
if [ -z "$ROW" ]; then echo "intake-rerun: FULL first"; exit 0; fi
ROW_BASE="$(printf '%s' "$ROW" | awk -F'|' '{ print $3 }' | trim)"
ROW_HEAD="$(printf '%s' "$ROW" | awk -F'|' '{ print $4 }' | trim)"
ROW_DATE="$(printf '%s' "$ROW" | awk -F'|' '{ print $(NF - 1) }' | trim)"
RECORD="$(printf '%s' "$ROW" | awk -F'|' '{ s = $5; for (i = 6; i <= NF - 2; i++) s = s "|" $i; print s }')"
ROWH="$(git -C "$WT" rev-parse --verify --quiet "$ROW_HEAD^{commit}")" || usage "row head not a commit: $ROW_HEAD"

T=""
# (a) plan hash vs the approval record
want=""
k="$(ls "$DOC/approvals" 2>/dev/null | grep -E '^[0-9]+$' | sort -n | tail -1)"
if [ -n "$k" ] && [ -f "$DOC/approvals/$k/$(basename "$PLAN")" ]; then
  want="$(sha12 "$DOC/approvals/$k/$(basename "$PLAN")")"
else
  want="$(tr -d '\r' < "$RUN" | grep -E '^\|[[:space:]]*plan pass[[:space:]]*\|' | tail -1 | sed -nE 's/.*plan\.md sha256 ([0-9a-f]{12}).*/\1/p')"
fi
[ -z "$want" ] || [ "$want" = "$(sha12 "$PLAN")" ] || T="$T(a)"
# (b) amendments hash or presence vs the row
prior_am="$(printf '%s' "$RECORD" | sed -nE 's/.*amendments [^;]*sha256 ([0-9a-f]{12}).*/\1/p')"
[ -n "$prior_am" ] || { printf '%s' "$RECORD" | grep -qE 'amendments[^;]*none' && prior_am=none; }
cur_am=none; [ "$AMEND" = - ] || cur_am="$(sha12 "$AMEND")"
[ -z "$prior_am" ] || [ "$prior_am" = "$cur_am" ] || T="$T(b)"
# (c) a requirements change logged after the row
if tr -d '\r' < "$RUN" | awk -v d="$ROW_DATE" -F' \\| ' '
    /^- / && $2 == "freshness" && $3 ~ /^requirements/ { t = $1; sub(/^- /, "", t); if (t > d) f = 1 }
    END { exit !f }'; then T="$T(c)"; fi
# (d), (f) covers
COV="$(bash "$HERE/intake-covers.sh" "$WT" "$KEY" "$ROWH" "$HEAD" 2>&1)"; crc=$?
case "$crc" in 0|1|3) ;; *) printf '%s\n' "$COV" >&2; usage "intake-covers.sh failed" ;; esac
[ "$crc" -ne 3 ] || T="$T(d)"
# (e) new FAIL/WARN lines
TMPD="$(mktemp -d)"; trap 'rm -rf "$TMPD"' EXIT
bash "$HERE/plan-conformance.sh" "$PLAN" "$AMEND" "$WT" "$BASE" "$HEAD" > "$TMPD/conf" 2>&1; prc=$?
case "$prc" in 0|1) ;; *) cat "$TMPD/conf" >&2; usage "plan-conformance.sh failed" ;; esac
sed 1d "$TMPD/conf" | awk '{ print $1, $2, $3 }' | sort -u > "$TMPD/cur"
printf '%s' "$RECORD" | awk '{
    i = index($0, "`; "); if (!i) exit; s = substr($0, i + 3)
    j = index(s, "; coverage"); if (j) s = substr(s, 1, j - 1)
    gsub(/(FAIL|WARN) [A-Z_]+ /, "\n&", s); print s }' \
  | grep -E '^(FAIL|WARN) ' | awk '{ print $1, $2, $3 }' | sort -u > "$TMPD/prior"
while IFS= read -r l; do
  grep -qxF -- "$l" "$TMPD/prior" && continue
  case "$l" in "WARN REVERTED "*) grep -qxF -- "FAIL OUT_OF_PLAN ${l#WARN REVERTED }" "$TMPD/prior" && continue ;; esac
  T="$T(e)"; break
done < "$TMPD/cur"
# (f) base moved, or a merge in rowHead..head
ROWB="$(git -C "$WT" rev-parse --verify --quiet "$ROW_BASE^{commit}")"
if [ "$ROWB" != "$BASE" ] || printf '%s\n' "$COV" | grep -q '^merge '; then T="$T(f)"; fi
# (g) no reviewer verdicts
printf '%s' "$RECORD" | grep -qF 'reviewer n/a (Exempt)' && T="$T(g)"

if [ -n "$T" ]; then echo "intake-rerun: FULL $T"
elif [ "$crc" -eq 0 ]; then echo "intake-rerun: NONE"
else echo "intake-rerun: DELTA $ROW_HEAD"; fi
exit 0
