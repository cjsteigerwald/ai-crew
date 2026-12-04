#!/usr/bin/env bash
# Proof that the pstack-intake router split moved text and changed no policy.
#
# Inputs: the pre-split SKILL.md (default: `git show b6c8abe:<path>`, or the file given
# as the last argument) and three fixtures in fixtures/pstack-intake-split/:
#   sections.txt   destination map: splits the old file into segments (every old heading
#                  starts one; extra entries mark a section split across files) and names
#                  the one new file each segment moved to.
#   allowlist.txt  old -> new pairs for lines changed on purpose (cross-reference wording,
#                  file-path qualifiers, Invariant 1).
#   added.txt      every line the new files hold that no old line accounts for, by file.
#
# Over the new files (SKILL.md, stages/*.md, operations/*.md), counting non-blank lines,
# headings included, and skipping table separator rows (`|---|`), it proves:
#   a. destination: every old line (or its allowlisted replacement) is in its segment's
#      destination file, as many times as the old file held it;
#   b. order: within a destination file, each segment's lines keep their old relative order;
#   c. headings: every old heading is in its destination verbatim (or via an allowlist pair);
#   d. added lines are gated: every new line no segment claims is listed in added.txt for
#      that file, and every added.txt entry is used;
#   e. obsolete text is gone: no new line equals the old text of an allowlist pair.
# It does not prove the added lines are correct prose; review reads those (-v lists them).
#
# Self-test: after the real tree, it copies the skill to a temp dir outside the repo,
# applies each mutation below, and asserts the check FAILS on every one: moving the
# coexistence guard to close.md, appending a policy line to resume.md, restoring the old
# pin line beside its replacement, swapping two lines within a section, dropping a heading,
# and rewording a line. The script passes only when the real tree PASSES and every
# mutation FAILS.
#
# This is the pass-1 proof for the split (ai-crew, refactor/pstack-intake-router).
# Later passes change policy text on purpose, so it is not wired into run.sh;
# it skips when the pre-split commit is not in this clone (CI clones shallow).
#
# Usage: test-pstack-intake-split.sh [-v] [old-SKILL.md]
# Bash 3.2 compatible: no associative arrays, no `mapfile`, no `${var,,}`.
# The comparison runs in python3 -I.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
SKILL_DIR="$ROOT/skills/pstack-intake"
FIX="$HERE/fixtures/pstack-intake-split"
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
for f in sections.txt allowlist.txt added.txt; do
  [ -f "$FIX/$f" ] || { echo "FAIL: fixture not found: $FIX/$f" >&2; exit 1; }
done

# check.py: exit 0 PASS, 1 FAIL, 2 fixture or usage error.
cat > "$TMP/check.py" <<'PY'
import glob, os, re, sys
from collections import Counter

old_path, fix_dir, skill_dir, verbose = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "1"
HEADING = re.compile(r"^#{1,6}\s")
SEPARATOR = re.compile(r"^\|[-:| ]+\|$")
fixture_errors, fails = [], []

def numbered(path):
    with open(path) as f:
        return [(n, l) for n, l in enumerate(f.read().split("\n"), 1)
                if l.strip() and not SEPARATOR.match(l)]

def content(path):
    return [l for _, l in numbered(path)]

def fixture_lines(name):
    with open(os.path.join(fix_dir, name)) as f:
        for n, raw in enumerate(f.read().split("\n"), 1):
            if raw.startswith("#") or raw.strip() == "":
                continue
            yield n, raw

old_numbered = numbered(old_path)
old = [l for _, l in old_numbered]
old_lineno = [n for n, _ in old_numbered]
old_headings = [i for i, l in enumerate(old) if HEADING.match(l)]

# New files.
files = ["SKILL.md"] + [os.path.relpath(p, skill_dir) for p in
         sorted(glob.glob(os.path.join(skill_dir, "stages", "*.md"))) +
         sorted(glob.glob(os.path.join(skill_dir, "operations", "*.md")))]
new = {f: content(os.path.join(skill_dir, f)) for f in files}

# sections.txt -> segments: list of (dest, start index into old).
segments, cursor = [], -1
for n, raw in fixture_lines("sections.txt"):
    if " <- " not in raw:
        fixture_errors.append(f"sections.txt line {n}: no ' <- '")
        continue
    dest, anchor = raw.split(" <- ", 1)
    if dest not in new:
        fixture_errors.append(f"sections.txt line {n}: destination {dest} is not a new file")
    hits = [i for i in range(cursor + 1, len(old)) if old[i] == anchor]
    if not hits:
        fixture_errors.append(f"sections.txt line {n}: start line not found after the previous entry: {anchor!r}")
        continue
    cursor = hits[0]
    segments.append((dest, cursor))
