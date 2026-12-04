#!/usr/bin/env bash
# Proof that the pstack-intake router split moved text and changed no policy.
#
# Takes the pre-split SKILL.md (default: `git show b6c8abe:<path>`, or the file
# given as $1) and checks that every non-blank, non-heading line of it appears
# exactly once across the new files: SKILL.md (router), stages/*.md and
# operations/*.md. Multiplicity counts: a line the old file held k times must
# appear k times in total. Each line changed on purpose (cross-reference
# wording, file-path qualifiers, Invariant #1) is listed in the allowlist as an
# old -> new pair, so every deviation is explicit. Table separator rows
# (`|---|---|`) are pure markup and not compared. Lines only the new files hold
# (new headings, the router's summary and table lines) are reported as added;
# pass -v to list them.
#
# This is the pass-1 proof for the split (ai-crew, refactor/pstack-intake-router).
# Later passes change policy text on purpose, so it is not wired into run.sh;
# it skips when the pre-split commit is not in this clone (CI clones shallow).
#
# Usage: test-pstack-intake-split.sh [-v] [old-SKILL.md]
# Bash 3.2 compatible; the comparison runs in python3 -I.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
SKILL_DIR="$ROOT/skills/pstack-intake"
ALLOW="$HERE/fixtures/pstack-intake-split/allowlist.txt"
OLD_REV="b6c8abe"
OLD_REL="dev-workflow/skills/pstack-intake/SKILL.md"

VERBOSE=0
if [ "${1:-}" = "-v" ]; then VERBOSE=1; shift; fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

if [ -n "${1:-}" ]; then
  OLD="$1"
  [ -f "$OLD" ] || { echo "FAIL: old SKILL.md not found: $OLD" >&2; exit 1; }
else
  OLD="$TMP/old-SKILL.md"
  if ! git -C "$ROOT" show "$OLD_REV:$OLD_REL" > "$OLD" 2>/dev/null; then
    echo "skip: $OLD_REV is not in this clone; pass the old SKILL.md as an argument"
    exit 0
  fi
fi
[ -f "$ALLOW" ] || { echo "FAIL: allowlist not found: $ALLOW" >&2; exit 1; }

python3 -I - "$OLD" "$ALLOW" "$SKILL_DIR" "$VERBOSE" <<'PY'
import glob, os, re, sys
from collections import Counter

old_path, allow_path, skill_dir, verbose = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "1"
HEADING = re.compile(r"^#{1,6}\s")
SEPARATOR = re.compile(r"^\|[-:| ]+\|$")

def content_lines(path):
    out = []
    with open(path) as f:
        for raw in f.read().split("\n"):
            if raw.strip() == "" or HEADING.match(raw) or SEPARATOR.match(raw):
                continue
            out.append(raw)
    return out

expected = Counter(content_lines(old_path))
old_total = sum(expected.values())

# Allowlist: blocks of "old: <line>" then "new: <line>"; '#' lines are comments.
pairs, pending, errors = [], None, []
with open(allow_path) as f:
    for n, raw in enumerate(f.read().split("\n"), 1):
        if raw.startswith("#") or raw.strip() == "":
            continue
        if raw.startswith("old: "):
            if pending is not None:
                errors.append(f"allowlist line {n}: old: without a new: before it")
            pending = raw[5:]
        elif raw.startswith("new: "):
            if pending is None:
                errors.append(f"allowlist line {n}: new: without an old: before it")
            else:
                pairs.append((pending, raw[5:]))
                pending = None
        else:
            errors.append(f"allowlist line {n}: neither old: nor new:")
if pending is not None:
    errors.append("allowlist ends with an old: that has no new:")
for o, nw in pairs:
    if expected[o] < 1:
        errors.append(f"allowlist old line is not in the old SKILL.md (or listed too often): {o!r}")
        continue
    expected[o] -= 1
    expected[nw] += 1
expected = +expected

files = [os.path.join(skill_dir, "SKILL.md")]
files += sorted(glob.glob(os.path.join(skill_dir, "stages", "*.md")))
files += sorted(glob.glob(os.path.join(skill_dir, "operations", "*.md")))
per_file = {}
for p in files:
    per_file[os.path.relpath(p, skill_dir)] = Counter(content_lines(p))
found = Counter()
for c in per_file.values():
    found.update(c)

missing, duplicated = [], []
for line, want in expected.items():
    have = found[line]
    where = [f for f, c in per_file.items() if c[line]]
    if have < want:
        missing.append((line, want, have, where))
    elif have > want:
        duplicated.append((line, want, have, where))
added = {f: [l for l in c.elements() if l not in expected] for f, c in per_file.items()}

for e in errors:
    print(f"FAIL: {e}", file=sys.stderr)
for line, want, have, where in missing:
    print(f"MISSING ({have}/{want}) {where}: {line}", file=sys.stderr)
for line, want, have, where in duplicated:
    print(f"DUPLICATED ({have}/{want}) {where}: {line}", file=sys.stderr)

print(f"old SKILL.md: {old_total} content lines; allowlisted edits: {len(pairs)}")
for f in per_file:
    moved = sum(min(per_file[f][l], expected[l]) for l in per_file[f] if l in expected)
    print(f"  {f}: {moved} moved lines, {len(added[f])} added lines")
    if verbose:
        for l in added[f]:
            print(f"    + {l}")
print(f"missing: {len(missing)}, duplicated: {len(duplicated)}, allowlist errors: {len(errors)}")
ok = not (missing or duplicated or errors)
print("test-pstack-intake-split: " + ("PASS" if ok else "FAIL"))
sys.exit(0 if ok else 1)
PY
