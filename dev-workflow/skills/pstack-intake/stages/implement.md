# pstack intake: implement (step 7)

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting in this stage.

## 7. Implement

**Checkout.** Confirm the primary clone is the resolved repo
(`git -C <primary> remote get-url origin` names `<owner>/<repo>`), or ask. Then
`git -C <primary> fetch origin` and create the run's ONE worktree:
`git -C <primary> worktree add <path> -b <docKey lowercase>/main origin/<default>`. `<path>`
follows the coordinator home's worktree rules when it has them; otherwise it is a sibling of
the primary clone, `<primary>/../<repo>-<docKey lowercase>`. When this run's Run log already
records the worktree and branch, reuse them only after **Worktree identity** passes. Otherwise,
if the branch exists locally or on origin, stop: it is reused only through **Start over**'s
reconciliation (operations/interruption.md), which then checks it out in place of `-b`. Log
`step 7 | worktree <path> branch <docKey lowercase>/main | head <sha> | base origin/<default> @<sha>`.

**Worktree identity.** Before any reuse of a recorded worktree (here, a fix round, **Resume**,
**Start over**), check all four; on any mismatch stop and ask, and never repair it in place:
- `git -C <primary> worktree list --porcelain` has a `worktree` line whose path, after
  realpath, equals the recorded path after realpath.
- `git -C <path> rev-parse --path-format=absolute --git-common-dir` equals
  `git -C <primary> rev-parse --path-format=absolute --git-common-dir` (both after realpath).
- `git -C <path> remote get-url origin` names `<owner>/<repo>`.
- `git -C <path> branch --show-current` equals the recorded branch exactly.

**Implement.** Apply **Delivery choice**, fill the **Step 7 prompt**, log the pre-dispatch
line (task `in-thread`), and invoke `/poteto-mode` (`t3-pstack:poteto-mode`) once, with `<worktree>` as the work dir.
poteto-mode runs in this thread and starts its own helpers with `delegate_task`; its router
picks the playbook. The plan's suggested playbook is a hint, not an order. A chosen playbook
that differs from the hint is fine; a Prohibited one never runs.

When it returns, record: a `step 7 | poteto-mode run: playbook <p>, PR #<n> | head <sha> |`
line, its dispatch ledger (**Pre-dispatch record**), and the **poteto-mode run** row in Chain
artifacts. Confirm every ledger task is terminal (`task_status`, no `hasPendingChildRuns`;
cancel it first as **Helper wait** says when it is a stall) before steps 8-10 touch the worktree.
If it stopped for a scope or AC change, apply
**Freshness rules** (stages/validate.md). If it returned a deviation, resolve it as step 8's **Plan conformance**
item 4 says before anything else runs. If it stopped because routing picked a Prohibited playbook, log
`step 7 | routing picked <playbook>, stopped | head <sha> |` and ask: re-invoke naming the
plan's suggested playbook (Recommended), or pause.

**Helper wait.** Before ending a turn, list your own pending background tasks. A subagent that T3 lists with runCount 0 and a blank prompt (in the recorded cases a background observer, which may have run in Claude Code and may show `running`)
is cancelled or settled and removed, so the turn ends with no live
child work and the completion reaches the parent. `waiting` is not healthy: read each
`pendingBackgroundTasks` child's latest run status (the child thread's own list via
`t3_thread_read`, or this thread's `delegate_task` tasks via `task_status`). A child whose latest run is `completed` and whose only pending work is subagents T3 lists with runCount 0 and a blank prompt, whatever their status, is a stall: read its result (`task_status` summary or
`t3_thread_read`), `task_cancel` the child (a finished task keeps its result), confirm with
`task_status` that it is terminal, then continue and tell the owner or coordinator. A completed child with a descendant that has a run in progress (subagents T3 lists with runCount 0 and a blank prompt do not count, whatever their status) is not a stall; check it again after 15 minutes. `task_status` alone cannot show the stall: its aggregate status stays `running` and `hasPendingChildRuns` covers later runs in the child's own thread, not descendants, so before cancelling `t3_thread_read` the child thread and each pending child under it and confirm no descendant run is in progress (subagents T3 lists with runCount 0 and a blank prompt do not count); an inspection you could not complete is unknown, not a stall, so check it again later. A descendant waiting on an approval or question (`pendingRequestCount` above 0) is not a stall: surface it to the owner or coordinator instead of cancelling. In this machine's T3 store (2026-12-03 to 2026-12-07), every Claude subagent with a blank prompt was a `sidkik-sdlc-observer` background observer; why it attaches is unverified.

