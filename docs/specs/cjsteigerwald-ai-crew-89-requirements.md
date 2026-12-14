# cjsteigerwald-ai-crew-89: fix(crew-gates,dev-workflow): reconcile re-appends CLAUDE.md fragment; handoff re-grows MEMORY.md

## Ticket
| Field | Value |
|---|---|
| Tracker | github |
| Host | github.com |
| Repo / project | cjsteigerwald/ai-crew |
| Id | 89 |
| URL | https://github.com/cjsteigerwald/ai-crew/issues/89 |
| docKey | cjsteigerwald-ai-crew-89 |

## Linked items
| Item | Class | Evidence |
|---|---|---|
| owner's private home repo, issue #47 | Related | body: "Found during the always-loaded-context trim in" that issue (name redacted for the repo's scrub-check) |
| cjsteigerwald/ai-crew#91 | Related | same ask as #89 ask 2 (handoff.md:39-40); owner 2026-12-14 moved ask 2 to #91 |

## Story
As a user who has trimmed the crew-gates prose out of my CLAUDE.md, I want `ai-crew reconcile` to leave CLAUDE.md alone for plugins I opt out of, so that the hooks' text does not re-grow my always-loaded context on every reconcile.

## Scope
**In scope**
- `harness-skills/skills/ai-crew-update/ai-crew.sh`: read crew-config key `claude_md_skip` (array of plugin names) and env `AI_CREW_CLAUDE_MD_SKIP` (comma list; when set, even empty, it overrides the key; empty = skip nothing). For a skipped plugin, reconcile does not touch CLAUDE.md (no append, no replace, no removal of an existing block) and prints `claude-md: block <plugin> skipped (opt-out)`.
- Validation: the key is validated once at command start for `reconcile`, `update`, `status` and `verify`, before any plugin install or file write (and before reconcile's no-fragment early return); only a parseable config that has the key is validated; an unknown plugin name is ignored. Env entries are trimmed and blanks dropped. The skip applies at both `md_render` call sites (reconcile and `recon_scan`), placed before `md_any=1`.
- `harness-skills/bin/crew-configure`: `set-list` / `show` / `unset` support `claude_md_skip` as an array key (comma split, trim, drop blanks; one name allowed; an all-blank value is refused, use `unset`). `set claude_md_skip=...` stays refused with the existing "use set-list" message.
- Tests in `harness-skills/skills/ai-crew-update/test-ai-crew.sh` and `harness-skills/tests/test-crew-configure.sh`.
- Docs: ai-crew-update and crew-configure SKILL.md.
- Version bump harness-skills 0.1.7 -> 0.1.8 (plugin.json and marketplace.json).

**Out of scope**
- Shortening `crew-gates/claude-md.fragment.md`: owner chose the opt-out only (2026-12-14).
- The pstack-intake handoff resume-line target (issue ask 2): moved to cjsteigerwald/ai-crew#91 (owner 2026-12-14).
- `coordinate-threads` resume handling: #91.
- `status`/`update`/`verify` dying on a crew config without `.marketplaces` (pre-existing): cjsteigerwald/ai-crew#92 (owner 2026-12-14).

## Constraints
- (a) No key and no env var: reconcile output and written CLAUDE.md byte-identical to current behaviour.
- (b) Malformed `claude_md_skip` (not an array, or a non-string or blank entry) in a parseable config: `reconcile`, `update`, `status`, `verify` exit non-zero naming the key before any install or write; settings.json and CLAUDE.md unchanged. Applies whether or not the env var is set. An unparseable or keyless config means no skip, as today.
- (c) A listed name that matches no installed plugin is ignored.
- (d) `crew-configure set-list` / `show` / `unset` learn the key so the user never hand-edits config.json.

## Gap table
| # | Row | Rating | Reason |
|---|---|---|---|
| 1 | Goal and problem | Present | restatement confirmed by owner 2026-12-14 |
| 2 | Users / actors | Present | body: a user who runs `reconcile` after trimming CLAUDE.md |
| 3 | In scope | Present | opt-out key chosen (owner 2026-12-14) |
| 4 | Out of scope | Present | short fragment dropped; ask 2 moved to #91 (owner 2026-12-14) |
| 5 | Acceptance criteria | Present | AC-1..AC-10 accepted (owner 2026-12-14) |
| 6 | Data shapes / interfaces | Present | `claude_md_skip` key + `AI_CREW_CLAUDE_MD_SKIP` env (owner 2026-12-14) |
| 7 | Non-functional constraints | Present | (a)-(d) adopted (owner 2026-12-14); fragment unchanged, so its non-hook rules are unaffected |
| 8 | Dependencies and blockers | Present | none (owner 2026-12-14) |
| 9 | Rollout / migration | Present | harness-skills 0.1.8 bump, plain release, no flag/migration (owner 2026-12-14) |
| 10 | Verification method | Present | per AC below |
| 11 | Definition of done | Present | PR merged; AC-10 post-merge check by owner |
| 12 | Risks | Present | opted-out user gets no future fragment updates; accepted, the skip line is the reminder (owner 2026-12-14) |
| 13 | Contradictions | Present | issue cites ai-crew.sh:963-981 (0.1.7); main @7df5b1b has md_render at :967-1000: line drift only |

## Acceptance criteria
| Id | Text | Disposition | Verification method |
|---|---|---|---|
| AC-1 | Given `claude_md_skip: ["crew-gates"]` and a CLAUDE.md without crew-gates markers, when `reconcile` runs, then CLAUDE.md is byte-identical and the output has `claude-md: block crew-gates skipped (opt-out)` | active | automated: `harness-skills/skills/ai-crew-update/test-ai-crew.sh` |
| AC-2 | Given the same key and a CLAUDE.md with a crew-gates marker block whose text differs from the fragment, when `reconcile` runs, then the file is byte-identical (block neither replaced nor removed) | active | automated: test-ai-crew.sh |
| AC-3 | Given `AI_CREW_CLAUDE_MD_SKIP=crew-gates` and no key, the block is skipped; given the env var set (even empty) and the key set, the env var wins (empty = skip nothing) | active | automated: test-ai-crew.sh |
| AC-4 | Given no key and no env var, reconcile output and written CLAUDE.md are byte-identical to current behaviour, and the existing suites pass | active | automated: test-ai-crew.sh + `harness-skills/tests/run.sh` |
| AC-5 | Given a parseable config with a malformed `claude_md_skip` (not an array, or a non-string or blank entry), with or without the env var set, `reconcile` (including when no plugin has a fragment) and `update` exit non-zero naming the key before any plugin install or write, leaving settings.json and CLAUDE.md unchanged; an unparseable config with no env var behaves as today | active | automated: test-ai-crew.sh |
| AC-6 | Given a listed name that matches no installed plugin, reconcile does not error and other plugins render as before | active | automated: test-ai-crew.sh |
| AC-7 | `crew-configure set-list claude_md_skip crew-gates` writes `["crew-gates"]` (comma split, trim, drop blanks; one name allowed); `show` lists it; `unset` removes it; an all-blank value is refused; `set claude_md_skip=x` is refused pointing to set-list | active | automated: `harness-skills/tests/test-crew-configure.sh` |
| AC-8 | ai-crew-update and crew-configure SKILL.md document the key and the env var | active | manual by user (PR review) |
| AC-9 | harness-skills version is 0.1.8 in `harness-skills/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` | active | automated: `grep -n '"version": "0.1.8"'` on both files |
| AC-10 | After merge: update harness-skills, `crew-configure set-list claude_md_skip crew-gates`, real `reconcile` prints the skipped line and `~/.claude/CLAUDE.md` sha256 is unchanged | active | post-merge (owner) |

## Decision log
- Q: ai-crew not in home index, clone outside workspace_root; writable, use it? -> A: yes, use ~/repos/personal/ai-crew (2026-12-14)
- Q: #89 ask 2 duplicates #91; split? -> A: move ask 2 to #91; #89 = CLAUDE.md fragment only (2026-12-14)
- Q: restatement (reconcile stops re-adding the 11 KB crew-gates prose to a trimmed CLAUDE.md) -> A: confirmed (2026-12-14)
- Q: fix shape -> A: opt-out key (crew-config key plus env override) makes reconcile skip the CLAUDE.md block; fragment unchanged for others (2026-12-14)
- Q: opt-out interface -> A: crew-config key `claude_md_skip` (array of plugin names) plus env `AI_CREW_CLAUDE_MD_SKIP` (comma list, overrides key); skipped plugin = CLAUDE.md untouched, even an existing marker block; prints `claude-md: block <plugin> skipped (opt-out)` (2026-12-14)
- Q: constraints -> A: (a) no key/env = byte-identical to today; (b) malformed key stops reconcile before any write; (c) unknown plugin name ignored; (d) `crew-configure set` learns the key (2026-12-14)
- Q: rollout and done -> A: harness-skills 0.1.8 bump, plain release; done = merged + AC-10 post-merge check (2026-12-14)
- Q: draft AC-1..AC-10, risk, dependencies -> A: accept all (2026-12-14)
- Q: plan-pass findings 1-10 (crew-configure has no get/list; set refuses arrays; seats 2-minimum; validation placement; skip before md_any=1; recon_scan skip; unparseable config; mkfix unset; env trim; env+malformed key) -> A: accept all fixes; AC-5/7/10 and (b)/(d) amended (2026-12-14)
- Q: finding 11 (pre-existing: status/update/verify die without .marketplaces; owner's config lacks it) -> A: new issue, out of #89 -> filed cjsteigerwald/ai-crew#92 (2026-12-14)
- Q: repo owner / who merges -> A: repo is ours (cjsteigerwald/ai-crew); this session merges after owner OK (2026-12-14)

## Approvals
- 2026-12-14: requirements Ready (user OK)
- 2026-12-14: AC-5, AC-7, AC-10 and constraints (b), (d) amended from plan-pass findings 1-10 (user OK)
- 2026-12-14: plan approved (user), plan.md sha256 3f5f75724b09
