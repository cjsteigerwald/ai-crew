---
name: pstack-intake
description: >
  Resumable intake for an existing ticket in a t3-pstack session: resolves and fetches it,
  gap-analyzes it, interviews the user one question at a time until every gap is closed or
  deferred, writes its requirements doc under the crew-config handoffs directory, then plans
  with a verification block per slice, splits large items into GitHub sub-issues, and
  implements through one t3-pstack poteto-mode run in a single worktree that opens one draft
  PR. Checks reviews by tier, verifies each AC and cleans up branches and worktrees after
  merge. Use for "intake PROJ-571", "pick up owner/repo#N", "start work on #12", "continue
  PROJ-571", a pasted Jira or GitHub issue URL, or "is this ticket ready" in T3 Code sessions
  started from the coordinator home. Needs the t3-pstack plugin. In T3, prefer this over
  dev-workflow:intaking-work-items.
---

# pstack intake

Turn an existing ticket into a settled, testable requirements doc before any design or code,
then drive it to a draft PR with t3-pstack's skills as bounded steps. Run the steps in order;
the gate in step 3 is hard.

Built for T3 Claude threads. In plain `claude` the skill is discoverable, but pstack's
delegating skills need T3's `delegate_task` and will not run there (`t3-pstack:poteto-help`).

## When to enter

Enter on a ticket reference or pasted issue URL ("intake PROJ-571", "pick up owner/repo#N",
"start work on #12"), on "continue <docKey>", on "is this ticket ready", or on any other input
that invokes this skill. Whatever the input, **Invariants** item 1 runs first.

**Requires:** the t3-pstack plugin (`poteto-mode`, `interrogate`, `thermos`, `architect`,
`figure-it-out`, `fix-ci`); for a large item, a `gh` whose `gh issue create --help` lists
`--parent` and `--blocked-by` (checked in step 6, item 4).

## Invariants

1. **Pin first, then register, for every input.** The first action of every entry, first entry
   or Resume, is step 0's pin: `t3_thread_organize` with action `pin` and no `threadId`. The
   pin always runs. Registration in `<handoffs_dir>/active-coordinators.md` (step 0, item 2)
   runs once step 0's path checks pass (all config values and `<pstack-intake path>`). Both run
   before this skill decides whether the input is a ticket, a readiness question, a resume or
   anything else, and neither is skipped because the input looks unusual, malformed or
   read-only: the pin is how the owner identifies parent and coordinator threads. A stop before
   those checks pass (coexistence, a missing config library, a missing or invalid config value,
   a missing `<pstack-intake path>`) leaves only the pin: the thread is pinned, not registered,
   and the run ends there. Otherwise finish step 0
   ([stages/preflight.md](stages/preflight.md)).
2. **Hold.** One thread owns a run at a time, through `<handoffs_dir>/<docKey>/owner.lock/`
   (`<lock>`). Before every write to the run state, poteto-mode invocation, delegate dispatch,
   PR or ticket write, and git write, the lock script's `hold` must pass for this thread and
   the generation it claimed; otherwise write and dispatch nothing, name the owner and stop
   (**Hold**, [operations/ownership.md](operations/ownership.md)).
3. **Controls** (below) govern every question, skip, Non-skippable stage and external write.
4. **covers** is the one predicate for whether a review, verify or conformance row covers
   HEAD; it lives in **Freshness rules** ([stages/validate.md](stages/validate.md)).
5. **Paths**, pstack skills as bounded steps and **Prohibited playbooks**: **Ownership** below.
   **Review tiers** live in [stages/validate.md](stages/validate.md); step 6 applies them to the
   plan.

## Stages

Steps run in order. Before acting in a stage, read its file whole; an operation file is read
whole when its trigger comes up. The files sit beside this one: `<pstack-intake path>` with
`SKILL.md` replaced by `stages/<file>` or `operations/<file>`. A "step N" reference lives in
the stage file this table names. A bold section name with no step or path is in the same
file, in this file, or in the operation file the second table lists for it.

