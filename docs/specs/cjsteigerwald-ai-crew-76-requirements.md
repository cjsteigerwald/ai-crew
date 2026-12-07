# cjsteigerwald-ai-crew-76: pstack-intake: trim review layers for Exempt and Routine, bound conformance re-review

## Ticket
| Field | Value |
|---|---|
| Tracker | github |
| Host | github.com |
| Repo / project | cjsteigerwald/ai-crew |
| Id | 76 |
| URL | https://github.com/cjsteigerwald/ai-crew/issues/76 |
| docKey | cjsteigerwald-ai-crew-76 |

## Linked items
| Item | Class | Evidence |
|---|---|---|
| None | - | issue body links no other item; no comments (snapshot.md) |

## Story
As the owner running pstack-intake, I want step 8 review effort to match the change's tier, so that Exempt and Routine runs stop paying for model reviewers the risk does not need, and fix rounds stop re-reading the whole diff for conformance.

## Scope
**In scope**
- `dev-workflow/skills/pstack-intake/stages/validate.md`: step 8 **Plan conformance** (cold reviewer skipped for Exempt; merged reviewer for Routine; bounded re-review with triggers (a)-(e)), **Review tiers** table and the pstack-minimum / mechanical-change lines (validate.md:110-121), the CI-fix line (validate.md:103) and **Freshness rules** (validate.md:139-146).
- `dev-workflow/skills/pstack-intake/stages/close.md`: the step 11 gate (close.md:7-12) accepts an Exempt script-only conformance row and the Routine merged reviewer's row(s); "always reruns in full" (close.md:12) follows Q3; the `DONE:` `Plan conformance:` line (close.md:99) shows the Exempt and Routine forms.
- `dev-workflow/skills/pstack-intake/template.md`: conformance and review Chain artifacts rows (template.md:109-115), with the least change to the row format.
- `dev-workflow/skills/pstack-intake/scenarios.md`: new Exempt and Routine scenarios and a bounded fix-round scenario; existing lines that say conformance reruns in full (scenarios.md:118, :367-370) follow Q3.
- `dev-workflow/skills/pstack-intake/SKILL.md` and `operations/resume.md` only where they name the conformance reviewer (SKILL.md:74, resume.md:43) and the wording no longer holds.
- `dev-workflow/skills/pstack-intake/stages/implement.md`: the Step 7 prompt Review line runs no diff reviewer for Exempt and Routine (added in step 6 for AC-2; owner re-approval 2026-12-04).
- Interrogate seats (Q6, Q7): `dev-workflow/skills/pstack-intake/stages/plan.md` (plan pass, plan.md:61), `stages/validate.md` (Full row) and `stages/preflight.md` (validate the key): when crew-config array key `intake_interrogate_seats` is set, pstack-intake starts `interrogate`'s adversaries on exactly those entries; unset, on every entry of the sheet's `interrogate reviewers` line (today's behaviour).
- `harness-skills/bin/crew-configure`: accept `set-list intake_interrogate_seats` (VALID_ARRAY_KEYS and a set-list branch); `harness-skills/tests/test-crew-configure.sh`; key docs in `harness-skills/skills/crew-configure/SKILL.md`, `harness-skills/README.md`, `lib/crew-config.example.json`; harness-skills version 0.1.5 -> 0.1.6 (`harness-skills/.claude-plugin/plugin.json:3`, `.claude-plugin/marketplace.json` harness-skills entry).
- `dev-workflow/skills/coordinate-threads/SKILL.md:98`: tier-aware mapping of a pstack-intake child's rows onto the coordinator's review chain (Full as today; Routine: the merged reviewer counts as both passes; Exempt: scripts + verify) (owner, 2026-12-04, plan-pass finding).
- `dev-workflow/README.md:24`: the pstack-intake row's review wording.
- `dev-workflow/tests/run.sh`: phrase asserts for AC-1..4 and AC-6 (Q5) and the version pin.
- Version 0.2.24 -> 0.2.25: `dev-workflow/.claude-plugin/plugin.json:3`, `.claude-plugin/marketplace.json:45`, `dev-workflow/tests/run.sh:987-993`.

**Out of scope**
- Full tier reviewer set and the step 6 plan pass: unchanged except interrogate's seat source (AC-4, AC-6).
- Any t3-pstack file (poteto-mode, interrogate, thermos, arena) and the t3-pstack sheet: never edited (owner constraint). `thermos` keeps its own seat rule.
- The crew-config reader (`lib/crew-config.sh` and its 3 identical plugin copies): no change needed; `crew_config_list` reads a set array key and returns empty when unset.
- The stale installed copy `~/.claude/hooks/crew/bin/crew-configure` (a manual copy, not installed by this repo, older than the repo source): not updated by this PR.
- Step 9 AC verification: unchanged (issue "Unchanged").
- (moved in scope 2026-12-04, owner) `dev-workflow/skills/coordinate-threads/SKILL.md:98`.
- `plan-conformance.sh`, `intake-covers.sh`, `intake-coverage.sh` logic: no change needed; trigger (e) compares script output lines the runner already records.
- Scenario 11 vs Takeover `forwarding` inconsistency (coordinator brief): unrelated to #76; not touched in this PR.

## Constraints
- None beyond current behaviour (Q1).
- Any changed script and `tests/run.sh` stay bash 3.2 compatible; `bash dev-workflow/tests/run.sh` prints PASSED under bash 5 and /bin/bash 3.2.
- Conventional-commit titles (`feat(dev-workflow): ...`); `gh` for this repo runs from under ~/repos/personal (coordinator brief).
- The Routine merged reviewer keeps the cold brief of validate.md:17-28: another model family than the step 7 helpers, only plan.md, amendments.md and the diff file, no requirements doc or chat (Q1 risk 2).

- No edits to t3-pstack files (poteto-mode, interrogate, thermos, arena, any t3-pstack skill or playbook) or to the t3-pstack model sheet `~/.config/t3-pstack/models.md`: we do not own them and an update overwrites them. Seat selection lives only in pstack-intake (dev-workflow, this repo) and the crew config (owner, 2026-12-04).

## Gap table
Step 2 ratings (2026-12-04), sources: issue body (no comments, no linked items).

| # | Row | Rating | Reason |
|---|---|---|---|
| 1 | Goal and problem | Present (restatement confirmed, Q1) | "Why": review layers exceed risk for small changes; cites validate.md:7, :17-28, :114, :119, :139-146 (verified against main 96ac15a) |
| 2 | Users / actors | Present | the pstack-intake runner thread, its step 8 reviewers, a coordinator reading `DONE:` |
| 3 | In scope | Present (Q6/Q7 scope added) | Scope section lists the files (step 4); were implied: validate.md, close.md, template.md rows, scenarios.md, DONE `Plan conformance:` line (close.md:99), resume.md:43 |
| 4 | Out of scope | Present (t3-pstack files, reader lib, installed crew-configure copy excluded) | "Unchanged": Full tier reviewer set; step 9 AC verification |
| 5 | Acceptance criteria | Present (AC-4 reworded, AC-6 added; was Q3 makes AC-3 mechanical; Q4 fixes mechanical Routine) | AC-1..5 given; AC-3 "touches no plan items, scope or amendments" has no deterministic test; AC-2 row format left open |
| 6 | Data shapes / interfaces | Present (crew-config array key `intake_interrogate_seats`; was Scope: rows, close gate, DONE line named; least-change row format per issue) | Chain artifacts conformance/review rows (template.md:112-114), close gate (close.md:7-12), DONE line; issue says "whichever fits the row format with the least change" |
| 7 | Non-functional constraints | Present | Q1: none beyond current behaviour; changed scripts stay bash 3.2 compatible |
| 8 | Dependencies and blockers | Present | none linked; repo gate = version bump (AC-5, coordinator brief) |
| 9 | Rollout / migration / flags | Present | plugin version bump 0.2.24 -> 0.2.25 (AC-5, coordinator brief); plain plugin update |
| 10 | Verification method | Present (Q5: run.sh phrase asserts for AC-1..4; AC-5 run.sh) | was: only AC-5 names a command (`bash dev-workflow/tests/run.sh`); AC-1..4 have none; run.sh asserts nothing on pstack-intake content (scout: grep -ci pstack tests/run.sh = 0) |
| 11 | Definition of done | Present | coordinator brief: stop at draft/ready PR, do not merge; owner merges |
| 12 | Risks | Present | Q1: (1) Exempt mislabel -> tier on actual diff, skill/agent defs are Full; (2) merged reviewer arguing scope -> keeps cold brief; (3) delta conformance misses unbuilt slice -> carries prior per-slice verdicts, full rerun on plan change (Q3) |
| 13 | Contradictions | Present | (a) RESOLVED Q2 (owner): bounded re-review applies to all tiers; AC-4 = "Full tier's reviewer set and plan pass are unchanged". Was: "What" 3 "After fixes (all tiers)" vs AC-4 "Full tier behaviour is unchanged" and "Unchanged: Full tier", both in the issue body; (b) RESOLVED Q3 (owner): delta rerun unless triggers (a)-(e); was: issue "What" 3 vs current validate.md:49-50 "a delta alone cannot show that every slice is built"; (c) RESOLVED (owner, Q1 What 2 + Q4): the merged Routine reviewer replaces interrogate for Routine; was: issue "What" 2 vs validate.md:116 "pstack's minimum ... `interrogate` runs on every feature / bug-fix / refactoring diff" |

Agenda: Q1 restatement (rows 1, 7, 12); Q2 contradiction (a); Q3 full-rerun trigger (rows 5, 13b); Q4 mechanical Routine change (rows 5, 6, 13c); Q5 verification method and scope (rows 3, 10).

## Acceptance criteria
| Id | Text | Disposition | Verification method |
|---|---|---|---|
| AC-1 | Given an Exempt run, when steps 8 and 11 run, then no model reviewer is dispatched: `plan-conformance.sh`, `intake-coverage.sh` and step 9 run, and a script-only conformance row (script PASS, no reviewer verdict) plus the `exempt (<reason>) @<head>` review row satisfy the step 11 gate | active | automated: `bash dev-workflow/tests/run.sh` (phrase asserts on validate.md, close.md, template.md, scenarios.md) |
| AC-2 | Given a Routine run, when step 8 runs, then exactly one model reviewer is dispatched (besides step 9): one cold reviewer from another model family, given plan.md, amendments.md and the diff, reporting correctness findings and per-slice `matches` / `extra` / `missing`; the step 11 gate accepts its row(s). A mechanical Routine change runs that reviewer in conformance-only mode and records review row `exempt (mechanical: <reason>) @<head>` (Q4). `coordinate-threads/SKILL.md` maps a Routine child's merged reviewer, and an Exempt child's scripts + verify, onto the coordinator's review chain by tier | active | automated: `bash dev-workflow/tests/run.sh` (phrase asserts) |
| AC-3 | Given a fix round in any tier, when conformance reruns, then the model reviewer reads only `rowHead..HEAD` with the prior per-slice verdicts and open findings, unless any trigger holds: (a) plan.md sha256 changed, (b) amendments.md sha256 or presence changed, (c) a requirements change, (d) `intake-covers.sh` NOT_ON_BRANCH, (e) a new script FAIL/WARN line; then it reads the full `<base>..HEAD`. `plan-conformance.sh` always runs on the full range | active | automated: `bash dev-workflow/tests/run.sh` (phrase asserts) |
| AC-4 | Full tier's reviewer set (plan `interrogate`; `interrogate` + `thermos` (+ `blast-radius`); separate cold conformance reviewer) and plan pass are unchanged, except where `interrogate`'s seats come from (AC-6) | active | automated: `bash dev-workflow/tests/run.sh` (asserts the Full tier row and plan-pass text) |
| AC-6 | Given crew-config array key `intake_interrogate_seats` set with 2 or more entries, when pstack-intake runs `interrogate` (step 6 plan pass, step 8 Full diff review), then it starts one adversary per listed entry and no others; unset, it uses every entry of the sheet's `interrogate reviewers` line; set with fewer than 2 entries, step 0 stops naming the key. `crew-configure set-list intake_interrogate_seats '<a>,<b>'` stores a 2-element array. No t3-pstack file changes | active | automated: `bash dev-workflow/tests/run.sh` (phrase asserts) and `bash harness-skills/tests/test-crew-configure.sh` |
| AC-5 | scenarios.md gains an Exempt and a Routine scenario showing the new flow; `bash dev-workflow/tests/run.sh` prints PASSED under bash 5 and /bin/bash 3.2; dev-workflow version is 0.2.25 in plugin.json, marketplace.json and the run.sh pin | active | automated: `bash dev-workflow/tests/run.sh` and `/bin/bash dev-workflow/tests/run.sh` |

## Decision log
- Q: who owns the repo, who merges? -> A: ours (personal repo cjsteigerwald/ai-crew); the owner merges, this run stops at the draft/ready PR and does not merge (coordinator brief, 2026-12-04)
- Q1: restatement (Exempt scripts-only; Routine one merged cold reviewer; fix-delta conformance unless plan changes; Full and step 9 unchanged) + constraints + risks -> A: confirmed as written, accepted (coordinator, 2026-12-04); confirmed by owner 2026-12-04
- Q2: does the bounded conformance re-review apply to Full? -> A: yes, all tiers; "Full unchanged" meant reviewer set and plan pass; reword AC-4 to "Full tier's reviewer set and plan pass are unchanged"; full-range rerun whenever a fix changes plan items, scope, assumptions or amendments (coordinator, 2026-12-04); confirmed by owner 2026-12-04
- Q3: how does the runner decide a fix needs a full-range conformance rerun? -> A: option 1, mechanical triggers; full rerun when any holds: (a) plan.md sha256 differs from the plan-pass/Approval record; (b) amendments.md sha256 (or absence) differs from the prior conformance row; (c) a requirements change under Freshness rules; (d) intake-covers.sh returns NOT_ON_BRANCH; (e) the full-range script shows a FAIL/WARN line the prior row did not have. Otherwise the reviewer gets the prior per-slice verdicts, open findings and only rowHead..HEAD, and reports touched slices plus whether each prior `missing` is built; the script always runs on the full range (owner, 2026-12-04)
- Q4: what does a mechanical Routine change run at step 8? -> A: option 1, the merged reviewer in conformance-only mode (one model call, no correctness findings); review row `exempt (mechanical: <reason>) @<head>`, conformance row carries the per-slice verdicts (owner, 2026-12-04)
- Q5: how are AC-1..4 verified? -> A: phrase asserts added to dev-workflow/tests/run.sh (Exempt scripts-only, Routine single merged reviewer, the 5 full-rerun triggers, close gate accepts a script-only row, new scenarios exist); PASSED under bash 5 and /bin/bash 3.2; step 8 reviewers walk the scenarios (owner, 2026-12-04)
- Q: may the change edit poteto*/t3-pstack skills? -> A: no; we do not own them and updates overwrite them (owner, 2026-12-04)
- Q6: where does pstack-intake read its interrogate seats from? -> A: a model list in the crew config (new list key, sheet-format entries, set via crew-configure); pstack-intake starts interrogate's adversaries on exactly those, minimum 2; no t3-pstack file changes (owner, 2026-12-04)
- Q7: seat key unset? -> A: all entries of the sheet's `interrogate reviewers` line, i.e. today's behaviour (owner, 2026-12-04)

## Approvals
- 2026-12-04: requirements Ready (user OK)
- 2026-12-04: requirements reopened (owner): fold configurable interrogate seats into #76; re-approval needed
- 2026-12-04: requirements Ready again (user OK): AC-4 reworded, AC-6 added, implement.md + seat config + harness-skills crew-configure in scope
- 2026-12-05: requirements change (owner): coordinate-threads/SKILL.md:98 added to scope (AC-2); re-approval with the plan
- 2026-12-05: requirements Ready again (user OK, coordinate-threads:98 in scope) and plan approved (user), plan.md sha256 34e4e01f4f29
