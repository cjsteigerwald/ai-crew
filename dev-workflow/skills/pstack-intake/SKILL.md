---
name: pstack-intake
description: >
  Resumable intake in a t3-pstack session for an existing ticket or any plain prompt: a
  standing coordinator queues each item and launches a worker that writes its requirements
  doc and plan under the crew-config handoffs directory, gets one owner approval, then
  implements through one t3-pstack poteto-mode run in a single worktree that opens one draft
  PR. Checks reviews by tier, verifies each AC and cleans up branches and worktrees after
  merge. Use for "intake PROJ-571", "pick up owner/repo#N", "start work on #12", "continue
  PROJ-571", a pasted Jira or GitHub issue URL, "is this ticket ready", or any plain prompt
  in T3 Code sessions started from the coordinator home. Needs the t3-pstack plugin. In T3,
  prefer this over dev-workflow:intaking-work-items.
---

# pstack intake

Router. Read the role's file whole before acting in that role.

Built for T3 Claude threads: pstack's delegating skills need T3's `delegate_task` and do not run
in plain `claude` (`t3-pstack:poteto-help`).

## Roles

- **Coordinator**: the one standing thread. It holds the lock on `<intake-root>`
  (`<handoffs_dir>/pstack-intake/`), talks to the owner, queues one item per owner prompt,
  launches workers, relays, merges and cleans up. It reads no repo content.
  [operations/coordinator.md](operations/coordinator.md).
- **Worker**: a `t3_thread_launch` thread per item (the integration worker) or per piece. It
  plans, implements through poteto-mode and reports to the coordinator through its outbox; it
  never asks the owner. [operations/worker.md](operations/worker.md), then
  [stages/deliver.md](stages/deliver.md).
- **Entrant**: any thread this skill is invoked in, until its entry decision says what it is.

## Entry

Whatever the input (a plain prompt, a ticket reference or URL, "continue <docKey>", "is this
ticket ready"):

1. A prompt with a `predecessor-thread:` line is a successor: it runs the successor bootstrap
   (coordinator S1-S5, worker WS1-WS3) and never forwards.
2. A thread launched with a worker brief is a worker.
3. Otherwise the entrant runs the `:` marker with description `solo: D4`, writes its entry files
   and runs `intake-entry.sh`, which prints `COORDINATOR`, `RESUME <step>`, `FORWARD <id>`,
   `STALE <thread> <gen>` or `CLAIM` (coordinator.md **Entry**). A forward makes no item file,
   worktree or launch.

**Requires:** the t3-pstack plugin (`poteto-mode`, `interrogate`, `thermos`, `architect`,
`figure-it-out`, `fix-ci`); for a large item, a `gh` whose `gh issue create --help` lists
`--parent` and `--blocked-by` (sub-issues, operations/worker.md items 6 and 10).

## Invariants

1. **Pin.** The coordinator pins when it claims and stays pinned, through close-out. A successor
   pins itself only after it deletes its predecessor (the lineage gate allows nothing else
   first). A worker pins first (item 1, [operations/worker.md](operations/worker.md)); only a
   worker unpins, at its own terminal stop. An entrant that forwards does not pin.
2. **Hold.** The coordinator holds `<intake-root>` and runs `hold` before each mutation
   (coordinator.md **Hold fence**). One worker owns a run at a time, through `<handoffs_dir>/<docKey>/owner.lock/`
   (`<lock>`). Before every write to the run state, poteto-mode invocation, delegate dispatch,
   PR or ticket write, and git write, the lock script's `hold` must pass for this thread and
   the generation it claimed; otherwise write and dispatch nothing, name the owner and stop
   (**Hold**, [operations/ownership.md](operations/ownership.md)).
3. **Controls** (below) govern every question, skip, Non-skippable stage and external write.
4. **covers** is the one predicate for whether a review, verify or conformance row covers
   HEAD; it lives in **Freshness rules** ([stages/deliver.md](stages/deliver.md)).
5. **Paths**, pstack skills as bounded steps and **Prohibited playbooks**: **Ownership** below.
   **Review tiers** live in [stages/deliver.md](stages/deliver.md); worker.md item 6 applies them
   to the plan.

## Stages

A worker's lifecycle is the numbered items of [operations/worker.md](operations/worker.md); its
delivery (item 13) is [stages/deliver.md](stages/deliver.md). Read a file whole before acting in
it; an operation file is read whole when its trigger comes up. The files sit beside this one:
`<pstack-intake path>` with `SKILL.md` replaced by `stages/<file>` or `operations/<file>`. A
"step N" in an older run's Run log maps to worker.md items 1-12 (steps 0-7) and deliver.md (steps
8-12). A bold section name with no path is in the same file, in this file, or in the operation
file the table lists for it.

