#!/usr/bin/env bash
# intake-gate.sh — the pstack-intake item gate (AC-20, AC-40, AC-62, AC-75, AC-77).
#
# usage: intake-gate.sh <item-dir> <worktree|-> ac-delta
#        intake-gate.sh <item-dir> -            approve <packet-sha12> <plan-sha12|-> <R-id>
#        intake-gate.sh <item-dir> <worktree|-> ready [--exec]
#        intake-gate.sh <item-dir> <worktree|-> land
#
# <item-dir> basename is the docKey (plan-conformance.sh, intake-covers.sh).
# Item kind (requirements §6): packet.md and plan.md = full; packet.md alone =
# short (packet.md is the conformance plan, its `## Files` the one slice S1);
# requirements.md and no packet.md = adopted (AC-50). Non-code items have no gate.
# `gh` runs as ${INTAKE_GH:-gh}. With `-` for <worktree>, ready and land read
# git through run-state.md `## Config` `primary clone`.
#
# Canonical fields (AC-20). packet.md: `## Acceptance criteria` (table rows
# whose first cell is AC-<n>: the `Text` and `Disposition` cells are the AC's
# predicate; or list lines `- AC-<n>: <text>`), `## Files` (files), `## Pieces`
# (pieces), `## Sub-issues` (sub-issues), `## Planned issues` (planned-issues).
# plan.md: each unit (`## U<n>.` / `## U<n>:` / legacy `## S<id>:`) gives its
# `Files:` and `Tests paths:` lines to files; `Unit:`, `Live:`, `Perf:`,
# `Tests:`, `Live check:` lines and a `### Verification` block to verification;
# its id and its `Change:`, `Result:`, `Depends on:`, `AC map:`, `AC:` lines to
# implementation. A field line continues on indented lines (blank lines
# between allowed) up to the next non-indented line. Everything else is
# editorial. Canonical form per line: the checkbox after a bullet (`[ ]`,
# `[x]`, `[X]`) is dropped, trailing blanks stripped, blank lines dropped; a
# plan line is prefixed with its unit id. Each field hashes with sha256.
#
# ac-delta   compares the working packet.md/plan.md with the current snapshot
#            (highest approvals/<k>/): `REAPPROVE AC-<n>` per AC added, dropped
#            or changed (exit 1); else `DEVIATION <field>` per other changed
#            field (exit 4); else `NO_DELTA approvals/<k>` (exit 0). Both kinds
#            print every line; exit 1 wins. An adopted item compares plan.md's
#            sha256 (first 12 hex) with the last `plan.md sha256 <12 hex>` in
#            requirements.md `## Approvals` (today's baseline): `DEVIATION plan`.
# approve    writes approvals/<k>/ (k = highest + 1) through a temp dir and mv:
#            copies of packet.md (and plan.md), and approval.md with the R-id,
#            the coordinator generation (`Generation:` in
#            <item-dir>/../../pstack-intake/coordinator.md, else unknown), the
#            item lock holder, the base SHA and default branch from
#            `git -C <primary clone> fetch origin` then `ls-remote --symref
#            origin HEAD`, the copies' sha256 and one hash per canonical field.
#            Refuses (exit 1, `REFUSE <why>`): no item hold (<item-dir>/owner.lock/owner
#            naming a thread and generation), a snapshot already written for this
#            R-id (a redo of the same approval), a packet or plan whose sha12 is
#            not the one approved (plan `-` with a plan.md present, or the
#            reverse, refuses too). Prints `APPROVED <k> <packet sha256> base
#            <sha40> <branch>`.
# ready/land read run-state.md: `## Config` rows `repo` (<owner>/<repo>) and
#            `primary clone`; the PR number from the last `| pr |` row holding
#            `#<n>`; the `Tier:` line (the highest of Exempt, Routine, Full
#            named); chain rows `| review | <base> | <head> | <record> |` and
#            `| conformance | ... |`; `## Verification` rows `| AC-<n> | <result> |
#            <evidence> | <head> |`. Order:
#            1. `gh pr view` state, headRefOid, isDraft. land: MERGED prints
#               `LANDED #<n> @<40-hex>` (exit 0) before any other check.
#            2. state not OPEN: FAIL STATE.
#            3. scope: ac-delta exit 1 or 4 gives `FAIL SCOPE <line>` per line
#               and stops (adopted: the baseline check above).
#            4. `fetch origin`; the head must be local (FAIL HEAD); with a
#               worktree, its HEAD must equal headRefOid (FAIL HEAD).
#            5. plan-conformance.sh --require-ac-ref (adopted: --legacy-through
#               from the registry row intake-adopt.sh wrote) on packet.md (short)
#               or plan.md, amendments.md, base = merge-base of origin/<default
#               branch> and the head: each FAIL line as `FAIL <kind> ...`.
#            6. one current row per required reviewer (Full: interrogate and
#               thermos; Routine: merged cold reviewer, or for a mechanical
#               change `exempt (mechanical: <reason>)`, reason non-empty;
#               Exempt: exempt):
#               missing FAIL REVIEW; intake-covers.sh DELTA FAIL STALE,
#               NOT_ON_BRANCH FAIL NOT_ON_BRANCH. A `BLOCKED: independent
#               review` row after the last other review row: FAIL BLOCKED.
#            7. the last conformance row, current, names `<unit> matches` for
#               every unit (short: S1), else FAIL MATCHES; Exempt needs
#               `reviewer n/a (Exempt)` there instead. Every tier: the row's
#               `amendments ..., sha256 <12 hex>|none` must equal amendments.md's
#               sha256 (first 12 hex), or `none` when it is absent, else FAIL
#               STALE (a row recording neither fails too).
#            8. every active AC has a verify row: `verified` at a covered head
#               or `unverified (post-merge)`; else FAIL AC (or FAIL STALE).
#            9. copies at the head (docs/specs/<docKey>-requirements.md from
#               packet.md, or requirements.md when adopted; -plan.md;
#               -amendments.md) equal the working files: else FAIL STALE_COPY.
#            Any FAIL: exit 1, no mutating gh call. Else ready prints
#            `OPEN ready #<n> <owner>/<repo> @<40-hex>`, land prints
#            `OPEN land #<n> <owner>/<repo> @<40-hex>`.
#            ready --exec, after OPEN at H1: `gh pr ready` when draft, re-read
#            the head H2; H2 != H1: `gh pr ready --undo` (when it marked ready),
#            `HEAD MOVED @H1 -> @H2`, exit 1. Else `MARKED ready #<n> @H1`.
#            The script never merges; land only prints.
#
# Every line starts `intake-gate: `. Exit 0 open, 1 closed or refused,
# 2 usage or error (never a pass), 4 deviation (ac-delta only).
#
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
GH="${INTAKE_GH:-gh}"

