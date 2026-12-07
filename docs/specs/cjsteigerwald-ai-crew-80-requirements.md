# cjsteigerwald-ai-crew-80: fix(harness-skills): refuse duplicate interrogate seats in intake_interrogate_seats (B-F7)

## Ticket
| Field | Value |
|---|---|
| Tracker | github |
| Host | github.com |
| Repo / project | cjsteigerwald/ai-crew |
| Id | 80 |
| URL | https://github.com/cjsteigerwald/ai-crew/issues/80 |
| docKey | cjsteigerwald-ai-crew-80 |

## Linked items
| Item | Class | Evidence |
|---|---|---|
| cjsteigerwald/ai-crew#76 | Related | body: "Follow-up from #76 / PR #78 (review finding B-F7, round 2 thermos bug)" |
| cjsteigerwald/ai-crew PR #78 | Related | body: "The owner left it out of #78 on 2026-12-07." (landed as a9d0bb5) |

## Story
As the owner configuring pstack-intake's interrogate seats, I want a seat list with a repeated
entry to be refused, both when `crew-configure` writes it and when preflight reads it, so that
the two-seat minimum always means at least two distinct adversarial reviewers.

## Scope
**In scope**
- `harness-skills/bin/crew-configure` `set-list intake_interrogate_seats`: refuse a list with a
  duplicate entry (exact match after trimming), name the duplicate, leave the config untouched;
  header comment updated to say so.
- `dev-workflow/skills/pstack-intake/stages/preflight.md`: preflight stops when
  `intake_interrogate_seats` holds a duplicate entry (same rule), naming it; never falls back to
  the sheet.
- Tests: `harness-skills/tests/test-crew-configure.sh` (duplicates refused, option-distinct
  seats accepted) and `dev-workflow/tests/run.sh` (preflight wording pinned).
- Version bumps: harness-skills 0.1.6 -> 0.1.7, dev-workflow 0.2.26 -> 0.2.27, in each
  `.claude-plugin/plugin.json` and the root `.claude-plugin/marketplace.json`; the existing
  version pin in `dev-workflow/tests/run.sh` (AC-8 block, lines 987-1003) moves to 0.2.27.
- Docs: the `intake_interrogate_seats` rows in `harness-skills/README.md` (line 76) and
  `harness-skills/skills/crew-configure/SKILL.md` (line 79) say 2 or more DISTINCT values and
  that duplicates are refused.

**Out of scope**
- Duplicate checks for `org_allowlist` and `marketplaces`: owner decision 2026-12-07.
- The t3-pstack model sheet's `interrogate reviewers` line: pstack-intake never edits the sheet.
- `stages/validate.md` **Interrogate seats** wording: unchanged; with duplicates refused upstream,
  "one adversary per entry" already means one per distinct seat.
- Collapsing inner whitespace or treating the same model at different options as a duplicate.

## Constraints
- Tests pass under bash 5 and /bin/bash 3.2 (issue body, Tests line); crew-configure stays
  bash 3.2 compatible (its header, line 4).
- Duplicate = exact string match after trimming leading/trailing whitespace; options
  distinguish seats; inner whitespace is not collapsed.
- Plain release; no flag, no migration.

## Gap table
| # | Row | Rating | Reason |
|---|---|---|---|
| 1 | Goal and problem | Present | issue Problem section; restatement confirmed by owner 2026-12-07 |
| 2 | Users / actors | Present | owner running `crew-configure set-list`; pstack-intake preflight (issue body) |
| 3 | In scope | Present | issue Proposed fix + owner rollout answer (Scope above) |
| 4 | Out of scope | Present | owner answer 2026-12-07 |
| 5 | Acceptance criteria | Present | AC table below, each with exit code or exact wording |
| 6 | Data shapes and interfaces | Present | config array shape unchanged; new refusal (exit 2) on `set-list`; duplicate rule set by owner 2026-12-07 |
| 7 | Non-functional constraints | Present | bash 5 + /bin/bash 3.2 (issue body) |
| 8 | Dependencies and blockers | Present | none; #78 landed (a9d0bb5) |
| 9 | Rollout | Present | version bumps, plain release (owner 2026-12-07) |
| 10 | Verification method | Present | AC table maps each AC |
| 11 | Definition of done | Present | PR landed, plugins updated locally, live refusal check (owner 2026-12-07) |
| 12 | Risks | Present | a hand-edited config holding a duplicate will start stopping preflight: intended. Live config has the key unset (`jq 'has("intake_interrogate_seats")'` -> false, 2026-12-07), so no current run is affected |
| 13 | Contradictions | Present | issue: crew-configure refuses any duplicate vs. preflight "count distinct entries when it checks for at least 2" (both in issue body, Proposed fix). Resolution (owner 2026-12-07): preflight stops on any duplicate, same rule as crew-configure |

