#!/usr/bin/env bash
# Tests for dev-workflow/scripts/intake-lock.sh: claim (fresh, its own Run log
# line and the next claim after a release, a failed log write, after earlier
# generations, legacy Run log in requirements.md, held by another thread,
# missing owner file, re-claim by the holder), hold and release by the right
# and wrong thread or generation, release then re-claim, a claim that fails
# after its mkdir (no lock left), move-stale (named and unknown owner, an owner
# other than the expected one refused, an existing destination never
# overwritten, no lock, an owner file naming no thread, an own owner file with
# no valid gen), the mutex (move-stale waits for it and sees a release and
# re-claim made under it, every verb releases it, a failed pid write or signal
# during acquisition leaves no mutex, a live holder is waited for
# and never removed, a dead holder's mutex is never removed and the error
# carries the removal command, hold takes no mutex), a mkdir that is not atomic
# (a success on a held mutex does not take it; racing claims still have one
# winner), a read-only doc dir (hold passes, claim fails at once with mkdir's
# reason) and usage.
#
# Every case uses a fresh doc dir under a temp dir.
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../scripts/intake-lock.sh"

PASS=0
FAIL=0
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

ok()  { PASS=$((PASS + 1)); echo "ok: $1"; }
bad() { FAIL=$((FAIL + 1)); echo "FAIL: $1" >&2; }

# run <args...> — sets OUT and RC.
run() { OUT="$(bash "$SCRIPT" "$@" 2>&1)"; RC=$?; }

expect() { # expect <name> <rc> <first-line regex>
  if [ "$RC" -eq "$2" ] && printf '%s\n' "$OUT" | head -1 | grep -Eq "$3"; then ok "$1"
  else bad "$1: want rc $2 and /$3/, got rc $RC: $OUT"; fi
}

new_dir() { D="$TMP/$1"; mkdir -p "$D"; }

run_log() { # run_log <file> <lines...> — a run file whose Run log holds the lines
  f="$1"; shift
  { echo "# k run state"; echo; echo "## Status"; echo "Draft"; echo; echo "## Run log"
    for l in "$@"; do echo "- $l"; done; } > "$f"
}

# --- claim -------------------------------------------------------------------
new_dir fresh
run claim "$D" thread-a
expect "claim fresh dir is gen 1" 0 '^intake-lock: claimed gen 1$'
if [ "$(cat "$D/owner.lock/owner")" = "$(printf 'thread thread-a\ngeneration 1')" ]; then ok "claim writes owner file"
else bad "claim owner file: $(cat "$D/owner.lock/owner" 2>&1)"; fi

# claim logs its own Run log line, so a worker handoff (A releases as at W4,
# B claims as at WS2) numbers B g+1 with no Run log write by either caller.
new_dir claim-logs
run claim "$D" thread-a
expect "claim-logs: A claims gen 1" 0 '^intake-lock: claimed gen 1$'
claim_lines() { grep -E '^- [0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2} \| owner \| claimed gen '"$1"' \| head - \| thread '"$2"'$' "$D/run-state.md" | wc -l | tr -d ' '; }
[ "$(claim_lines 1 thread-a)" = 1 ] && [ "$(grep -c '| owner | claimed gen' "$D/run-state.md")" = 1 ] \
  && ok "claim-logs: one claimed gen 1 line naming A" || bad "claim-logs: run-state.md: $(cat "$D/run-state.md" 2>&1)"
run claim "$D" thread-a
expect "claim-logs: A's re-claim is held" 0 '^intake-lock: held gen 1$'
[ "$(grep -c '| owner | claimed gen' "$D/run-state.md")" = 1 ] && ok "claim-logs: held gen logs nothing" || bad "claim-logs: held gen logged: $(cat "$D/run-state.md")"
run release "$D" thread-a 1
expect "claim-logs: A releases" 0 '^intake-lock: released gen 1$'
run claim "$D" thread-b
expect "claim-logs: B claims gen 2" 0 '^intake-lock: claimed gen 2$'
[ "$(sed -n 2p "$D/owner.lock/owner")" = "generation 2" ] && ok "claim-logs: owner file generation 2" || bad "claim-logs: owner file: $(cat "$D/owner.lock/owner")"
[ "$(claim_lines 2 thread-b)" = 1 ] && ok "claim-logs: one claimed gen 2 line naming B" || bad "claim-logs: run-state.md: $(cat "$D/run-state.md")"