usage() {
  echo "usage: intake-gate.sh <item-dir> <worktree|-> ac-delta|approve <packet-sha12> <plan-sha12|-> <R-id>|ready [--exec]|land" >&2
  [ $# -gt 0 ] && echo "intake-gate: $1" >&2
  exit 2
}
die() { echo "intake-gate: ERROR $1" >&2; exit 2; }

[ $# -ge 3 ] || usage "expected at least 3 arguments, got $#"
ITEM_ARG="$1"; WT="$2"; MODE="$3"; shift 3
EXEC=0
case "$MODE" in
  ac-delta) [ $# -eq 0 ] || usage "ac-delta takes no more arguments" ;;
  approve)
    [ $# -eq 3 ] || usage "approve needs <packet-sha12> <plan-sha12|-> <R-id>"
    A_PACKET="$1"; A_PLAN="$2"; A_RID="$3"
    printf '%s\n' "$A_PACKET" | grep -Eq '^[0-9a-f]{12}$' || usage "bad packet-sha12: $A_PACKET"
    [ "$A_PLAN" = - ] || printf '%s\n' "$A_PLAN" | grep -Eq '^[0-9a-f]{12}$' || usage "bad plan-sha12: $A_PLAN"
    printf '%s\n' "$A_RID" | grep -Eq '^([A-Za-z0-9._-]+/)*R-[0-9]+$' || usage "bad R-id: $A_RID" ;;
  ready)
    if [ $# -eq 1 ] && [ "$1" = --exec ]; then EXEC=1
    elif [ $# -ne 0 ]; then usage "ready takes only --exec"; fi ;;
  land) [ $# -eq 0 ] || usage "land takes no flag (--exec is for ready only)" ;;
  *) usage "unknown mode: $MODE" ;;
esac

[ -d "$ITEM_ARG" ] || die "no item dir: $ITEM_ARG"
ITEM="$(cd "$ITEM_ARG" && pwd -P)"
KEY="$(basename "$ITEM")"
RS="$ITEM/run-state.md"
if [ -f "$ITEM/packet.md" ]; then
  if [ -f "$ITEM/plan.md" ]; then KIND=full; else KIND=short; fi
elif [ -f "$ITEM/requirements.md" ]; then KIND=adopted
else die "no packet.md or requirements.md in $ITEM (a non-code item has no gate)"; fi

TMPD="$(mktemp -d)" || die "mktemp failed"
trap 'rm -rf "$TMPD"' EXIT

sha256() { shasum -a 256 < "$1" | cut -d' ' -f1; }

# fields <packet.md> <plan.md|-> <outdir>: one file per canonical field in <outdir>.
fields() {
  mkdir -p "$3"
  for f in files pieces sub-issues planned-issues implementation verification; do : > "$3/f.$f"; done
  awk -v dir="$3" -v isplan=0 -f "$TMPD/fields.awk" "$1" || return 2
  if [ "$2" != - ]; then awk -v dir="$3" -v isplan=1 -f "$TMPD/fields.awk" "$2" || return 2; fi
}

cat > "$TMPD/fields.awk" <<'AWK'
function canon(s,   pre) {
  sub(/[ \t\r]+$/, "", s)
  if (match(s, /^[ \t]*[-*+] \[[ xX]\] /)) {
    pre = substr(s, 1, RLENGTH); sub(/\[[ xX]\] $/, "", pre)
    s = pre substr(s, RLENGTH + 1)
  }
  return s
}
function emit(key, s, pre) { s = canon(s); if (s ~ /^[ \t]*$/) return; print pre s >> (dir "/" key) }
function trim(s) { gsub(/^[ \t]+|[ \t]+$/, "", s); return s }
function fieldof(name) {
  name = tolower(name)
  if (name == "files" || name == "tests paths") return "f.files"
  if (name == "unit" || name == "live" || name == "perf" || name == "tests" || name == "live check") return "f.verification"
  if (name == "change" || name == "result" || name == "depends on" || name == "ac map" || name == "ac") return "f.implementation"
  return ""
}
BEGIN { sec = ""; unit = ""; cur = ""; tcol = 2; dcol = 0 }
{ sub(/\r$/, "") }
/^## / {
  h = substr($0, 4); cur = ""; unit = ""; sub3 = ""
  if (isplan && match(h, /^U[0-9]+[.:]/)) { unit = substr(h, 1, RLENGTH - 1) }
  else if (isplan && match(h, /^S[A-Za-z0-9]+:/)) { unit = substr(h, 1, RLENGTH - 1) }
  if (unit != "") { sec = "unit"; emit("f.implementation", "unit " unit, ""); next }
  l = tolower(trim(h))
  if (l == "acceptance criteria") sec = "ac"
  else if (l == "files") sec = "f.files"
  else if (l == "pieces") sec = "f.pieces"
  else if (l == "sub-issues" || l == "sub issues") sec = "f.sub-issues"
  else if (l == "planned issues" || l == "planned-issues") sec = "f.planned-issues"
  else sec = ""
  next
}
/^# / { sec = ""; unit = ""; cur = ""; next }
sec == "ac" {
  if ($0 ~ /^\|/) {
    line = $0; gsub(/\\\|/, "\001", line)
    n = split(line, c, "|")
    first = trim(c[2])
    if (first ~ /^AC-[0-9]+$/) {
      v = trim(c[tcol + 1]); if (dcol) v = v " | " trim(c[dcol + 1])
      gsub(/\001/, "\\|", v); emit("ac." first, v)
    } else if (first !~ /^-+$/ && first != "") {
      for (i = 2; i < n; i++) { t = tolower(trim(c[i]))
        if (t == "text") tcol = i - 1
        if (t == "disposition") dcol = i - 1 }
    }
  } else if (match($0, /^[-*+] (\[[ xX]\] )?AC-[0-9]+[:.]/)) {
    s = canon($0); sub(/^[-*+] /, "", s)
    id = s; sub(/[:.].*/, "", id); sub(/^AC-[0-9]+[:.][ \t]*/, "", s)
    emit("ac." id, s)
  }
  next
}
sec ~ /^f\./ { emit(sec, $0); next }
sec == "unit" {
  if ($0 ~ /^### /) { sub3 = tolower(trim(substr($0, 5))); cur = (sub3 == "verification") ? "f.verification" : ""; next }
  if ($0 ~ /^[ \t]*$/) next
  if (match($0, /^[-*+] (\[[ xX]\] )?[A-Za-z][A-Za-z ]*:/)) {
    name = substr($0, 1, RLENGTH - 1); sub(/^[-*+] (\[[ xX]\] )?/, "", name)
    f = fieldof(name)
    if (f == "" && sub3 == "verification") f = "f.verification"
    cur = f
    if (cur != "") emit(cur, $0, unit " ")
    next
  }
  if ($0 ~ /^[ \t]/ && cur != "") { emit(cur, $0, unit " "); next }
  if (sub3 == "verification" && $0 ~ /^[-*+] /) { cur = "f.verification"; emit(cur, $0, unit " "); next }
  cur = ""
  next
}
AWK

# hashes <outdir>: `Field <name>: <sha>` lines, then `AC AC-<n>: <sha>` by number.
hashes() {
  for f in files pieces sub-issues planned-issues implementation verification; do
    echo "Field $f: $(sha256 "$1/f.$f")"
  done
  for p in "$1"/ac.AC-*; do
    [ -f "$p" ] || continue
    id="${p##*/ac.}"
    echo "${id#AC-} AC $id: $(sha256 "$p")"
  done | sort -n | cut -d' ' -f2-
}

current_k() {
  best=""
  for d in "$ITEM"/approvals/*; do
    [ -f "$d/approval.md" ] || continue
    n="${d##*/}"
    case "$n" in ''|*[!0-9]*) continue ;; esac
    if [ -z "$best" ] || [ "$n" -gt "$best" ]; then best="$n"; fi
  done
  echo "$best"
}

