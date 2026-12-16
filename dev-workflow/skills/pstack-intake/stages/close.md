# pstack intake: close (steps 11-12)

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting in this stage.

## 11. Close-out

Blocked until a review row, a verify row and a conformance row (script PASS; for Routine and
Full, reviewer `matches` for every slice; for Exempt, script PASS alone, with
`reviewer n/a (Exempt)`) all cover the current PR head
(`gh pr view <n> -R <owner>/<repo> --json headRefOid`), judged with **covers** (Freshness
rules, stages/validate.md) after `git -C <worktree> fetch origin`. A `NOT_ON_BRANCH` row needs
a full re-review (step 8) and verify (step 9); a `DELTA` row needs the delta.
A conformance row after a fix follows **Fix-round conformance re-review** (stages/validate.md),
which also says how "`matches` for every slice" is met after a delta row. Also blocked while
any active AC is `failed` or `not delivered` in the covering verify row: that AC goes back to
a fix round (step 7), or the owner drops or defers it, a requirements change (**Freshness
rules**). This is the one gate for marking ready, transitioning Jira and closing an issue, and
for merging together with the merge condition below.

Then offer these in ONE multi-select question (**Controls**), each option skippable: mark the
PR ready; a Jira transition; a final ticket comment with the PR link. GitHub issues named on
`Closes` lines (step 10, for a Jira item its GitHub parent and sub-issues) close when the PR
merges, so do not close them by hand. Repeat every active AC not verified, with its result.
Set `run-state.md`'s Status Delivered (all active AC verified) or Partial.
End with a one-line offer of `t3-pstack:reflect`; its backlog filing stays under the Delegate
contract: ask before any write.

**Merge offer.** The merge is never an option in that question. A dialog answer never
approves a merge: crew-gates' merge-gate treats it as revoking, since a model can answer a
dialog with the owner's fields. Only when step 3 recorded that this session merges, and
every active AC is `verified` or post-merge, end the turn with a short final message, sent
after the **Controls** question is answered: it holds no code fence and no HTML (no `<`
at all), tells the owner to type `merge` alone as its own message (or `merge #<n>`, with
`when green` added to wait for CI), and its last line is `Ready to merge: #<n>` as its own
plain line: a blank line before it, no bullet, bold or backticks, and only PR refs after
the colon (several joined with `, `). merge-gate binds a bare `merge` to that last line
only; a fence, any `<`, a later line, a dialog in or after that message, or more text in
the owner's `merge` message leaves it nothing to bind. That typed message is the live
yes. When it
arrives, and once the PR is ready and CI is green, merge with
`gh pr merge <n> -R <owner>/<repo>`; a successful merge goes straight into step 12, in the
same turn, once Status is set.

## 12. After merge

Run this when the user says the PR merged, when step 11's merge offer succeeds (same turn), or
when Resume finds it merged. It is part of this skill, so it needs no extra yes. This thread
merges only through step 11's merge offer. Run git commands with `git -C <primary clone>`, and
never remove this thread's own checkout.

1. `git fetch origin`, then `gh pr view <n> -R <owner>/<repo> --json state,headRefName,headRefOid,isCrossRepository`.
   Stop unless `state` is `MERGED`.
