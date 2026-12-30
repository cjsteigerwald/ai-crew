#!/usr/bin/env bash
# plan-conformance.sh — deterministic plan-vs-diff check for a pstack-intake run.
#
# usage: plan-conformance.sh [--require-ac-ref [--legacy-through A-<k>|none]]
#                            <plan.md> <amendments.md|-> <worktree> <base> <head>
#
# Reads each slice of plan.md and its `- Files:` and `- Tests paths:` lines (a
# checkbox, `- [ ] Files:` or `- [x] Files:`, is allowed), plus approved
# amendments, then checks every non-merge
# commit in <base>..<head> by its `Slice:` git trailer and the files it changed.
# A slice is a legacy `## S<id>: ...` heading or an R7 unit section
# `## U<n>. ...` (also `## U<n>: ...`), whose id is `U<n>` (`Slice: U2`). A file
# with neither is read as a short packet: its `## Files` section, one path entry
# per bullet line, is the one slice `S1` (pass packet.md as <plan.md>).
# Merge commits need no trailer; every file in the <base>..<head> endpoint diff
# must still be planned, so a file only a merge introduced is OUT_OF_PLAN.
#
# <plan.md> is the run-state copy, <handoffs_dir>/<docKey>/plan.md, not the PR's
# docs/specs copy: <docKey> is the name of its directory.
# <base> must be an ancestor of <head>: pass `git merge-base <target> <head>`,
# which after merging the target into the branch is the target's tip.
# Git reads trailers from the message's last paragraph only, so `Slice:` must
# sit in the same block as any `Co-Authored-By:` line.
#
# Report kinds:
#   FAIL OUT_OF_PLAN  a file in the <base>..<head> endpoint diff that is in no
#                     slice's Files / Tests paths and no amendment.
#                     docs/specs/<docKey>-requirements.md, -plan.md and
#                     -amendments.md are exempt (exact names only), with <docKey>
#                     the name of the directory holding plan.md.
#   WARN REVERTED     a commit touched an out-of-plan file that is not in the
#                     endpoint diff (a later commit reverted it).
#   FAIL UNTAGGED     a commit with no `Slice:` trailer, several, or one naming
#                     no plan slice (`Slice: docs` is valid for doc copies).
#   FAIL EMPTY_SLICE  a plan slice no commit is tagged with.
#   WARN CROSS_SLICE  a commit touching a file planned only under other slices.
#   WARN UNTOUCHED    a literal path in a slice's Files that nothing changed.
#
# Path entries are comma-separated; a backticked entry is taken whole, otherwise
# its first word. An entry ending in `/` covers everything beneath it; other
# entries may use the globs `*` (which also crosses `/`) and `?`; `[`, `]` and
# `\` are literal, as in `app/[id]/page.tsx`. `none` / `n/a` are ignored.
#
# Amendment lines (anything else in the file is ignored, except a malformed
# `A-<n>:` line, which is a usage error):
#   A-<n>: S<id> +<path or behaviour>: <why> (owner, <date>)
#       A single-word value is a path allowed for S<id>; a value with spaces is
#       a behaviour and allows no file.
#   A-<n>: commit <sha, 7+ hex, one commit> Slice: <S<id>|docs>: <why> (owner, <date>)
#       Treats that commit as tagged with the slice (for commits already pushed
#       without a trailer, since history is never rewritten).
#   <slice> may be S<id> or U<n>.
#
# --require-ac-ref (opt-in; the AC-ref rule): every `A-<n>: <slice> +<value>:`
# line must name the approved AC that needs it, an `AC-<n>` standing alone in
# the text after `+<value>:` (`A-1: S1 +x: AC-2 needs it: why`); a line that
# names none is a usage error (exit 2). Commit-mapping lines add no scope and
# are not checked. --legacy-through A-<k> (an adopted item: the highest
# amendment ID present at adoption, recorded by intake-adopt.sh) exempts
# A-1..A-<k>; `none` exempts nothing. Without --require-ac-ref the script
# behaves as before and --legacy-through is a usage error.
#
# Output: one line `plan-conformance: PASS|FAIL <n> deviations @<head sha>`,
# then each FAIL and WARN line. <n> counts FAIL lines only.
# Exit 0 pass (warnings allowed), 1 deviations, 2 usage error.
#
# Bash 3.2 compatible.
set -u

usage() {
  echo "usage: plan-conformance.sh [--require-ac-ref [--legacy-through A-<k>|none]] <plan.md> <amendments.md|-> <worktree> <base> <head>" >&2
  [ $# -gt 0 ] && echo "plan-conformance: $1" >&2
  exit 2
}

REQ_AC=0; LEGACY=""
while [ $# -gt 0 ]; do
  case "$1" in
    --require-ac-ref) REQ_AC=1; shift ;;
    --legacy-through)
      [ $# -ge 2 ] || usage "--legacy-through needs A-<k> or none"
      LEGACY="$2"; shift 2 ;;
    --*) usage "unknown option $1" ;;
    *) break ;;
  esac
