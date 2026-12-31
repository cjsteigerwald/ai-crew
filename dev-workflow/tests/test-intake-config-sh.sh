#!/usr/bin/env bash
# Tests for dev-workflow/scripts/intake-config.sh: resolve (paths and seats,
# AC-57), slug (AC-52, titles read from files, AC-81), safe-dir (AC-61) and
# delete-tool.
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../scripts/intake-config.sh"

PASS=0
FAIL=0
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

ok()  { PASS=$((PASS + 1)); echo "ok: $1"; }
bad() { FAIL=$((FAIL + 1)); echo "FAIL: $1" >&2; }

run() { OUT="$(bash "$SCRIPT" "$@" 2>&1)"; RC=$?; }
expect_rc() { if [ "$RC" -eq "$2" ]; then ok "$1: exit $2"; else bad "$1: exit $RC, want $2. Output:
$OUT"; fi; }
expect_line() { if printf '%s\n' "$OUT" | grep -qE -- "$2"; then ok "$1: has /$2/"; else bad "$1: missing /$2/. Output:
$OUT"; fi; }

# --- resolve ------------------------------------------------------------------
CFG="$TMP/config.json"
export CREW_CONFIG_FILE="$CFG"
HOME_SAVE="$HOME"
mkdir -p "$TMP/ws" "$TMP/home" "$TMP/handoffs" "$TMP/wt"
cfg() { # cfg <extra json fields>
  printf '{"workspace_root":"%s/ws/","coordinator_home":"%s/home","handoffs_dir":"%s/handoffs","t3_worktrees_dir":"%s/wt"%s}\n' \
    "$TMP" "$TMP" "$TMP" "$TMP" "${1:-}" > "$CFG"
}
cfg
run resolve
expect_rc "resolve" 0
expect_line "resolve workspace_root trailing / removed" "^\| workspace_root \| $TMP/ws \|\$"
expect_line "resolve handoffs_dir" "^\| handoffs_dir \| $TMP/handoffs \|\$"
expect_line "resolve skill path" '^\| pstack-intake path \| /.*/skills/pstack-intake/SKILL\.md \|$'
expect_line "resolve seats unset" '^\| interrogate seats \| sheet \|$'

# '' is not here: crew_config_get returns the default for an empty value (lib/crew-config.sh:175).
for v in ' /x' '/x ' '/' '//' '~/' '/.' '/tmp/..' '~/.' 'rel/path'; do
  printf '{"handoffs_dir":"%s"}\n' "$v" > "$CFG"
  run resolve
  expect_rc "resolve invalid handoffs_dir '$v'" 1
  expect_line "resolve invalid names key '$v'" '^intake-config: INVALID handoffs_dir'
done

cfg ',"intake_interrogate_seats":["claudeAgent/a","codex/b"]'
run resolve
expect_rc "seats two" 0
expect_line "seats row a" '^\| interrogate seat \| claudeAgent/a \|$'
expect_line "seats row b" '^\| interrogate seat \| codex/b \|$'
for seats in '"x"' '[]' '["a"]' '["a",1]' '["a","  "]' '["a","b\nc"]' '["a"," a "]'; do
  cfg ",\"intake_interrogate_seats\":$seats"
  run resolve
  expect_rc "seats invalid $seats" 1
  expect_line "seats invalid names key $seats" '^intake-config: INVALID intake_interrogate_seats'
done
cfg

# --- slug (AC-52): titles only by file ----------------------------------------
# slug_case <title> <want>
slug_case() {
  printf '%s\n' "$1" > "$TMP/title.md"
  run slug --title-file "$TMP/title.md"
  if [ "$RC" -eq 0 ] && [ "$OUT" = "$2" ]; then ok "slug '$1' -> $2"
  else bad "slug '$1': want $2, got rc $RC: $OUT"; fi
  if git check-ref-format --branch "$OUT/main" >/dev/null 2>&1; then ok "slug '$1' check-ref-format"
  else bad "slug '$1': $OUT/main fails check-ref-format"; fi
}
slug_case 'Foo Bar' foo-bar
slug_case 'Foo Bar (2)' foo-bar
slug_case 'Fix (2) parser' fix-2-parser
slug_case 'a..b.lock' a.b
slug_case 'Report (continued)' report
slug_case 'Fix gh merge auth' fix-github-mrg-auth
slug_case 'enable automerge for graphql' enable-automrg-for-gql
slug_case 'fix_gh' fix_gh
slug_case 'GraphQL migration (2)' gql-migration
slug_case 'gh merge queue (1)' github-mrg-queue
slug_case '!!!' item
slug_case '.hidden.' hidden
printf 'Fix parser (2)\n' > "$TMP/title.md"
run slug --title-file "$TMP/title.md" --piece api
expect_rc "slug piece" 0
expect_line "slug piece slug" '^fix-parser$'
expect_line "slug piece title" '^title: Fix parser api$'
run slug 'Foo Bar'
expect_rc "slug raw title refused" 2
run slug --title-file "$TMP/nope.md"
expect_rc "slug missing file" 2

# --- safe-dir (AC-61) -----------------------------------------------------------
R="$TMP/root"; mkdir -p "$R" "$TMP/outside"
for n in 'a/b' '..' '' '.hidden' 'trail.' 'x.lock' 'pstack-intake' 'active-coordinators.md' 'owner.lock' 'owner.lock.mutex' 'a..b' 'sp ace'; do
  run safe-dir "$R" "$n" --new
  expect_rc "safe-dir refuses '$n'" 1
  expect_line "safe-dir UNSAFE '$n'" '^intake-config: UNSAFE '
done
run safe-dir "$R" fix-gh-auth --new
expect_rc "safe-dir --new refuses a gh word" 1
printf 'fix-mrg-%s\n' 'merge' > "$TMP/n"; N="$(cat "$TMP/n")"
run safe-dir "$R" "$N" --new
expect_rc "safe-dir --new refuses merge" 1
run safe-dir "$R" main --new --piece
expect_rc "safe-dir main --piece refused" 1
run safe-dir "$R" main --new
expect_rc "safe-dir main without --piece" 0
expect_line "safe-dir main path" "/root/main\$"
[ -d "$R/main" ] && ok "safe-dir --new created the dir" || bad "safe-dir --new made no dir"
run safe-dir "$R" item --new
expect_line "safe-dir new item" "/root/item\$"
run safe-dir "$R" item --new
expect_rc "safe-dir collision" 0
expect_line "safe-dir collision -2" "/root/item-2\$"
run safe-dir "$R" item --new
expect_line "safe-dir collision -3" "/root/item-3\$"
# --existing: a run dir, a non-run dir, a symlink out
printf '# run\n' > "$R/item/run-state.md"
run safe-dir "$R" item --existing
expect_rc "safe-dir --existing run dir" 0
run safe-dir "$R" item-2 --existing
expect_rc "safe-dir --existing non-run dir" 1
printf '# req\n' > "$TMP/outside/requirements.md"
ln -s "$TMP/outside" "$R/link-out"
run safe-dir "$R" link-out --existing
expect_rc "safe-dir symlink out refused" 1
expect_line "safe-dir symlink reason" 'symlink'
# An adopted docKey may hold `gh` and upper case under --existing (AC-61 refuses
# a gh word only for --new). Made with mkdir, not safe-dir --new, which would
# refuse the gh word this case models.
mkdir "$R/PROJ-12-fix-gh-auth"; printf '# req\n' > "$R/PROJ-12-fix-gh-auth/requirements.md"
run safe-dir "$R" PROJ-12-fix-gh-auth --existing
expect_rc "safe-dir --existing adopted gh docKey" 0
run safe-dir "$R" item --bogus
expect_rc "safe-dir bad mode" 2

# --- delete-tool --------------------------------------------------------------------
H="$TMP/fakehome"
for v in 0.2.9 0.2.33 0.10.1; do
  mkdir -p "$H/.claude-x/plugins/cache/m/dev-workflow/$v/bin"
  printf '#!/bin/sh\n' > "$H/.claude-x/plugins/cache/m/dev-workflow/$v/bin/t3-delete-thread"
  chmod +x "$H/.claude-x/plugins/cache/m/dev-workflow/$v/bin/t3-delete-thread"
done
OUT="$(HOME="$H" bash "$SCRIPT" delete-tool 2>&1)"; RC=$?
expect_rc "delete-tool" 0
expect_line "delete-tool newest version" '/dev-workflow/0\.10\.1/bin/t3-delete-thread$'
OUT="$(HOME="$TMP/empty" bash "$SCRIPT" delete-tool 2>&1)"; RC=$?
expect_rc "delete-tool none" 1
HOME="$HOME_SAVE"

run bogus
expect_rc "unknown subcommand" 2

# --- invoked by path ------------------------------------------------------------
# Skills run it as a command, not through bash, so it must stay executable.
[ -x "$SCRIPT" ] && ok "intake-config.sh is executable" || bad "intake-config.sh is not executable (chmod +x)"
OUT="$("$SCRIPT" resolve 2>&1)"; RC=$?
expect_rc "resolve invoked by path" 0
expect_line "resolve by path prints handoffs_dir" "^\| handoffs_dir \| $TMP/handoffs \|\$"

echo "== test-intake-config-sh: $PASS passed, $FAIL failed =="
[ "$FAIL" -eq 0 ]
