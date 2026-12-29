#!/usr/bin/env bash
# Fixture tests for harness-skills/bin/crew-configure. Uses a throwaway
# mktemp dir; never touches the real ~/.claude.
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN="$HERE/../bin/crew-configure"
TMP="$(mktemp -d)"

cleanup() {
  rm -rf "$TMP"
}
trap cleanup EXIT

FAILED=0
pass() { echo "PASS: $1"; }
fail() { echo "FAIL: $1"; FAILED=1; }

assert_eq() {
  desc="$1"; expected="$2"; actual="$3"
  if [ "$expected" = "$actual" ]; then
    pass "$desc"
  else
    fail "$desc (expected [$expected], got [$actual])"
  fi
}

run_cc() {
  CREW_CONFIG_FILE="$CFG" "$BASH" "$BIN" "$@"
}

# --- case: create from absent -------------------------------------------
CFG="$TMP/c1.json"
OUT="$(run_cc set research_root=/tmp/r1 2>&1)"
rc=$?
assert_eq "create-from-absent exit" "0" "$rc"
if [ -f "$CFG" ] && jq -e . <"$CFG" >/dev/null 2>&1; then
  pass "create-from-absent produced valid JSON"
else
  fail "create-from-absent did not produce a valid file"
fi
val="$(jq -r .research_root "$CFG" 2>/dev/null)"
assert_eq "create-from-absent value" "/tmp/r1" "$val"

# --- case: preserve pre-existing (unknown to us) keys on further set -----
tmp_merge="$(mktemp)"
jq '. + {"future_key": "kept"}' "$CFG" > "$tmp_merge" && mv "$tmp_merge" "$CFG"
run_cc set audit_output_root=/tmp/audit >/dev/null 2>&1
fk="$(jq -r .future_key "$CFG" 2>/dev/null)"
assert_eq "unknown existing key preserved" "kept" "$fk"
ar="$(jq -r .audit_output_root "$CFG" 2>/dev/null)"
assert_eq "new key also written" "/tmp/audit" "$ar"

# --- case: malformed file refused, untouched ------------------------------
CFG="$TMP/bad.json"
printf '{ not json' > "$CFG"
before_sum="$(md5sum "$CFG" | awk '{print $1}')"
OUT="$(run_cc set research_root=/tmp/x 2>&1)"
rc=$?
assert_eq "malformed refused exit code" "3" "$rc"
after_sum="$(md5sum "$CFG" | awk '{print $1}')"
assert_eq "malformed file untouched (checksum)" "$before_sum" "$after_sum"
if echo "$OUT" | grep -q 'is not valid JSON'; then
  pass "malformed refusal message present"
else
  fail "malformed refusal message missing (got: $OUT)"
fi

# --- case: unknown key refused --------------------------------------------
CFG="$TMP/c2.json"
OUT="$(run_cc set bogus_key=1 2>&1)"
rc=$?
assert_eq "unknown key exit code" "2" "$rc"
if echo "$OUT" | grep -q "unknown key 'bogus_key'"; then
  pass "unknown key message present"
else
  fail "unknown key message missing (got: $OUT)"
fi
if [ -f "$CFG" ]; then
  fail "unknown key set created a file anyway"
else
  pass "unknown key set created no file"
fi

# --- case: type validation - array key via set is refused ------------------
CFG="$TMP/c3.json"
OUT="$(run_cc set org_allowlist=foo 2>&1)"
rc=$?
assert_eq "array-via-set exit code" "2" "$rc"
if echo "$OUT" | grep -q "use: .*set-list"; then
  pass "array-via-set message points to set-list"
else
  fail "array-via-set message wrong (got: $OUT)"
fi

# --- case: type validation - scalar key via set-list is refused ------------
CFG="$TMP/c4.json"
OUT="$(run_cc set-list research_root foo,bar 2>&1)"
rc=$?
assert_eq "scalar-via-set-list exit code" "2" "$rc"
if echo "$OUT" | grep -q "is not an array"; then
  pass "scalar-via-set-list message correct"