# A claim whose Run log line cannot be written leaves no lock and no line:
# a stand-in mktemp fails for intake-log.sh's temp file only.
new_dir claim-log-fails
mkdir -p "$TMP/mktemp-fail"
{ echo '#!/usr/bin/env bash'
  echo 'case "$1" in *intake-claim*) exec '"\"$(command -v mktemp)\""' "$@" ;; esac'
  echo 'exit 1'; } > "$TMP/mktemp-fail/mktemp"
chmod +x "$TMP/mktemp-fail/mktemp"
OUT="$(PATH="$TMP/mktemp-fail:$PATH" bash "$SCRIPT" claim "$D" thread-a 2>&1)"; RC=$?
expect "claim-log-fails: exit 1" 1 '^intake-lock: error: cannot log the claim'
[ ! -e "$D/owner.lock" ] && [ ! -e "$D/run-state.md" ] && ok "claim-log-fails: no lock, no Run log" || bad "claim-log-fails left: $(ls -A "$D")"
run claim "$D" thread-a
expect "claim-log-fails: the next claim is gen 1" 0 '^intake-lock: claimed gen 1$'

new_dir prior
run_log "$D/run-state.md" \
  "2026-12-01 10:00 | owner | claimed gen 1 | head aaa | thread t1" \
  "2026-12-02 10:00 | owner | claimed gen 4 | head bbb | thread t2" \
  "2026-12-02 11:00 | owner | stale lock moved to x (user) | head bbb | owner t2 gen 4" \
  "2026-12-02 12:00 | owner | claimed gen 2 | head ccc | thread t3"
run claim "$D" thread-a
expect "claim after prior gens is highest + 1" 0 '^intake-lock: claimed gen 5$'

new_dir outside-log
{ echo "## Notes"; echo "- x | owner | claimed gen 7 | head a |"; echo "## Run log"; echo "- y | owner | claimed gen 2 | head a |"; } > "$D/run-state.md"
run claim "$D" thread-a
expect "claim reads only the Run log section" 0 '^intake-lock: claimed gen 3$'

new_dir legacy
run_log "$D/requirements.md" "2026-11-01 10:00 | owner | claimed gen 3 | head aaa | thread t1"
run claim "$D" thread-a
expect "claim legacy Run log in requirements.md" 0 '^intake-lock: claimed gen 4$'

new_dir both
run_log "$D/requirements.md" "x | owner | claimed gen 9 | head a |"
run_log "$D/run-state.md" "x | owner | claimed gen 2 | head a |"
run claim "$D" thread-a
expect "claim prefers run-state.md over requirements.md" 0 '^intake-lock: claimed gen 3$'

new_dir concurrent
run claim "$D" thread-a
run claim "$D" thread-b
expect "second claim by another thread names the owner" 3 '^intake-lock: owner thread thread-a gen 1$'
run claim "$D" thread-a
expect "re-claim by the holder is held" 0 '^intake-lock: held gen 1$'

new_dir race
for t in r1 r2 r3 r4 r5; do bash "$SCRIPT" claim "$D" "$t" > "$D.$t.out" 2>&1 & done
wait
won="$(cat "$D".*.out | grep -c '^intake-lock: claimed gen 1$')"
lost="$(cat "$D".*.out | grep -Ec '^intake-lock: owner (thread r[1-5] gen 1|unknown)')"
[ "$won" -eq 1 ] && [ "$lost" -eq 4 ] && ok "concurrent claims: exactly one wins" || bad "concurrent claims: won=$won lost=$lost"

# A mkdir that is not atomic (uutils coreutils, the default on Ubuntu 26.04,
# reports success to callers racing to make one path). Two stand-ins on PATH,
# each wrapping the real mkdir: `ok` reports success for a path that exists;
# `slow` checks, waits, then creates and ignores EEXIST, so every caller that
# checks before the first create succeeds.
REAL_MKDIR="$(command -v mkdir)"
for kind in ok slow; do
  mkdir -p "$TMP/mkdir-$kind"
  { echo '#!/usr/bin/env bash'
    if [ "$kind" = ok ]; then
      echo "\"$REAL_MKDIR\" \"\$1\" 2>/dev/null; exit 0"
    else
      echo 'if [ -e "$1" ] || [ -L "$1" ]; then echo "mkdir: $1: File exists" >&2; exit 1; fi'
      echo 'sleep 0.3'
      echo "\"$REAL_MKDIR\" \"\$1\" 2>/dev/null || [ -d \"\$1\" ]"
    fi; } > "$TMP/mkdir-$kind/mkdir"
  chmod +x "$TMP/mkdir-$kind/mkdir"