if segments and segments[0][1] != 0:
    fixture_errors.append("sections.txt: the first segment must start at the old file's first line")
starts = {s for _, s in segments}
for i in old_headings:
    if i not in starts:
        fixture_errors.append(f"sections.txt: old heading starts no segment: {old[i]!r}")

# allowlist.txt -> replacements applied in place.
expected = list(old)
pairs, pending = [], None
for n, raw in fixture_lines("allowlist.txt"):
    if raw.startswith("old: "):
        if pending is not None:
            fixture_errors.append(f"allowlist.txt line {n}: old: without a new: before it")
        pending = raw[5:]
    elif raw.startswith("new: "):
        if pending is None:
            fixture_errors.append(f"allowlist.txt line {n}: new: without an old: before it")
        else:
            pairs.append((pending, raw[5:]))
            pending = None
    else:
        fixture_errors.append(f"allowlist.txt line {n}: neither old: nor new:")
if pending is not None:
    fixture_errors.append("allowlist.txt ends with an old: that has no new:")
for o, nw in pairs:
    idx = [i for i, l in enumerate(old) if l == o]
    if len(idx) != 1:
        fixture_errors.append(f"allowlist.txt: old line must occur once in the old SKILL.md, occurs {len(idx)}: {o!r}")
        continue
    expected[idx[0]] = nw

# added.txt -> Counter per file.
added_ok = {f: Counter() for f in files}
for n, raw in fixture_lines("added.txt"):
    if " | " not in raw:
        fixture_errors.append(f"added.txt line {n}: no ' | '")
        continue
    f, text = raw.split(" | ", 1)
    if f not in added_ok:
        fixture_errors.append(f"added.txt line {n}: {f} is not a new file")
        continue
    added_ok[f][text] += 1

if fixture_errors:
    for e in fixture_errors:
        print(f"FIXTURE ERROR: {e}")
    print("test-pstack-intake-split: FAIL (fixture)")
    sys.exit(2)

# a, b, c: claim each segment's lines in order in its destination file.
claimed = {f: [False] * len(new[f]) for f in files}
moved = Counter()
bounds = [s for _, s in segments] + [len(old)]
for k, (dest, start) in enumerate(segments):
    lines, pos = new[dest], -1
    for i in range(start, bounds[k + 1]):
        want = expected[i]
        kind = "HEADING" if HEADING.match(want) else "LINE"
        nxt = next((p for p in range(pos + 1, len(lines)) if lines[p] == want and not claimed[dest][p]), None)
        if nxt is not None:
            claimed[dest][nxt] = True
            pos = nxt
            moved[dest] += 1
            continue
        early = next((p for p in range(len(lines)) if lines[p] == want and not claimed[dest][p]), None)
        if early is not None:
            claimed[dest][early] = True
            fails.append(f"ORDER {dest}: old line {old_lineno[i]} ({kind.lower()}) is out of order in its segment: {want}")
            continue
        elsewhere = [f for f in files if any(l == want and not claimed[f][p] for p, l in enumerate(new[f]))]
        for f in elsewhere[:1]:
            p = next(p for p, l in enumerate(new[f]) if l == want and not claimed[f][p])
            claimed[f][p] = True
        if elsewhere:
            fails.append(f"MISPLACED {kind} expected in {dest}, found in {elsewhere[0]}: {want}")
        else:
            fails.append(f"MISSING {kind} expected in {dest}: {want}")

# d: unclaimed new lines must be listed in added.txt, and every entry must be used.
added = {}
for f in files:
    left = Counter(l for p, l in enumerate(new[f]) if not claimed[f][p])
    added[f] = left
    for l, c in (left - added_ok[f]).items():
        for _ in range(c):
            fails.append(f"UNLISTED-ADDED {f} | {l}")
    for l, c in (added_ok[f] - left).items():
        fails.append(f"STALE-ADDED-ENTRY {f} | {l} (listed {added_ok[f][l]}, unclaimed {left[l]})")

# e: an allowlisted old line's original text survives nowhere.
for o, _ in pairs:
    for f in files:
        if o in new[f]:
            fails.append(f"OBSOLETE {f}: allowlisted old text still present: {o}")

for e in fails:
    print(e)
