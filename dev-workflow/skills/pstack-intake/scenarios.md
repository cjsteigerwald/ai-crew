# Behavioural scenarios

Read-only walk-throughs. A reviewer checks the skill (SKILL.md, stages/deliver.md and operations/
files) produces each sequence and none of the forbidden actions. Run log lines are abbreviated (`<date> |` prefix omitted).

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

## 2. Two slices through one poteto-mode run

**Given** an approved plan with S1 (AC-1, AC-2, `api/`) and S2 (AC-3, `ui/`), each with a
Verification block and a sub-issue; Routine tier.
**Expected steps:** 6 coverage check passes (every active AC in one slice and proved by a check
in its Verification block); approval shows both Verification blocks; the step 6 handoff (item
7) is written and the user keeps this thread; 7 confirms the primary clone's origin, fetches,
and creates ONE worktree with `git -C <primary> worktree add <primary>/../<repo>-<docKey lowercase> -b <docKey lowercase>/main origin/<default>`
and logs it; logs the pre-dispatch line; invokes `/poteto-mode` once with the filled Step 7
prompt (goal, doc paths, AC ids and text, both slices with their sub-issues, the Verification
bar, sketch path, worktree and branch, draft delivery with `Refs` lines until step 9 verifies
and the docs/specs copies, the tier's reviewers, the limits and the return format); poteto-mode routes to
`feature`, delegates with `delegate_task`, then, from the worktree,
`git -C <worktree> push -u origin <docKey lowercase>/main` and
`gh pr create -R <owner>/<repo> --draft --base <default> --head <docKey lowercase>/main --title … --body-file …`,
reads it back with `gh pr view <docKey lowercase>/main -R <owner>/<repo> --json url,isDraft,headRefName,baseRefName`
and returns. This thread records the run, the ledger and the Chain artifacts row; confirms
every ledger task terminal; 8 picks Routine, runs **Plan conformance** (script PASS) with the ONE
merged cold reviewer (`matches` for S1 and S2, no correctness findings) and records the
`conformance` row and the `review` row, both covering the PR head (poteto-mode ran no diff
reviewer, since step 7's Review line excludes one for Routine); 9 runs
each slice's planned checks at the PR head; 10 reads the PR back (isDraft true; `Closes` lines,
since step 9 verified every active AC; docs/specs copies of `requirements.md` and `plan.md`
present, no `run-state.md`).
**Run log:** `step 6 | plan approved (user) | head <sha> |`,
`step 7 | worktree <path> branch <docKey lowercase>/main | head <sha> | base origin/<default> @<sha>`,
`dispatch | step 7 poteto-mode | head <sha> | base <sha> worktree <path> task in-thread`,
`step 7 | poteto-mode run: playbook feature, PR #<n> | head <sha2> |`,
`dispatch | step 7 poteto-mode helper feature | head <sha2> | task <id> worktree - branch -` (one per ledger entry),
`step 9 | verify | head <sha2> | 3/3 verified`.
**Must NOT happen:** approving a plan with a slice that has no Verification block; a worker
thread launched by this skill; a second worktree or PR made by this thread; poteto-mode opening the PR ready, merging, or writing under `<handoffs_dir>/`;
opening the PR with the run's own PR tool (`pull_request_create`), which resolves to this
thread's checkout; a `gh pr` command without `-R <owner>/<repo>`;
an AC in both slices; step 9 passing an AC on tests alone when its live check did not run.

## 3. Resume after the ticket changed

**Given** a Ready run with plan approved, past step 7, the draft PR open; the ticket
body now changes AC-2 (S1's).
**Expected steps:** read `<handoffs_dir>/<docKey>/requirements.md` and `run-state.md`; take
the lock and run step 0 items 3-5; Resume 1 refetch, diff shows AC-2 changed; Freshness first cancels this thread's helpers that are not terminal (`task_cancel`, confirmed with `task_status`; another owner's helpers per **Another owner's task**) before anything else changes; then the reopen part: reopen rows 5 and 10, invalidate plan, tickets, and later
rows for AC-2, update `requirements.md`, and rewrite `snapshot.md`; then log `helpers cancelled`; Resume 2 runs `session-pickup` for the worktree, branch and helpers, reading the
ledger from the Run log; Status Draft; status block; Suggested next step 3 for AC-2; one question. After
re-approval, rerun **Sub-issues** (step 6, item 4) against the existing sub-issues, then
re-invoke poteto-mode on the same worktree, branch and PR with consolidated scope; S1's commits
are amended or reverted with new commits.
**Run log:** `resume | refetch diff vs snapshot.md: AC-2 text changed | head <sha> |`,
`freshness | invalidated plan, review, verify (AC-2) | head <sha> |`, `freshness | helpers cancelled: none running | head <sha> |`, `step 3 | re-entered for AC-2 | head <sha> |`.
**Must NOT happen:** continuing at step 7 on the stale plan; editing AC-2 silently; poteto-mode
editing `requirements.md` or `run-state.md`; a second PR or a new run branch; force-pushing the branch; a failed
refetch treated as "no change" without a logged waiver; `session-pickup` routing to a playbook
on its own.

## 4. Resume after an interrupted poteto-mode run and a pause

**Given** past step 7, the Run log ends with a pause checkpoint naming the worktree, the pause
note and the helper task ids; the `pause-safely` WIP commit is on the run branch; one helper
task still shows a pending child run.
**Expected steps:** read `requirements.md` and `run-state.md`; refetch (no diff); `session-pickup` reconstructs the
worktree, branch, helpers and pause note, and returns here; **Worktree identity** passes on
the recorded worktree (listed in the primary's `worktree list --porcelain` at its realpath,
same `--git-common-dir`, `origin` names the repo, branch exactly `<docKey lowercase>/main`);
`task_cancel` each of this thread's helpers and confirm with `task_status` (terminal; a stall per **Helper wait** that still reads not terminal or `hasPendingChildRuns` is cancelled and confirmed terminal, while a descendant run in progress, `pendingRequestCount` above 0, or an inspection that could not complete still blocks); a helper the Run log attributes to another owner is read with `t3_thread_read` per **Another owner's task** (operations/ownership.md), settled when a stall, and never cancelled; status block lists each helper
and its state; Suggested next: re-invoke poteto-mode (step 7, fix round) on the same worktree
and branch; one question.
**Run log:** `resume | pickup: helper <id> pending, wip @<sha> | head <sha> |`,
`resume | helper <id> cancelled, confirmed terminal | head <sha> |`,
`dispatch | step 7 poteto-mode rerun | head <sha> | base <sha> worktree <path> task in-thread`.
**Must NOT happen:** trusting the WIP commit or a helper's "done" summary as reviewed or
verified; starting a new run while a helper is still pending; a gate marked passed by resume;
reusing a worktree whose identity check fails instead of stopping to ask.

## 5. A fix after verify

**Given** a Routine run with review, conformance and verify rows recorded at head A; the user
reports a bug; poteto-mode (fix round) lands commit B on the run branch.
**Expected steps:** Freshness rules: A..B touches code, so review and verify no longer cover
HEAD even though A is an ancestor; poteto-mode ran no diff reviewer (Routine), so step 8 runs
the merged cold reviewer on the bounded delta A..B (see scenario 34 for the conformance part);
step 9 re-runs at B; step 11 opens only when all rows cover the PR's `headRefOid`.
**Run log:** `dispatch | step 7 poteto-mode fix round | head A | base A worktree <path> task in-thread`,
`freshness | review, verify invalidated (row head A) | head B |`,
`dispatch | step 8 merged cold reviewer re-review A..B | head B | base A worktree <path> task <id>`,
`step 8 | bounded re-review A..B | head B | resolved`, `step 9 | verify | head B | 4/4 verified`.
**Must NOT happen:** marking ready on the old rows; editing an AC so the fix passes; reporting
"behind" for a SHA that a rebase removed (that is "not on branch"); the fix round's prompt
carrying `Delivery (first run)` or `gh pr create` instead of **Delivery (fix round)** (push to
the recorded branch, then `gh pr view <n> -R <owner>/<repo>` on the recorded PR).

## 6. Draft PR with red CI

**Given** poteto-mode returned with the draft PR open from `<docKey lowercase>/main`, docs/specs
copies committed; checks are still red after its bounded fixes.
**Expected steps:** step 10 reads back isDraft true and the ticket references; runs
`t3-pstack:fix-ci` with the Delegate contract (may push the PR branch only, fast-forward); the
fix commit invalidates review and verify per Freshness rules (the doc-copy commit alone did
not); re-run 8 (per **Fix-round conformance re-review**) and 9; checks green; step 11 offers ready with Skip.
**Run log:** `step 10 | draft PR #<n> isDraft true | head <sha> |`, `step 10 | checks red: <job> | head <sha> |`,
`dispatch | step 10 fix-ci | head <sha> | base <sha> worktree <path> task <id>`, `step 10 | fix-ci commit | head <sha2> |`,
`freshness | review, verify, conformance invalidated | head <sha2> |`, `step 10 | checks green | head <sha2> |`.
**Must NOT happen:** opening the PR ready; `babysit` drive mode; marking ready or merging before
review and verify cover the PR head; fix-ci editing the ticket or writing `requirements.md` or `run-state.md`.

## 7. User declines the sub-issues

**Given** step 6, item 3 wrote a plan with S1 and S2 (large); the user answers "skip" to
the **Sub-issues** question (step 6, item 4).
**Expected steps:** the `gh` check passes (`--parent` and `--blocked-by` listed) before the
list is shown; "skip" counts as declining (a non-skippable stage); log it; a terminal stop:
remove this thread's line from `active-coordinators.md`, then **Release** the lock; stop
before step 7; report that a large item needs sub-issues and offer to edit the list. A later
"intake" or "continue" of the ticket claims the lock with no **Stale lock** question.
**Run log:** `step 6 | sub-issues declined (user) | head <origin/<default> sha> | stopped before step 7`.
**Must NOT happen:** running the plan pass or asking for plan approval (items 5-6); the step 6
handoff (item 7); creating the worktree or branch; invoking poteto-mode; cutting the plan to
one slice to avoid sub-issues; keeping `owner.lock` after the stop; a write after the release.

## 8. Cleanup after a squash merge

**Given** PR #<n> squash-merged at `headRefOid`; the step 7 worktree is at `headRefOid`; the
ledger records helper H1 (worktree `<p1>`, branch `<b1>`, landed; `<p1>` is already gone and
the user has since checked `<b1>` out in a worktree of their own, `<p3>`) and helper H2
(worktree `<p2>`, branch `<b2>`, clean, one unlanded commit, never pushed); both tasks
terminal.
**Expected steps:** 12 runs without asking: fetch; `state` is `MERGED`; build ONE eligibility
set from the Run log (the step 7 entry, H1, H2); each task terminal; the step 7 worktree's
branch matches its record; `<p1>` has no entry and no directory, so it is already removed (not
a mismatch); none locked or dirty; the step 7 head and `<b1>` pass
`merge-base --is-ancestor <sha> <headRefOid>`, H2 fails it: the whole H2 entry (worktree,
branch, thread) is kept, with the reason; `pull --ff-only` in the primary clone (on the default
branch); `git worktree remove` the step 7 worktree (`<p1>` needs nothing); then item 5 for
each eligible local branch, reading its tip once:
the run branch's tip is `headRefOid`, an ancestor of itself, and no worktree has it checked out
any more, so `git update-ref -d refs/heads/<docKey lowercase>/main <headRefOid>` deletes it
only while the tip still equals that SHA; `<b1>`'s tip passes the ancestry check, but
`git worktree list --porcelain` shows `branch refs/heads/<b1>` at `<p3>`, so `<b1>` is kept
and reported, and by the "a later failure makes an entry kept" rule (item 2) the whole H1
entry is kept from here on; remote delete of `<docKey lowercase>/main` with
`--force-with-lease=<docKey lowercase>/main:<headRefOid>`; nothing for H1 or H2 in items 6-7, so
H1's and H2's threads stay; `Closes` issues checked; log; no kept entry is running, so this is
a terminal stop: deregister, then release the lock last.
**Run log:** `step 12 | cleanup | head <default branch sha> | removed <step 7 worktree, run branch>; kept <b1 and H1's thread: <b1> checked out at <p3>; p2, b2 and H2's thread: not an ancestor of headRefOid>`.
**Must NOT happen:** a bare `--force`, `-f`, or `branch -D` anywhere (`--force-with-lease`
on the remote delete is required, not forbidden); `git branch -d` on any branch (item 5
deletes only with `update-ref -d`); `rm -rf`; `update-ref -d` without the tip read once as its
old value, or before the ancestry and checkout checks pass; deleting a branch a worktree has
checked out; archiving H1's thread while `<b1>` is kept, or H2's thread while its worktree is
kept; acting on a worktree whose branch does not match its record; matching by branch name
alone; switching the primary clone's branch; removing this thread's own checkout.

## 9. Requirements change during the poteto-mode run

**Given** step 7: poteto-mode is running with two helpers; one helper finds AC-1 cannot hold as
written, and poteto-mode stops and returns with the question.
**Expected steps:** Freshness rules: `task_cancel` each of this thread's running helpers, confirm each with `task_status` (terminal; a stall per **Helper wait** that still reads not terminal or `hasPendingChildRuns` is cancelled and confirmed terminal, while a descendant run in progress, `pendingRequestCount` above 0, or an inspection that could not complete still blocks); then the reopen part: reopen AC-1's rows, invalidate the
plan and later rows for AC-1, update `requirements.md`; then log `helpers cancelled`; then Status Draft; step 3 for AC-1; update the plan (its Verification
blocks included); rerun **Sub-issues** (step 6, item 4) against the existing sub-issues; the
plan pass and re-approval; only then re-invoke poteto-mode with consolidated scope on the same
worktree, branch and PR.
**Run log:** `step 7 | poteto-mode stopped: AC-1 untestable | head <sha> |`,
`freshness | AC-1 changed (user): invalidated plan, review, verify | head <sha> |`,
`freshness | helpers cancelled: <id1>, <id2> | head <sha> |`,
`step 6 | plan approved (user) | head <sha> |`,
`dispatch | step 7 poteto-mode replan | head <sha> | base <sha> worktree <path> task in-thread`.
**Variant (helper still blocks):** a helper still has a descendant run in progress after the cancel: log `freshness | requirements change blocked by <id> | head <sha> | trigger poteto-mode scope stop: AC-1`, a held stop (lock, pin and registration kept), AC-1's rows not reopened; Resume item 1 reruns the confirm.
**Must NOT happen:** re-invoking poteto-mode while any helper still blocks (this thread's not confirmed terminal, or another owner's live per **Another owner's task**);
poteto-mode or a helper editing AC-1, `requirements.md` or `run-state.md`; a new branch, worktree or PR for the
replan; force-pushing the branch.

## 10. Large Jira item

**Given** a Jira item `PROJ-571`, code repo `owner/repo`; the plan has S1 and S2 (S2
`Blocked by` S1).
**Expected steps:** step 6, item 4 shows ONE list: a GitHub parent issue `PROJ-571: <title>` in
`owner/repo` whose body links the Jira URL, then S1 and S2 as its sub-issues. On "create as
listed": `gh issue create -R owner/repo` for the parent; S1 with `--parent <P>`; S2 with
`--parent <P> --blocked-by <S1>`; read back the parent's `sub_issues`; write the ids into
`plan.md`; then offer (live yes, with Skip) a Jira comment linking the parent. Then the plan
pass (Full tier) and approval. The Step 7 prompt asks for a title carrying `PROJ-571`, a body
that links the Jira issue and has `Refs` lines until step 9 verifies; once every active AC of
each issue is `verified`, step 10 makes them `Closes owner/repo#<P>`, `Closes owner/repo#<S1>`,
`Closes owner/repo#<S2>`, reads title and body back and fixes any gap.
**Run log:** `step 6 | sub-issues created: parent owner/repo#<P>, S1 #<S1>, S2 #<S2> | head <origin/<default> sha> |`,
`step 6 | jira comment linking owner/repo#<P> (user yes) | head <origin/<default> sha> |`,
`step 6 | plan pass @<plan.md sha256> | head <origin/<default> sha> |`.
**Must NOT happen:** creating Jira sub-tasks; posting the Jira comment without a live yes;
recording the plan pass before the ids are in `plan.md`; a PR title without `PROJ-571`;
closing the GitHub issues by hand before the merge.

## 11. Handoff to a fresh thread

**Given** step 6, item 6 logged plan approval for `PROJ-571`; this thread holds the **Owner
lock** at generation 1 (claimed in step 1); its context is large; the session has a memory
directory.
**Expected steps:** step 6, item 7 checks the lock (**Hold**) and writes
`<handoffs_dir>/PROJ-571/handoff.md`, first body line
`Role: intake runner. Resume with dev-workflow:pstack-intake ("continue PROJ-571"); next step 7.`,
then the absolute paths of `requirements.md`, `run-state.md`, `plan.md` and `snapshot.md`, run branch
`proj-571/main`, the sub-issues, the Config values and this thread's link; writes memory
`proj-571` ("continue PROJ-571" resumes from that handoff, date, state) and its `MEMORY.md`
line; asks ONE question; the user picks a fresh thread. It logs the `launching fresh thread`
line, runs `t3_thread_launch` in the coordinator home's T3 project with `continue PROJ-571` and
the handoff path, logs the returned link, and only then releases the lock
(**Release** with gen 1); it ends the turn, still registered. The new thread runs
step 0 first (pinning and registering itself), finds the doc, and applies **Takeover**: the
last step-6 line is the link line naming it, so it runs **Claim** (`claimed gen 2`), logs the
claim and the takeover, and removes the old thread's line from
`active-coordinators.md`; then step 0 items 3-5 with the primary clone from `run-state.md`'s
Config, which rewrite its Repo procedure, so its Step 7 prompt's Repo rules line is filled;
then Resume items 1-4, Suggested next step 7 from **Checkout**.
**Run log:** `owner | claimed gen 1 | head <origin/<default> sha> | thread <old link>` (step 1),
`step 6 | plan approved (user) | head <origin/<default> sha> |`,
`step 6 | handoff written | head <origin/<default> sha> | handoff <path> memory <path>`,
`step 6 | handoff: launching fresh thread | head <origin/<default> sha> |`,
`step 6 | handoff: fresh thread <new link> | head <origin/<default> sha> |`,
`owner | claimed gen 2 | head <origin/<default> sha> | thread <new link>`,
`resume | takeover from <old link> gen 2 | head <origin/<default> sha> |`.
**Variant, pending handoff:** the new thread starts before the old one logs the link, so the
last step-6 line is `launching fresh thread` and its **Claim** exits 3: the old thread still
holds the lock. It retries the claim up to 10 times about 30 seconds apart (with
`t3_thread_wait` on the old thread between tries when it is listed); once the old thread has
logged the link naming it and released, the claim succeeds and it takes over as above. Still
failing after the 10th try: it applies **Stale lock** (scenario 13), which stops while the old
thread is mid-turn.
**Variant, late fallback:** the user returns to the old thread and asks to continue there. The
old thread first runs **Claim**. The new thread holds it, so the claim exits 3: the old thread
names the new thread (from the claim's owner line) as the run's owner and stops. Had the new
thread never claimed it, the claim succeeds, the old thread re-reads the Run log, finds nothing
after its link line, logs `step 6 | handoff: continued here (user)` and goes to step 7.
**Variant, stale owner:** a later "continue PROJ-571" in a third thread finds the lock held by
another thread: **Stale lock** (scenario 13) decides, and nothing moves without the user's yes.
**Must NOT happen:** any write to the run state, any dispatch, any PR or ticket write, or any
git write (push, worktree, ref, pull, merge, commit) by a thread whose **Hold** check does not
pass; the old thread writing anything after it releases the lock (no write follows it until the
thread claims the lock again, as "continue here" does); the old thread releasing before it logs the link; the new thread writing
before its claim succeeds, or asking before its 10 tries are spent on a pending handoff; the old
thread continuing after a failed claim; the lock created, moved or removed other than through
the lock script; the new thread rerunning step
6, item 7; creating the worktree or branch before the handoff question is answered.

## 12. Routing picks a prohibited playbook

**Given** step 7; poteto-mode's router picks `autopilot-full` for the work.
**Expected steps:** poteto-mode stops before running it and asks (the prompt's limits); this
thread logs the stop and asks ONE question: re-invoke naming the plan's suggested playbook
(Recommended), or pause. On the first option, a new pre-dispatch line and a poteto-mode run
that names `feature`.
**Run log:** `step 7 | routing picked autopilot-full, stopped | head <sha> |`,
`dispatch | step 7 poteto-mode (playbook feature named) | head <sha> | base <sha> worktree <path> task in-thread`.
**Must NOT happen:** any step of `autopilot-full`, `autopilot-stack`, `autonomous-run`,
`shipping`, `worktree-cleanup` or `orchestrate` running; a merge or a ready PR; the user's
answer treated as permission to run the prohibited playbook.

## 13. Stale lock: confirmed by a person

**Given** `PROJ-571` past step 7; `<lock>/owner` names thread T, generation 2; the user says
"continue PROJ-571" in thread U, and U's **Claim** exits 3 with `owner thread T gen 2`.
**Expected steps:** U applies **Stale lock**: keeps T and gen 2 from that line, reads T with
`t3_thread_read`, and reads with `t3_thread_read` the child thread of each Run log `dispatch`
line that no completion line covers.
- **Live owner:** T has an active run, or a dispatched task's child thread has a run in
  progress, a descendant run in progress, `pendingRequestCount` above 0, or an inspection U
  could not complete. U stops and reports T's link, gen 2 and each live task. Nothing moves.
- **Stalled task:** a dispatched task that is a stall per **Helper wait** (operations/worker.md)
  is not live, whether it reads not terminal or `hasPendingChildRuns`; U lists it in the
  question and settles it on yes, and never `task_cancel`s it.
- **Deleted helper thread:** a dispatched task whose child thread read returns `thread_not_found` for a well-formed id has no run and is not live; U lists it in the question by its link and logs its completion line after **Claim**.
- **Completed task:** a dispatched task whose latest run is terminal, with no descendant run in progress and `pendingRequestCount` 0, is not live; U logs its completion line after **Claim**.
- **Deleted earlier owner:** an `in-thread` dispatch line attributed to an earlier owner whose thread read returns `thread_not_found` has no active run and is not live; it does not stop the takeover.
- **Idle owner:** T is idle and no dispatched task is live. U asks ONE question, listing each stall and each not-found thread by its thread link: take over the run from T gen 2? On yes, U settles each stalled child thread with `t3_thread_organize`, then runs `move-stale <docdir> T 2`, which re-reads
  the owner (still T,
  gen 2) and moves the lock to `owner.lock.stale-2-<UTC timestamp>`, never into an existing
  path; then U runs **Claim** (gen 3), logs the claim and the move, then one completion line per settled stall, not-found thread and completed task, and goes on with Resume.
  T's next **Hold** check fails and T stops. On no, U stops.
- **Owner changed before the move:** after the question, T released and thread V claimed.
  `move-stale <docdir> T 2` exits 3 naming V, and the lock stays: the lock script's mutex
  keeps a release and a claim from landing between its re-read and its move. U reports V and
  stops.
- **Unknown owner:** U's **Claim** prints `owner unknown`: `<lock>` has no `owner` file (a
  crash inside a claim, or inside a release between removing the `owner` file and `<lock>`),
  or its `owner` file names no thread. U checks the dispatched tasks the
  same way; none is live, so it asks: take over the run from unknown owner? On yes U runs
  `move-stale <docdir> unknown unknown`, which moves the lock only while its `owner` file is
  still missing or names no thread, to `owner.lock.stale-unknown-<UTC timestamp>`.
- **Own lock with no generation:** `<lock>/owner` names U with no valid generation; U's
  **Claim** exits 3 with `owner thread U gen unknown`, not `held`. U skips reading itself,
  checks the dispatched tasks, asks, and on yes runs `move-stale <docdir> U unknown`.
- **Crashed first claim:** `<lock>` exists with no `owner` file and no `requirements.md` (the
  first thread died inside its claim). The user says "intake PROJ-571"; step 1's **Claim**
  exits 3 with `owner unknown`, so it applies **Stale lock**: no `dispatch` line exists, so no
  task is live. It asks: take over the run from unknown owner? On yes it runs
  `move-stale <docdir> unknown unknown`, which moves the lock to
  `owner.lock.stale-unknown-<UTC timestamp>`, claims it (gen 1) and goes on
  with step 1. On no it stops.
**Run log (idle owner, yes):** `owner | claimed gen 3 | head <sha> | thread <U link>`,
`owner | stale lock moved to <handoffs_dir>/PROJ-571/owner.lock.stale-2-<ts> (user) | head <sha> | owner <T link> gen 2`,
`resume | takeover from <T link> gen 3 | head <sha> |` (gen 3 is U's new claim, as in scenario 11).
**Must NOT happen:** moving the lock without the user's yes, even when T is idle or ended;
moving it while T has an active run or a dispatched task is live; moving a lock whose owner is
not the one the user was asked about; moving it into a destination that already exists (it
would nest the lock inside it); the lock created, moved or removed other than through the lock
script; U writing anything before its claim succeeds.

## 14. A retry before the PR exists

**Given** step 7, first poteto-mode invocation; `gh pr list -R <owner>/<repo> --head
proj-571/main --base <default> --state open` returns nothing, so the prompt carries
**Delivery (first run)**. The router picks `autopilot-full`; poteto-mode stops before running
it (scenario 12) and no PR is opened.
**Expected steps:** this thread logs the stop and asks; the user picks re-invoking with the
plan's playbook. **Delivery choice** runs again: still no open PR, so the second prompt carries
**Delivery (first run)** again, and that run pushes the branch and creates the draft PR. Every
later invocation (step 8 or step 10 fixes) finds exactly that one PR and carries **Delivery
(fix round)** with its number.
**Run log:** `step 7 | routing picked autopilot-full, stopped | head <sha> |`,
`dispatch | step 7 poteto-mode (playbook feature named) | head <sha> | base <sha> worktree <path> task in-thread`,
`step 7 | poteto-mode run: playbook feature, PR #<n> | head <sha2> |`.
**Must NOT happen:** the second invocation carrying **Delivery (fix round)** because it is not
the first run (no PR would ever open); a run carrying `gh pr create` while an open PR for the
branch exists; picking one of two open PRs for the branch without asking.

## 15. Start over

**Given** `PROJ-571` past step 7, thread U holds the lock at gen 3; the Resume question gets
"start over".
**Expected steps:** U keeps the lock (**Hold** for U, gen 3 still passes). It moves
`requirements.md`, `run-state.md`, `snapshot.md`, `plan.md` and `handoff.md`, everything but
`owner.lock`,
into `<handoffs_dir>/PROJ-571.old-<YYYYMMDD>/`. It lists the old run branch, worktree, PR and
sub-issues and asks about each one at a time, closing the PR only on a live yes, each write
after a **Hold** check. Then step 1: the directory and lock already exist and U holds them, so
it writes the new `snapshot.md`, `requirements.md` and `run-state.md` and logs the held claim
first.
A thread that starts over without the lock first claims it (**Claim**, then **Stale lock**).
**Run log (new `run-state.md`):** `owner | claimed gen 3 (start over, held) | head <sha> | thread <U link>`,
then step 1's lines and any reuse lines from the reconciliation.
**Must NOT happen:** moving or removing `owner.lock` during Start over; a window with no lock
while the old PR or issues are being closed; archiving into an existing `.old-<YYYYMMDD>`
directory; another thread claiming the run between the archive and step 1.

## 16. Helper adds an out-of-plan file

**Given** `PROJ-571` with an approved plan: S1 (AC-1), `Files: api/export.py`,
`Tests paths: tests/api/`. A poteto-mode helper also edits `api/utils.py` and commits it
with `Slice: S1`; the PR is open at head `<sha2>`. No `amendments.md` exists.
**Expected steps:** 8 runs **Plan conformance** before any tier reviewer:
`<conformance script> <handoffs_dir>/PROJ-571/plan.md - <worktree> <merge-base> <sha2>`
prints `plan-conformance: FAIL 1 deviations @<sha2>` and `FAIL OUT_OF_PLAN api/utils.py`;
the cold reviewer, given only `plan.md` and the diff file, reports `extra` for the
`api/utils.py` hunk. The thread records the `conformance` row and asks ONE question: revert
(Recommended: AC-1 is met without it) or amend. On revert, a fix round (step 7, **Delivery
(fix round)**) adds a revert commit with `Slice: S1` in its last paragraph and pushes
fast-forward. The script reruns on the full range: `api/utils.py` is no longer in the
endpoint diff, so it prints `plan-conformance: PASS 0 deviations @<sha3>` and
`WARN REVERTED api/utils.py (commit <sha2 short>)`, which the thread records as resolved by
revert. No full-rerun trigger holds (the `WARN REVERTED` line resolves the prior row's
`FAIL OUT_OF_PLAN api/utils.py` rather than adding a line), so the reviewer reruns on the delta
`<sha2>..<sha3>` with the prior per-slice verdicts and the open `extra`, and reports S1
`matches`; then `interrogate` and `thermos` run on the PR head.
**Run log:** `dispatch | step 8 conformance reviewer | head <sha2> | base <merge-base> worktree <path> task <id>`,
`step 8 | plan-conformance: FAIL 1 deviations @<sha2> | head <sha2> | OUT_OF_PLAN api/utils.py`,
`step 8 | deviation api/utils.py: revert (user) | head <sha2> |`,
`dispatch | step 8 conformance reviewer delta <sha2>..<sha3> | head <sha3> | base <merge-base> worktree <path> task <id>`,
`step 8 | plan-conformance: PASS 0 deviations @<sha3> | head <sha3> |`.
**Must NOT happen:** tier reviewers starting before the script prints PASS; a deviation left
unresolved or accepted without the user's answer; a force-push; editing `plan.md` to fit
the diff; the reviewer brief carrying `requirements.md`, the sketch or the chat; one question
per file when several deviations arrive together; close-out (step 11) with a conformance row
that is FAIL or does not cover the PR head.

## 17. Amendment approved

**Given** `PROJ-571` as in 16, but the step 7 helper finds S1 also needs `api/schema.py`. It
does not make the change; poteto-mode returns the deviation
(`api/schema.py`, S1, "export needs the new column"). The run is a coordinator's child.
**Expected steps:** the thread sends `OWNER QUESTION: deviation` (**Controls** sends a
coordinator's child's questions there, step 0; amend Recommended, since
AC-1 cannot pass without it; or revert) and ends its turn. On "amend" it writes
`<handoffs_dir>/PROJ-571/amendments.md` from the template skeleton with
`A-1: S1 +api/schema.py: export needs the new column (owner, <date>)`, re-invokes poteto-mode
(fix round) with `Amendments (read-only): <that path>`, and the helper builds the change under
`Slice: S1`. The thread copies the file to `docs/specs/PROJ-571-amendments.md` in a
`Slice: docs` commit. Step 8 runs the script with the amendments path: PASS. The `conformance`
row records `amendments A-1, sha256 <hex>`. A later `A-2` changes that sha256, so the row no
longer covers HEAD and the script and reviewer rerun before step 11.
**Run log:** `step 7 | deviation returned: api/schema.py (S1) | head <sha> |`,
`step 8 | deviation api/schema.py: amend A-1 (owner) | head <sha> |`,
`step 8 | plan-conformance: PASS 0 deviations @<sha4> | head <sha4> | amendments A-1`.
**Must NOT happen:** the helper making the change before the owner answered; asking the user
directly in a coordinator's child; editing `plan.md` or an existing `A-<n>` line; a helper
writing `amendments.md`; a PR head without `docs/specs/PROJ-571-amendments.md` at step 10; an
amendment that changes an AC skipping **Freshness rules**.

## 18. Input that is not a ticket

**Given** a fresh T3 thread enters pstack-intake with input that names no ticket: "what does
pstack-intake do with a Jira epic?", or a malformed key such as `PROJ571`.
**Expected steps:** the first action is the pin (`t3_thread_organize`, action `pin`, no
`threadId`; Invariant 1); then step 0 checks coexistence, resolves the paths and registers the
thread's link in `<handoffs_dir>/active-coordinators.md`. Only after that does the thread
judge the input: it answers the question, or asks which ticket was meant, before any step 1
fetch.
**Run log:** none: no `<docKey>` directory exists, so nothing is logged.
**Must NOT happen:** deciding the input is "not a ticket" or "read-only" and skipping the pin
or the registration; dispatching any delegate or helper from an unpinned thread; pinning
only after step 1 resolves a ticket.

## 18b. Stop before step 0's path checks pass

**Given** a T3 thread that has already loaded `dev-workflow:coordinate-threads` enters
pstack-intake with "intake PROJ-571".
**Expected steps:** the first action is the pin (`t3_thread_organize`, action `pin`, no
`threadId`; Invariant 1). Step 0 then checks coexistence, finds `coordinate-threads` loaded,
and stops with "start a fresh session". Step 0's path checks (all config values and
`<pstack-intake path>`) never pass, so the thread is pinned but not registered, and the run
ends there. A missing config library, a missing or invalid config value, or a missing
`<pstack-intake path>` (step 0), stops the same way: pinned, not registered, stopped.
**Run log:** none: no `<docKey>` directory exists, so nothing is logged.
**Must NOT happen:** skipping the pin because the run is about to stop; resolving the paths
or writing `active-coordinators.md` after the coexistence stop; any step 1 fetch.

## 19. A failed AC at close-out

**Given** `owner/repo#12`, one slice, AC-1 and AC-2 active; review and conformance rows cover
the PR head `<sha5>`; the verify row at `<sha5>` records AC-1 `verified` and AC-2 `failed`.
**Expected steps:** step 10 keeps `Refs owner/repo#12` (not every active AC is verified) and
the body lists `AC-2: failed (<command> -> <output line>)`. Step 11 is blocked: AC-2 goes back
to a fix round (step 7, **Delivery (fix round)**), or the owner drops or defers it, which is a
requirements change (**Freshness rules**: `requirements.md`, Status Draft, re-approval). After
the fix lands, steps 8 and 9 rerun; once the verify row at the new head records both AC
`verified`, step 10 turns the line into `Closes owner/repo#12` and step 11 offers ready; once
that is answered, its short final message (no code fence, no HTML) ends with the plain line
`Ready to merge: #<n>` after a blank line, asking the owner to type `merge` alone. A
post-merge AC-3 would
stay `unverified` with its reason and not block the merge offer.
**Run log:** `step 9 | verify | head <sha5> | 1/2 verified; AC-2 failed`,
`step 11 | blocked: AC-2 failed | head <sha5> |`,
`dispatch | step 7 poteto-mode fix round (AC-2) | head <sha5> | base <sha5> worktree <path> task in-thread`,
`step 9 | verify | head <sha6> | 2/2 verified`, `step 10 | Refs -> Closes owner/repo#12 | head <sha6> |`.
**Must NOT happen:** marking ready, merging, transitioning Jira or closing the issue while
AC-2 is `failed` or `not delivered`; `Closes owner/repo#12` on the PR while any active AC of
#12 is not verified (the merge would auto-close it); editing AC-2 so it passes; a Freshness
rules gate separate from step 11's.

## 20. Writeback batch, then resume after this thread's own body edit

**Given** step 5 for `owner/repo#12` with one confirmed Equivalent `owner/other#3`; the
session later hands off to a fresh thread (step 6, item 7).
**Expected steps:** step 5 asks ONE multi-select question with one option per write: comment
on #12 with the settled AC, edit #12's body (`--body-file`), comment on other#3. The user picks
the body edit only. After `gh issue edit 12 -R owner/repo --body-file …`, the thread re-reads
#12: the body, normalized (trimmed, LF line endings), equals the file it wrote, normalized the
same way, and nothing else differs (timestamp and hash fields ignored), so it rewrites
`snapshot.md` and `run-state.md`'s Fetched snapshot from the read-back (**Own ticket writes**). In the fresh
thread, Resume item 1 refetches #12 and other#3 and finds no diff: no Freshness rules, no
invalidation, no re-approval. **Variant, third party:** a teammate also posted an unanswered
question on #12 between the edit and its read-back. The read-back differs by more than the
write, so the snapshot is not refreshed: it is a refetch diff (Resume item 1), and the
question reopens its checklist row (checklist.md). **Variant, not landed:** the read-back
body still equals the snapshot: `write not confirmed`, the user is told and the snapshot stays.
**Variant, own comment edited before read-back:** the user picks the comment on #12; a
maintainer edits that new comment before the read-back. The read-back has a comment with the
returned id and this account as author, but its canonicalized text (trimmed, LF, whitespace
collapsed) differs from the posted text: the write is not confirmed (`write not confirmed`,
the user is told), and the edited comment is a refetch diff (Resume item 1); the snapshot is
not refreshed from it. A Jira comment is compared by the plain-text rendering of its ADF or
wiki markup. **Variant, not landed plus a concurrent AC change:** the body edit did not land
and a teammate changed AC-2 in #12's body meanwhile: the thread logs `write not confirmed`,
tells the user, and also treats the AC change as a refetch diff (Resume item 1, **Freshness
rules**), since a difference no confirmed write explains is never only logged. **Variant,
transition:** step 11 closes #12; the read-back has state closed plus `closed_at` and
`state_reason` (Jira: resolution, status category, resolved date), all part of the write:
`snapshot refreshed (own write)`, no refetch diff.
**Run log:** `step 5 | writeback: body edit #12 (user); skipped: comment #12, comment other#3 | head <sha> |`,
`step 5 | snapshot refreshed (own write) | head <sha> | body edit #12`.
**Must NOT happen:** one question per write; a write the user did not select; the own body
edit read back as a requirements change; refreshing the snapshot over a third party's change;
judging "only scope or AC changes invalidate" instead of **Own ticket writes**; treating CRLF
or trailing whitespace as a difference; refreshing the snapshot when the write is not confirmed;
confirming a comment by id and author alone; only logging an unconfirmed write when something
else also changed; reading a close's `closed_at` or Jira resolution as a refetch diff.

## 21. Run state stays out of the PR

**Given** `PROJ-571` past step 10; the PR head has `docs/specs/PROJ-571-requirements.md` and
`-plan.md`; this thread then appends Run log lines, updates the Verification table and the
Chain artifacts in `run-state.md`; later the owner defers AC-3.
**Expected steps:** the `run-state.md` writes change nothing in the PR: no doc-copy commit.
Deferring AC-3 edits `requirements.md` (AC table, Decision log, a new Approvals line after the
user's OK; Status Draft, then Ready, in `run-state.md`); its sha256 now differs from the copy
at the PR head, so step 10 copies it in a `Slice: docs` commit, which never invalidates a
review, verify or conformance row (**covers**).
**Run log:** `freshness | AC-3 deferred (user) | head <sha> |`,
`step 10 | doc copy refreshed: requirements.md | head <sha7> |`.
**Must NOT happen:** a `docs/specs/PROJ-571-run-state.md`, or any Config path, thread id or
Run log line in the target repo; a doc-copy commit for a `run-state.md`-only change; a
`requirements.md` copy at the PR head that differs from `<handoffs_dir>/PROJ-571/requirements.md`
at step 11.

## 22. Terminal stops release the lock

**Given** `PROJ-571` at step 8, this thread holds the lock at gen 1; the user says "skip" on
the step 8 review. The run is a coordinator's child.
**Expected steps:** a non-skippable stage, so the run stops: cancel this thread's helpers running step 8 (`task_cancel`, confirmed terminal; another owner's per **Another owner's task**, naming each live task by its link), log the refused skip, **Release** the lock, unpin this thread, then send
`DONE: terminal stop: skip refused at step 8` with `Plan conformance: n/a (terminal stop)` and
the draft PR's URL and state to the coordinator. Its `active-coordinators.md` line stays: the coordinator owns it
(`dev-workflow:coordinate-threads` section 6). The coordinator reads the PR's state itself
(section 4): an open draft, so it relays the stop and the PR to the owner as an unaccepted
delivery and keeps the child under section 6's open-PR case. A later "continue PROJ-571" claims the lock at
gen 2 with no **Stale lock** question and restarts at step 8. **Variant, not a child:** the
same stop removes this thread's line, releases the lock last and keeps the pin. **Variant,
before any claim:** step 1 finds the code repo marked read-only in the index, or the user
declines to continue past a leftover `proj-571/main` branch: a terminal stop with no lock to
release; it only deregisters (a coordinator's child only unpins and sends `DONE: terminal stop:`).
**Variant, no lock:** a **Stale lock** stop (a live owner, or "no" to the takeover question) at
step 1, Resume, Start over or Cancel, or a failed **Hold** check: also a terminal stop with no
lock; the thread deregisters (a child unpins) and does not stay registered.
**Variant, before registration:** a coexistence or config stop (step 0) keeps the pin and has
nothing to remove.
**Run log:** `step 8 | skip refused, run stopped (user) | head <sha> |` (its last line before
the release).
**Must NOT happen:** `owner.lock` left behind by a terminal stop; any write after the release;
a coordinator's child left pinned after its terminal stop, removing its own
`active-coordinators.md` line, or sending `DONE:` before the release; unpinning a thread that
is not a coordinator's child; a Stale lock or Hold stop leaving the thread registered.

## 23. Readiness-only run

**Given** "is PROJ-571 ready?" in a fresh thread; no `<handoffs_dir>/PROJ-571/` exists.
**Expected steps:** pin and register (Invariant 1); step 0 resolves the paths; step 1
resolves and fetches PROJ-571 and its linked items only; step 2 rates the checklist and gives
the verdict with the agenda; a terminal stop: it deregisters, holding no lock. **Variant,
existing run:** `requirements.md` exists; the thread reads it and `run-state.md` without
**Takeover**, reports their Status and Gap table, suggests "continue PROJ-571" and
deregisters. **Variant, old `gh` in a full run:** step 6, item 4 finds `gh issue create --help`
without `--blocked-by` for a two-slice plan, logs it and stops like a decline (scenario 7);
a single-slice run never runs the check.
**Run log:** none for a readiness-only run (no `<docKey>` directory);
`step 6 | gh lacks --blocked-by, run stopped | head <sha> |` for the variant.
**Must NOT happen:** a readiness-only run creating the `<docKey>` directory, `owner.lock`,
`snapshot.md` or run files; running step 0 items 3-5 (credentials, default-branch update,
repo procedure); taking over an existing run's lock; a `gh` flag check before step 6.

## 24. Resume of a legacy run doc

**Given** "continue PROJ-571"; `<handoffs_dir>/PROJ-571/requirements.md` was written by
pstack-intake 0.2.21: it holds Fetched snapshot, Config, Status, Verification, Chain artifacts
and a Run log with `owner | claimed gen 1`; there is no `run-state.md`, and no lock.
**Expected steps:** pin and register (step 0 items 1-2); the paths come from
`requirements.md`'s Config. ONE question: migrate (Recommended) or start over. On migrate:
**Takeover** claims gen 2, those sections move verbatim into a new `run-state.md` from the
template and leave `requirements.md`, the migration is logged, and Resume continues (Status
check, items 3-5, refetch). On start over: **Start over** reads the old Chain artifacts from
the archived `requirements.md`.
**Run log:** `owner | claimed gen 2 | head <sha> | thread <link>`,
`resume | migrated legacy run doc | head <sha> |`.
**Must NOT happen:** stopping because `run-state.md` is missing; migrating before the claim;
rewording or dropping a moved line; claiming gen 1 again; leaving the moved sections in
`requirements.md`.

## 25. Cancel while a third party edits the ticket

**Given** `owner/repo#12` at step 8; the user says "cancel" and picks the ticket comment
offer. Between the comment and its read-back, a teammate edits #12's body.
**Expected steps:** the read-back has the new comment (its id and this account) and a changed
body, so it differs by more than the own write. During **Cancel** that is only logged; the
snapshot stays as it was, Status stays Cancelled and the lock is released last. A later
"continue owner/repo#12" asks revive or start over; on revive, Resume item 1 meets the diff
and applies **Freshness rules** then.
**Run log:** `cancel | cancelled at step 8 | head <sha> | dirty: none`,
`freshness | pending (cancel) | head <sha> | #12 body changed`.
**Must NOT happen:** Status Draft, a re-approval question, a step 7 re-invocation or a
Freshness helper cancel line during Cancel; refreshing the snapshot over the teammate's edit.

## 26. Manual AC after Approval in a coordinator's child

**Given** `PROJ-571` past Approval; AC-2's method is manual by user; the run is a
coordinator's child.
**Expected steps:** step 9 needs AC-2 confirmed, an allowed question after Approval
(**Controls**). The thread sends `OWNER QUESTION: manual AC-2` with the check to perform and
ends its turn. The coordinator relays it to the owner. On the owner's "confirmed", step 9
records AC-2 `verified`, "user confirmed <date>"; merge (step 11) becomes possible once every
active AC is verified or post-merge.
**Run log:** `step 9 | verify | head <sha> | 2/2 verified; AC-2 user confirmed <date>`.
**Must NOT happen:** this thread or the coordinator answering the manual AC from `plan.md`,
`requirements.md` or poteto-mode's evidence; recording "user confirmed" without the owner's
answer; treating it as outside the allowed question kinds.

## 27. A coordinator's child refuses a Stale lock before any PR

**Given** a coordinator briefed child C to run "intake PROJ-571"; `<handoffs_dir>/PROJ-571/`
holds a `requirements.md` and an `owner.lock` naming thread T, which has an active run.
**Expected steps:** C pins and registers (its coordinator owns the line), goes to **Resume**,
and **Takeover** meets a live owner: a **Stale lock** stop, a terminal stop holding no lock.
C writes no Run log line under T's lock, unpins itself and ends with
`DONE: terminal stop: PROJ-571 is owned by live thread <T link>` and
`Plan conformance: n/a (terminal stop)`; it names no PR. The coordinator (coordinate-threads
section 4) sees the terminal-stop form before its conformance check and, with no PR named,
accepts it: it relays the stop and reason to the owner, does not send it back and does not restart the work. Section 6 then
cleans C up as a no-PR child: removes a clean worktree with nothing unpushed, settles and
deletes C's thread, and removes C's `active-coordinators.md` line. Before accepting, the
coordinator runs `gh pr list -R <owner>/<repo> --head proj-571/main --state all --json
number,state,isDraft`; it lists nothing. **Variant, PR listed:** it lists a PR, which the
coordinator handles by its state as a named PR (scenarios 29 and 30).
**Run log:** none from C (it never held the lock).
**Must NOT happen:** C sending a bare `DONE:` without `Plan conformance: n/a (terminal stop)`;
the coordinator sending it back for a missing `Conformance args:` line, running
`plan-conformance.sh`, or re-launching the intake; C removing its own `active-coordinators.md`
line; C's line, pin or thread left behind after section 6.

## 28. A coordinator's child completes step 12 after merge

**Given** a coordinator's child C ran `PROJ-571` through step 11; its conformance row covers
head `<h>`; the owner squash-merges the PR and C runs step 12, removing its step 7 worktree.
**Expected steps:** step 12 cleans up, deregisters (C leaves its line) and releases the lock
last, unpins, then sends a normal `DONE:` with the PR URL and state `MERGED`,
`Plan conformance: <script line>; reviewer matches @<h>; amendments none` and
`Conformance args: <plan.md> - <primary clone>`. The coordinator applies its conformance
gate (section 4): it reads `<h>` from the PR; `git merge-base --is-ancestor <h> origin/main`
exits 1 (squash), so the compare merge base is `<base>`. It runs `plan-conformance.sh`, gets
`PASS 0 deviations @<h>`, relays the delivery, then cleans C up as PR merged (section 6).
**Variant, merge commit:** the owner merges with a merge commit `<m>`, so `--is-ancestor`
exits 0 and the compare merge base is `<h>` itself (an empty range). The coordinator takes
`<base>` from `git merge-base <m>^1 <h>`, the commit C's branch started from, and gets the
same PASS. **Variant, prior PASS:** the coordinator already got `PASS 0 deviations @<h>` for C
before the merge: it accepts the `DONE:` without rerunning the script. **Variant, merged
outside step 11:** no step 11 row covers `<h>`, so C sends
`Plan conformance: none (merged at <h> without a step 11 row)` with `Conformance args:` for
`<h>`, and the coordinator's own run decides.
**Run log:** `step 12 | cleanup | head <default branch sha> | removed <paths>; kept none`.
**Must NOT happen:** C sending `DONE: terminal stop:` or `Plan conformance: n/a` for the step
12 completion; `Conformance args:` naming the removed worktree; the coordinator skipping the
conformance gate for it; running the script on `<h>..<h>` after a merge-commit merge and
sending C back for `FAIL EMPTY_SLICE`.

## 29. A child labels a ready PR as a terminal stop

**Given** a coordinator's child C sends `DONE: terminal stop: <reason>` with
`Plan conformance: n/a (terminal stop)` and a PR URL; the coordinator's
`gh pr view <url> --json state,isDraft,headRefOid` shows `OPEN`, `isDraft` false.
**Expected steps:** an open non-draft PR is a delivery, so the coordinator (section 4) treats
the message as a normal `DONE:` and sends it back for the `Plan conformance:` and
`Conformance args:` lines. **Variant, merged:** the PR is `MERGED` and the coordinator holds
no `plan-conformance: PASS 0 deviations @<headRefOid>` for C: the same send-back. **Variant,
merged with a prior PASS on that head:** the stop is accepted and C is cleaned up as PR
merged. **Variant, unreadable PR:** `gh pr view` fails (wrong account, private fork, bad URL):
the coordinator relays the stop to the owner as not accepted.
**Must NOT happen:** accepting the stop on the child's label; relaying the PR as done without
a conformance PASS on its head; trusting the child's stated PR state over the coordinator's
own read.

## 30. Cancel closes the draft PR in a coordinator's child

**Given** a coordinator's child C at step 8 with draft PR #40 on `proj-571/main`; the user
says "cancel" and picks the close-draft offer.
**Expected steps:** **Cancel** runs, closes #40, releases the lock last, unpins and sends
`DONE: terminal stop: cancelled at step 8` with `Plan conformance: n/a (terminal stop)` and
#40 `CLOSED`. The coordinator reads #40's state (`CLOSED`), relays the stop and #40 to the
owner as an unaccepted delivery and applies section 6's Closed unmerged case: keeps
`proj-571/main` locally and on origin, removes C's worktree only when
`status --porcelain --ignored` lists nothing or only caches and it is not locked (otherwise
keeps it and says why), then settles and deletes C's thread and removes C's
`active-coordinators.md` line.
**Run log:** `cancel | cancelled at step 8 | head <sha> | dirty: none`.
**Must NOT happen:** treating #40's commits as merged; deleting `proj-571/main` locally or on
origin without the owner's say; `--force` or `rm -rf` on the worktree; C's line or thread left
behind; marking #40 accepted.

## 31. A formatted Jira comment confirms

**Given** step 6 posts a Jira comment on `PROJ-571` whose text has a bulleted AC list and a
bold heading; the create call returns the comment id but not the stored body.
**Expected steps:** the read-back has that id and this account as author. Both sides are
rendered to plain text (the read-back from ADF, the posted text with its list and emphasis
markers stripped), then trimmed, given LF line endings and whitespace-collapsed: they are
equal, so the write is confirmed and, nothing else differing, the snapshot is refreshed.
**Variant, stored body returned:** the read-back body is compared with that stored body.
**Variant, edited by someone else:** a teammate changed a bullet before the read-back: the
plain texts differ, so the write is not confirmed and the comment is a refetch diff.
**Run log:** `step 6 | snapshot refreshed (own write) | head <sha> | Jira comment <id>`.
**Must NOT happen:** comparing the read-back's plain text with the posted markup as written;
confirming on id and author alone; a formatted comment logged `write not confirmed` when no
one edited it.

## 32. Exempt run: scripts only

**Given** `PROJ-571` Exempt tier (a docs-only diff, `docs/guide.md`; no behavioural or factual
load); one slice S1 with its Verification block; poteto-mode returned the draft PR at `<sha>`.
**Expected steps:** 8 picks Exempt on the actual diff, runs `plan-conformance.sh` (PASS) and
`intake-coverage.sh` (exit 0), and dispatches no model reviewer; records the `conformance` row
with the script's first line, FAIL/WARN set `none`, `coverage PASS` and
`reviewer n/a (Exempt)`, and the `review` row `exempt (docs only) @<sha>`; 9 verifies each
active AC; 10 reads the PR back; 11 passes its gate (the script-only conformance row satisfies
the conformance part for Exempt) and the `DONE:` carries
`Plan conformance: plan-conformance: PASS 0 deviations @<sha>; reviewer n/a (Exempt) @<sha>; amendments none`.
**Run log:** `step 8 | plan-conformance: PASS 0 deviations @<sha> | head <sha> | coverage PASS; reviewer n/a (Exempt)`,
`step 8 | review exempt (docs only) | head <sha> |`, `step 9 | verify | head <sha> | 1/1 verified`; no
`dispatch` line for a model reviewer.
**Must NOT happen:** a cold reviewer, `interrogate` or `thermos` dispatch for the Exempt diff;
step 11 blocking on a missing reviewer verdict; a conformance row with no FAIL/WARN line set.

## 33. Routine run: one merged cold reviewer

**Given** `PROJ-571` Routine tier (two files, under 150 lines, no called signature changed);
poteto-mode returned the draft PR at `<sha>` and ran no diff reviewer.
**Expected steps:** 8 picks Routine, runs the scripts (PASS), then the ONE merged cold reviewer
dispatch of **Conformance**, item 2 (stages/deliver.md): correctness findings and per-slice verdicts.
The thread records the `conformance` row (verdicts) and, once the findings are dispositioned,
the `review` row (`merged cold reviewer`); step 11 accepts both rows. **Mechanical variant:**
for a dependency bump the same reviewer runs conformance-only (no correctness findings); the
review row is `exempt (mechanical: dependency bump) @<sha>` and the conformance row carries the
per-slice verdicts.
**Run log:** `dispatch | step 8 merged cold reviewer | head <sha> | base <merge-base> worktree <path> task <id>`,
`step 8 | plan-conformance: PASS 0 deviations @<sha> | head <sha> | reviewer matches S1`,
`step 8 | review merged cold reviewer | head <sha> | 1 fixed, 0 accepted, 0 deferred`.
**Must NOT happen:** a second model dispatch (`interrogate` or a separate conformance reviewer)
for Routine; the reviewer brief carrying `requirements.md`, the sketch or the chat; a
same-family reviewer; a correctness-findings pass in the mechanical variant.

## 34. Bounded fix round, then full rerun on a trigger

**Given** a Full run with a `conformance` row at head A (script PASS, S1 and S2 `matches`, FAIL/WARN
set `none`, amendments none, Base `<merge-base>`); a fix round lands commit B touching S1 only.
**Expected steps:** 8 reruns the script on the full `<merge-base>..B` (PASS, no new FAIL/WARN
line) and checks the full-rerun triggers: plan.md and amendments.md hashes unchanged, no
requirements change, `intake-covers.sh` says `DELTA 1 commits behind`, the merge-base is
unchanged, the prior row has verdicts. None holds, so the reviewer reads only `A..B` with the
prior verdicts and open findings and reports S1 `matches` and no prior `missing` left. The new
row records Base `<merge-base>` and `delta from A`. **Then** a second fix round adds an
amendment `A-1`: trigger (b) (amendments.md sha256 differs from the prior row) holds, so the
reviewer reads the full `<merge-base>..<head>`. **Then** a third round merges the default branch
into the run branch: the merge-base moved and `intake-covers.sh` lists a `merge` line (trigger
(f)), so the reviewer reads the full range again.
**Run log:** `dispatch | step 8 conformance reviewer delta A..B | head B | base A worktree <path> task <id>`,
`freshness | conformance delta A..B (no full-rerun trigger) | head B |`,
`freshness | conformance full rerun: trigger (b) amendments.md changed | head C |`,
`freshness | conformance full rerun: trigger (f) merge-base moved | head D |`.
**Must NOT happen:** the script running on the delta only; a delta read after a trigger holds; a
delta brief carrying the requirements doc; trusting a delta read when `intake-covers.sh`
returned `NOT_ON_BRANCH`.