done

new_dir mkdir-not-atomic-holder
mkdir "$D/owner.lock.mutex"; echo "$$" > "$D/owner.lock.mutex/pid"
export INTAKE_LOCK_MUTEX_TRIES=3
OUT="$(PATH="$TMP/mkdir-ok:$PATH" bash "$SCRIPT" claim "$D" thread-a 2>&1)"; RC=$?
unset INTAKE_LOCK_MUTEX_TRIES
expect "a mkdir success on a held mutex does not take it" 1 "^intake-lock: error: cannot take $D/owner.lock.mutex after 3 tries; holder pid $$ \\(running\\)$"
[ "$(cat "$D/owner.lock.mutex/pid" 2>/dev/null)" = "$$" ] && [ ! -e "$D/owner.lock" ] && ok "the holder's pid stays and no lock is made" || bad "mutex taken over: pid $(cat "$D/owner.lock.mutex/pid" 2>&1), $(ls -A "$D")"

new_dir race-mkdir-not-atomic
for t in r1 r2 r3 r4 r5; do PATH="$TMP/mkdir-slow:$PATH" bash "$SCRIPT" claim "$D" "$t" > "$D.$t.out" 2>&1 & done
wait
won="$(cat "$D".*.out | grep -c '^intake-lock: claimed gen 1$')"
lost="$(cat "$D".*.out | grep -Ec '^intake-lock: owner (thread r[1-5] gen 1|unknown)')"
[ "$won" -eq 1 ] && [ "$lost" -eq 4 ] && ok "concurrent claims with a non-atomic mkdir: exactly one wins" || bad "concurrent claims with a non-atomic mkdir: won=$won lost=$lost: $(cat "$D".*.out)"
[ ! -e "$D/owner.lock.mutex" ] && ok "the non-atomic race leaves no mutex" || bad "non-atomic race left a mutex: $(ls -A "$D")"

new_dir interrupted
mkdir "$D/owner.lock"
run claim "$D" thread-a
expect "claim with no owner file is unknown owner" 3 '^intake-lock: owner unknown'

new_dir held-other-gen
run claim "$D" thread-a
printf 'thread thread-a\ngeneration 7\n' > "$D/owner.lock/owner"
run claim "$D" thread-a
expect "re-claim by the named thread is held at the file's gen" 0 '^intake-lock: held gen 7$'

if [ "$(id -u)" -eq 0 ]; then
  echo "skip: unreadable Run log (running as root)"
else
  new_dir unreadable-log
  run_log "$D/run-state.md" "x | owner | claimed gen 2 | head a |"
  chmod 000 "$D/run-state.md"
  run claim "$D" thread-a
  chmod 644 "$D/run-state.md"
  expect "claim with an unreadable Run log fails with 1" 1 '^intake-lock: error: '
  [ ! -e "$D/owner.lock" ] && ok "failed claim leaves no lock" || bad "failed claim left $(ls -A "$D/owner.lock" 2>&1)"
  run claim "$D" thread-a
  expect "claim after the Run log is readable again" 0 '^intake-lock: claimed gen 3$'
fi

# --- hold / release ----------------------------------------------------------
new_dir hold
run claim "$D" thread-a
run hold "$D" thread-a 1
expect "hold by right thread and gen" 0 '^intake-lock: held gen 1$'
run hold "$D" thread-b 1
expect "hold by wrong thread" 3 '^intake-lock: owner thread thread-a gen 1$'
run hold "$D" thread-a 2
expect "hold by wrong gen" 3 '^intake-lock: owner thread thread-a gen 1$'
run release "$D" thread-b 1
expect "release by wrong thread refused" 3 '^intake-lock: owner thread thread-a'
run release "$D" thread-a 2
expect "release by wrong gen refused" 3 '^intake-lock: owner thread thread-a'
[ -f "$D/owner.lock/owner" ] && ok "refused release keeps the lock" || bad "refused release removed the lock"
run release "$D" thread-a 1
expect "release by holder" 0 '^intake-lock: released gen 1$'
[ ! -e "$D/owner.lock" ] && ok "release removes the lock dir" || bad "lock dir still present after release"
run hold "$D" thread-a 1
expect "hold after release" 3 '^intake-lock: no lock$'
run_log "$D/run-state.md" "x | owner | claimed gen 1 | head a | thread thread-a"
run claim "$D" thread-b
expect "re-claim after release is next gen" 0 '^intake-lock: claimed gen 2$'