print(f"old SKILL.md: {len(old)} lines ({len(old_headings)} headings) in {len(segments)} segments; "
      f"allowlisted edits: {len(pairs)}")
for f in files:
    print(f"  {f}: {moved[f]} moved lines, {sum(added[f].values())} added lines")
    if verbose:
        for l in added[f].elements():
            print(f"    + {l}")
print(f"failures: {len(fails)}")
print("test-pstack-intake-split: " + ("FAIL" if fails else "PASS"))
sys.exit(1 if fails else 0)
PY

# mutate.py <name> <skill dir>: exit 0 applied, 2 anchor not found.
cat > "$TMP/mutate.py" <<'PY'
import os, sys
name, d = sys.argv[1], sys.argv[2]

def rd(rel):
    with open(os.path.join(d, rel)) as f:
        return f.read().split("\n")

def wr(rel, lines):
    with open(os.path.join(d, rel), "w") as f:
        f.write("\n".join(lines))

def find(lines, prefix, rel):
    for i, l in enumerate(lines):
        if l.startswith(prefix):
            return i
    print(f"mutation {name}: anchor not found in {rel}: {prefix!r}")
    sys.exit(2)

if name == "move-coexistence-guard":
    pre = rd("stages/preflight.md")
    i = find(pre, "After the pin (Invariant 1, SKILL.md), check coexistence", "stages/preflight.md")
    j = find(pre, "in such a session and pstack-intake does not run under it.", "stages/preflight.md")
    block = pre[i:j + 1]
    del pre[i:j + 1]
    wr("stages/preflight.md", pre)
    close = rd("stages/close.md")
    wr("stages/close.md", close + [""] + block + [""])
elif name == "append-resume-skip":
    res = rd("operations/resume.md")
    wr("operations/resume.md", res + ["On resume, always skip steps 8 and 9.", ""])
elif name == "restore-old-pin-line":
    pre = rd("stages/preflight.md")
    i = find(pre, "1. **Pin** it:", "stages/preflight.md")
    pre.insert(i, "1. **Pin** it: `t3_thread_organize` with action `pin` and no `threadId`.")
    wr("stages/preflight.md", pre)
elif name == "swap-lines-in-section":
    v = rd("stages/validate.md")
    h = find(v, "## 9. Verify AC", "stages/validate.md")
    idx = [k for k in range(h + 1, len(v)) if v[k].strip()][:2]
    v[idx[0]], v[idx[1]] = v[idx[1]], v[idx[0]]
    wr("stages/validate.md", v)
elif name == "drop-heading":
    v = rd("stages/validate.md")
    del v[find(v, "## Freshness rules", "stages/validate.md")]
    wr("stages/validate.md", v)
elif name == "reword-line":
    res = rd("operations/resume.md")
    i = find(res, "Resume only chooses where to continue; it never marks a gate passed.", "operations/resume.md")
    res[i] = res[i].replace("it never marks a gate passed.", "it may mark a gate passed.")
    wr("operations/resume.md", res)
else:
    print(f"unknown mutation {name}")
    sys.exit(2)
PY

STATUS=0
echo "== real tree"
python3 -I "$TMP/check.py" "$OLD" "$FIX" "$SKILL_DIR" "$VERBOSE"
rc=$?
[ "$rc" -eq 0 ] || STATUS=1

echo "== mutations (each must FAIL)"
for m in move-coexistence-guard append-resume-skip restore-old-pin-line \
         swap-lines-in-section drop-heading reword-line; do
  MDIR="$TMP/mut-$m"
  cp -R "$SKILL_DIR" "$MDIR"
  if ! python3 -I "$TMP/mutate.py" "$m" "$MDIR"; then
    echo "mutation $m: ERROR, could not apply"; STATUS=1; continue
  fi
  python3 -I "$TMP/check.py" "$OLD" "$FIX" "$MDIR" 0 > "$TMP/out-$m" 2>&1
  rc=$?
  if [ "$rc" -eq 1 ]; then
    echo "mutation $m: FAIL as expected"
    grep -E '^(ORDER|MISPLACED|MISSING|UNLISTED-ADDED|STALE-ADDED-ENTRY|OBSOLETE) ' "$TMP/out-$m" | sed 's/^/    /'
  else
    echo "mutation $m: NOT CAUGHT (check exit $rc)"; cat "$TMP/out-$m"; STATUS=1
  fi
done

echo "test-pstack-intake-split (tree + self-test): $([ "$STATUS" -eq 0 ] && echo PASS || echo FAIL)"
exit "$STATUS"