config_value() {  # config_value <key>: the `| <key> | <value> |` row of run-state.md `## Config`
  awk -v k="$1" '
    /^## / { inb = ($0 ~ /^## Config[ \t]*$/); next }
    inb && /^\|/ { n = split($0, c, "|"); key = c[2]; v = c[3]
      gsub(/^[ \t]+|[ \t]+$/, "", key); gsub(/^[ \t]+|[ \t]+$/, "", v)
      if (key == k) { print v; exit } }' "$RS"
}

plan_sha12() { [ -f "$ITEM/plan.md" ] && sha256 "$ITEM/plan.md" | cut -c1-12; }

legacy_baseline() {  # adopted: plan.md sha12 vs requirements.md `## Approvals`
  want="$(awk '/^## /{inb=($0 ~ /^## Approvals/); next} inb' "$ITEM/requirements.md" \
    | grep -Eo 'plan\.md sha256 [0-9a-f]{12}' | tail -n 1 | awk '{print $3}')"
  [ -n "$want" ] || { echo "intake-gate: ERROR adopted item has no plan.md sha256 in requirements.md Approvals" >&2; return 2; }
  have="$(plan_sha12)"
  if [ "$have" = "$want" ]; then echo "intake-gate: NO_DELTA baseline plan.md sha256 $want"; return 0; fi
  echo "intake-gate: DEVIATION plan (sha256 ${have:-missing}, approved $want)"; return 4
}

