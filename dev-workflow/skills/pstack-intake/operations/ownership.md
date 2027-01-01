# pstack intake: ownership (Owner lock and Takeover)

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting on it.

## Owner lock

One thread owns a run at a time, through the directory `<docdir>/owner.lock/` (`<lock>`),
`<docdir>` = `<handoffs_dir>/<docKey>`. A script decides it (no model): `<lock script>` is
`<pstack-intake path>` with `skills/pstack-intake/SKILL.md` replaced by
`scripts/intake-lock.sh`. Its first line is the verdict; exit 3 is another owner or no lock;
exit 2 and 1 are errors, never a pass. Claim, Release and Stale lock's move run under the
script's mutex `<docdir>/owner.lock.mutex/`, so one call's check and change never interleave
with another's; **Hold** takes no mutex and writes nothing. A call waits about 10 seconds for
the mutex, then exits 1 naming it, its holder pid (or `none recorded`), whether that pid runs on
this machine, and the command that removes it. Nothing removes the mutex on its own, a dead
holder's included: stop and show the user that error; a person runs the command once no lock
script runs on `<docdir>`. When the mutex cannot be made at all (a read-only `<docdir>`, no
permission), the call exits 1 at once with the reason. Never create, move or remove the mutex
otherwise.

- **Claim.** `<lock script> claim <docdir> <threadId>` creates `<lock>` atomically (`mkdir`,
  never `-p`), numbers the generation from the Run log's `owner | claimed gen <n>` lines and logs
  `<date time> | owner | claimed gen <n> | head - | thread <threadId>` itself (never log it);
  `held gen <n>` means the `owner` file already names this thread and a valid generation, and
  `<n>` is that generation, whatever it is: the thread recovers its own lock and uses that `<n>`
  for **Hold**. A claim that fails after creating `<lock>` removes it again and exits 1. Exit 3
  prints the owner line: `owner thread <id> gen <n>`; `owner thread <id> gen unknown` when the
  file's generation is missing or not a positive integer, this thread's own file included
  (only **Stale lock** recovers it); or `owner unknown` when the `owner` file is missing (a
  crash inside a claim, or inside a release between removing the `owner` file and `<lock>`)
  or names no thread. Each counts the same. What follows
  depends on the caller: "continue here" (step 6, item 7) stops and says so; a pending handoff retries first (**Takeover**);
  step 1, Resume, Start over and **Cancel** then apply **Stale lock**.
- **Hold.** Before every write to the run state (any file under `<handoffs_dir>/<docKey>/`,
  Run log lines included), every poteto-mode invocation and every delegate dispatch, every
  PR or ticket write (create, edit, comment, ready, merge, close), and every git write by
  this thread or its poteto-mode run (push, `worktree add` or `remove`, `update-ref` and
  other ref deletes, `pull` or `merge` on any clone, and commits in the step 7 worktree), run
  `<lock script> hold <docdir> <threadId> <n>` with the generation this thread claimed. On
  anything but exit 0, write nothing more and dispatch nothing. Exit 3 printed the owner line
  or `no lock`: tell the user which thread owns the run (its link, or that no lock exists)
  and stop, a terminal stop with no lock (step 0). Exit 1 or 2 is an error and names no owner:
  show the user the error and stop the same way; never read it as another owner. This check is the
  ownership rule; polling and messages are not. The **Step 7 prompt** carries the same call
  for poteto-mode's commits, pushes and PR writes.
