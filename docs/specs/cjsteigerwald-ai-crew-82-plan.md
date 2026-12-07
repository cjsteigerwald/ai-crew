# cjsteigerwald-ai-crew-82 plan

Tier: Full (agent / skill / command definitions; more than 3 files; diff Full, brief none). Endpoint: one draft PR.
Design: none (prose pointer to an existing rule; no data type or interface). Phases: single phase.

## S1: exempt a confirmed #79 stall in every remaining blocking check, guard it with sentence-level run.sh pins, bump to 0.2.27
- AC: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7
- Files: `dev-workflow/skills/pstack-intake/stages/close.md`, `dev-workflow/skills/pstack-intake/stages/validate.md`, `dev-workflow/skills/pstack-intake/operations/interruption.md`, `dev-workflow/skills/pstack-intake/operations/ownership.md`, `dev-workflow/skills/pstack-intake/scenarios.md`, `dev-workflow/.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`
- Tests paths: `dev-workflow/tests/run.sh`
- Suggested playbook: bug-fix (a hint; poteto-mode routes)
- Sub-issue: none (single slice); Blocked by: none

Approach (guidance for the writer; the AC text in requirements.md is binding):
- **Stall** = the **Helper wait** definition (stages/implement.md:43-49): latest run `completed`, only pending work is subagents T3 lists with runCount 0 and a blank prompt, no descendant run in progress, `pendingRequestCount` 0, inspection completed. Each changed rule names **Helper wait** (stages/implement.md) and keeps the still-blocking conditions explicit. A stall reads as not terminal (aggregate status `running`, implement.md:49) AND as `hasPendingChildRuns`, so every exemption covers both clauses.
- close.md:44 **Running** line: "not terminal, or shows `hasPendingChildRuns`" is Running unless it is a stall per Helper wait; a stall is read, `task_cancel`ed and confirmed terminal (this thread started these tasks), then judged on the remaining rules. Edit that line itself, not a neighbour.
- validate.md:247 and interruption.md:19: the confirm "(terminal, no `hasPendingChildRuns`)" becomes: terminal; a task still showing `hasPendingChildRuns` is checked per Helper wait and a stall does not block. (Evidence 2026-12-07: after `task_cancel` on a stalled task, `task_status` -> `interrupted`, `hasPendingChildRuns` false.)
- ownership.md **Stale lock**: step 2 reads each uncovered dispatch task's child thread with `t3_thread_read` (map `node:delegated-task:<x>` -> `thread:delegated-task:<x>`; `in-thread` ones are T's own run) instead of `task_status` (cross-thread `task_status` returns `task_not_found ... does not belong to thread`, plan-pass F-F1). Live-task rule (line 61-62): a stall is not live, whatever its status reads; an active run on T, a descendant run in progress, `pendingRequestCount` > 0 or an incomplete inspection still stops. The question names each stall; on yes, before `move-stale`, U settles each stalled child thread (`t3_thread_organize` action `settle`, with that `threadId`) and never `task_cancel`s T's tasks.
- scenarios.md: 85 (Resume pickup), 178 (Freshness), 283 (Live owner), 284, 285 (Idle owner) match the rules above; scenario 13 gains the stall case (a stalled T task: not a live owner, listed, settled on yes).
- run.sh: a new #82 block beside the #79 `SW_*` block (~line 1580), using the same `sw_para`/`sw_has` style: pin per rule line the whole sentence holding the exemption and its still-blocking clause, each failure message `#82 AC-<n>: <file> ...`; also assert the bare old phrases (e.g. "is not terminal, or shows `hasPendingChildRuns`." with no exemption, "terminal, no `hasPendingChildRuns`)" alone) are gone, and that ownership.md step 2 no longer says "Check with `task_status`". Move the existing version assertion (run.sh:987-1003) from 0.2.26 to 0.2.27, keeping its equality check and diagnostics. Do not weaken any other assertion.
- Version: `dev-workflow/.claude-plugin/plugin.json` and the dev-workflow entry in `.claude-plugin/marketplace.json` -> `0.2.27`.

### Verification
- Tests: `dev-workflow/tests/run.sh` new #82 block: sentence pins for close.md Running line (AC-1), validate.md confirm (AC-2), interruption.md confirm (AC-3), ownership.md step 2 / live rule / on-yes settle (AC-4), scenarios.md 85/178/283/284/285 (AC-5), plus absence checks for the old bare phrases; existing version assertion moved to 0.2.27 (AC-7).
- Live check: `bash dev-workflow/tests/run.sh; echo exit=$?` in the worktree; pass when `exit=0`, last line `PASSED`, and `grep -c '^FAIL'` on the output is 0. Mutation checks, each on a scratch copy (`git -C <worktree> stash`-free: copy the file, edit, run, restore with `git checkout -- <file>`), each must exit non-zero with a `^FAIL` line naming `#82` and that file: (a) per rule line, remove the Helper wait pointer; (b) per stage file, reverse the exemption ("a stall per **Helper wait** still blocks"); (c) per stage file, drop the still-blocking conditions; (d) ownership.md, restore "Check with `task_status`"; (e) restore the bare old close.md Running line. After restore, rerun green. Version: `jq -r .version dev-workflow/.claude-plugin/plugin.json` -> `0.2.27`; `jq -r '.plugins[] | select(.name=="dev-workflow") | .version' .claude-plugin/marketplace.json` -> `0.2.27`.
- Perf: n/a: skill prose and a bash test; no runtime path.
- AC map: AC-1: run.sh #82 close.md pin + mutations a,b,c,e (automated command); AC-2: run.sh #82 validate.md pin + mutations a,b,c (automated command); AC-3: run.sh #82 interruption.md pin + mutations a,b,c (automated command); AC-4: run.sh #82 ownership.md pins + mutations a,b,c,d (automated command); AC-5: run.sh #82 scenarios.md pins + mutation a per line (automated command); AC-6: run.sh exit 0 with no ^FAIL plus all mutation checks (automated command); AC-7: the two jq reads and run.sh exit 0 (automated command)

## Coverage check
intake-coverage: PASS 0 problems