ac_delta() {
  [ "$KIND" = adopted ] && { legacy_baseline; return $?; }
  k="$(current_k)"
  [ -n "$k" ] || { echo "intake-gate: ERROR no approved snapshot in $ITEM/approvals" >&2; return 2; }
  plan=-; [ "$KIND" = full ] && plan="$ITEM/plan.md"
  fields "$ITEM/packet.md" "$plan" "$TMPD/cur" || { echo "intake-gate: ERROR cannot read the packet or plan" >&2; return 2; }
  hashes "$TMPD/cur" > "$TMPD/cur.h"
  grep -E '^- (Field|AC) ' "$ITEM/approvals/$k/approval.md" | sed 's/^- //' > "$TMPD/snap.h"
  awk '
    FNR == NR { snap[$1 " " $2] = $3; if ($1 == "AC") ids[$2] = 1; next }
    { cur[$1 " " $2] = $3; if ($1 == "AC") ids[$2] = 1; if ($1 == "Field") fo[++nf] = $2 }
    END {
      for (id in ids) { k = "AC " id
        if (snap[k] != cur[k]) { n = id; sub(/^AC-/, "", n); sub(/:$/, "", id); print n " intake-gate: REAPPROVE " id } }
      for (i = 1; i <= nf; i++) { k = "Field " fo[i]; f = fo[i]; sub(/:$/, "", f)
        if (snap[k] != cur[k]) print (100000 + i) " intake-gate: DEVIATION " f }
    }' "$TMPD/snap.h" "$TMPD/cur.h" | sort -n | cut -d' ' -f2- > "$TMPD/delta"
  if grep -q 'REAPPROVE' "$TMPD/delta"; then cat "$TMPD/delta"; return 1; fi
  if [ -s "$TMPD/delta" ]; then cat "$TMPD/delta"; return 4; fi
  echo "intake-gate: NO_DELTA approvals/$k"
  return 0
}

# ---- ac-delta ------------------------------------------------------------------
if [ "$MODE" = ac-delta ]; then
  ac_delta; exit $?