## Acceptance criteria
| Id | Text | Disposition | Verification method |
|---|---|---|---|
| AC-1 | Given any config, when `crew-configure set-list intake_interrogate_seats 'a effort=high,a effort=high'` runs, then it exits 2, stderr names the key and the duplicate entry `a effort=high`, and the config file is unchanged | active | automated: `bash harness-skills/tests/test-crew-configure.sh` |
| AC-2 | Duplicates are detected after trimming: `'a , a'` and `'a,b, a'` are refused (exit 2, config unchanged); `'a effort=high,a effort=low'` is accepted (exit 0, both stored) | active | automated: `bash harness-skills/tests/test-crew-configure.sh` |
| AC-3 | `stages/preflight.md` says preflight stops, naming the entry, when `intake_interrogate_seats` holds two entries equal after trimming, and never falls back to the sheet; `dev-workflow/tests/run.sh` pins that sentence | active | automated: `bash dev-workflow/tests/run.sh` |
| AC-4 | Both suites pass under bash 5 and /bin/bash 3.2 | active | automated: `bash` and `/bin/bash` on `harness-skills/tests/test-crew-configure.sh` and `dev-workflow/tests/run.sh` |
| AC-5 | harness-skills is 0.1.7 and dev-workflow is 0.2.27 in their `plugin.json` and in `.claude-plugin/marketplace.json` | active | automated: `jq` reads of the three files |
| AC-7 | The `intake_interrogate_seats` rows in `harness-skills/README.md` and `harness-skills/skills/crew-configure/SKILL.md` say the values must be distinct and duplicates are refused | active | automated: `grep -n intake_interrogate_seats harness-skills/README.md harness-skills/skills/crew-configure/SKILL.md` shows "distinct" in both rows |
| AC-6 | After landing, both plugins are updated on the owner's machine and `crew-configure set-list intake_interrogate_seats a,a` against a throwaway config is refused with exit 2 | active | post-merge |

## Decision log
- Q: Restatement (make the seat list guarantee >=2 distinct reviewers: crew-configure refuses duplicates, preflight catches hand-edited ones) right? -> A: Yes, correct (2026-12-07)
- Q: What makes two seat entries duplicates? -> A: Exact string match after trimming leading/trailing whitespace; options distinguish seats ('a effort=high' != 'a effort=low'); inner whitespace is not collapsed (2026-12-07)
- Q: Contradiction (writer refuses any duplicate; issue's preflight fix only counts distinct) -> A: Preflight stops on any duplicate and names it, same rule as crew-configure; resolves row 13 (2026-12-07)
- Q: Out of scope? -> A: Only intake_interrogate_seats changes; out: duplicate checks for org_allowlist/marketplaces, the t3-pstack model sheet's 'interrogate reviewers' line, validate.md wording (2026-12-07)
- Q: Rollout? -> A: Bump harness-skills 0.1.6 -> 0.1.7 and dev-workflow 0.2.26 -> 0.2.27 in plugin.json + marketplace.json in the same PR; plain release, no flag or migration (2026-12-07)
- Q: Definition of done? -> A: PR lands on main, both plugins updated on the owner's machine, and a live `crew-configure set-list intake_interrogate_seats a,a` on a throwaway config is refused; #80 closes via the PR (2026-12-07)
- Q: Repo owner and who lands the PR? -> A: Ours (cjsteigerwald); this session lands the PR on the owner's explicit OK, after clean reviews and local proof (2026-12-07)

- Q (plan pass V1): run.sh:987-1003 pins dev-workflow 0.2.26; the bump fails the suite. What to do with the pin? -> A: Update the pin to 0.2.27 (2026-12-07)
- Q (plan pass V6): README.md:76 and crew-configure SKILL.md:79 say "set 2 or more"; add to scope? -> A: Add both, say "distinct" and that duplicates are refused; new AC-7 (2026-12-07)

## Approvals
- 2026-12-07: requirements Ready (user OK)
- 2026-12-07: requirements Ready again (user OK) after plan-pass changes V1 + V6 (AC-7)
- 2026-12-07: plan approved (user), plan.md sha256 1f993ef7d644 (revision 3)