A fix round (step 8, step 10), a replan or a rerun re-invokes poteto-mode with the same
prompt and consolidated scope: the findings or changes to make, the same worktree and branch,
and new commits only. Log a new pre-dispatch line and record its ledger the same way.

**Delivery choice.** Before EVERY poteto-mode invocation, whatever its reason, look up the
run's PR: `gh pr list -R <owner>/<repo> --head <docKey lowercase>/main --base <default> --state open --json number,url`.
- **Exactly one:** use **Delivery (fix round)** below, in place of **Delivery (first run)**,
  filled with its number. When the Run log records no PR or another number, first log
  `step 7 | PR #<n> adopted | head <sha> | <url>`.
- **None:** use **Delivery (first run)**, even when an earlier run returned without a PR
  (a Prohibited playbook stop, a pause, a failure before `gh pr create`).
- **More than one:** stop and ask which is the run's PR; run nothing.

The PR's existence picks the Delivery line, not how many runs came before.

**Step 7 prompt.** Fill every field with absolute paths (`<lock script>`: **Owner lock**,
operations/ownership.md) and paste it as the invocation's argument.

```text
Goal: <goal in plain words>
Requirements (read-only): <handoffs_dir>/<docKey>/requirements.md
Plan (read-only): <handoffs_dir>/<docKey>/plan.md
Amendments (read-only): <handoffs_dir>/<docKey>/amendments.md, or none
Active AC:
- AC-<n>: <text>   (one line per active AC)
Slices: S<id>: AC <ids>, sub-issue <owner/repo#N or none>   (one line per slice)
Verification: each slice's Verification block in plan.md is the bar the work must meet.
Tests alone are not sufficient; the live check must pass.
Commits: every commit names ONE slice with the git trailer Slice: S<id>, or Slice: docs for
the docs/specs/<docKey>-requirements.md, -plan.md and -amendments.md copies. Git reads trailers from the message's last paragraph only, so the
Slice: line goes in that final block, together with any Co-Authored-By: line, and nothing
follows it.
Design: <sketch or design path, or none>. Use it; redesign only if it is wrong, and say why.
Repo rules: <quoted from run-state.md's Repo procedure (step 0, item 5)>
Checkout: worktree <path>, branch <docKey lowercase>/main, base origin/<default> @<sha>.
All work lands on that branch. This thread's T3 checkout is not the target repo: treat
<path> as a checkout other than the one t3_worktree_status names (poteto-mode Subagents).
Delivery (first run): exactly ONE PR from <docKey lowercase>/main to <default>, created as a DRAFT;
this overrides opening-a-pr's ready default. It also overrides poteto-mode's "A PR opens
only from a T3 thread's branch" for this run: the PR opens from the run branch in <path>.
Never use the run's own PR tool (pull_request_create, draft: true): it resolves to this
thread's checkout, not <path>. From <path>, run
git -C <path> push -u origin <docKey lowercase>/main, then
gh pr create -R <owner>/<repo> --draft --base <default> --head <docKey lowercase>/main
--title <title> --body-file <file outside <path> and <handoffs_dir>>, and read it back
with gh pr view <docKey lowercase>/main -R <owner>/<repo> --json url,isDraft,headRefName,baseRefName
(isDraft true, head and base as above, or stop and report). Every gh command carries
-R <owner>/<repo>. Title: the repo's conventions<; Jira: the key PROJ-571 after
any conventional-commit prefix>. Body: opening-a-pr's headings, plus these lines:
<Closes/Refs lines per Ticket references: Refs until step 9 verifies>, <the Jira issue URL>,
every active AC not verified, with its result, skipped steps. Commit copies of the docs above
as docs/specs/<docKey>-requirements.md, docs/specs/<docKey>-plan.md and, when Amendments is
not none, docs/specs/<docKey>-amendments.md<, unless: the repo rule that says otherwise>;
no other file from <handoffs_dir>/.
Review: tier <tier>. Exempt or Routine: run no diff reviewer (step 8 owns it). Full: run
<reviewers> on the actual diff, starting `t3-pstack:interrogate`'s adversaries on <the seat list
resolved per **Interrogate seats** (stages/validate.md), written out one seat per line, no
others>, and report each verdict with the head SHA it covered.
CI: get checks green with bounded fixes (2 attempts per failure). No babysit drive mode.
Limits: never merge or mark the PR ready; never force-push; never run shipping,
autopilot-full, autopilot-stack, autonomous-run, worktree-cleanup or orchestrate: if
routing picks one, stop and ask before running it; each ticket or issue comment or edit
needs the user's live yes (this overrides "just do it"); never write anything under
<handoffs_dir>/; before each commit, each push and each PR write, run
<lock script> hold <handoffs_dir>/<docKey> <threadId> <n>, and on any exit but 0 stop and
return; if scope or an AC must change, stop and return. Stay
inside each slice's Files and Tests paths in plan.md and the paths Amendments allows for
it. A file outside them, or behaviour the plan does not name, is a deviation: do not make
it; stop and return it (path or behaviour, slice, why it seems needed). Restoring a path
to its base content because the fix round asks for that revert is not a deviation. This
overrides poteto-mode's "make any choice you can undo". Before any step known to raise an
approval prompt (a hook or permission rule that answers ask, such as a terraform/tofu
apply or destroy), do not run it: stop and return the gate and the exact command, since a
prompt in a helper stalls unseen.
Wake rules: Before ending a turn, list your own pending background tasks. A subagent that T3 lists with runCount 0 and a blank prompt (in the recorded cases a background observer, which may have run in Claude Code and may show `running`)
is cancelled or settled and removed, so the turn ends with no live
child work and the completion reaches the parent. `waiting` is not healthy: read each `pendingBackgroundTasks`
child's latest run status (the child thread's own list via `t3_thread_read`, or this thread's
`delegate_task` tasks via `task_status`). A child whose latest run is `completed` and whose only pending work is subagents T3 lists with runCount 0 and a blank prompt, whatever their status, is a stall: read its result (`task_status` summary or `t3_thread_read`),
`task_cancel` the child (a finished task keeps its result), confirm with `task_status` that it
is terminal, then continue and tell the owner or coordinator. A completed child with a descendant that has a run in progress (subagents T3 lists with runCount 0 and a blank prompt do not count, whatever their status) is not a stall; check it again after 15 minutes. `task_status` alone cannot show the stall: its aggregate status stays `running` and `hasPendingChildRuns` covers later runs in the child's own thread, not descendants, so before cancelling `t3_thread_read` the child thread and each pending child under it and confirm no descendant run is in progress (subagents T3 lists with runCount 0 and a blank prompt do not count); an inspection you could not complete is unknown, not a stall, so check it again later. A descendant waiting on an approval or question (`pendingRequestCount` above 0) is not a stall: surface it to the owner or coordinator instead of cancelling. In this machine's T3 store (2026-12-03 to 2026-12-07), every Claude subagent with a blank prompt was a `sidkik-sdlc-observer` background observer; why it attaches is unverified.
Put these limits and the wake rules in every helper brief.
Return: PR URL; head SHA; commits; the playbook chosen; per AC, evidence (command plus one
output line); per planned check, its result (command plus one output line, or "not run" /
"replaced by <check>: <why>"); review rows (reviewer, verdict, head); the dispatch ledger
with every helper's role, task id, and any worktree or branch it made; each deviation
stopped (path or behaviour, slice, why); open questions.
```

**Delivery (fix round).** Replaces the prompt's `Delivery (first run)` paragraph whenever
**Delivery choice** finds the PR; the Body, docs/specs copy and Title lines stay.

```text
Delivery (fix round): the PR already exists: #<n>, head <docKey lowercase>/main, base
<default>. Do not run gh pr create and do not open any other PR. Commit the new work on
<docKey lowercase>/main in <path>, push it fast-forward with
git -C <path> push origin <docKey lowercase>/main, then read back the recorded PR with
gh pr view <n> -R <owner>/<repo> --json url,isDraft,headRefName,baseRefName,headRefOid
(isDraft true, head and base as above, headRefOid equal to git -C <path> rev-parse HEAD,
or stop and report). Never use pull_request_create. Every gh command carries
-R <owner>/<repo>.
```