fi

[ -f "$RS" ] || die "no run-state.md in $ITEM"

# ---- approve -------------------------------------------------------------------
if [ "$MODE" = approve ]; then
  [ "$KIND" != adopted ] || die "an adopted item keeps its legacy approval (AC-50)"
  refuse() { echo "intake-gate: REFUSE $1"; exit 1; }
  OWN="$ITEM/owner.lock/owner"
  HT="$(awk '$1 == "thread" {print $2}' "$OWN" 2>/dev/null)"
  HG="$(awk '$1 == "generation" {print $2}' "$OWN" 2>/dev/null)"
  [ -n "$HT" ] && printf '%s\n' "$HG" | grep -Eq '^[1-9][0-9]*$' || refuse "HOLD no item lock held in $ITEM/owner.lock"
  for d in "$ITEM"/approvals/*/approval.md; do
    [ -f "$d" ] || continue
    if grep -qxF -- "- R-id: $A_RID" "$d"; then
      j="${d%/approval.md}"; refuse "EXISTS approvals/${j##*/} already records $A_RID"
    fi
  done
  P_HAVE="$(sha256 "$ITEM/packet.md" | cut -c1-12)"
  [ "$P_HAVE" = "$A_PACKET" ] || refuse "PACKET packet.md sha12 $P_HAVE is not the approved $A_PACKET"
  L_HAVE="$(plan_sha12)"
  [ "${L_HAVE:--}" = "$A_PLAN" ] || refuse "PLAN plan.md sha12 ${L_HAVE:--} is not the approved $A_PLAN"
  PC="$(config_value 'primary clone')"
  [ -n "$PC" ] && git -C "$PC" rev-parse --git-dir >/dev/null 2>&1 || die "run-state.md ## Config primary clone is not a git repo: ${PC:-none}"
  git -C "$PC" fetch -q origin || die "git -C $PC fetch origin failed"
  LS="$(git -C "$PC" ls-remote --symref origin HEAD)" || die "git -C $PC ls-remote --symref origin HEAD failed"
  BR="$(printf '%s\n' "$LS" | awk '$1 == "ref:" && $3 == "HEAD" {sub(/^refs\/heads\//, "", $2); print $2; exit}')"
  BASE="$(printf '%s\n' "$LS" | awk '$1 ~ /^[0-9a-f]{40}$/ && $2 == "HEAD" {print $1; exit}')"
  [ -n "$BR" ] && [ -n "$BASE" ] || die "ls-remote --symref origin HEAD gave no branch and SHA"
  GEN="$(awk '/^Generation:/ {print $2; exit}' "$(dirname "$(dirname "$ITEM")")/pstack-intake/coordinator.md" 2>/dev/null)"
  K_OLD="$(current_k)"; K=$(( ${K_OLD:-0} + 1 ))
  mkdir -p "$ITEM/approvals" || die "cannot create $ITEM/approvals"
  T="$ITEM/approvals/.tmp-$$"
  rm -rf "$T"; mkdir "$T" || die "cannot create $T"
  cp "$ITEM/packet.md" "$T/packet.md" || die "copy failed"
  PL=-; [ "$KIND" = full ] && { cp "$ITEM/plan.md" "$T/plan.md" || die "copy failed"; PL="$T/plan.md"; }
  fields "$T/packet.md" "$PL" "$TMPD/snap" || die "cannot read the packet or plan"
  PSHA="$(sha256 "$T/packet.md")"
  {
    echo "# Approval $K"
    echo
    echo "- Item: $KEY"
    echo "- Kind: $KIND"
    echo "- R-id: $A_RID"
    echo "- Coordinator generation: ${GEN:-unknown}"
    echo "- Hold: thread $HT generation $HG"
    echo "- Base: $BASE"
    echo "- Default branch: $BR"
    echo "- Packet sha256: $PSHA"
    if [ "$PL" = - ]; then echo "- Plan sha256: -"; else echo "- Plan sha256: $(sha256 "$PL")"; fi
    hashes "$TMPD/snap" | sed 's/^/- /'
  } > "$T/approval.md" || die "cannot write approval.md"
  [ ! -e "$ITEM/approvals/$K" ] || { rm -rf "$T"; refuse "EXISTS approvals/$K"; }
  mv "$T" "$ITEM/approvals/$K" || die "mv to approvals/$K failed"
  echo "intake-gate: APPROVED $K $PSHA base $BASE $BR"
  exit 0
fi