else
  fail "scalar-via-set-list message wrong (got: $OUT)"
fi

# --- case: set-list writes an array correctly -------------------------------
CFG="$TMP/c5.json"
run_cc set-list org_allowlist "acme,example-org" >/dev/null 2>&1
list_out="$(jq -c .org_allowlist "$CFG" 2>/dev/null)"
assert_eq "set-list org_allowlist value" '["acme","example-org"]' "$list_out"

# --- case: set-list marketplaces (name:repo pairs) --------------------------
CFG="$TMP/c6.json"
run_cc set-list marketplaces "cjs-plugins:~/repos/ai-crew" >/dev/null 2>&1
mp_name="$(jq -r '.marketplaces[0].name' "$CFG" 2>/dev/null)"
mp_repo="$(jq -r '.marketplaces[0].repo' "$CFG" 2>/dev/null)"
assert_eq "set-list marketplaces name" "cjs-plugins" "$mp_name"
assert_eq "set-list marketplaces repo" "~/repos/ai-crew" "$mp_repo"

# --- case: dotted lanes key set/unset ---------------------------------------
CFG="$TMP/c7.json"
run_cc set lanes.scout=my:scout >/dev/null 2>&1
lv="$(jq -r .lanes.scout "$CFG" 2>/dev/null)"
assert_eq "lanes.scout set" "my:scout" "$lv"
run_cc unset lanes.scout >/dev/null 2>&1
lv2="$(jq -r '.lanes.scout // "GONE"' "$CFG" 2>/dev/null)"
assert_eq "lanes.scout unset" "GONE" "$lv2"

# --- case: show on absent prints "absent" + the path ------------------------
CFG="$TMP/does-not-exist.json"
OUT="$(run_cc show 2>&1)"
rc=$?
assert_eq "show-absent exit" "0" "$rc"
if echo "$OUT" | grep -qF "$CFG"; then
  pass "show-absent prints the config path"
else
  fail "show-absent did not print the path (got: $OUT)"
fi
if echo "$OUT" | grep -q '^absent$'; then
  pass "show-absent prints 'absent'"
else
  fail "show-absent did not print 'absent' (got: $OUT)"
fi

# --- case: lock is cleaned up after a run -----------------------------------
CFG="$TMP/c8.json"
run_cc set research_root=/tmp/lockcheck >/dev/null 2>&1
if [ -d "${CFG}.lock" ]; then
  fail "lock directory left behind after a successful run"
else
  pass "lock directory cleaned up after a successful run"
fi
# ... and after a refused (error-path) run too.
CFG="$TMP/c9-bad.json"
printf 'not json at all' > "$CFG"
run_cc set research_root=/tmp/x >/dev/null 2>&1
if [ -d "${CFG}.lock" ]; then
  fail "lock directory left behind after a refused (malformed) run"
else
  pass "lock directory cleaned up after a refused (malformed) run"
fi

# --- case: workspace-layout keys are settable scalars, and unsettable --------
CFG="$TMP/c10.json"
OUT="$(run_cc set 'workspace_root=~/src' 'coordinator_home=~/src/hub' \
  'handoffs_dir=~/src/handoffs' t3_worktrees_dir=/tmp/t3wt 2>&1)"
rc=$?
assert_eq "workspace keys set exit" "0" "$rc"
for kv in 'workspace_root=~/src' 'coordinator_home=~/src/hub' \
  'handoffs_dir=~/src/handoffs' 't3_worktrees_dir=/tmp/t3wt'; do
  k="${kv%%=*}"
  assert_eq "workspace key $k stored verbatim" "${kv#*=}" "$(jq -r ".$k" "$CFG" 2>/dev/null)"
done
run_cc unset coordinator_home >/dev/null 2>&1
assert_eq "workspace key unset" "null" "$(jq -r .coordinator_home "$CFG" 2>/dev/null)"
OUT="$(run_cc set-list workspace_root a,b 2>&1)"
rc=$?
assert_eq "workspace key refused by set-list" "2" "$rc"

