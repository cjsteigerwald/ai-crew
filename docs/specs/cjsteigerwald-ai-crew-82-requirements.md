# cjsteigerwald-ai-crew-82: pstack-intake: other stages treat hasPendingChildRuns without the #79 stall remedy

## Ticket
| Field | Value |
|---|---|
| Tracker | github |
| Host | github.com |
| Repo / project | cjsteigerwald/ai-crew |
| Id | 82 |
| URL | https://github.com/cjsteigerwald/ai-crew/issues/82 |
| docKey | cjsteigerwald-ai-crew-82 |

## Linked items
| Item | Class | Evidence |
|---|---|---|
| cjsteigerwald/ai-crew#79 | Related | "Follow-up from #79 / PR #81" (issue body); #79's **Helper wait** stall check is the remedy reused here |
| cjsteigerwald/ai-crew#81 | Related | PR that merged #79 as e1623c5; source of the fresh-verifier informational finding |

## Story
As the owner running pstack-intake (directly or as a coordinator's child), I want the post-merge
cleanup, Freshness helper cancel, Cancel and Stale lock steps to recognise the #79 stall (a
completed child T3 still holds through a blank-prompt runCount-0 subagent), so that such a child
no longer blocks cleanup, cancellation, freshness reruns or a lock takeover forever.

## Scope
**In scope**
- `dev-workflow/skills/pstack-intake/stages/close.md` step 12 eligibility **Running** rule (line 44 @e1623c5).
- `dev-workflow/skills/pstack-intake/stages/validate.md` Freshness helper-cancel confirm (line 247).
- `dev-workflow/skills/pstack-intake/operations/interruption.md` **Cancel** confirm (line 19).
- `dev-workflow/skills/pstack-intake/operations/ownership.md` **Stale lock** step 2 check (`task_status` -> `t3_thread_read`), live-task rule (line 62) and on-yes list (settle stalls before `move-stale`).
- `dev-workflow/skills/pstack-intake/scenarios.md` lines 85, 178, 283, 284, 285 updated to the same behaviour.
- `dev-workflow/tests/run.sh` assertions for all of the above, and its existing version pin (987-1003) moved to 0.2.27.
- dev-workflow version 0.2.26 -> 0.2.27 in `dev-workflow/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`.

**Out of scope**
- `dev-workflow/skills/coordinate-threads/SKILL.md`: already carries the #79 wake rules (sections 2-3).
- `stages/implement.md` and pstack-intake `SKILL.md`: already point at **Helper wait** (implement.md:35, :43-49).
- Changing the **Helper wait** rule itself, or T3's `hasPendingChildRuns` semantics.
- Installing 0.2.27 on the owner's machine (owner's call after merge).

## Constraints
- Non-functional: none beyond current behaviour (skill prose and a bash test; no runtime code).
- Each changed line reuses the **Helper wait** definition by pointer; it does not restate a weaker or different stall test.
- A true in-progress descendant run, `pendingRequestCount` above 0, or an inspection that could not complete stays blocking/kept, as Helper wait says.
- Repo: conventional-commit PR title; `gh` only from under ~/repos/personal; owner merges.

