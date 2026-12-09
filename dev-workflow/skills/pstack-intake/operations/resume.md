# pstack intake: resume

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting on it.

## Resume

`<handoffs_dir>/<docKey>/requirements.md` is authoritative for scope and approvals,
`run-state.md` for stage eligibility. Read both first. Use the paths in `run-state.md`'s
Config; when one differs from what step 0 resolved, stop and ask which holds.

**Legacy run doc.** A run started by pstack-intake 0.2.21 or earlier has no `run-state.md`:
its Fetched snapshot, Config, Status, Verification, Chain artifacts and Run log sit in
`requirements.md`. When `run-state.md` is missing and `requirements.md` has a `## Run log` or
`## Config` section, read its Config for the paths and, after step 0 items 1-2, check them as
above (a path that differs from step 0 stops and asks) before you ask ONE question: migrate
(Recommended) or start over (**Start over**, operations/interruption.md).
Migrate runs under the **Owner lock**: take it first (**Takeover**; **Claim** reads the
generation from `requirements.md`'s Run log, and its `owner | claimed gen <n>` line goes there),
then move those sections verbatim into a new `run-state.md` from [template.md](../template.md),
remove them from `requirements.md`, log `resume | migrated legacy run doc | head <sha> |` and continue below.

Resume runs step 0 items 1-2 first: pin and register this thread. When `run-state.md`'s Status
is Cancelled, read [operations/interruption.md](interruption.md) (**Cancel**) whole before
anything else: a Cancelled run continues only through its explicit revive-or-start-over
question, Draft reset and reconciliation. Then take the **Owner lock** (**Takeover**,
operations/ownership.md) and run step 0 items 3-5 (credentials, default branch, Repo procedure
rewritten) before item 1.

1. Before the refetch, while the Run log has a `freshness | requirements change blocked by` line with no later `freshness | helpers cancelled` line, rerun validate.md's helper confirm (no ticket diff needed).
   The confirm passes only when no task of this thread (validate.md's helper confirm) and no task of another owner blocks: re-check each blocking task that belongs to another owner per **Another owner's task** (operations/ownership.md), never with `task_status` or `task_cancel`, and log a completion line per **Completion line** for each not-live outcome with a task id.
   When it passes, run the reopen part of **Freshness rules** once for the change the line's `trigger` field names (reopen rows, invalidate, update `requirements.md`) without writing its own `helpers cancelled` line, since this item writes it last; the rest of **Freshness rules** (Status Draft until the user's OK, the **Sub-issues** rerun, the plan pass, Approval, re-invoking poteto-mode) runs only after the `helpers cancelled` line; when the line has no readable `trigger` field, ask the user which change it was.
   Then, when the trigger is `refetch diff` and `<handoffs_dir>/<docKey>/snapshot.blocked.md` exists, rewrite `snapshot.md` (and the Fetched snapshot) from it and remove it; the refetch then diffs against the rebuilt snapshot, so the held change is not logged a second time, while a change made after the hold still shows as its own refetch diff and gets its own Freshness pass.
   Last, log `freshness | helpers cancelled: <task ids> | head <sha> |`; a stop before this line re-enters this item and repeats the reopen, which is idempotent, so the held change is not lost.
   When the trigger is `refetch diff` and `snapshot.blocked.md` is missing, it is missing for one of two reasons: the run was held before this rule existed (the held fetch was never saved, so the refetch diff still contains the held change and it may be logged a second time; a second Freshness pass is safe because reopening rows is idempotent), or an earlier pass already promoted it and stopped before the `helpers cancelled` line (`snapshot.md` is then already current, so no second diff appears). Either way, refetch and diff against `snapshot.md` as below.
   While a task still blocks, hold again as validate.md's Freshness says, keep the existing `snapshot.blocked.md` (do not rewrite it, since there is no new fetch), and report each task by its link.
   Refetch the ticket and its Equivalents; diff against `<handoffs_dir>/<docKey>/snapshot.md`,
   which **Own ticket writes** (step 5) keeps current after this run's own ticket writes.
   On a diff, apply **Freshness rules** (stages/validate.md); rewrite the snapshot only after its helper confirm passes. If the snapshot file is missing,
   invalidate every scope-dependent stage (plan, tickets, later rows) rather than inferring an
   AC-specific diff. On a failed refetch, hold and ask for a waiver;
   continue only after logging `freshness waived (user) @<date>`.
2. Past step 7, or when the prior run was another thread or was paused, run poteto-mode's
   `session-pickup` playbook to reconstruct operational facts only (worktree, branch, running
   or interrupted helpers, pause note), reading the dispatch ledger from the Run log's
   `dispatch` lines. It returns here before any execution; its "route to playbook" step is
   replaced by this resume. Before anything reuses the recorded worktree, run **Worktree
   identity** (step 7) on it.
3. Print ONE status block: run branch @ short SHA (`origin/<default>` before step 7); Status;
   plan path and approval; ticket ids; each Chain artifacts row with "N commits behind HEAD"
   or "not on branch"; the conformance row's script line, reviewer verdict and amendment ids
   (or "none"); Verify; PR number, head, isDraft, checks; past step 7, each recorded helper's task id and state: `task_status` for a task the Run log attributes to this thread, and its child thread's state (`t3_thread_read`) for another owner's task (**Another owner's task**, operations/ownership.md).
4. "Suggested next": step 12 when the PR is merged; otherwise the earliest invalidated or
   unrecorded stage. When the last stage is the step 6 handoff (`handoff.md` present, approval
   logged), that is step 7 from **Checkout**; item 7 of step 6 is not rerun. Ask ONE question:
   the suggestion (Recommended), start over, or jump to a named step.

Resume only chooses where to continue; it never marks a gate passed. An interrupted poteto-mode run is not trusted: `task_cancel` each of this thread's recorded helpers that is not terminal and confirm with `task_status` (a stall per **Helper wait** (stages/implement.md) is cancelled and confirmed terminal, while a descendant run in progress, `pendingRequestCount` above 0, or an inspection you could not complete still blocks); handle every other recorded helper per **Another owner's task** (operations/ownership.md).
When any task still blocks or is live, stop before re-invoking poteto-mode and report each by its link, a held stop: the lock is kept, the next Resume reruns this rule, and a coordinator's child sends `OWNER QUESTION:` naming each blocking task link, never `DONE: terminal stop:`; otherwise re-invoke poteto-mode (step 7; **Delivery choice** picks its Delivery line) with consolidated scope. Its commits stay on the branch as unreviewed input that the new run reviews and
verifies like its own.
