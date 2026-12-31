#!/usr/bin/env bash
# Tests for dev-workflow/scripts/intake-gate.sh (plan U2 case table; AC-20,
# AC-40, AC-62, AC-75, AC-77): ac-delta per canonical field, approve and its
# refusals, ready / land with every FAIL kind, ready --exec head move, LANDED
# before scope, the three item kinds, and no mutating gh call when CLOSED.
#
# Each case builds a throwaway origin (bare repo), primary clone, item dir and
# run-state.md under a temp dir; gh is a stub (INTAKE_GH) that logs its calls.
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
GATE="$HERE/../scripts/intake-gate.sh"
ADOPT="$HERE/../scripts/intake-adopt.sh"

PASS=0
FAIL=0
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

ok()  { PASS=$((PASS + 1)); echo "ok: $1"; }
bad() { FAIL=$((FAIL + 1)); echo "FAIL: $1" >&2; }

export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com
export GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

# ---- gh stub ---------------------------------------------------------------------
STUB="$TMP/stub"
mkdir -p "$STUB"
cat > "$STUB/gh" <<'SH'
#!/usr/bin/env bash
echo "$*" >> "$STUB_DIR/log"
case "$1 $2" in
  "pr view")
    read -r st sha dr < "$STUB_DIR/state"
    case " $* " in
      *" state,headRefOid,isDraft "*) echo "$st $sha $dr" ;;
      *) echo "$sha" ;;
    esac ;;
  "pr ready")
    case " $* " in
      *" --undo "*) ;;
      *) if [ -f "$STUB_DIR/after_ready" ]; then
           read -r st sha dr < "$STUB_DIR/state"
           echo "$st $(cat "$STUB_DIR/after_ready") false" > "$STUB_DIR/state"
         fi ;;
    esac ;;
  *) echo "stub gh: unexpected: $*" >&2; exit 2 ;;
esac
SH
chmod +x "$STUB/gh"
export INTAKE_GH="$STUB/gh" STUB_DIR="$STUB"

edit() { sed -e "$2" "$1" > "$1.tmp" && mv "$1.tmp" "$1"; }
sha12() { shasum -a 256 < "$1" | cut -c1-12; }

# run <args...>: sets OUT and RC
run() { OUT="$(bash "$GATE" "$@" 2>&1)"; RC=$?; }

