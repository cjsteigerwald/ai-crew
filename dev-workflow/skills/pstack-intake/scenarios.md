# Behavioural scenarios

Read-only walk-throughs. A reviewer checks the skill (SKILL.md, operations/coordinator.md,
operations/worker.md, stages/deliver.md and the other operations/ files) produces each sequence
and none of the forbidden actions. Run log lines are abbreviated (`<date> |` prefix omitted).
P is a coordinator, S its successor; a worker's successor is W'. Numbers of removed scenarios
are not reused.

## 2. Two units through one call 2

**Given** an approved full item with U1 (AC-1, AC-2, `api/`) and U2 (AC-3, `ui/`), each with
Unit, Live and Perf lines; Routine tier; no PR yet.
**Expected steps:** item 11 runs `git -C <primary> worktree add <path> -b <item-slug>/main <sha40>`
from the snapshot base and logs it; item 12 runs **Delivery choice** (no open PR, so **Delivery
(first run)**), fills the **Implementation prompt** (snapshot path, both units, the Verification
bar, the limits), logs the dispatch and invokes poteto-mode once; it pushes and runs
`gh pr create -R <owner>/<repo> --draft`, reads it back and returns. The worker records the
ledger, confirms every ledger task terminal, then item 13: **Conformance** (Routine: the scripts
and the ONE merged cold reviewer, `matches` for U1 and U2), **Verify** at the PR head, **Ship**
(isDraft true; the docs/specs copies of packet.md and plan.md present, no run-state.md).
**Must NOT happen:** a second worktree, branch or PR; `pull_request_create`; a `gh pr` command
without `-R <owner>/<repo>`; poteto-mode opening the PR ready, merging or writing under
`<handoffs_dir>/`; a pass on tests alone when a Live check did not run.

## 3. Adopted run: the ticket changed on resume

**Given** an adopted old-layout run (`Adopted run: <path>`) past call 2 with a draft PR; its
ticket body now changes AC-2.
**Expected steps:** resume.md items 1-4 (read, lock, mail, reconstruct); item 5 refetches and
diffs against `snapshot.md`: AC-2 changed. **Freshness rules**: first `task_cancel` this
thread's helpers that are not terminal, confirmed with `task_status` (another owner's per
**Another owner's task**); then the reopen part: update requirements.md and plan.md for AC-2,
invalidate every later row for it, rewrite `snapshot.md`; then log `helpers cancelled`; then
the rest: `intake-gate.sh <item-dir> - ac-delta`, a new packet question, and after the consumed
`APPROVED`, call 2 with consolidated scope on the same worktree, branch and PR.
**Run log:** `resume | refetch diff vs snapshot.md: AC-2 text changed | head <sha> |`,
`freshness | invalidated plan, review, verify (AC-2) | head <sha> |`,
`freshness | helpers cancelled: none running | head <sha> |`.
**Must NOT happen:** continuing on the stale plan; editing AC-2 silently; a second PR or branch;
a force-push; rewriting the snapshot before the helper confirm passes.

## 4. Resume after an interrupted poteto-mode run and a pause

**Given** a worker restarts past call 2; the Run log ends with a pause checkpoint naming the
worktree, the note and the helper ids; the `pause-safely` WIP commit is on the item branch; one
helper still shows a pending child run.
**Expected steps:** resume.md: read, claim (`held gen <n>`), drain the inbox, `session-pickup`
reconstructs the worktree, branch, helpers and pause note and returns; **Worktree identity**
passes on all four checks; `task_cancel` each of this thread's helpers and confirm with `task_status` (terminal; a stall per **Helper wait** that still reads not terminal or `hasPendingChildRuns` is cancelled and confirmed terminal, while a descendant run in progress, `pendingRequestCount` above 0, or an inspection that could not complete still blocks); a helper the Run log attributes to another owner is read with `t3_thread_read` per **Another owner's task** (operations/ownership.md), settled when a stall, and never cancelled; status block lists each helper
and its state; then call 2 (fix round) on the same worktree and branch, with no question.
**Must NOT happen:** trusting the WIP commit or a helper's summary as reviewed or verified;
re-invoking while a helper still blocks (that is a held stop with an `OWNER QUESTION:` naming
each task link); a gate marked passed by resume; reusing a worktree whose identity check fails.

## 5. A fix after verify

**Given** a Routine item with review, conformance and verify rows at head A; a fix round lands
commit B.
**Expected steps:** **Freshness rules**: A..B touches code, so the rows no longer cover HEAD
though A is an ancestor; the merged cold reviewer reruns on the delta A..B (scenario 34 for the
conformance part); **Verify** reruns at B; `ready --exec` runs only once every row covers the
PR head.
**Must NOT happen:** marking ready on the old rows; editing an AC so the fix passes; reporting
"behind" for a SHA a rebase removed (that is "not on branch"); the fix round carrying
**Delivery (first run)** or `gh pr create` instead of **Delivery (fix round)**.

## 6. Draft PR with red CI

**Given** call 2 returned with the draft PR open from `<item-slug>/main` and the docs/specs
copies committed; checks are still red after its bounded fixes.
**Expected steps:** **Ship** reads back isDraft true and the ticket references; runs
`t3-pstack:fix-ci` with the Delegate contract (fast-forward pushes to the PR branch only); the
fix commit invalidates review and verify (the doc-copy commit alone did not); re-run
**Conformance** (per **Fix-round conformance re-review**) and **Verify**; checks green; then
`ready --exec`.
**Must NOT happen:** opening the PR ready; `babysit` drive mode; marking ready before review
and verify cover the PR head; fix-ci editing a ticket or writing under `<handoffs_dir>/`.

## 8. Cleanup after a squash merge

**Given** PR #<n> squash-merged at `headRefOid`; the worker consumed `LANDED`; the item
worktree is at `headRefOid`; helper H1 (worktree `<p1>` already gone, branch `<b1>` landed but
checked out by the owner at `<p3>`) and helper H2 (worktree `<p2>`, clean, one unlanded commit).
**Expected steps:** **After merge**: gate `land` prints `LANDED`; post-merge ticket writes with
read-back; ONE eligibility set from the Run log; H2 fails `--is-ancestor` and is kept whole;
`pull --ff-only` in the primary (on its default branch); `git worktree remove` the item
worktree; `<item-slug>/main` deleted with `git update-ref -d refs/heads/<item-slug>/main <tip>`
after one tip read; `<b1>` is checked out at `<p3>`, so H1's entry is kept from there on; the
remote delete uses `--force-with-lease=<item-slug>/main:<headRefOid>`; the `step-13 | cleanup`
line names removed and kept entries with reasons; the worker unpins, posts `DONE: cleaned`,
releases last. The coordinator deletes the worker thread and marks the row Delivered.
**Must NOT happen:** a bare `--force`, `-f`, `branch -D` or `rm -rf`; deleting a branch a
worktree has checked out; acting on a worktree whose branch does not match its record;
switching the primary's branch; deleting H1's or H2's thread while its entry is kept.

