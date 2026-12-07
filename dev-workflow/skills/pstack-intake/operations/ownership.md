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
  never `-p`) and numbers the generation from the Run log's `owner | claimed gen <n>` lines.
  On `claimed gen <n>`, log `<date time> | owner | claimed gen <n> | head <sha> | thread <link>`;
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
  the next intake of the ticket claims without a **Stale lock** question; **Start over** and
  **Pausing** keep the lock.
- **Stale lock.** Recovery is confirmed by a person; no thread takes a lock over on its own.
  When a claim still fails after the caller's retries, it printed the owner line: thread T
  and its generation, or `owner unknown`. Keep T's id and generation from that line; the move
  below needs them:
  1. When T is known and is not this thread, read it with `t3_thread_read` (T is this thread
     only when its own `owner` file shows `gen unknown`).
  2. Read with `t3_thread_read` the child thread of every Run log `dispatch` line that no later
     completion line covers (task id `node:delegated-task:<x>` is thread
     `thread:delegated-task:<x>`; `in-thread` ones are T's own run); `task_status` reads only
     tasks the calling thread started, so it is not used here.

  When T has an active run, or any of those child threads has a run in progress, a descendant
  run in progress, `pendingRequestCount` above 0, or an inspection U could not complete, stop:
  report the owner (its link and generation) and each live task. Never take over. A stall per
  **Helper wait** (stages/implement.md) is not live, whatever its status reads (not terminal or
  `hasPendingChildRuns`); U never `task_cancel`s T's tasks. Otherwise ask ONE question, listing
  each stall by its thread link: take over the run from <T's link> gen <n> ("unknown owner" for
  `owner unknown`)? On anything but yes, stop. Either stop is a terminal stop with no lock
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
     Report that owner and stop, a terminal stop with no lock (step 0).
  3. **Claim**, and log
     `owner | stale lock moved to <dest> (user) | head <sha> | owner <T's link or unknown> gen <n or unknown>`.

  T's next **Hold** check fails and T stops.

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
that thread's line from `<handoffs_dir>/active-coordinators.md` (step 0 registered this one); after a pending-handoff
takeover, mark it `forwarding to <this thread's link>` instead, and remove it at close-out. After a pending-handoff
takeover, run the gap check in `dev-workflow:coordinate-threads` "Resuming" step 5 before any other
action: the old thread already re-pointed the helpers `handoff.md` lists (step 6),
so re-send "Coordinator moved" only to a helper whose re-point the Run log, `handoff.md` or the
old thread shows failed or never went out. Record helper ACKs and close out the old thread as
"Resuming" step 5 says, ticking the `new:` lines of the `handoff.md` checklist as each completes.
