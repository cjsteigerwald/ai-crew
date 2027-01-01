#!/usr/bin/env bash
# intake-log.sh — append one pstack-intake Run log line, under Hold.
#
# usage: intake-log.sh <docdir> <threadId> <gen> owner <head|-> <text-file>
#   (the 4th argument is the kind word: owner, resume, freshness, pause,
#   cancel, dispatch or step-7 for step 7)
#
# Runs `intake-lock.sh hold <docdir> <threadId> <gen>` first; when it fails its
# output and exit code (3, 1 or 2) pass through and nothing is written.
#
# The kind is one of step-N (N a step number), resume, freshness, pause,
# cancel, dispatch, owner.
# <head|-> is a commit sha (7 to 64 hex) or `-`.
# <text-file> is a file the thread wrote with the Write tool (AC-81: no owner
# text or title ever reaches a command line). Its first line is the event, the
# rest the note; CRLF becomes LF, trailing blank lines are dropped, and the
# note's lines are joined with one space. The text is written as is: a note
# holding a gate token is not changed. There is no event or note argument.
#
# Appends `- <YYYY-MM-DD HH:MM> | <kind> | <event> | head <sha|-> | <note>`
# (without ` | <note>` when the note is empty) as the last line of the
# `## Run log` section of <docdir>/run-state.md, or of requirements.md when
# run-state.md is missing (a legacy run doc, as intake-lock.sh reads it); a
# missing section is added at the end. With neither file but an
# <docdir>/owner.lock (the first claim's line, which intake-lock.sh claim logs
# through this script), the line starts a new run-state.md, `# <docdir name> run
# state` then `## Run log`, written after the hold. Written whole (temp file,
# then mv). Prints the line.
#
# Exit 0 written; 3/1/2 from hold; 2 usage (bad kind, head or file, empty
# event, no run doc and no owner.lock).
#
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"

usage() {
  echo "usage: intake-log.sh <docdir> <threadId> <gen> owner <head|-> <text-file>  (kind: owner, resume, freshness, pause, cancel, dispatch or step-N)" >&2
  [ $# -gt 0 ] && echo "intake-log: $1" >&2
  exit 2
}

[ $# -eq 6 ] || usage "expected 6 arguments, got $# (event and note go in the text file)"
DOC="$1"; TID="$2"; GEN="$3"; KIND="$4"; HEADV="$5"; TEXT="$6"

case "$KIND" in
  resume|freshness|pause|cancel|dispatch|owner) ;;
  step-[0-9]*) printf '%s' "${KIND#step-}" | grep -qE '^[0-9]+$' || usage "bad kind: $KIND" ;;
  *) usage "bad kind: $KIND (want step-N, resume, freshness, pause, cancel, dispatch or owner)" ;;
esac
[ "$HEADV" = - ] || printf '%s' "$HEADV" | grep -qE '^[0-9a-f]{7,64}$' || usage "bad head: $HEADV"
[ -f "$TEXT" ] && [ -r "$TEXT" ] || usage "text file not readable: $TEXT"

if [ -f "$DOC/run-state.md" ]; then RUN="$DOC/run-state.md"
elif [ -f "$DOC/requirements.md" ]; then RUN="$DOC/requirements.md"
elif [ -d "$DOC/owner.lock" ]; then RUN="$DOC/run-state.md"   # created below, under hold
else usage "no run-state.md, requirements.md or owner.lock in $DOC"; fi

# Hold before every write: nothing is written unless this thread holds the lock.
HOLD_OUT="$(bash "$HERE/intake-lock.sh" hold "$DOC" "$TID" "$GEN" 2>&1)" || { rc=$?; printf '%s\n' "$HOLD_OUT"; exit "$rc"; }

BODY="$(tr -d '\r' < "$TEXT")"   # $(...) drops trailing newlines
EVENT="$(printf '%s\n' "$BODY" | sed -n 1p)"
NOTE="$(printf '%s\n' "$BODY" | sed 1d | awk 'BEGIN { s = "" } { s = (NR == 1 ? $0 : s " " $0) } END { print s }' | sed 's/[[:space:]]*$//')"
[ -n "$(printf '%s' "$EVENT" | tr -d '[:space:]')" ] || usage "empty event (first line of $TEXT)"

LINE="- $(date '+%Y-%m-%d %H:%M') | $KIND | $EVENT | head $HEADV"
[ -z "$NOTE" ] || LINE="$LINE | $NOTE"

TMPF="$(mktemp "$RUN.XXXXXX")" || exit 1
trap 'rm -f "$TMPF"' EXIT
if [ ! -f "$RUN" ]; then
  # First claim: the new run-state.md is the header, then a Run log of this line.
  printf '# %s run state\n\n## Run log\n%s\n' "$(basename "$DOC")" "$LINE" > "$TMPF" || exit 1
else
  # Insert after the last non-blank line of the `## Run log` section. awk reads
  # the file itself, so a failed read exits nonzero and the doc is not replaced.
  LOGLINE="$LINE" awk '
    { lines[NR] = $0 }
    /^## Run log[ \t]*$/ { start = NR; next }
    start && !end && /^##? / { end = NR }
    END {
      line = ENVIRON["LOGLINE"]
      if (!start) {
        for (i = 1; i <= NR; i++) print lines[i]
        if (NR && lines[NR] != "") print ""
        print "## Run log"; print line; exit
      }
      last = (end ? end - 1 : NR)
      while (last > start && lines[last] ~ /^[ \t]*$/) last--
      for (i = 1; i <= NR; i++) { print lines[i]; if (i == last) print line }
    }
  ' "$RUN" > "$TMPF" || exit 1
fi
mv "$TMPF" "$RUN" || exit 1
trap - EXIT
printf '%s\n' "$LINE"