done
LEGACY_K=0
if [ -n "$LEGACY" ]; then
  [ "$REQ_AC" -eq 1 ] || usage "--legacy-through needs --require-ac-ref"
  case "$LEGACY" in
    none) LEGACY_K=0 ;;
    A-[0-9]*) LEGACY_K="${LEGACY#A-}"
      printf '%s' "$LEGACY_K" | grep -qE '^[0-9]+$' || usage "bad --legacy-through: $LEGACY" ;;
    *) usage "bad --legacy-through: $LEGACY (want A-<k> or none)" ;;
  esac
fi

[ $# -eq 5 ] || usage "expected 5 arguments, got $#"
PLAN="$1"; AMEND="$2"; WT="$3"; BASE_REF="$4"; HEAD_REF="$5"

[ -f "$PLAN" ] && [ -r "$PLAN" ] || usage "plan not readable: $PLAN"
if [ "$AMEND" != "-" ]; then
  [ -f "$AMEND" ] && [ -r "$AMEND" ] || usage "amendments not readable: $AMEND"
fi
git -C "$WT" rev-parse --git-dir >/dev/null 2>&1 || usage "not a git worktree: $WT"
BASE="$(git -C "$WT" rev-parse --verify --quiet "$BASE_REF^{commit}")" || usage "bad base: $BASE_REF"
HEAD="$(git -C "$WT" rev-parse --verify --quiet "$HEAD_REF^{commit}")" || usage "bad head: $HEAD_REF"
git -C "$WT" merge-base --is-ancestor "$BASE" "$HEAD" \
  || usage "base $BASE_REF is not an ancestor of head $HEAD_REF; pass \`git merge-base <target> <head>\`"

DOCKEY="$(basename "$(cd "$(dirname "$PLAN")" && pwd)")"

# is_doc_copy <path> — the three run-doc copies a PR carries, and nothing else
# under docs/specs/ (a docs/specs/<docKey>-tools/run.sh is not exempt).
is_doc_copy() {
  case "$1" in
    "docs/specs/$DOCKEY-requirements.md"|"docs/specs/$DOCKEY-plan.md"|"docs/specs/$DOCKEY-amendments.md") return 0 ;;
  esac
  return 1
}

TMPD="$(mktemp -d)"
trap 'rm -rf "$TMPD"' EXIT
PATS="$TMPD/patterns"     # <sid>\t<F|T|A>\t<pattern>
SLICES="$TMPD/slices"     # <sid>
MAPS="$TMPD/maps"         # <sha prefix>\t<slice>
CHANGED="$TMPD/changed"   # every changed path
FAILS="$TMPD/fails"
WARNS="$TMPD/warns"
SEEN_OOP="$TMPD/seen_oop"
: > "$MAPS"; : > "$CHANGED"; : > "$FAILS"; : > "$WARNS"; : > "$SEEN_OOP"

