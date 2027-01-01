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
# `thread <threadId>` and `generation <n>` (n a positive integer).
#
# claim, release and move-stale run under the mutex <docdir>/owner.lock.mutex
# (a directory made with mkdir, holding the file `pid`; the holder is the call
# that creates `pid`, with O_EXCL, since some mkdir builds report success to
# more than one racing caller). Even an empty `pid` holds the mutex while the
# holder records its process ID. The check and the change of one call never
# interleave with another call's: a release and a new claim can never land
# between move-stale's re-read and its move. hold takes
# no mutex and writes nothing: it only reads the owner file, which claim writes
# whole (temp file, then mv). A call waits for the mutex up to
# INTAKE_LOCK_MUTEX_TRIES tries 0.1 s apart (default 100, about 10 s), then
# exits 1 naming the mutex, its holder pid (or `none recorded`), whether that
# pid runs on this machine, and the command that removes the mutex. Nothing
# removes another call's pid file: a person runs that command once no
# intake-lock.sh runs on <docdir>. When the mutex cannot be made and does not
# exist (a read-only <docdir>, no permission), the call exits 1 at once with
# mkdir's reason.
#
# claim       `mkdir <docdir>/owner.lock` (never -p: it fails atomically when
#             the lock exists). On success writes `owner` with
#             n = 1 + the highest `| owner | claimed gen <n> |` in the
#             `## Run log` of <docdir>/run-state.md, or of requirements.md when
#             run-state.md is missing (a legacy run doc), else 1. Still under
#             the mutex it logs the claim with intake-log.sh (the file it reads,
#             or a new run-state.md), `- <date time> | owner | claimed gen <n> |
#             head - | thread <threadId>`, and prints `intake-lock: claimed gen
#             <n>`. The caller logs no claim line.
#             When the lock exists and its owner file names this thread and a
#             valid generation: `intake-lock: held gen <n>` with that
#             generation, whatever it is (the thread recovers its own lock),
#             exit 0. Otherwise it prints the owner line, exit 3; that includes
#             an owner file naming this thread with a missing or non-numeric
#             generation (`gen unknown`), which only Stale lock recovers. A
#             failure after the mkdir (the Run log cannot be read, the owner
#             file or the claim line cannot be written) removes the lock again
#             and exits 1. `held gen` logs nothing: that claim is logged.
# hold        exit 0 when `owner` names <threadId> and <gen>; else names the
#             owner (or `no lock`), exit 3. Read-only: no mutex, no write.
# release     only when hold passes: removes `owner`, then the lock directory
#             (a crash between the two leaves a lock with no owner file).
# move-stale  takes the owner the user was asked about, as the owner line
#             showed it: `<thread> <gen>`, `<thread> unknown` for
#             `gen unknown`, or `unknown unknown` for `owner unknown`. Under the
#             mutex it re-reads the owner file and refuses (exit 3, printing the
#             current owner) unless it still shows that owner; `unknown`
#             matches a lock whose owner file is absent or names no thread.
#             Then it moves the lock to
#             <docdir>/owner.lock.stale-<gen|unknown>-<UTC timestamp>, adding
#             -2, -3, ... when that path exists (never into an existing path),
#             and prints the destination. Exit 3 also when there is no lock or
#             the move fails; both print the current owner or `no lock` on the
#             next line. The live-owner checks and the user's yes come before
#             this call.
#
# The owner line is `intake-lock: owner thread <id> gen <n|unknown>` (unknown
# when the generation is missing or not a positive integer), or
# `intake-lock: owner unknown (no owner file)` for a lock with no `owner` file
# (a crash between a claim's mkdir and its write, or inside a release between
# removing the owner file and the lock directory), or `intake-lock: owner
# unknown (owner file names no thread)`.
#
# Exit 0 ok, 1 unexpected error (filesystem, mutex busy, left by a crash or not
# creatable), 2 usage, 3 another owner or no lock. INTAKE_LOCK_TS overrides the
# move-stale timestamp (tests only).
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
MUTEX="$DOCDIR/owner.lock.mutex"