# --- case: layout values must be absolute or ~/, end in a name, no outer whitespace ---
CFG="$TMP/c11.json"
run_cc set 'coordinator_home=~/hub' >/dev/null 2>&1
before_sum="$(md5sum "$CFG" | awk '{print $1}')"
for k in workspace_root coordinator_home handoffs_dir t3_worktrees_dir; do
  for bad in "" "/" "//" "///" "relative/dir" "~" "~user/x" " /abs" "/abs " "~/x	" \
      " /outside/hub " "/tmp/.." "/tmp/../" "/." "/./" "~/" "~//" "~/." "~/src/.." \
      "/a/./." "/abs/ "; do
    OUT="$(run_cc set "$k=$bad" 2>&1)"
    rc=$?
    assert_eq "layout $k=[$bad] refused" "2" "$rc"
  done
done
# A bad value in a multi-key set writes nothing, not even the good keys.
OUT="$(run_cc set 'workspace_root=~/src' 'handoffs_dir=rel' 2>&1)"
rc=$?
assert_eq "multi-key set with a bad layout value refused" "2" "$rc"
assert_eq "refused layout set left the file untouched" "$before_sum" \
  "$(md5sum "$CFG" | awk '{print $1}')"
case "$OUT" in
  *"invalid handoffs_dir"*) pass "refusal names the key" ;;
  *) fail "refusal names the key (got [$OUT])" ;;
esac
for good in '/abs/path' '~/x' '/a b/c' '/tmp/..x' '~/.hidden' '/abs/path/' '~/x//'; do
  OUT="$(run_cc set "handoffs_dir=$good" 2>&1)"
  rc=$?
  assert_eq "layout handoffs_dir=[$good] accepted" "0" "$rc"
  assert_eq "layout handoffs_dir=[$good] stored" "$good" "$(jq -r .handoffs_dir "$CFG" 2>/dev/null)"
done
# A value that resolves to / through a symlink is refused, raw or via ~/.
mkdir -p "$TMP/home"
ln -s / "$TMP/rootlink"
ln -s / "$TMP/home/rootlink"
for bad in "$TMP/rootlink" "$TMP/rootlink/" '~/rootlink'; do
  OUT="$(HOME="$TMP/home" run_cc set "handoffs_dir=$bad" 2>&1)"
  rc=$?
  assert_eq "layout handoffs_dir=[$bad] resolving to / refused" "2" "$rc"
done
ln -s "$TMP" "$TMP/home/tmplink"
OUT="$(HOME="$TMP/home" run_cc set 'handoffs_dir=~/tmplink' 2>&1)"
rc=$?
assert_eq "layout handoffs_dir through a symlink to a real dir accepted" "0" "$rc"
# Non-layout keys keep their old free-form rule.
OUT="$(run_cc set research_root=relative 2>&1)"
rc=$?
assert_eq "non-layout key not path-validated" "0" "$rc"

# --- cases: intake_interrogate_seats (#76) -------------------------------------
CFG="$TMP/seats.json"
run_cc set-list intake_interrogate_seats 'claudeAgent/claude-fable-5-2 effort=high,codex/gpt-6.3-astra reasoningEffort=medium' >/dev/null 2>&1
rc=$?
assert_eq "set-list intake_interrogate_seats exit" "0" "$rc"
assert_eq "set-list intake_interrogate_seats stores 2 entries, inner spaces kept" \
  '["claudeAgent/claude-fable-5-2 effort=high","codex/gpt-6.3-astra reasoningEffort=medium"]' \
  "$(jq -c .intake_interrogate_seats "$CFG" 2>/dev/null)"
OUT="$(run_cc set intake_interrogate_seats=x 2>&1)"
rc=$?
assert_eq "set intake_interrogate_seats=x refused exit" "2" "$rc"
if echo "$OUT" | grep -q "use: .*set-list"; then
  pass "set intake_interrogate_seats=x message points to set-list"
