# pstack intake: worker

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting
as a worker. A worker runs one item (the item worker, which becomes the integration worker when
the packet has pieces) or one piece (a piece worker). It reads this file, `stages/deliver.md`
and the operation files named where their trigger comes up.

**Paths.** `<item-dir>` is the item's directory under `<coord-dir>`; a piece worker's `<dir>` is
`<item-dir>/pieces/<piece>`, an item worker's `<dir>` is `<item-dir>`. `<item-slug>` is the
item dir's name (the docKey for `docs/specs/` copies). Scripts are `<pstack-intake path>` with
`skills/pstack-intake/SKILL.md` replaced by `scripts/<name>`. `<g>` is this thread's lock
generation. Every free text (questions, results, log notes, titles) reaches a script only as a
`<text-file>` written with the Write tool under `<dir>/text/`; no protocol command carries a
title, a heredoc, a pipe into a script or printed text.

## Brief

The coordinator fills this block and launches the worker with `t3_thread_launch` in the
coordinator home's T3 project, a worktree `workspaceStrategy` with `startFromOrigin: true` and
the model from the sheet's `judgment and prose` line; a worker is never a `delegate_task`. Title:
the item title with a trailing ` (N)` or `(continued)` stripped; a piece worker's title is
`<item title> <piece>` (`intake-config.sh slug --title-file <file> --piece <piece>`). The owner's
text stays in its file: `<path>` in `Owner prompt:` is `<item-dir>/prompt.md`, never inlined.

```text
Role: pstack-intake worker. Read the router <pstack-intake path> and operations/worker.md beside it, whole, before anything else.
Item: <item title>
Item dir: <item-dir>
Owner prompt: <path>
Coordinator lineage: <coord-slug>
Coordinator threadId: <id>
Intake root: <intake-root>
Repo: <owner>/<repo>, primary clone <path>   (none for a non-code item)
Mail: post to your outbox first, then send Current the M-id; never ask the owner. Before each send read Current with intake-mail.sh current <intake-root>
```

Optional lines, one each: `Piece: <piece>, snapshot <item-dir>/approvals/<k>/, sha256 <sha256>,
base <sha40>` (piece workers); `Adopted run: <path>` (an adopted old-layout run, never a
"continue" line); `Recover item: <item-dir>` (a replacement worker, operations/resume.md). No
first-launch brief or title holds a handoff phrase: no title ending ` (N)` or `(continued)`, no
"continuation of", no `continue` followed by a hyphenated name, no "handed off", and no line
starting `Resume:` or `predecessor-thread:`. Only a worker successor's launch (W5) carries
`predecessor-thread:`.

## Rules

- **Marker.** Before the first item-file write in a turn, run the `:` marker with description
  `solo: D1`.
- **Hold.** Before every write to `<dir>`, poteto-mode invocation, delegate dispatch, git write,
  push, PR or ticket write: `intake-lock.sh hold <dir> <threadId> <g>`. Any exit but 0: write and
  dispatch nothing, name the owner the script printed and stop. The mail and log scripts hold on
  their own.
- **Mail out.** A worker never calls AskUserQuestion and never talks to the owner. To ask or
  report, write the text file (its first line may start with the kind, `OWNER QUESTION:`,
  `DONE:` or `MOVED:`), post it with `intake-mail.sh post <dir> <threadId> <g> OWNER QUESTION <text-file>`
  (or `DONE`, `MOVED`), which prints the M-id; read `Current` with
  `intake-mail.sh current <intake-root>`; `t3_thread_send` that thread (mode `queue`) naming the
  M-id. A failed send: read `Current` again and retry once; a second failure is left to the
  coordinator's `unacked` drain. After an `OWNER QUESTION:` end the turn. One `OWNER QUESTION:`
  holds at most four product or preference questions; technical facts are settled from code
  and docs and recorded `assumed (agent) <evidence>`.
