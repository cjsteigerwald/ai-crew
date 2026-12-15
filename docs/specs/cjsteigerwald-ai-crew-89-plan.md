# cjsteigerwald-ai-crew-89 plan

Tier: Full (more than 3 files; ai-crew.sh writes settings.json and CLAUDE.md, and skill definitions change; diff Full, brief none). Endpoint: one draft PR.
Design: none (interface fixed in requirements.md: `claude_md_skip` key, `AI_CREW_CLAUDE_MD_SKIP` env). Phases: single phase.

## S1: reconcile honours a per-plugin CLAUDE.md opt-out, configurable through crew-configure
- AC: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10
- Files: `harness-skills/skills/ai-crew-update/ai-crew.sh`, `harness-skills/bin/crew-configure`, `harness-skills/skills/ai-crew-update/SKILL.md`, `harness-skills/skills/crew-configure/SKILL.md`, `harness-skills/.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`
- Tests paths: `harness-skills/skills/ai-crew-update/test-ai-crew.sh`, `harness-skills/tests/`
- Suggested playbook: feature (a hint; poteto-mode routes)
- Sub-issue: none (single slice); Blocked by: none

Approach (plan-pass findings 1-10 folded in, owner OK 2026-12-14):
- One function `init_claude_md_skip` resolves the skip list once. Key: when `$AI_CREW_CREW_CONFIG` exists, parses as JSON and has `claude_md_skip`, validate it as an array of non-blank strings or `die` naming the key; this runs whether or not the env var is set. An unparseable or keyless config gives an empty key list and never errors here (constraint (a)). List: `AI_CREW_CLAUDE_MD_SKIP` when set (even empty), comma split, each entry trimmed, blanks dropped; else the key's entries.
- Call it at command start, before any install or write: in the dispatcher for `reconcile` (both `""` and `--dry-run`), `update`, `status` and `verify` (`ai-crew.sh` ~:2076-2086), so it runs before reconcile's no-fragment early return (~:1264) and before `update`'s plugin installs.
- Skip at BOTH `md_render` call sites: the reconcile render loop (~:1314-1330) and `recon_scan` (~:1422). In the reconcile loop the skip check sits right after the `[ -f "$mdfrag" ] || continue` line and BEFORE `md_any=1`, printing `claude-md: block <plugin> skipped (opt-out)` and `continue`, so `prev`/`md_final`/`md_any` are not advanced; when every fragment plugin is skipped nothing is written and no backup is made. In `recon_scan` a skipped plugin reports nothing, so `status` reads `reconcile: clean`.
- crew-configure: add `claude_md_skip` to `VALID_ARRAY_KEYS`; `set-list` for it splits on commas, trims, drops blanks, allows one name, refuses an all-blank value (pointing to `unset`); no 2-minimum and no seat-specific rules. `show`/`unset` work as for other array keys; `set claude_md_skip=x` keeps the existing "use set-list" refusal (`tests/test-crew-configure.sh:90` pattern).
- Test isolation: add `AI_CREW_CLAUDE_MD_SKIP` to `mkfix`'s `unset` line (`test-ai-crew.sh:88`).

### Verification
- Tests: `harness-skills/skills/ai-crew-update/test-ai-crew.sh` new cases: (1) key `["alpha"]`, CLAUDE.md without markers, alpha the only fragment plugin -> rc 0, CLAUDE.md `cmp` identical, skipped line printed, no `CLAUDE.md.bak.*` (AC-1); (2) key + stale alpha marker block -> `cmp` identical, no backup; then `status` prints `reconcile: clean` (AC-2); (3) env only -> skipped; env `" beta , alpha "` -> alpha skipped; env set + key set -> env wins; env empty + key -> block rendered (AC-3); (4) no key/no env -> existing expectations unchanged; `unparseable` config + `reconcile` -> rc 0 as today (AC-4); (5) key `"alpha"`, `[1]`, `[""]`, `["  "]` -> `reconcile` non-zero naming `claude_md_skip`, settings.json and CLAUDE.md `cmp` identical; same with no fragment plugins (early-return path); same with env var set; `update` with malformed key -> non-zero before any `plugin update` line in the stub log (AC-5); (6) key `["no-such-plugin"]` -> rc 0, alpha block rendered (AC-6).
- Tests: `harness-skills/tests/test-crew-configure.sh`: `set-list claude_md_skip crew-gates` -> `["crew-gates"]`; `set-list claude_md_skip ' a , ,b '` -> `["a","b"]`; `set-list claude_md_skip ' , '` refused; `show` lists it; `unset` removes it; `set claude_md_skip=x` refused with "use set-list" (AC-7).
- Live check: `bash harness-skills/skills/ai-crew-update/test-ai-crew.sh` and `bash harness-skills/tests/run.sh`; pass when both exit 0 and the first prints `RESULT: <n> passed, 0 failed`; also `AI_CREW_CLAUDE_MD_SKIP=alpha bash harness-skills/skills/ai-crew-update/test-ai-crew.sh` still prints `0 failed` (isolation). `grep -n '"version": "0.1.8"' harness-skills/.claude-plugin/plugin.json` and `grep -n -A2 '"name": "harness-skills"' .claude-plugin/marketplace.json` show 0.1.8 (AC-9).
- Perf: n/a: one jq read per command.
- AC map: AC-1: test-ai-crew.sh case 1 (automated); AC-2: case 2 (automated); AC-3: case 3 (automated); AC-4: case 4 + full suites (automated); AC-5: case 5 (automated); AC-6: case 6 (automated); AC-7: test-crew-configure.sh (automated); AC-8: SKILL.md diff read by owner (manual by user); AC-9: grep on both files (automated); AC-10: owner runs `crew-configure set-list claude_md_skip crew-gates` and a real reconcile, sha256 of ~/.claude/CLAUDE.md unchanged (post-merge)

## Coverage check
intake-coverage: PASS 0 problems