- **Release.** `<lock script> release <docdir> <threadId> <n>` (only when **Hold** passes).
  After a release, no write follows it until the thread claims the lock again ("continue
  here", step 6, item 7, or Resume). The
  step 6 handoff (item 7) and every terminal stop (step 0, **Cancel** included) release, so
  the next intake of the ticket claims without a **Stale lock** question; **Start over**, **Pausing**, a held Freshness stop (stages/deliver.md) and an interrupted run's held stop (operations/resume.md) keep the lock.
- **Stale lock.** Recovery is confirmed by a person; no thread takes a lock over on its own.
  When a claim still fails after the caller's retries, it printed the owner line: thread T
  and its generation, or `owner unknown`. Keep T's id and generation from that line; the move
  below needs them:
  1. When T is known and is not this thread, read it with `t3_thread_read` (T is this thread
     only when its own `owner` file shows `gen unknown`).
  2. Apply **Another owner's task** (below) to every Run log `dispatch` line, whoever it is attributed to, for inspection only: U reads each with `t3_thread_read`, never `task_status`es or `task_cancel`s any of them, settles nothing before the question, and logs nothing before **Claim**.

  When T has an active run, or **Another owner's task** finds a dispatched task live (a run in progress, a descendant run in progress, `pendingRequestCount` above 0, or any other read error or incomplete inspection), stop: report the owner (its link and generation) and each live task by its link. Never take over. A stall, a `thread_not_found` thread and a completed task are not live, whatever the status reads (not terminal or `hasPendingChildRuns`); U never `task_status`es or `task_cancel`s T's tasks. Otherwise ask ONE question, listing each stall and each not-found thread by its thread link: take over the run from <T's link> gen <n> ("unknown owner" for `owner unknown`)? On anything but yes, stop. Either stop is a terminal stop with no lock
  (step 0). On yes:
  1. Settle each stalled child thread with `t3_thread_organize` (action `settle`, that
     `threadId`), before `move-stale`.
  2. `<lock script> move-stale <docdir> <T's id> <n>`, with the thread id and generation the
     question showed (`unknown unknown` for an unknown owner; `<T's id> unknown` when the owner
     line said `gen unknown`). Under the mutex it re-reads the owner and moves `<lock>` only
     while it still names that owner (for `unknown`, only while its `owner` file is missing or
     names no thread), so no release or claim lands between the re-read and the move. It moves
     it to `owner.lock.stale-<n or unknown>-<UTC timestamp>` beside it, never into an existing
     path, and prints `moved to <dest>`. Exit 3: the owner changed since the question, or
     another thread moved the lock first; its output names the current owner (or `no lock`).
     Report that owner and stop, a terminal stop with no lock (step 0); U writes nothing.
  3. **Claim**, and log `owner | stale lock moved to <dest> (user) | head <sha> | owner <T's link or unknown> gen <n or unknown>`, then one completion line (**Another owner's task**) per settled stall, not-found thread and completed task, so later stages treat those dispatch lines as covered.

  T's next **Hold** check fails and T stops.

## Another owner's task

**Another owner's task.** deliver.md **Running**, deliver.md **Freshness rules**, interruption.md **Cancel**, resume.md, SKILL.md's refused skip, **Stale lock** and **Takeover** apply this one rule to a recorded task.
**Attribution:** a recorded task belongs to the thread named on the nearest `owner | claimed gen <n>` line above its `dispatch` line in the Run log, by file position, never by timestamp; with no claim line above it, it belongs to another owner.
A task attributed to another thread is another owner's task; so is a task of this thread whose `task_status` returned `task_not_found`, which this thread does not `task_status` again.
This thread never `task_status`es or `task_cancel`s another owner's task.
**Line shapes:** an `in-thread` line is the attributed thread's own run, judged only by whether that thread has an active run (`t3_thread_read` that thread), never by the id or **Coverage** rules; its helpers are their own `step 7 poteto-mode helper` dispatch lines (SKILL.md, **Pre-dispatch record**), each checked on its own.
`thread_not_found` on the attributed thread (its id from its `owner | claimed gen <n>` line) or a thread that reads idle means no active run, so the line is not live; any other read error is live.
An `in-thread` line attributed to the checking thread itself is not live: its run is the one checking.
A line whose task field is `agent (Agent lane)` (a native Agent subagent, living inside its thread's session) is judged like an `in-thread` line.
An `in-thread` line (or an `agent (Agent lane)` line, judged like one) with no `owner | claimed gen <n>` line above it has no attributed thread to read and is not live (only a run older than the owner lock has such a line).
For every other line, task ids come from the line itself; only a placeholder line whose task field says they are in the next line (`(id in next line)`, `(ids in next line)` or `pending-id (see next line)`) takes them from the following `started` or `not started` dispatch line, never from a later unrelated dispatch line; an id must match `node:delegated-task:<x>` exactly; such a line with no resolvable id is an incomplete inspection and live.
When a delegate this thread dispatched did not start, this thread logs `<date time> | dispatch | step <n> <delegate> <scope> not started | head <sha> | tasks: none`; that line resolves its placeholder line to no task, and neither line is checked.
**Coverage:** a task that a later completion line naming its id already covers is skipped.
**Check:** read its child thread with `t3_thread_read` (`node:delegated-task:<x>` is thread `thread:delegated-task:<x>`) and apply only **Helper wait**'s stall test (operations/worker.md), never its remedy: another owner's task is never `task_cancel`ed or confirmed with `task_status`.
The check classifies each task and settles a stall as below; the calling rule acts on the other outcomes as it says.
A stall is not live; the check settles it at once with `t3_thread_organize` (action `settle`, that `threadId`), except under **Stale lock**, which settles only on yes (its on-yes item 1).
`thread_not_found` for a well-formed id is no run, not live.
A latest run that is terminal, with no descendant run in progress and `pendingRequestCount` 0, is completed, not live.
Anything else (a run in progress, a descendant run in progress, `pendingRequestCount` above 0, any other read error or an incomplete inspection) is live: it is never cancelled or interrupted, and only its owner thread may cancel it.
The calling rule keeps, blocks or names a live task, reports its link, and re-checks it as that rule says: deliver.md **Running** after the **Helper wait** interval; Freshness at the next Resume (resume.md item 1); resume.md's interrupted-run rule at the next Resume; SKILL.md's refused skip names it in the stop report (Resume restarts at that stage); **Stale lock** at its next try; **Takeover** at the next drain check of the old thread; **Cancel** names it and does not re-check.
**Completion line:** each not-live outcome is logged under **Hold** as `<date time> | step <n> | <task id> covered: <settled stall | thread not found | completed> | head <sha> |`, where `<n>` is the step of the Run log's last `step <n>` line.
A `settled stall` line is logged only after the settle returns without error; when the settle fails, the stall stays not live but uncovered, and the next check reads it again.

## Takeover


**Takeover.** Every Resume, after step 0 items 1-2 (operations/resume.md), takes the **Owner
lock** before it writes anything.
- **Already held:** **Claim** prints `held gen <n>`: continue with that generation.
- **Pending handoff:** the Run log's last step-6 line is
  `step 6 | handoff: launching fresh thread` (no link yet), or
  `step 6 | handoff: fresh thread <link>` naming this thread. The old thread releases the lock
  after logging the link, so **Claim** it, retrying a claim that exits 3 up to 10 times about
  30 seconds apart: T3 has no sleep tool, so between tries call `t3_thread_wait` on the old
  thread when that tool is listed, otherwise retry between your own steps. Still failing
  after the 10th try: apply **Stale lock**, which stops on a live owner and otherwise asks
  before anything moves. A link line naming another thread: stop and ask.
- **Otherwise:** **Claim**; on a failed claim apply **Stale lock**.

Once the claim succeeds, log `resume | takeover from <old link> gen <n> | head <sha> |`, `<n>`
the generation this thread just claimed, when another thread held the run before, and remove
that thread's line from `<handoffs_dir>/active-coordinators.md` (step 0 registered this one).

**Successor bootstrap** (AC-59): a thread whose launch prompt has a `predecessor-thread:` line
runs the ordered protocol instead of a pending-handoff takeover: a coordinator successor
S1-S5 ([coordinator.md](coordinator.md) **Coordinator handoff**), a worker successor WS1-WS3
(the worker handoff). The predecessor writes nothing after its release: it does not rewrite
`Current` and sends no wakes. The successor publishes `Current` (coordinator) or `MOVED: now`
(worker) after its claim; nothing is forwarded or re-pointed, and workers find the coordinator
by reading `Current` before each send. Before the delete, the successor runs only the calls the
lineage gate allows (thread reads and waits, settle, the delete tool from
`intake-config.sh delete-tool`). For the old thread's `delegate_task` children, apply **Another owner's task** instead of a `task_status` drain check before that delete. A child that rule finds live keeps the old thread undrained: this thread never runs `t3-delete-thread` on the old thread while it has a live child, reports the child's link, and re-checks it at the next drain check.