new_dir hold-unknown
mkdir "$D/owner.lock"
run hold "$D" thread-a 1
expect "hold with no owner file" 3 '^intake-lock: owner unknown'
run release "$D" thread-a 1
expect "release with no owner file refused" 3 '^intake-lock: owner unknown'

new_dir release-extra
run claim "$D" thread-a
touch "$D/owner.lock/stray"
run release "$D" thread-a 1
expect "release refuses a lock holding other files" 1 '^intake-lock: error: '
[ -f "$D/owner.lock/owner" ] && ok "refused release keeps owner file" || bad "owner removed despite stray file"

# --- move-stale --------------------------------------------------------------
new_dir stale
run claim "$D" thread-a
export INTAKE_LOCK_TS=20261204T100000Z; run move-stale "$D" thread-a 1; unset INTAKE_LOCK_TS
expect "move-stale names the destination" 0 "^intake-lock: moved to $D/owner.lock.stale-1-20261204T100000Z$"
[ ! -e "$D/owner.lock" ] && [ -f "$D/owner.lock.stale-1-20261204T100000Z/owner" ] && ok "move-stale moved the lock" || bad "move-stale did not move the lock"
run claim "$D" thread-b
expect "claim after move-stale is the next gen" 0 '^intake-lock: claimed gen 2$'
[ "$(grep -c '| owner | claimed gen' "$D/run-state.md")" -eq 2 ] && ok "move-stale then claim logs one claim line" || bad "claim lines after move-stale: $(cat "$D/run-state.md")"
mkdir "$D/owner.lock.stale-2-20261204T100000Z" "$D/owner.lock.stale-2-20261204T100000Z-2"
run move-stale "$D" thread-a 1
expect "move-stale refuses an owner other than the expected one" 3 '^intake-lock: owner thread thread-b gen 2$'
printf '%s\n' "$OUT" | grep -q '^intake-lock: not moved: expected owner thread-a gen 1$' && ok "refusal names the expected owner" || bad "refusal line missing: $OUT"
[ "$(sed -n 1p "$D/owner.lock/owner")" = "thread thread-b" ] && ok "refused move-stale leaves the lock" || bad "refused move-stale changed the lock"
run move-stale "$D" thread-b 1
expect "move-stale refuses the right thread at another gen" 3 '^intake-lock: owner thread thread-b gen 2$'
run move-stale "$D" unknown unknown
expect "move-stale unknown refuses a lock with an owner file" 3 '^intake-lock: owner thread thread-b gen 2$'
[ -f "$D/owner.lock/owner" ] && ok "unknown refusal leaves the lock" || bad "unknown refusal moved the lock"
export INTAKE_LOCK_TS=20261204T100000Z; run move-stale "$D" thread-b 2; unset INTAKE_LOCK_TS
expect "move-stale skips existing destinations" 0 "^intake-lock: moved to $D/owner.lock.stale-2-20261204T100000Z-3$"
if [ -z "$(ls -A "$D/owner.lock.stale-2-20261204T100000Z")" ] && [ -z "$(ls -A "$D/owner.lock.stale-2-20261204T100000Z-2")" ] \
  && [ "$(sed -n 1p "$D/owner.lock.stale-1-20261204T100000Z/owner")" = "thread thread-a" ]; then
  ok "move-stale never overwrites or nests into an existing path"
else bad "existing stale dirs were changed"; fi

new_dir stale-unknown
mkdir "$D/owner.lock"
run move-stale "$D" thread-a 1
expect "move-stale named owner refuses an owner-less lock" 3 '^intake-lock: owner unknown \(no owner file\)$'
export INTAKE_LOCK_TS=20261204T110000Z; run move-stale "$D" unknown unknown; unset INTAKE_LOCK_TS
expect "move-stale unknown owner" 0 "^intake-lock: moved to $D/owner.lock.stale-unknown-20261204T110000Z$"
run move-stale "$D" unknown unknown
expect "move-stale with no lock (moved first)" 3 '^intake-lock: no lock$'

