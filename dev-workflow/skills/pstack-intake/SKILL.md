---
name: pstack-intake
description: >
  Resumable intake for an existing ticket in a t3-pstack session: resolves and fetches it,
  gap-analyzes it, interviews the user one question at a time until every gap is closed or
  deferred, writes its requirements doc under the crew-config handoffs directory, then plans,
  implements through t3-pstack's poteto-mode playbooks under a bounded delegate contract, reviews by tier,
  verifies each AC and opens a draft PR that references its issues. Splits large items into
  GitHub sub-issues, runs each slice in its own T3 worker thread as a coordinator, and cleans
  up branches and worktrees after merge. Use for "intake PROJ-571", "pick up owner/repo#N",
  "start work on #12", "continue PROJ-571", a pasted Jira or GitHub issue URL, or "is this
  ticket ready" in T3 Code sessions started from the coordinator home. Needs the t3-pstack
  plugin. In T3, prefer this over dev-workflow:intaking-work-items.
---

# pstack intake

Turn an existing ticket into a settled, testable requirements doc before any design or code,
then drive it to a draft PR with t3-pstack's skills as bounded steps. Run the steps in order;
the gate in step 3 is hard.

Built for T3 Claude threads. In plain `claude` the skill is discoverable, but pstack's
delegating skills need T3's `delegate_task` and will not run there (`t3-pstack:poteto-help`).

**Requires:** the t3-pstack plugin (`poteto-mode`, `interrogate`, `thermos`, `architect`,
`figure-it-out`); the crew-gates plugin for the `coordinator-gate` hook (without it the skill
still runs, but nothing enforces the coordinator role); `gh` 2.10x+ for `--parent` /
`--blocked-by`.

## Ownership

Once this skill is entered, first entry or resume, it is the outer workflow. Every pstack
skill and playbook runs as a bounded step that returns control here.

- The session-start nudge to enter `t3-pstack:poteto-mode` is satisfied by step 7, where each
  slice thread invokes it with a routing prompt and its router picks the playbook (**Slice
  threads**). Do not enter poteto-mode earlier, and never in the coordinator.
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
- Paste the Delegate contract into every delegate invocation and every child brief; the
  integration thread gets the **Integration contract** instead (step 7).
- `t3-pstack:architect` runs only with its checkpoint: design sketch, then stop before code.
- `t3-pstack:figure-it-out` never runs in steps 1-5. In step 6 it designs the playbook only;
  execution happens in step 7 under this skill.
- The poteto-mode `orchestrate` playbook is never used. From step 7 this thread is a
  coordinator (`dev-workflow:coordinate-threads`), and the slices run in T3 worker threads.
- Start pstack-intake from the coordinator home (`<coordinator_home>`, step 0). If
  `dev-workflow:coordinate-threads` is not listed in the session, stop and say so.
- **Paths.** `<workspace_root>`, `<coordinator_home>`, `<handoffs_dir>`, `<t3_worktrees_dir>`,
  `<coordinate-threads path>` and `<pstack-intake path>` are the absolute values step 0
  resolves and step 1 records in the doc's Config section. Every later step, Resume and every
  brief uses them, never `${CLAUDE_PLUGIN_ROOT}`: workers may not have it.
- **Run state** lives in `<handoffs_dir>/<docKey>/` for the whole run: `requirements.md`
  (with its Config, Run log, Chain artifacts and Verification table), `snapshot.md`, `plan.md`
  and `handoff.md` (step 6, item 7). This thread is their only writer; the crew-gates
  `coordinator-gate` hook allows these writes. The directory is not a repo, so nothing there is
  committed. Step 10 copies the doc and plan into the PR.
- **No target checkout here.** Before step 7 this thread reads target code only from the
  primary clone (under `<workspace_root>`, step 1; fetched, on its default branch):
  `git -C <primary> show origin/<default>:<path>`, or plain reads. It makes no worktree, branch
  or commit in the target repo. Delegates in steps 1-6 get the same rule.
- **Review override.** Where `dev-workflow:coordinate-threads` and this skill differ, this
  skill wins. Replace its section 5 and the brief's `ledger:` and tier bullets with
  **Review tiers** here. Do not load `dev-workflow:review-policy`. No `fresh-verifier`, no
  `codex-adversary`.
- Every nested "Opening a PR" (the `feature`, `bug-fix`, `refactoring` playbooks end with
  one) is suppressed until step 10.

## Delegate contract

Fill and paste this block verbatim at the top of every delegate invocation and child brief.
Children get only their brief, never this context. Fill `<handoffs_dir>` with its absolute
value (**Paths**).

```text
Intake delegate contract (<docKey>, step <n>)
Requirements: <handoffs_dir>/<docKey>/requirements.md (read-only for you)
Permitted phase: <e.g. design sketch only | implement slice S2 | review diff base..head>
Inputs: <plan path, slice id, base SHA, worktree path or primary clone>
Active AC: <AC-1, AC-3>   (deliver or check only these)
You may write: <worktree path and files, or "nothing, report only">
Stop point: <e.g. "sketch reported, before any implementation" | "slice tests green, commit made">
Prohibited: open or edit a PR; mark anything ready; merge; push unless told; edit,
comment on, transition or close any ticket; change scope, AC or the requirements doc;
write anything under <handoffs_dir>/; run "Opening a PR" or the babysit playbook.
Propagate: every child brief you write carries this entire block unchanged; permissions
may only narrow, never widen; this block overrides any skill or playbook instruction it
conflicts with; if you cannot propagate it, do not spawn, stop and report.
Return to the caller at the stop point with:
what changed, commits (SHAs), evidence, open questions, and the Chain artifacts rows,
Verification rows and Run log lines you produced.
```

## Integration contract

Fill and paste this block verbatim at the top of the integration thread's brief (or, for a
single-slice item, the part of the slice thread's brief that covers steps 8-10), with
`<handoffs_dir>` filled as an absolute path. It is complete on its own; it is not a diff
against the Delegate contract.