expect() {  # expect <name> <rc> [<regex of a line>]
  if [ "$RC" -ne "$2" ]; then bad "$1: exit $RC, want $2: $OUT"; return; fi
  if [ $# -ge 3 ] && ! printf '%s\n' "$OUT" | grep -Eq -- "$3"; then bad "$1: no line /$3/ in: $OUT"; return; fi
  ok "$1"
}

no_writes() {  # no mutating gh call in the stub log
  if grep -Eq 'pr ready|pr merge|pr edit|issue (close|comment|create)|api -X' "$STUB/log" 2>/dev/null; then
    bad "$1: mutating gh call: $(cat "$STUB/log")"
  else ok "$1: no mutating gh call"; fi
}

stub_state() { echo "$1 $2 ${3:-false}" > "$STUB/state"; rm -f "$STUB/after_ready"; : > "$STUB/log"; }

# commit <subject> <slice> <path>...
commit() {
  subj="$1"; sl="$2"; shift 2
  for p in "$@"; do mkdir -p "$PC/$(dirname "$p")"; echo "$subj $p" >> "$PC/$p"; git -C "$PC" add -- "$p"; done
  git -C "$PC" commit -q -m "$subj" -m "Slice: $sl"
}

# docs_commit: copy the item's authoritative files to docs/specs and commit `Slice: docs`
docs_commit() {
  mkdir -p "$PC/docs/specs"
  if [ "$KIND" = adopted ]; then cp "$ITEM/requirements.md" "$PC/docs/specs/$KEY-requirements.md"
  else cp "$ITEM/packet.md" "$PC/docs/specs/$KEY-requirements.md"; fi
  [ -f "$ITEM/plan.md" ] && cp "$ITEM/plan.md" "$PC/docs/specs/$KEY-plan.md"
  [ -f "$ITEM/amendments.md" ] && cp "$ITEM/amendments.md" "$PC/docs/specs/$KEY-amendments.md"
  git -C "$PC" add -A docs
  git -C "$PC" diff --cached --quiet || git -C "$PC" commit -q -m "docs copies" -m "Slice: docs"
  git -C "$PC" push -q origin "HEAD:refs/heads/$KEY/main"
  H="$(git -C "$PC" rev-parse HEAD)"
}

write_packet() {
  cat > "$ITEM/packet.md" <<EOF
# $KEY packet

Restatement: add a and b.

## Acceptance criteria
| Id | Text | Disposition | Verification method |
|---|---|---|---|
| AC-1 | Given x, when a runs, then it prints a | active | automated |
| AC-2 | Given x, when b runs, then it prints b | active | automated |
EOF
  if [ "$KIND" = short ]; then printf '\n## Files\n- `src/a.sh`\n- `tests/a.sh`\n' >> "$ITEM/packet.md"; fi
}

write_plan() {  # write_plan <file> [extra unit U3]
  {
    echo "# $KEY plan"
    for u in 1 2 ${2:-}; do
      n=a; [ "$u" = 2 ] && n=b; [ "$u" = 3 ] && n=c
      echo
      echo "## U$u. Add $n"
      echo
      echo "- [ ] Files: \`src/$n.sh\`"
      echo "- [ ] Tests paths: \`tests/$n.sh\`"
      echo "- [ ] Change: add $n."
      echo "- [ ] Unit: tests/$n.sh passes."
      echo "- [ ] Live: run $n."
      echo "- [ ] Perf: n/a."
      echo "- AC map: AC-$u"
    done
  } > "$1"
}

# write_rs [tier] — run-state.md with every row at $H; the conformance row records
# amendments.md's sha256 (first 12 hex), or none when it is absent
write_rs() {
  tier="${1:-Full}"
  AREC="amendments none, sha256 none"
  [ -f "$ITEM/amendments.md" ] && AREC="amendments A-1, sha256 $(sha12 "$ITEM/amendments.md")"
  {
    echo "# $KEY run state"
    echo
    echo "## Config"
    echo "| Key | Value |"
    echo "|---|---|"
    echo "| primary clone | $PC |"
    echo "| repo | o/r |"
    echo
    echo "Tier: diff $tier, brief none"
    echo
    echo "## Verification"
    echo "| AC | Result | Evidence | Head |"
    echo "|---|---|---|---|"
    echo "| AC-1 | verified | ok | $H |"
    echo "| AC-2 | verified | ok | $H |"
    echo
    echo "## Chain artifacts"
    echo "| Stage | Base | Head | Record | Date |"
    echo "|---|---|---|---|---|"
    case "$tier" in
      Full)
        echo "| review | $B | $H | interrogate: 0 fixed | d |"
        echo "| review | $B | $H | thermos: 0 fixed | d |"
        if [ "$KIND" = full ]; then echo "| conformance | $B | $H | plan-conformance: PASS; reviewer r: U1 matches; U2 matches; $AREC | d |"
        else echo "| conformance | $B | $H | plan-conformance: PASS; reviewer r: S1 matches; $AREC | d |"; fi ;;
      Routine)
        echo "| review | $B | $H | merged cold reviewer: 0 fixed | d |"
        echo "| conformance | $B | $H | plan-conformance: PASS; reviewer r: U1 matches; U2 matches; $AREC | d |" ;;
      Exempt)
        echo "| review | - | $H | exempt (docs only) @$H | d |"
        echo "| conformance | $B | $H | plan-conformance: PASS; reviewer n/a (Exempt); $AREC | d |" ;;
    esac
    echo "| pr | main | $H | #7, head $KEY/main, isDraft true | d |"
  } > "$ITEM/run-state.md"
}