# ---- ready / land --------------------------------------------------------------
REPO="$(config_value repo)"
printf '%s\n' "$REPO" | grep -Eq '^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$' || die "run-state.md ## Config has no repo <owner>/<repo> row"
PR="$(grep -E '^\|[ \t]*pr[ \t]*\|' "$RS" | grep -Eo '#[0-9]+' | tail -n 1 | tr -d '#')"
[ -n "$PR" ] || die "run-state.md has no | pr | row with #<n>"

INFO="$("$GH" pr view "$PR" -R "$REPO" --json state,headRefOid,isDraft --jq '.state+" "+.headRefOid+" "+(.isDraft|tostring)')" \
  || die "gh pr view $PR -R $REPO failed"
set -- $INFO
STATE="${1:-}"; H1="${2:-}"; DRAFT="${3:-}"
printf '%s\n' "$H1" | grep -Eq '^[0-9a-f]{40}$' || die "gh gave no 40-hex head: $INFO"

if [ "$MODE" = land ] && [ "$STATE" = MERGED ]; then
  echo "intake-gate: LANDED #$PR @$H1"
  exit 0
fi

NFAIL=0
fail() { echo "intake-gate: FAIL $1"; NFAIL=$((NFAIL + 1)); }
[ "$STATE" = OPEN ] || { fail "STATE #$PR is ${STATE:-unknown}"; exit 1; }

# 3. scope
ac_delta > "$TMPD/scope"; rc=$?
case "$rc" in
  0) ;;
  1|4) sed 's/^intake-gate: /intake-gate: FAIL SCOPE /' "$TMPD/scope"; exit 1 ;;
  *) exit 2 ;;
esac

# 4. git and head
if [ "$WT" = - ]; then
  G="$(config_value 'primary clone')"
  [ -n "$G" ] || die "no worktree and no primary clone in run-state.md ## Config"
else
  G="$WT"
fi
git -C "$G" rev-parse --git-dir >/dev/null 2>&1 || die "not a git repo: $G"
git -C "$G" fetch -q origin || die "git -C $G fetch origin failed"
DEF="$(git -C "$G" ls-remote --symref origin HEAD | awk '$1 == "ref:" && $3 == "HEAD" {sub(/^refs\/heads\//, "", $2); print $2; exit}')"
[ -n "$DEF" ] || die "ls-remote --symref origin HEAD gave no default branch"
git -C "$G" cat-file -e "$H1^{commit}" 2>/dev/null || { fail "HEAD remote $H1 is not in $G after fetch"; exit 1; }
if [ "$WT" != - ]; then
  LOCAL="$(git -C "$WT" rev-parse HEAD)" || die "git -C $WT rev-parse HEAD failed"
  [ "$LOCAL" = "$H1" ] || fail "HEAD local $LOCAL remote $H1"
fi
BASE="$(git -C "$G" merge-base "origin/$DEF" "$H1")" || die "no merge-base of origin/$DEF and $H1"

# 5. conformance (script)
CPLAN="$ITEM/plan.md"; [ "$KIND" = short ] && CPLAN="$ITEM/packet.md"
AMD=-; [ -f "$ITEM/amendments.md" ] && AMD="$ITEM/amendments.md"
set -- --require-ac-ref
if [ "$KIND" = adopted ]; then
  LT="$(for r in "$(dirname "$ITEM")"/*/registry.md; do [ -f "$r" ] && cat "$r"; done | awk -F'|' -v k="$KEY" '
    { key = $2; st = $3; gsub(/^[ \t]+|[ \t]+$/, "", key); gsub(/^[ \t]+|[ \t]+$/, "", st) }
    key == k && st == "adopted" && match($0, /Legacy amendments through: (A-[0-9]+|none)/) {
      v = substr($0, RSTART, RLENGTH); sub(/.*: /, "", v); print v }' | tail -n 1)"
  [ -n "$LT" ] || die "adopted item $KEY has no registry row with Legacy amendments through"
  set -- "$@" --legacy-through "$LT"
fi
bash "$HERE/plan-conformance.sh" "$@" "$CPLAN" "$AMD" "$G" "$BASE" "$H1" > "$TMPD/conf" 2> "$TMPD/conf.err"; rc=$?
case "$rc" in
  0) ;;
  1) while IFS= read -r l; do fail "${l#FAIL }"; done < <(grep '^FAIL ' "$TMPD/conf") ;;
  *) fail "CONFORMANCE $(head -n 1 "$TMPD/conf.err")" ;;
esac