| Operation file | Covers | When |
|---|---|---|
| [operations/worker.md](operations/worker.md) | brief, rules, item worker, pieces, non-code items, ticket writes, **Wake rule**, **Helper wait**, worker handoff | every worker, always |
| [operations/coordinator.md](operations/coordinator.md) | entry, each pass, new prompt, launch, relay, merge, worker moved, coordinator handoff, `coordinate-threads` precedence | the coordinator and every entrant, always |
| [operations/ownership.md](operations/ownership.md) | **Owner lock** (Claim, Hold, Release, Stale lock), **Takeover** | step 1 claims; Hold before every write; Resume, Cancel, Start over and the handoff claim or release |
| [operations/handoff.md](operations/handoff.md) | step 6, item 7: `handoff.md`, resume memory, this thread or a fresh thread, Continue here | after Approval, before step 7 |
| [operations/resume.md](operations/resume.md) | **Resume**: refetch, reconstruct, status block | "continue <docKey>", or step 1 finds `requirements.md` |
| [operations/interruption.md](operations/interruption.md) | **Pausing**, **Cancel**, **Start over** | the user pauses, cancels or starts over; a Resume whose `run-state.md` has Status Cancelled, before anything else |

## Ownership

Once this skill is entered, first entry or resume, it is the outer workflow. Every pstack
skill and playbook runs as a bounded step that returns control here.

- The session-start nudge to enter `t3-pstack:poteto-mode` is satisfied by the worker's two
  calls (worker.md items 6 and 12; call 2 takes the **Implementation prompt**). Do not enter poteto-mode earlier.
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
  `figure-it-out`, `interrogate`, deliver.md's reviewers, `fix-ci`). Call 2 gets the
  **Implementation prompt** (worker.md) instead.
- `t3-pstack:architect` runs only with its checkpoint: design sketch, then stop before code.
- `t3-pstack:figure-it-out` never runs in steps 1-5. In step 6 it designs the phase list only;
  execution happens in step 7.
- **Prohibited playbooks:** `shipping`, `autopilot-full`, `autopilot-stack`,
  `autonomous-run`, `worktree-cleanup`, and `orchestrate` if a later t3-pstack adds it. They
  never run in this skill; the Implementation prompt carries the list.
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
- **Review.** **Review tiers** (stages/deliver.md) is the policy. Do not load `dev-workflow:review-policy`.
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
Wake rule: <paste the rule paragraph of the **Wake rule** section of operations/worker.md verbatim>
Return to the caller at the stop point with:
what changed, commits (SHAs), evidence, open questions, the task id and any worktree or
branch of every child you started, and the Chain artifacts rows, Verification rows and Run
log lines you produced.
```

## Wake rule

The one wake rule is **Wake rule** in [operations/worker.md](operations/worker.md).

## Controls

- Announce once at start: the user can say "skip <step or question>" or "cancel" anytime.
- Skipping a gap question or row is a recorded deferral ("deferred (user) <date>"); it never
  makes a row Present. Skipping a whole step: warn in one line what it loses, log it in the
  Run log, continue. Skipped steps are named in the PR body.
- **Non-skippable stages.** "skip" cannot bypass: the step 3 gate; **Sub-issues** for a large
  item (worker.md item 6); deliver.md's **Conformance** and **Review**, **Verify** and ticket
  references. "skip" on
  one of these stops the run at that point: log
  `step <n> | skip refused, run stopped (user) | head <sha> |`, `task_cancel` this thread's tasks running that stage (the tasks the Run log attributes to it, and any task this thread started that the Run log does not list yet; confirmed terminal per **Helper wait**, operations/worker.md), handle the rest per **Another owner's task** (operations/ownership.md), naming each live task by its link, and deregister and release (step 0). The
  run does not continue; Resume restarts at that stage. Optional offers and individual gap
  questions stay skippable.
- External writes: each has one named gate, run by the worker; no per-write yes.
- **Owner-only asks.** Only these reach the owner: packet approval; a product batch; a real
  permission barrier (tofu apply, a prod command, a prod check); identity stops (worktree
  identity, more than one PR, wrong head or base, stale lock); a manual AC only the owner can
  judge; the follow-up list; the typed `merge`. The coordinator answers every other question
  from context and verifies doc or content manual AC itself.
- Only the coordinator asks the owner, one question per message (`AskUserQuestion`: 2-3
  concrete options, the recommendation first and labelled, plus Skip; prose when the harness
  has no question tool). A worker posts an `OWNER QUESTION:` to its outbox and sends it instead.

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
**covers**; after the step 6 handoff it is step 7 from **Checkout**. Read that stage's file
whole and continue. Resume never marks a gate passed.

## Codex adaptation notes

- Skill syntax is `$t3-pstack:<name>` (`t3-pstack:poteto-help`).
- Codex discovers user skills in `~/.agents/skills/`; this skill is not visible there until
  linked into that directory.
- Use the question tool if the harness has one, otherwise one question in prose per message.

See [scenarios.md](scenarios.md) for the behaviour this procedure must produce.