# new_item <kind short|full|adopted> <name> [3 = add a unit U3 with no commit]: builds origin, clone, item dir,
# the approval (short/full), slice commits, doc copies; sets D PC ITEM KEY B C1 H.
new_item() {
  KIND="$1"; D="$TMP/$2"; HD="$D/handoffs"
  mkdir -p "$HD/pstack-intake" "$HD/coord"
  echo "Generation: 3" > "$HD/pstack-intake/coordinator.md"
  git init -q --bare "$D/origin.git"
  git -C "$D/origin.git" symbolic-ref HEAD refs/heads/main
  PC="$D/clone"
  git init -q -b main "$PC"
  echo base > "$PC/README"; git -C "$PC" add -A; git -C "$PC" commit -q -m base
  git -C "$PC" remote add origin "$D/origin.git"
  git -C "$PC" push -q origin main
  B="$(git -C "$PC" rev-parse HEAD)"
  if [ "$KIND" = adopted ]; then KEY=DEMO-7; ITEM="$HD/$KEY"; else KEY="$2"; ITEM="$HD/coord/$KEY"; fi
  mkdir -p "$ITEM"
  git -C "$PC" checkout -q -b "$KEY/main"
  H="$B"
  if [ "$KIND" = adopted ]; then
    cat > "$ITEM/plan.md" <<'EOF'
# DEMO-7 plan

## S1: Add a
- Files: `src/a.sh`, `tests/a.sh`
EOF
    cat > "$ITEM/requirements.md" <<EOF
# DEMO-7: demo

## Acceptance criteria
| Id | Text | Disposition | Verification method |
|---|---|---|---|
| AC-1 | Given x, then a | active | automated |
| AC-2 | Given x, then b | active | automated |

## Approvals
- 2026-01-01: plan approved (user), plan.md sha256 $(sha12 "$ITEM/plan.md")
EOF
    bash "$ADOPT" "$ITEM" "$HD/coord" >/dev/null || bad "setup: intake-adopt failed"
    commit "add a" S1 src/a.sh tests/a.sh
  else
    write_packet
    [ "$KIND" = full ] && write_plan "$ITEM/plan.md" "${3:-}"
    write_rs
    mkdir "$ITEM/owner.lock"; printf 'thread T1\ngeneration 1\n' > "$ITEM/owner.lock/owner"
    pl=-; [ "$KIND" = full ] && pl="$(sha12 "$ITEM/plan.md")"
    APPROVE_OUT="$(bash "$GATE" "$ITEM" - approve "$(sha12 "$ITEM/packet.md")" "$pl" R-1 2>&1)" \
      || bad "setup $2: approve failed: $APPROVE_OUT"
    if [ "$KIND" = full ]; then
      commit "add a" U1 src/a.sh tests/a.sh
      commit "add b" U2 src/b.sh tests/b.sh
    else
      commit "add a" S1 src/a.sh tests/a.sh
    fi
  fi
  C1="$(git -C "$PC" rev-parse HEAD)"
  docs_commit
  write_rs
  stub_state OPEN "$H" true
}

# ==== open, land =================================================================
new_item full open
run "$ITEM" "$PC" ready
expect "open: all rows at head" 0 "^intake-gate: OPEN ready #7 o/r @$H$"
no_writes "open"
run "$ITEM" "$PC" land
expect "land open: OPEN line with 40-hex head" 0 "^intake-gate: OPEN land #7 o/r @[0-9a-f]{40}$"
no_writes "land open"
run "$ITEM" - land
expect "land open with - (primary clone)" 0 "^intake-gate: OPEN land #7 o/r @$H$"

