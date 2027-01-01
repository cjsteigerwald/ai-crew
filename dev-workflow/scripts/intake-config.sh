#!/usr/bin/env bash
# intake-config.sh — pstack-intake config, names and paths.
#
# usage: intake-config.sh resolve
#        intake-config.sh slug --title-file <file> [--piece <piece>]
#        intake-config.sh safe-dir <root> <name> --new|--existing [--piece]
#        intake-config.sh delete-tool
#
# resolve     prints the block run-state.md `## Config` holds (AC-57): a
#             `| Key | Value |` table with `workspace_root`, `coordinator_home`,
#             `handoffs_dir`, `t3_worktrees_dir` (crew config through
#             ../lib/crew-config.sh, a leading `~` expanded), `pstack-intake path`
#             (../skills/pstack-intake/SKILL.md, absolute) and the interrogate
#             seats: one `| interrogate seat | <entry> |` row per entry of the
#             crew-config key `intake_interrogate_seats`, or
#             `| interrogate seats | sheet |` when the key is unset.
#             A path value is checked exactly as returned: invalid when empty or
#             with leading or trailing whitespace; then a trailing `/` is
#             removed and the rest is invalid unless it starts with `/` or `~/`,
#             its last component is not `.` or `..`, and it does not resolve to
#             `/` (so `/`, `//`, `~/`, `/.`, `/tmp/..` and `~/.` are invalid).
#             The seats key, when present, must be an array of at least 2
#             strings, none blank or holding a newline, and no two equal after
#             trimming. Never falls back to a default on an invalid value.
# slug        the AC-52 name for an item, coordinator or piece. The title is the
#             first non-empty line of <file>, written with the Write tool, never
#             a command-line argument (AC-81). Steps: strip one trailing ` (N)`
#             or `(continued)`; lowercase; spaces to `-`; every byte outside
#             [a-z0-9._-] to `-`; collapse `-` runs; drop leading/trailing `-`
#             and `.`; `..` to `.`; drop a trailing `.lock` (repeated until
#             stable); then the gate-neutral step: `merge` -> `mrg`, `graphql` ->
#             `gql`, a `gh` bounded by the name's ends, `-` or `.` -> `github`;
#             cut to 80 characters; empty -> `item`. Prints the slug. With
#             --piece, a second line `title: <stripped title> <piece>`, the piece
#             worker's thread title. Exit 1 when the result fails
#             `git check-ref-format --branch <slug>/main`.
# safe-dir    AC-61 path safety for a derived name under <root>: one component
#             matching ^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$, no `..`, no trailing
#             `.` or `.lock`, not reserved (`pstack-intake`,
#             `active-coordinators.md`, `owner.lock*`; with --piece also `main`),
#             `git check-ref-format --branch <name>/x` passes. --new also refuses
#             a name holding `merge`, `graphql` or a `gh` word, then creates
#             <root>/<name> (mkdir, never -p), adding -2, -3, ... when the path
#             exists, and prints its absolute path. --existing requires
#             <root>/<name> to be a directory, not a symlink, directly under
#             realpath(<root>), holding run-state.md or requirements.md, and
#             prints its absolute path. An adopted docKey goes through
#             --existing, so it may hold `gh` and upper case.
# delete-tool prints the newest installed dev-workflow `bin/t3-delete-thread`
#             (highest version under $HOME/.claude*/plugins/cache/*/dev-workflow/).
#
# Exit 0 ok; 1 refused or invalid (`intake-config: INVALID <key>: <value>`,
# `intake-config: UNSAFE <name>: <reason>`, `intake-config: NONE ...`); 2 usage,
# or the library or SKILL.md missing.
#
# Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"

usage() {
  sed -n '3,6p' "$0" | sed 's/^# \{0,1\}//' >&2
  [ $# -gt 0 ] && echo "intake-config: $1" >&2
  exit 2
}

invalid() { echo "intake-config: INVALID $1: $2"; exit 1; }
unsafe() { echo "intake-config: UNSAFE $1: $2"; exit 1; }

# check_path <key> <value> — prints the absolute value, or exits 1.
check_path() {
  local key="$1" v="$2" t
  case "$v" in ''|[[:space:]]*|*[[:space:]]) invalid "$key" "'$v'" ;; esac
  t="$v"
  while [ "${t%/}" != "$t" ]; do t="${t%/}"; done
  # shellcheck disable=SC2088 # a literal ~/ prefix, matched on purpose
  case "$t" in /*|'~/'*) ;; *) invalid "$key" "'$v'" ;; esac
  case "${t##*/}" in .|..) invalid "$key" "'$v'" ;; esac
  # shellcheck disable=SC2088
  case "$t" in '~/'*) t="$HOME/${t#\~/}" ;; esac
  [ -n "$t" ] && [ "$t" != "$HOME" ] || invalid "$key" "'$v'"
  [ "$(cd "$t" 2>/dev/null && pwd -P)" != "/" ] || invalid "$key" "'$v'"
  printf '%s\n' "$t"
}

