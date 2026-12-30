#!/usr/bin/env bash
# intake-coverage.sh — the pstack-intake plan Coverage check (stages/plan.md,
# step 6, item 3): every active AC is planned exactly once and proved.
#
# usage: intake-coverage.sh <requirements.md> <plan.md>
#
# requirements.md (or a short packet.md): the `## Acceptance criteria` table (template.md). Its
# header row names the columns; the cell under `Disposition` gives each AC's
# disposition (it starts with active, deferred or dropped). A row whose first
# cell is `AC-<n>` is an AC. An escaped `\|` inside a cell is text, not a
# column break.
# plan.md (the plan skeleton in template.md): each `## S<id>:` heading starts
# a slice, which ends at the next `## ` heading. Inside a slice:
#   - AC: <ids>              the AC the slice delivers (`none` for no AC)
#   ### Verification         the slice's required Verification block, with
#                            `- Tests:`, `- Live check:`, `- Perf:` and
#                            `- AC map:` lines
#   - AC map: AC-1: <check> (<method>); AC-2: ...
#                            the ids it names; the entry may continue on
#                            indented lines up to a blank line, a heading or
#                            the next top-level `- ` line.
# An R7 unit section `## U<n>. ...` (also `## U<n>: ...`) is a slice too. Its
# checkbox lines (`- [ ] ` or `- [x] ` optional) carry its verification:
#   - [ ] Unit: ...   - [ ] Live: ...   - [ ] Perf: ...
#   - AC map: AC-1, AC-2 (<notes>)  the AC the unit delivers (`none` for no AC),
#                            continuing on indented lines as above
# so a unit needs no `- AC:` line or `### Verification` block; a missing line is
# INCOMPLETE <U> missing <Unit|Live|Perf|AC map>.
# A plan with no slice or unit heading is read as a short packet: its
# `## Files` section is the one slice S1, which delivers every active AC; it
# needs no AC line or Verification block. The packet may be both arguments
# (`intake-coverage.sh packet.md packet.md`); its AC table may lack the
# Disposition column, and then every AC is active.
# AC ids are `AC-<n>`, listed one by one. Only criterion references count: an
# id standing alone, not inside a word or path, so a proof command such as
# `./tests/AC-1-2026.sh` names no AC. A range of criterion references, such as
# `AC-1..AC-10`, `AC-1–AC-3`, `AC-1-3` or `AC-1 - AC-2`, is a RANGE problem and
# names neither end. Files may have CRLF line ends and any UTF-8 text.
#
# Output: `intake-coverage: PASS|FAIL <n> problems`, then one line per problem:
#   FAIL UNPLANNED <AC>              an active AC in no slice
#   FAIL MULTI_SLICE <AC> in <S..>   an active AC in more than one slice
#   FAIL INACTIVE <AC> (<disp>) in <S>  a deferred or dropped AC in a slice
#   FAIL UNKNOWN <AC> in <S>         a slice names an AC the table lacks
#   FAIL NO_AC_LINE <S>              a slice with no `- AC:` line
#   FAIL NO_VERIFICATION <S>         a slice with no `### Verification` block
#   FAIL INCOMPLETE <S> missing <label>  a Verification block lacks a line
#   FAIL UNMAPPED <AC> in <S>        a slice's AC its AC map does not name
#   FAIL MAP_OUTSIDE <AC> in <S>     an AC map naming an AC its slice lacks
#   FAIL NO_DISPOSITION <AC>         an AC row with no disposition cell
#   FAIL DUPLICATE <AC or S>         an AC row or slice heading given twice
#   FAIL RANGE <text> in <S>         a slice names AC as a range
#
# Exit 0 pass, 1 problems, 2 usage (missing file, no AC rows, no Disposition
# column, no slices).
#
# Bash 3.2 compatible.
set -eu

