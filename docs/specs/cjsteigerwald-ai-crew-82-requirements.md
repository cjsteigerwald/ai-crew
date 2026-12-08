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
- (amendment 2, step 8 X1/M2/S4/L2/F-F2) `dev-workflow/skills/pstack-intake/operations/resume.md` status block (line 44-45 @c4df786) and interrupted-run rule (lines 51-55 @c4df786); one shared **Another owner's task** rule in `operations/ownership.md` that close.md **Running**, validate.md Freshness, interruption.md **Cancel** and resume.md point at; scenarios.md scenario 4 (lines 84-88 @c4df786) and scenario 13 (lines 289-296 @c4df786).
- (amendment 3, plan pass rev2) the blanket cancel sentences validate.md:245-246 and interruption.md:17-18, and interruption.md:30-31 ("nothing is pending"), all @c4df786; validate.md Freshness held stop for a blocked requirements change and its resume.md item 1 trigger; ownership.md **Takeover** drain override (ownership.md:106 @c4df786); pstack-intake `SKILL.md` refused-skip sentence (SKILL.md:182-183 @c4df786); scenarios.md scenario 3 (lines 62-63 @c4df786) and scenario 22 (lines 528-529 @c4df786); the `docs/specs/cjsteigerwald-ai-crew-82-{requirements,plan}.md` copies.
- `dev-workflow/tests/run.sh` assertions for all of the above, and its existing version pin (987-1003 @e1623c5) moved to 0.2.28.
- (amendment 5) dev-workflow version 0.2.27 -> 0.2.28 in `dev-workflow/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`; origin/main d2be8ab is merged into the branch, never rebased or force-pushed (owner D3 2026-12-08; ai-crew#80 / PR #84 already took 0.2.27).

**Out of scope**
- `dev-workflow/skills/coordinate-threads/SKILL.md`: its old-thread drain check ("`task_status` shows no `delegate_task` child still running") is a cross-thread call; pstack-intake overrides it at ownership.md:106 in this PR; fixing coordinate-threads itself is a follow-up issue (owner D-b, 2026-12-07).
- `stages/implement.md`: already points at **Helper wait** (implement.md:35, :43-49). pstack-intake `SKILL.md` other than the refused-skip sentence, and its completion-line kind (SKILL.md:228 `step <n>` is kept; completion lines use it).
- close.md step 12 item 7 (a settled stall may never read idle before `t3-delete-thread`) and t3-pstack poteto-mode's `pause-safely`/`session-pickup` playbooks: follow-ups, named as known limits in the PR.
- Changing the **Helper wait** rule itself, or T3's `hasPendingChildRuns` semantics.
- Installing 0.2.28 on the owner's machine (owner's call after merge).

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
| 3 | In scope | Present | issue body + owner answer (scenarios.md included) 2026-12-07; amendment 3 (owner D-a, D-b 2026-12-07) |
| 4 | Out of scope | Present | owner answer 2026-12-07; amendment 3 corrected the SKILL.md reason; listed above |
| 5 | AC | Present | AC-1..AC-6 accepted by owner; AC-7 from version answer; amendment 2 (AC-1..6 amended, AC-8 added) approved; amendment 3 (AC-1..6, AC-8 amended from plan pass rev2 dispositions) approved; amendment 4 (AC-8 re-check clause + Line shapes, plan pass rev3 dispositions) approved; amendment 5 (AC-7 0.2.28 after #80 took 0.2.27) approved |
| 6 | Interfaces | Present | skill prose in 5 files, run.sh, plugin/marketplace version |
| 7 | Non-functional | Present | "none beyond current behaviour" (confirmed with this doc's approval) |
| 8 | Dependencies | Present | #79 merged e1623c5; #80 (PR #84) merged d2be8ab, overlaps version files and run.sh: merge main in (amendment 5, D3); no other blocker |
| 9 | Rollout | Present | bump to 0.2.28 in this PR (owner 2026-12-07, amendment 5; was 0.2.27) |
| 10 | Verification | Present | AC table below |
| 11 | Definition of done | Present | draft PR -> reviews + verify pass -> ready; owner merges; #82 closed by the PR |
| 12 | Risks | Present | A thread never cancels another owner's task; it settles a confirmed stall only (AC-4, AC-8). Over-eager stall match: mitigated by pointing at Helper wait's full check (t3_thread_read of descendants). Unverified live: settling another thread's stalled child from a top-level thread, and whether that clears or wakes the old owner (step 8 open questions); no rule depends on it (settle is best effort, the completion line and the coverage skip stop repeats), and the PR body says so |
| 13 | Contradictions | Present | none; issue line numbers match e1623c5 |

## Acceptance criteria
| Id | Text | Disposition | Verification method |
|---|---|---|---|
| AC-1 | Given step 12 builds its eligibility set, when an entry's task is not terminal or shows `hasPendingChildRuns`, then close.md's **Running** line applies the **Helper wait** stall check: a stall the Run log attributes to this thread (AC-8 attribution) is read, `task_cancel`ed and confirmed terminal and is then not kept as **Running**; another owner's task (AC-8) is handled per **Another owner's task**: a settled stall, a not-found thread or a completed task is not kept Running, a live one keeps it Running; a task a completion line already covers is skipped; a descendant run in progress, `pendingRequestCount` above 0, or an incomplete inspection still keeps it Running | active | automated: `bash dev-workflow/tests/run.sh` (assertion on close.md) |
| AC-2 | Given a Freshness invalidation past step 7, validate.md's initial cancel (validate.md:245-246 @c4df786) cancels only this thread's tasks, and its "terminal, no `hasPendingChildRuns`" confirm hands a stall to **Helper wait**, so the confirm passes once the task is terminal; another owner's task is handled per **Another owner's task** (AC-8); a task that still blocks stops the requirements change before `requirements.md`'s AC or the plan change: the run logs `freshness \| requirements change blocked by <task ids> \| head <sha> \|` and reports each task; the stop is a held stop (lock kept, not a terminal stop); the snapshot is not rewritten until the confirm passes; Resume item 1 reruns the confirm while that line has no later `freshness \| helpers cancelled` line (L2, H8) | active | automated: `bash dev-workflow/tests/run.sh` (assertions on validate.md and resume.md) |
| AC-3 | Given **Cancel**, interruption.md's cancel sentence (interruption.md:17-18 @c4df786) cancels only this thread's tasks, and its confirm treats a stall as AC-2 does and handles another owner's task per **Another owner's task** (AC-8); a task that still blocks does not stop Cancel: it is named as pending work in the report; the "nothing is pending" sentence (interruption.md:30-31 @c4df786) says it only when no task blocks (L2, N1) | active | automated: `bash dev-workflow/tests/run.sh` (assertions on interruption.md) |
| AC-4 | Given **Stale lock**, U checks each uncovered dispatched task by reading its child thread with `t3_thread_read` (task id `node:delegated-task:<x>` -> thread `thread:delegated-task:<x>`), not with `task_status`, and applies **Another owner's task** (AC-8). A stall (latest run completed, only blank-prompt runCount-0 subagents pending, `pendingRequestCount` 0) does not count as live, whether it reads as not terminal or as `hasPendingChildRuns`; a well-formed id whose read returns `thread_not_found` has no run and is not live (M2); a completed task is not live. The takeover question lists each stall and each not-found thread. On yes, in this order: 1. settle each stalled child thread (`t3_thread_organize` settle); 2. `move-stale`; 3. **Claim**, then log `stale lock moved` and one completion line (AC-8 format) per settled stall and per not-found thread, so later stages treat those dispatch lines as covered; when `move-stale` exits 3, U writes nothing. U never `task_status`es or `task_cancel`s T's tasks. An active run on T, a descendant run in progress, `pendingRequestCount` above 0, or any other read error or incomplete inspection still stops; on anything but yes U stops (S4) | active | automated: `bash dev-workflow/tests/run.sh` (assertions on ownership.md) |
| AC-5 | scenarios.md lines 85, 178, 283, 284 and 285 (@e1623c5), scenario 3 (lines 62-63 @c4df786: the cancel limited to this thread's tasks per AC-2 and placed before "reopen rows"), scenario 4 (84-88 @c4df786), scenario 13 (289-296 @c4df786) and scenario 22 (lines 528-529 @c4df786) describe the AC-1..AC-4 and AC-8 behaviour, including scenario 13's not-found case and scenario 4's split between this thread's and another owner's helpers | active | automated: `bash dev-workflow/tests/run.sh` (assertions on scenarios.md) |
| AC-6 | `dev-workflow/tests/run.sh` pins with `sx_has`/`sx_not`, per rule line (close.md **Running** line; validate.md initial-cancel, confirm and held-stop sentences; interruption.md cancel, confirm and "nothing is pending" sentences; ownership.md live-task, not-found, completed, on-yes and "On anything but yes, stop." sentences, the **Another owner's task** rule and the **Takeover** drain override; resume.md's status-block, interrupted-run and blocked-freshness sentences; SKILL.md's refused-skip sentence; each scenarios.md line), the whole sentence carrying the stall exemption and its still-blocking conditions, and `sx_not` on each bare blanket phrase it replaces; the confirm pins for validate.md and interruption.md are separate (no shared `SX_CONFIRM`); a pin whose sentence changes is replaced by the new whole sentence. `bash dev-workflow/tests/run.sh` exits 0 with no `^FAIL` line, and each mutation below, run on its own `git archive` copy in parallel with output captured `2>&1`, makes it fail with a line matching `^FAIL: #82 AC-<n>: <file>`. Mutations are exact phrase swaps, one per file and sentence: the pointer removed; the exemption reversed (a stall still blocks); the still-blocking conditions removed; `task_status`/`task_cancel` restored for another owner's task; each narrowed cancel sentence restored to its blanket form; `thread_not_found` treated as live; a completed foreign task treated as live; the coverage skip removed; an `in-thread` or id-less line treated as covered; the completion lines logged before `move-stale`; the held Freshness stop made terminal; the L2 effect sentence removed; "On anything but yes, stop." removed. Accepted limit (X2): a newly added sentence that reverses a rule is not caught; sentence pins cannot detect arbitrary additions | active | automated: `bash dev-workflow/tests/run.sh` + the mutation checks |
| AC-7 | dev-workflow version is 0.2.28 in `dev-workflow/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`, and run.sh's existing version assertion (run.sh:987-1003 @e1623c5; after main d2be8ab is merged in) checks 0.2.28 with its equality check kept | active | automated: `jq -r .version dev-workflow/.claude-plugin/plugin.json` and the marketplace entry -> `0.2.28`; `bash dev-workflow/tests/run.sh` exit 0 |
| AC-8 | ownership.md defines **Another owner's task** once. **Attribution:** a recorded task belongs to the thread named on the nearest `owner \| claimed gen <n>` line above its `dispatch` line in the Run log, by file position, never by timestamp; with no claim line above it, it belongs to another owner. A task attributed to another thread is another owner's task; so is a task of this thread whose `task_status` returned `task_not_found`, which this thread does not `task_status` again. This thread never `task_status`es or `task_cancel`s another owner's task. **Line shapes:** an `in-thread` line is the attributed thread's own run, judged only by whether that thread has an active run (`t3_thread_read` that thread), never by the id or **Coverage** rules; its helpers are their own `step 7 poteto-mode helper` dispatch lines (SKILL.md:226), each checked on its own. For every other line, task ids come from the line itself or from the next `dispatch` line that records the started ids; an id must match `node:delegated-task:<x>` exactly; such a line with no resolvable id is an incomplete inspection and live. **Coverage:** a task that a later completion line naming its id already covers is skipped. **Check:** read its child thread with `t3_thread_read` (`node:delegated-task:<x>` -> `thread:delegated-task:<x>`) and apply **Helper wait**; four outcomes: a stall is settled (`t3_thread_organize` settle), not live; `thread_not_found` for a well-formed id is no run, not live; latest run terminal with no descendant run in progress and `pendingRequestCount` 0 is completed, not live; anything else (a run in progress, `pendingRequestCount` above 0, any other read error) is live: it is never cancelled or interrupted, the calling rule keeps, blocks or names it, reports its link, and re-checks it as that rule says (close.md **Running** after the **Helper wait** interval; Freshness at the next Resume; **Stale lock** at its next try; **Cancel** names it and does not re-check), and only its owner thread may cancel it (D-c). **Completion line:** each not-live outcome is logged under **Hold** as `<date time> \| step <n> \| <task id> covered: <settled stall \| thread not found \| completed> \| head <sha> \|` (`<n>` the run's current step; SKILL.md:228's kind). **Pointers:** close.md **Running**, validate.md Freshness, interruption.md **Cancel**, resume.md, SKILL.md's refused-skip sentence (SKILL.md:182-183 @c4df786: cancel only this thread's helpers running that stage, the rest per this rule) and ownership.md's **Takeover** drain step (ownership.md:106 @c4df786: for the old thread's `delegate_task` children apply this rule instead of coordinate-threads' `task_status` check) point at it. resume.md's status block shows such a task's child-thread state instead of `task_status`, and its interrupted-run rule cancels only this thread's non-terminal helpers (a stall per **Helper wait** is cancelled and confirmed terminal, matching scenario 4), handles the rest per **Another owner's task**, and stops and reports a live one before re-invoking poteto-mode | active | automated: `bash dev-workflow/tests/run.sh` (assertions on ownership.md, resume.md and the pointers) |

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
- Q (step 8 X1: after a takeover, step 12/Cancel/Resume still task_status/task_cancel the old owner's tasks; top-level task_status on another thread's task returns task_not_found "does not belong to thread") -> A: fix in this PR, scope +resume.md; for a task this thread did not start, read its child thread and settle a stall instead of cancelling; Stale lock logs a completion line per settled stall; fold in L2 and F-F2/L3 (2026-12-07). Draft adds AC-8 (one shared **Another owner's task** rule) and amends AC-1/2/3/5/6
- Q (step 8 M2: Stale lock treats a deleted helper thread as live) -> A: `thread_not_found` = no run, not live, listed in the takeover question; other read errors still block; scenario 13 + test pin (2026-12-07). Evidence 2026-12-07: t3_thread_read on two really deleted threads returned `thread_not_found` ("is no longer available")
- Q (step 8 S4: "On anything but yes, stop." unpinned) -> A: pin it (2026-12-07)
- Q (step 8 X2: an added sentence reversing a rule passes run.sh) -> A: accepted, phrase pins cannot catch arbitrary additions; AC-6 listed mutation set met (2026-12-07)
- Q (step 8 L1: settle before move-stale) -> A: accepted, AC-4 order stands (2026-12-07)
- Q (plan pass rev2, 4 seats, verified by synthesis 2026-12-07: H1 log before Claim, H2 same-thread reclaim + circular AC-8, H3 completed foreign task, H4 blanket cancel sentences, H5 scenario 3 / SKILL.md:182-183 + scenario 22 / completion-line kind / coordinate-threads drain, H6 dispatch line shapes, H7 coverage skip, H8 blocked Freshness trigger, H9 test mechanics, H10 docs/specs copies, N1 "nothing is pending") -> A: accept all as recommended; D-a SKILL.md:182-183 + scenario 22 into scope; D-b ownership.md:106 override now, coordinate-threads follow-up issue; D-c never cancel another owner's live helper: block, report link, re-check after Helper wait (2026-12-07). Amendment 3 amends AC-1..AC-6 and AC-8; supersedes "dispatch precedes this thread's latest claim" with file-order attribution and the `owner` completion-line kind with `step <n>`

- Q (plan pass rev3, 4 seats, verified by synthesis 2026-12-07: items 1-10, N1-N3, lows) -> A: accept all as recommended; F9 (ownership.md:92 last step-6 line match) stays out of scope, named as a known limit in the PR body (2026-12-07). Amendment 4 amends AC-8 only: the live-outcome re-check follows each calling rule (close.md Running, Freshness, Stale lock, Cancel); an `in-thread` line is judged only by its thread's active run, and the id/no-resolvable-id rules apply to the other lines

- Q (resume gen 7: ai-crew#80 / PR #84 merged d2be8ab and already bumped dev-workflow 0.2.26 -> 0.2.27, colliding with AC-7; PR #83 also overlaps main in run.sh) -> A: amend to 0.2.28 and rebase the branch onto d2be8ab (2026-12-07); corrected 2026-12-08 by owner D3 (retro finish plan): merge main into the branch instead, since pstack-intake forbids force-push (validate.md:252, implement.md:110). Scope frozen (D2). Amendment 5 amends AC-7 and the In scope / Out of scope / Rollout version lines only

## Approvals
- 2026-12-07: requirements Ready again after amendment 4 (plan pass rev3 dispositions; AC-8 amended) (user OK)
- 2026-12-07: requirements Ready again after amendment 3 (plan pass rev2 dispositions; AC-1..6, AC-8 amended) (user OK)
- 2026-12-07: requirements Ready (user OK)
- 2026-12-07: requirements Ready again after plan-pass amendment (user OK)
- 2026-12-07: plan approved (user), plan.md sha256 0f27c6f4c488
- 2026-12-07: requirements Ready again after amendment 2 (step 8 X1/M2/S4; AC-8 added) (user OK)
