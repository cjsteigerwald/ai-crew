#!/usr/bin/env bash
# Test runner for the harness-skills plugin. Never touches the real
# ~/.claude.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
PLUGIN_DIR="$(cd "$HERE/.." && pwd)"
SCRUB="$(dirname "$0")/../../scripts/scrub-check.sh"
SCRUB_ALLOW="$(dirname "$0")/../../scripts/scrub-allow.txt"

FAILED=0

# Run one sub-test with its output going straight to the log as it runs (no
# temp file printed afterwards, so CI never sits silent for the length of a
# slow sub-test), then record PASS/FAIL. No pipe, so the exit status is the
# sub-test's own.
run_sub() {
  label="$1"; shift
  if "$@" 2>&1; then
    echo "PASS: $label"
  else
    echo "FAIL: $label"
    FAILED=1
  fi
}

echo "== scrub-check on plugin dir =="
if [ -f "$SCRUB_ALLOW" ]; then
  bash "$SCRUB" --allow "$SCRUB_ALLOW" "$PLUGIN_DIR"
else
  bash "$SCRUB" "$PLUGIN_DIR"
fi
scrub_rc=$?
if [ "$scrub_rc" -eq 0 ]; then
  echo "PASS: scrub-check clean"
elif [ "$scrub_rc" -eq 4 ]; then
  echo "WARN: scrub-check found only dangling-link warnings (exit 4) — not a failure"
else
  echo "FAIL: scrub-check found hits (exit $scrub_rc)"
  FAILED=1
fi

echo "== crew-configure tests =="
run_sub "crew-configure tests" "$BASH" "$HERE/test-crew-configure.sh"

echo "== vendored lib tests =="
run_sub "lib tests (canonical)" "$BASH" "$HERE/../../lib/tests/test-crew-config.sh"

# Also run the same fixture suite against THIS plugin's vendored copy, by
# temporarily pointing the test's LIB resolution at it via a thin wrapper —
# the fixture suite hardcodes ../crew-config.sh relative to itself, so copy
# it next to the vendored file to reuse it verbatim.
VENDOR_TEST_DIR="$(mktemp -d)"
cp "$HERE/../lib/crew-config.sh" "$VENDOR_TEST_DIR/crew-config.sh"
mkdir -p "$VENDOR_TEST_DIR/tests"
cp "$HERE/../../lib/tests/test-crew-config.sh" "$VENDOR_TEST_DIR/tests/test-crew-config.sh"
run_sub "lib tests (vendored copy)" "$BASH" "$VENDOR_TEST_DIR/tests/test-crew-config.sh"
rm -rf "$VENDOR_TEST_DIR"

echo "== ai-crew-update tests =="
run_sub "ai-crew-update tests" "$BASH" "$PLUGIN_DIR/skills/ai-crew-update/test-ai-crew.sh"

echo "== SKILL.md frontmatter lint =="
for f in "$PLUGIN_DIR"/skills/*/SKILL.md; do
  [ -f "$f" ] || continue
  first_line="$(sed -n '1p' "$f")"
  if [ "$first_line" != "---" ]; then
    echo "FAIL: $f does not start with a --- frontmatter block"
    FAILED=1
    continue
  fi
  fm="$(awk '/^---$/{c++; next} c==1{print}' "$f")"
  if echo "$fm" | grep -q '^name:'; then
    :
  else
    echo "FAIL: $f frontmatter missing name:"
    FAILED=1
  fi
  if echo "$fm" | grep -q '^description:'; then
    :
  else
    echo "FAIL: $f frontmatter missing description:"
    FAILED=1
  fi
done
echo "PASS: frontmatter lint complete"

if [ "$FAILED" -ne 0 ]; then
  echo "harness-skills tests: FAILED"
  exit 1
fi
echo "harness-skills tests: PASSED"
exit 0