# --- parse plan.md -----------------------------------------------------------
PPATS="$TMPD/packet-patterns"
awk -v pats="$PATS" -v slices="$SLICES" -v ppats="$PPATS" '
  # Commas inside backticks are part of the path: hide them from split().
  function protect(s,   out, c, j, inb) {
    out = ""; inb = 0
    for (j = 1; j <= length(s); j++) {
      c = substr(s, j, 1)
      if (c == "`") inb = !inb
      out = out ((inb && c == ",") ? "\001" : c)
    }
    return out
  }
  function emit(kind, list, out,   n, i, items, it, m) {
    n = split(protect(list), items, ",")
    for (i = 1; i <= n; i++) {
      it = items[i]
      gsub(/\001/, ",", it)
      if (match(it, /`[^`]+`/)) {
        it = substr(it, RSTART + 1, RLENGTH - 2)
      } else {
        sub(/^[ \t]+/, "", it); sub(/[ \t].*$/, "", it)
      }
      sub(/^[ \t]+/, "", it); sub(/[ \t]+$/, "", it)
      m = tolower(it)
      if (it == "" || m == "none" || m == "n/a" || it ~ /^</) continue
      printf "%s\t%s\t%s\n", (out == ppats ? "S1" : sid), kind, it > out
    }
  }
  { sub(/\r$/, "") }
  /^## S[0-9]+([: \t]|$)/ { sid = $2; sub(/:.*$/, "", sid); print sid > slices; pf = 0; next }
  /^## U[0-9]+([.: \t]|$)/ { sid = $2; sub(/[.:].*$/, "", sid); print sid > slices; pf = 0; next }
  /^## Files[ \t]*$/ { sid = ""; pf = 1; next }
  /^##? / { sid = ""; pf = 0; next }
  pf && /^[ \t]*[-*] / { l = $0; sub(/^[ \t]*[-*] (\[[ xX]\] )?/, "", l); emit("F", l, ppats); next }
  sid != "" && /^[ \t]*- (\[[ xX]\] )?Files:/ { l = $0; sub(/^[ \t]*- (\[[ xX]\] )?Files:/, "", l); emit("F", l, pats); next }
  sid != "" && /^[ \t]*- (\[[ xX]\] )?Tests paths:/ { l = $0; sub(/^[ \t]*- (\[[ xX]\] )?Tests paths:/, "", l); emit("T", l, pats); next }
' "$PLAN"
touch "$PATS" "$SLICES" "$PPATS"
# A short packet: no slice headings, so its `## Files` is the one slice S1.
if [ ! -s "$SLICES" ] && [ -s "$PPATS" ]; then
  echo S1 > "$SLICES"; cat "$PPATS" >> "$PATS"
fi
[ -s "$SLICES" ] || usage "no slices (\`## S<id>: ...\` or \`## U<n>. ...\` headings, or a packet \`## Files\`) in $PLAN"

is_slice() { grep -qxF -- "$1" "$SLICES"; }

# --- parse amendments --------------------------------------------------------
if [ "$AMEND" != "-" ]; then
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    case "$line" in A-[0-9]*:*) ;; *) continue ;; esac
    rest="${line#A-*: }"
    id="${line%%:*}"
    case "$rest" in
      "commit "*)
        read -r _ sha key sl _ <<< "$rest"
        sl="${sl%:}"
        if [ "$key" != "Slice:" ] || ! printf '%s' "$sha" | grep -qE '^[0-9a-f]{7,40}$'; then
          usage "malformed amendment $id (want commit <7+ hex> Slice: <slice>:): $line"
        fi
        [ "$sl" = docs ] || is_slice "$sl" || usage "amendment $id names unknown slice $sl"
        # stdout only: a git warning on stderr must not become part of the sha
        full="$(git -C "$WT" rev-parse --verify --quiet "$sha^{commit}")" \
          || usage "amendment $id: $sha is not exactly one commit"
        # a ref (tag, branch) named like the prefix resolves elsewhere: reject it
        case "$full" in "$sha"*) ;; *) usage "amendment $id: $sha names a ref, not a commit sha" ;; esac
        printf '%s' "$full" | grep -qE '^([0-9a-f]{40}|[0-9a-f]{64})$' \
          || usage "amendment $id: $sha did not resolve to one object id"
        prev="$(awk -F'\t' -v s="$full" '$1 == s { print $2 }' "$MAPS")"
        [ -z "$prev" ] || [ "$prev" = "$sl" ] || usage "amendment $id maps $sha to $sl, an earlier line to $prev"
        printf '%s\t%s\n' "$full" "$sl" >> "$MAPS"
        ;;
      S[0-9]*" +"*|U[0-9]*" +"*)
        sl="${rest%% *}"
        is_slice "$sl" || usage "amendment $id names unknown slice $sl"
        if [ "$REQ_AC" -eq 1 ] && [ "${id#A-}" -gt "$LEGACY_K" ]; then
          why="${rest#* +*: }"
          [ "$why" != "$rest" ] && printf '%s' "$why" | grep -qE '(^|[^A-Za-z0-9_./-])AC-[0-9]+([^0-9A-Za-z_]|$)' \
            || usage "amendment $id names no AC-<n> (--require-ac-ref): $line"
        fi
        val="${rest#* +}"; val="${val%%: *}"
        val="$(printf '%s' "$val" | tr -d '`')"
        [ -n "$val" ] || usage "malformed amendment $id: $line"
        case "$val" in *" "*) ;; *) printf '%s\tA\t%s\n' "$sl" "$val" >> "$PATS" ;; esac
        ;;
      *) usage "malformed amendment $id: $line" ;;
    esac
  done < "$AMEND"
fi

# pat_match <file> <pattern>
pat_match() {
  [ "$1" = "$2" ] && return 0
  case "$2" in
    */) case "$1" in "$2"*) return 0 ;; esac; return 1 ;;
  esac
  local pat
  pat="$(printf '%s' "$2" | sed 's/[\\[]/\\&/g')"   # \ and [ are literal
  # shellcheck disable=SC2254 # the pattern is a glob on purpose
  case "$1" in $pat) return 0 ;; esac
  return 1
}

# owners <file> — the slices whose patterns cover <file>, one per line.
owners() {
  while IFS="$(printf '\t')" read -r osid _ opat; do
    pat_match "$1" "$opat" && echo "$osid"
  done < "$PATS" | sort -u
}

# --- walk commits ------------------------------------------------------------
TAGGED="$TMPD/tagged"; : > "$TAGGED"
git -C "$WT" log --no-merges --reverse \
  --format='%H%x09%(trailers:key=Slice,valueonly,unfold,separator=%x2C)' "$BASE..$HEAD" > "$TMPD/commits" \
  || usage "git log failed for $BASE..$HEAD"