new_dir stale-unknown-claimed
mkdir "$D/owner.lock"
printf 'thread thread-c\ngeneration 2\n' > "$D/owner.lock/owner"
run move-stale "$D" unknown unknown
expect "move-stale unknown refuses once an owner file appears" 3 '^intake-lock: owner thread thread-c gen 2$'
[ -f "$D/owner.lock/owner" ] && ok "lock claimed after the question stays" || bad "claimed lock was moved"

new_dir stale-no-gen
mkdir "$D/owner.lock"
printf 'thread thread-d\n' > "$D/owner.lock/owner"
export INTAKE_LOCK_TS=20261204T120000Z; run move-stale "$D" thread-d unknown; unset INTAKE_LOCK_TS
expect "move-stale named thread with unknown gen" 0 "^intake-lock: moved to $D/owner.lock.stale-unknown-20261204T120000Z$"

# An owner file that names no thread is `owner unknown`, and move-stale
# `unknown unknown` moves it.
new_dir stale-no-thread
mkdir "$D/owner.lock"
printf 'generation 4\n' > "$D/owner.lock/owner"
run claim "$D" thread-a
expect "claim with an owner file naming no thread is unknown owner" 3 '^intake-lock: owner unknown \(owner file names no thread\)$'
export INTAKE_LOCK_TS=20261204T130000Z; run move-stale "$D" unknown unknown; unset INTAKE_LOCK_TS
expect "move-stale unknown moves an owner file naming no thread" 0 "^intake-lock: moved to $D/owner.lock.stale-unknown-20261204T130000Z$"
[ ! -e "$D/owner.lock" ] && ok "owner file naming no thread was moved" || bad "owner file naming no thread stayed"

# This thread's own owner file with no valid generation is not `held`: it is
# an owner with gen unknown, which only Stale lock recovers.
new_dir own-no-gen
mkdir "$D/owner.lock"
printf 'thread thread-a\n' > "$D/owner.lock/owner"
run claim "$D" thread-a
expect "re-claim of an own owner file with no gen is gen unknown" 3 '^intake-lock: owner thread thread-a gen unknown$'
printf 'thread thread-a\ngeneration abc\n' > "$D/owner.lock/owner"
run claim "$D" thread-a
expect "re-claim of an own owner file with a non-numeric gen is gen unknown" 3 '^intake-lock: owner thread thread-a gen unknown$'
export INTAKE_LOCK_TS=20261204T140000Z; run move-stale "$D" thread-a unknown; unset INTAKE_LOCK_TS
expect "move-stale recovers an own lock with gen unknown" 0 "^intake-lock: moved to $D/owner.lock.stale-unknown-20261204T140000Z$"

# --- mutex -------------------------------------------------------------------
# move-stale's re-read and move run under the mutex: a release and a new claim
# that hold the mutex first are seen by the re-read, and the new lock stays.
new_dir mutex-race
run claim "$D" thread-a
mkdir "$D/owner.lock.mutex"; echo "$$" > "$D/owner.lock.mutex/pid"
bash "$SCRIPT" move-stale "$D" thread-a 1 > "$D.ms.out" 2>&1 &
ms_pid=$!
sleep 1
# A release by thread-a and a claim by thread-b, both inside the mutex.
rm "$D/owner.lock/owner"; rmdir "$D/owner.lock"
mkdir "$D/owner.lock"; printf 'thread thread-b\ngeneration 2\n' > "$D/owner.lock/owner"
rm "$D/owner.lock.mutex/pid"; rmdir "$D/owner.lock.mutex"
wait "$ms_pid"; RC=$?; OUT="$(cat "$D.ms.out")"
expect "move-stale waits for the mutex and refuses the new owner" 3 '^intake-lock: owner thread thread-b gen 2$'
[ "$(sed -n 1p "$D/owner.lock/owner" 2>/dev/null)" = "thread thread-b" ] && ok "the new owner's lock stays" || bad "the new owner's lock was moved"