valid_gen() {
  case "$1" in ''|*[!0-9]*|0*) return 1 ;; esac
  return 0
}
check_thread() {
  case "$1" in
    ''|*[[:space:]]*) usage "threadId must be one non-empty word: '$1'" ;;
  esac
}
check_gen() { valid_gen "$1" || usage "gen must be a positive integer: '$1'"; }

# --- mutex -------------------------------------------------------------------
HAVE_MUTEX=0
CLAIM_TEXT=""
cleanup() {
  [ -z "$CLAIM_TEXT" ] || rm -f "$CLAIM_TEXT"
  if [ "$HAVE_MUTEX" = 1 ]; then rm -f "$MUTEX/pid"; rmdir "$MUTEX" 2>/dev/null || true; fi
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

# shq <s> — s single-quoted for a shell command line.
shq() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"; }

# mutex_busy <tries> — exits 1 describing the mutex left in the way. It never
# removes the mutex: a holder that just finished can lose it to a new caller
# between any check and a removal, so only a person removes it.
mutex_busy() {
  p="$(cat "$MUTEX/pid" 2>/dev/null || true)"
  case "$p" in
    ''|*[!0-9]*) who="holder pid none recorded" ;;
    *) if kill -0 "$p" 2>/dev/null; then who="holder pid $p (running)"
       else who="holder pid $p (not running on this machine)"; fi ;;
  esac
  echo "intake-lock: error: cannot take $MUTEX after $1 tries; $who" >&2
  echo "intake-lock: once no intake-lock.sh runs on $DOCDIR, remove it with: rm -f $(shq "$MUTEX/pid") && rmdir $(shq "$MUTEX")" >&2
  exit 1
}

# take_mutex — the holder is the call that creates `pid` in the mutex. A
# successful mkdir does not prove this call made the directory: some mkdir
# builds (uutils coreutils, the default mkdir on Ubuntu 26.04) report success
# to every caller that races to make one path. Creating `pid` with O_EXCL
# (bash noclobber) succeeds for exactly one caller, whatever mkdir does.
take_mutex() {
  tries="${INTAKE_LOCK_MUTEX_TRIES:-100}"
  valid_gen "$tries" || usage "INTAKE_LOCK_MUTEX_TRIES must be a positive integer: '$tries'"
  n=0; absent=0; nopid=0
  while :; do
    if err="$(mkdir "$MUTEX" 2>&1)"; then
      # Create in this shell and defer signals until EXIT knows whether to
      # clean up. A subshell could die after creating pid but before reporting
      # success. The write can fail separately, so record ownership first.
      pending=0
      trap 'pending=1' HUP INT TERM
      set -C
      if true 2>/dev/null > "$MUTEX/pid"; then HAVE_MUTEX=1; fi
      set +C
      trap 'exit 1' HUP INT TERM
      [ "$pending" = 0 ] || exit 1
      if [ "$HAVE_MUTEX" = 1 ]; then
        echo "$$" > "$MUTEX/pid" || die "cannot write $MUTEX/pid"
        return 0
      fi
      # A missing pid file after the failed create: the file cannot be
      # created, or a holder removed its pid and not yet the directory. rmdir
      # removes only an empty directory, so it never takes a holder's mutex;
      # a second time in a row rules out the release.
      if [ -d "$MUTEX" ] && [ ! -e "$MUTEX/pid" ] && [ ! -L "$MUTEX/pid" ]; then
        rmdir "$MUTEX" 2>/dev/null || true
        nopid=$((nopid + 1))
        [ "$nopid" -lt 2 ] || die "cannot write $MUTEX/pid"
        continue
      fi
      # Otherwise another caller holds it, or released it: wait as if busy.
    elif [ ! -e "$MUTEX" ] && [ ! -L "$MUTEX" ]; then
      # Not busy: mkdir failed for its own reason. A second try rules out a
      # holder that released it between the mkdir and this test.
      absent=$((absent + 1))
      [ "$absent" -lt 2 ] || die "cannot create $MUTEX: $err"
      continue
    else
      [ -d "$MUTEX" ] || die "$MUTEX exists and is not a directory"
    fi
    absent=0; nopid=0
    n=$((n + 1))
    [ "$n" -lt "$tries" ] || mutex_busy "$n"
    sleep 0.1 2>/dev/null || sleep 1
  done
}

