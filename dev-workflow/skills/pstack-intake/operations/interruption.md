# pstack intake: interruption (Pausing, Cancel, Start over)

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting on it.

The owner pauses, cancels or starts over an item through the coordinator, which relays it to the
item's live worker as an `ANSWER` reply; the worker consumes it, acts below, and writes the
effect. Every question below goes out as one `OWNER QUESTION:` (worker.md **Mail out**).

## Pausing

**Pausing.** Append the checkpoint line first:
`<date time> | pause | <lifecycle step> checkpoint | head <sha> | worktree <path> note <path> agents <ids>`.
Past call 2, run poteto-mode's `pause-safely` playbook in `<worktree>`; it cancels helpers,
commits WIP on the item branch and writes the note. Tell it to end the WIP commit with the
trailer `Slice: U<n>` of the unit in progress. After it returns, append
`<date time> | pause | wip committed | head <wip sha> | note <path>`. The lock and pin stay.

## Cancel

On "cancel": stop. A thread that does not hold the item lock claims it first (**Takeover**,
operations/ownership.md). Cancel, with `task_cancel`, each of this thread's recorded poteto-mode helpers and delegates (the tasks the Run log attributes to it) and any task this thread started that the Run log does not list yet, and confirm each with `task_status` (terminal; a task that still reads not terminal or shows `hasPendingChildRuns` is checked per **Helper wait** (operations/worker.md): a stall does not block once cancelled and confirmed terminal, while a descendant run in progress, `pendingRequestCount` above 0, or an inspection you could not complete still blocks); another owner's task is handled per **Another owner's task** (operations/ownership.md), never cancelled.
A task that still blocks does not stop Cancel: it is named as pending work in the report, by its link, and is not re-checked. Set run-state.md's
Status Cancelled and log
`<date time> | cancel | cancelled at <lifecycle step> | head <sha> | dirty: <paths or none>`, with
`git -C <worktree> status --porcelain` for the paths. One `OWNER QUESTION:` offers, each
skippable, to close the draft PR, to close the open sub-issues and to comment on the ticket;
make the chosen writes with read-back (worker.md **Ticket writes**). The terminal-stop `DONE:`
names the PR with its state after these offers (`CLOSED` once the draft is closed); the
coordinator cleans it up by state. Say "nothing is pending" only when no task blocks; otherwise name the pending work. Then stop as a terminal stop (worker.md):
**Release** the lock last, after every write above. A Cancelled item is never revived silently:
the coordinator asks explicitly (revive it, resetting Status and logging it, or start over).
Reviving applies the same reconciliation as **Start over** to the existing branch, worktree, PR
and sub-issues, without renaming the directory.

## Start over

**Start over.** Start over holds the item lock from start to finish and never moves `owner.lock`.
A thread that does not hold it first claims it (**Claim**, then **Stale lock** on a failed
claim). Then archive the item files: move everything in `<item-dir>` except `prompt.md`,
`owner.lock`, the lock script's `owner.lock.mutex*`, `outbox.md` and `inbox.md` into a new
`<item-dir>/old-<YYYYMMDD>/` (when that exists, add `-2`, `-3`, ... until `test -e` fails). The
lock stays, so this thread keeps holding it through the reconciliation below. List what the old
run left: the item branch, locally and on origin
(`git -C <primary> ls-remote --heads origin '<item-slug>/main'`), its worktree
(`git -C <primary> worktree list --porcelain`), the PR
(`gh pr list -R <owner>/<repo> --head <item-slug>/main`), piece branches and the sub-issues from
the old run-state.md's Chain artifacts. Ask about all of them in one `OWNER QUESTION:`: reuse
each (a worktree only after **Worktree identity**, worker.md; record it in the new run-state.md's
Run log) or close it (a worktree only with `git worktree remove`, never `--force`; a remote
branch only with `--force-with-lease=<b>:<tip>`). Then start the item worker lifecycle at item 2
(worker.md), with no approved snapshot.