cmd_resolve() {
  [ $# -eq 0 ] || usage "resolve takes no arguments"
  local lib="$HERE/../lib/crew-config.sh" skill="$HERE/../skills/pstack-intake/SKILL.md"
  [ -f "$lib" ] || usage "library missing: $lib"
  [ -f "$skill" ] || usage "SKILL.md missing: $skill"
  # shellcheck source=/dev/null
  . "$lib"
  local k v out cfg
  out="| Key | Value |
|---|---|"
  for k in workspace_root coordinator_home handoffs_dir t3_worktrees_dir; do
    v="$(crew_config_get "$k")" || usage "crew config read failed for $k"
    v="$(check_path "$k" "$v")" || { printf '%s\n' "$v"; exit 1; }
    out="$out
| $k | $v |"
  done
  out="$out
| pstack-intake path | $(cd "$(dirname "$skill")" && pwd -P)/SKILL.md |"
  cfg="$(crew_config_path)"
  if [ -f "$cfg" ] && [ "$(jq 'has("intake_interrogate_seats")' "$cfg")" = true ]; then
    local key=intake_interrogate_seats shown
    shown="$(jq -c '.intake_interrogate_seats' "$cfg")"
    [ "$(jq -r '.intake_interrogate_seats | type' "$cfg")" = array ] || invalid "$key" "$shown"
    [ "$(jq '.intake_interrogate_seats | length' "$cfg")" -ge 2 ] || invalid "$key" "$shown"
    [ "$(jq '[.intake_interrogate_seats[] | select(type != "string" or test("^\\s*$") or test("\n"))] | length' "$cfg")" = 0 ] \
      || invalid "$key" "$shown"
    local dup
    dup="$(jq -r '[.intake_interrogate_seats[] | gsub("^\\s+|\\s+$"; "")] | group_by(.) | map(select(length > 1) | .[0]) | .[0] // empty' "$cfg")"
    [ -z "$dup" ] || invalid "$key" "duplicate '$dup' in $shown"
    while IFS= read -r v; do out="$out
| interrogate seat | $v |"; done <<EOF
$(jq -r '.intake_interrogate_seats[]' "$cfg")
EOF
  else
    out="$out
| interrogate seats | sheet |"
  fi
  printf '%s\n' "$out"
}

# neutral <name> — the AC-81 gate-neutral step.
neutral() {
  printf '%s' "$1" | sed -E 's/merge/mrg/g; s/graphql/gql/g' \
    | sed -E ':a
s/(^|[-.])gh([-.]|$)/\1github\2/
ta'
}

cmd_slug() {
  local file="" piece=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --title-file) [ $# -ge 2 ] || usage "--title-file needs a file"; file="$2"; shift 2 ;;
      --piece) [ $# -ge 2 ] || usage "--piece needs a name"; piece="$2"; shift 2 ;;
      *) usage "slug: unexpected argument (titles go by --title-file only)" ;;
    esac
  done
  [ -n "$file" ] || usage "slug needs --title-file <file>"
  [ -f "$file" ] && [ -r "$file" ] || usage "title file not readable: $file"
  local title s prev
  title="$(tr -d '\r' < "$file" | awk 'NF { print; exit }' | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//')"
  title="$(printf '%s' "$title" | sed -E 's/ ?\(([0-9]+|continued)\)$//')"
  s="$(printf '%s' "$title" | LC_ALL=C tr 'A-Z ' 'a-z-' | LC_ALL=C sed -E 's/[^a-z0-9._-]/-/g')"
  prev=""
  while [ "$s" != "$prev" ]; do
    prev="$s"
    s="$(printf '%s' "$s" | sed -E 's/-+/-/g; s/^[-.]+//; s/[-.]+$//; s/\.\.+/./g; s/\.lock$//')"
  done
  s="$(neutral "$s")"
  s="$(printf '%s' "$s" | cut -c1-80 | sed -E 's/[-.]+$//')"
  [ -n "$s" ] || s=item
  git check-ref-format --branch "$s/main" >/dev/null 2>&1 || unsafe "$s" "fails git check-ref-format --branch $s/main"
  printf '%s\n' "$s"
  [ -z "$piece" ] || printf 'title: %s %s\n' "$title" "$piece"
}