| Stage file | Steps | Prerequisites | Required outputs | Next stage |
|---|---|---|---|---|
| [stages/preflight.md](stages/preflight.md) | 0 | none (Invariant 1 pins first) | paths resolved; thread pinned and registered; items 3-5 once the lock is claimed (step 1 or Resume) | intake.md, or Resume |
| [stages/intake.md](stages/intake.md) | 1-5 | step 0, items 1-2 | Owner lock claimed; `snapshot.md`; `requirements.md` approved, Status Ready; step 3 gate passed; writeback offer made | plan.md (a readiness question stops at step 2) |
| [stages/plan.md](stages/plan.md) | 6 | Status Ready | `plan.md` passing the coverage check; `gh` checked and sub-issues for a large item; plan pass (Full tier); Approval logged; handoff (item 7) | implement.md |
| [stages/implement.md](stages/implement.md) | 7 | Approval and the step 6 handoff logged | worktree and run branch logged; draft PR; poteto-mode run row and dispatch ledger, every task terminal | validate.md |
| [stages/validate.md](stages/validate.md) | 8-10 | the run's PR exists | conformance row PASS; review rows; Verification table and verify row; draft PR with doc copies and ticket references; CI green or blocker named | close.md |
| [stages/close.md](stages/close.md) | 11-12 | step 11: review, verify and conformance rows cover the PR head; step 12: the PR merged | Status Delivered or Partial; close-out offers; after merge, the step 12 cleanup line | none |

| Operation file | Covers | When |
|---|---|---|
| [operations/ownership.md](operations/ownership.md) | **Owner lock** (Claim, Hold, Release, Stale lock), **Takeover** | step 1 claims; Hold before every write; Resume, Cancel, Start over and the handoff claim or release |
| [operations/handoff.md](operations/handoff.md) | step 6, item 7: `handoff.md`, resume memory, this thread or a fresh thread, Continue here | after Approval, before step 7 |
| [operations/resume.md](operations/resume.md) | **Resume**: refetch, reconstruct, status block, Suggested next | "continue <docKey>", or step 1 finds `requirements.md` |
| [operations/interruption.md](operations/interruption.md) | **Pausing**, **Cancel**, **Start over** | the user pauses, cancels or starts over; a Resume whose `run-state.md` has Status Cancelled, before anything else |

## Ownership

Once this skill is entered, first entry or resume, it is the outer workflow. Every pstack
skill and playbook runs as a bounded step that returns control here.

- The session-start nudge to enter `t3-pstack:poteto-mode` is satisfied by step 7, which
  invokes it with the **Step 7 prompt**. Do not enter poteto-mode earlier. This skill does not
  use `dev-workflow:coordinate-threads` and starts no worker threads; it never runs in a
  session that has loaded it (step 0).
- Invoke a pstack skill as `t3-pstack:<name>` (`/t3-pstack:<name>` or the Skill tool). Most
  are `disable-model-invocation`; when the Skill tool refuses one, read
  `<plugin root>/skills/<name>/SKILL.md` whole and follow it, as poteto-mode does.
  Playbooks live at `<plugin root>/skills/poteto-mode/playbooks/<name>.md`. A user-invoked
  pstack-intake counts as user instruction, so it may open pstack skills directly (user
  instructions take precedence over the session-start "only from poteto-mode" rule).
- **`<plugin root>`:** read `plugins/installed_plugins.json` under the active config home
  (`$CLAUDE_CONFIG_DIR`, else the home Claude Code runs from) and take the `installPath` of
  `t3-pstack@t3-pstack`. With more than one entry, take the user-scope one, else the highest
  version. Fallback: the directory containing `skills/poteto-mode/SKILL.md` under
  that home's `plugins/cache/`. Validate that `skills/poteto-mode/SKILL.md` exists there.