usage() {
  echo "usage: intake-coverage.sh <requirements.md> <plan.md>" >&2
  [ $# -gt 0 ] && echo "intake-coverage: $1" >&2
  exit 2
}

[ $# -eq 2 ] || usage "expected 2 arguments, got $#"
REQ="$1"; PLAN="$2"
[ -f "$REQ" ] && [ -r "$REQ" ] || usage "requirements not readable: $REQ"
[ -f "$PLAN" ] && [ -r "$PLAN" ] || usage "plan not readable: $PLAN"

rc=0
# LC_ALL=C: the id scan takes single bytes (substr), and macOS awk under a UTF-8
# locale fails with `towc: multibyte conversion failure` on a byte cut from a
# multibyte character, such as the one before `AC-1` in `“AC-1”`.
LC_ALL=C awk -v req="$REQ" '
function trim(s) { sub(/^[ \t]+/, "", s); sub(/[ \t]+$/, "", s); return s }
# wordch <c> — 1 when c continues a word or path (`AC-1.sh`, `t/AC-1`).
function wordch(c) { return c != "" && (c ~ /[A-Za-z0-9_]/ || index("./-", c) > 0) }
# joined <rest> — 1 when the text after an id continues its word or path.
function joined(t,    c) {
  c = substr(t, 1, 1)
  return c ~ /[A-Za-z0-9_]/ || c == "/" || ((c == "." || c == "-") && substr(t, 2, 1) ~ /[A-Za-z0-9_]/)
}
# ids <text> <key> <slice> — adds each criterion reference AC-<n> in text to
# the list named by key. A criterion reference stands alone: an id inside a
# word or path (`./tests/AC-1-2026.sh`) is not one. A range of criterion
# references (`AC-1..AC-10`, `AC-1–AC-3`, `AC-1-3`, `AC-1 - AC-2`) is a RANGE
# problem and adds neither end.
function ids(text, key, sl,    s, id, prev, r) {
  s = text; prev = ""
  while (match(s, /AC-[0-9]+/)) {
    if (RSTART > 1) prev = substr(s, RSTART - 1, 1)
    id = substr(s, RSTART, RLENGTH); s = substr(s, RSTART + RLENGTH)
    if (wordch(prev)) { prev = "0"; continue }
    prev = "0"
    if (match(s, /^[ \t]*(\.\.\.?|–|—)[ \t]*(AC-)?[0-9]+/) || match(s, /^-(AC-)?[0-9]+/) || match(s, /^[ \t]*-[ \t]*AC-[0-9]+/)) {
      r = id substr(s, 1, RLENGTH)
      if (joined(substr(s, RLENGTH + 1))) continue
      s = substr(s, RLENGTH + 1)
      if (!(("range", sl, r) in seen)) { seen["range", sl, r] = 1; problem("RANGE " r " in " sl) }
      continue
    }
    if (joined(s)) continue
    if (!((key, id) in seen)) { seen[key, id] = 1; list[key] = list[key] " " id }
  }
}
function problem(s) { probs[++np] = "FAIL " s }

{ sub(/\r$/, "") }
FNR == 1 { fileno++ }

fileno == 1 {
  if ($0 ~ /^## /) { inac = ($0 ~ /^## Acceptance criteria[ \t]*$/); next }
  if (!inac || $0 !~ /^[ \t]*\|/) next
  # An escaped pipe is cell text: hide it before the split.
  row = $0; gsub(/\\\|/, "\001", row)
  n = split(row, c, "|")
  if (!dcol) for (i = 2; i <= n; i++) if (tolower(trim(c[i])) == "disposition") { dcol = i; break }
  id = trim(c[2])
  if (id !~ /^AC-[0-9]+$/) next
  if (id in disp) { problem("DUPLICATE " id); next }
  acs[++nac] = id
  disp[id] = ""
  if (dcol && dcol <= n) {
    v = tolower(trim(c[dcol]))
    if (v ~ /^(active|deferred|dropped)([^a-z]|$)/) { match(v, /^[a-z]+/); disp[id] = substr(v, 1, RLENGTH) }
  }
  next
}

{
  if ($0 ~ /^## S[0-9]+([: \t]|$)/ || $0 ~ /^## U[0-9]+([.: \t]|$)/) {
    sid = $2; sub(/[.:].*$/, "", sid)
    if (sid in sidx) { problem("DUPLICATE " sid); sid = ""; next }
    sl[++ns] = sid; sidx[sid] = ns; inver = 0; inmap = 0
    unit = (sid ~ /^U/); if (unit) { isunit[sid] = 1; hasac[sid] = 1; hasver[sid] = 1 }
    next
  }
  if ($0 ~ /^## Files[ \t]*$/) sawfiles = 1
  if ($0 ~ /^## /) { sid = ""; inver = 0; inmap = 0; next }
  if (sid == "") next
  if (unit) {
    if (inmap) {
      if ($0 ~ /^[ \t]*$/ || $0 ~ /^- /) inmap = 0
      else { ids($0, "ac" SUBSEP sid, sid); ids($0, "map" SUBSEP sid, sid); next }
    }
    if ($0 ~ /^[ \t]*- (\[[ xX]\] )?(Unit|Live|Perf|AC map):/) {
      lab = $0; sub(/^[ \t]*- (\[[ xX]\] )?/, "", lab); sub(/:.*$/, "", lab); label[sid, lab] = 1
      if (lab == "AC map") { l = $0; sub(/^[^:]*:/, "", l); ids(l, "ac" SUBSEP sid, sid); ids(l, "map" SUBSEP sid, sid); inmap = 1 }
    }
    next
  }
  if ($0 ~ /^### /) { inver = ($0 ~ /^### Verification[ \t]*$/); if (inver) hasver[sid] = 1; inmap = 0; next }
  if (inmap) {
    if ($0 ~ /^[ \t]*$/ || $0 ~ /^- /) inmap = 0
    else { ids($0, "map" SUBSEP sid, sid); next }
  }
  if (!inver && $0 ~ /^[ \t]*- AC:/) { hasac[sid] = 1; l = $0; sub(/^[ \t]*- AC:/, "", l); ids(l, "ac" SUBSEP sid, sid); next }
  if (inver && $0 ~ /^[ \t]*- (Tests|Live check|Perf|AC map):/) {
    lab = $0; sub(/^[ \t]*- /, "", lab); sub(/:.*$/, "", lab); label[sid, lab] = 1
    if (lab == "AC map") { l = $0; sub(/^[ \t]*- AC map:/, "", l); ids(l, "map" SUBSEP sid, sid); inmap = 1 }
  }
}

END {
  packet = (ns == 0 && sawfiles)
  if (nac == 0) { print "intake-coverage: no AC rows in the Acceptance criteria table of " req > "/dev/stderr"; exit 2 }
  if (!dcol && !packet) { print "intake-coverage: no Disposition column in the Acceptance criteria table header of " req > "/dev/stderr"; exit 2 }
  if (ns == 0 && !packet) { print "intake-coverage: no `## S<id>:` slices, `## U<n>.` units or packet `## Files` in the plan" > "/dev/stderr"; exit 2 }
  if (packet) {
    # the short packet: `## Files` is S1 and delivers every active AC
    sl[++ns] = "S1"; ispacket["S1"] = 1
    for (k = 1; k <= nac; k++) {
      if (!dcol) disp[acs[k]] = "active"
      if (disp[acs[k]] == "active") { list["ac" SUBSEP "S1"] = list["ac" SUBSEP "S1"] " " acs[k]; seen["map" SUBSEP "S1", acs[k]] = 1; seen["ac" SUBSEP "S1", acs[k]] = 1 }
    }
  }
  nlab = split("Tests|Live check|Perf|AC map", labs, "|")
  nulab = split("Unit|Live|Perf|AC map", ulabs, "|")
  for (k = 1; k <= ns; k++) {
    s = sl[k]
    if (s in isunit) { for (j = 1; j <= nulab; j++) if (!((s, ulabs[j]) in label)) problem("INCOMPLETE " s " missing " ulabs[j]) }
    else if (!(s in ispacket)) {
    if (!(s in hasac)) problem("NO_AC_LINE " s)
    if (!(s in hasver)) problem("NO_VERIFICATION " s)
    else for (j = 1; j <= nlab; j++) if (!((s, labs[j]) in label)) problem("INCOMPLETE " s " missing " labs[j])
    }
    m = split(list["ac" SUBSEP s], a, " ")
    for (j = 1; j <= m; j++) {
      id = a[j]
      if (!(id in disp)) { problem("UNKNOWN " id " in " s); continue }
      if (disp[id] != "active") { if (disp[id] != "") problem("INACTIVE " id " (" disp[id] ") in " s); continue }
      where[id] = where[id] (where[id] == "" ? "" : ", ") s; cnt[id]++
      if (!(("map" SUBSEP s, id) in seen)) problem("UNMAPPED " id " in " s)
    }
    m = split(list["map" SUBSEP s], a, " ")
    for (j = 1; j <= m; j++) if (!(("ac" SUBSEP s, a[j]) in seen)) problem("MAP_OUTSIDE " a[j] " in " s)
  }
  for (k = 1; k <= nac; k++) {
    id = acs[k]
    if (disp[id] == "") { problem("NO_DISPOSITION " id); continue }
    if (disp[id] != "active") continue
    if (cnt[id] == 0) problem("UNPLANNED " id)
    else if (cnt[id] > 1) problem("MULTI_SLICE " id " in " where[id])
  }
  print "intake-coverage: " (np ? "FAIL" : "PASS") " " (np + 0) " problems"
  for (k = 1; k <= np; k++) print probs[k]
  exit (np ? 1 : 0)
}
' "$REQ" "$PLAN" || rc=$?
exit "$rc"