stub_state MERGED "$H"
run "$ITEM" "$PC" land
expect "land already merged: LANDED" 0 "^intake-gate: LANDED #7 @$H$"
no_writes "land merged"
edit "$ITEM/packet.md" 's/then it prints b/then it prints B/'
run "$ITEM" - land
expect "land merged + scope drift: LANDED before ac-delta" 0 "^intake-gate: LANDED #7 @$H$"
no_writes "land merged + drift"
stub_state OPEN "$H"
run "$ITEM" "$PC" land
expect "land scope: open PR, predicate changed" 1 "^intake-gate: FAIL SCOPE REAPPROVE AC-2$"
printf '%s\n' "$OUT" | grep -q 'OPEN' && bad "land scope: printed an OPEN line" || ok "land scope: no OPEN line"
no_writes "land scope"

new_item full landscope4
edit "$ITEM/plan.md" 's/- \[ \] Change: add a\./- [ ] Change: add a and more./'
run "$ITEM" - land
expect "land scope: ac-delta exit 4" 1 "^intake-gate: FAIL SCOPE DEVIATION implementation$"
printf '%s\n' "$OUT" | grep -q 'OPEN' && bad "land scope 4: printed OPEN" || ok "land scope 4: no OPEN line"
run "$ITEM" - land --exec
expect "--exec land: usage" 2

# ==== ready FAIL kinds ===========================================================
new_item full stale
commit "more a" U1 src/a.sh; docs_commit; write_rs
edit "$ITEM/run-state.md" "s/| review | $B | $H | interrogate/| review | $B | $C1 | interrogate/"
stub_state OPEN "$H"
run "$ITEM" "$PC" ready
expect "stale row: review at an older head" 1 "^intake-gate: FAIL STALE review interrogate @$C1"
no_writes "stale"

new_item full notonbranch
git -C "$PC" checkout -q -b side "$B"; commit "side" U1 src/z.sh; SIDE="$(git -C "$PC" rev-parse HEAD)"
git -C "$PC" checkout -q "$KEY/main"
edit "$ITEM/run-state.md" "s/| review | $B | $H | thermos/| review | $B | $SIDE | thermos/"
run "$ITEM" "$PC" ready
expect "not on branch" 1 "^intake-gate: FAIL NOT_ON_BRANCH review thermos @$SIDE$"

new_item full doconly
ROWH="$H"
echo "editorial note" >> "$ITEM/packet.md"; docs_commit
stub_state OPEN "$H"
run "$ITEM" "$PC" ready
expect "doc-only commit after rows (delta covers)" 0 "^intake-gate: OPEN ready #7 o/r @$H$"
[ "$ROWH" != "$H" ] && ok "doc-only: head moved past the rows" || bad "doc-only: head did not move"

new_item full blocked
echo "| review | - | - | BLOCKED: independent review (thermos) | d |" >> "$ITEM/run-state.md"
run "$ITEM" "$PC" ready
expect "blocked" 1 "^intake-gate: FAIL BLOCKED independent review$"
no_writes "blocked"

new_item full emptyslice 3
run "$ITEM" "$PC" ready
expect "empty slice" 1 "^intake-gate: FAIL EMPTY_SLICE U3"

new_item full nothermos
edit "$ITEM/run-state.md" '/| thermos: /d'
run "$ITEM" "$PC" ready
expect "thermos missing (Full)" 1 "^intake-gate: FAIL REVIEW thermos has no row$"