- Paste the Delegate contract into every delegate this skill starts itself (`architect`,
  `figure-it-out`, `interrogate`, step 8 reviewers, `fix-ci`). The poteto-mode run gets the
  **Step 7 prompt** instead.
- `t3-pstack:architect` runs only with its checkpoint: design sketch, then stop before code.
- `t3-pstack:figure-it-out` never runs in steps 1-5. In step 6 it designs the phase list only;
  execution happens in step 7.
- **Prohibited playbooks:** `shipping`, `autopilot-full`, `autopilot-stack`,
  `autonomous-run`, `worktree-cleanup`, and `orchestrate` if a later t3-pstack adds it. They
  never run in this skill; the Step 7 prompt carries the list.
- Start pstack-intake from the coordinator home (`<coordinator_home>`, step 0).
- **Paths.** `<workspace_root>`, `<coordinator_home>`, `<handoffs_dir>`, `<t3_worktrees_dir>`
  and `<pstack-intake path>` are the absolute values step 0 resolves and step 1 records in
  `run-state.md`'s Config section. Every later step, Resume and every brief uses them, never
  `${CLAUDE_PLUGIN_ROOT}`: delegates may not have it.
- **Run state** lives in `<handoffs_dir>/<docKey>/` for the whole run: `requirements.md`
  (what the user approved), `run-state.md` (Config, Repo procedure, Status, Verification,
  Chain artifacts, Run log; [template.md](template.md)), `snapshot.md`, `plan.md`,
  `amendments.md` and `handoff.md` (step 6, item 7). Only the thread holding the **Owner
  lock** writes them; poteto-mode and every delegate report rows and that thread records them.
  The directory is not a repo, so nothing there is committed; only `requirements.md`,
  `plan.md` and `amendments.md` are copied into the PR (step 10, **Doc copy**).
- **No target checkout before step 7.** Until then this thread reads target code only from the
  primary clone (under `<workspace_root>`, step 1; fetched, on its default branch):
  `git -C <primary> show origin/<default>:<path>`, or plain reads. It makes no worktree, branch
  or commit in the target repo. Delegates in steps 1-6 get the same rule. Step 7 creates the
  run's one worktree.
- **Review.** **Review tiers** (stages/validate.md) is the policy. Do not load `dev-workflow:review-policy`.
  No `fresh-verifier`, no `codex-adversary`.
- "Opening a PR" runs inside a step 7 poteto-mode run only while the run's PR does not exist
  yet. **Delivery choice** (step 7) looks the PR up before every invocation: with none, the
  prompt carries **Delivery (first run)** (draft, and `gh pr create -R` from the worktree);
  with exactly one, **Delivery (fix round)**, which pushes to the recorded branch, reads back
  that PR and never runs `gh pr create`. Delegates never run it.

## Delegate contract

Fill and paste this block verbatim at the top of every delegate invocation this skill makes.
Children get only their brief, never this context. Fill `<handoffs_dir>` with its absolute
value (**Paths**).

