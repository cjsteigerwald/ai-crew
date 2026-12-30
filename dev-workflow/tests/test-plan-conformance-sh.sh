#!/usr/bin/env bash
# Tests for dev-workflow/scripts/plan-conformance.sh: each of the five report
# kinds (OUT_OF_PLAN, UNTAGGED, EMPTY_SLICE, CROSS_SLICE, UNTOUCHED), the
# exemption of the three docs/specs/<docKey>- copies, adjacent tests via `Tests paths:`, amendments
# (an added path and a commit-to-slice mapping), usage errors (exit 2), the
# opt-in --require-ac-ref / --legacy-through rule (AC-36, adopted fixture),
# R7 unit sections and the short packet's `## Files` as S1 (AC-17, AC-18).
#
# Every case builds a throwaway git repo under a temp dir.
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../scripts/plan-conformance.sh"

PASS=0
FAIL=0
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

ok()  { PASS=$((PASS + 1)); echo "ok: $1"; }
bad() { FAIL=$((FAIL + 1)); echo "FAIL: $1" >&2; }

export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com
export GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

# new_case <name> — fresh repo at $TMP/<name>/repo with one base commit, and
# the plan dir $TMP/<name>/demo-key (docKey = demo-key). Sets REPO, PLAN_DIR,
# BASE.
new_case() {
  REPO="$TMP/$1/repo"
  PLAN_DIR="$TMP/$1/demo-key"
  mkdir -p "$REPO" "$PLAN_DIR"
  git -C "$REPO" init -q -b main
  echo base > "$REPO/README"
  git -C "$REPO" add -A
  git -C "$REPO" commit -q -m "base"
  BASE="$(git -C "$REPO" rev-parse HEAD)"
}

# commit_files <slice-or-empty> <subject> <path>... — write each path and commit
# with a `Slice:` trailer (none when the first argument is empty).
commit_files() {
  slice="$1"; subject="$2"; shift 2
  for p in "$@"; do
    mkdir -p "$REPO/$(dirname "$p")"
    echo "$subject $RANDOM" >> "$REPO/$p"
    git -C "$REPO" add -- "$p"
  done
  if [ -n "$slice" ]; then
    git -C "$REPO" commit -q -m "$subject" -m "Slice: $slice"
  else
    git -C "$REPO" commit -q -m "$subject"
  fi
}

# write_plan — the standard two-slice plan.
write_plan() {
  cat > "$PLAN_DIR/plan.md" <<'EOF'
# demo-key plan

Tier: Full (new script). Endpoint: one draft PR.

## S1: add the tool
- AC: AC-1
- Files: `src/a.sh`, `src/lib.sh` (new)
- Tests paths: `tests/test-a*.sh`, `tests/fixtures/a/`
- Suggested playbook: feature

### Verification
- Tests: tests/test-a.sh: proves the tool runs

## S2: document it
- AC: AC-2
- Files: docs/guide.md
- Tests paths: none

### Verification
- Tests: none: docs only

## Coverage check
- Files: `not/a/slice.md`
EOF
}

# standard_commits — commits that satisfy write_plan exactly.
standard_commits() {
  commit_files S1 "add a" src/a.sh src/lib.sh tests/test-a.sh tests/fixtures/a/in.txt
  commit_files S2 "doc" docs/guide.md
  commit_files docs "copy plan" docs/specs/demo-key-plan.md
}

# run <amendments|-> — runs the script; sets OUT and RC.
run() {
  HEAD_SHA="$(git -C "$REPO" rev-parse HEAD)"
  OUT="$(bash "$SCRIPT" "$PLAN_DIR/plan.md" "$1" "$REPO" "$BASE" HEAD 2>&1)"
  RC=$?
}