new_item full routine
write_rs Routine
edit "$ITEM/run-state.md" 's/; reviewer r: U1 matches; U2 matches//'
run "$ITEM" "$PC" ready
expect "matches missing (Routine)" 1 "^intake-gate: FAIL MATCHES U1 "
write_rs Routine
run "$ITEM" "$PC" ready
expect "Routine with matches" 0 "^intake-gate: OPEN ready"
# a mechanical Routine change: `exempt (mechanical: <reason>) @<head>` stands in for the merged reviewer
write_rs Routine
edit "$ITEM/run-state.md" "s/| merged cold reviewer: 0 fixed |/| exempt (mechanical: dependency bump) @$H |/"
run "$ITEM" "$PC" ready
expect "Routine mechanical exempt with a reason" 0 "^intake-gate: OPEN ready"
write_rs Routine
edit "$ITEM/run-state.md" "s/| merged cold reviewer: 0 fixed |/| exempt (mechanical: ) @$H |/"
run "$ITEM" "$PC" ready
expect "Routine mechanical exempt, empty reason" 1 "^intake-gate: FAIL REVIEW merged cold reviewer "
write_rs Routine
edit "$ITEM/run-state.md" "s/| merged cold reviewer: 0 fixed |/| exempt (mechanical:) @$H |/"
run "$ITEM" "$PC" ready
expect "Routine mechanical exempt, no reason" 1 "^intake-gate: FAIL REVIEW merged cold reviewer "
write_rs Full
edit "$ITEM/run-state.md" "s/| interrogate: 0 fixed |/| exempt (mechanical: dependency bump) @$H |/; s/| thermos: 0 fixed |/| exempt (mechanical: dependency bump) @$H |/"
run "$ITEM" "$PC" ready
expect "Full: mechanical exempt replaces no reviewer" 1 "^intake-gate: FAIL REVIEW interrogate has no row$"

new_item full exempt
write_rs Exempt
run "$ITEM" "$PC" ready
expect "Exempt: reviewer n/a (Exempt), no matches" 0 "^intake-gate: OPEN ready #7"

new_item full amend
printf '# amendments\n' > "$ITEM/amendments.md"; docs_commit; write_rs
printf '# amendments\nchanged after the copy\n' > "$ITEM/amendments.md"
stub_state OPEN "$H"
run "$ITEM" "$PC" ready
expect "amendments changed" 1 "^intake-gate: FAIL STALE_COPY docs/specs/$KEY-amendments.md"
no_writes "amendments"

# the conformance row's amendments sha256 must match amendments.md (deliver.md Freshness rules)
new_item full amendsha
printf '# amendments
- A-1: U1 +api/x.py: AC-1 needs it (2026-01-01)
' > "$ITEM/amendments.md"; docs_commit; write_rs
stub_state OPEN "$H"
run "$ITEM" "$PC" ready
expect "amendments sha256 recorded and current" 0 "^intake-gate: OPEN ready"
A1="$(sha12 "$ITEM/amendments.md")"
printf -- '- A-2: U2 +api/y.py: AC-2 needs it (2026-01-02)
' >> "$ITEM/amendments.md"; docs_commit; write_rs
A2="$(sha12 "$ITEM/amendments.md")"
edit "$ITEM/run-state.md" "s/sha256 $A2/sha256 $A1/"
stub_state OPEN "$H"
run "$ITEM" "$PC" ready
expect "amendments sha256 differs from the row" 1 "^intake-gate: FAIL STALE conformance amendments.md sha256 $A2, row records $A1$"
if printf '%s\n' "$OUT" | grep -q 'STALE_COPY'; then bad "amendments sha256: copy is current, no STALE_COPY: $OUT"; else ok "amendments sha256: only the row is stale"; fi
write_rs; edit "$ITEM/run-state.md" "s/amendments A-1, sha256 $A2/amendments none, sha256 none/"
run "$ITEM" "$PC" ready
expect "amendments.md present, row records none" 1 "^intake-gate: FAIL STALE conformance amendments.md sha256 $A2, row records none$"
write_rs; edit "$ITEM/run-state.md" "s/; amendments A-1, sha256 $A2//"
run "$ITEM" "$PC" ready
expect "row records no amendments sha256" 1 "^intake-gate: FAIL STALE conformance row records no amendments sha256 "
new_item full amendgone
edit "$ITEM/run-state.md" "s/amendments none, sha256 none/amendments A-1, sha256 0123456789ab/"
run "$ITEM" "$PC" ready
expect "amendments.md absent, row records a sha256" 1 "^intake-gate: FAIL STALE conformance amendments.md sha256 none, row records 0123456789ab$"