- **Mail in.** At the start of every pass, and on every wake, drain `intake-mail.sh inbox <dir>`:
  `new R-<n> re: <M-id> <kind>` read the reply in `<dir>/inbox.md`, record
  `intake-mail.sh consume <dir> <threadId> <g> <R-id>` (outbox line `consumed R-<n>`) before
  acting, act, then record `intake-mail.sh effect <dir> <threadId> <g> <R-id> <text-file>`
  (first line: what landed). `redo R-<n>`: consumed with no effect line; check whether the action
  landed before acting again, then write the effect. `done R-<n>`, or a consumed ID sent again:
  ignore it.
- **Reply kinds.** `APPROVED` (first line `<packet sha12> <plan sha12|->`): **Approval**.
  `LANDED`: the PR merged; post-merge writes and cleanup (stages/deliver.md). `ANSWER`: an owner
  answer (record it in packet.md with the owner's words), a pause, cancel or start-over
  instruction (operations/interruption.md), a relayed `DONE: piece` with that piece's
  follow-ups (**Pieces**), `INTEGRATED <piece>` (a piece worker), a Stale-lock answer
  (**Worker handoff**), or the follow-up choice (**Follow-ups**).
- **Budget.** Each pass first runs `intake-budget.py` and branches on its exit code: 0 UNDER, go
  on; 1 TRIGGER, finish the current step, start nothing new, hand off (**Worker handoff**); 2
  UNAVAILABLE, tell the coordinator once with a plain `t3_thread_send` line and go on, never hand
  off on it (the context-budget-gate warning is then the signal); 3 CEILING, the ceiling column.
- **Evidence.** A plan result is recorded only by ticking its box (`- [ ]` to `- [x]`); the
  evidence goes to run-state.md `## Verification` (the `Evidence` column) or a file under
  `<item-dir>/evidence/`, never into a Unit, Live or Perf line.
- **Scope.** The approved packet is the scope. Out-of-plan work is not done: it becomes a drafted
  follow-up, a `## Follow-ups` line in run-state.md plus `<item-dir>/followups/F-<n>.md`. An
  amendment only when an approved AC cannot pass without it, naming that AC
  (`A-<n>: U<n> +<path>: AC-<m> needs it: <why>`), never adding or widening one.
- **Run log.** `intake-log.sh <dir> <threadId> <g> dispatch <head|-> <text-file>` before every
  poteto-mode invocation and delegate (**Pre-dispatch record**, SKILL.md); other kinds the same
  way (`owner` for claims, `step-7` for implementation lines).

## Item worker

1. **Start.** Pin (`t3_thread_organize`, action `pin`, no `threadId`). Claim:
   `intake-lock.sh claim <dir> <threadId>` gives `<g>`; exit 3: **Stale lock**
   (operations/ownership.md), whose one question goes out as an `OWNER QUESTION:`. Log the claim
   (`owner`). The first message restates the goal and the smallest change, then proceeds.
2. **Input.** Read the owner prompt file. A named ticket is fetched as input:
   GitHub `gh issue view <N> -R <owner>/<repo> --json number,title,body,labels,state,url` and
   `--comments`; Jira through the Atlassian MCP `getJiraIssue`, else ask for pasted text (an
   `OWNER QUESTION:`). A linked dependency's AC never becomes this item's AC; ticket writes go
   only to the item's own ticket and confirmed equivalents. An owner-supplied plan, steps or
   prompt file is the starting plan: every change to the owner's text is listed in packet.md
   `Changes to your plan`, unchanged lines byte-identical.
3. **Config.** `intake-config.sh resolve` prints run-state.md's `## Config` block; add the rows
   `| repo | <owner>/<repo> |` and `| primary clone | <path> |`. A code item on a read-only repo
   stops (terminal stop). Code items: `git ls-remote <remote-url> HEAD` (report only the
   account's username; never print `git credential` output); `git -C <primary> fetch origin`;
   read the repo's `CLAUDE.md` / `AGENTS.md` and the coordinator home's
   `docs/repo-overlays/<repo>.md` and `wiki/repos/<org>-<repo>.md` when present; quote the rules
   and the lint/test/build commands in run-state.md `## Repo procedure` (the repo procedure wins
   any conflict; an unmet repo gate is a blocker).
4. **Playbook.** Match the prompt to a playbook by poteto-mode's own playbook router (its
   SKILL.md): never Multi-phase plan, never a **Prohibited playbook** (SKILL.md). Record it in run-state.md
   `Implementation playbook: <name>`.
5. **AC first.** Write packet.md's restatement and testable AC (template.md) from the prompt and
   the code, before any design.
6. **Call 1.** Invoke `t3-pstack:poteto-mode` naming the **Multi-phase plan** playbook
   (`playbooks/multi-phase-plan.md` under
   `<plugin root>/skills/poteto-mode/`), with packet.md and `<item-dir>` as its only write scope.
   It stops after the plan (plan.md in the R7 form, template.md) or at its step 1 ("skip the
   plan"), in which case the worker writes the short packet itself (`## Files`, no plan.md).
   Run `intake-coverage.sh <file> <file>` on packet.md and plan.md (packet.md twice when short)
   until it exits 0. Pick the tier per **Review tiers** (stages/deliver.md). Full tier: the plan
   pass, `t3-pstack:interrogate` on plan.md, at most two rounds, each finding dispositioned in
   plan.md (`round <n>/2`); round-2 leftovers go in the packet. Sub-issues only for a multi-PR
   or multi-session item, listed in the packet's `## Sub-issues`.
7. **Product batch.** Product or preference calls no run can settle go in one
   `OWNER QUESTION:` (at most four); a deferred row keeps the owner's words and never counts as
   settled.
8. **Packet.** Post `OWNER QUESTION:` with first line `approve packet <item-slug>` and the
   packet.md and plan.md paths; end the turn.
9. **Approval.** On the `APPROVED` reply: consume it, then
   `intake-gate.sh <item-dir> - approve <packet-sha12> <plan-sha12|-> <R-id>` with the reply's
   two values. It writes the snapshot `approvals/<k>/` and prints
   `APPROVED <k> <sha256> base <sha40> <branch>`; a refusal for a changed packet or plan posts a
   new packet question. Write the effect, then post `DONE: approved <k> <sha256> base <sha40>`
   (the piece launch trigger). Later packet or plan edits: `intake-gate.sh <item-dir> - ac-delta`
   (exit 1 `REAPPROVE`: a new packet question; exit 4 `DEVIATION <field>`: revert it and draft a
   follow-up, never silent).
10. **Issues.** Create the sub-issues and planned issues the snapshot lists, and only those,
    after `approve`; each with read-back (**Ticket writes**).
11. **Checkout.** Code items: `git -C <primary> worktree add <path> -b <item-slug>/main <sha40>`
    from the snapshot base. `<path>` follows the coordinator home's worktree rules, else
    `<primary>/../<repo>-<item-slug>`. A branch that already exists locally or on origin stops
    the run (an identity stop, `OWNER QUESTION:`) unless run-state.md records it and **Worktree
    identity** passes. Log the worktree, branch and base.
12. **Call 2.** Apply **Delivery choice**, fill the **Implementation prompt**, log the dispatch,
    invoke `t3-pstack:poteto-mode` naming the `Implementation playbook:` with `<worktree>` as
    the work dir. When it returns, record its ledger, the `poteto-mode run` row, each
    `FOLLOWUP:` line as a drafted follow-up, and confirm every ledger task terminal (`task_status`,
    no `hasPendingChildRuns`; cancel it first as **Helper wait** says when it is a stall). A
    returned deviation is resolved before anything else runs (stages/deliver.md). A routing pick
    of a Prohibited playbook: re-invoke once naming the recorded playbook; a second pick is a
    terminal stop.
13. **Deliver.** stages/deliver.md: conformance and tier review at the PR head, verify each AC,
    `intake-gate.sh <item-dir> <worktree> ready --exec`, `DONE: ready`, follow-ups, `LANDED`,
    cleanup. Then unpin (`t3_thread_organize`, action `unpin`) and post `DONE: cleaned`.

**Stop boundary.** Until the `APPROVED` reply's `consumed R-<n>` line: no Edit or Write outside
`<item-dir>`, no code-writing delegation, no branch, no commit, no `git push`, no
`gh pr create --draft`. Exempt: the Full-tier interrogate seats (they write no code) and a
prototype call 1 runs to settle a question, whose scratch dir is `<item-dir>/prototypes/` and
whose helper brief confines its writes there. After the consume, pushes to the item's own
branches and `gh pr create --draft` need no other gate; never a force-push; the PR stays draft
until `ready --exec`.

**Worktree identity.** Before any reuse of a recorded worktree (a fix round, a resume, start
over), check all four; on any mismatch stop (an identity `OWNER QUESTION:`), never repair it:
- `git -C <primary> worktree list --porcelain` has a `worktree` line whose path, after
  realpath, equals the recorded path after realpath.
- `git -C <path> rev-parse --path-format=absolute --git-common-dir` equals
  `git -C <primary> rev-parse --path-format=absolute --git-common-dir` (both after realpath).
- `git -C <path> remote get-url origin` names `<owner>/<repo>`.
- `git -C <path> branch --show-current` equals the recorded branch exactly.

**Delivery choice.** Before EVERY call-2 invocation, look up the PR:
`gh pr list -R <owner>/<repo> --head <item-slug>/main --state open --json number,url`. Exactly
one: **Delivery (fix round)** with its number (record it when run-state.md has none). None:
**Delivery (first run)**. More than one: an identity stop; run nothing.

**Implementation prompt.** Fill every field with absolute paths; paste it as call 2's argument.
A fix round, replan or rerun re-invokes with the same prompt and consolidated scope (the
findings, the same worktree and branch, new commits only).

```text
Playbook: <Implementation playbook>. Implement the approved units below; do not re-plan.
Goal: <restatement from packet.md>
Approved snapshot (read-only): <item-dir>/approvals/<k>/
Amendments (read-only): <item-dir>/amendments.md, or none
Active AC:
- AC-<n>: <text>   (one line per active AC)
Units: U<n>: AC <ids>   (one line per unit; a short item has the one unit S1, packet.md's Files)
Verification: each unit's Unit, Live and Perf lines are the bar. Tests alone are not sufficient; the live check must pass. Return evidence; never edit packet.md or plan.md.
Commits: every commit names ONE unit with the git trailer Slice: U<n> (Slice: S1 for a short item), or Slice: docs for the docs/specs copies. Git reads trailers from the message's last paragraph only, so the Slice: line goes in that final block with any Co-Authored-By: line, and nothing follows it.
Repo rules: <quoted from run-state.md's Repo procedure>
Checkout: worktree <worktree>, branch <item-slug>/main, base <sha40>. All work lands on that branch. This thread's T3 checkout is not the target repo: treat <worktree> as a checkout other than the one t3_worktree_status names (poteto-mode Subagents).
Delivery (first run): exactly ONE PR from <item-slug>/main to <default>, created as a DRAFT with gh pr create --draft. This overrides poteto-mode's worker rule "Open every PR ready for review, never as a draft", opening-a-pr's ready default and "A PR opens only from a T3 thread's branch": the PR opens from <item-slug>/main in <worktree>. Never use pull_request_create. Run git -C <worktree> push -u origin <item-slug>/main, then gh pr create -R <owner>/<repo> --draft --base <default> --head <item-slug>/main --title <title> --body-file <file outside <worktree> and <handoffs_dir>>, and read it back with gh pr view <item-slug>/main -R <owner>/<repo> --json url,isDraft,headRefName,baseRefName (isDraft true, head and base as above, or stop and report). Every gh command carries -R <owner>/<repo>.
Title: the repo's conventions; a Jira key after any conventional-commit prefix; for a GitHub issue or no ticket, the item title after the prefix. Body: opening-a-pr's headings, Refs lines for the item's tickets, every active AC not verified with its result. Commit the docs/specs copies stages/deliver.md names; no other file from <handoffs_dir>/.
Review: run no diff reviewer; the worker runs the tier reviewers at the PR head after you return.
CI: get checks green with bounded fixes (2 attempts per failure). No babysit drive mode.
Limits: never merge or mark the PR ready; never force-push; never run shipping, autopilot-full, autopilot-stack, autonomous-run, worktree-cleanup or orchestrate: if routing picks one, stop and return; never comment on, edit, transition or close a ticket or issue; never write anything under <handoffs_dir>/; if scope or an AC must change, stop and return. Before each commit, each push and each PR write, run intake-lock.sh hold <dir> <threadId> <g>
and on any exit but 0 stop and return. Stay inside each unit's Files and Tests paths and the paths Amendments allows for it. Work outside them, or behaviour the plan does not name, is not done: return it as one line FOLLOWUP: <path or behaviour>; <unit>; <why it seems needed>, and go on with the approved work; when an approved AC cannot pass without it, stop and return it as a deviation (path or behaviour, unit, AC, why). Restoring a path to its base content because a fix round asks for that revert is not a deviation. This overrides poteto-mode's "make any choice you can undo". Before any step known to raise an approval prompt (a hook or permission rule that answers ask, such as a terraform/tofu apply or destroy), do not run it: stop and return the gate and the exact command, since a prompt in a helper stalls unseen.
Wake rules: <paste the rule paragraph of the **Wake rule** section of operations/worker.md verbatim>
Put these limits and the wake rules in every helper brief.
Return: PR URL; head SHA; commits; the playbook chosen; per AC, evidence (command plus one output line); per planned check, its result (command plus one output line, or "not run" / "replaced by <check>: <why>"); the dispatch ledger with every helper's role, task id, and any worktree or branch it made; every FOLLOWUP: line; each deviation stopped; open questions.
```

**Delivery (fix round).** Replaces `Delivery (first run)` whenever **Delivery choice** finds the
PR; the Title and Body lines stay.

```text
Delivery (fix round): the PR already exists: #<n>, head <item-slug>/main, base <default>. Do not run gh pr create and do not open any other PR. Commit the new work on <item-slug>/main in <worktree>, push it fast-forward with git -C <worktree> push origin <item-slug>/main, then read back gh pr view <n> -R <owner>/<repo> --json url,isDraft,headRefName,baseRefName,headRefOid (isDraft true, head and base as above, headRefOid equal to git -C <worktree> rev-parse HEAD, or stop and report). Never use pull_request_create.
```

## Pieces

With two or more pieces in the approved `## Pieces`, the item worker is the integration worker
after its `DONE: approved`: it works in ONE code worktree on `<item-slug>/main`, cut from the
snapshot base (item 11), and implements no piece. The coordinator launches one piece worker per
piece. On each `ANSWER` reply relaying `DONE: piece <p> @<sha>`, the integration worker first
copies that piece's follow-ups into its own run-state.md `## Follow-ups`, then merges
`origin/<item-slug>/<p>` into `<item-slug>/main` (no force), pushes, records the effect and posts
`DONE: integrated <p> @<sha40>`; the coordinator relays it to the piece worker as
`INTEGRATED <p>`. Fixes after integration are the integration worker's, in its worktree. With
every piece integrated it runs call 2 for integration work only, if any, and **Deliver**.

A piece worker: pin; claim `intake-lock.sh claim <dir> <threadId>`; before its first write,
check `shasum -a 256 <file>` of the snapshot's packet copy against the brief's sha256 and log
the check (a mismatch is a terminal stop); `git -C <primary> worktree add <path> -b <item-slug>/<p> <sha40>`
from the brief's base; call 2 for its units only (Delivery: push `<item-slug>/<p>`, no PR); never
edits packet.md or plan.md; posts `DONE: piece <p> @<sha40>` with its follow-ups in the body;
on `INTEGRATED <p>` removes its worktree (`git worktree remove`, never `--force`) and branch
once its tip is an ancestor of `origin/<item-slug>/main` (`git update-ref -d <b> <tip>`); unpins;
posts `DONE: cleaned`. A piece hands off like an item worker, with its piece lock.

## Non-code items

A non-code prompt runs its matching playbook: no packet, PR, branch, commit or code worktree.
A read-only repo is read only. The result goes to `<item-dir>/result.md`, then
`DONE: <one line>` naming it. A ticket comment it writes runs with read-back and no gate. When
the work turns into a code change, it gets a packet (item 5 on).

## Ticket writes

Each outside write has one gate (stages/deliver.md for PR-tied ones). Write the posted text to a
file first; after the write, save the read-back to a file and run
`intake-readback.sh comment <written-file> <readback-file>` (`edit` or `state` for those writes).
Exit 1: log `write not confirmed` and tell the coordinator in the next `DONE:`.

## Prod check

A prod check runs as a `delegate_task` in the AVD linked environment (`environmentId` from
`t3_environment_links`), per `docs/avd-prod-checks.md` in the coordinator home, only after the
owner's prod-command permission (an `OWNER QUESTION:`). Its result returns to this thread; no
lock or outbox on the AVD; never run it on the Mac.

## Follow-ups

Each drafted follow-up is a `## Follow-ups` line and `followups/F-<n>.md` (title, body, why). At
close-out the coordinator asks the owner; on the consumed `ANSWER` the worker creates each chosen
one idempotently: write `created: pending` in its F-file, run `gh issue create`, record the URL,
then the effect.

## Terminal stops

At every terminal stop: write the stop's last Run log line, unpin, post `DONE: terminal stop:
<reason>` with `Plan conformance: n/a (terminal stop)` and the PR URL and state when there is
one, then release the lock when held (`intake-lock.sh release <dir> <threadId> <g>`), last: the
post needs the lock. This form means nothing was delivered. A held stop (a live task, an open
identity question) keeps the lock and pin and posts an `OWNER QUESTION:` instead.

## Wake rule

This thread follows the rule below, and every delegate and helper brief carries it verbatim
(**Delegate contract**, SKILL.md; the **Implementation prompt**).

Before ending a turn, list your own pending background tasks.
A subagent that T3 lists with runCount 0 and a blank prompt (in the recorded cases a background
observer, which may have run in Claude Code and may show `running`) is cancelled or settled and
removed, so the turn ends with no live child work and the completion reaches the parent.
`waiting` is not healthy: read each `pendingBackgroundTasks` child's latest run status (the
child thread's own list via `t3_thread_read`, or this thread's `delegate_task` tasks via
`task_status`). A child whose latest run is `completed` and whose only pending work is subagents
T3 lists with runCount 0 and a blank prompt, whatever their status, is a stall: read its result
(`task_status` summary or `t3_thread_read`), `task_cancel` the child (a finished task keeps its
result), confirm with `task_status` that it is terminal, then continue and tell the owner or
coordinator. A completed child with a descendant that has a run in progress (subagents T3 lists
with runCount 0 and a blank prompt do not count, whatever their status) is not a stall; check it
again after 15 minutes. `task_status` alone cannot show the stall: its aggregate status stays
`running` and `hasPendingChildRuns` covers later runs in the child's own thread, not
descendants, so before cancelling `t3_thread_read` the child thread and each pending child under
it and confirm no descendant run is in progress (subagents T3 lists with runCount 0 and a blank
prompt do not count); an inspection you could not complete is unknown, not a stall, so check it
again later. A descendant waiting on an approval or question (`pendingRequestCount` above 0) is
not a stall: surface it to the owner or coordinator instead of cancelling.

**Helper wait.** The stall test above is the one every rule that meets a not-terminal task or
`hasPendingChildRuns` applies (operations/ownership.md, operations/resume.md,
operations/interruption.md, stages/deliver.md).

## Worker handoff

The worker holds `<dir>` at gen g; its successor title is `<worker title> (N+1)`.

- **W1** (hold): finish the current step; every task it started terminal.
- **W2** (hold): write `<dir>/handoff.md` (operations/handoff.md); run-state.md
  `State: handing-off`, `Successor-title: <title>`, `Lock: released`.
- **W3** (hold): post `MOVED: pending <successor title> gen <g>`, the last write under the lock.
- **W4**: `intake-lock.sh release <dir> <threadId> <g>`.
- **W5**: post the visible line `handoff launching: <successor title>`, then `t3_thread_launch`
  the successor, titled from W2, in the coordinator home's T3 project, its prompt holding the
  line `predecessor-thread: <threadId>`, the handoff.md path and the delete-tool path
  (`intake-config.sh delete-tool`). On failure: list by exact title (`t3_thread_list`) and check
  identity (its first message holds `predecessor-thread:` naming this thread, `t3_thread_read`);
  a found successor counts as launched; a same-title thread without the line is neither counted
  nor deleted. Retry once, list again. A second failure with none found: claim again (gen g+1),
  run-state.md `State: active`, post `MOVED: aborted gen <g>`, report the error, and retry at a
  later pass, after settling and deleting any thread that passes the identity check (an orphan).
- **WS1** (successor, lineage gate): `t3_thread_wait` the predecessor to idle; `t3_thread_read`
  it; when the newer of its `handoff launching:` and `MOVED: aborted` lines is the abort, delete
  nothing and end the turn. Settle it, run the delete tool on it (refused as running: wait,
  re-read, retry), confirm `thread_not_found`; pin itself; read handoff.md.
- **WS2**: `intake-lock.sh claim <dir> <threadId>` gives gen g+1. Exit 3: (a) the owner is the
  predecessor at gen g and the newest `MOVED: pending` ends `gen <g> left-held`: send the
  coordinator the Stale question's M-id the predecessor wrote at W3 (`t3_thread_send`; it holds
  no lock to post with); on a yes, written as an inbox reply `re: <M-id>`, run
  `intake-lock.sh move-stale <dir> <id> <g>`, claim, then consume the reply; (b) the owner is
  live and not the predecessor: report it to the coordinator and end; (c) the owner is gone and
  not the predecessor: send the Stale question with no M-id (the coordinator records it as
  `Q-<n>`).
- **WS3** (hold g+1): post `MOVED: now <threadId> gen <g+1>`, send it, drain the inbox, continue
  at the step handoff.md names.

**Ceiling column.** The ceiling starts at the first of a context-budget-gate warning holding
"ceiling is reached", a call denied with "BLOCKED by context-budget-gate", or
`intake-budget.py` exit 3; from then on no Bash. W1-W3 by Read (hold is a Read of
`<dir>/owner.lock/owner`) and Edit: handoff.md, run-state.md with `Lock: left-held gen <g>`, and
two outbox entries in the script's format with the next M-ids: `MOVED: pending <successor title> gen <g> left-held`
(that token order), then the Stale-lock `OWNER QUESTION:` naming this thread, gen g and
"planned ceiling handoff; predecessor deleted at WS1". Then `t3_thread_send` the MOVED entry;
W4 is skipped; W5 with `t3_thread_launch` and `t3_thread_list` only. A second failure: Edit
run-state.md `State: active` and the outbox entry `MOVED: aborted gen <g>` in the script's format
with the next M-id, then send it (the lock is still held). The successor
takes WS2 (a).

**Crashes.** Before W3, the lock is held by a gone or stopped thread: the coordinator nudges,
then a replacement meets Stale lock. After W4 with no successor, the replacement claims
directly.
