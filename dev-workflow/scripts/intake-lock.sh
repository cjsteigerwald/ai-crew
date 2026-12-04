#!/usr/bin/env bash
# intake-lock.sh — the pstack-intake Owner lock (operations/ownership.md).
#
# usage: intake-lock.sh claim      <docdir> <threadId>
#        intake-lock.sh hold       <docdir> <threadId> <gen>
#        intake-lock.sh release    <docdir> <threadId> <gen>
#        intake-lock.sh move-stale <docdir> <threadId|unknown> <gen|unknown>
#
# <docdir> is <handoffs_dir>/<docKey>; the lock is the directory
# <docdir>/owner.lock and its file `owner` holds two lines,
# `thread <threadId>` and `generation <n>`.
#
# claim       `mkdir <docdir>/owner.lock` (never -p: it fails atomically when
#             the lock exists). On success writes `owner` with
#             n = 1 + the highest `| owner | claimed gen <n> |` in the
#             `## Run log` of <docdir>/run-state.md, or of requirements.md when
#             run-state.md is missing (a legacy run doc), else 1, and prints
#             `intake-lock: claimed gen <n>`. The caller appends the Run log
#             line (`owner | claimed gen <n> | head <sha> | thread <link>`):
#             it has the date, head and link, this script does not.
#             When the lock exists and names this thread: `intake-lock: held
#             gen <n>` with the generation in the owner file, whatever it is
#             (the thread recovers its own lock), exit 0. Otherwise it names
#             the owner, exit 3. A failure after the mkdir (the Run log cannot
#             be read, the owner file cannot be written) removes the lock
#             again and exits 1.
# hold        exit 0 when `owner` names <threadId> and <gen>; else names the
#             owner, exit 3.
# release     only when hold passes: removes `owner`, then the lock directory.
# move-stale  takes the owner the user was asked about: the thread and gen of
#             the owner line, or `unknown unknown` for `owner unknown`. It
#             re-reads the owner file just before the move and refuses (exit 3,
#             printing the current owner) unless it still names that thread and
#             gen, or, for `unknown`, is still absent. Then it moves the lock to
#             <docdir>/owner.lock.stale-<gen|unknown>-<UTC timestamp>, adding
#             -2, -3, ... when that path exists (never into an existing path),
#             and prints the destination. Exit 3 also when there is no lock or
#             the move fails (another thread moved it first); both print the
#             current owner or `no lock` on the next line. The live-owner
#             checks and the user's yes come before this call. A release and a
#             new claim landing between the re-read and the move would still be
#             moved: the window is one stat.
#
# The owner line is `intake-lock: owner thread <id> gen <n>`, or
# `intake-lock: owner unknown (no owner file)` for a lock with no `owner` file
# (a claim or release in progress, or a crash between the two).
#
# Exit 0 ok, 1 unexpected error (filesystem), 2 usage, 3 another owner or no
# lock. INTAKE_LOCK_TS overrides the move-stale timestamp (tests only).
#
# Bash 3.2 compatible.
set -eu

usage() {
  echo "usage: intake-lock.sh claim|hold|release <docdir> <threadId> [<gen>] | move-stale <docdir> <threadId|unknown> <gen|unknown>" >&2
  [ $# -gt 0 ] && echo "intake-lock: $1" >&2
  exit 2
}

die() { echo "intake-lock: error: $1" >&2; exit 1; }

[ $# -ge 2 ] || usage "expected a command and <docdir>"
CMD="$1"; DOCDIR="$2"
[ -d "$DOCDIR" ] || usage "docdir is not a directory: $DOCDIR"
LOCK="$DOCDIR/owner.lock"
OWNER="$LOCK/owner"

check_thread() {
  case "$1" in
    ''|*[[:space:]]*) usage "threadId must be one non-empty word: '$1'" ;;
  esac
}
check_gen() {
  case "$1" in
    ''|*[!0-9]*|0*) usage "gen must be a positive integer: '$1'" ;;
  esac
}

# read_owner — sets O_THREAD and O_GEN from the owner file, or both empty.
read_owner() {
  O_THREAD=""; O_GEN=""
  [ -f "$OWNER" ] || return 0
  O_THREAD="$(awk '$1 == "thread" { print $2; exit }' "$OWNER")"
  O_GEN="$(awk '$1 == "generation" { print $2; exit }' "$OWNER")"
}

print_owner() {
  if [ -n "$O_THREAD" ]; then
    echo "intake-lock: owner thread $O_THREAD gen ${O_GEN:-unknown}"
  elif [ -e "$OWNER" ] || [ -L "$OWNER" ]; then
    echo "intake-lock: owner unknown (owner file names no thread)"
  else
    echo "intake-lock: owner unknown (no owner file)"
  fi
}

# print_state — the owner line, or `no lock`.
print_state() {
  if [ -d "$LOCK" ]; then read_owner; print_owner; else echo "intake-lock: no lock"; fi
}

# owner_is <thread|unknown> <gen|unknown> — 0 when the owner file names that
# thread and gen (a missing or non-numeric gen reads as unknown), or, for
# thread unknown, when there is no owner file.
owner_is() {
  read_owner
  if [ "$1" = unknown ]; then
    [ ! -e "$OWNER" ] && [ ! -L "$OWNER" ]
    return
  fi
  og="$O_GEN"
  case "$og" in ''|*[!0-9]*|0*) og=unknown ;; esac
  [ -n "$O_THREAD" ] && [ "$O_THREAD" = "$1" ] && [ "$og" = "$2" ]
}