new_item full acfail
edit "$ITEM/run-state.md" 's/| AC-2 | verified |/| AC-2 | failed |/'
run "$ITEM" "$PC" ready
expect "AC failed" 1 "^intake-gate: FAIL AC AC-2 failed$"
write_rs; edit "$ITEM/run-state.md" 's/| AC-2 | verified |/| AC-2 | unverified |/'
run "$ITEM" "$PC" ready
expect "AC unverified" 1 "^intake-gate: FAIL AC AC-2 unverified$"
write_rs; edit "$ITEM/run-state.md" 's/| AC-2 | verified |/| AC-2 | unverified (post-merge) |/'
run "$ITEM" "$PC" ready
expect "post-merge AC" 0 "^intake-gate: OPEN ready"

new_item full headmoved
stub_state OPEN "$C1"
run "$ITEM" "$PC" ready
expect "remote head moved" 1 "^intake-gate: FAIL HEAD local $H remote $C1$"
no_writes "head moved"

new_item full nors
rm "$ITEM/run-state.md"
run "$ITEM" "$PC" ready
expect "run-state missing" 2
run "$ITEM" - land
expect "run-state missing (land)" 2

# ==== ready --exec ===============================================================
new_item full exec
stub_state OPEN "$H" true
run "$ITEM" "$PC" ready --exec
expect "ready --exec marks ready" 0 "^intake-gate: MARKED ready #7 @$H$"
grep -qx "pr ready 7 -R o/r" "$STUB/log" && ok "ready --exec: logged pr ready" || bad "ready --exec: no pr ready: $(cat "$STUB/log")"
stub_state OPEN "$H" true
echo "$C1" > "$STUB/after_ready"
run "$ITEM" "$PC" ready --exec
expect "ready --exec head move" 1 "^intake-gate: HEAD MOVED @$H -> @$C1$"
grep -qx "pr ready 7 -R o/r --undo" "$STUB/log" && ok "ready --exec: logged pr ready --undo" || bad "ready --exec: no undo: $(cat "$STUB/log")"
stub_state OPEN "$H" true
edit "$ITEM/run-state.md" '/| thermos: /d'
run "$ITEM" "$PC" ready --exec
expect "ready --exec CLOSED" 1 "^intake-gate: FAIL REVIEW"
no_writes "ready --exec CLOSED"

# ==== ac-delta ===================================================================
new_item full delta
P0="$ITEM/packet.md.orig"; L0="$ITEM/plan.md.orig"
cp "$ITEM/packet.md" "$P0"; cp "$ITEM/plan.md" "$L0"
reset_docs() { cp "$P0" "$ITEM/packet.md"; cp "$L0" "$ITEM/plan.md"; }
run "$ITEM" - ac-delta
expect "ac-delta: unchanged" 0 "^intake-gate: NO_DELTA approvals/1$"
edit "$ITEM/packet.md" 's/^Restatement: add a and b\./Restatement: add a and b, reworded./'
echo "A trailing editorial paragraph." >> "$ITEM/plan.md"
run "$ITEM" - ac-delta
expect "ac-delta: editorial" 0 "^intake-gate: NO_DELTA"
reset_docs; edit "$ITEM/plan.md" 's/^- \[ \]/- [x]/'
run "$ITEM" - ac-delta
expect "ac-delta: ticked boxes only" 0 "^intake-gate: NO_DELTA"
reset_docs; edit "$ITEM/packet.md" 's/then it prints b/then it prints bb/'
run "$ITEM" - ac-delta
expect "ac-delta: predicate" 1 "^intake-gate: REAPPROVE AC-2$"
reset_docs; echo "| AC-3 | Given y, then c | active | automated |" >> "$ITEM/packet.md"
run "$ITEM" - ac-delta
expect "ac-delta: AC added" 1 "^intake-gate: REAPPROVE AC-3$"
reset_docs; edit "$ITEM/plan.md" 's/Files: `src\/b.sh`/Files: `src\/b.sh`, `src\/b2.sh`/'
run "$ITEM" - ac-delta
expect "ac-delta: files" 4 "^intake-gate: DEVIATION files$"
reset_docs; edit "$ITEM/plan.md" 's/Change: add b\./Change: add b differently./'
run "$ITEM" - ac-delta
expect "ac-delta: implementation" 4 "^intake-gate: DEVIATION implementation$"
reset_docs; edit "$ITEM/plan.md" 's/Live: run b\./Live: run b twice./'
run "$ITEM" - ac-delta
expect "ac-delta: verification" 4 "^intake-gate: DEVIATION verification$"
edit "$ITEM/plan.md" 's/Change: add b\./Change: add b differently./'
run "$ITEM" - ac-delta
if [ "$RC" -eq 4 ] && [ "$(printf '%s\n' "$OUT" | grep -c '^intake-gate: DEVIATION ')" -eq 2 ]; then
  ok "ac-delta: two fields print two lines"