```text
Intake delegate contract (<docKey>, step <n>)
Requirements: <handoffs_dir>/<docKey>/requirements.md (read-only for you)
Permitted phase: <e.g. design sketch only | review diff base..head | fix CI only>
Inputs: <plan path, base SHA, worktree path or primary clone>
Active AC: <AC-1, AC-3>   (deliver or check only these)
You may write: <worktree path and files, or "nothing, report only">
Stop point: <e.g. "sketch reported, before any implementation" | "checks green, commit pushed">
Prohibited: open or edit a PR; mark anything ready; merge; push unless told; force-push;
edit, comment on, transition or close any ticket; change scope, AC or the requirements doc;
write anything under <handoffs_dir>/; run "Opening a PR", the babysit playbook or a
Prohibited playbook (shipping, autopilot-full, autopilot-stack, autonomous-run,
worktree-cleanup, orchestrate).
Propagate: every child brief you write carries this entire block unchanged; permissions
may only narrow, never widen; this block overrides any skill or playbook instruction it
conflicts with; if you cannot propagate it, do not spawn, stop and report.
Before ending a turn, list your own pending background tasks. A subagent that T3 lists with runCount 0 and a blank prompt (in the recorded cases a background observer, which may have run in Claude Code and may show `running`)
is cancelled or settled and removed, so the turn ends with no live child
work and the completion reaches the parent. `waiting` is not healthy: read each
`pendingBackgroundTasks` child's latest run status (the child thread's own list via
`t3_thread_read`, or this thread's `delegate_task` tasks via `task_status`). A child whose latest run is `completed` and whose only pending work is subagents T3 lists with runCount 0 and a blank prompt, whatever their status, is a stall: read its result (`task_status`
summary or `t3_thread_read`), `task_cancel` the child (a finished task keeps its result),
confirm with `task_status` that it is terminal, then continue and tell the owner or coordinator. A completed child with a descendant that has a run in progress (subagents T3 lists with runCount 0 and a blank prompt do not count, whatever their status) is not a stall; check it again after 15 minutes. `task_status` alone cannot show the stall: its aggregate status stays `running` and `hasPendingChildRuns` covers later runs in the child's own thread, not descendants, so before cancelling `t3_thread_read` the child thread and each pending child under it and confirm no descendant run is in progress (subagents T3 lists with runCount 0 and a blank prompt do not count); an inspection you could not complete is unknown, not a stall, so check it again later. A descendant waiting on an approval or question (`pendingRequestCount` above 0) is not a stall: surface it to the owner or coordinator instead of cancelling. In this machine's T3 store (2026-12-03 to 2026-12-07), every Claude subagent with a blank prompt was a `sidkik-sdlc-observer` background observer; why it attaches is unverified.
Return to the caller at the stop point with:
what changed, commits (SHAs), evidence, open questions, the task id and any worktree or
branch of every child you started, and the Chain artifacts rows, Verification rows and Run
log lines you produced.
```

## Controls

- Announce once at start: the user can say "skip <step or question>" or "cancel" anytime.
- Skipping a gap question or row is a recorded deferral ("deferred (user) <date>"); it never
  makes a row Present. Skipping a whole step: warn in one line what it loses, log it in the
  Run log, continue. Skipped steps are named in the PR body.
- **Non-skippable stages.** "skip" cannot bypass: the step 3 gate; **Sub-issues** for a large
  item (step 6, item 4); step 8 review; step 9 verify; the step 10 ticket references. "skip" on
  one of these stops the run at that point: log
  `step <n> | skip refused, run stopped (user) | head <sha> |`, `task_cancel` this thread's tasks running that stage (the tasks the Run log attributes to it, and any task this thread started that the Run log does not list yet; confirmed terminal per **Helper wait**, stages/implement.md), handle the rest per **Another owner's task** (operations/ownership.md), naming each live task by its link, and deregister and release (step 0). The
  run does not continue; Resume restarts at that stage. Optional offers and individual gap
  questions stay skippable.
- External writes (ticket comments, edits, issue creation, PR state) each need a live yes from
  the user, with a Skip option. This overrides poteto-mode's "just do it" for ticket updates.
  After each ticket write, apply **Own ticket writes** (step 5). There are four exceptions.
  **Sub-issues** for a large item (step 6, item 4), including the GitHub parent issue of a Jira
  item, need one yes on the list, with no Skip. Creating the draft PR (step 7) needs no extra
  yes. Fixing the PR's draft state, ticket references or doc copy (step 10) needs no extra yes.
  Post-merge cleanup (step 12) runs without asking.
- Use `AskUserQuestion` for every question: one question per message, 2-3 concrete options,
  the recommendation first and labelled, plus Skip. If the harness has no question tool, ask
  one question in prose. A coordinator's child sends each question to its coordinator
  instead (step 0).
