# cjsteigerwald-ai-crew-85: pstack-intake: follow-ups deferred from #82 (4 low findings, R2, live cross-thread settle)

## Ticket
| Field | Value |
|---|---|
| Tracker | github |
| Host | github.com |
| Repo / project | cjsteigerwald/ai-crew |
| Id | 85 |
| URL | https://github.com/cjsteigerwald/ai-crew/issues/85 |
| docKey | cjsteigerwald-ai-crew-85 |

## Linked items
| Item | Class | Evidence |
|---|---|---|
| cjsteigerwald/ai-crew#82 | Related | body: "Follow-up to #82 (PR #83)" |
| cjsteigerwald/ai-crew#83 | Related | body: "Refs #82, #83" (merged PR; main 6264d40) |

## Story
As the owner running pstack-intake, I want #82's deferred low findings (L1-L4) and plan item R2 fixed in the skill text, so that the edge cases they leave undefined or noisy are specified and every existing test pin still passes.

## Scope
**In scope** (all under `dev-workflow/skills/pstack-intake/`, plus pins in `dev-workflow/tests/run.sh` and the version bump)
- L1: `operations/ownership.md` **Another owner's task**: an `in-thread` dispatch line with no `owner | claimed gen <n>` line above it is not live.
- L2: remove the doubled period at `stages/validate.md:244` and `operations/interruption.md:17`.
- L3: `operations/ownership.md` **Release** keep-lock list gains resume.md's interrupted-run held stop; that stop in `operations/resume.md` says a coordinator's child sends it as `OWNER QUESTION:` (validate.md's clause).
- L4: `operations/resume.md` item 1: when the blocked trigger is `refetch diff`, rewrite the snapshot after the helper confirm passes, before the refetch.
- R2: `operations/resume.md` item 1 names the re-check of another owner's live task that ownership.md O14 implies.
- dev-workflow version bump 0.2.28 -> 0.2.29.

**Out of scope**
- Live test of settling another thread's stalled child cross-thread from a top-level thread: named as a known limit in the PR body only (owner, 2026-12-08).
- #82's other known limits (close.md step 12 item 7, poteto-mode pause-safely/session-pickup, coordinate-threads drain check, ownership.md:92 last-step-6 match, implement.md:35 ledger task_status, clientRequestId lines, never-existing ids): stay known limits from #83, no new issue (owner, 2026-12-08).
- Post-merge plugin update/install: owner's call.

## Constraints
- Non-functional: none beyond current behaviour; text-only skill edits, no script changes.
- Existing substring pins (incl. V2, I1, O14 in `dev-workflow/tests/run.sh`) keep passing.
- Owner rules: reviews and writes at medium effort or lower; no Fable unless named; gh only from under ~/repos/personal; no PR ready or merge without the owner's word; never kill processes by pattern; never edit settings.json.

## Gap table
| # | Row | Rating | Reason |
|---|---|---|---|
| 1 | Goal and problem | Present | restatement confirmed by owner 2026-12-08 (Decision log) |
| 2 | Users / actors | Present | body: runner threads, coordinator child (`OWNER QUESTION:`), top-level vs delegated threads |
| 3 | In scope | Present | body L1-L4, R2; live-settle item resolved to known limit (owner 2026-12-08) |
| 4 | Out of scope | Present | owner 2026-12-08: #82's other known limits out, no new issue |
| 5 | Acceptance criteria | Present | AC-1..AC-7 accepted by owner 2026-12-08 |
| 6 | Data shapes / interfaces | Present | files and lines named; checked on main 6264d40: validate.md:244 and interruption.md:17 end in `..`; ownership.md:50 keep-lock list lacks resume's held stop; pins V2/I1/O14 at dev-workflow/tests/run.sh:1704,1716,1685 |
| 7 | Non-functional constraints | Present | none beyond current behaviour (owner 2026-12-08) |
| 8 | Dependencies / blockers | Present | #83 merged, main 6264d40 (git rev-parse origin/main) |
| 9 | Rollout / migration / flags | Present | bump to 0.2.29; install owner's call (owner 2026-12-08) |
| 10 | Verification method | Present | AC table: all automated |
| 11 | Definition of done | Present | owner 2026-12-08: draft PR passing AC-1..AC-7; owner marks ready and merges; `Closes #85`; step 12 cleanup |
| 12 | Risks | Present | reworded sentence breaks a pin or meaning; mitigation AC-6 + Full review chain (owner 2026-12-08) |
| 13 | Contradictions | Present | none found between body and the #82 run docs |

## Acceptance criteria
| Id | Text | Disposition | Verification method |
|---|---|---|---|
| AC-1 | Given `operations/ownership.md` **Another owner's task**, when a Run log `in-thread` dispatch line has no `owner \| claimed gen <n>` line above it, then the text says that line is not live | active | automated: new pin in `bash dev-workflow/tests/run.sh` passes |
| AC-2 | `stages/validate.md` (step-10 cancel sentence, was :244) and `operations/interruption.md:17` each end that sentence with one period, and pins V2 and I1 still pass | active | automated: `grep -nE '\)\.\.|cancelled\.\.' dev-workflow/skills/pstack-intake/stages/validate.md dev-workflow/skills/pstack-intake/operations/interruption.md` prints nothing; `bash dev-workflow/tests/run.sh` passes |
| AC-3 | `operations/ownership.md` **Release** lists resume.md's interrupted-run held stop among the stops that keep the lock, and that held stop in `operations/resume.md` says a coordinator's child sends it as `OWNER QUESTION:` (validate.md's clause) | active | automated: new pins pass |
| AC-4 | Given resume.md item 1 with a held `freshness \| requirements change blocked by` line whose trigger is `refetch diff`, when the helper confirm passes, then the snapshot is rewritten before the refetch, so the change is not logged as a second Freshness | active | automated: new pin passes |
| AC-5 | `operations/resume.md` item 1 names the re-check of another owner's live task per **Another owner's task**, matching ownership.md O14 ("Freshness at the next Resume (resume.md item 1)") | active | automated: new pin passes |
| AC-6 | `bash dev-workflow/tests/run.sh` passes on the PR head, all existing pins included | active | automated: `bash dev-workflow/tests/run.sh` |
| AC-7 | The PR body names the cross-thread settle of another thread's stalled child as a known limit (not verified live) | active | automated: read back the PR body |

## Decision log
- Q: restatement (fix L1-L4 and R2 in pstack-intake skill text, keep every test pin passing; cross-thread settle handled separately) correct? -> A: Correct (2026-12-08)
- Q: "Untested live" cross-thread settle deliverable? -> A: Known limit only: no live test; named as a known limit in the PR body (2026-12-08)
- Q: #82's other known limits (close.md item 7, pause-safely/session-pickup, coordinate-threads drain, ownership.md:92, implement.md:35, clientRequestId, never-existing ids)? -> A: Out of scope; stay known limits from #83, no new issue (2026-12-08)
- Q: draft AC-1..AC-7 (L1-L4, R2, run.sh passes, settle named as known limit in PR body)? -> A: Accept all (2026-12-08)
- Q: rollout? -> A: PR bumps dev-workflow to 0.2.29; post-merge update/install is the owner's call (2026-12-08)
- Q: done/ownership? -> A: repo is ours; owner merges; done = one draft PR passing AC-1..AC-7, ready+merge only on owner's word, `Closes #85`, step 12 cleanup (2026-12-08)
- Q: NFR none beyond current; risk = pin/meaning break, mitigated by AC-6 + Full review chain? -> A: Accept both (2026-12-08)

## Approvals
- 2026-12-08: requirements Ready (user OK)
- 2026-12-08: plan approved (user), plan.md sha256 812f287f1042
