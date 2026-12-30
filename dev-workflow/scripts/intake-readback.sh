#!/usr/bin/env bash
# intake-readback.sh — confirm a ticket write by reading it back.
#
# usage: intake-readback.sh <edit|comment|state> <written-file> <readback-file>
#
# The agent writes what it sent to <written-file> and fetches the read-back
# (gh, MCP or REST) to <readback-file>. Both are canonicalized: CRLF to LF,
# each line trimmed and its whitespace runs made one space, blank lines
# dropped. For `comment` the markdown and wiki markers a tracker may render
# or keep are stripped first, keeping text: heading markers (`#`, `h1.`),
# list and quote markers (`-`, `*`, `+`, `1.`, `>`), `**`, `__`, `*`, `_`,
# backticks, `{code}`/`{noformat}`/`{{ }}`, and links kept as their text
# (`[text](url)`, `[text|url]`).
#
# Output: `intake-readback: CONFIRMED`, or `intake-readback: NOT_CONFIRMED`
# then a unified diff of the canonical forms (written, then read-back).
# Exit 0 confirmed, 1 not confirmed, 2 usage.
#
# Bash 3.2 compatible.
set -u

usage() {
  echo "usage: intake-readback.sh <edit|comment|state> <written-file> <readback-file>" >&2
  [ $# -gt 0 ] && echo "intake-readback: $1" >&2
  exit 2
}

[ $# -eq 3 ] || usage "expected 3 arguments, got $#"
KIND="$1"; W="$2"; R="$3"
case "$KIND" in edit|comment|state) ;; *) usage "bad kind: $KIND" ;; esac
for f in "$W" "$R"; do [ -f "$f" ] && [ -r "$f" ] || usage "not readable: $f"; done

TMPD="$(mktemp -d)"
trap 'rm -rf "$TMPD"' EXIT

strip_markup() {
  sed -E '
    s/^[[:space:]]*h[1-6]\.[[:space:]]+//
    s/^[[:space:]]*#{1,6}[[:space:]]+//
    s/^[[:space:]]*>[[:space:]]?//
    s/^[[:space:]]*([-*+]|[0-9]+\.)[[:space:]]+//
    s/\{(code|noformat)(:[^}]*)?\}//g
    s/\{\{|\}\}//g
    s/!?\[([^]|]*)\]\([^)]*\)/\1/g
    s/\[([^]|]*)\|[^]]*\]/\1/g
    s/`//g
    s/\*\*|__//g
    s/(^|[^[:alnum:]])[*_]([^*_[:space:]][^*_]*)[*_]([^[:alnum:]]|$)/\1\2\3/g
  '
}

canon() { # canon <file> <out>
  tr -d '\r' < "$1" > "$TMPD/raw"
  if [ "$KIND" = comment ]; then strip_markup < "$TMPD/raw" > "$TMPD/stripped"; else cp "$TMPD/raw" "$TMPD/stripped"; fi
  sed -E 's/[[:space:]]+/ /g; s/^ //; s/ $//' "$TMPD/stripped" | grep -v '^$' > "$2" || :
}

canon "$W" "$TMPD/written"
canon "$R" "$TMPD/readback"
if cmp -s "$TMPD/written" "$TMPD/readback"; then
  echo "intake-readback: CONFIRMED"
  exit 0
fi
echo "intake-readback: NOT_CONFIRMED"
diff -u --label written --label readback "$TMPD/written" "$TMPD/readback"
exit 1