## Gap table
| # | Row | Rating | Reason |
|---|---|---|---|
| 1 | Goal | Present | restatement confirmed by owner 2026-12-07 |
| 2 | Actors | Present | intake thread, coordinator children, T3 `delegate_task` helpers (issue body) |
| 3 | In scope | Present | issue body + owner answer (scenarios.md included) 2026-12-07 |
| 4 | Out of scope | Present | owner answer 2026-12-07; listed above |
| 5 | AC | Present | AC-1..AC-6 accepted by owner; AC-7 from version answer |
| 6 | Interfaces | Present | skill prose in 5 files, run.sh, plugin/marketplace version |
| 7 | Non-functional | Present | "none beyond current behaviour" (confirmed with this doc's approval) |
| 8 | Dependencies | Present | #79 merged e1623c5; no other blocker |
| 9 | Rollout | Present | bump to 0.2.27 in this PR (owner 2026-12-07) |
| 10 | Verification | Present | AC table below |
| 11 | Definition of done | Present | draft PR -> reviews + verify pass -> ready; owner merges; #82 closed by the PR |
| 12 | Risks | Present | Stale lock may cancel a task recorded by another thread: only after the owner's takeover yes (AC-4). Over-eager stall match: mitigated by pointing at Helper wait's full check (t3_thread_read of descendants) |
| 13 | Contradictions | Present | none; issue line numbers match e1623c5 |

## Acceptance criteria
| Id | Text | Disposition | Verification method |
|---|---|---|---|
| AC-1 | Given step 12 builds its eligibility set, when an entry's task is not terminal or shows `hasPendingChildRuns`, then close.md's **Running** line applies the **Helper wait** stall check: a stall is read, `task_cancel`ed and confirmed terminal and is then not kept as **Running**; a descendant run in progress, `pendingRequestCount` above 0, or an incomplete inspection still keeps it Running | active | automated: `bash dev-workflow/tests/run.sh` (assertion on close.md) |
| AC-2 | Given a Freshness invalidation past step 7, when helpers are cancelled, then validate.md's "terminal, no `hasPendingChildRuns`" confirm hands a stall to **Helper wait**, so the confirm passes once the task is terminal | active | automated: `bash dev-workflow/tests/run.sh` (assertion on validate.md) |
| AC-3 | Given **Cancel**, when helpers are cancelled, then interruption.md's confirm treats a stall as AC-2 does | active | automated: `bash dev-workflow/tests/run.sh` (assertion on interruption.md) |
| AC-4 | Given **Stale lock**, U checks each uncovered dispatched task by reading its child thread with `t3_thread_read` (task id `node:delegated-task:<x>` -> thread `thread:delegated-task:<x>`), not with `task_status`, and applies the **Helper wait** stall test. A stall (latest run completed, only blank-prompt runCount-0 subagents pending, `pendingRequestCount` 0) does not count as live, whether it reads as not terminal or as `hasPendingChildRuns`; the takeover question lists each stall, and on yes U settles each stalled child thread (`t3_thread_organize` settle) before `move-stale`; U never `task_cancel`s T's tasks. An active run on T, a descendant run in progress, `pendingRequestCount` above 0, or an inspection U could not complete still stops | active | automated: `bash dev-workflow/tests/run.sh` (assertions on ownership.md) |
| AC-5 | scenarios.md lines 85, 178, 283, 284 and 285 (@e1623c5) describe the AC-1..AC-4 behaviour | active | automated: `bash dev-workflow/tests/run.sh` (assertions on scenarios.md) |
| AC-6 | `dev-workflow/tests/run.sh` pins, per rule line (close.md **Running** line, validate.md and interruption.md confirm sentences, ownership.md live-task and on-yes sentences, each scenarios.md line), the whole sentence carrying the stall exemption and its still-blocking conditions (as the #79 block's `sw_has` does), and fails on the bare blocking rule; `bash dev-workflow/tests/run.sh` exits 0 with no `^FAIL` line, and each of these mutations makes it fail naming the file: the pointer removed, the exemption reversed (a stall still blocks), the still-blocking conditions removed | active | automated: `bash dev-workflow/tests/run.sh` + the mutation checks |
| AC-7 | dev-workflow version is 0.2.27 in `dev-workflow/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`, and run.sh's existing version assertion (run.sh:987-1003 @e1623c5) checks 0.2.27 with its equality check kept | active | automated: `jq -r .version dev-workflow/.claude-plugin/plugin.json` and the marketplace entry -> `0.2.27`; `bash dev-workflow/tests/run.sh` exit 0 |

## Decision log
- Q: restatement of goal (4 steps adopt #79 Helper wait stall check; run.sh guards it) -> A: yes, correct (2026-12-07)
- Q: include scenarios.md lines 85/178/284? -> A: include scenarios.md; coordinate-threads out of scope (2026-12-07)
- Q: Stale lock treatment of a stall -> A: not live; listed in the takeover question and cancelled on yes (2026-12-07)
- Q: accept draft AC-1..AC-6 -> A: accept all (2026-12-07)
- Q: version bump -> A: bump to 0.2.27 in this PR (2026-12-07)
- Q: repo owner / who merges -> A: owner's repo (cjsteigerwald); owner merges; this session marks ready and stops (2026-12-07)
- Q (plan pass F-F1: cross-thread task_status returns task_not_found): AC-4 stall handling -> A: read via t3_thread_read, a stall is not live, settle it on yes, no cancel; replaces step 2's cross-thread task_status (2026-12-07; supersedes the earlier "cancel on yes")
- Q (plan pass F-O2: a stall reads as not terminal): widen AC-1..AC-5 to the "not terminal" clause and add scenarios.md:283, :285 -> A: widen (2026-12-07)
- AC-6/AC-7 sharpened from plan-pass findings F-A1/F-A2 (sentence pins, mutation set, version pin) (2026-12-07)

## Approvals
- 2026-12-07: requirements Ready (user OK)
- 2026-12-07: requirements Ready again after plan-pass amendment (user OK)
- 2026-12-07: plan approved (user), plan.md sha256 0f27c6f4c488