else bad "ac-delta: two fields: exit $RC: $OUT"; fi
reset_docs

# ready ticked boxes (B4): boxes ticked after approve, the copy refreshed by a docs commit
edit "$ITEM/plan.md" 's/^- \[ \]/- [x]/'; docs_commit
stub_state OPEN "$H"
run "$ITEM" "$PC" ready
expect "ready ticked boxes" 0 "^intake-gate: OPEN ready #7 o/r @$H$"

# ready scope (A5)
new_item full scope
cp "$ITEM/packet.md" "$TMP/scope.packet"; cp "$ITEM/plan.md" "$TMP/scope.plan"
edit "$ITEM/packet.md" 's/then it prints b/then it prints bb/'
run "$ITEM" "$PC" ready
expect "ready scope: predicate" 1 "^intake-gate: FAIL SCOPE REAPPROVE AC-2$"
no_writes "ready scope"
cp "$TMP/scope.packet" "$ITEM/packet.md"
edit "$ITEM/plan.md" 's/Tests paths: `tests\/a.sh`/Tests paths: `tests\/a.sh`, `tests\/a2.sh`/'
run "$ITEM" "$PC" ready
expect "ready scope: Tests paths" 1 "^intake-gate: FAIL SCOPE DEVIATION files$"
cp "$TMP/scope.plan" "$ITEM/plan.md"
echo "Editorial: a note." >> "$ITEM/packet.md"; docs_commit
stub_state OPEN "$H"
run "$ITEM" "$PC" ready
expect "ready scope: editorial only" 0 "^intake-gate: OPEN ready"

new_item short shortscope
edit "$ITEM/packet.md" 's/- `tests\/a.sh`/- `tests\/a.sh`\
- `tests\/a3.sh`/'
run "$ITEM" "$PC" ready
expect "ready scope: short packet ## Files" 1 "^intake-gate: FAIL SCOPE DEVIATION files$"

# ==== approve ====================================================================
new_item full approve
S="$ITEM/approvals/1"
[ -f "$S/approval.md" ] && [ -f "$S/packet.md" ] && [ -f "$S/plan.md" ] && ok "approve: approvals/1 written" || bad "approve: snapshot missing"
printf '%s\n' "$APPROVE_OUT" | grep -Eq "^intake-gate: APPROVED 1 [0-9a-f]{64} base $B main$" \
  && ok "approve: APPROVED line" || bad "approve: line: $APPROVE_OUT"
grep -qx -- "- Base: $B" "$S/approval.md" && grep -qx -- "- Default branch: main" "$S/approval.md" \
  && ok "approve base: stub ls-remote SHA and default branch recorded" || bad "approve base: $(cat "$S/approval.md")"
