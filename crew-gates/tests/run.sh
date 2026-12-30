#!/usr/bin/env bash
# Runs every crew-gates test, plus the repo-wide scrub-check on this plugin's own
# directory. Exits non-zero if any suite fails.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
fail=0

for t in test-delegation-gate.sh test-read-budget-gate.sh test-config-lanes.sh; do
  echo "== $t =="
  bash "$HERE/$t"
  rc=$?
  [ "$rc" = 0 ] || fail=1
  echo
done

echo "== test_coordinator_gate.py =="
# unittest prints "OK (skipped=N)" when the fixture could not leave /tmp; a skipped
# suite proves nothing, so treat it as a failure.
cg_out="$(python3 -m unittest discover -s "$HERE" -p 'test_coordinator_gate.py' 2>&1)"
rc=$?
printf '%s\n' "$cg_out" | tail -3
if [ "$rc" != 0 ] || printf '%s' "$cg_out" | grep -q 'skipped='; then
  echo "  FAIL  coordinator-gate unittest suite"
  fail=1
else
  echo "  PASS  coordinator-gate unittest suite"
fi
echo

echo "== test_merge_gate*.py =="
mg_out="$(python3 -m unittest discover -s "$HERE" -p 'test_merge_gate*.py' 2>&1)"
rc=$?
printf '%s\n' "$mg_out" | tail -3
if [ "$rc" != 0 ] || printf '%s' "$mg_out" | grep -q 'skipped='; then
  echo "  FAIL  merge-gate unittest suite"
  fail=1
else
  echo "  PASS  merge-gate unittest suite"
fi
echo

echo "== test_lane_model_gate.py =="
lm_out="$(python3 -m unittest discover -s "$HERE" -p 'test_lane_model_gate.py' 2>&1)"
rc=$?
printf '%s\n' "$lm_out" | tail -3
if [ "$rc" != 0 ] || printf '%s' "$lm_out" | grep -q 'skipped='; then
  echo "  FAIL  lane-model-gate unittest suite"
  fail=1
else
  echo "  PASS  lane-model-gate unittest suite"
fi
echo

echo "== test_context_budget_gate.py =="
cb_out="$(python3 -m unittest discover -s "$HERE" -p 'test_context_budget_gate.py' 2>&1)"
rc=$?
# Keep the test name and traceback when a CI-only error occurs.
printf '%s\n' "$cb_out"
if [ "$rc" != 0 ] || printf '%s' "$cb_out" | grep -q 'skipped='; then
  echo "  FAIL  context-budget-gate unittest suite"
  fail=1
else
  echo "  PASS  context-budget-gate unittest suite"
fi
echo

echo "== test_thread_lineage_gate.py =="
tl_out="$(python3 -m unittest discover -s "$HERE" -p 'test_thread_lineage_gate.py' 2>&1)"
rc=$?
printf '%s\n' "$tl_out"
if [ "$rc" != 0 ] || printf '%s' "$tl_out" | grep -q 'skipped='; then
  echo "  FAIL  thread-lineage-gate unittest suite"
  fail=1
else
  echo "  PASS  thread-lineage-gate unittest suite"
fi
echo

echo "== hooks.json =="
if python3 - "$HERE/../hooks/hooks.json" "$HERE/.." <<'PY'
import json, sys
hooks_path, plugin_root = sys.argv[1], sys.argv[2]
import os
data = json.load(open(hooks_path))
cmds = []
for event in data.get("hooks", {}).values():
    for entry in event:
        for h in entry.get("hooks", []):
            cmds.append(h.get("command", ""))
ok = len(cmds) == 11
import re
tlg = {ev: [e.get("matcher", "") for e in data["hooks"].get(ev, [])
            if any("thread-lineage-gate.py" in h.get("command", "") for h in e.get("hooks", []))]
       for ev in ("PreToolUse", "PostToolUse")}
for ev, tool, want in (("PreToolUse", "Edit", True), ("PreToolUse", "mcp__t3-code__t3_thread_launch", True),
                       ("PostToolUse", "mcp__t3-code__t3_thread_launch", True),
                       ("PostToolUse", "Bash", False)):
    if len(tlg[ev]) != 1 or bool(re.search(tlg[ev][0], tool)) != want:
        ok = False
        print(f"FAIL: thread-lineage-gate {ev} matcher {tlg[ev]} {'misses' if want else 'matches'} {tool}")
cbg = {ev: [e.get("matcher", "") for e in data["hooks"].get(ev, [])
            if any("context-budget-gate.py" in h.get("command", "") for h in e.get("hooks", []))]
       for ev in ("PreToolUse", "PostToolUse", "UserPromptSubmit")}
for ev in ("PreToolUse", "PostToolUse"):
    for tool in ("Bash", "Read", "mcp__t3-code__t3_thread_launch", "Agent"):
        if len(cbg[ev]) != 1 or not re.search(cbg[ev][0], tool):
            ok = False
            print(f"FAIL: context-budget-gate {ev} matcher {cbg[ev]} misses {tool}")