# --- owner file --------------------------------------------------------------
# read_owner — sets O_THREAD and O_GEN from the owner file, or both empty.
read_owner() {
  O_THREAD=""; O_GEN=""
  [ -f "$OWNER" ] || return 0
  O_THREAD="$(awk '$1 == "thread" { print $2; exit }' "$OWNER")"
  O_GEN="$(awk '$1 == "generation" { print $2; exit }' "$OWNER")"
}

print_owner() {
  if [ -n "$O_THREAD" ]; then
    g="$O_GEN"; valid_gen "$g" || g=unknown
    echo "intake-lock: owner thread $O_THREAD gen $g"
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

# owner_is <thread|unknown> <gen|unknown> — 0 when the owner line would show
# that owner: the owner file names that thread and gen (a missing or
# non-numeric gen reads as unknown), or, for thread unknown, the owner file is
# absent or names no thread.
owner_is() {
  read_owner
  if [ "$1" = unknown ]; then
    [ -z "$O_THREAD" ]
    return
  fi
  og="$O_GEN"; valid_gen "$og" || og=unknown
  [ "$O_THREAD" = "$1" ] && [ "$og" = "$2" ]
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
  # Byte-wise: a multibyte locale makes macOS awk fail on some UTF-8 text.
  LC_ALL=C awk '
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
    take_mutex
    if mkdir "$LOCK" 2>/dev/null; then
      TMPF="$LOCK/.owner.$$"
      # abort_claim <msg> — undo the mkdir so a failed claim leaves no lock.
      abort_claim() {
        rm -f "$TMPF" "$OWNER"
        rmdir "$LOCK" 2>/dev/null || die "$1; cannot remove $LOCK, it stays"
        die "$1; lock removed"
      }
      GEN="$(next_gen)" || abort_claim "cannot read the Run log for the generation"
      valid_gen "$GEN" || abort_claim "bad generation from the Run log: '$GEN'"
      printf 'thread %s\ngeneration %s\n' "$THREAD" "$GEN" 2>/dev/null > "$TMPF" || abort_claim "cannot write $TMPF"
      mv "$TMPF" "$OWNER" 2>/dev/null || abort_claim "cannot write $OWNER"
      # The claim line, through intake-log.sh (its hold passes: the owner file
      # names this thread and gen), so next_gen and Attribution read one format.
      CLAIM_TEXT="$(mktemp "${TMPDIR:-/tmp}/intake-claim.XXXXXX")" || abort_claim "cannot make the claim line's text file"
      printf 'claimed gen %s\nthread %s\n' "$GEN" "$THREAD" > "$CLAIM_TEXT" || abort_claim "cannot write $CLAIM_TEXT"
      LOG_OUT="$(bash "$(dirname "$0")/intake-log.sh" "$DOCDIR" "$THREAD" "$GEN" owner - "$CLAIM_TEXT" 2>&1)" \
        || abort_claim "cannot log the claim: $LOG_OUT"
      echo "intake-lock: claimed gen $GEN"
      exit 0
    fi
    [ -d "$LOCK" ] || die "mkdir $LOCK failed and it does not exist"
    read_owner
    if [ -n "$O_THREAD" ] && [ "$O_THREAD" = "$THREAD" ] && valid_gen "$O_GEN"; then
      echo "intake-lock: held gen $O_GEN"
      exit 0
    fi
    print_owner
    exit 3
    ;;
  hold|release)
    [ $# -eq 4 ] || usage "$CMD takes <docdir> <threadId> <gen>"
    THREAD="$3"; GEN="$4"; check_thread "$THREAD"; check_gen "$GEN"
    # hold only reads, so it takes no mutex and writes nothing under <docdir>.
    [ "$CMD" = hold ] || take_mutex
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
    take_mutex
    if [ ! -d "$LOCK" ]; then
      echo "intake-lock: no lock"
      exit 3
    fi
    # Never move a lock the user was not asked about. The mutex keeps every
    # claim and release out until the move is done.
    if ! owner_is "$ETHREAD" "$EGEN"; then
      print_state
      echo "intake-lock: not moved: expected owner $ETHREAD gen $EGEN"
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
    if ! mv "$LOCK" "$dest" 2>/dev/null; then
      echo "intake-lock: move failed"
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