- **After Approval** (step 6, item 6), only four kinds of question reach the user: a
  **deviation** batch (step 8, **Plan conformance**); a blocker the run cannot pass alone (a
  stop-and-ask this skill names, such as a **Worktree identity** (stages/implement.md)
  mismatch, a second PR, a Prohibited playbook, a Non-skippable stop, or a step a helper
  returned because it raises an approval prompt: name the gate and the exact command, and after
  a yes say the user must approve that prompt where it appears); external writes; and a
  **manual AC** confirmation (step 9). Only the owner answers a manual AC: a coordinator's
  child sends it as `OWNER QUESTION: manual AC-<n>`, and its coordinator relays it and never
  answers it from context. Steps 5
  and 11 each ask all of their offers as ONE multi-select question, one option per write, the
  exceptions to the 2-3 options rule; a selected option is that write's live yes. A question
  poteto-mode or a helper raises from step 7 on reaches the user only when it is one of these
  kinds. Otherwise this thread answers it from `plan.md`, `amendments.md` and `requirements.md`
  and logs the answer. A write a helper proposes outside the target repo (a ticket, an issue,
  another repo) still needs its own live yes.

## Run log

Append one line to `run-state.md`'s `## Run log` on every stage transition, skip, invalidation,
stop and pause: `<date time> | <kind> | <event> | head <sha or -> | <note>`. `<kind>` is one of
`step <n>`, `resume`, `freshness`, `pause`, `cancel`, `dispatch`, `owner`; the head field is
always present. Before step 7 the head is the primary clone's `origin/<default>`; from step 7
it is the run branch's tip (`git -C <worktree> rev-parse HEAD`).

**Pre-dispatch record.** Before every delegate this skill starts itself, wherever it starts
(any step, Resume, a Freshness rerun, Start over), and before each poteto-mode invocation
(step 7), append
`<date time> | dispatch | step <n> <delegate> <scope> | head <sha> | base <sha> worktree <path> task <id or in-thread>`.
When poteto-mode returns, append one line per entry of its dispatch ledger:
`<date time> | dispatch | step 7 poteto-mode helper <role> | head <sha> | task <id> worktree <path or -> branch <branch or ->`.
A delegate's own children come back in its return; record them the same way. These lines are
each helper's recorded identity (step 12, **Cancel**). Completion is a separate `step <n>`
line. Stop and report when a check still fails after 2 fix attempts, an AC is wrong or
untestable, work exceeds agreed scope, or access is missing.

## Resume (summary)

On "continue <docKey>", or when step 1 finds `<handoffs_dir>/<docKey>/requirements.md`: run
Invariant 1 and step 0 items 1-2, read [operations/resume.md](operations/resume.md) whole
(a run with no `run-state.md` is a **Legacy run doc** there). When
`run-state.md`'s Status is Cancelled, read
[operations/interruption.md](operations/interruption.md) (**Cancel**) whole before anything
else: a Cancelled run continues only through its explicit revive-or-start-over question. Then
take the lock (**Takeover**, [operations/ownership.md](operations/ownership.md)), finish step 0
(items 3-5), refetch, reconstruct and print the status block. The next eligible stage is step
12 when the PR is merged, otherwise the earliest invalidated or unrecorded stage, judged with
**covers**; after the step 6 handoff it is step 7 from **Checkout**. Ask ONE question first
(operations/resume.md, item 4): that suggestion, start over, or jump to a named step. Then read
the chosen stage's file whole and continue. Resume never marks a gate passed.

## Codex adaptation notes

- Skill syntax is `$t3-pstack:<name>` (`t3-pstack:poteto-help`).
- Codex discovers user skills in `~/.agents/skills/`; this skill is not visible there until
  linked into that directory.
- Use the question tool if the harness has one, otherwise one question in prose per message.

See [scenarios.md](scenarios.md) for the behaviour this procedure must produce.