# The endpoint diff decides OUT_OF_PLAN: a path a commit touched that is not in
# it (added, then reverted with a new commit) is a WARN REVERTED, not a FAIL.
git -C "$WT" -c core.quotePath=false diff -z --no-renames --ignore-submodules=none --name-only "$BASE" "$HEAD" > "$TMPD/endpoint" \
  || usage "git diff failed for $BASE $HEAD"
ENDPOINT="$TMPD/endpoint.lst"
tr '\0' '\n' < "$TMPD/endpoint" > "$ENDPOINT"

while IFS="$(printf '\t')" read -r sha tag; do
  [ -n "$sha" ] || continue
  short="$(git -C "$WT" rev-parse --short "$sha")"
  # trim the ends only: an unfolded `S1` + ` 0`, or `S1<CR>0`, stays `S1 0`,
  # never `S10` (a CR becomes a space; a trailing CRLF one is trimmed)
  tag="$(printf '%s' "$tag" | tr '\r' ' ' | sed 's/^[[:space:]]*//; s/[[:space:]]*$//; s/[[:space:]]*,[[:space:]]*/,/g')"
  while IFS="$(printf '\t')" read -r mp msl; do
    [ "$sha" = "$mp" ] && tag="$msl"
  done < "$MAPS"

  slice=""
  if [ -z "$tag" ]; then
    echo "FAIL UNTAGGED $short: no Slice: trailer" >> "$FAILS"
  else
    case "$tag" in
      *,*) echo "FAIL UNTAGGED $short: several Slice: trailers ($tag)" >> "$FAILS" ;;
      docs) slice=docs ;;
      *) if is_slice "$tag"; then slice="$tag"; echo "$tag" >> "$TAGGED"
         else echo "FAIL UNTAGGED $short: Slice: $tag is not a plan slice" >> "$FAILS"; fi ;;
    esac
  fi

  git -C "$WT" -c core.quotePath=false diff-tree -z --no-renames --ignore-submodules=none --no-commit-id --name-only -r "$sha" > "$TMPD/files"
  while IFS= read -r -d '' f; do
    [ -n "$f" ] || continue
    echo "$f" >> "$CHANGED"
    is_doc_copy "$f" && continue
    own="$(owners "$f")"
    if [ -z "$own" ]; then
      if ! grep -qxF -- "$f" "$SEEN_OOP"; then
        echo "$f" >> "$SEEN_OOP"
        if grep -qxF -- "$f" "$ENDPOINT"; then
          echo "FAIL OUT_OF_PLAN $f (commit $short, Slice: ${tag:-none})" >> "$FAILS"
        else
          echo "WARN REVERTED $f (commit $short)" >> "$WARNS"
        fi
      fi
    elif [ -n "$slice" ] && ! printf '%s\n' "$own" | grep -qxF -- "$slice"; then
      echo "WARN CROSS_SLICE $short $slice $f (planned under $(printf '%s' "$own" | tr '\n' ',' | sed 's/,$//'))" >> "$WARNS"
    fi
  done < "$TMPD/files"
done < "$TMPD/commits"

# Merge commits are skipped above, so a file a merge alone introduced (a
# conflict resolution or an extra staged edit) is caught here: every file in
# the endpoint diff must be exempt or planned, too.
while IFS= read -r -d '' f; do
  [ -n "$f" ] || continue
  is_doc_copy "$f" && continue
  grep -qxF -- "$f" "$SEEN_OOP" && continue
  [ -n "$(owners "$f")" ] && continue
  echo "$f" >> "$SEEN_OOP"
  echo "FAIL OUT_OF_PLAN $f (changed only by a merge commit)" >> "$FAILS"
done < "$TMPD/endpoint"

# --- per-slice checks ----------------------------------------------------------
while IFS= read -r s; do
  grep -qxF -- "$s" "$TAGGED" || echo "FAIL EMPTY_SLICE $s: no commit tagged Slice: $s" >> "$FAILS"
done < "$SLICES"

while IFS="$(printf '\t')" read -r s kind p; do
  [ "$kind" = F ] || continue
  case "$p" in */|*'*'*|*'?'*) continue ;; esac
  grep -qxF -- "$p" "$CHANGED" || echo "WARN UNTOUCHED $s $p" >> "$WARNS"
done < "$PATS"

# --- report --------------------------------------------------------------------
n="$(wc -l < "$FAILS" | tr -d ' ')"
if [ "$n" -eq 0 ]; then verdict=PASS; else verdict=FAIL; fi
echo "plan-conformance: $verdict $n deviations @$HEAD"
cat "$FAILS" "$WARNS"
[ "$n" -eq 0 ]
