#!/usr/bin/env bash
# Tests for dev-workflow/scripts/intake-mail.sh: outbox/inbox/registry relay
# (AC-26, AC-27, AC-70), pieces posting at once (AC-60), MOVED gens and the
# AC-73 status verdicts, seen (AC-82) and fwd-id (AC-81 (2), AC-82).
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../scripts/intake-mail.sh"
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
expect_out() { if [ "$OUT" = "$2" ]; then ok "$1"; else bad "$1: got
$OUT
want
$2"; fi; }
has()   { if printf '%s\n' "$OUT" | grep -qxF -- "$2"; then ok "$1: has '$2'"; else bad "$1: no line '$2' in:
$OUT"; fi; }
hasnt() { if printf '%s\n' "$OUT" | grep -qxF -- "$2"; then bad "$1: unexpected line '$2'"; else ok "$1: no '$2'"; fi; }
txt() { printf '%s\n' "$2" > "$TMP/$1"; echo "$TMP/$1"; }

H="$TMP/h"
CD="$H/fix-gh-auth-coord"
ROOT="$H/pstack-intake"
mkdir -p "$ROOT" "$CD/item1"
bash "$LOCK" claim "$ROOT" C1 >/dev/null
bash "$LOCK" claim "$CD/item1" W1 >/dev/null
I1="$CD/item1"
DONE_F="$(txt done.md 'DONE: approved 1')"

echo "-- usage"
run post "$I1" W1 1 FOO "$DONE_F"; expect_rc "unknown kind" 2
run reply "$I1" C1 1 M-1 MERGED "$DONE_F"; expect_rc "unknown reply kind" 2
run nope; expect_rc "unknown subcommand" 2
run checked "$CD" C1 1 item1 yesterday; expect_rc "checked with a bad pass stamp" 2
MOVED_BAD="$(txt mb.md 'MOVED: pending Fix gh merge auth (2) left-held gen 1')"
run post "$I1" W1 1 MOVED "$MOVED_BAD"; expect_rc "MOVED with left-held before gen" 2

echo "-- hold failure writes nothing"
run post "$I1" W1 1 DONE "$DONE_F"; expect_out "post prints the M-id" "item1/M-1"
SUM="$(cksum < "$I1/outbox.md")"
run post "$I1" W1 2 DONE "$DONE_F"; expect_rc "post with a wrong gen" 1
[ "$(cksum < "$I1/outbox.md")" = "$SUM" ] && ok "outbox unchanged after hold failure" || bad "outbox changed after hold failure"
run reply "$I1" W1 1 M-1 ANSWER "$DONE_F"; expect_rc "reply by a non-coordinator" 1
[ ! -f "$I1/inbox.md" ] && ok "inbox not written after hold failure" || bad "inbox written after hold failure"
run ack "$CD" C1 7 item1/M-1; expect_rc "ack with a wrong gen" 1
[ ! -f "$CD/registry.md" ] && ok "registry not written after hold failure" || bad "registry written after hold failure"

echo "-- ack order, duplicates, lost wakeup, handling"
run post "$I1" W1 1 DONE "$DONE_F"; expect_out "second post" "item1/M-2"
run ack "$CD" C1 1 item1/M-2; expect_out "ack M-2 first" "acked item1/M-2"
run unacked "$CD"; has "reordered ack leaves M-1 unacked" "new item1/M-1 DONE"; hasnt "M-2 acked" "new item1/M-2 DONE"
run ack "$CD" C1 1 item1/M-2; expect_out "duplicate notification" "already acked item1/M-2"
[ "$(grep -c '| ack | item1/M-2' "$CD/registry.md")" -eq 1 ] && ok "duplicate ack written once" || bad "duplicate ack written twice"
run post "$I1" W1 1 DONE "$DONE_F"
run unacked "$CD"; has "a post with no send is listed (lost wakeup)" "new item1/M-3 DONE"
run handling "$CD" C1 1 item1/M-1; expect_rc "handling" 0
run unacked "$CD"; has "handling without ack" "recheck item1/M-1"
run handling "$CD" C1 1 item1/M-3 land 12; expect_out "handling land intent" "handling item1/M-3 land #12"
grep -qF '| handling | item1/M-3 | land #12' "$CD/registry.md" && ok "intent recorded as land #12" || bad "land intent not recorded"

echo "-- relay crash points (AC-70)"
Q_F="$(txt q.md 'OWNER QUESTION: Which base branch?
Context line one.')"
run post "$I1" W1 1 OWNER QUESTION "$Q_F"; expect_out "post OWNER QUESTION (two words)" "item1/M-4"
run handling "$CD" C1 1 item1/M-4
run unacked "$CD"; has "crash after handling, before reply" "ask item1/M-4"
ANS_F="$(txt ans.md 'main, and GraphQL client scope kept')"
run reply "$I1" C1 1 M-4 ANSWER "$ANS_F"; expect_out "reply prints R-1" "R-1"
run unacked "$CD"; has "crash after reply, before send" "resend R-1 re: item1/M-4"; hasnt "never re-ask" "ask item1/M-4"
run reply "$I1" C1 1 M-4 ANSWER "$ANS_F"; expect_out "a redo resends the written reply" "already R-1"
run inbox "$I1"; has "worker crash before consume: listed" "new R-1 re: item1/M-4 ANSWER"
run consume "$I1" W1 1 R-1; expect_out "consume" "consumed R-1"
run unacked "$CD"; has "after send, before ack: still resend" "resend R-1 re: item1/M-4"
run inbox "$I1"; expect_out "consume without effect" "redo R-1"
run consume "$I1" W1 1 R-1; expect_out "consume twice" "already consumed R-1"
EFF_F="$(txt eff.md 'based on main')"
run effect "$I1" W1 1 R-1 "$EFF_F"; expect_out "effect" "effect R-1"
run inbox "$I1"; expect_out "consumed with effect: no second action" "done R-1"
run ack "$CD" C1 1 item1/M-4
run unacked "$CD"; hasnt "acked question gone" "resend R-1 re: item1/M-4"
grep -qF 'GraphQL client scope kept' "$I1/inbox.md" && ok "reply text with a gate token written intact" || bad "reply text lost"

echo "-- current after rewrite (AC-27)"
printf '# Coordinator\nCurrent: C1\nGeneration: 1\nState: active\nSlug: fix-gh-auth-coord\n' > "$ROOT/coordinator.md"
run current "$ROOT"; has "current owner" "owner C1 gen 1"; has "current Current" "Current: C1"
printf '# Coordinator\nCurrent: C2\nGeneration: 2\nState: handing-off\nSuccessor-title: GraphQL migration (2)\nLock: left-held gen 1\nSlug: fix-gh-auth-coord\n' > "$ROOT/coordinator.md.tmp"
mv "$ROOT/coordinator.md.tmp" "$ROOT/coordinator.md"
run current "$ROOT"; has "current after rewrite" "Current: C2"; has "Successor-title" "Successor-title: GraphQL migration (2)"; has "Lock record" "Lock: left-held gen 1"

echo "-- two pieces post at once (AC-60)"
for p in a b; do mkdir -p "$I1/pieces/$p"; bash "$LOCK" claim "$I1/pieces/$p" "W$p" >/dev/null; done
( for _ in 1 2 3 4 5; do bash "$SCRIPT" post "$I1/pieces/a" Wa 1 DONE "$DONE_F" >/dev/null; done ) &
JA=$!
( for _ in 1 2 3 4 5; do bash "$SCRIPT" post "$I1/pieces/b" Wb 1 DONE "$DONE_F" >/dev/null; done ) &
JB=$!
( bash "$SCRIPT" post "$I1/pieces/a" Wa 1 DONE "$DONE_F" >/dev/null ) &
JC=$!
wait "$JA" "$JB" "$JC"
NA="$(grep -c '^- item1/a/M-' "$I1/pieces/a/outbox.md")"; NB="$(grep -c '^- item1/b/M-' "$I1/pieces/b/outbox.md")"
DA="$(grep -o '^- item1/a/M-[0-9]*' "$I1/pieces/a/outbox.md" | sort -u | wc -l | tr -d ' ')"
[ "$NA" -eq 6 ] && [ "$DA" -eq 6 ] && [ "$NB" -eq 5 ] && ok "both outboxes intact, distinct ids (a=$NA b=$NB)" || bad "pieces: a=$NA distinct=$DA b=$NB"
run unacked "$CD"; has "piece message listed" "new item1/b/M-5 DONE"

echo "-- MOVED gens"
mkdir -p "$CD/item2"; bash "$LOCK" claim "$CD/item2" W1 >/dev/null
I2="$CD/item2"
st_item() { OUT="$(bash "$SCRIPT" status "$CD" "$@" 2>&1 | grep "^$ITEM ")"; }
ITEM=item2
run post "$I2" W1 1 MOVED "$(txt m1.md 'MOVED: pending Fix gh merge auth (2) gen 1 left-held')"
st_item; has "pending shows moving, left-held parsed" "item2 moving from W1 gen 1 left-held"
run post "$I2" W1 1 MOVED "$(txt m2.md 'MOVED: now W2 gen 2')"
st_item; has "pending then now updates" "item2 active link W2 gen 2"
run post "$I2" W1 1 MOVED "$(txt m3.md 'MOVED: now W9 gen 2')"
st_item; has "a second now at the same gen updates nothing" "item2 active link W2 gen 2"
run post "$I2" W1 1 MOVED "$(txt m4.md 'MOVED: now W4 gen 4')"
run post "$I2" W1 1 MOVED "$(txt m5.md 'MOVED: now W3 gen 3')"
st_item; has "now gen 3 after now gen 4 is ignored" "item2 active link W4 gen 4"
run post "$I2" W1 1 MOVED "$(txt m6.md 'MOVED: pending Old (2) gen 2')"
st_item; has "a stale pending below the recorded gen is ignored" "item2 active link W4 gen 4"
run post "$I2" W1 1 MOVED "$(txt m7.md 'MOVED: pending New (5) gen 4')"
run post "$I2" W1 1 MOVED "$(txt m8.md 'MOVED: aborted gen 4')"
st_item; has "aborted at the pending gen leaves moving" "item2 active link W1 gen 4"

echo "-- aborted: the re-claimed gen, its own pending only"
I3="$CD/item3"; mkdir -p "$I3"
printf '# item3 run state\n\n## Run log\n- 2026-12-30 10:00 | owner | claimed gen 1 | head -\n' > "$I3/run-state.md"
bash "$LOCK" claim "$I3" W1 >/dev/null   # gen 2
ITEM=item3
run post "$I3" W1 2 MOVED "$(txt a1.md 'MOVED: pending Item three (2) gen 2')"
bash "$LOCK" release "$I3" W1 2 >/dev/null
printf -- '- 2026-12-30 10:05 | owner | claimed gen 2 | head -\n' >> "$I3/run-state.md"
bash "$LOCK" claim "$I3" W1 >/dev/null   # gen 3: the W5 re-claim
run post "$I3" W1 3 MOVED "$(txt a2.md 'MOVED: aborted gen 2')"
st_item; expect_out "aborted reports the re-claimed gen" "item3 active link W1 gen 3"
run post "$I3" W1 3 MOVED "$(txt a3.md 'MOVED: pending Item three (3) gen 3')"
run post "$I3" W1 3 MOVED "$(txt a4.md 'MOVED: aborted gen 2')"
st_item; has "an older abort leaves a newer pending moving" "item3 moving from W1 gen 3"
run post "$I3" W1 3 MOVED "$(txt a5.md 'MOVED: aborted gen 4')"
st_item; has "an abort above the pending gen is stale" "item3 moving from W1 gen 3"
mkdir -p "$CD/item4"; bash "$LOCK" claim "$CD/item4" W1 >/dev/null; ITEM=item4
run post "$CD/item4" W1 1 MOVED "$(txt b1.md 'MOVED: pending Item four (2) gen 1')"
run post "$CD/item4" W1 1 MOVED "$(txt b2.md 'MOVED: pending Item four (3) gen 3')"
run post "$CD/item4" W1 1 MOVED "$(txt b3.md 'MOVED: aborted gen 1')"
st_item; has "a late abort of an older pending, no link yet: still moving" "item4 moving from W1 gen 3"

echo "-- unacked: a ceiling Stale question made moot by its abort"
QSC="$(txt qsc.md 'OWNER QUESTION: Stale lock: predecessor W1 gen 1, planned ceiling handoff; predecessor deleted at WS1')"
I5="$CD/item5"; mkdir -p "$I5"; bash "$LOCK" claim "$I5" W1 >/dev/null
run post "$I5" W1 1 MOVED "$(txt c1.md 'MOVED: pending Item five (2) gen 1 left-held')"
run post "$I5" W1 1 OWNER QUESTION "$QSC"; expect_out "ceiling Stale question" "item5/M-2"
run unacked "$CD"; has "Stale question, no abort: ask" "ask item5/M-2"
run post "$I5" W1 1 MOVED "$(txt c2.md 'MOVED: aborted gen 1')"
run unacked "$CD"; has "abort at the pending gen: moot" "moot item5/M-2"; hasnt "a moot question is never asked" "ask item5/M-2"
I6="$CD/item6"; mkdir -p "$I6"; bash "$LOCK" claim "$I6" W1 >/dev/null
run post "$I6" W1 1 MOVED "$(txt c3.md 'MOVED: pending Item six (2) gen 1 left-held')"
run post "$I6" W1 1 OWNER QUESTION "$QSC"
run post "$I6" W1 1 MOVED "$(txt c4.md 'MOVED: aborted gen 2')"
run unacked "$CD"; has "abort of another gen: still ask" "ask item6/M-2"; hasnt "abort of another gen: not moot" "moot item6/M-2"
I7="$CD/item7q"; mkdir -p "$I7"; bash "$LOCK" claim "$I7" W1 >/dev/null
run post "$I7" W1 1 MOVED "$(txt c5.md 'MOVED: pending Item seven (2) gen 1')"
run post "$I7" W1 1 OWNER QUESTION "$QSC"
run post "$I7" W1 1 MOVED "$(txt c6.md 'MOVED: aborted gen 1')"
run unacked "$CD"; has "a question after a pending that is not left-held: ask" "ask item7q/M-2"

echo "-- AC-73 verdicts"
T0=2026-12-30T10:00:00Z; T1=2026-12-30T11:00:00Z; T2=2026-12-30T12:00:00Z; T3=2026-12-30T13:00:00Z
K=0
# scen: new item with P (gen 1) posting MOVED pending at T0
scen() {
  K=$((K + 1)); ITEM="s$K"; D="$CD/$ITEM"; mkdir -p "$D"
  bash "$LOCK" claim "$D" P >/dev/null
  INTAKE_MAIL_NOW=$T0 bash "$SCRIPT" post "$D" P 1 MOVED "$(txt pend.md 'MOVED: pending Fix gh merge auth (2) gen 1')" >/dev/null
}
at() { local t="$1"; shift; INTAKE_MAIL_NOW="$t" bash "$SCRIPT" "$@" >/dev/null || bad "setup: $* at $t"; }
verdict() { st_item "$@"; OUT="$(printf '%s\n' "$OUT" | grep -v ' moving from ' | sed "s/^$ITEM //")"; }
QS="$(txt qs.md 'OWNER QUESTION: Stale lock: predecessor P gen 1, planned ceiling handoff; predecessor deleted at WS1')"

scen; verdict --stopped P; expect_out "pending, predecessor idle, successor not found: nudge predecessor" "nudge P"
verdict --stopped P --successor $ITEM S; expect_out "predecessor idle, successor running: wait" "wait"
at $T1 post "$D" P 1 MOVED "$(txt now.md 'MOVED: now S gen 2')"
st_item --stopped P; expect_out "late now updates the link, never replace" "$ITEM active link S gen 2"

scen; at $T0 post "$D" P 1 OWNER QUESTION "$QS"
verdict --gone P; expect_out "predecessor gone + unanswered Stale question: wait" "wait"

scen; verdict --gone P; expect_out "predecessor gone, no successor, no message: replace" "replace"

scen; verdict --gone P --successor $ITEM S --stopped S; expect_out "successor stopped, not nudged: nudge" "nudge S"
at $T1 nudged "$CD" C1 1 $ITEM S; at $T1 checked "$CD" C1 1 $ITEM $T1
verdict --gone P --successor $ITEM S --stopped S; expect_out "nudged, no progress: replace" "replace"

scen; verdict --stopped P; expect_out "predecessor stopped: nudge predecessor" "nudge P"

scen; at $T0 post "$D" P 1 OWNER QUESTION "$QS"; at $T1 reply "$D" C1 1 M-2 ANSWER "$ANS_F"
verdict --gone P --successor $ITEM S --stopped S; expect_out "C1: Stale M-id sent, reply written, successor stopped: nudge" "nudge S"
at $T2 nudged "$CD" C1 1 $ITEM S
verdict --gone P --successor $ITEM S --stopped S; expect_out "C1: nudged, no progress: replace" "replace"

scen; at $T0 post "$D" P 1 OWNER QUESTION "$QS"; at $T1 reply "$D" C1 1 M-2 ANSWER "$ANS_F"
verdict --gone P S --successor $ITEM S; expect_out "reply written, not consumed, successor gone: replace" "replace"

scen; verdict --stopped P S --successor $ITEM S
has "predecessor idle + successor stopped: nudge predecessor" "nudge P"; has "... and nudge successor" "nudge S"
at $T1 nudged "$CD" C1 1 $ITEM P; at $T1 nudged "$CD" C1 1 $ITEM S; at $T1 checked "$CD" C1 1 $ITEM $T1
verdict --stopped P S --successor $ITEM S; expect_out "both nudged, no progress: delete predecessor" "delete P"
verdict --gone P --stopped S --successor $ITEM S; expect_out "then predecessor gone: replace" "replace"

scen; at $T1 nudged "$CD" C1 1 $ITEM S; at $T1 checked "$CD" C1 1 $ITEM $T1
verdict --gone P --stopped S --successor $ITEM S; expect_out "D1: nudged successor ends completed with no write: replace" "replace"

scen; at $T0 post "$D" P 1 OWNER QUESTION "$QS"
verdict --gone P --stopped S --successor $ITEM S; expect_out "successor completed, its Stale question unanswered: wait" "wait"

scen; at $T0 post "$D" P 1 OWNER QUESTION "$QS"; at $T0 reply "$D" C1 1 M-2 ANSWER "$ANS_F"
bash "$LOCK" move-stale "$D" P 1 >/dev/null; bash "$LOCK" claim "$D" S >/dev/null
at $T1 consume "$D" S 1 R-1
verdict --gone P --stopped S --successor $ITEM S; expect_out "Stale reply consumed, successor completed, no now: nudge" "nudge S"
at $T2 nudged "$CD" C1 1 $ITEM S
verdict --gone P --stopped S --successor $ITEM S; expect_out "no line after the nudge: replace" "replace"

scen; verdict --gone P --successor $ITEM S; expect_out "successor running, no new line: wait" "wait"
scen; verdict --stopped P --successor $ITEM S; expect_out "predecessor completed after W5, successor running WS1: wait" "wait"

scen; at $T1 post "$D" P 1 DONE "$DONE_F"
verdict --gone P; expect_out "no nudged/checked record: pending entry is the reference, a later line is progress" "wait"
at $T2 checked "$CD" C1 1 $ITEM $T2
verdict --gone P; expect_out "a line stamped before the last checked is not progress" "replace"
at $T3 post "$D" P 1 DONE "$DONE_F"
verdict --gone P; expect_out "a line stamped after the last checked is progress" "wait"

scen; at $T1 nudged "$CD" C1 1 $ITEM S; at $T2 post "$D" P 1 DONE "$DONE_F"
verdict --gone P --stopped S --successor $ITEM S; expect_out "progress after a nudge voids it: nudge again" "nudge S"

scen; QL="$(INTAKE_MAIL_NOW=$T0 bash "$SCRIPT" question "$CD" C1 1 $ITEM "$QS")"
[ "$QL" = "Q-1" ] && ok "question prints Q-1" || bad "question printed '$QL'"
verdict --gone P; expect_out "lock-less Stale question Q-1 unanswered: wait" "wait"
at $T1 reply "$D" C1 1 Q-1 ANSWER "$ANS_F"; at $T2 checked "$CD" C1 1 $ITEM $T2
verdict --gone P; expect_out "Q-1 answered, no progress since checked: replace" "replace"

echo "-- seen (AC-82)"
run seen "$CD" C1 1 thrE/0123456789ab item1; expect_rc "seen new" 0
run seen "$CD" C1 1 thrE/0123456789ab item9; expect_rc "seen twice" 3; expect_out "seen twice names the item" "already item1"
# the duplicate check waits for the registry mutex: a record another writer
# adds while holding it is seen, and nothing is written twice. A python3 shim
# on PATH marks the child's failed mkdir of the held mutex, so the record goes
# in only once the child is provably blocked on it.
REAL_PY="$(command -v python3)"; mkdir -p "$TMP/shim"
cat > "$TMP/shim/prologue.py" <<'EOF'
import os as _os
_mkdir = _os.mkdir
def _marking_mkdir(p, *a, **k):
    try:
        return _mkdir(p, *a, **k)
    except FileExistsError:
        if str(p).endswith("registry.md.mutex"):
            open(_os.environ["SEEN_BLOCKED"], "a").close()
        raise
_os.mkdir = _marking_mkdir
EOF
printf '#!/usr/bin/env bash\n{ cat "%s"; cat; } | "%s" "$@"\n' "$TMP/shim/prologue.py" "$REAL_PY" > "$TMP/shim/python3"
chmod +x "$TMP/shim/python3"
mkdir "$CD/registry.md.mutex"
( PATH="$TMP/shim:$PATH" SEEN_BLOCKED="$TMP/seen.blocked" bash "$SCRIPT" seen "$CD" C1 1 thrE/fedcba987654 item1 > "$TMP/seen.out" 2>&1; echo $? > "$TMP/seen.rc" ) &
n=0; while [ ! -e "$TMP/seen.blocked" ] && [ "$n" -lt 100 ]; do sleep 0.05; n=$((n + 1)); done
[ -e "$TMP/seen.blocked" ] && ok "seen blocked on the registry mutex" || bad "seen never tried the registry mutex"
printf -- '- 2026-12-30T10:00:00Z | seen | thrE/fedcba987654 | item7\n' >> "$CD/registry.md"
rmdir "$CD/registry.md.mutex"; wait
OUT="$(cat "$TMP/seen.out")"; RC="$(cat "$TMP/seen.rc")"
expect_rc "seen racing a writer" 3; expect_out "seen racing a writer names its item" "already item7"
[ "$(grep -c '| seen | thrE/fedcba987654 |' "$CD/registry.md")" -eq 1 ] && ok "one seen record" || bad "seen recorded twice"

echo "-- adopted run outside <coord-dir> (intake-adopt.sh)"
OLD="$H/PROJ-9-old-run"; mkdir -p "$OLD"; printf '# old\n\n## Approvals\nok\n' > "$OLD/requirements.md"
bash "$HERE/../scripts/intake-adopt.sh" "$OLD" "$CD" >/dev/null || bad "setup: adopt failed"
bash "$LOCK" claim "$OLD" W7 >/dev/null
run post "$OLD" W7 1 DONE "$DONE_F"; expect_out "adopted post" "PROJ-9-old-run/M-1"
run unacked "$CD"; has "adopted item's message listed" "new PROJ-9-old-run/M-1 DONE"
run post "$OLD" W7 1 MOVED "$(txt ad.md 'MOVED: pending Old run (2) gen 1')"
ITEM=PROJ-9-old-run; st_item; has "adopted item in status" "PROJ-9-old-run moving from W7 gen 1"

echo "-- fwd-id (AC-81 (2), AC-82)"
printf 'Fix gh merge auth\nand the GraphQL client\n' > "$TMP/p-lf.md"
printf 'Fix gh merge auth\r\nand the GraphQL client\r\n' > "$TMP/p-crlf.md"
printf 'Fix gh merge auth\nand the GraphQL client\n\n\n  \n' > "$TMP/p-trail.md"
printf 'Fix gh merge auth\nand the REST client\n' > "$TMP/p-word.md"
run fwd-id thrP "$TMP/p-lf.md"; A="$OUT"
case "$A" in "Forward-id: thrP/"[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]) ok "fwd-id format";; *) bad "fwd-id format: $A";; esac
WANT="$(printf 'Fix gh merge auth\nand the GraphQL client\n' | shasum -a 256 | cut -c1-12)"
[ "$A" = "Forward-id: thrP/$WANT" ] && ok "fwd-id is sha256 of the canonical form" || bad "fwd-id $A, want $WANT"
run fwd-id thrP "$TMP/p-crlf.md"; [ "$OUT" = "$A" ] && ok "CRLF and LF copies: one id" || bad "CRLF id $OUT"
run fwd-id thrP "$TMP/p-trail.md"; [ "$OUT" = "$A" ] && ok "trailing blank lines: one id" || bad "trailing id $OUT"
run fwd-id thrP "$TMP/p-word.md"; [ "$OUT" != "$A" ] && ok "a changed word: another id" || bad "changed word gave the same id"
mkdir -p "$ROOT/entry/thrS"; cp "$TMP/p-lf.md" "$ROOT/entry/thrS/prompt.md"
run fwd-id thrP "$ROOT/entry/thrS/prompt.md"; [ "$OUT" = "$A" ] && ok "Forward-origin receiver id equals the sender's fwd-id" || bad "receiver id $OUT"

echo "intake-mail: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