# chain rows: `<n>\t<stage>\t<head>\t<record>` in file order
awk -F'|' '/^\|/ { s = $2; h = $4; r = $5
  gsub(/^[ \t]+|[ \t]+$/, "", s); gsub(/^[ \t]+|[ \t]+$/, "", h); gsub(/^[ \t]+|[ \t]+$/, "", r)
  if (s == "review" || s == "conformance") print NR "\t" s "\t" h "\t" r }' "$RS" > "$TMPD/rows"

# covers_check <label> <rowHead>: 0 current, else one FAIL line
covers_check() {
  out="$(bash "$HERE/intake-covers.sh" "$G" "$KEY" "$2" "$H1" 2>&1)"; c=$?
  case "$c" in
    0) return 0 ;;
    1) fail "STALE $1 @$2 ($(printf '%s\n' "$out" | head -n 1 | sed 's/^intake-covers: //'))" ;;
    3) fail "NOT_ON_BRANCH $1 @$2" ;;
    *) fail "STALE $1 @$2 (covers error: $(printf '%s\n' "$out" | tail -n 1))" ;;
  esac
  return 1
}

# 6. reviews
TIER="$(grep -E '^(- )?Tier:' "$RS" | tail -n 1)"
case "$TIER" in
  *Full*) REQ="interrogate thermos" ;;
  *Routine*) REQ="merged-cold-reviewer" ;;  # or exempt (mechanical: <reason>), below
  *Exempt*) REQ="exempt" ;;
  *) REQ=""; fail "TIER no Tier: line in run-state.md" ;;
esac
for r in $REQ; do
  name="$(printf '%s' "$r" | tr '-' ' ')"
  mech=0; [ "$r" = merged-cold-reviewer ] && mech=1
  row="$(awk -F'\t' -v n="$name" -v mech="$mech" '$2 == "review" && $4 !~ /^BLOCKED/ &&
    (index($4, n) == 1 || (mech && $4 ~ /^exempt \(mechanical:[ \t]*[^ \t)]/))' "$TMPD/rows" | tail -n 1)"
  if [ -z "$row" ]; then
    if [ "$mech" -eq 1 ]; then fail "REVIEW $name (or exempt (mechanical: <reason>)) has no row"
    else fail "REVIEW $name has no row"; fi
    continue
  fi
  covers_check "review $name" "$(printf '%s\n' "$row" | cut -f3)" || :
done
LB="$(awk -F'\t' '$2 == "review" && $4 ~ /BLOCKED: independent review/ {n = $1} END {print n + 0}' "$TMPD/rows")"
LR="$(awk -F'\t' '$2 == "review" && $4 !~ /BLOCKED/ {n = $1} END {print n + 0}' "$TMPD/rows")"
[ "$LB" -gt 0 ] && [ "$LB" -gt "$LR" ] && fail "BLOCKED independent review"

# 7. conformance row and matches
crow="$(awk -F'\t' '$2 == "conformance"' "$TMPD/rows" | tail -n 1)"
if [ -z "$crow" ]; then
  fail "MATCHES no conformance row"
else
  crec="$(printf '%s\n' "$crow" | cut -f4)"
  if covers_check conformance "$(printf '%s\n' "$crow" | cut -f3)"; then
    case "$TIER" in
      *Full*|*Routine*)
        if [ "$KIND" = short ]; then UNITS=S1
        else UNITS="$(grep -Eo '^## (U[0-9]+[.:]|S[A-Za-z0-9]+:)' "$CPLAN" | sed -E 's/^## //; s/[.:]$//')"; fi
        for u in $UNITS; do
          printf '%s\n' "$crec" | grep -Eq "(^|[^A-Za-z0-9])$u matches" || fail "MATCHES $u has no matches in the conformance row"
        done ;;
      *Exempt*)
        case "$crec" in *"reviewer n/a (Exempt)"*) ;; *) fail "MATCHES Exempt row lacks reviewer n/a (Exempt)" ;; esac ;;
    esac
  fi
  # the recorded amendments.md sha256 (first 12 hex) or none: the last `amendments` segment up to `;`
  aseg="$(printf '%s\n' "$crec" | awk '{ i = 0; s = $0
    while ((j = index(s, "amendments")) > 0) { i += j; s = substr(s, j + 1) }
    if (i) { s = substr($0, i); sub(/;.*/, "", s); print s } }')"
  arec="$(printf '%s\n' "$aseg" | grep -Eo 'sha256 [0-9a-f]{12}' | tail -n 1 | cut -d' ' -f2)"
  [ -n "$arec" ] || case "$aseg" in *none*) arec=none ;; esac
  ahave=none; [ -f "$ITEM/amendments.md" ] && ahave="$(sha256 "$ITEM/amendments.md" | cut -c1-12)"
  if [ -z "$arec" ]; then fail "STALE conformance row records no amendments sha256 (amendments.md is $ahave)"
  elif [ "$arec" != "$ahave" ]; then fail "STALE conformance amendments.md sha256 $ahave, row records $arec"; fi