```text
Intake integration contract (<docKey>, steps 8-10)
Requirements: <handoffs_dir>/<docKey>/requirements.md and plan.md (read-only for you)
Permitted phase: integrate the parent, review (step 8), verify AC (step 9), doc copy and
ship a draft PR (step 10), bounded CI fixes
Inputs: parent <docKey lowercase>/main @<parent SHA>, worktree <path>, branch
<docKey lowercase>/integration, slice heads <S<id> @<sha>, ...>
Active AC: <every active AC id>
You may write: your worktree and commits on your branch; docs/specs/<docKey>-*.md in the
target repo; fast-forward pushes of <docKey lowercase>/main, never forced; ONE draft PR with
head <docKey lowercase>/main, and its title and body.
You may run: poteto-mode's "Opening a PR" playbook (opening-a-pr) for step 10, with step 10's
draft and head overrides. Creating the draft PR and fixing its ticket references are part of
step 10 and need no extra yes.
Stop point: draft PR open, isDraft and ticket references read back, checks green or a human
blocker named, and a review row and a verify row that cover the PR head.
Prohibited: mark the PR ready; merge; open a second PR; force-push the parent; change scope,
AC or the requirements doc; edit, comment on, transition or close any ticket or issue; write
anything under <handoffs_dir>/; the babysit playbook's drive mode.
Propagate: every delegate you spawn (step 8 reviewers, step 10 fix-ci) gets the Delegate
contract, never this block, with permissions no wider than this block grants you; this block
overrides any skill or playbook instruction it conflicts with; if you cannot propagate, do
not spawn, stop and report.
Return to the coordinator with DONE: (PR URL, PR head, the head each of your last review
and last verify rows covers, your Chain artifacts rows, Verification rows and Run log lines)
or QUESTION FOR COORDINATOR:.
```

## Controls

- Announce once at start: the user can say "skip <step or question>" or "cancel" anytime.
- Skipping a gap question or row is a recorded deferral ("deferred (user) <date>"); it never
  makes a row Present. Skipping a whole step: warn in one line what it loses, log it in the
  Run log, continue. Skipped steps are named in the PR body.
- **Non-skippable stages.** "skip" cannot bypass: the step 3 gate; **Sub-issues** for a large
  item (step 6, item 4); step 8 review; step 9 verify; the step 10 ticket references. "skip"
  on one of these stops the run at that point: log
  `step <n> | skip refused, run stopped (user) | head <sha> |`, stop any thread running that
  stage and confirm it stopped (`t3_thread_read`), and deregister (step 0). The run does not
  continue; Resume restarts at that stage. Optional offers and individual gap questions stay
  skippable.
- External writes (ticket comments, edits, issue creation, PR state) each need a live yes from
  the user, with a Skip option. This overrides poteto-mode's "just do it" for ticket updates.
  There are four exceptions. **Sub-issues** for a large item (step 6, item 4), including the
  GitHub parent issue of a Jira item, need one yes on the list, with no Skip. Creating the
  draft PR is part of step 10 and needs no extra yes. Fixing the PR's ticket references is part
  of creating the PR (step 10) and needs no extra yes. Post-merge cleanup (step 12) runs
  without asking.
- Use `AskUserQuestion` for every question: one question per message, 2-3 concrete options,
  the recommendation first and labelled, plus Skip. If the harness has no question tool, ask
  one question in prose.
- From step 7, the coordinator relays each worker question that goes to the user
  (`dev-workflow:coordinate-threads` section 4) in this format: one `AskUserQuestion`, the worker's
  recommendation first, plus Skip. A write a worker proposes outside the target repo (a
  ticket, an issue, another repo) still needs its own live yes.

## Run log

Append one line to the doc's `## Run log` on every stage transition, skip, invalidation, stop
and pause: `<date time> | <kind> | <event> | head <sha or -> | <note>`. `<kind>` is one of
`step <n>`, `resume`, `freshness`, `pause`, `cancel`, `dispatch`; the head field is always
present. Before step 7 the head is the primary clone's `origin/<default>`; from step 7 it is
the parent branch (`git -C <primary> ls-remote origin <docKey lowercase>/main`), and a worker's
lines carry its own HEAD.

**Pre-dispatch record.** Before every delegate dispatch in steps 6, 7, 8 and 10, append
`<date time> | dispatch | step <n> <delegate> <slice or scope> | head <sha> | base <sha> worktree <path> task <id>`.
For a thread launched in step 7 (or step 12), append the line immediately after
`t3_thread_launch` returns, before waiting on it: `task <id>` is the thread link, `worktree`
the launched worktree path, and `<slice or scope>` names the slice and its branch. These three
are the thread's recorded identity (step 12). A worker's own subagent dispatches are reported
in its `DONE:`; **Cancel** reaches them by stopping the worker thread.
Completion is a separate `step <n>` line. Resume reruns an interrupted delegate from the base
in its dispatch line's note field; a slice thread reruns on the current parent instead (step 7,
**Reruns**). Stop and report when a
check still fails after 2 fix attempts, an AC is wrong or untestable, work exceeds agreed
scope, or access is missing.

## 0. Coordinator preflight and repo procedure

First, resolve the workspace paths once: `source "${CLAUDE_PLUGIN_ROOT}/lib/crew-config.sh"`,
then `crew_config_get <key>` for `workspace_root` (default `~/repos/work`),
`coordinator_home` (`~/repos/work/home`), `handoffs_dir` (`~/repos/work/handoffs`) and
`t3_worktrees_dir` (`~/.t3/worktrees`). Expand a leading `~` in each. Resolve
`<coordinate-threads path>` = `${CLAUDE_PLUGIN_ROOT}/skills/coordinate-threads/SKILL.md` and
`<pstack-intake path>` = `${CLAUDE_PLUGIN_ROOT}/skills/pstack-intake/SKILL.md` to absolute
paths, and check both exist. If the library, a key or a file is missing, stop and say so. Step
1 records all six values in the doc's Config section (**Paths**).

Then run the preflight from section 1 of `<coordinate-threads path>`: pin this thread,
register it in `<handoffs_dir>/active-coordinators.md`, check git credentials for each repo,
and fast-forward the default branch. Read that file for the steps; do not invoke the skill
yet. Invoking it turns on the crew-gates `coordinator-gate` hook, which blocks this thread's
repo reads and writes, and steps 1-6 need them. Its ownership and who-merges questions are
asked in step 3; delivery is always one combined PR. Finish step 0's per-repo items
(credentials, fast-forward, the repo procedure below) right after step 1 resolves the repo.
Remove this thread's `active-coordinators.md` line on every terminal stop: the step 2 verdict,
declined sub-issues (step 6, item 4), a refused skip (**Controls**, Non-skippable stages),
**Cancel**, a fresh-thread handoff once the new thread has taken over (step 6, item 7), and
step 12.