new_dir mutex-clean
run claim "$D" thread-a; run hold "$D" thread-a 1; run claim "$D" thread-b; run release "$D" thread-a 1
run claim "$D" thread-a; run move-stale "$D" thread-a 1; run hold "$D" thread-a 1
[ ! -e "$D/owner.lock.mutex" ] && ok "every verb releases the mutex" || bad "mutex left: $(ls -A "$D")"

# A zero file size limit allows the exclusive create but fails the pid write.
# Ignore SIGXFSZ so the write returns an error to the shell.
new_dir mutex-write
OUT="$(trap '' XFSZ; ulimit -f 0; INTAKE_LOCK_MUTEX_TRIES=1 bash "$SCRIPT" claim "$D" thread-a 2>&1)"; RC=$?
if [ "$RC" -eq 1 ] && printf '%s\n' "$OUT" | grep -Fq "cannot write $D/owner.lock.mutex/pid" && [ ! -e "$D/owner.lock.mutex" ] && [ ! -e "$D/owner.lock" ]; then
  ok "a failed pid write leaves no mutex or lock"
else bad "failed pid write: rc $RC, left $(ls -A "$D"): $OUT"; fi

# Trace into take_mutex and signal the script just before it records ownership.
new_dir mutex-signal
cat > "$TMP/signal-before-owner" <<'EOF'
set -T
trap 'if [ "$BASH_COMMAND" = HAVE_MUTEX=1 ] && [ -f "$MUTEX/pid" ]; then kill -TERM "$$"; fi' DEBUG
EOF
OUT="$(BASH_ENV="$TMP/signal-before-owner" bash "$SCRIPT" claim "$D" thread-a 2>&1)"; RC=$?
if [ "$RC" -eq 1 ] && [ ! -e "$D/owner.lock.mutex" ] && [ ! -e "$D/owner.lock" ]; then
  ok "TERM after exclusive create leaves no mutex or lock"
else bad "TERM after exclusive create: rc $RC, left $(ls -A "$D"): $OUT"; fi

# rm_cmd <dir> — the removal command the busy error names for <dir>'s mutex.
rm_cmd() { echo "rm -f '$1/owner.lock.mutex/pid' && rmdir '$1/owner.lock.mutex'"; }
# has_line <name> <fixed string> — OUT holds the line.
has_line() { printf '%s\n' "$OUT" | grep -Fqx -- "$2" && ok "$1" || bad "$1: no line '$2' in: $OUT"; }

new_dir mutex-busy
run claim "$D" thread-a
mkdir "$D/owner.lock.mutex"; echo "$$" > "$D/owner.lock.mutex/pid"
export INTAKE_LOCK_MUTEX_TRIES=3; run release "$D" thread-a 1; unset INTAKE_LOCK_MUTEX_TRIES
expect "a mutex held by a live process is an error after the tries" 1 "^intake-lock: error: cannot take $D/owner.lock.mutex after 3 tries; holder pid $$ \\(running\\)$"
has_line "the busy error names the removal command" "intake-lock: once no intake-lock.sh runs on $D, remove it with: $(rm_cmd "$D")"
[ "$(cat "$D/owner.lock.mutex/pid")" = "$$" ] && [ -f "$D/owner.lock/owner" ] && ok "a live holder's mutex is never removed" || bad "live mutex removed"
run hold "$D" thread-a 1
expect "hold passes while another call holds the mutex" 0 '^intake-lock: held gen 1$'
rm "$D/owner.lock.mutex/pid"; rmdir "$D/owner.lock.mutex"
mkdir "$D/owner.lock.mutex"; touch -t 202001010000 "$D/owner.lock.mutex"
export INTAKE_LOCK_MUTEX_TRIES=2; run claim "$D" thread-b; unset INTAKE_LOCK_MUTEX_TRIES
expect "an old mutex with no pid is busy, not removed" 1 '^intake-lock: error: cannot take .* after 2 tries; holder pid none recorded$'
[ -d "$D/owner.lock.mutex" ] && ok "an old mutex with no pid stays" || bad "an old mutex with no pid was removed"
rmdir "$D/owner.lock.mutex"