else
  fail "set intake_interrogate_seats=x message wrong (got: $OUT)"
fi
run_cc set-list intake_interrogate_seats 'a effort=high, b effort=low' >/dev/null 2>&1
assert_eq "set-list intake_interrogate_seats trims whitespace around commas" \
  '["a effort=high","b effort=low"]' "$(jq -c .intake_interrogate_seats "$CFG" 2>/dev/null)"
run_cc set-list intake_interrogate_seats 'a, ,b' >/dev/null 2>&1
assert_eq "set-list intake_interrogate_seats stores no blank entry" \
  '["a","b"]' "$(jq -c .intake_interrogate_seats "$CFG" 2>/dev/null)"
OUT="$(run_cc set-list intake_interrogate_seats '' 2>&1)"
rc=$?
assert_eq "set-list intake_interrogate_seats empty list refused exit" "2" "$rc"
assert_eq "empty list refusal leaves the stored seats unchanged" \
  '["a","b"]' "$(jq -c .intake_interrogate_seats "$CFG" 2>/dev/null)"
OUT="$(run_cc set-list intake_interrogate_seats ' , ' 2>&1)"
rc=$?
assert_eq "set-list intake_interrogate_seats blank-only list refused exit" "2" "$rc"
# R2: one seat is below the 2-seat minimum: refused rc=2, naming the key, config unchanged.
OUT="$(run_cc set-list intake_interrogate_seats 'only effort=high' 2>&1)"
rc=$?
assert_eq "set-list intake_interrogate_seats 1 value refused exit" "2" "$rc"
case "$OUT" in
  *intake_interrogate_seats*"at least 2"*) pass "1-seat refusal names the key and the 2-seat minimum" ;;
  *) fail "1-seat refusal message wrong (got: $OUT)" ;;
esac
assert_eq "1-seat refusal leaves the stored seats unchanged" \
  '["a","b"]' "$(jq -c .intake_interrogate_seats "$CFG" 2>/dev/null)"
OUT="$(run_cc set-list intake_interrogate_seats 'x, ,' 2>&1)"
rc=$?
assert_eq "set-list intake_interrogate_seats 1 value among blanks refused exit" "2" "$rc"
run_cc set-list intake_interrogate_seats 'c effort=high,d effort=low' >/dev/null 2>&1
rc=$?
assert_eq "set-list intake_interrogate_seats 2 values exit" "0" "$rc"
assert_eq "set-list intake_interrogate_seats 2 values stored" \
  '["c effort=high","d effort=low"]' "$(jq -c .intake_interrogate_seats "$CFG" 2>/dev/null)"
# R3: a value with an embedded newline is refused (crew_config_list would read it as extra entries).
OUT="$(run_cc set-list intake_interrogate_seats $'a\nb,c' 2>&1)"
rc=$?
assert_eq "set-list intake_interrogate_seats newline value refused exit" "2" "$rc"
case "$OUT" in
  *newline*) pass "newline refusal message names the newline" ;;
  *) fail "newline refusal message wrong (got: $OUT)" ;;
esac
assert_eq "newline refusal leaves the stored seats unchanged" \
  '["c effort=high","d effort=low"]' "$(jq -c .intake_interrogate_seats "$CFG" 2>/dev/null)"
# The newline refusal applies to every array key (A-2), e.g. org_allowlist.
before="$(jq -c .org_allowlist "$CFG" 2>/dev/null)"
run_cc set-list org_allowlist $'o1\no2' >/dev/null 2>&1
rc=$?
assert_eq "set-list org_allowlist newline value refused exit" "2" "$rc"
assert_eq "org_allowlist newline refusal leaves the stored value unchanged" \
  "$before" "$(jq -c .org_allowlist "$CFG" 2>/dev/null)"