# name_ok <name> <piece 0|1> — exits 1 (UNSAFE) on a bad component.
name_ok() {
  local n="$1"
  printf '%s' "$n" | grep -qE '^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$' || unsafe "'$n'" "not one component matching ^[A-Za-z0-9][A-Za-z0-9._-]{0,79}\$"
  case "$n" in *..*) unsafe "$n" "holds .." ;; *.) unsafe "$n" "trailing ." ;; *.lock) unsafe "$n" "trailing .lock" ;; esac
  case "$n" in pstack-intake|active-coordinators.md|owner.lock*) unsafe "$n" "reserved name" ;; esac
  [ "$2" -eq 0 ] || [ "$n" != main ] || unsafe "$n" "reserved for the integration branch <item-slug>/main"
  git check-ref-format --branch "$n/x" >/dev/null 2>&1 || unsafe "$n" "fails git check-ref-format --branch $n/x"
}

cmd_safe_dir() {
  [ $# -ge 3 ] || usage "safe-dir needs <root> <name> --new|--existing [--piece]"
  local root="$1" name="$2" mode="$3" piece=0
  shift 3
  case "$mode" in --new|--existing) ;; *) usage "safe-dir mode must be --new or --existing" ;; esac
  if [ $# -gt 0 ]; then [ "$1" = --piece ] && [ $# -eq 1 ] || usage "safe-dir: unexpected $1"; piece=1; fi
  [ -d "$root" ] || usage "root is not a directory: $root"
  local rroot; rroot="$(cd "$root" && pwd -P)"
  name_ok "$name" "$piece"
  if [ "$mode" = --new ]; then
    printf '%s' "$name" | grep -qiE 'merge|graphql|(^|[-.])gh([-.]|$)' && unsafe "$name" "holds a merge-gate token (merge, graphql or a gh word)"
    local cand="$name" n=1
    while :; do
      if [ -e "$rroot/$cand" ] || [ -L "$rroot/$cand" ]; then
        n=$((n + 1)); cand="$name-$n"; name_ok "$cand" "$piece"; continue
      fi
      if mkdir "$rroot/$cand" 2>/dev/null; then break; fi
      [ -e "$rroot/$cand" ] || unsafe "$cand" "mkdir failed under $rroot"
    done
    printf '%s\n' "$rroot/$cand"
  else
    local p="$rroot/$name"
    [ -L "$p" ] && unsafe "$name" "is a symlink"
    [ -d "$p" ] || unsafe "$name" "no such directory under $rroot"
    [ "$(cd "$p/.." && pwd -P)" = "$rroot" ] || unsafe "$name" "not directly under $rroot"
    [ -f "$p/run-state.md" ] || [ -f "$p/requirements.md" ] || unsafe "$name" "holds neither run-state.md nor requirements.md (not a run dir)"
    printf '%s\n' "$(cd "$p" && pwd -P)"
  fi
}

cmd_delete_tool() {
  [ $# -eq 0 ] || usage "delete-tool takes no arguments"
  local best
  best="$(for f in "$HOME"/.claude*/plugins/cache/*/dev-workflow/*/bin/t3-delete-thread; do
      [ -x "$f" ] || continue
      v="$(basename "$(dirname "$(dirname "$f")")")"
      printf '%s\t%s\n' "$(printf '%s' "$v" | awk -F. '{ printf "%08d.%08d.%08d", $1, $2, $3 }')" "$f"
    done | sort | tail -1 | cut -f2)"
  [ -n "$best" ] || { echo "intake-config: NONE no installed dev-workflow bin/t3-delete-thread under $HOME/.claude*/plugins/cache"; exit 1; }
  printf '%s\n' "$best"
}

[ $# -ge 1 ] || usage "no subcommand"
sub="$1"; shift
case "$sub" in
  resolve) cmd_resolve "$@" ;;
  slug) cmd_slug "$@" ;;
  safe-dir) cmd_safe_dir "$@" ;;
  delete-tool) cmd_delete_tool "$@" ;;
  *) usage "unknown subcommand: $sub" ;;
esac
