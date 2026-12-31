# pstack intake: resume

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting on it.

## Resume

A worker resumes an item, not a ticket: "continue <docKey>" reaches the coordinator, which adopts
an old-layout run (`intake-adopt.sh`) and launches a worker with `Adopted run: <path>`. A worker
resumes when its brief holds `Recover item: <item-dir>` (a replacement, launched by the
coordinator's **Worker moved** verdict `replace`) or `Adopted run: <path>`, or when its own
thread restarts mid-item. A successor with a `predecessor-thread:` line runs WS1-WS3
(operations/worker.md) instead.

1. **Read.** run-state.md (Config, `Implementation playbook:`, Run log), packet.md and plan.md
   (an adopted run: requirements.md, its `## Approvals` and plan hash standing in for the
   snapshot, and `--legacy-through` from its registry row). Use the paths in run-state.md's
   Config; when one differs from `intake-config.sh resolve`, stop and ask which holds (an
   `OWNER QUESTION:`).
2. **Lock.** Pin, then `intake-lock.sh claim <dir> <threadId>`: `held gen <n>` is this thread's
   own lock. Exit 3 is **Stale lock** (operations/ownership.md); a replacement holds no lock to
   post with, so it sends the Stale question with no M-id (`t3_thread_send`) and the coordinator
   records it as `Q-<n>`. A written Stale answer in the inbox is used only while the owner and
   gen it names still hold the lock; otherwise ask again, and after the claim record
   `intake-mail.sh effect <dir> <threadId> <g> <R-id> <text-file>` with a file that holds `moot`.
3. **Mail.** Drain `intake-mail.sh inbox <dir>` (**Mail in**, worker.md): `redo` lines are
   re-checked before acting.
4. **Reconstruct.** Past call 2, run poteto-mode's `session-pickup` playbook for operational
   facts only (worktree, branch, running or interrupted helpers, pause note), reading the
   dispatch ledger from the Run log's `dispatch` lines; it returns here before any execution.
   Run **Worktree identity** (worker.md) before anything reuses the recorded worktree.
5. **Held change, then adopted ticket.** Every run, adopted or not: before the refetch, while
   the Run log has a `freshness | requirements change blocked by` line with no later
   `freshness | helpers cancelled` line, rerun deliver.md's helper confirm (no ticket diff
   needed); when it passes, finish the held change as **Freshness rules** says (the reopen part
   once for the line's `trigger`, the `snapshot.blocked.md` promotion, then the
   `helpers cancelled` line last). Refetch the ticket and its Equivalents and diff against `snapshot.md`.
   The promotion and the refetch are for an adopted run with `snapshot.md` only; a fresh item
   skips both, never the confirm. On a diff,
   apply **Freshness rules** (stages/deliver.md); rewrite the snapshot only after its helper
   confirm passes. While a task still blocks, hold again as deliver.md's Freshness says, keep
   the existing `snapshot.blocked.md` (do not rewrite it, since there is no new fetch), and
   report each task by its link.
6. **Status.** The first message prints ONE status block: branch @ short SHA; Status; packet and
   snapshot (`approvals/<k>/` or none); each Chain artifacts row with "N commits behind HEAD" or
   "not on branch"; Verify; PR number, head, isDraft, checks; open mail; past call 2, each
   recorded helper's task id and state: `task_status` for a task the Run log attributes to this thread, and its child thread's state (`t3_thread_read`) for another owner's task (**Another owner's task**, operations/ownership.md).
7. **Next.** The earliest lifecycle step (worker.md) with no record: after `LANDED`, cleanup;
   after `DONE: approved`, item 11. Continue there.

Resume only chooses where to continue; it never marks a gate passed. An interrupted poteto-mode run is not trusted: `task_cancel` each of this thread's recorded helpers that is not terminal and confirm with `task_status` (a stall per **Helper wait** (operations/worker.md) is cancelled and confirmed terminal, while a descendant run in progress, `pendingRequestCount` above 0, or an inspection you could not complete still blocks); handle every other recorded helper per **Another owner's task** (operations/ownership.md).
When any task still blocks or is live, stop before re-invoking poteto-mode and report each by its link, a held stop: the lock is kept, the next resume reruns this rule, and the worker posts an `OWNER QUESTION:` naming each blocking task link, never `DONE: terminal stop:`; otherwise re-invoke poteto-mode (call 2; **Delivery choice** picks its Delivery line) with consolidated scope. Its commits stay on the branch as unreviewed input that the new run reviews and
verifies like its own.