# --- cases: duplicate interrogate seats (#80) ----------------------------------
# A duplicate (exact match after trimming) is refused rc=2, naming the key and the first
# recurring value in input order, with the config bytes unchanged.
CFG="$TMP/dup.json"
run_cc set-list intake_interrogate_seats 'x effort=high,y effort=low' >/dev/null 2>&1
cp "$CFG" "$TMP/dup.before"
OUT="$(run_cc set-list intake_interrogate_seats 'a effort=high,a effort=high' 2>&1)"
rc=$?
assert_eq "set-list intake_interrogate_seats duplicate refused exit" "2" "$rc"
case "$OUT" in
  *intake_interrogate_seats*"'a effort=high'"*) pass "duplicate refusal names the key and the duplicate entry" ;;
  *) fail "duplicate refusal message wrong (got: $OUT)" ;;
esac
if cmp -s "$TMP/dup.before" "$CFG"; then
  pass "duplicate refusal leaves the config bytes unchanged"
else
  fail "duplicate refusal changed the config"
fi
for dup_in in 'a , a' 'a,b, a'; do
  OUT="$(run_cc set-list intake_interrogate_seats "$dup_in" 2>&1)"
  rc=$?
  assert_eq "set-list intake_interrogate_seats '$dup_in' refused exit" "2" "$rc"
  case "$OUT" in
    *"duplicate entry 'a'"*) pass "'$dup_in' refusal names 'a'" ;;
    *) fail "'$dup_in' refusal message wrong (got: $OUT)" ;;
  esac
  if cmp -s "$TMP/dup.before" "$CFG"; then
    pass "'$dup_in' refusal leaves the config bytes unchanged"
  else
    fail "'$dup_in' refusal changed the config"
  fi
done
# Both b and a recur; the FIRST value in input order that recurs is named.
OUT="$(run_cc set-list intake_interrogate_seats 'b,a,b,a' 2>&1)"
rc=$?
assert_eq "set-list intake_interrogate_seats 'b,a,b,a' refused exit" "2" "$rc"
case "$OUT" in
  *"duplicate entry 'b'"*) pass "'b,a,b,a' refusal names b, the first in input order" ;;
  *) fail "'b,a,b,a' refusal should name b (got: $OUT)" ;;
esac
# Blank entries are dropped before the check, so two real values that repeat still refuse.
OUT="$(run_cc set-list intake_interrogate_seats 'a, ,a' 2>&1)"
rc=$?
assert_eq "set-list intake_interrogate_seats 'a, ,a' refused exit" "2" "$rc"
# The same model at different options is two seats: accepted, both stored.
run_cc set-list intake_interrogate_seats 'a effort=high,a effort=low' >/dev/null 2>&1
rc=$?
assert_eq "set-list intake_interrogate_seats option-distinct seats exit" "0" "$rc"
assert_eq "set-list intake_interrogate_seats option-distinct seats both stored" \
  '["a effort=high","a effort=low"]' "$(jq -c .intake_interrogate_seats "$CFG" 2>/dev/null)"

# The duplicate refusal comes before the config read: a config that is not valid JSON
# still gets exit 2 naming the duplicate (not exit 3), and its bytes stay put.
CFG="$TMP/dupbad.json"
printf '{not json' > "$CFG"
cp "$CFG" "$TMP/dupbad.before"
OUT="$(run_cc set-list intake_interrogate_seats 'a effort=high,a effort=high' 2>&1)"
rc=$?
assert_eq "duplicate against a malformed config exits 2 (not 3)" "2" "$rc"
case "$OUT" in
  *"duplicate entry 'a effort=high'"*) pass "duplicate against a malformed config names the duplicate" ;;
  *) fail "duplicate against a malformed config message wrong (got: $OUT)" ;;
esac
case "$OUT" in
  *"not valid JSON"*) fail "duplicate against a malformed config reached the JSON check (got: $OUT)" ;;
  *) pass "duplicate against a malformed config never reached the JSON check" ;;
esac
if cmp -s "$TMP/dupbad.before" "$CFG"; then
  pass "malformed config bytes unchanged by the duplicate refusal"