grep -qx -- "- Packet sha256: $(shasum -a 256 < "$S/packet.md" | cut -d' ' -f1)" "$S/approval.md" \
  && ok "approve: packet sha256 equals shasum of its copy" || bad "approve: packet sha"
grep -qx -- "- Coordinator generation: 3" "$S/approval.md" && grep -qx -- "- R-id: R-1" "$S/approval.md" \
  && ok "approve: generation and R-id" || bad "approve: generation/R-id"
grep -q 'Approvals' "$ITEM/packet.md" && bad "approve: packet.md carries an Approvals line" || ok "approve: packet.md has no Approvals line"
P12="$(sha12 "$ITEM/packet.md")"; L12="$(sha12 "$ITEM/plan.md")"
run "$ITEM" - approve "$P12" "$L12" R-1
expect "approve: same approval again refuses" 1 "^intake-gate: REFUSE EXISTS approvals/1"
[ ! -d "$ITEM/approvals/2" ] && ok "approve: no second snapshot" || bad "approve: approvals/2 written"
echo "more" >> "$ITEM/packet.md"
run "$ITEM" - approve "$P12" "$L12" R-2
expect "approve: changed packet refuses" 1 "^intake-gate: REFUSE PACKET"
P12="$(sha12 "$ITEM/packet.md")"; echo "more" >> "$ITEM/plan.md"
run "$ITEM" - approve "$P12" "$L12" R-2
expect "approve: changed plan refuses" 1 "^intake-gate: REFUSE PLAN"
run "$ITEM" - approve "$P12" - R-2
expect "approve: plan - with a plan.md refuses" 1 "^intake-gate: REFUSE PLAN"
L12="$(sha12 "$ITEM/plan.md")"; rm -rf "$ITEM/owner.lock"
run "$ITEM" - approve "$P12" "$L12" R-2
expect "approve: no hold refuses" 1 "^intake-gate: REFUSE HOLD"
[ ! -d "$ITEM/approvals/2" ] && ok "approve: refusals wrote nothing" || bad "approve: refusal wrote approvals/2"
mkdir "$ITEM/owner.lock"; printf 'thread T1\ngeneration 1\n' > "$ITEM/owner.lock/owner"
run "$ITEM" - approve "$P12" "$L12" R-2
expect "approve: a new approval writes approvals/2" 0 "^intake-gate: APPROVED 2 "
run "$ITEM" - ac-delta
expect "ac-delta reads the highest snapshot" 0 "^intake-gate: NO_DELTA approvals/2$"

# ==== kinds ======================================================================
for kind in short full adopted; do
  new_item "$kind" "kind$kind"
  run "$ITEM" "$PC" ready
  expect "kinds: $kind fresh copy" 0 "^intake-gate: OPEN ready"
  if [ "$kind" = adopted ]; then edit "$ITEM/requirements.md" 's/^# DEMO-7: demo$/# DEMO-7: demo item/'
  else edit "$ITEM/packet.md" 's/^Restatement: add a and b\./Restatement: add a and b, reworded./'; fi
  run "$ITEM" "$PC" ready
  expect "kinds: $kind stale copy" 1 "^intake-gate: FAIL STALE_COPY docs/specs/$KEY-requirements.md"
  no_writes "kinds $kind stale"
done
new_item adopted adoptplan
echo "- Files: src/x.sh" >> "$ITEM/plan.md"
run "$ITEM" - ac-delta
expect "adopted: plan changed from the Approvals hash" 4 "^intake-gate: DEVIATION plan"

# ==== usage and source ===========================================================
run "$ITEM" - ready --bogus
expect "usage: bad ready flag" 2
run "$ITEM" - approve abc - R-1
expect "usage: bad sha12" 2
if ! grep -n 'pr merge' "$GATE" >/dev/null; then ok "source: no 'pr merge' in intake-gate.sh"; else bad "source: intake-gate.sh holds 'pr merge'"; fi

echo "test-intake-gate-sh: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