if len(cbg["UserPromptSubmit"]) != 1:
    ok = False
    print("FAIL: context-budget-gate is not wired to UserPromptSubmit once")
import re
lmg = [e.get("matcher", "") for e in data["hooks"].get("PreToolUse", [])
       if any("lane-model-gate.py" in h.get("command", "") for h in e.get("hooks", []))]
mgg = [e.get("matcher", "") for e in data["hooks"].get("PreToolUse", [])
       if any("merge-gate.py" in h.get("command", "") for h in e.get("hooks", []))]
for tool, want in (("Bash", True), ("mcp__t3-code__pull_request_merge", True),
                   ("mcp__t3-code__pull_request_read", False), ("Read", False),
                   ("mcp__t3-code__pull_request_merge_x", False)):
    if len(mgg) != 1 or bool(re.search(mgg[0], tool)) != want:
        ok = False
        print(f"FAIL: merge-gate matcher {mgg} {'misses' if want else 'matches'} {tool}")
for tool, want in (("Agent", True), ("Task", True), ("mcp__t3-code__delegate_task", True),
                   ("mcp__t3-code__t3_thread_launch", True),
                   ("mcp__t3-code__create_threads", True), ("TaskCreate", False),
                   ("mcp__t3-code__task_status", False),
                   ("mcp__t3-code__t3_thread_launch_x", False)):
    if len(lmg) != 1 or bool(re.search(lmg[0], tool)) != want:
        ok = False
        print(f"FAIL: lane-model-gate matcher {lmg} {'misses' if want else 'matches'} {tool}")
for c in cmds:
    if "${CLAUDE_PLUGIN_ROOT}/hooks/" not in c:
        ok = False
        print(f"FAIL: command missing plugin-root path: {c}")
    else:
        rel = c.split("${CLAUDE_PLUGIN_ROOT}/hooks/", 1)[1].rstrip('"')
        script = os.path.join(plugin_root, "hooks", rel)
        if not os.path.isfile(script):
            ok = False
            print(f"FAIL: referenced file does not exist: {script}")
sys.exit(0 if ok else 1)
PY
then
  echo "  PASS  hooks.json valid, all 11 commands reference existing files"
else
  echo "  FAIL  hooks.json"
  fail=1
fi
echo

echo "== bash 3.2 portability =="
# The macOS CI job runs these suites under /bin/bash, which is bash 3.2. Bash 3.2 leaks
# the enclosing double-quote state into a $(...) body, so a nested "..." argument's own
# quotes CANCEL the outer quoting: the braces and commas inside it become UNQUOTED and
# the whole word is brace-expanded into several words, silently corrupting the payload
# (and, when a surplus word reaches a command, turning it into `env: {...}: not found`).
# Bash 4+ parses the same line correctly, so this can only be caught statically here.
if python3 - "$HERE"/*.sh <<'PORT'
import sys
bad = []
for path in sys.argv[1:]:
    with open(path, "r", errors="ignore") as fh:
        for ln, line in enumerate(fh, 1):
            if line.lstrip().startswith("#"):   # prose may quote the anti-pattern
                continue
            dq = sq = False; depth = 0; inside = brace = False; i = 0
            while i < len(line):
                c = line[i]
                if sq:
                    if c == "'": sq = False
                    i += 1; continue
                if c == "\\":
                    i += 2; continue
                if c == "'":
                    if not dq: sq = True     # inside "..." a quote is a literal
                    i += 1; continue
                if c == '"':
                    dq = not dq; i += 1; continue
                if c == "$" and line[i+1:i+2] == "(":
                    if depth == 0 and dq: inside, brace = True, False
                    depth += 1; i += 2; continue
                if c == ")" and depth:
                    depth -= 1
                    if depth == 0: inside = False
                    i += 1; continue
                if inside and not dq:
                    if c == "{": brace = True
                    # a brace expansion needs an unquoted ',' (list) or '..' (sequence)
                    elif brace and (c == "," or line[i:i+2] == ".."):
                        bad.append((path, ln, line.rstrip())); brace = False
                i += 1
for path, ln, txt in bad:
    print("FAIL: %s:%d: a $(...) inside double quotes exposes an unquoted '{ , }';" % (path, ln))
    print("      bash 3.2 brace-expands it. Build the payload in a helper function or a")
    print("      variable OUTSIDE double quotes: %s" % txt[:90])
sys.exit(1 if bad else 0)
PORT
then
  echo "  PASS  no bash-3.2 brace-expansion hazards in the test scripts"
else
  echo "  FAIL  bash-3.2 brace-expansion hazard"
  fail=1
fi
echo

SCRUB="$HERE/../../scripts/scrub-check.sh"
if [ -x "$SCRUB" ] || [ -f "$SCRUB" ]; then
  echo "== scrub-check =="
  bash "$SCRUB" "$HERE/.."
  rc=$?
  # scrub-check prints nothing on a clean tree, so say so.
  if [ "$rc" = 0 ]; then echo "scrub-check: ok"; else echo "scrub-check: FAILED (exit $rc)"; fail=1; fi
else
  echo "scrub-check: not present, skipped"
fi

exit "$fail"