else
  fail "malformed config changed by the duplicate refusal"
fi

# Other keys keep today's order: the lock comes first, so a held lock still exits 1.
CFG="$TMP/dup.json"
mkdir "${CFG}.lock"
OUT="$(run_cc set-list org_allowlist x 2>&1)"
rc=$?
assert_eq "set-list org_allowlist under a held lock still exits 1" "1" "$rc"
case "$OUT" in
  *"could not acquire lock"*) pass "org_allowlist under a held lock names the lock" ;;
  *) fail "org_allowlist under a held lock message wrong (got: $OUT)" ;;
esac
# For the seats key an input refusal wins over the lock (declared in the header).
OUT="$(run_cc set-list intake_interrogate_seats 'a,a' 2>&1)"
rc=$?
assert_eq "seats duplicate under a held lock exits 2 (input refusal first)" "2" "$rc"
rmdir "${CFG}.lock"

# Interpreter: run_cc must run crew-configure under the suite's own bash, so a PATH bash of
# another version cannot hide a 3.2 incompatibility. The BASH_ENV probe records the version
# of the first bash that starts (crew-configure itself), then unsets BASH_ENV so a bash
# that crew-configure starts in turn (a jq wrapper script, say) records nothing.
CFG="$TMP/probe.json"
PROBE_LOG="$TMP/bashenv.log"
printf '%s\n' 'printf "%s\n" "$BASH_VERSION" >> "$PROBE_LOG"; unset BASH_ENV' > "$TMP/probe.sh"
: > "$PROBE_LOG"
BASH_ENV="$TMP/probe.sh" PROBE_LOG="$PROBE_LOG" run_cc set research_root=/tmp/probe >/dev/null 2>&1
assert_eq "crew-configure ran under the suite's own bash" "$BASH_VERSION" "$(sort -u "$PROBE_LOG")"

# --- case: claude_md_skip (comma split, trim, drop blanks, one name allowed) -
CFG="$TMP/skip.json"
run_cc set-list claude_md_skip crew-gates >/dev/null 2>&1
assert_eq "claude_md_skip: one name" '["crew-gates"]' "$(jq -c .claude_md_skip "$CFG" 2>/dev/null)"
run_cc set-list claude_md_skip ' a , ,b ' >/dev/null 2>&1
assert_eq "claude_md_skip: trimmed, blanks dropped" '["a","b"]' "$(jq -c .claude_md_skip "$CFG" 2>/dev/null)"
OUT="$(run_cc set-list claude_md_skip ' , ' 2>&1)"
rc=$?
assert_eq "claude_md_skip: all-blank exit code" "2" "$rc"
if echo "$OUT" | grep -q "unset claude_md_skip"; then
  pass "claude_md_skip: all-blank refusal points to unset"
else
  fail "claude_md_skip: all-blank refusal wrong (got: $OUT)"
fi
assert_eq "claude_md_skip: all-blank left the key unchanged" '["a","b"]' "$(jq -c .claude_md_skip "$CFG" 2>/dev/null)"
if run_cc show 2>&1 | grep -q '"claude_md_skip"'; then
  pass "claude_md_skip: show lists it"
else
  fail "claude_md_skip: show does not list it"
fi
OUT="$(run_cc set claude_md_skip=x 2>&1)"
rc=$?
assert_eq "claude_md_skip: set exit code" "2" "$rc"
if echo "$OUT" | grep -q "use: .*set-list"; then
  pass "claude_md_skip: set points to set-list"
else
  fail "claude_md_skip: set message wrong (got: $OUT)"
fi
run_cc unset claude_md_skip >/dev/null 2>&1
assert_eq "claude_md_skip: unset removes it" "false" "$(jq 'has("claude_md_skip")' "$CFG" 2>/dev/null)"

if [ "$FAILED" -ne 0 ]; then
  echo "One or more tests FAILED"
  exit 1
fi
echo "All tests PASSED"
exit 0