## 9. Requirements change during call 2

**Given** call 2 is running with two helpers; one finds AC-1 cannot hold as written, and
poteto-mode stops and returns it.
**Expected steps:** Freshness rules: `task_cancel` each of this thread's running helpers, confirm each with `task_status` (terminal; a stall per **Helper wait** that still reads not terminal or `hasPendingChildRuns` is cancelled and confirmed terminal, while a descendant run in progress, `pendingRequestCount` above 0, or an inspection that could not complete still blocks); then the reopen part: reopen AC-1's rows, update packet.md and plan.md for AC-1
and invalidate every later row for it; then log `helpers cancelled`; then `ac-delta` prints
`REAPPROVE AC-1`, a new packet question goes out, and after the consumed `APPROVED` (a new
snapshot) call 2 reruns with consolidated scope on the same worktree, branch and PR.
**Run log:** `freshness | AC-1 changed (user): invalidated plan, review, verify | head <sha> |`,
`freshness | helpers cancelled: <id1>, <id2> | head <sha> |`.
**Variant (helper still blocks):** a helper still has a descendant run in progress after the cancel: log `freshness | requirements change blocked by <id> | head <sha> | trigger poteto-mode scope stop: AC-1`, a held stop (lock, pin and registration kept), AC-1's rows not reopened; Resume item 1 reruns the confirm.
**Must NOT happen:** re-invoking poteto-mode while any helper still blocks (this thread's not confirmed terminal, or another owner's live per **Another owner's task**);
a helper editing AC-1, packet.md or plan.md; a new branch, worktree or PR; a force-push.

## 9b. Held requirements change on a fresh item, resumed

**Given** a fresh item (no `Adopted run:` line, no `snapshot.md`) held as scenario 9's variant:
its Run log ends with `freshness | requirements change blocked by <id> | head <sha> | trigger poteto-mode scope stop: AC-1`
and no later `helpers cancelled` line; its thread restarts.
**Expected steps:** resume.md items 1-4; item 5 reruns deliver.md's helper confirm, adopted or
not: `<id>` is now terminal, so the reopen part runs once for AC-1 (packet.md and plan.md
updated, later rows invalidated), then `freshness | helpers cancelled: <id> | head <sha> |`;
the promotion and the refetch are skipped (not adopted); then the rest of **Freshness rules**: `ac-delta` prints
`REAPPROVE AC-1` and a new packet question goes out. **Variant:** `<id>` still has a
descendant run in progress: hold again, an `OWNER QUESTION:` naming its link.
**Must NOT happen:** skipping the confirm because the item is not adopted; re-invoking
poteto-mode with the `blocked by` line still open; a refetch or `snapshot.blocked.md` for a
fresh item; `DONE: terminal stop:` for the held stop.

## 10. Large Jira item, multi-session

**Given** a prompt naming Jira `PROJ-571`, repo `owner/repo`; call 1's plan has U1 and U2 and
the item spans two sessions.
**Expected steps:** the worker fetches PROJ-571 as input (`getJiraIssue`); packet.md's
`## Sub-issues` lists a GitHub parent and U1, U2 as sub-issues; ONE packet approval covers
them; item 10 creates exactly those after `approve`, each read back, before the checkout and
the PR. The PR title carries `PROJ-571` after any conventional-commit prefix; `Refs` lines turn
into `Closes` only when every active AC of that issue is verified at the PR head.
**Variant, single PR (AC-21):** a one-session item lists `none (single PR)`: no
`gh issue create`, no sub-issue question.
**Must NOT happen:** a sub-issue question; creating an issue the snapshot does not list; Jira
sub-tasks; closing an issue by hand before the merge.

## 11. Worker handoff at TRIGGER

**Given** a worker at gen 1, past item 12, gets `intake-budget.py` exit 1.
**Expected steps:** W1 finishes the step, every task terminal; W2 writes handoff.md
(operations/handoff.md) and run-state.md `State: handing-off`, `Successor-title:`,
`Lock: released`; W3 posts `MOVED: pending <successor title> gen 1`; W4 releases; W5 posts
`handoff launching: <successor title>` and launches W' with `predecessor-thread:`, the
handoff.md path and the delete tool. The coordinator marks the row `moving`. WS1: W' waits for
the predecessor to idle, deletes it and confirms `thread_not_found`, pins, reads handoff.md;
WS2 claims gen 2; WS3 posts `MOVED: now <threadId> gen 2`, drains the inbox, continues at the
step handoff.md names. The coordinator updates the worker link (gen 2 above gen 1).
**Must NOT happen:** a handoff on exit 2; a write after W4; W' writing before its claim; the
coordinator re-pointing anything.

## 12. Routing picks a prohibited playbook

**Given** call 2; poteto-mode's router picks `autopilot-full`.
**Expected steps:** poteto-mode stops and returns (the prompt's limits); the worker re-invokes
once naming the recorded `Implementation playbook:`; a second prohibited pick is a terminal
stop. No owner question.
**Must NOT happen:** any step of a **Prohibited playbook**; a merge or a ready PR; a question to
the owner about the pick.

## 13. Stale lock: confirmed by a person

**Given** a replacement worker U (`Recover item: <item-dir>`) past call 2; `<dir>/owner.lock`
names thread T, generation 2; U's claim exits 3 with `owner thread T gen 2`.
**Expected steps:** U applies **Stale lock**: keeps T and gen 2 from that line, reads T with
`t3_thread_read`, and reads with `t3_thread_read` the child thread of each Run log `dispatch`
line that no completion line covers. U holds no lock to post with, so its one question is sent
with no M-id and the coordinator records it as `Q-<n>`.
- **Live owner:** T has an active run, or a dispatched task's child thread has a run in
  progress, a descendant run in progress, `pendingRequestCount` above 0, or an inspection U
  could not complete. U stops and reports T's link, gen 2 and each live task. Nothing moves.
- **Stalled task:** a dispatched task that is a stall per **Helper wait** (operations/worker.md)
  is not live, whether it reads not terminal or `hasPendingChildRuns`; U lists it in the
  question and settles it on yes, and never `task_cancel`s it.
- **Deleted helper thread:** a dispatched task whose child thread read returns `thread_not_found` for a well-formed id has no run and is not live; U lists it in the question by its link and logs its completion line after **Claim**.
- **Completed task:** a dispatched task whose latest run is terminal, with no descendant run in progress and `pendingRequestCount` 0, is not live; U logs its completion line after **Claim**.
- **Deleted earlier owner:** an `in-thread` dispatch line attributed to an earlier owner whose thread read returns `thread_not_found` has no active run and is not live; it does not stop the takeover.
- **Idle owner:** T is idle and no dispatched task is live. U asks ONE question, listing each stall and each not-found thread by its thread link: take over the run from T gen 2? On yes, U settles each stalled child thread with `t3_thread_organize`, then runs `move-stale <docdir> T 2`,
  which moves the lock to `owner.lock.stale-2-<UTC timestamp>`, never into an existing path;
  then U runs **Claim** (gen 3), logs the claim and the move, then one completion line per settled stall, not-found thread and completed task, and goes on with Resume.
  T's next **Hold** fails and T stops. On no, U stops.
- **Owner changed before the move:** `move-stale` exits 3 naming the new owner V; U reports V
  and stops.
- **Unknown owner:** the claim prints `owner unknown`; on yes `move-stale <docdir> unknown unknown`.
- **Own lock with no generation:** `owner thread U gen unknown`; U skips reading itself, asks,
  and on yes runs `move-stale <docdir> U unknown`.
**Run log (idle owner, yes):** `owner | claimed gen 3 | head <sha> | thread <U link>`,
`owner | stale lock moved to <dir>/owner.lock.stale-2-<ts> (user) | head <sha> | owner <T link> gen 2`.
**Must NOT happen:** moving the lock without the owner's yes; moving it while T or a dispatched
task is live; moving a lock whose owner is not the one asked about; U writing before its claim.

## 14. A retry before the PR exists

**Given** call 2's first invocation: **Delivery choice** finds no open PR, so the prompt carries
**Delivery (first run)**; the router picks `autopilot-full` and poteto-mode stops before any PR.
**Expected steps:** the worker re-invokes naming the recorded playbook; **Delivery choice** runs
again, still finds no PR, so the prompt carries **Delivery (first run)** again, and that run
opens the draft PR. Every later invocation finds exactly that PR and carries **Delivery (fix
round)** with its number.
**Must NOT happen:** the second invocation carrying **Delivery (fix round)**; `gh pr create`
while an open PR for the branch exists; picking one of two open PRs (an identity stop).

## 15. Start over

**Given** an item past call 2; the owner tells the coordinator "start over"; the coordinator
relays it as an `ANSWER` reply; the worker holds the item lock at gen 3.
**Expected steps:** the worker consumes the reply and keeps the lock throughout; moves every
item file except `prompt.md`, `owner.lock`, the mutex, `outbox.md` and `inbox.md` into
`<item-dir>/old-<YYYYMMDD>/` (`-2`, `-3` when taken); lists the old branch, worktree, PR, piece
branches and sub-issues and asks about all of them in ONE `OWNER QUESTION:`; then starts again
at item 2 with no approved snapshot.
**Must NOT happen:** moving `owner.lock`; a window with no lock; archiving into an existing
dir; one question per leftover; a worktree reused without **Worktree identity**.

## 16. Helper adds an out-of-plan file

**Given** an approved plan with U1 (AC-1), `Files: api/export.py`; a helper also edits
`api/utils.py` under `Slice: U1`; the PR is at `<sha2>`; no amendments.md.
**Expected steps:** **Conformance** runs the scripts before any tier reviewer:
`plan-conformance: FAIL 1 deviations @<sha2>`, `FAIL OUT_OF_PLAN api/utils.py`; the cold
reviewer reports `extra` for the hunk. **Resolve**: AC-1 is met without it, so revert (the
default), never asked of the owner: a fix round adds a revert commit and drafts a follow-up.
The script reruns on the full range: PASS with `WARN REVERTED api/utils.py`, recorded as resolved
by revert; no full-rerun trigger holds, so the reviewer reruns on the delta and reports U1
`matches`; then the tier's diff reviewers.
**Must NOT happen:** diff reviewers before the script PASS; an `OWNER QUESTION:` about the
deviation; a force-push; editing plan.md to fit the diff; the reviewer brief carrying the
packet, a sketch or the mail.

## 17. Amendment an approved AC needs

**Given** as 16, but call 2 returns a deviation: U1 also needs `api/schema.py`, since AC-1
cannot pass without it.
**Expected steps:** the deviation is resolved before anything else runs (no owner question):
the worker writes amendments.md with `A-1: U1 +api/schema.py: AC-1 needs it: export needs the new column (<YYYY-MM-DD>)`,
reruns call 2 with `Amendments (read-only):` set, and copies the file to
`docs/specs/<item-slug>-amendments.md` (`Slice: docs`). `plan-conformance.sh --require-ac-ref`
prints PASS; the `conformance` row records the amendments sha256. A later `A-2` changes it, so
the row reruns (trigger (b)).
**Must NOT happen:** an amendment naming no AC, or adding or widening an AC; a helper writing
amendments.md; editing an existing `A-<n>` line or plan.md; a PR head without the copy.

## 18. Plain prompt, no ticket

**Given** the owner types "add a --dry-run flag to the export script" into the coordinator.
**Expected steps:** **New prompt**: the title file, `slug`, `safe-dir --new`, then `seen` for
its forward id naming that item, `<item-dir>/prompt.md`, a `queued` row last; **Launch** a
worker whose brief points `Owner prompt:` at that file. The worker's first message restates the
goal and the smallest change; it fetches nothing (no ticket named) and goes on with item 3
(AC-45). **Variant (crash after `seen`):** the replay's `seen` prints `already <item>` for an
item with no `prompt.md` or no registry row, so the coordinator removes the replay's empty dir
and finishes that item (its `prompt.md`, then its `queued` row), with no "already" reply.
**Must NOT happen:** asking which ticket was meant; a ticket-first stop; the prompt text inlined
in the brief or on a command line; the crash variant replying `already` for an item it never
queued, or queuing a second item for the same id.

## 18b. coordinate-threads conflict

**Given** the coordinator loaded `dev-workflow:coordinate-threads` at first start; a worker
nears its budget, and a worker's PR is ready.
**Expected steps:** each **coordinate-threads precedence** row wins over the phrase it quotes:
the worker reads its own budget and hands off itself (no "When a child is over budget, tell
it"); the branch is `<item-slug>/main`; the coordinator merges on the owner's typed `merge`,
never asking who merges; it stays pinned through close-out (AC-72).
**Must NOT happen:** a coexistence stop; following a quoted coordinate-threads phrase the table
overrides; a coordinator question about merging.

## 19. A failed AC at close-out

**Given** `owner/repo#12`, AC-1 and AC-2 active; review and conformance rows cover the PR head;
the verify row records AC-1 `verified` and AC-2 `failed`.
**Expected steps:** **Ship** keeps `Refs owner/repo#12` and the body lists AC-2's result;
`ready --exec` prints `FAIL AC`: a fix round (dropping the AC is a requirements change). After
the fix, Conformance and Verify rerun; with both verified the line becomes
`Closes owner/repo#12`, `ready --exec` prints `MARKED ready`, and the worker posts
`DONE: ready owner/repo#12 @<sha40>`. The coordinator runs M2-M3: its short final message (no code fence, no HTML) ends with the plain line `Ready to merge: #<n>` after a blank line, asking the owner to type `merge` alone.
**Must NOT happen:** marking ready, merging or closing #12 while AC-2 is failed; `Closes` while
an active AC is not verified; editing AC-2 so it passes.

## 20. Ticket comment with read-back

**Given** the item's own ticket `owner/repo#12`; after `ready` OPEN at the current head the worker
posts a comment reporting the PR as ready.
**Expected steps:** the worker writes the text to a file, posts it, saves the read-back to a file
and runs `intake-readback.sh comment <written-file> <readback-file>`: `CONFIRMED`. **Variant, not
confirmed:** exit 1: log `write not confirmed` and name it in the next `DONE:`.
**Must NOT happen:** a live yes per write; a write to a ticket other than the item's own or a
confirmed equivalent; the comment before a fresh `ready` OPEN at that head.

## 21. Run state stays out of the PR

**Given** a full item past **Ship**; the PR head has `docs/specs/<item-slug>-requirements.md`
and `-plan.md`; the worker appends Run log lines and Verification rows to run-state.md.
**Expected steps:** run-state.md writes change nothing in the PR. Only packet.md, plan.md and
amendments.md are copied (**Item kinds**); a stale copy is refreshed in a `Slice: docs` commit,
which never invalidates a row (**covers**).
**Must NOT happen:** a copy of run-state.md, handoff.md, the mailboxes, `prompt.md` or
`approvals/` in the repo; a doc-copy commit for a run-state.md-only change.

## 22. Terminal stop: code item on a read-only repo

**Given** a code prompt whose repo the home index marks read-only.
**Expected steps:** the coordinator's **New prompt** stops there and tells the owner; a worker
that meets it at item 3 makes a terminal stop: last Run log line, unpin, post
`DONE: terminal stop: <reason>` with `Plan conformance: n/a (terminal stop)`, then release the
lock last.
**Must NOT happen:** `owner.lock` left behind; any write after the release; the `DONE:` after
the release; a worktree, branch or packet for the item.

## 22b. "skip" on Review is refused

**Given** a worker at deliver.md's **Review**, holding the lock; the owner says "skip" on the
review.
**Expected steps:** a non-skippable stage (SKILL.md **Non-skippable stages**), so the run
stops: cancel this thread's helpers running **Review** (`task_cancel`, confirmed terminal; another owner's per **Another owner's task**, naming each live task by its link), log the refused
skip, then the terminal stop of scenario 22 with `DONE: terminal stop: skip refused at Review`
and the draft PR's URL. A later "continue" on the item restarts at **Review**.
**Run log:** `step <n> | skip refused, run stopped (user) | head <sha> |` (its last line before
the release).
**Must NOT happen:** the review skipped or marked passed; the run continuing past **Review**;
`owner.lock` left behind.

## 25. Cancel

**Given** an item past call 2 with draft PR #40; the owner tells the coordinator "cancel".
**Expected steps:** the coordinator relays it as an `ANSWER`; the worker consumes it,
`task_cancel`s its tasks and confirms each (a task still blocking is named as pending work, not
re-checked), sets Status Cancelled, logs `cancel | cancelled at <lifecycle step> | head <sha> | dirty: <paths or none>`,
and posts ONE `OWNER QUESTION:` offering to close the draft PR, the open sub-issues and to comment
on the ticket, each skippable; it makes the chosen writes with read-back, then the terminal stop:
`DONE: terminal stop:` names #40 `CLOSED`, release last.
**Must NOT happen:** "nothing is pending" while a task blocks; a write after the release;
reviving the item silently later.

## 26. Manual AC

**Given** a code item past Approval; AC-2's method is manual by owner (a visual check); AC-3 is
a doc-content manual AC.
**Expected steps:** **Verify** posts `OWNER QUESTION: manual AC-2` with the check and ends the
turn; the coordinator relays it (an owner-only ask); the answer comes back as an `ANSWER`, and
AC-2 is recorded `verified`, "owner confirmed <date>". AC-3 the coordinator answers itself.
**Must NOT happen:** settling AC-2 from plan.md or call 2's evidence; asking the owner about
AC-3.

## 29. A worker labels a ready PR as a terminal stop

**Given** worker W of item I posts `DONE: terminal stop: <reason>` with
`Plan conformance: n/a (terminal stop)` and PR #12's URL; the coordinator's
`gh pr view 12 -R <owner>/<repo> --json state,isDraft` shows `OPEN`, `isDraft` false.
**Expected steps:** coordinator.md **Terminal stop**: under hold, `intake-mail.sh handling`
for W's M-id, then the row for I becomes `stopped` with the reason. The coordinator reads PR #12
and tells the owner the item, the reason and PR #12 as it read it (open, not a draft), a
mismatch with a stop that delivered nothing; then it acks. No offer: the turn's last message
holds no `Ready to merge: #12` line for I. **Variant, crash after `handling`:** the coordinator
stops after `handling` and before the ack; at the next pass `unacked` prints `recheck <M-id>`,
and it re-reads PR #12, tells the owner again, then acks. **Variant, merged:** the read
shows `MERGED`: reported as such, still no offer and no merge. **Variant, unreadable PR:**
`gh pr view` fails: the row is `stopped` and the owner is told the PR state is unknown.
**Must NOT happen:** the row left `running`; an offer, a merge or `landed` on the worker's
label; reporting the PR state the message claims over the coordinator's own read; an ack before
the owner is told.

## 31. A formatted Jira comment confirms

**Given** a Jira comment with a bulleted AC list and a bold heading; the read-back body is the
tracker's rendering.
**Expected steps:** `intake-readback.sh comment` strips list and emphasis markers, trims, makes
LF and collapses whitespace on both sides: `CONFIRMED`. **Variant, edited by someone else:** a
teammate changed a bullet before the read-back: `NOT_CONFIRMED` with the diff.
**Must NOT happen:** comparing the markup as written; confirming on id and author alone.

## 32. Exempt run: scripts only

**Given** an Exempt item (a docs-only diff, `docs/guide.md`; no behavioural or factual load);
one unit with its Unit, Live and Perf lines; call 2 returned the draft PR at `<sha>`.
**Expected steps:** **Conformance** picks Exempt on the actual diff, runs `plan-conformance.sh` (PASS) and
`intake-coverage.sh` (exit 0), and dispatches no model reviewer; records the `conformance` row
with the script's first line, FAIL/WARN set `none`, `coverage PASS` and
`reviewer n/a (Exempt)`, and the `review` row `exempt (docs only) @<sha>`; **Verify** checks
each active AC; `ready --exec` passes (the script-only row satisfies Exempt) and `DONE: ready`
carries `Plan conformance: plan-conformance: PASS 0 deviations @<sha>`; no
`dispatch` line for a model reviewer.
**Must NOT happen:** a cold reviewer, `interrogate` or `thermos` dispatch for the Exempt diff;
`ready` blocking on a missing reviewer verdict; a conformance row with no FAIL/WARN line set.

## 33. Routine run: one merged cold reviewer

**Given** a Routine item (two files, under 150 lines, no called signature changed); call 2
returned the draft PR at `<sha>` and ran no diff reviewer.
**Expected steps:** **Conformance** picks Routine, runs the scripts (PASS), then the ONE merged cold reviewer
dispatch of **Conformance**, item 2 (stages/deliver.md): correctness findings and per-unit
verdicts. The worker records the `conformance` row and, once the findings are dispositioned,
the `review` row (`merged cold reviewer`); `ready` accepts both. **Mechanical variant:**
for a dependency bump the same reviewer runs conformance-only (no correctness findings); the
review row is `exempt (mechanical: dependency bump) @<sha>` and the conformance row carries the
per-unit verdicts.
**Must NOT happen:** a second model dispatch (`interrogate` or a separate conformance reviewer)
for Routine; the reviewer brief carrying the packet, a sketch or the mail; a same-family
reviewer; a correctness-findings pass in the mechanical variant.

## 34. Bounded fix round, then full rerun on a trigger

**Given** a Full item with a `conformance` row at head A (script PASS, U1 and U2 `matches`,
FAIL/WARN set `none`, amendments none, Base `<merge-base>`); a fix round lands B touching U1.
**Expected steps:** the script reruns on the full `<merge-base>..B` (PASS, no new line) and the
full-rerun triggers are checked: hashes unchanged, no requirements change, `intake-covers.sh`
says `DELTA 1 commits behind`, merge-base unchanged, the prior row has verdicts. None holds, so the reviewer reads only `A..B` with the
prior verdicts and open findings and reports U1 `matches`. The new row records Base
`<merge-base>` and `delta from A`. **Then** an amendment `A-1`: trigger (b) (amendments.md sha256 differs from the prior row) holds, so the
reviewer reads the full `<merge-base>..<head>`. **Then** a merge of the default branch: the
merge-base moved and `intake-covers.sh` lists a `merge` line (trigger
(f)), so the reviewer reads the full range again.
**Must NOT happen:** the script running on the delta only; a delta read after a trigger holds; a
delta brief carrying the packet; trusting a delta read after `NOT_ON_BRANCH`.

## 35. Entry order (AC-3)

**Given** three threads invoke the skill: A, titled P's successor title, has a first message
holding `predecessor-thread: <P>`; B was launched with a worker brief; C gets a plain prompt.
**Expected steps:** A runs S1-S5 and never forwards; B is a worker; C runs the `:` marker
(`solo: D4`), `intake-config.sh resolve`, writes `self-title.md`, `prompt.md` and `titles.md`
under `<intake-root>/entry/<self-id>/` with the Write tool, reads `intake-mail.sh current`,
runs `intake-entry.sh` and acts on its one decision, then removes its own entry dir.
**Must NOT happen:** a successor forwarding; C writing before the marker; a title on a command
line.

## 35b. A quoted `predecessor-thread:` marker deletes nothing (AC-3)

**Given** the owner pastes into a new thread D, titled `Review notes`, an old launch prompt whose
lines include `predecessor-thread: <P>`; P is the live coordinator, titled `Intake home`.
**Expected steps:** coordinator.md **Entry** step 1: D reads P's title (`t3_thread_read`); D's
title is not `Intake home (1)`, so the line is quoted text and D goes on at step 2 (the marker,
the entry files, `intake-entry.sh`), which forwards the prompt to P like any other.
**Variant, later turn:** thread E is titled `Intake home (1)`, P's successor title, but its first
message holds no `predecessor-thread:` line; in a later turn the owner pastes a prompt holding
`predecessor-thread: <P>`. E reads its first message (`t3_thread_read` on itself,
`afterPosition=-1`, `limit 1`), finds no marker there, so the line is quoted text and E goes on
at step 2.
**Must NOT happen:** S1 for D or E; D or E settling or deleting P, or waiting on it; D or E
claiming the lock.

## 36. Forward to a live coordinator (AC-3, AC-82)

**Given** the lock owner P is live; the owner types a prompt into another thread E.
**Expected steps:** `FORWARD <P> unconfirmed`: E makes the id with `intake-mail.sh fwd-id <origin-threadId> <text-file>`,
sends P (mode `queue`) the verbatim prompt, its link and the `Forward-id:` line, and ends its
turn. P records `seen` and queues the item.
**Variant, confirmed:** `FORWARD <id> confirmed` sends, waits once with `t3_thread_wait`, re-reads
`current`; both unchanged, it recomputes with the target in `--unresponsive`.
**Must NOT happen:** E making an item file, worktree or launch; E waiting after an unconfirmed
forward.

## 37. Two items; never snooze (AC-4, AC-5, AC-54, AC-55)

**Given** one item running; the owner types a second prompt into the coordinator.
**Expected steps:** a second item dir and `queued` row, a second worker launched, one tagged
line; the reply lists running items (item, worker link, phase, waiting on, PR). With no row
`offered`, the coordinator waits on pending workers or watches their PRs and never ends a turn
silently while one is pending; it must never snooze a worker.
**Must NOT happen:** a second coordinator; an item cap.

## 38. Short packet: call 1 stops at its step 1 (AC-9, AC-17)

**Given** a 1-2 file item with an obvious approach.
**Expected steps:** item 5 drafts the restatement and AC; call 1 (Multi-phase plan) stops at
its step 1 ("skip the plan"); the worker writes the short packet (`## Files`, no plan.md) and
runs `intake-coverage.sh` with packet.md twice until exit 0. The coordinator shows packet.md
whole; the approval's first line is `<packet sha12> -`; the gate's `approve` takes `-` for the
plan.
**Must NOT happen:** a plan.md for the short item; a second approval.

## 39. R7 plan (AC-18, AC-25)

**Given** a larger item.
**Expected steps:** call 1 writes plan.md in the R7 form (units with Files, Tests paths,
Unit, Live, Perf and an AC map); `intake-coverage.sh` on packet.md and plan.md exits 0; the
coordinator shows packet.md whole and plan.md as its path plus unit titles only, and asks ONE
question.
**Must NOT happen:** plan.md shown whole; an AC range in an AC map.

## 40. Owner plan edits (AC-19)

**Given** the owner's prompt file holds their own five-step plan.
**Expected steps:** it is the starting plan; each change the worker makes is listed in packet.md
`## Changes to your plan` with why; unchanged owner lines stay byte-identical.
**Must NOT happen:** a silent reword; dropping an owner step without listing it.

## 41. Product batch; "just build it" (AC-15, AC-23)

**Given** two product calls no run can settle and three technical unknowns; the owner later
answers one call and says "just build it" for the other.
**Expected steps:** technical facts are settled from code and docs, each `assumed (agent)
<evidence>`; the two calls go in ONE `OWNER QUESTION:` (at most four). The answered call is
recorded with the owner's words; the other becomes a `## Deferred` row with the owner's words,
which never counts as settled.
**Must NOT happen:** a gap-table interview; one question per call; a deferred row marked
settled; a technical fact asked of the owner.

## 42. Stop boundary with interrogate seats (AC-16, AC-22)

**Given** a Full item before its `APPROVED` reply is consumed.
**Expected steps:** the plan pass runs `t3-pstack:interrogate` on plan.md with the configured
seats (at most two rounds, `round <n>/2`); a prototype call 1 runs writes only under
`<item-dir>/prototypes/`. After `consumed R-<n>`, the item branch, commits and
`gh pr create --draft` need no other gate.
**Must NOT happen:** before the consume: an Edit or Write outside `<item-dir>`, code-writing
delegation, a branch, commit, `git push` or `gh pr create --draft`.

## 43. Re-approval vs deviation (AC-20)

**Given** an approved snapshot; later edits to packet.md or plan.md.
**Expected steps:** `intake-gate.sh <item-dir> - ac-delta`: an AC added, dropped or changed
prints `REAPPROVE AC-<n>` (exit 1): a new packet question. A changed implementation field
(`Change:`, `Result:`, `Depends on:`, `AC map:`) or verification field (`Unit:`, `Live:`,
`Perf:`) with no AC change prints `DEVIATION <field>` (exit 4): reverted and drafted as a
follow-up, never silent. An editorial edit prints `NO_DELTA`.
**Must NOT happen:** call 2 on an unapproved AC change; a deviation kept without a revert or a
follow-up.

## 44. Non-code item, read-only repo (AC-11)

**Given** "summarize how auth works in owner/repo"; the repo is read-only.
**Expected steps:** the worker runs the matching playbook, reads the repo only, writes
`<item-dir>/result.md` and posts `DONE: <one line>` naming it.
**Must NOT happen:** a packet, PR, branch, commit or code worktree; a write to the repo.

## 46. Pieces (AC-12, AC-60, AC-74)

**Given** an approved packet whose `## Pieces` lists `api` and `ui`.
**Expected steps:** on `DONE: approved <k> <sha256> base <sha40>` the coordinator launches one
piece worker per piece (snapshot path, sha256, base). Each claims its piece lock, checks the
snapshot copy's sha256 first, works on `<item-slug>/<piece>`, pushes with no PR and posts
`DONE: piece`. The integration worker copies the piece's follow-ups, merges
`origin/<item-slug>/<piece>` into `<item-slug>/main` (no force), pushes and posts
`DONE: integrated`; the coordinator relays `INTEGRATED`; the piece worker removes its worktree
and branch once its tip is an ancestor, unpins and posts `DONE: cleaned`. ONE PR for the item.
**Must NOT happen:** a PR per piece; a piece worker editing packet.md or plan.md; a piece starting
on a sha256 mismatch.

## 47. Coordinator handoff (AC-33, AC-59)

**Given** P at gen 4 gets `intake-budget.py` exit 1 with no merge pending.
**Expected steps:** H1-H4 under hold (handoff.md with the offered rows, open `nudged` and last
`checked` records, `vault: pending`; `State: handing-off`, `Successor-title: <title> (N+1)`,
`Lock: released`; release); H5 posts `handoff launching:` and launches S with
`predecessor-thread: <P>`; H6 ends the turn. S1: S waits for P to idle, reads it (gap check),
settles and deletes it; S2 claims gen 5; S3 rewrites coordinator.md, replaces the tagged line,
pins; S4 drains `unacked`; S5 dispatches the vault writer for P's note.
**Must NOT happen:** P rewriting `Current` or sending wakes; P writing after H4; S pinning
before the delete; the old tagged line marked forwarding.

## 48. Ceiling entry by warning and by denial (AC-63, AC-71)

**Given** a coordinator whose context-budget-gate warning holds "ceiling is reached";
**variant:** its Bash call is denied with "BLOCKED by context-budget-gate".
**Expected steps:** from that point the ceiling form: no `intake-budget.py`, `hold` or
`unacked`; hold is a Read of `<intake-root>/owner.lock/owner`; the drain is left to S; the
handoff runs its ceiling column.
**Must NOT happen:** a retried Bash call; a handoff on the UNAVAILABLE exit.

## 49. Ceiling handoff (§5a S2 (a))

**Given** P at the ceiling.
**Expected steps:** H1-H3 by Read and Edit; H3 writes `Lock: left-held gen <g>`; H4 skipped; H5
with T3 tools only. S1 deletes P; S2's claim exits 3 with the owner P at gen g and
`Lock: left-held gen <g>`: the left-held branch. S writes `stale-asked.md`, asks ONE Stale
question naming P, gen g and "planned ceiling handoff; P deleted at S1"; on yes `move-stale`,
then claim; S removes the record at S3.
**Must NOT happen:** a STALE decision for an entrant while S runs this branch (row 5b forwards
to S); P's messages holding a Ready line.

## 50. Legacy run adopted with its amendments (AC-29, AC-50, AC-76)

**Given** "continue PROJ-571" for an old-layout run with amendments.md through `A-3` and no lock.
**Expected steps:** the coordinator runs `intake-adopt.sh <docdir> <coord-dir>` in place: the
row records `Legacy amendments through: A-3`; a worker launches with `Adopted run: <path>`; every
conformance call passes `--legacy-through A-3`. A held lock exits 3 and **Stale lock** decides.
**Must NOT happen:** a legacy-doc question; moving or renaming the old dir; an A-4 without an
AC naming passing.

## 51. Gone or doubled coordinator (AC-51, AC-58)

**Given** the lock owner thread is gone; **variant:** two tagged lines are live.
**Expected steps:** gone owner: `STALE <owner> <gen>`, one owner question, on yes
`intake-lock.sh move-stale <intake-root> <id> <g>`, claim, keep `Slug:`. Two live lines: the
prompt goes to the lock holder by the entry table (`FORWARD <owner>`); the other takes no new
items.
**Must NOT happen:** a takeover without the owner's yes; two threads both queueing items.

## 52. Crash recovery per X-row (AC-68)

**Given** P crashes at each handoff point.
**Expected steps:** the next entry decides by the table: after H1-H2 (X-a), P gone gives
`STALE`; after H3 (X-b), P stopped gives P itself `RESUME H4`; after H4 (X-c), P stopped gives P
`RESUME H5`, P gone gives `CLAIM` keeping `Slug:`; S gone after S1 gives `CLAIM` (row 7); S
stopped after S2 (X-g) gives S `RESUME S3`; a crash mid-drain at S4 (X-i) drains again at the
next pass.
**Must NOT happen:** a recovery outside the entry table; a second claim of a live lock.

## 53. Relay crash (AC-70)

**Given** the coordinator relays an owner answer (R1-R7) and crashes at each point.
**Expected steps:** after R2, `unacked` prints `recheck` or `ask`: re-ask unless the gap check
finds the answer; after R4 or R5, `resend R-<n> re: <M-id>`: resend, never re-ask; the worker
ignores a reply it already consumed; after `consumed` without `effect`, the worker's `inbox`
prints `redo R-<n>`: check the effect before acting.
**Must NOT happen:** an answer asked twice; an action done twice.

## 54. Prod check (AC-53)

**Given** an AC needs a prod check.
**Expected steps:** the worker posts the prod-command permission as an `OWNER QUESTION:`; after
the yes it runs the check as a `delegate_task` in the AVD linked environment (`environmentId`
from `t3_environment_links`), per `docs/avd-prod-checks.md`; the result returns to the worker.
**Must NOT happen:** running it on the Mac; a lock or outbox on the AVD.

## 57. Follow-ups before delete (AC-37)

**Given** an item with two drafted follow-ups; its PR landed.
**Expected steps:** before any worker thread of the item is deleted, the coordinator shows the
follow-ups as ONE list and one question; the live worker creates the chosen ones (F-file
`created: pending`, `gh issue create`, URL, effect). None drafted: no question.
**Must NOT happen:** deleting the worker first; one question per follow-up.

## 58. Launch retry and double failure (AC-29, AC-33, AC-80)

**Given** H5's `t3_thread_launch` fails.
**Expected steps:** launch retry: P lists by exact title with the identity check, finds none,
retries once with no owner question; it succeeds. **Variant, double failure:** the second fails
and a listing finds none: P claims gen g+1, `State: active`, posts `handoff aborted: <successor title>`,
reports the error (a report, not a question) and retries at the next pass after the orphan
sweep.
**Must NOT happen:** an owner question about retrying; a third launch in the same pass.

## 59. Broad ask (AC-15, AC-29)

**Given** "make the export faster".
**Expected steps:** the worker restates the goal and the smallest change, drafts testable AC
from the code, records each technical assumption with evidence, and batches only product
calls in one `OWNER QUESTION:`.
**Must NOT happen:** a sharpen offer; a rewrite offer; an interview.

## 60. HEAD behind the PR head (AC-56)

**Given** the worktree HEAD is an ancestor of the PR head (a fix-ci push).
**Expected steps:** **Verify** runs `git -C <worktree> merge --ff-only <head>` and reports it in
the next `DONE:`. **Variant:** HEAD is not an ancestor: an identity `OWNER QUESTION:`.
**Must NOT happen:** verifying an older HEAD; a reset or force.

## 61. Typed merge (AC-41)

**Given** row #41 is `offered`; the owner types `merge` between turns.
**Expected steps:** M5 re-runs gate `land` (OPEN, head from that line); M6 records
`handling ... land 41`, then `gh pr merge 41 -R <owner>/<repo> --match-head-commit <sha40>`;
M7 records `landed`, writes and sends the `LANDED` reply, acks.
**Variant, redo after M6:** gate prints `LANDED`: record only, never a second merge.
**Must NOT happen:** a head from the owner's text; an AskUserQuestion before M5-M7.

## 62. Mark ready after a new push (AC-40)

**Given** the worker ran `ready --exec`; a fix-ci push lands before the coordinator's offer.
**Expected steps:** the gate sees `HEAD MOVED` (ready undone): **Conformance** at the new head,
then `ready --exec` again and a new `DONE: ready ... @<sha40>`.
**Must NOT happen:** an offer naming the old head; a merge without `--match-head-commit`.

## 63. Issue close before merge (AC-77)

**Given** a `Closes` issue of the item; the PR is ready but not merged.
**Expected steps:** the issue stays open until the worker consumes `LANDED` and gate `land`
prints `LANDED`; **After merge** closes it only when it is still open (read-back).
**Must NOT happen:** closing the issue before `LANDED`; a Jira done transition before merge.

## 64. Sub-issue before PR (AC-20, AC-21)

**Given** a multi-PR item whose snapshot lists two sub-issues.
**Expected steps:** item 10 creates exactly those after `approve`, each read back, before item
11's checkout; the PR body carries their reference lines.
**Must NOT happen:** creating them before approval or after the PR; an unlisted issue.

## 65. Non-code ticket comment (AC-77)

**Given** a non-code item whose result is a comment on its ticket.
**Expected steps:** the worker posts it with read-back and no gate (`intake-readback.sh comment
<written-file> <readback-file>`), then `DONE:` naming `result.md` and the comment.
**Must NOT happen:** a `ready` gate for it; a PR.

## 66. Launch reported failed but created (AC-80)

**Given** H5's launch returns an error, but the thread was made.
**Expected steps:** P lists by exact title, reads the found thread's first message, finds
`predecessor-thread: <P>`, and counts it launched (H6).
**Must NOT happen:** a second launch; deleting the found successor.

## 67. Same title, not my successor (AC-80)

**Given** H5 failed; a thread with the successor title exists but its first message has no
`predecessor-thread: <P>` line.
**Expected steps:** it is neither counted nor deleted; P retries the launch.
**Must NOT happen:** treating it as launched; deleting it.

## 68. Late orphan (AC-80)

**Given** P logged `handoff aborted:` and re-claimed; a launch made earlier shows up later.
**Expected steps:** at each later pass, before other work, P settles and deletes any thread that
passes the identity check. An orphan that runs S1 first sees that the newer of P's marker lines
is `handoff aborted:` naming its own title, deletes nothing and ends its turn.
**Must NOT happen:** an orphan deleting P; P counting it as launched.

## 69. Stopped or Stale-waiting worker successor not replaced (AC-73)

**Given** a `moving` row; the predecessor is gone. **(a)** W' is stopped and not yet nudged.
**(b)** W' sent its Stale question and no reply is written.
**Expected steps:** `status` prints (a) `nudge <id>`: the coordinator records `nudged`, then one
queued `t3_thread_send`; (b) `wait`.
**Must NOT happen:** `replace` for either; a blocking wait while a row is `offered`.

## 70. Offered row across a handoff (AC-79 (4))

**Given** #41 is `offered`; P reaches TRIGGER.
**Expected steps:** H2 carries #41 in handoff.md; every P message after H4 holds no Ready line
and tells the owner to type `merge` in S after its re-offer; S keeps #41 and ends its S4 turn
with `Ready to merge: #41`; a `merge` typed in S then merges.
**Must NOT happen:** a Ready line in P after H4; S merging without a `merge` typed in S.

## 71. Forwarded merge text (AC-79 (5))

**Given** a `[T3 Code: ` record from another thread carrying the word `merge`.
**Expected steps:** it is never an item and authorizes nothing: the coordinator re-offers and
asks the owner to type `merge` here.
**Must NOT happen:** a merge; a queued item.

## 72. Merge typed mid-turn (AC-79 (6))

**Given** the owner types `merge` while the coordinator's turn is running.
**Expected steps:** no merge; the turn ends with the re-offer, asking above the Ready line that
the owner type `merge` again.
**Must NOT happen:** a merge on it.

## 73. Dead worker successor replaced after a nudge (AC-73)

**Given** a `moving` row; the predecessor is gone; W' stopped, was nudged at an earlier pass and
wrote nothing since.
**Expected steps:** `status` prints `replace`; the coordinator settles and deletes the found
stopped W', then launches `Recover item: <item-dir>`; the replacement meets Stale lock or, with
no lock, claims.
**Must NOT happen:** two workers running; a replacement while an owner question of the item
awaits its answer.

## 74. E → P → S plus gap check: one item (AC-82)

**Given** E forwards a prompt to P during P's handoff; P forwards it to S keeping E's
`Forward-id:`; S's S1 gap check also finds E's forward in P.
**Expected steps:** S handles it once: `seen` for E's id queues it; the second sighting gets
exit 3 `already <item>` and is acked.
**Must NOT happen:** two items; P rewriting the id.

## 75. Bare merge with two offered rows (AC-79 (7))

**Given** the Ready line names #41 and #42; the owner types `merge`.
**Expected steps:** M5-M7 per row in the line's order, each re-gated at its own M5 just before
its M6; #42's gate prints CLOSED: it is reported and leaves the offer while #41 merges.
`merge #41` would approve only #41.
**Must NOT happen:** one command for both; #42 merged.

## 76. Merge at TRIGGER (AC-79 (8))

**Given** a turn opened by `merge` in which `intake-budget.py` exits 1.
**Expected steps:** M5-M7 run first (the merge is the current step), then the handoff.
**Must NOT happen:** a handoff that drops the merge.

## 77. Merge at CEILING (AC-79 (8))

**Given** a turn opened by `merge` at the ceiling.
**Expected steps:** the merge cannot run; the row stays `offered` in handoff.md; P's last
message holds no Ready line and tells the owner to type `merge` in S after its re-offer.
**Must NOT happen:** a merge attempt; a Ready line in P.

## 78. P gets a prompt while S is in S1 (AC-3)

**Given** P has released (no lock, handing-off, `Current` = P) and S is live in S1; the owner
types into P.
**Expected steps:** row 8: `FORWARD <S> unconfirmed`: send, end the turn, no wait. S is rated
unresponsive only when stopped and already holding an earlier forward from P; then row 9,
`RESUME H5 delete <S>`.
**Must NOT happen:** P waiting on S; P rating a running S unresponsive.

## 79. Ceiling-window entrant (row 5b)

**Given** the lock is left held by a gone P, `Successor-title` names live S; an entrant E gets a
prompt.
**Expected steps:** `FORWARD <S> unconfirmed`.
**Must NOT happen:** `STALE` while S runs its left-held branch.

## 80. Forward delivered twice (AC-82)

**Given** E's confirmed forward found the target unresponsive, E claimed and recorded `seen` for
its own id; the first target revives and also gets the forward.
**Expected steps:** the second `seen` prints `already <item>`; one item.
**Must NOT happen:** two items.

## 81. Nudged successor ends completed with no write (AC-73)

**Given** the predecessor is gone; W' was nudged, woke, wrote nothing and ended `completed`.
**Expected steps:** passed `--stopped`, `status` prints `replace` at the next pass.
**Must NOT happen:** reading `completed` as progress.

## 82. Completed successor with an unanswered Stale question (AC-73)

**Given** W' is `completed` and its Stale `OWNER QUESTION:` has no reply written.
**Expected steps:** `status` prints `wait`.
**Must NOT happen:** `nudge` or `replace`.

## 83. Predecessor completed while the successor runs (AC-73)

**Given** the predecessor is `completed` after W5 and W' is running WS1.
**Expected steps:** `status` prints `wait`; no `nudge <predecessor>`.
**Must NOT happen:** a nudge that reruns W5 and races WS1's delete.

## 84. Handoff aborted with an offered row (AC-79 (4))

**Given** #41 is `offered`; H5 fails twice below the ceiling.
**Expected steps:** P's messages after H4 hold no Ready line until the re-claim; the abort
report re-runs gate `land` for #41 and ends with `Ready to merge: #41`. At the ceiling the abort
report holds none.
**Must NOT happen:** a Ready line between H4 and the re-claim.

## 85. Ceiling forward and the same prompt typed twice (AC-82)

**Given** P at the ceiling forwards a prompt with `Forward-origin: <P>`; S also finds it by its
gap check. **Variant:** the owner types one prompt into the coordinator twice.
**Expected steps:** S writes the prompt part to its own `entry/<self-id>/prompt.md`, computes
the id with `fwd-id` from P's threadId: the same id; one item. The second typed prompt gets
`already <item>` with the hint to reword it to queue a second one.
**Must NOT happen:** two items; a hash from a command line.

## 86. Restarted successor does not re-ask its Stale question (§5a)

**Given** S took the left-held branch, wrote `stale-asked.md` and asked; it restarts before an
answer.
**Expected steps:** at S2 it finds the record with no owner answer since, keeps any forwarded
prompt for S4 by its id, and ends its turn with one line pointing to the open question.
**Must NOT happen:** a second Stale question.