# A dead holder's mutex is never removed automatically: a finishing holder can
# lose it to a new caller between any check and a removal.
new_dir mutex-dead
( exit 0 ) & dead=$!; wait "$dead"
mkdir "$D/owner.lock.mutex"; echo "$dead" > "$D/owner.lock.mutex/pid"
export INTAKE_LOCK_MUTEX_TRIES=3; run claim "$D" thread-a; unset INTAKE_LOCK_MUTEX_TRIES
expect "a mutex whose holder died is an error, not removed" 1 "^intake-lock: error: cannot take $D/owner.lock.mutex after 3 tries; holder pid $dead \\(not running on this machine\\)$"
has_line "the dead-holder error names the removal command" "intake-lock: once no intake-lock.sh runs on $D, remove it with: $(rm_cmd "$D")"
[ "$(cat "$D/owner.lock.mutex/pid" 2>/dev/null)" = "$dead" ] && [ ! -e "$D/owner.lock" ] && ok "a dead holder's mutex stays and no lock is made" || bad "dead mutex: $(ls -A "$D")"
eval "$(rm_cmd "$D")"
run claim "$D" thread-a
expect "claim after a person runs the removal command" 0 '^intake-lock: claimed gen 1$'

new_dir mutex-quote
D="$D/it's"; mkdir "$D"
mkdir "$D/owner.lock.mutex"
export INTAKE_LOCK_MUTEX_TRIES=1; run claim "$D" thread-a; unset INTAKE_LOCK_MUTEX_TRIES
cmd="$(printf '%s\n' "$OUT" | sed -n 's/^intake-lock: once .* remove it with: //p')"
eval "$cmd"
[ ! -e "$D/owner.lock.mutex" ] && ok "the removal command quotes a path with a quote" || bad "removal command failed: $cmd"

# --- read-only doc dir -------------------------------------------------------
if [ "$(id -u)" -eq 0 ]; then
  echo "skip: read-only doc dir (running as root)"
else
  new_dir readonly
  run claim "$D" thread-a
  before="$(ls -A "$D")"
  chmod 555 "$D"
  export INTAKE_LOCK_MUTEX_TRIES=3; run hold "$D" thread-a 1; unset INTAKE_LOCK_MUTEX_TRIES
  expect "hold passes on a read-only doc dir" 0 '^intake-lock: held gen 1$'
  run hold "$D" thread-b 1
  expect "hold on a read-only doc dir still names another owner" 3 '^intake-lock: owner thread thread-a gen 1$'
  [ "$(ls -A "$D")" = "$before" ] && ok "hold writes nothing under the doc dir" || bad "hold wrote: $(ls -A "$D")"
  chmod 755 "$D"
  new_dir readonly-claim
  chmod 555 "$D"
  start=$SECONDS
  run claim "$D" thread-a
  took=$((SECONDS - start))
  chmod 755 "$D"
  expect "claim on a read-only doc dir fails with the real reason" 1 "^intake-lock: error: cannot create $D/owner.lock.mutex: .*Permission denied"
  [ "$took" -lt 5 ] && ok "claim on a read-only doc dir fails at once (${took}s)" || bad "claim on a read-only doc dir took ${took}s"
  [ ! -e "$D/owner.lock" ] && [ ! -e "$D/owner.lock.mutex" ] && ok "failed read-only claim leaves nothing" || bad "read-only claim left: $(ls -A "$D")"
fi

# --- usage -------------------------------------------------------------------
new_dir usage
run
expect "usage no args" 2 '^usage: '
run claim "$TMP/nope" thread-a
expect "usage missing docdir" 2 '^usage: '
run claim "$D"
expect "usage claim without thread" 2 '^usage: '
run claim "$D" "two words"
expect "usage thread with space" 2 '^usage: '
run hold "$D" thread-a x
expect "usage non-numeric gen" 2 '^usage: '
run hold "$D" thread-a 0
expect "usage zero gen" 2 '^usage: '
run move-stale "$D"
expect "usage move-stale without owner" 2 '^usage: '
run move-stale "$D" unknown 3
expect "usage move-stale unknown thread with a gen" 2 '^usage: '
run move-stale "$D" thread-a x
expect "usage move-stale bad gen" 2 '^usage: '
run frob "$D"
expect "usage unknown command" 2 '^usage: '
[ ! -e "$D/owner.lock" ] && [ ! -e "$D/owner.lock.mutex" ] && ok "usage errors create no lock or mutex" || bad "usage error left: $(ls -A "$D")"

echo "== test-intake-lock-sh: $PASS passed, $FAIL failed =="
[ "$FAIL" -eq 0 ]
