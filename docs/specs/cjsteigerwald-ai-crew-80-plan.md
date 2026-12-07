# cjsteigerwald-ai-crew-80 plan

Tier: Full (agent / skill / command definitions: stages/preflight.md, skills/crew-configure/SKILL.md; more than 3 files (10); diff Full, brief none). Endpoint: one draft PR.
Design: none (no new data type; the config array shape is unchanged). Phases: single phase.
Revision 3: plan-pass round 1 (V1-V6) and round 2 (R1-R7) findings applied (run-state.md Run log, 2026-12-07).

## S1: refuse duplicate interrogate seats in crew-configure and in preflight
- AC: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7
- Files: `harness-skills/bin/crew-configure`, `dev-workflow/skills/pstack-intake/stages/preflight.md`, `harness-skills/.claude-plugin/plugin.json`, `dev-workflow/.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `harness-skills/README.md`, `harness-skills/skills/crew-configure/SKILL.md`
- Tests paths: `harness-skills/tests/test-crew-configure.sh`, `harness-skills/tests/run.sh`, `dev-workflow/tests/run.sh`
- Suggested playbook: bug-fix (a hint; poteto-mode routes)
- Sub-issue: none (single slice); Blocked by: none

Approach:
- `crew-configure` `cmd_set_list`: add a seats-only validation block that runs BEFORE
  `acquire_lock` and `load_base` and only when the key is `intake_interrogate_seats` (V2, R5):
  the existing newline check, then trim and blank-drop (the current jq), then the duplicate
  check, then the existing 2-value check. Every other key keeps today's order exactly
  (`acquire_lock` first), so its exit codes under a held lock or a bad config are unchanged.
  The seats key then locks, loads and writes as today.
  - Duplicate check: name the FIRST value, in input order, that occurs again later (R7), with
    exact string equality on the trimmed values. Print to stderr
    `crew-configure: 'intake_interrogate_seats' has a duplicate entry '<value>'; each seat must be distinct`
    (wording may vary, but it names the key and the value) and exit 2.
  - Declared consequence (R5): for the seats key, an input refusal (duplicate, fewer than 2
    values, newline) now wins over a bad existing config or a held lock, so e.g. a 1-value list
    against a config that is not valid JSON exits 2, not 3. Say so in the header: lines 13-22
    (duplicates refused) and the Safety bullet at line 28 (exit 3 applies once the input is
    valid).
  - Bash 3.2 compatible; no new dependency beyond jq.
- `stages/preflight.md`, the `intake_interrogate_seats` paragraph: add a NEW sentence after the
  existing one that ends "stop and say the key and what it holds; never fall back to the
  sheet." (R2: that sentence stays byte-identical, since `dev-workflow/tests/run.sh:1567` pins
  it). The new sentence says the duplicate check runs after those shape and type checks (V4),
  that two entries equal after trimming leading and trailing whitespace are a duplicate, and
  that preflight then stops naming the entry and never falls back to the sheet. Give the jq,
  e.g. `jq '[.intake_interrogate_seats[] | gsub("^\\s+|\\s+$"; "")] | group_by(.) | map(select(length > 1) | .[0])'`
  printing a non-empty list (sorted order is fine there, R7). Do not change validate.md.
- Docs (AC-7): in `harness-skills/README.md` line 76 and
  `harness-skills/skills/crew-configure/SKILL.md` line 79, change "set 2 or more with `set-list`"
  to say 2 or more distinct values, duplicates refused.
- Version bumps: harness-skills 0.1.6 -> 0.1.7, dev-workflow 0.2.26 -> 0.2.27 in each
  `plugin.json` and in `.claude-plugin/marketplace.json`; move the AC-8 block in
  `dev-workflow/tests/run.sh` (lines 987-1003: the comment, the `== "0.2.26"` checks, the
  `pfail` message AND the `prb_ac_done` label at line 1003 (R4)) to 0.2.27 (V1).
- Test harness: `run_cc` in `harness-skills/tests/test-crew-configure.sh` (line 29) runs
  `"$BASH" "$BIN"` (V3), and `harness-skills/tests/run.sh` lines 44, 47, 57 and 61 run their
  sub-tests with `"$BASH"` instead of a bare `bash` (R1), so `/bin/bash harness-skills/tests/run.sh`
  (the CI macOS command, `.github/workflows/tests.yml:219`) runs crew-configure under 3.2.

### Verification
- Tests: `harness-skills/tests/test-crew-configure.sh`, new cases in the `intake_interrogate_seats (#76)` block:
  - `'a effort=high,a effort=high'` exit 2, stderr contains the key and `a effort=high`, config bytes unchanged.
  - The same input against a config that is not valid JSON exits 2 and leaves its bytes unchanged.
  - `'a , a'` and `'a,b, a'` exit 2 and config unchanged; `'b,a,b,a'` names `b` (first in input order).
  - `'a effort=high,a effort=low'` exit 0 and stored `["a effort=high","a effort=low"]`.
  - Other keys unchanged: with the lock directory held, `set-list org_allowlist x` still exits 1 (could not acquire lock).
  - Interpreter (R3): a `BASH_ENV` probe file that appends `$BASH_VERSION` unconditionally; run one `run_cc` call with it and assert the recorded version equals the suite's own `$BASH_VERSION`. Do NOT assert by printing the suite's `$BASH_VERSION` alone: that passes even when crew-configure ran under PATH bash.
- Tests: `dev-workflow/tests/run.sh`: a `pir_has "AC-6" preflight.md "$PIR_PRE" ...` assert pinning the new duplicate sentence (exact text as written), next to the existing seat asserts (around line 1567, which stays as is); the AC-8 block passes at 0.2.27 and its label says 0.2.27.
- Live check: `T=$(mktemp -d); CREW_CONFIG_FILE=$T/c.json /bin/bash harness-skills/bin/crew-configure set-list intake_interrogate_seats 'a,a'; echo rc=$?; ls -A $T`; pass when rc=2, stderr names `intake_interrogate_seats` and `a`, and `ls -A` prints nothing.
- Live check (malformed): `printf '{not json' > $T/c.json; CREW_CONFIG_FILE=$T/c.json /bin/bash harness-skills/bin/crew-configure set-list intake_interrogate_seats 'a,a'; echo rc=$?`; pass when rc=2 and the stderr line names the duplicate (not "is not valid JSON").
- Live check (both bashes): for each of `bash` and `/bin/bash`, run `harness-skills/tests/run.sh` (the plugin entry CI uses), `harness-skills/tests/test-crew-configure.sh` and `dev-workflow/tests/run.sh`, each to its own log; pass when every run exits 0, each log's last line is its PASSED line, and `! grep -q '^FAIL' <log>` succeeds for each (V5, R6: `grep -c` exits 1 on a 0 count, so never chain it with `&&`).
- Live check (interpreter, CI path): with a `BASH_ENV` probe as above exported, `/bin/bash harness-skills/tests/run.sh`; pass when every recorded crew-configure version is `3.2.57(1)-release`.
- Live check (versions): `jq -r .version harness-skills/.claude-plugin/plugin.json dev-workflow/.claude-plugin/plugin.json` prints `0.1.7` and `0.2.27`; `jq -r '.plugins[] | select(.name=="harness-skills" or .name=="dev-workflow") | "\(.name) \(.version)"' .claude-plugin/marketplace.json` prints the same.
- Live check (docs): `grep -n intake_interrogate_seats harness-skills/README.md harness-skills/skills/crew-configure/SKILL.md`; pass when both rows contain "distinct".
- Perf: n/a: config-time CLI check on a list of a few entries.
- AC map: AC-1: test-crew-configure.sh duplicate and malformed-config cases + live checks (automated command); AC-2: test-crew-configure.sh trim, order and option-distinct cases (automated command); AC-3: run.sh pir_has assert (automated command); AC-4: the both-bashes runs plus the BASH_ENV interpreter checks (automated command); AC-5: the jq version reads (automated command); AC-7: the docs grep (automated command); AC-6: after landing, update both plugins on the owner's machine, then the live check against the installed crew-configure (post-merge).

## Coverage check
intake-coverage: PASS 0 problems