expect_rc() { if [ "$RC" -eq "$2" ]; then ok "$1: exit $2"; else bad "$1: exit $RC, want $2. Output:
$OUT"; fi; }
expect_line() { if printf '%s\n' "$OUT" | grep -qE -- "$2"; then ok "$1: has /$2/"; else bad "$1: missing /$2/. Output:
$OUT"; fi; }
expect_no_line() { if printf '%s\n' "$OUT" | grep -qE -- "$2"; then bad "$1: unexpected /$2/. Output:
$OUT"; else ok "$1: no /$2/"; fi; }

if [ ! -f "$SCRIPT" ]; then
  bad "script missing: $SCRIPT"
  echo "== test-plan-conformance-sh: $PASS passed, $FAIL failed =="
  exit 1
fi

# --- clean pass: planned files, adjacent tests (glob + dir), docs exemption --
new_case pass; write_plan; standard_commits; run -
expect_rc pass 0
expect_line pass "^plan-conformance: PASS 0 deviations @$HEAD_SHA\$"
expect_no_line pass '^(FAIL|WARN) '
if [ "$(printf '%s\n' "$OUT" | wc -l | tr -d ' ')" = 1 ]; then ok "pass: one line"; else bad "pass: more than one line:
$OUT"; fi

# --- OUT_OF_PLAN ----------------------------------------------------------
new_case oop; write_plan; standard_commits
commit_files S1 "extra" src/extra.sh tests/other.sh not/a/slice.md
run -
expect_rc oop 1
expect_line oop "^plan-conformance: FAIL 3 deviations @$HEAD_SHA\$"
expect_line oop '^FAIL OUT_OF_PLAN src/extra\.sh '
expect_line oop '^FAIL OUT_OF_PLAN tests/other\.sh '
expect_line oop '^FAIL OUT_OF_PLAN not/a/slice\.md '

# --- docs exemption is scoped to this docKey --------------------------------
new_case docs; write_plan; standard_commits
commit_files docs "amendments copy" docs/specs/demo-key-amendments.md
commit_files docs "other key" docs/specs/other-key-plan.md
run -
expect_rc docs 1
expect_line docs '^FAIL OUT_OF_PLAN docs/specs/other-key-plan\.md '
expect_no_line docs 'demo-key-amendments'

# --- UNTAGGED: no trailer, and a trailer naming no plan slice ---------------
new_case untagged; write_plan; standard_commits
commit_files "" "no trailer" src/a.sh
NOTRAILER="$(git -C "$REPO" rev-parse --short HEAD)"
commit_files S9 "bad slice" src/lib.sh
BADSLICE="$(git -C "$REPO" rev-parse --short HEAD)"
run -
expect_rc untagged 1
expect_line untagged "^FAIL UNTAGGED $NOTRAILER"
expect_line untagged "^FAIL UNTAGGED $BADSLICE.*S9"
expect_line untagged '^plan-conformance: FAIL 2 deviations'

# --- EMPTY_SLICE ------------------------------------------------------------
new_case empty; write_plan
commit_files S1 "add a" src/a.sh src/lib.sh
run -
expect_rc empty 1
expect_line empty '^FAIL EMPTY_SLICE S2'
expect_line empty '^WARN UNTOUCHED S2 docs/guide\.md'

# --- CROSS_SLICE (warn only) ------------------------------------------------
new_case cross; write_plan; standard_commits
commit_files S1 "touch doc from S1" docs/guide.md
CROSS="$(git -C "$REPO" rev-parse --short HEAD)"
run -
expect_rc cross 0
expect_line cross "^WARN CROSS_SLICE $CROSS S1 docs/guide\.md .*S2"
expect_line cross '^plan-conformance: PASS 0 deviations'

# --- UNTOUCHED (warn only) --------------------------------------------------
new_case untouched; write_plan
commit_files S1 "add a only" src/a.sh
commit_files S2 "doc" docs/guide.md
run -
expect_rc untouched 0
expect_line untouched '^WARN UNTOUCHED S1 src/lib\.sh'

# --- amendments: an added path, and a commit mapped to a slice ----------------
new_case amend; write_plan; standard_commits
commit_files S1 "extra" src/extra.sh
commit_files "" "untagged fixup" src/a.sh
FIXUP="$(git -C "$REPO" rev-parse --short HEAD)"
cat > "$PLAN_DIR/amendments.md" <<EOF
# Amendments: demo

A-1: S1 +src/extra.sh: the helper needs it (owner, 2026-12-03)
A-2: S1 +retry on timeout: behaviour only, no path (owner, 2026-12-03)
A-3: commit $FIXUP Slice: S1: untagged fixup belongs to S1 (owner, 2026-12-03)
EOF
run "$PLAN_DIR/amendments.md"
expect_rc amend 0
expect_line amend '^plan-conformance: PASS 0 deviations'
# the same diff without the amendments fails
run -
expect_rc amend-without 1

# an amendment for one slice does not cover a commit from the other slice
new_case amend-x; write_plan; standard_commits
commit_files S2 "extra from S2" src/extra.sh
printf 'A-1: S1 +src/extra.sh: why (owner, 2026-12-03)\n' > "$PLAN_DIR/amendments.md"
run "$PLAN_DIR/amendments.md"
expect_rc amend-x 0
expect_line amend-x '^WARN CROSS_SLICE .* S2 src/extra\.sh .*S1'

# --- several Slice: trailers --------------------------------------------------
new_case multi; write_plan; standard_commits
printf 'x\n' >> "$REPO/src/a.sh"; git -C "$REPO" add -A
git -C "$REPO" commit -q -m "two" -m "Slice: S1
Slice: S2"
run -
expect_rc multi 1
expect_line multi '^FAIL UNTAGGED .*several Slice: trailers'

# --- Slice: docs touching a planned file warns ---------------------------------
new_case docs-cross; write_plan; standard_commits
commit_files docs "docs edits code" src/a.sh
run -
expect_rc docs-cross 0
expect_line docs-cross '^WARN CROSS_SLICE .* docs src/a\.sh .*S1'

# --- a path with a comma inside backticks ----------------------------------------
new_case comma; write_plan
# shellcheck disable=SC2016 # the backticks are literal Markdown
sed -i.bak 's#^- Files: docs/guide.md#- Files: docs/guide.md, `fixtures/in,out.json`#' "$PLAN_DIR/plan.md"
standard_commits
commit_files S2 "comma file" "fixtures/in,out.json"
run -
expect_rc comma 0
expect_no_line comma 'OUT_OF_PLAN'

# --- a merge that brings in an unplanned file -----------------------------------
new_case merge; write_plan; standard_commits
git -C "$REPO" checkout -q -b side "$BASE"
echo side > "$REPO/side.txt"; git -C "$REPO" add -A; git -C "$REPO" commit -q -m side
git -C "$REPO" checkout -q main
git -C "$REPO" merge -q --no-ff --no-commit side >/dev/null 2>&1
echo evil > "$REPO/evil.sh"; git -C "$REPO" add -A
git -C "$REPO" commit -q -m "merge side"
# base = the merge base with side, as a caller passing `git merge-base` would
BASE="$(git -C "$REPO" rev-parse side)"
run -
expect_rc merge 1
expect_line merge '^FAIL OUT_OF_PLAN evil\.sh .*merge'
expect_no_line merge 'side\.txt'
expect_no_line merge 'UNTAGGED'

# --- a submodule pointer added only by a merge, with diff.ignoreSubmodules=all ---
new_case submod; write_plan; standard_commits
git -C "$REPO" config diff.ignoreSubmodules all
git -C "$REPO" checkout -q -b side2 "$BASE"
echo s > "$REPO/s.txt"; git -C "$REPO" add -A; git -C "$REPO" commit -q -m s2
git -C "$REPO" checkout -q main
git -C "$REPO" merge -q --no-ff --no-commit side2 >/dev/null 2>&1
git -C "$REPO" update-index --add --cacheinfo "160000,$BASE,vendor/sub"
git -C "$REPO" commit -q -m "merge side2"
BASE="$(git -C "$REPO" rev-parse side2)"
run -
expect_rc submod 1
expect_line submod '^FAIL OUT_OF_PLAN vendor/sub .*merge'

# --- a rename reports the unplanned old path too -----------------------------------
new_case rename; write_plan; standard_commits
git -C "$REPO" mv README src/a.sh.md
git -C "$REPO" commit -q -m "rename" -m "Slice: S1"
run -
expect_rc rename 1
expect_line rename '^FAIL OUT_OF_PLAN README '
expect_line rename '^FAIL OUT_OF_PLAN src/a\.sh\.md '

# --- git-quoted file names and literal [ ] in a planned path --------------------
new_case quoted; write_plan
# shellcheck disable=SC2016
sed -i.bak 's#^- Files: docs/guide.md#- Files: docs/guide.md, `app/[id]/page.tsx`#' "$PLAN_DIR/plan.md"
standard_commits
commit_files S1 "quoted" 'tests/fixtures/a/q"b\c.json'
commit_files S2 "bracket" 'app/[id]/page.tsx'
run -
expect_rc quoted 0
expect_no_line quoted 'OUT_OF_PLAN|UNTOUCHED'
# [ ] are literal: a planned app/[id]/page.tsx does not cover app/i/page.tsx
commit_files S2 "not the bracket path" app/i/page.tsx
run -
expect_rc quoted-glob 1
expect_line quoted-glob '^FAIL OUT_OF_PLAN app/i/page\.tsx '

# a backslash in a planned path is literal too, and cannot re-arm [ ]
new_case backslash; write_plan
# shellcheck disable=SC2016 # the backticks are literal Markdown
sed -i.bak 's#^- Files: docs/guide.md#- Files: docs/guide.md, `lit/a\\b`, `app/\\[id]/page.tsx`#' "$PLAN_DIR/plan.md"
standard_commits
commit_files S2 "literal" 'lit/a\b' 'app/\[id]/page.tsx'
run -
expect_rc backslash-literal 0
commit_files S2 "lookalikes" lit/ab 'app/\i/page.tsx'
run -
expect_rc backslash-lookalike 1
expect_line backslash-lookalike '^FAIL OUT_OF_PLAN lit/ab '
expect_line backslash-lookalike '^FAIL OUT_OF_PLAN app/.i/page\.tsx '

# --- only the three exact doc copies are exempt, not the docs/specs/<docKey>- prefix
new_case docprefix; write_plan; standard_commits
commit_files docs "copies" docs/specs/demo-key-requirements.md docs/specs/demo-key-amendments.md docs/specs/demo-key-tools/run.sh docs/specs/demo-key-notes.md
run -
expect_rc docprefix 1
expect_line docprefix '^plan-conformance: FAIL 2 deviations '
expect_line docprefix '^FAIL OUT_OF_PLAN docs/specs/demo-key-tools/run\.sh '
expect_line docprefix '^FAIL OUT_OF_PLAN docs/specs/demo-key-notes\.md '
expect_no_line docprefix 'OUT_OF_PLAN docs/specs/demo-key-(requirements|amendments)\.md'

# --- renaming an unplanned file onto a doc-copy name still reports the source ---
new_case renamedoc; write_plan; standard_commits
mkdir -p "$REPO/docs/specs"; git -C "$REPO" mv README docs/specs/demo-key-amendments.md
git -C "$REPO" commit -q -m "move" -m "Slice: docs"
run -
expect_rc renamedoc 1
expect_line renamedoc '^FAIL OUT_OF_PLAN README '
expect_no_line renamedoc 'OUT_OF_PLAN docs/specs/demo-key-amendments\.md'

# --- a deviation reverted by a later commit warns and passes --------------------
# added then removed, and an existing unplanned file edited then restored
new_case reverted; write_plan; standard_commits
commit_files S1 "add tmp" tmp.sh README
add_sha="$(git -C "$REPO" rev-parse --short HEAD)"
git -C "$REPO" rm -q tmp.sh; echo base > "$REPO/README"; git -C "$REPO" add README
git -C "$REPO" commit -q -m "revert tmp" -m "Slice: S1"
run -
expect_rc reverted 0
expect_line reverted "^plan-conformance: PASS 0 deviations @$HEAD_SHA\$"
expect_line reverted "^WARN REVERTED tmp\.sh \(commit $add_sha\)\$"
expect_line reverted "^WARN REVERTED README \(commit $add_sha\)\$"
expect_no_line reverted '^FAIL '

# --- a deviation only partly reverted still fails --------------------------------
new_case unreverted; write_plan; standard_commits
commit_files S1 "add tmp" tmp.sh README
git -C "$REPO" rm -q tmp.sh; git -C "$REPO" commit -q -m "rm tmp only" -m "Slice: S1"
run -
expect_rc unreverted 1
expect_line unreverted '^plan-conformance: FAIL 1 deviations '
expect_line unreverted '^FAIL OUT_OF_PLAN README \(commit [0-9a-f]+, Slice: S1\)$'
expect_line unreverted '^WARN REVERTED tmp\.sh '

# --- a wrapped trailer value is not a valid slice -------------------------------
new_case wrap; write_plan; standard_commits
printf 'x\n' >> "$REPO/src/a.sh"; git -C "$REPO" add -A
git -C "$REPO" commit -q -m "wrapped" -m "Slice: S1
 continued"
run -
expect_rc wrap 1
expect_line wrap '^FAIL UNTAGGED [0-9a-f]+: Slice: S1 continued is not a plan slice'
expect_no_line wrap 'fatal|UNTAGGED :'

# a continuation must not glue onto the id: `S1` + ` 0` is not S10
new_case wrap10; write_plan
# shellcheck disable=SC2016 # literal Markdown backticks
printf '\n## S10: ten\n- Files: `src/ten.sh`\n' >> "$PLAN_DIR/plan.md"
standard_commits
printf 'x\n' >> "$REPO/src/ten.sh"; git -C "$REPO" add -A
git -C "$REPO" commit -q -m "wrapped ten" -m "Slice: S1
 0"
run -
expect_rc wrap10 1
expect_line wrap10 '^FAIL UNTAGGED [0-9a-f]+: Slice: S1 0 is not a plan slice'
expect_line wrap10 '^FAIL EMPTY_SLICE S10'

# an embedded carriage return must not glue either: `S1<CR>0` is not S10
new_case cr10; write_plan
# shellcheck disable=SC2016 # literal Markdown backticks
printf '\n## S10: ten\n- Files: `src/ten.sh`\n' >> "$PLAN_DIR/plan.md"
standard_commits
printf 'x\n' >> "$REPO/src/ten.sh"; git -C "$REPO" add -A
printf 'cr ten\n\nSlice: S1\r0\n' > "$TMP/cr-msg"
git -C "$REPO" commit -q --cleanup=verbatim -F "$TMP/cr-msg"
run -
expect_rc cr10 1
expect_line cr10 '^FAIL UNTAGGED [0-9a-f]+: Slice: S1 0 is not a plan slice'
expect_line cr10 '^FAIL EMPTY_SLICE S10'

# --- usage errors: exit 2 ---------------------------------------------------
new_case amend-bad; write_plan; standard_commits
FULL="$(git -C "$REPO" rev-parse HEAD)"
for bad_line in \
  "A-1: S9 +src/x.sh: unknown slice (owner, 2026-12-03)" \
  "A-1: commit zzzzzzz Slice: S1: not a sha (owner, 2026-12-03)" \
  "A-1: commit ${FULL%"${FULL#????}"} Slice: S1: prefix too short (owner, 2026-12-03)" \
  "A-1: commit 0000000 Slice: S1: no such commit (owner, 2026-12-03)" \
  "A-1: commit $FULL Slice: S9: unknown slice (owner, 2026-12-03)" \
  "A-1:S1 +x" ; do
  printf '%s\n' "$bad_line" > "$PLAN_DIR/amendments.md"
  run "$PLAN_DIR/amendments.md"
  expect_rc "amend-bad [$bad_line]" 2
done
printf 'A-1: commit %s Slice: S1: a (owner, d)\nA-2: commit %s Slice: S2: b (owner, d)\n' "$FULL" "$FULL" > "$PLAN_DIR/amendments.md"
run "$PLAN_DIR/amendments.md"
expect_rc "amend-bad conflicting" 2
# a ref named like a sha prefix must not stand in for the commit
git -C "$REPO" tag deadbee "$BASE"
printf 'A-1: commit deadbee Slice: S1: ref, not a sha (owner, d)\n' > "$PLAN_DIR/amendments.md"
run "$PLAN_DIR/amendments.md"
expect_rc "amend-bad ref-name" 2

new_case notanc; write_plan; standard_commits
git -C "$REPO" checkout -q -b other "$BASE"
echo o > "$REPO/o.txt"; git -C "$REPO" add -A; git -C "$REPO" commit -q -m o
OTHER="$(git -C "$REPO" rev-parse HEAD)"
git -C "$REPO" checkout -q main
OUT="$(bash "$SCRIPT" "$PLAN_DIR/plan.md" - "$REPO" "$OTHER" main 2>&1)"; RC=$?
expect_rc "usage base-not-ancestor" 2

new_case usage; write_plan; standard_commits
OUT="$(bash "$SCRIPT" 2>&1)"; RC=$?
expect_rc "usage no-args" 2
expect_line "usage no-args" '^usage: '
OUT="$(bash "$SCRIPT" "$PLAN_DIR/nope.md" - "$REPO" "$BASE" HEAD 2>&1)"; RC=$?
expect_rc "usage missing-plan" 2
OUT="$(bash "$SCRIPT" "$PLAN_DIR/plan.md" "$PLAN_DIR/nope.md" "$REPO" "$BASE" HEAD 2>&1)"; RC=$?
expect_rc "usage missing-amendments" 2
OUT="$(bash "$SCRIPT" "$PLAN_DIR/plan.md" - "$TMP" "$BASE" HEAD 2>&1)"; RC=$?
expect_rc "usage not-a-repo" 2
OUT="$(bash "$SCRIPT" "$PLAN_DIR/plan.md" - "$REPO" no-such-rev HEAD 2>&1)"; RC=$?
expect_rc "usage bad-base" 2
printf '# Plan\n\nno slices here\n' > "$PLAN_DIR/plan.md"
OUT="$(bash "$SCRIPT" "$PLAN_DIR/plan.md" - "$REPO" "$BASE" HEAD 2>&1)"; RC=$?
expect_rc "usage no-slices" 2

# --- --require-ac-ref / --legacy-through (AC-36) ------------------------------
# runf <flags...> — runs with leading flags and $PLAN_DIR/amendments.md.
runf() {
  HEAD_SHA="$(git -C "$REPO" rev-parse HEAD)"
  OUT="$(bash "$SCRIPT" "$@" "$PLAN_DIR/plan.md" "$PLAN_DIR/amendments.md" "$REPO" "$BASE" HEAD 2>&1)"
  RC=$?
}
new_case acref; write_plan; standard_commits
commit_files S1 "extra" src/extra.sh
printf 'A-1: S1 +src/extra.sh: why (owner, 2026-12-03)\n' > "$PLAN_DIR/amendments.md"
runf
expect_rc "acref no-flag old-form" 0
runf --require-ac-ref
expect_rc "acref flag old-form" 2
expect_line "acref flag old-form" 'A-1 names no AC-<n>'
printf 'A-1: S1 +src/extra.sh: AC-2 needs it: why (owner, 2026-12-03)\n' > "$PLAN_DIR/amendments.md"
runf --require-ac-ref
expect_rc "acref flag with AC" 0
# an id inside a path names no AC
printf 'A-1: S1 +src/extra.sh: see tests/AC-2.sh (owner, 2026-12-03)\n' > "$PLAN_DIR/amendments.md"
runf --require-ac-ref
expect_rc "acref path is not an AC" 2
# --legacy-through needs the flag; bad values are usage errors
runf --legacy-through A-3
expect_rc "acref legacy without flag" 2
runf --require-ac-ref --legacy-through B-3
expect_rc "acref bad legacy" 2

# adopted fixture: A-1..A-3 old form pass under --legacy-through A-3; a new A-4
# without AC-<n> is rejected, with AC-<n> accepted.
new_case adopted; write_plan; standard_commits
commit_files S1 "extras" src/e1.sh src/e2.sh src/e3.sh src/e4.sh
cat > "$PLAN_DIR/amendments.md" <<'EOF'
A-1: S1 +src/e1.sh: why (owner, 2026-12-03)
A-2: S1 +src/e2.sh: why (owner, 2026-12-03)
A-3: S1 +src/e3.sh: why (owner, 2026-12-03)
EOF
cp "$PLAN_DIR/amendments.md" "$TMP/adopted-base.md"
printf 'A-4: S1 +src/e4.sh: AC-1 needs it (owner, 2026-12-04)\n' >> "$PLAN_DIR/amendments.md"
runf --require-ac-ref --legacy-through A-3
expect_rc "adopted legacy A-1..A-3 + new A-4 with AC" 0
cp "$TMP/adopted-base.md" "$PLAN_DIR/amendments.md"
printf 'A-4: S1 +src/e4.sh: why (owner, 2026-12-04)\n' >> "$PLAN_DIR/amendments.md"
runf --require-ac-ref --legacy-through A-3
expect_rc "adopted new A-4 without AC" 2
expect_line "adopted new A-4 without AC" 'A-4 names no AC-<n>'
runf --require-ac-ref --legacy-through none
expect_rc "adopted legacy none" 2
expect_line "adopted legacy none" 'A-1 names no AC-<n>'

# --- R7 unit sections (AC-18) ---------------------------------------------------
new_case r7
cat > "$PLAN_DIR/plan.md" <<'EOF'
# demo-key plan (R7)

## U1. Add the tool
- [ ] Depends on: none.
- [x] Files: `src/a.sh`, `src/lib.sh` (new)
- [ ] Tests paths: `tests/test-a*.sh`, `tests/fixtures/a/`
- [ ] Unit: tests/test-a.sh
- AC map: AC-1

## U2: Document it
- [ ] Files: docs/guide.md
- AC map: AC-2
EOF
commit_files U1 "add a" src/a.sh src/lib.sh tests/test-a.sh tests/fixtures/a/in.txt
commit_files U2 "doc" docs/guide.md
run -
expect_rc "r7 units" 0
commit_files S1 "wrong id" src/a.sh
run -
expect_rc "r7 S1 is not a unit" 1
expect_line "r7 S1 is not a unit" '^FAIL UNTAGGED .*Slice: S1 is not a plan slice'
git -C "$REPO" reset -q --hard HEAD~1
commit_files U1 "extra" src/x.sh
printf 'A-1: U2 +src/x.sh: AC-2 needs it (owner, 2026-12-03)\n' > "$PLAN_DIR/amendments.md"
runf --require-ac-ref
expect_rc "r7 unit amendment" 0
expect_line "r7 unit amendment" '^WARN CROSS_SLICE .* U1 src/x\.sh .*U2'

# --- short packet: ## Files is S1 (AC-17, AC-62) ----------------------------------
new_case packet
cat > "$PLAN_DIR/plan.md" <<'EOF'
# demo-key approval packet

## Acceptance criteria
| AC | Predicate |
|---|---|
| AC-1 | the tool runs |

## Files
- `src/a.sh`
- [ ] tests/test-a.sh (new)
EOF
commit_files S1 "add a" src/a.sh tests/test-a.sh
run -
expect_rc "packet files as S1" 0
commit_files S1 "stray" src/b.sh
run -
expect_rc "packet out of plan" 1
expect_line "packet out of plan" '^FAIL OUT_OF_PLAN src/b\.sh '

echo "== test-plan-conformance-sh: $PASS passed, $FAIL failed =="
[ "$FAIL" -eq 0 ]