Then read the target repo's `CLAUDE.md` / `AGENTS.md` from its primary clone (step 1 names the
repo), and the coordinator home's notes for it when `<coordinator_home>` has them: its repo
overlay `docs/repo-overlays/<repo>.md` (check that its header names this repo's path) and its
wiki note `wiki/repos/<org>-<repo>.md`. Quote what is relevant in the slice briefs.
Run any start procedure the repo defines. On any
conflict the repo procedure wins. An unmet repo gate is a blocker: record it and stop where
the repo says. Note the repo's lint/test/build commands for step 9.

## 1. Resolve and fetch

Resolve the reference ONCE into: tracker, host, repo or project, id, canonical URL, docKey.

| Input | Tracker | docKey |
|---|---|---|
| `owner/repo#N`, `https://github.com/owner/repo/issues/N` | github | `<owner>-<repo>-<N>` |
| `#N` | github; repo from the user or the coordinator home's repo index, never from a checkout | `<owner>-<repo>-<N>` |
| `PROJ-571`, a Jira `/browse/PROJ-571` URL | jira | `PROJ-571` |

Every GitHub command carries `-R <owner>/<repo>`. The code repo is the issue's repo unless the
user names another; for Jira, take it from the user or the index. The **index** is the Repos
list in `<coordinator_home>/CLAUDE.md`, when the coordinator home has one. The primary clone is
the repo's path under `<workspace_root>` from the index; without an index entry, it is the
clone under `<workspace_root>` whose `origin` names `<owner>/<repo>` (ask when there is none
or more than one). Check the repo's index entry: stop on a read-only repo, since step 7 pushes
a branch there. Without an entry, ask the user whether the repo is read-only. Before deciding
this is a first entry: if `<handoffs_dir>/<docKey>/requirements.md` exists, go to **Resume**.
Otherwise run
`git -C <primary> fetch origin`, then
`git -C <primary> ls-remote --heads origin '<docKey lowercase>/main'`; a parent branch with no
handoff doc is left from an earlier run, so ask the user before continuing, unless **Start
over** (Resume) already reconciled it.

- **GitHub:** `gh issue view <N> -R <owner>/<repo> --json number,title,body,labels,assignees,milestone,state,url`
  and `gh issue view <N> -R <owner>/<repo> --comments`.
- **Jira:** Atlassian MCP `getJiraIssue` when those tools are listed. Else REST
  `curl -u "$JIRA_EMAIL:$JIRA_API_TOKEN" "https://<site>/rest/api/3/issue/<KEY>?expand=renderedFields"`,
  site from a Jira conventions skill if listed, otherwise ask. No credentials: ask the user to
  paste the ticket text and record "pasted by user" as the fetch source.
- **Linked items:** fetch each and classify as exactly one of Equivalent (identity evidence:
  link type, "mirrors"/"tracked in", same key in title, or user confirms), Parent, Dependency,
  Related. Record the evidence line for each. A plain remote link is Related. A dependency's AC
  never becomes this item's AC. Writebacks go only to the primary item and confirmed
  Equivalents.

Done when the Fetched snapshot fields in [template.md](template.md) are all known. Then create
`<handoffs_dir>/<docKey>/`, write `snapshot.md` there (normalized full body and comments
of the primary and each Equivalent, each with source id, timestamp and hash), and create
`requirements.md` there from the template with Status Draft, referencing the snapshot, and its
Config section filled with step 0's six values and the primary clone path. Save it after each
step-3 answer. Steps 1-3 log into it.

## 2. Gap analysis

Rate every row of [checklist.md](checklist.md) Present / Vague / Missing, each with a one-line
reason citing where (description, comment by X on date, linked item). Missing means you looked
in every fetched source. An AC is Present only if testable as written. Conflicts between
sources go in the Contradictions row with both statements and where each lives. Show the table,
then the ordered question agenda. For "is this ticket ready", stop here with the verdict and
deregister (step 0).

## 3. Close the gaps (HARD GATE)

1. Run `t3-pstack:in-your-own-words` on the ticket plus the gap table: restate goal and
   problem. Done when the user confirms or corrects the restatement.
2. When the ask is broad and shallow, run `t3-pstack:sharpen` on it; offer its rewrite as an
   option, never adopt it silently.
3. Work the agenda one question per message (see **Controls**). You may propose draft AC,
   phrased testably; the user accepts, edits, or rejects each. Log `Q -> A (date)`. Re-rate
   after each answer.
4. If the work clearly exceeds one session, record "multi-session: figure-it-out in step 6" and
   keep closing gaps.
5. Ask (see **Controls**) who owns the repo (ours, or another team's: ask before changing) and
   who merges the PR (the user, or this session once the user approves). Log both answers in
   the Decision log and the Run log; step 12 depends on who merges.

**Gate:** zero Vague or Missing rows and zero unresolved contradictions, except rows the user
explicitly deferred or marked out of scope (recorded with their words). No design, plan, or code
before the gate passes. "Just build it" does not pass the gate: name the open rows, offer to
defer each explicitly, and ask the next question.

## 4. Requirements doc

Fill the remaining sections of `<handoffs_dir>/<docKey>/requirements.md`. Fill the AC
table: every AC numbered `AC-n`, disposition active / deferred / dropped, verification method
automated command / manual by user / post-merge. Status Draft. Show the doc; set Status Ready
only after the user's OK, logged in the Run log.

## 5. Writeback offers

Offer each separately, each with Skip: GitHub `gh issue comment -R ...` with the settled AC, or
`gh issue edit -R ... --body-file`; Jira comment via MCP or REST. Primary item and confirmed
Equivalents only. Re-read the item after each write to confirm it landed; record it.

## 6. Plan and tickets

1. When the work is shaped by a data type or interface, run `t3-pstack:architect` with its
   checkpoint (paste the Delegate contract: design sketch only, stop before code). Save the
   sketch as `<handoffs_dir>/<docKey>/sketch.md` and record that path.
2. If step 3 flagged multi-session, run `t3-pstack:figure-it-out` to design the phase list only
   (Delegate contract, stop point "phase list reported"). Its execution belongs to step 7.
3. Write `<handoffs_dir>/<docKey>/plan.md` with this skeleton. poteto-mode's `multi-phase-plan`
   playbook is advice for phase splitting only; its readiness rule and execution go-ahead do not
   apply here.
   - **Phases -> Slices.** Each slice: id, goal in plain words, AC ids it delivers, files it
     expects to touch, suggested playbook (`feature` / `bug-fix` / `refactoring`; a hint,
     poteto-mode routes, step 7), branch `<docKey lowercase>/s<id>`.
   - **Coverage check.** Every active AC appears in exactly one slice; deferred and dropped AC
     appear in none. Fix the plan until this holds.
   - **Endpoint:** draft PR(s). **Tier:** from **Review tiers**, applied to the planned change.
4. **Sub-issues.** Run this before items 5 and 6, so the ids are in `plan.md` before its hash
   is recorded. **Large** means the plan has two or more slices. A multi-session item
   (flagged in step 3) is always large: plan at least one slice per phase. A large item gets
   one sub-issue per slice. This is required, not an offer. A single-slice item gets none.
   - Show the list (title, AC ids, `Blocked by` lines; for Jira, the GitHub parent first) and
     ask ONE question: create as listed (Recommended) or edit the list. There is no Skip, and
     "skip" here counts as declining. If the user declines, deregister (step 0) and stop before
     step 7. Never implement a large item without sub-issues, and never cut a multi-session
     item to one slice to avoid them.
   - GitHub: `gh issue create -R <parent's owner>/<repo> --parent <N> --blocked-by <M,...> --title ... --body-file ...`
     (`-R` names the parent issue's repo, which may differ from the code repo; create blockers
     first so `--blocked-by` can name them). The body lists the slice's AC ids,
     `Part of owner/repo#N`, and `Blocked by owner/repo#M` lines, which stay the record.
     Read back `gh api repos/<owner>/<repo>/issues/<N>/sub_issues --jq '.[].number'` and confirm
     every child is listed.
   - Jira: there are no Jira sub-tasks. First create a GitHub parent issue in the code repo:
     `gh issue create -R <owner>/<repo> --title "<KEY>: <ticket title>" --body-file ...`, its
     body linking the Jira issue URL and listing the slices. Then create the sub-issues under
     that parent exactly as for GitHub (`--parent <parent N>`, `--blocked-by`), and read them
     back the same way. After the read-back, offer (live yes, with Skip) a Jira comment that
     links the GitHub parent.
   - Write each sub-issue id against its slice in `plan.md` (and the GitHub parent of a Jira
     item), and record them in Chain artifacts.
   - When item 5's review or item 6's approval changes the slice list, rerun this item against
     the sub-issues that already exist (add or edit them under the same one-yes rule, offer
     each close with Skip), then rerun item 5.
5. Full tier: run `t3-pstack:interrogate` on the plan doc (Delegate contract, report only).
   Disposition each finding per **Review tiers**; record `plan pass @<plan.md sha256, first 12 hex>`.
6. **Approval:** user OK on `plan.md`, logged in the Run log before step 7.
7. **Coordinator handoff.** After Approval, before step 7:
   - Write `<handoffs_dir>/<docKey>/handoff.md`: a `# <docKey> handoff` title, then the first
     body line `Role: coordinator. Load dev-workflow:coordinate-threads first.`, then
     `Resume through pstack-intake (<pstack-intake path>): step 7 Hand-off items 1-3 run before item 4 loads it.`
     Then the state a fresh thread needs: absolute paths of `requirements.md` (its Run log
     included), `plan.md` and `snapshot.md`; the parent branch `<docKey lowercase>/main`
     (created in step 7); the sub-issues (and a Jira item's GitHub parent); the Config values;
     this thread's link; `next: step 7`.
   - When the harness gives this session a memory directory, write a resume memory there named
     `<docKey lowercase>`: "continue <docKey>" resumes pstack-intake from `<handoff.md path>`,
     with the date and 1-2 lines of state. Add or refresh its line in that directory's
     `MEMORY.md` index. With no memory directory, skip this and say so.
   - Log `step 6 | handoff written | head <sha> | handoff <path> memory <path or "skipped: no memory directory">`.
   - Ask ONE question (**Controls**): continue coordinating in this thread (Recommended while
     this thread's context is still small), or launch a fresh coordinator thread. Skip counts as
     this thread.
   - **This thread:** log the choice and go to step 7.
   - **Fresh thread:** `t3_thread_launch` in the coordinator home's T3 project
     (`t3_project_list`) with the brief `continue <docKey>` and the absolute path of
     `handoff.md`. As it returns, log
     `step 6 | coordinator handoff: fresh thread <link> | head <sha> |`; this is this thread's
     last write to the handoff files. Wait with `t3_thread_wait`. The new thread runs
     **Resume** and **Takeover** and confirms with `TAKEN OVER: <docKey>`. Only when
     `t3_thread_read` shows that line, and its line in `active-coordinators.md`, remove this
     thread's line and stop. Until then this thread stays registered. If the new thread ends
     without taking over, ask the user: retry the launch, or continue here (log it and go to
     step 7).

## 7. Implement

**Hand-off.** Run these in order before the skill loads; afterwards the crew-gates
`coordinator-gate` hook blocks the push.
1. Confirm the primary clone is the resolved repo (`git -C <primary> remote get-url origin`
   names `<owner>/<repo>`), or ask.
2. `git -C <primary> fetch origin`, then
   `git -C <primary> push origin origin/<default>:refs/heads/<docKey lowercase>/main`. This
   creates the parent branch with no checkout. When **Start over** (Resume) reused an existing
   parent, skip the push and log its `ls-remote` SHA instead.
3. Add `Role: coordinator. Load dev-workflow:coordinate-threads first.` as the doc's first
   line under its title, and append the step 7 Run log line with the parent SHA.
4. Invoke `dev-workflow:coordinate-threads` with the Skill tool.

From here this thread is the coordinator: it no longer reads or writes target repos, and it
follows that skill's Role, sections 2-4 and 6. It stays the only writer of the handoff files.
Workers read them by absolute path and report the rows and Run log lines they produced in their
`DONE:` message; the coordinator records them.

**Workspaces.** Launch every thread in the target repo's T3 project (find it with
`t3_project_list`; if it isn't listed, ask before registering it with `t3_project_create`).
These replace the `workspaceStrategy` that `dev-workflow:coordinate-threads` section 2 names.
- Slice: `{"type":"worktree","baseRef":"<docKey lowercase>/main","branch":"<docKey lowercase>/s<id>","startFromOrigin":true}`.
- Integration: the same base, with `"branch":"<docKey lowercase>/integration"`.

That T3 honours `baseRef` with `startFromOrigin` is unverified; this check guards it. Just
before each launch, record the sampled parent SHA:
`git -C <primary> ls-remote origin <docKey lowercase>/main`. Another slice may fast-forward the
parent between the sample and the launch, so the actual base passes when it is the sampled SHA
or a descendant of it. After the launch, confirm the launch result (or `t3_thread_read`) shows
`startedFromOrigin` true, then `git -C <primary> fetch origin` and check
`git -C <primary> merge-base --is-ancestor <sampled> <actual base>`. Each brief also says:
"Before any edit, run `git fetch origin`; both
`git merge-base --is-ancestor <sampled SHA> HEAD` and
`git merge-base --is-ancestor HEAD origin/<docKey lowercase>/main` must hold; otherwise stop
with `QUESTION FOR COORDINATOR:`." If the launch result lacks `startedFromOrigin` or a base
field, the worker's own check is the guard. Anything else is a mismatch: stop the thread with
`t3_thread_interrupt`, log it, and ask the user.

**Thread contracts.** A slice thread's brief carries the Delegate contract with one change: it
may push its slice branch and fast-forward the parent branch. The integration thread, and a
single-slice thread once it reaches steps 8-10, carries the **Integration contract** in full.
Neither may change scope or AC, mark the PR ready, merge, or write the handoff files.

**Slice threads.** One `t3_thread_launch` per slice (per sub-issue), with the slice workspace.
Launch independent slices together. Launch a slice that is `Blocked by` another only after that
slice's commits are on the parent: its `DONE:` reports the parent push, and after
`git -C <primary> fetch origin`,
`git -C <primary> merge-base --is-ancestor <its head> origin/<docKey lowercase>/main` holds.
Each brief is the `dev-workflow:coordinate-threads` section 3 brief, less the bullets the
Review override in **Ownership** replaces, plus:
- Absolute paths of the requirements doc and plan, the slice id, its AC ids and sub-issue
  `owner/repo#N`.
- "Do not invoke `dev-workflow:pstack-intake` or `dev-workflow:coordinate-threads`."
- "Invoke `/poteto-mode` (`t3-pstack:poteto-mode`) with the prompt below; its router picks the
  playbook. Its `interrogate` round on your diff is your review." The prompt carries: the
  slice's goal in plain words; its AC ids and text; the sub-issue `owner/repo#N`; the step 6
  sketch or design path, if any, with "use it; redesign only if it is wrong, and report why";
  the Delegate contract; the slice stop point. The plan's suggested playbook is not passed as
  an order.
- "Never run these poteto-mode playbooks or routes: `orchestrate`, `autopilot-full`,
  `autopilot-stack`, `autonomous-run`, `multi-phase-plan`, `babysit`, `shipping`,
  `opening-a-pr` (suppressed until step 10), `worktree-cleanup`, the `figure-it-out` route. If
  the router picks one, stop with `QUESTION FOR COORDINATOR:` before running it. Your `DONE:`
  names the playbook poteto-mode chose."
- "At your stop point: `git fetch origin`, rebase onto `origin/<docKey lowercase>/main`, rerun
  the slice's tests, push your slice branch (`git push --force-with-lease origin HEAD:<your slice branch>`),
  then fast-forward the parent with `git push origin HEAD:<docKey lowercase>/main`, never
  forced. When that push is rejected, fetch, rebase, retest, push the slice branch again and
  retry. After 3 rejections, stop with `QUESTION FOR COORDINATOR:`. Report the slice head and
  the parent head after your push."
- The Delegate contract (phase: implement slice <id>; stop point: slice verified, its commits on
  `<docKey lowercase>/main` and its slice branch pushed; "Opening a PR" suppressed). No PR, no
  merge.
- A slice that needs scope or AC changes stops with `QUESTION FOR COORDINATOR:`; treat it as a
  requirements change (**Freshness rules**, with its **Requirements-change barrier**) before
  you answer.

Wait with `t3_thread_wait`; launched threads never wake this session. Log each `DONE:` as an
`implemented S<id>` row with the slice branch, slice head, parent head and the playbook
poteto-mode chose. A chosen playbook that differs from the plan's hint is fine; a prohibited
one never runs.

**Reruns.** A rerun slice (Resume, or a requirements change) never reuses a branch name: the
old one may still be checked out in the stopped worktree or exist on origin. It gets
`<docKey lowercase>/s<id>-r<n>` (n = 1, 2, ...) in its workspace and its `dispatch` line. A
rerun for a requirements change launches only after the **Requirements-change barrier**
(**Freshness rules**) has completed. When the earlier attempt's commits are already on the
parent, the rerun brief says to amend or revert them with new commits; the parent is never
force-pushed.

**Integration thread.** Never launch it while a requirements-change barrier is on. When every
slice is `DONE:`, run `git -C <primary> fetch origin` and check EVERY slice head with
`git -C <primary> merge-base --is-ancestor <slice head> origin/<docKey lowercase>/main`. A
superseded `implemented` row does not count; its replacement's head must pass. When all pass,
launch ONE more thread with the integration workspace. It needs no merge step: the slices
already fast-forwarded the parent. Its brief opens with the filled **Integration contract**,
then: "Read `<pstack-intake path>` § Ownership (`<plugin root>` only), **Controls**, steps
8-10, **Review tiers** and **Freshness rules**. Do not invoke `dev-workflow:pstack-intake` or
`dev-workflow:coordinate-threads`." Then: rebase onto `origin/<docKey lowercase>/main`;
run steps 8, 9 and 10 (Review tiers, Verify AC, doc copy, Ship draft with ticket references,
bounded CI); push HEAD to `<docKey lowercase>/main` (fast-forward only) and create the draft PR
with `--head <docKey lowercase>/main`; stop with `DONE:` or `QUESTION FOR COORDINATOR:`. Its
`DONE:` gives the PR URL, the PR head, the PR head that its last review row and its last verify
row each cover (**Freshness rules**), and its rows and Run log lines. A single-slice item skips
this thread: its slice thread's brief adds this brief, Integration contract, read-only line and
"do not invoke" line included, after its stop point.

Steps 8-10 below run in that thread. Steps 11 and 12 run here, in the coordinator.

## 8. Review by tier

Pick the tier from **Review tiers** on the actual diff (merge-base with `origin/<default>` to
HEAD). Run each reviewer
with the Delegate contract (report only). Disposition every finding: fixed, accepted with a
reason, or deferred to a ticket. Fixes get a bounded re-review of the fix delta only. Record each
review row with base and head.

## 9. Verify AC

Run the repo checks once per verify pass. For each active AC record result `verified / failed /
unverified / not delivered`, evidence (command plus one output line, or "user confirmed <date>"
for manual), and head SHA in the Verification table. Post-merge AC are `unverified` with the
reason. Never edit an AC to make it pass; a mismatch is a requirements change. Record
`verify @<sha>`.

## 10. Ship (draft)

**Doc copy.** Before pushing the parent, copy `<handoffs_dir>/<docKey>/requirements.md`
and `plan.md` into the target repo as `docs/specs/<docKey>-requirements.md` and
`docs/specs/<docKey>-plan.md`, add the rows and Run log lines this thread has produced, and
commit them, unless the repo's own rules say otherwise. The copy is a snapshot taken at PR
time; the handoff doc stays authoritative.

Follow poteto-mode's `opening-a-pr` playbook for title, body, stack hygiene and its forge or
built-in PR tool choice. Override readiness and head only: create the PR as a draft through that
same interface (`draft: true`, `gh pr create --draft`, or the forge CLI's draft option if it has
one), with head `<docKey lowercase>/main` (`--head`). Read back `isDraft` and record it. The body
lists deferred and unverified AC and every skipped step.

**Ticket references (required).** Read back the title and body after creating the PR, and fix
them if a reference is missing:
- GitHub: one line per issue the PR touches. `Closes owner/repo#N` when the PR delivers all of
  that issue's active AC. `Refs owner/repo#N` when it delivers part of them, or for a parent
  whose other sub-issues are still open. Always use the full `owner/repo#N` form.
- Jira: the key goes in the title. Put it after the conventional-commit prefix when the repo
  requires one, e.g. `feat(scope): PROJ-571 add export`. The body links the issue URL. For a
  large Jira item, the GitHub parent and each sub-issue (step 6, item 4) also get `Closes` /
  `Refs` lines by the GitHub rule above.

CI is bounded: once the whole intended stack exists, wait for checks. On red run
`t3-pstack:fix-ci` (Delegate contract: fix CI only; it may push the parent branch only,
fast-forward), then
apply **Freshness rules**: re-run 8 (bounded, delta only) and 9. Stop when
checks are green or a human blocker is named. Do not use the `babysit` playbook's drive mode.

## 11. Close-out

Blocked until a review row and a verify row both cover the current PR head: the integration
thread's `DONE:` gives, for its last review and verify rows, covered heads equal to
`gh pr view <n> -R <owner>/<repo> --json headRefOid`. When a row head differs from `headRefOid`,
check coverage yourself with the **covers** predicate (**Freshness rules**), after
`git -C <primary> fetch origin`:
1. `git -C <primary> merge-base --is-ancestor <rowHead> <headRefOid>` first. If it fails, the
   row is not on branch: send the integration thread back for a full re-review (step 8) and
   verify (step 9) with `t3_thread_send`.
2. Only when it holds, `git -C <primary> log --format= --name-only <rowHead>..<headRefOid>`
   must list only paths matching `docs/specs/<docKey>-*` (`git diff` is blocked by the gate).
   Otherwise send that thread back to steps 8-9 (delta review).

The coordinator records those rows. If the head has moved since, send that thread back to
steps 8-9 with `t3_thread_send`. Offer each with
Skip: mark the PR ready; once it is ready and CI is green, merge it (live yes; only when step 3
recorded that this session merges); a Jira transition; a final ticket comment with the PR link.
GitHub issues named on `Closes` lines (for a Jira item, its GitHub parent and sub-issues) close
when the PR merges, so do not close them by hand. Repeat
deferred and unverified AC. The coordinator sets Status Delivered (all active AC verified) or
Partial in the handoff doc. End with a
one-line offer of `t3-pstack:reflect`; its backlog filing stays under the Delegate contract: ask
before any write. A successful merge through the merge offer goes straight into step 12, in
the same turn, once Status is set.

## 12. After merge

Run this when the user says the PR merged, when step 11's merge offer succeeds (same turn), or
when Resume finds it merged. It is part of this skill, so it needs no extra yes. The
coordinator merges only through step 11's merge offer. The coordinator lives in the
coordinator home; a thread tidy (`tidy-threads`, if your workspace provides it) removes its
worktree there, if it has one. Run git commands with
`git -C <primary clone>`.

1. `git fetch origin`, then `gh pr view <n> -R <owner>/<repo> --json state,headRefName,headRefOid,isCrossRepository`.
   Stop unless `state` is `MERGED`.
2. **Eligibility set.** Build ONE list up front from the step 7 `dispatch` lines: one entry per
   slice (including `s<id>-r<n>` reruns) and integration thread, holding the thread link,
   worktree path and branch recorded at launch, plus one entry for the parent branch (no
   thread, no worktree). Mark an entry **kept**, with the reason, when any of these holds:
   - **Running:** `t3_thread_read` shows an active run.
   - **Identity mismatch:** the `git worktree list --porcelain` entry at the recorded path has
     a branch other than the recorded one, or the thread at the recorded link shows another
     worktree or branch. Match by the record, never by branch name alone. A recorded path with
     no entry and no directory is already removed: not a mismatch, nothing to remove.
   - **Locked:** the worktree's entry has a `locked` line.
   - **Dirty:** `git -C <path> status --porcelain --ignored` lists anything but caches.
   - **Not landed:** the worktree's HEAD, or the local branch tip
     (`git log -1 --format=%H refs/heads/<branch>`), fails
     `git merge-base --is-ancestor <sha> <headRefOid>`. This is a deliberate exception to the
     coordinator home's worktree rules ("Landed"), when it has them: a slice's head is never
     the PR head, and the integration head may equal `headRefOid`, which the same check passes.
   - **Retained:** the user asked to keep it.

   The rest is the **eligible set**. Items 4-9 act only on eligible entries: a kept entry's
   worktree, local branch, remote branch, thread and `active-coordinators.md` line all stay.
   An entry that fails a later item becomes kept, with the reason, and drops out of the items
   after it.
3. When the primary clone is on the default branch (`git branch --show-current`), run
   `git pull --ff-only`. Otherwise hand this item to a worker (**Gate fallback**):
   `coordinator-gate` blocks `switch`.
4. For each eligible worktree: `git worktree remove <path>` (never `--force`, never `rm -rf`).
5. For each eligible entry's local branch, and the parent if a local branch exists: read its tip
   (`git log -1 --format=%H refs/heads/<branch>`) and check
   `git merge-base --is-ancestor <tip> <headRefOid>` BEFORE any delete. If the check fails,
   keep the branch whatever `git branch -d` would do. If it holds, `git branch -d <branch>`;
   after a squash merge git refuses, then `git branch -D <branch>`.
6. Delete the remote branches of eligible entries. Skip this item when `isCrossRepository` is
   true, and skip any branch whose `git ls-remote --heads origin <branch>` is empty because it
   is already gone.
   - Parent: `git push --force-with-lease=<parent>:<headRefOid> origin :<parent>`.
   - Each `s<id>`, `s<id>-r<n>` and the `integration` (or `integration-r<n>`) branch, only when its tip from
     `ls-remote` passes `git merge-base --is-ancestor <tip> <headRefOid>`:
     `git push --force-with-lease=<b>:<tip> origin :<b>`.
7. Finish each eligible entry's thread: delete it when a delete-thread tool is available,
   otherwise archive it (`t3_thread_organize`).
8. Check each `Closes` issue with `gh issue view <N> -R ... --json state`. Report any still
   open (for example, when the PR merged into a branch other than the default); closing it is
   an offer with Skip.
9. Remove the eligible threads' lines from `<handoffs_dir>/active-coordinators.md`, and
   this coordinator's line unless a kept entry is still running (step 12 reruns for it later).
   Leave this thread pinned unless the user says otherwise.
10. Log `<date time> | step 12 | cleanup | head <default branch sha> | removed <paths>; kept <paths and reasons>`
   in the handoff doc's Run log, and report the same list to the user, with any thread links
   the user must delete in T3.

**Gate fallback.** When `coordinator-gate` blocks a cleanup command, hand only the git checks
and mutations (items 2-6, the blocked ones) to one worker thread or delegate. Its brief carries
the eligibility set with each entry's recorded identity, `headRefOid`, and items 2-6 of this
section. It returns, per resource (worktree path, local branch, remote branch): the action
taken (removed / deleted / kept with reason) and the SHAs it checked (tip, `headRefOid`, the
ancestry result). It never touches threads, `active-coordinators.md` or the handoff files. The
coordinator records its results, then runs items 7-10 itself; it alone writes
`active-coordinators.md` and the handoff Run log.

## Review tiers

First match wins, applied to the diff (or the planned change in step 6).

| Tier | Matches | Diff reviewers |
|---|---|---|
| Exempt | docs or comments only, no behavioural or factual load | none |
| Full | infra-as-code, CI/CD, auth or credentials, hooks or settings, agent / skill / command definitions; more than 3 files; more than 150 changed lines; a signature other files call | `t3-pstack:interrogate` + `t3-pstack:thermos`; add `t3-pstack:blast-radius` when a called signature changed |
| Routine | everything else | `t3-pstack:interrogate` |

pstack's minimum applies on top: `interrogate` runs on every feature / bug-fix / refactoring diff
except a mechanical change (rename, dependency bump), which is recorded as such. Full tier also
needs the plan pass from step 6. `interrogate` only reports; the disposition loop is intake's.
Exempt tier, or a mechanical change in the Routine tier, records the review row `exempt (<reason>) @<head>`, which
satisfies the close-out gate. No independent reviewer able to run is a different row:
`BLOCKED: independent review`, which keeps steps 10-11 closed.

## Freshness rules

Every Chain artifacts row records base and head SHAs. A review or verify row **covers** HEAD
when its head equals HEAD, or `git merge-base --is-ancestor <rowHead> HEAD` holds AND every
commit in `rowHead..HEAD` touches only `docs/specs/<docKey>-*` (the step 10 doc copy;
doc-only commits never invalidate). Run the ancestor check first: when it fails, the range
check never runs and the row needs a full re-review. Use this one predicate wherever a row's
coverage is judged (step 11, Resume, the integration thread's `DONE:`). The plan pass covers
`plan.md` only while its sha256 matches the recorded one.

- Any other commit after a review or verify row (fix, CI fix, rebase, squash) invalidates it, whether or not the
  row head is an ancestor. Review reruns bounded on the delta `rowHead..HEAD`; verify reruns on
  HEAD. Resume at the earliest invalidated stage and log a `freshness` line.
- A row head that is not an ancestor of HEAD is reported "not on branch", never a "behind"
  count, and needs a fresh full review, not a delta. Otherwise report "N commits behind HEAD".
- Apply this check on resume and after every tree change in the current run.
- Marking ready, transitioning Jira, or closing the issue is blocked until a review row and a
  verify row both cover the current PR head.
- A requirements change (refetch diff, user edit, AC mismatch) reopens the affected checklist
  rows and invalidates the plan, tickets, and every later row for the affected AC. The
  coordinator (this thread) edits the handoff doc itself, and Status returns to Draft until the
  user OKs again. Past step 7, raise the **Requirements-change barrier** below first. Rerun
  **Sub-issues** (step 6, item 4) against the sub-issues that already exist: add or edit them
  under the same one-yes rule, and offer each close with Skip. Past step 7, target-code reads
  the replan needs go to a delegate or worker thread: the gate denies `git show` and Read on
  the primary clone.

**Requirements-change barrier.** Past step 7, before any replacement thread launches:
1. Hold every affected slice thread, every slice thread that depends on one (`Blocked by`), and
   the integration thread if launched: `t3_thread_send` a hold (stop at a safe point, do not
   push the parent, wait). Log each hold. Tell every other running slice thread, by
   `t3_thread_send`, not to push the parent until released; it may keep working locally and
   waits at its stop point.
2. Confirm each held thread stopped: `t3_thread_read` shows no active run. If one is still
   running, `t3_thread_interrupt` it and confirm again.
3. Read the actual parent SHA: `git -C <primary> ls-remote origin <docKey lowercase>/main`, and
   log it. Replacements start from it (the step 7 launch guard samples it again).
4. For each stopped attempt with an `implemented S<id>` row, append
   `freshness | S<id> superseded by s<id>-r<n> | head <parent sha> |` to the Run log and mark the
   Chain artifacts row superseded.
5. After the user re-approves the plan, launch the replacements (step 7, **Reruns**), and
   release the threads told not to push. A held thread the replan leaves unchanged resumes, by
   `t3_thread_send`, only after the slices it is `Blocked by` are back on the parent.

While the hold is on (items 1-4), nothing publishes to the parent: no slice or integration
launch, and no message that lets a held thread resume.

## Resume

The handoff doc `<handoffs_dir>/<docKey>/requirements.md` is authoritative for scope,
approvals, and stage eligibility. Read it first. Use the paths in its Config section; when one
differs from what step 0 resolved, stop and ask which holds. When its Run log is past step 7,
reload `dev-workflow:coordinate-threads` with the Skill tool (its Resuming section) before
acting, and list the worker threads from the Run log's `dispatch` lines.

**Takeover.** A resume in a new thread first reads the old coordinator thread (its link in
`<handoffs_dir>/active-coordinators.md`) with `t3_thread_read`. If it shows an active
run, stop and ask the user. Otherwise replace the old thread's line with this thread's own.
One exception: when the Run log's last line is `step 6 | coordinator handoff: fresh thread <link>`
naming this thread, the old thread is waiting on this one by design (step 6, item 7). Then add
this thread's line, leave the old thread's line for it to remove, log
`resume | takeover from <old link> | head <sha> |`, and print `TAKEN OVER: <docKey>` before
item 1.

1. Refetch the ticket and its Equivalents; diff against `<handoffs_dir>/<docKey>/snapshot.md`.
   On a diff, apply **Freshness rules** and rewrite the snapshot. If the snapshot file is missing,
   invalidate every scope-dependent stage (plan, tickets, later rows) rather than inferring an
   AC-specific diff. On a failed refetch, hold and ask for a waiver;
   continue only after logging `freshness waived (user) @<date>`.
2. When the prior run was another thread or was paused, run poteto-mode's `session-pickup`
   playbook to reconstruct operational facts only (branch, worktree, running or interrupted
   agents, pause note). It returns here before any execution; its "route to playbook" step is
   replaced by this resume. Past step 7, the worker threads hold those facts instead: read each
   with `t3_thread_read`.
3. Print ONE status block: parent branch @ short SHA (`origin/<default>` before step 7); Status;
   plan path and approval; ticket ids;
   each Chain artifacts row with "N commits behind HEAD" or "not on branch"; Verify; PR number,
   head, isDraft, checks. Past step 7, also each worker thread's link, slice, branch and state
   (`t3_thread_read`).
4. "Suggested next": step 12 when the PR is merged; otherwise the earliest invalidated or
   unrecorded stage. When the last stage is the step 6 coordinator handoff (`handoff.md`
   present, approval logged), that is step 7 from its **Hand-off** item 1; item 7 of step 6 is
   not rerun. Ask ONE question: the suggestion (Recommended), start over, or jump to a named
   step.

**Start over.** Rename `<handoffs_dir>/<docKey>` to `<docKey>.old-<YYYYMMDD>`. List what
the old run left: the parent branch and `<docKey lowercase>/integration`
(`git -C <primary> ls-remote --heads origin ...`), the PR (`gh pr list -R <owner>/<repo> --head <docKey lowercase>/main`)
and the sub-issues (and a Jira item's GitHub parent) from the old doc's Chain artifacts. Ask
about each, one question at a time: reuse it (record it in the new doc's Run log) or close it
(a live yes; a branch is deleted only with `--force-with-lease=<b>:<tip>`). The old
`integration` branch is never reused: close it, or keep it and launch the new integration thread
on `<docKey lowercase>/integration-r<n>`. Then start at step 1 as a first entry.

Resume only chooses where to continue; it never marks a gate passed. An interrupted delegate's
work is not trusted: cancel it, confirm it stopped, and rerun the slice fresh from the base in
its `dispatch` line's note field with consolidated scope. For a slice thread, that is
`t3_thread_interrupt`, then a fresh slice thread on the current parent (step 7, **Reruns**).

**Pausing.** When the user asks to pause, append the checkpoint line first:
`<date time> | pause | step <n> checkpoint | head <sha> | worktree <path> note <path> agents <ids>`.
Then run poteto-mode's `pause-safely` playbook, which cancels agents and writes the note. After
it returns, append `<date time> | pause | wip committed | head <wip sha> | note <path>`. Past
step 7, ask each running worker thread instead, with `t3_thread_send`, to commit its WIP on its
own branch, report the SHA and stop; log each SHA.

## Cancel

On "cancel": stop. A thread that is not the registered coordinator applies **Takeover**
(Resume) first. Cancel every tracked delegate and its descendants with the harness cancel
tool (`task_cancel`) and confirm terminal status (`task_status`). Stop every worker thread with
`t3_thread_interrupt` and confirm with `t3_thread_read`; this also stops the worker's own
subagents. The coordinator (this thread) sets
Status Cancelled in the handoff doc and logs
`<date time> | cancel | cancelled at step <n> | head <sha> | dirty: <paths or none>`, taking
worker paths from each worker's last report. Remove the worker threads' lines and this
thread's from `<handoffs_dir>/active-coordinators.md`. Offer, each
with Skip, to close any draft PR, to close the open sub-issues (and a Jira item's GitHub
parent), and to comment on the ticket. Report what was written. Say
"nothing is pending" only when every delegate is confirmed terminal; otherwise name the pending
work. A Cancelled doc is never revived silently: resume asks explicitly (revive it,
resetting Status to Draft and logging it, or start over). Reviving applies the same
reconciliation as **Start over** to the existing parent branch, integration branch, PR and
sub-issues, without renaming the directory.

## Codex adaptation notes

- Skill syntax is `$t3-pstack:<name>` (`t3-pstack:poteto-help`).
- Codex discovers user skills in `~/.agents/skills/`; this skill is not visible there until
  linked into that directory.
- Use the question tool if the harness has one, otherwise one question in prose per message.

See [scenarios.md](scenarios.md) for the behaviour this procedure must produce.