2. **Eligibility set.** Build ONE list up front from the Run log: the step 7 entry (worktree
   path and branch `<docKey lowercase>/main` from its `step 7 | worktree` line), plus one entry
   per `dispatch` line that records a worktree or branch, holding its task id, path and branch.
   Mark an entry **kept**, with the reason, when any of these holds:
   - **Running:** for a task the Run log attributes to this thread (**Another owner's task**, operations/ownership.md), its `task_status` is not terminal, or shows `hasPendingChildRuns`, unless the task is a stall per **Helper wait** (stages/implement.md): read it, `task_cancel` it, and confirm with `task_status` that it is terminal; the entry is then judged on the rules below.
     A descendant run in progress, `pendingRequestCount` above 0, or an inspection you could not complete keeps it Running.
     Another owner's task is handled per **Another owner's task** (operations/ownership.md): a settled stall, a `thread_not_found` thread or a completed task is not kept Running, and a live one keeps it Running and is checked again after the **Helper wait** interval.
     A task a completion line already covers is skipped.
     An `in-thread` entry is judged per **Line shapes** (**Another owner's task**, operations/ownership.md), never by `task_status`.
   - **Identity mismatch:** the `git worktree list --porcelain` entry at the recorded path has
     a branch other than the recorded one. Match by the record, never by branch name alone. A
     recorded path with no entry and no directory is already removed: not a mismatch, nothing
     to remove.
   - **Locked:** the worktree's entry has a `locked` line.
   - **Dirty:** `git -C <path> status --porcelain --ignored` lists anything but caches.
   - **Not landed:** the worktree's HEAD, or the local branch tip
     (`git log -1 --format=%H refs/heads/<branch>`), fails
     `git merge-base --is-ancestor <sha> <headRefOid>`. This is a deliberate exception to the
     coordinator home's worktree rules ("Landed"), when it has them: a helper's head is never
     the PR head, and the step 7 head may equal `headRefOid`, which the same check passes.
   - **Retained:** the user asked to keep it.

   The rest is the **eligible set**. Items 4-7 act only on eligible entries: a kept entry's
   worktree, local branch, remote branch and thread all stay. An entry that fails a later item
   becomes kept, with the reason, and drops out of the items after it.
3. When the primary clone is on the default branch (`git branch --show-current`), run
   `git pull --ff-only`. Otherwise report it; never switch the primary's branch.
4. For each eligible worktree: `git worktree remove <path>` (never `--force`, never `rm -rf`).
5. For each eligible entry's local branch, the run branch `<docKey lowercase>/main` (the
   parent of every helper branch) included, in this order:
   - Read its tip ONCE: `git rev-parse --verify --quiet refs/heads/<branch>`. No output: the
     branch is already gone; nothing to delete.
   - `git merge-base --is-ancestor <tip> <headRefOid>` must hold.
   - No worktree may have it checked out: `git worktree list --porcelain` has no
     `branch refs/heads/<branch>` line.
   - Delete it with `git update-ref -d refs/heads/<branch> <tip>`, passing the tip read
     above: git deletes the branch only while its tip still equals `<tip>`, atomically, and
     fails otherwise.

   A failed check or a failed `update-ref` keeps the branch, with the reason, and makes the
   entry kept (item 2). This is the only way this skill deletes a local branch. Never
   `--force`.
6. Delete the remote branches of eligible entries. Skip this item when `isCrossRepository` is
   true, and skip any branch whose `git ls-remote --heads origin <branch>` is empty because it
   is already gone.
   - The run branch: `git push --force-with-lease=<docKey lowercase>/main:<headRefOid> origin :<docKey lowercase>/main`.
   - Any other branch, only when its tip from `ls-remote` passes
     `git merge-base --is-ancestor <tip> <headRefOid>`:
     `git push --force-with-lease=<b>:<tip> origin :<b>`.
7. Finish each eligible helper's T3 thread, if it has one (the PR has merged and cleanup is done): settle it with
   `t3_thread_organize`, action `settle`, and confirm it has gone idle (`t3_thread_read`, or `t3_thread_wait` on its run),
   then run `t3-delete-thread <threadId>` and tell the user it was deleted. If the tool refuses the thread as running,
   wait for idle and retry once. A `not-found` result means it is already gone: done, do not settle it.
   When the tool still fails or T3 is not local, leave it settled and tell the user "ready to delete now".
   Deleting a thread also deletes its side chats and cancels their runs. Never archive it (the same rule as `dev-workflow:coordinate-threads` section 6).
8. Check each `Closes` issue with `gh issue view <N> -R <issue's owner>/<repo> --json state`.
   Report any still open (for example, when the PR merged into a branch other than the
   default); closing it is an offer with Skip.
9. Log
   `<date time> | step 12 | cleanup | head <default branch sha> | removed <paths>; kept <paths and reasons>`,
   and report the same list to the user, with any thread links `t3-delete-thread` could not
   delete.
10. Unless a kept entry is still running (step 12 reruns for it later), this is a terminal
   stop (step 0): deregister and release the lock, last. A coordinator's child then reports a
   delivery, not a stop: a normal `DONE:` with the PR URL and state `MERGED`, and the
   `Plan conformance:` and `Conformance args:` lines from the step 11 conformance row that
   covers the merged head (an Exempt row shows `reviewer n/a (Exempt)` in place of a verdict), never `DONE: terminal stop:` (step 0, Terminal stops). When no step
   11 row covers the merged head (the owner merged outside step 11), it sends
   `Plan conformance: none (merged at <sha> without a step 11 row)` with `Conformance args:`
   for that head; the coordinator's own run on `headRefOid` decides, with its merged-PR base
   rule (`dev-workflow:coordinate-threads` section 4). When item 4
   removed the step 7 worktree, `Conformance args:` names `<primary clone>` in its place: the
   script reads commits through it, and a worktree shares its primary clone's objects.
