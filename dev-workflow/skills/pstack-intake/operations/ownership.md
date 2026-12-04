# pstack intake: ownership (Owner lock and Takeover)

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting on it.

## Owner lock

One thread owns a run at a time. The lock is the directory
`<handoffs_dir>/<docKey>/owner.lock/`, written `<lock>` below.

- **Claim.** `mkdir <lock>`, never with `-p`: it creates the directory, or fails atomically
  when it already exists. On success, write `<lock>/owner` with two lines, `thread <threadId>`
  and `generation <n>`, where `<n>` is one more than the highest `owner | claimed gen <n>` in
  the Run log (1 when there is none). Then log
  `<date time> | owner | claimed gen <n> | head <sha> | thread <link>`. When `mkdir` fails,
  read `<lock>/owner`: if it names this thread and the generation it claimed, it already
  holds the lock. Otherwise another thread owns the run; an absent `owner` file is a claim
  or release in progress, or a crash between the two, and counts the same. What follows
  depends on the caller: "continue here" (step 6, item 7) stops and says so; a pending
  handoff retries first (**Takeover**); step 1, Resume, Start over and **Cancel** then apply
  **Stale lock**.
- **Hold.** Before every write to the run state (any file under `<handoffs_dir>/<docKey>/`,
  Run log lines included), every poteto-mode invocation and every delegate dispatch, every
  PR or ticket write (create, edit, comment, ready, merge, close), and every git write by
  this thread or its poteto-mode run (push, `worktree add` or `remove`, `update-ref` and
  other ref deletes, `pull` or `merge` on any clone, and commits in the step 7 worktree),
  read `<lock>/owner`. It must name this thread and the generation this thread claimed. If
  it does not, write nothing more and dispatch nothing: tell the user which thread owns the
  run (its link) and stop, a terminal stop with no lock (step 0). This check is the ownership rule; polling and messages are not.
  The **Step 7 prompt** carries the same check for poteto-mode's commits, pushes and PR
  writes.
- **Release.** `rm <lock>/owner`, then `rmdir <lock>`. After a release, no write follows it
  until the thread claims the lock again ("continue here", step 6, item 7, or Resume). The
  step 6 handoff (item 7) and every terminal stop (step 0, **Cancel** included) release, so
  the next intake of the ticket claims without a **Stale lock** question; **Start over** and
  **Pausing** keep the lock.
- **Stale lock.** Recovery is confirmed by a person; no thread takes a lock over on its own.
  Exclusion comes from `mkdir`. When a claim still fails after the caller's retries:
  1. Read `<lock>/owner` for the owner thread T and its generation. When the file is
     missing, the owner is unknown.
  2. When T is known, read it with `t3_thread_read`.
  3. Check with `task_status` the task of every Run log `dispatch` line that no later
     completion line covers (`in-thread` ones are T's own run).

  When T has an active run, or any of those tasks is not terminal or has
  `hasPendingChildRuns`, stop: report the owner (its link and generation) and each live
  task. Never take over. Otherwise ask ONE question: take over the run from <T's link> gen
  <n> ("unknown owner" when the file is missing)? On anything but yes, stop. Either stop is a
  terminal stop with no lock (step 0). On yes:
  1. Pick `<dest>` = `<handoffs_dir>/<docKey>/owner.lock.stale-<n>-<UTC timestamp>`
     (`owner.lock.stale-unknown-<UTC timestamp>` for an unknown owner). When
     `test -e <dest>` succeeds, pick a new timestamp: never move into an existing directory.
  2. `mv <lock> <dest>`. When it fails, another thread moved it first: re-read the owner
     and stop.
  3. **Claim**, and log
     `owner | stale lock moved to <dest> (user) | head <sha> | owner <T's link or unknown> gen <n or unknown>`.

  T's next **Hold** check fails and T stops.

## Takeover

**Takeover.** Every Resume, after step 0 items 1-2 (operations/resume.md), takes the **Owner
lock** before it writes anything.
- **Already held:** `<lock>/owner` names this thread and its generation: continue.
- **Pending handoff:** the Run log's last step-6 line is
  `step 6 | handoff: launching fresh thread` (no link yet), or
  `step 6 | handoff: fresh thread <link>` naming this thread. The old thread releases the lock
  after logging the link, so **Claim** it, retrying a failed `mkdir` up to 10 times about 30
  seconds apart: T3 has no sleep tool, so between tries call `t3_thread_wait` on the old
  thread when that tool is listed, otherwise retry between your own steps. Still failing
  after the 10th try: apply **Stale lock**, which stops on a live owner and otherwise asks
  before anything moves. A link line naming another thread: stop and ask.
- **Otherwise:** **Claim**; on a failed claim apply **Stale lock**.

Once the claim succeeds, log `resume | takeover from <old link> gen <n> | head <sha> |` when
another thread held the run before, and remove that thread's line from
`<handoffs_dir>/active-coordinators.md` (step 0 registered this one); after a pending-handoff
takeover, mark it `forwarding to <this thread's link>` instead, and remove it at close-out. After a pending-handoff
takeover, run the gap check in `dev-workflow:coordinate-threads` "Resuming" step 5 before any other
action: the old thread already re-pointed the helpers `handoff.md` lists (step 6),
so re-send "Coordinator moved" only to a helper whose re-point the Run log, `handoff.md` or the
old thread shows failed or never went out. Record helper ACKs and close out the old thread as
"Resuming" step 5 says, ticking the `new:` lines of the `handoff.md` checklist as each completes.