# holds <thread> <gen> — 0 when the owner file names both.
holds() {
  read_owner
  [ -n "$O_THREAD" ] && [ "$O_THREAD" = "$1" ] && [ "$O_GEN" = "$2" ]
}

# next_gen — 1 + the highest `| owner | claimed gen <n> |` in the Run log.
next_gen() {
  log="$DOCDIR/run-state.md"
  [ -f "$log" ] || log="$DOCDIR/requirements.md"
  if [ ! -f "$log" ]; then echo 1; return; fi
  [ -r "$log" ] || return 1
  awk '
    /^## / { inlog = ($0 ~ /^## Run log[[:space:]]*$/); next }
    inlog && match($0, /\|[[:space:]]*owner[[:space:]]*\|[[:space:]]*claimed gen [0-9]+/) {
      s = substr($0, RSTART, RLENGTH); sub(/.*claimed gen /, "", s)
      if (s + 0 > max) max = s + 0
    }
    END { print max + 1 }
  ' "$log"
}

case "$CMD" in
  claim)
    [ $# -eq 3 ] || usage "claim takes <docdir> <threadId>"
    THREAD="$3"; check_thread "$THREAD"
    if mkdir "$LOCK" 2>/dev/null; then
      TMPF="$LOCK/.owner.$$"
      # abort_claim <msg> — undo the mkdir so a failed claim leaves no lock.
      abort_claim() {
        rm -f "$TMPF"
        rmdir "$LOCK" 2>/dev/null || die "$1; cannot remove $LOCK, it stays"
        die "$1; lock removed"
      }
      GEN="$(next_gen)" || abort_claim "cannot read the Run log for the generation"
      case "$GEN" in ''|*[!0-9]*|0*) abort_claim "bad generation from the Run log: '$GEN'" ;; esac
      printf 'thread %s\ngeneration %s\n' "$THREAD" "$GEN" 2>/dev/null > "$TMPF" || abort_claim "cannot write $TMPF"
      mv "$TMPF" "$OWNER" 2>/dev/null || abort_claim "cannot write $OWNER"
      echo "intake-lock: claimed gen $GEN"
      exit 0
    fi
    [ -d "$LOCK" ] || die "mkdir $LOCK failed and it does not exist"
    read_owner
    if [ -n "$O_THREAD" ] && [ "$O_THREAD" = "$THREAD" ]; then
      echo "intake-lock: held gen $O_GEN"
      exit 0
    fi
    print_owner
    exit 3
    ;;
  hold|release)
    [ $# -eq 4 ] || usage "$CMD takes <docdir> <threadId> <gen>"
    THREAD="$3"; GEN="$4"; check_thread "$THREAD"; check_gen "$GEN"
    if [ ! -d "$LOCK" ]; then
      echo "intake-lock: no lock"
      exit 3
    fi
    if ! holds "$THREAD" "$GEN"; then
      print_owner
      exit 3
    fi
    if [ "$CMD" = hold ]; then
      echo "intake-lock: held gen $GEN"
      exit 0
    fi
    extra="$(ls -A "$LOCK" | grep -vx owner || true)"
    [ -z "$extra" ] || die "lock holds more than owner, not released: $extra"
    rm "$OWNER" || die "cannot remove $OWNER"
    rmdir "$LOCK" || die "cannot remove $LOCK"
    echo "intake-lock: released gen $GEN"
    exit 0
    ;;
  move-stale)
    [ $# -eq 4 ] || usage "move-stale takes <docdir> <threadId|unknown> <gen|unknown>"
    ETHREAD="$3"; EGEN="$4"; check_thread "$ETHREAD"
    if [ "$ETHREAD" = unknown ]; then
      [ "$EGEN" = unknown ] || usage "an unknown owner takes gen unknown: '$EGEN'"
    elif [ "$EGEN" != unknown ]; then
      check_gen "$EGEN"
    fi
    if [ ! -d "$LOCK" ]; then
      echo "intake-lock: no lock"
      exit 3
    fi
    tag="$EGEN"
    ts="${INTAKE_LOCK_TS:-$(date -u +%Y%m%dT%H%M%SZ)}"
    dest="$DOCDIR/owner.lock.stale-$tag-$ts"
    i=2
    while [ -e "$dest" ] || [ -L "$dest" ]; do
      dest="$DOCDIR/owner.lock.stale-$tag-$ts-$i"
      i=$((i + 1))
    done
    # Re-read the owner just before the move: never move a lock the user
    # was not asked about.
    if ! owner_is "$ETHREAD" "$EGEN"; then
      print_state
      echo "intake-lock: not moved: expected owner $ETHREAD gen $EGEN"
      exit 3
    fi
    if ! mv "$LOCK" "$dest" 2>/dev/null; then
      echo "intake-lock: move failed, another thread moved the lock first"
      print_state
      exit 3
    fi
    # mv into a directory created after the test above would nest the lock.
    [ -d "$dest/owner.lock" ] && die "destination appeared during the move; lock is now $dest/owner.lock"
    echo "intake-lock: moved to $dest"
    print_owner
    exit 0
    ;;
  *)
    usage "unknown command: $CMD"
    ;;
esac
