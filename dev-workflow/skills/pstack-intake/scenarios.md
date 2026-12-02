# Behavioural scenarios

Read-only walk-throughs. A reviewer checks SKILL.md produces each sequence and none of the
forbidden actions. Run log lines are abbreviated (`<date> |` prefix omitted).

## 1. "Just build it" with unresolved requirements

**Given** step 2 rated AC and Out of scope Vague and one contradiction is open; the user says
"just build it".
**Expected steps:** 3 holds the gate; name the three open items; offer, per item, to answer or
defer explicitly (`AskUserQuestion`, one at a time); re-rate; pass the gate only when each is
answered or deferred; then 4.
**Run log:** `step 3 | gate held: AC Vague, Out of scope Vague, contradiction open | head <origin/<default> sha> |`,
`step 3 | AC deferred (user) | head <origin/<default> sha> | user: "ship without perf AC"`, `step 3 | gate passed | head <origin/<default> sha> |`.
**Must NOT happen:** entering `t3-pstack:poteto-mode`, `t3-pstack:architect`, or
`t3-pstack:figure-it-out`; writing code; marking a row Present without an answer.

## 2. Two independent slices

**Given** an approved plan with S1 (AC-1, AC-2, `api/`) and S2 (AC-3, `ui/`), disjoint files,
both with sub-issues.
**Expected steps:** 6 coverage check passes; the step 6 handoff (item 7) is written and the
user keeps this thread; 7 fetches the primary clone, pushes `origin/<default>` to
`<docKey lowercase>/main`, logs, then invokes `dev-workflow:coordinate-threads`;
launches S1 and S2 together, each a T3 thread on its own `<docKey lowercase>/s<id>` worktree
from base `<docKey lowercase>/main` (`startFromOrigin`) in the target repo's T3 project, with
the Delegate contract, a `/poteto-mode` routing prompt (goal, AC ids and text, sub-issue,
sketch path, stop point) that names no fixed playbook, the prohibited-playbook list, and "do
not invoke `dev-workflow:pstack-intake` or `dev-workflow:coordinate-threads`"; appends each
`dispatch` line (thread link, worktree, branch) as soon as its launch returns; checks
`startedFromOrigin` and that the base is the sampled parent SHA or a descendant of it
(`merge-base --is-ancestor <sampled> <base>`) after each launch; each slice rebases and
fast-forwards the parent at its stop point; the coordinator records each `DONE:`, with the
playbook poteto-mode chose on its `implemented` row, and checks
every slice head is an ancestor of the parent; one integration thread, under the full
Integration contract and reading only the listed sections of SKILL.md (Controls included),
rebases onto the parent, runs 8 (tier from the combined diff), 9, the doc copy and 10
(poteto-mode's "Opening a PR" playbook), and creates one draft PR with
`--head <docKey lowercase>/main` without asking for an extra yes.
**Run log:** `step 6 | plan approved (user) | head <sha> |`,
`step 7 | parent <docKey lowercase>/main created | head <sha> |`,
`dispatch | step 7 slice S1 <docKey lowercase>/s1 | head <sha> | base <sha> worktree <path> task <thread link>` (and S2),
`step 7 | S1 implemented, on parent | head <parent sha> | base <sha> playbook feature`, `step 7 | S2 implemented, on parent | head <parent sha> | base <sha> playbook bug-fix`,
`dispatch | step 7 integration <docKey lowercase>/integration | head <parent sha> | base <parent sha> worktree <path> task <thread link>`.
**Must NOT happen:** the `orchestrate` playbook, or any playbook on the slice brief's
prohibited list, running in a slice (the slice stops with `QUESTION FOR COORDINATOR:`
instead); a worker invoking `dev-workflow:pstack-intake` or
`dev-workflow:coordinate-threads`; a worktree, branch, merge or commit in the
target repo from the coordinator; a worker opening a PR outside the integration thread or
editing the ticket; the integration thread marking the PR ready or merging; a worker writing
the handoff doc; a force-push to the parent; an AC in both slices; stopping S2 only because S1
moved the parent between S2's sample and its launch.

## 3. Resume after the ticket changed

**Given** a Ready handoff doc with plan approved, past step 7, S1 implemented and S2
(`Blocked by` S1) running;
the ticket body now changes AC-2 (S1's).
**Expected steps:** read `<handoffs_dir>/<docKey>/requirements.md`; reload
`dev-workflow:coordinate-threads`; list worker threads from the `dispatch` lines; Resume 1 refetch, diff
shows AC-2 changed; rewrite `snapshot.md`; reopen rows 5 and 10; invalidate plan, tickets, and
later rows for AC-2; raise the **Requirements-change barrier** (S2 is `Blocked by` S1, so S2 is
held too; S1 is already stopped): hold, confirm stopped, read the parent with `ls-remote`, mark
S1's `implemented` row superseded; the coordinator sets Status Draft in the handoff doc; status
block; Suggested next step 3 for AC-2; one question. After the user re-approves, rerun
**Sub-issues** (step 6, item 4) and launch a fresh S1 thread on the current parent, branch
`<docKey lowercase>/s1-r1`. S1's commits are already on the parent, so its brief says to amend
or revert them with new commits. Replan reads of target code go to a delegate or worker.
**Run log:** `resume | refetch diff vs snapshot.md: AC-2 text changed | head <parent sha> |`,
`freshness | invalidated plan, implemented S1 (AC-2) | head <parent sha> |`,
`freshness | S1 superseded by s1-r1 | head <parent sha> |`, `step 3 | re-entered for AC-2 | head <parent sha> |`.
**Must NOT happen:** continuing at step 7 on the stale plan; editing AC-2 silently; a worker
editing the handoff doc; reusing branch `<docKey lowercase>/s1`; force-pushing the parent; the
coordinator reading the primary clone after step 7; a failed refetch treated as "no change"
without a logged waiver.

## 4. Resume with an interrupted slice thread and a pause note

**Given** past step 7, the Run log ends with a pause checkpoint naming the pause note and thread
links; slice thread S2 was interrupted mid-edit, before it fast-forwarded the parent.
**Expected steps:** read the handoff doc; reload `dev-workflow:coordinate-threads`; refetch; read each worker
thread with `t3_thread_read` (not `session-pickup`); stop S2 with `t3_thread_interrupt` and
confirm it stopped; status block marks S2 not recorded; Suggested next: a fresh S2 thread on
the current parent, branch `<docKey lowercase>/s2-r1`; one question.
**Run log:** `resume | pickup: S2 interrupted | head <parent sha> | base <sha> from S2 dispatch line`,
`resume | S2 interrupted, confirmed stopped | head <parent sha> |`,
`dispatch | step 7 slice S2 rerun fresh <docKey lowercase>/s2-r1 | head <parent sha> | base <parent sha> worktree <path> task <thread link>`.
**Must NOT happen:** trusting S2's partial work or its "done" summary; reusing branch
`<docKey lowercase>/s2`, still checked out in the stopped worktree; the coordinator reading
S2's worktree; `session-pickup` routing to a playbook on its own; a gate marked passed by
resume.

## 5. A fix after verify

**Given** the integration thread recorded review and verify rows at head A; the user reports a
bug; the coordinator relays it with `t3_thread_send`, and the integration thread lands fix
commit B.
**Expected steps:** in the integration thread, Freshness rules: A..B touches code, so review and
verify no longer cover HEAD even though A is an ancestor; re-run 8 as a bounded re-review of
A..B; re-run 9 at B; fast-forward the parent to B; report the rows in `DONE:`. The coordinator
records them; step 11 opens only when both covered heads equal the PR's `headRefOid`.
**Run log:** `step 8 | fix committed | head B |`, `freshness | review, verify invalidated (row head A) | head B |`,
`step 8 | bounded re-review A..B | head B | resolved`, `step 9 | verify | head B | 4/4 verified`.
**Must NOT happen:** marking ready on the old rows; editing an AC so the fix passes; reporting
"behind" for a SHA that a rebase removed (that is "not on branch").

## 6. Draft PR with red CI

**Given** step 10 in the integration thread created the PR as a draft from
`<docKey lowercase>/main` (isDraft true recorded), with the doc copy committed; checks go red.
**Expected steps:** wait for checks after the whole stack exists; `t3-pstack:fix-ci` with the
Delegate contract (may push the parent branch only, fast-forward); fix commit invalidates review
and verify per Freshness rules (the doc-copy commit alone did not); re-run 8 (bounded, delta
only) and 9; checks green; `DONE:` to the coordinator; step 11 offers ready with Skip.
**Run log:** `step 10 | draft PR #<n> isDraft true | head <sha> |`, `step 10 | checks red: <job> | head <sha> |`,
`dispatch | step 10 fix-ci | head <sha> | base <sha> worktree <path> task <id>`, `step 10 | fix-ci commit | head <sha2> |`,
`freshness | review, verify invalidated | head <sha2> |`, `step 10 | checks green | head <sha2> |`.
**Must NOT happen:** opening the PR ready; `babysit` drive mode; marking ready or merging before
review and verify cover the PR head; fix-ci editing the ticket; the integration thread writing
the handoff doc.

## 7. User declines the sub-issues

**Given** step 6, item 3 wrote a plan with S1 and S2 (large); the user answers "skip" to
the **Sub-issues** question (step 6, item 4).
**Expected steps:** "skip" counts as declining (a non-skippable stage); log it; remove this
thread's line from `active-coordinators.md`; stop before step 7; report that a large item needs
sub-issues and offer to edit the list.
**Run log:** `step 6 | sub-issues declined (user) | head <origin/<default> sha> | stopped before step 7`.
**Must NOT happen:** running the plan pass or asking for plan approval (items 5-6); pushing the
parent branch; the step 6 handoff (item 7); invoking `dev-workflow:coordinate-threads`;
launching any thread; cutting the plan to one
slice to avoid sub-issues.

## 8. Cleanup after a squash merge

**Given** PR #<n> squash-merged; S1 and S2 threads finished; S2 had a rerun on
`<docKey lowercase>/s2-r1`; the old `s2` worktree is still present, clean, with one unlanded
commit (never pushed); the integration
thread finished at `headRefOid`.
**Expected steps:** 12 runs without asking: fetch; `state` is `MERGED`; build ONE eligibility
set from the step 7 `dispatch` lines (S1, S2, S2-r1, integration, plus the parent branch); each
thread confirmed not running; each worktree's path, branch and thread match its dispatch
record; none locked or dirty; worktree HEADs and branch tips pass
`merge-base --is-ancestor <sha> <headRefOid>`, except the stopped `s2`, which fails it: the
whole `s2` entry (worktree, local branch, thread, registry line) is kept, with the reason;
`pull --ff-only` in the primary clone (on the default branch); `git worktree remove` each
eligible worktree; for each eligible local branch, the ancestry check first, then
`git branch -d`, and `-D` only when git refuses after a squash; remote deletes with
`--force-with-lease` for the parent (`headRefOid`), and for `s1`, `s2-r1` and `integration`
(their `ls-remote` tips, each checked as an ancestor); then each eligible thread deleted or
archived; `Closes` issues checked; deregister the eligible threads and this coordinator; log.
**Run log:** `step 12 | cleanup | head <default branch sha> | removed <s1, s2-r1, integration worktrees>; kept <s2 worktree, branch and thread: not an ancestor of headRefOid>`.
**Must NOT happen:** `--force` on `worktree remove`; `rm -rf`; `git branch -d` or `-D` on a
branch before its ancestry check, or on one whose tip is not an ancestor of `headRefOid`;
acting on a worktree whose branch or thread does not match its dispatch record; archiving the
`s2` thread or removing its registry line while its worktree is kept; `git switch` in the
coordinator; removing the coordinator's own home worktree; deleting or archiving a thread
before its worktree is checked (and removed, if it passed).

## 9. Requirements change while slices run

**Given** past step 7: S1 (AC-1) is `DONE:` and on the parent; S2 (AC-2) and S3 (AC-3,
`Blocked by` S1) are running; no integration thread yet. The user edits AC-1.
**Expected steps:** Freshness rules: reopen AC-1's rows, invalidate the plan and later rows for
AC-1, Status Draft. Raise the **Requirements-change barrier**: S1 is affected and S3 depends on
it, so `t3_thread_send` a hold to S3; `t3_thread_read` S1 and S3 until neither shows an active
run (`t3_thread_interrupt` S3 when it is still running, and confirm again); read the parent
SHA with `ls-remote`; append `S1 superseded by s1-r1` and mark S1's `implemented` row
superseded. Then step 3 for AC-1, the plan update, **Sub-issues** (step 6, item 4) against the
existing sub-issues, the plan pass and re-approval. Only then launch `<docKey lowercase>/s1-r1`,
its `dispatch` line appended as the launch returns; its brief says to amend or revert S1's
commits with new commits. S3 resumes by `t3_thread_send` only after S1-r1 is on the parent. S2
is not held, but is told not to push the parent until released; it is released when S1-r1
launches.
**Run log:** `freshness | AC-1 changed (user): invalidated plan, implemented S1 | head <parent sha> |`,
`freshness | barrier: hold S3 | head <parent sha> |`,
`freshness | barrier: S1, S3 confirmed stopped | head <parent sha> |`,
`freshness | S1 superseded by s1-r1 | head <parent sha> |`,
`step 6 | plan approved (user) | head <parent sha> |`,
`dispatch | step 7 slice S1 rerun <docKey lowercase>/s1-r1 | head <parent sha> | base <parent sha> worktree <path> task <thread link>`.
**Must NOT happen:** launching S1-r1 before S3 is confirmed stopped; S2 or S3 pushing the
parent before release; launching the integration thread while the barrier is on; counting S1's
superseded row toward the integration launch; reusing branch `<docKey lowercase>/s1`;
force-pushing the parent; a worker editing the handoff doc.

## 10. Large Jira item

**Given** a Jira item `PROJ-571`, code repo `owner/repo`; the plan has S1 and S2 (S2
`Blocked by` S1).
**Expected steps:** step 6, item 4 shows ONE list: a GitHub parent issue `PROJ-571: <title>` in
`owner/repo` whose body links the Jira URL, then S1 and S2 as its sub-issues. On "create as
listed": `gh issue create -R owner/repo` for the parent; S1 with `--parent <P>`; S2 with
`--parent <P> --blocked-by <S1>`; read back the parent's `sub_issues`; write the ids into
`plan.md`; then offer (live yes, with Skip) a Jira comment linking the parent. Then the plan
pass (Full tier) and approval. In step 10, the PR title carries `PROJ-571`, the body links the
Jira issue and has `Closes owner/repo#<P>`, `Closes owner/repo#<S1>`, `Closes owner/repo#<S2>`
when the PR delivers all their active AC.
**Run log:** `step 6 | sub-issues created: parent owner/repo#<P>, S1 #<S1>, S2 #<S2> | head <origin/<default> sha> |`,
`step 6 | jira comment linking owner/repo#<P> (user yes) | head <origin/<default> sha> |`,
`step 6 | plan pass @<plan.md sha256> | head <origin/<default> sha> |`.
**Must NOT happen:** creating Jira sub-tasks; posting the Jira comment without a live yes;
recording the plan pass before the ids are in `plan.md`; a PR title without `PROJ-571`;
closing the GitHub issues by hand before the merge.

## 11. Coordinator handoff to a fresh thread

**Given** step 6, item 6 logged plan approval for `PROJ-571`; this thread's context is large;
the session has a memory directory.
**Expected steps:** step 6, item 7 writes `<handoffs_dir>/PROJ-571/handoff.md`, first body line
`Role: coordinator. Load dev-workflow:coordinate-threads first.`, then the Resume line, the
absolute paths of `requirements.md`, `plan.md` and `snapshot.md`, parent branch
`proj-571/main`, the sub-issues, the Config values, this thread's link and `next: step 7`;
writes memory `proj-571` ("continue PROJ-571" resumes from that handoff, date, state) and its
`MEMORY.md` line; asks ONE question; the user picks a fresh thread. `t3_thread_launch` in the
coordinator home's T3 project with `continue PROJ-571` and the handoff path; log the launch;
`t3_thread_wait`. The new thread runs step 0's path resolution, finds the doc, applies
**Takeover**: the old thread is active, but the last Run log line names this new thread, so it
adds its own `active-coordinators.md` line, leaves the old one, logs the takeover and prints
`TAKEN OVER: PROJ-571`; then Resume items 1-4, Suggested next step 7 from **Hand-off** item 1.
The old thread reads `TAKEN OVER: PROJ-571` and the new registry line, removes its own line and
stops.
**Run log:** `step 6 | plan approved (user) | head <origin/<default> sha> |`,
`step 6 | handoff written | head <origin/<default> sha> | handoff <path> memory <path>`,
`step 6 | coordinator handoff: fresh thread <new link> | head <origin/<default> sha> |`,
`resume | takeover from <old link> | head <origin/<default> sha> |`.
**Must NOT happen:** the old thread deregistering before `TAKEN OVER:`; the old thread writing
the handoff files after the launch line; the new thread stopping on the old thread's active
run; the new thread loading `dev-workflow:coordinate-threads` before **Hand-off** items 1-3;
the new thread rerunning step 6, item 7; pushing the parent branch before the handoff question
is answered.