fi

# 8. verified AC
REQDOC="$ITEM/packet.md"; [ "$KIND" = adopted ] && REQDOC="$ITEM/requirements.md"
ACTIVE="$(awk '
  /^## / { inb = ($0 ~ /^## Acceptance criteria/); next }
  inb && /^\|/ { line = $0; gsub(/\\\|/, "", line); n = split(line, c, "|")
    f = c[2]; gsub(/^[ \t]+|[ \t]+$/, "", f)
    if (f ~ /^AC-[0-9]+$/) { d = dcol ? tolower(c[dcol]) : "active"; gsub(/^[ \t]+/, "", d)
      if (d ~ /^active/) print f }
    else for (i = 2; i < n; i++) { t = tolower(c[i]); gsub(/^[ \t]+|[ \t]+$/, "", t); if (t == "disposition") dcol = i } }
  inb && /^[-*+] (\[[ xX]\] )?AC-[0-9]+[:.]/ { s = $0; sub(/^[-*+] (\[[ xX]\] )?/, "", s); sub(/[:.].*/, "", s); print s }' "$REQDOC")"
awk -F'|' '
  /^## / { inb = ($0 ~ /^## Verification/); next }
  inb && /^\|/ { a = $2; r = $3; h = $5
    gsub(/^[ \t]+|[ \t]+$/, "", a); gsub(/^[ \t]+|[ \t]+$/, "", r); gsub(/^[ \t]+|[ \t]+$/, "", h)
    if (a ~ /^AC-[0-9]+$/) print a "\t" r "\t" h }' "$RS" > "$TMPD/verify"
for a in $ACTIVE; do
  vrow="$(awk -F'\t' -v a="$a" '$1 == a' "$TMPD/verify" | tail -n 1)"
  if [ -z "$vrow" ]; then fail "AC $a has no verify row"; continue; fi
  res="$(printf '%s\n' "$vrow" | cut -f2 | tr 'A-Z' 'a-z')"
  case "$res" in
    "unverified (post-merge)"|"unverified (post merge)") ;;
    verified) covers_check "verify $a" "$(printf '%s\n' "$vrow" | cut -f3)" || : ;;
    *) fail "AC $a $res" ;;
  esac
done

# 9. PR copies
copy_check() {  # copy_check <working file> <copy name>
  p="docs/specs/$KEY-$2"
  if [ ! -f "$1" ]; then
    git -C "$G" cat-file -e "$H1:$p" 2>/dev/null && fail "STALE_COPY $p exists but $(basename "$1") does not"
    return 0
  fi
  git -C "$G" show "$H1:$p" > "$TMPD/copy" 2>/dev/null || { fail "STALE_COPY $p missing at @$H1"; return 0; }
  [ "$(sha256 "$TMPD/copy")" = "$(sha256 "$1")" ] || fail "STALE_COPY $p differs from $(basename "$1")"
}
if [ "$KIND" = adopted ]; then copy_check "$ITEM/requirements.md" requirements.md
else copy_check "$ITEM/packet.md" requirements.md; fi
[ "$KIND" = short ] || copy_check "$ITEM/plan.md" plan.md
copy_check "$ITEM/amendments.md" amendments.md

[ "$NFAIL" -eq 0 ] || exit 1

if [ "$MODE" = land ]; then
  echo "intake-gate: OPEN land #$PR $REPO @$H1"
  exit 0
fi
echo "intake-gate: OPEN ready #$PR $REPO @$H1"
[ "$EXEC" -eq 1 ] || exit 0

MARKED=0
if [ "$DRAFT" = true ]; then
  "$GH" pr ready "$PR" -R "$REPO" >/dev/null || die "gh pr ready $PR failed"
  MARKED=1
fi
H2="$("$GH" pr view "$PR" -R "$REPO" --json headRefOid --jq .headRefOid)" || die "gh pr view $PR (re-read) failed"
if [ "$H2" != "$H1" ]; then
  if [ "$MARKED" -eq 1 ]; then "$GH" pr ready "$PR" -R "$REPO" --undo >/dev/null || die "gh pr ready --undo $PR failed"; fi
  echo "intake-gate: HEAD MOVED @$H1 -> @$H2"
  exit 1
fi
echo "intake-gate: MARKED ready #$PR @$H1"
exit 0
