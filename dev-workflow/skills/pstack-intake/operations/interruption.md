# pstack intake: interruption (Pausing, Cancel, Start over)

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting on it.

## Pausing

**Pausing.** When the user asks to pause, append the checkpoint line first:
`<date time> | pause | step <n> checkpoint | head <sha> | worktree <path> note <path> agents <ids>`.
Past step 7, run poteto-mode's `pause-safely` playbook in `<worktree>`; it cancels helpers,
commits WIP on the run branch and writes the note. Tell it to end the WIP commit with the
trailer `Slice: S<id>` of the slice in progress. After it returns, append
`<date time> | pause | wip committed | head <wip sha> | note <path>`.

## Cancel

On "cancel": stop. A thread that does not hold the **Owner lock** claims it first
(**Takeover**, operations/ownership.md). Cancel, with `task_cancel`, each of this thread's recorded poteto-mode helpers and delegates (the tasks the Run log attributes to it) and any task this thread started that the Run log does not list yet, and confirm each with `task_status` (terminal; a task that still reads not terminal or shows `hasPendingChildRuns` is checked per **Helper wait** (stages/implement.md): a stall does not block once cancelled and confirmed terminal, while a descendant run in progress, `pendingRequestCount` above 0, or an inspection you could not complete still blocks); another owner's task is handled per **Another owner's task** (operations/ownership.md), never cancelled..
A task that still blocks does not stop Cancel: it is named as pending work in the report, by its link, and is not re-checked. Set `run-state.md`'s
Status Cancelled and log
`<date time> | cancel | cancelled at step <n> | head <sha> | dirty: <paths or none>`, with
`git -C <worktree> status --porcelain` for the paths. Offer, each with Skip, to close any draft
PR, to close the open sub-issues (and a Jira item's GitHub parent), and to comment on the
ticket. Report what was written. A coordinator's child names the PR with its state after
these offers (`CLOSED` once the draft is closed) in its `DONE: terminal stop:`; its coordinator
keeps that PR unaccepted and cleans it up by state (`dev-workflow:coordinate-threads` section 6,
Closed unmerged). Say "nothing is pending" only when no task blocks; otherwise name the pending work. Then stop as a terminal stop (step 0): deregister,
and **Release** the lock last, after every write above. A Cancelled run is never revived
silently: resume asks explicitly (revive it, resetting Status to Draft and logging it, or start
over). Reviving applies the same reconciliation as **Start over** to the existing run branch,
worktree, PR and sub-issues, without renaming the directory.

## Start over

**Start over.** Start over holds the **Owner lock** from start to finish and never moves
`owner.lock`. A thread that does not hold it first claims it (**Claim**, then **Stale lock** on
a failed claim). Then archive the run files: move everything in `<handoffs_dir>/<docKey>/`
except `owner.lock` and the lock script's `owner.lock.mutex*` into a new
`<handoffs_dir>/<docKey>.old-<YYYYMMDD>/` (when that exists, add `-2`, `-3`, ... until
`test -e` fails). The lock stays, so this thread keeps holding it through
the reconciliation below and the new step 1. List what the old run left: the run branch,
locally and on origin (`git -C <primary> ls-remote --heads origin '<docKey lowercase>/main'`),
its worktree (`git -C <primary> worktree list --porcelain`), the PR
(`gh pr list -R <owner>/<repo> --head <docKey lowercase>/main`) and the sub-issues (and a Jira
item's GitHub parent) from the old `run-state.md`'s Chain artifacts (a legacy run's
`requirements.md`, operations/resume.md). Ask about each, one
question at a time: reuse it (a worktree only after **Worktree identity**, step 7; record it in
the new `run-state.md`'s Run log once step 1 has written it) or close it (a live yes; a
worktree only with `git worktree remove`, never `--force`; a remote branch only with
`--force-with-lease=<b>:<tip>`). Then start at step 1 as a first entry.
