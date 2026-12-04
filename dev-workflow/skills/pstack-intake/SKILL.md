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

**Requires:** the t3-pstack plugin (`poteto-mode`, `interrogate`, `thermos`, `architect`,
`figure-it-out`, `fix-ci`); a `gh` whose `gh issue create --help` lists `--parent` and
`--blocked-by` (checked in step 0).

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
  and `<pstack-intake path>` are the absolute values step 0 resolves and step 1 records in the
  doc's Config section. Every later step, Resume and every brief uses them, never
  `${CLAUDE_PLUGIN_ROOT}`: delegates may not have it.
- **Run state** lives in `<handoffs_dir>/<docKey>/` for the whole run: `requirements.md`
  (with its Config, Run log, Chain artifacts and Verification table), `snapshot.md`, `plan.md`
  and `handoff.md` (step 6, item 7). Only the thread holding the **Owner lock** writes them;
  poteto-mode and every delegate report rows and that thread records them. The directory is not a repo, so nothing
  there is committed. Step 7 copies the doc and plan into the PR.
- **No target checkout before step 7.** Until then this thread reads target code only from the
  primary clone (under `<workspace_root>`, step 1; fetched, on its default branch):
  `git -C <primary> show origin/<default>:<path>`, or plain reads. It makes no worktree, branch
  or commit in the target repo. Delegates in steps 1-6 get the same rule. Step 7 creates the
  run's one worktree.
- **Review.** **Review tiers** here is the policy. Do not load `dev-workflow:review-policy`.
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
  item (step 6, item 4); step 8 review; step 9 verify; the step 10 ticket references. "skip"
  on one of these stops the run at that point: log
  `step <n> | skip refused, run stopped (user) | head <sha> |`, cancel any helper running that
  stage (`task_cancel`, confirm with `task_status`), and deregister (step 0). The run does
  not continue; Resume restarts at that stage. Optional offers and individual gap questions
  stay skippable.
- External writes (ticket comments, edits, issue creation, PR state) each need a live yes from
  the user, with a Skip option. This overrides poteto-mode's "just do it" for ticket updates.
  There are four exceptions. **Sub-issues** for a large item (step 6, item 4), including the
  GitHub parent issue of a Jira item, need one yes on the list, with no Skip. Creating the
  draft PR (step 7) needs no extra yes. Fixing the PR's draft state, ticket references or doc
  copy (step 10) needs no extra yes. Post-merge cleanup (step 12) runs without asking.
- Use `AskUserQuestion` for every question: one question per message, 2-3 concrete options,
  the recommendation first and labelled, plus Skip. If the harness has no question tool, ask
  one question in prose.
- **After Approval** (step 6, item 6), only three kinds of question reach the user: a
  **deviation** batch (step 8, **Plan conformance**); a blocker the run cannot pass alone (a
  stop-and-ask this skill names, such as a **Worktree identity** mismatch, a second PR, a
  Prohibited playbook, a Non-skippable stop, or a step a helper returned because it raises an
  approval prompt: name the gate and the exact command, and after a yes say the user must
  approve that prompt where it appears); and external writes. Step 11 asks all of its
  offers as ONE multi-select question, one option per offer, which is the one exception to
  the 2-3 options rule. A question poteto-mode or a helper raises from step 7
  on reaches the user only when it is one of these kinds. Otherwise this thread answers it
  from `plan.md`, `amendments.md` and `requirements.md` and logs the answer. A write a helper
  proposes outside the target repo (a ticket, an issue, another repo) still needs its own
  live yes.

## Run log

Append one line to the doc's `## Run log` on every stage transition, skip, invalidation, stop
and pause: `<date time> | <kind> | <event> | head <sha or -> | <note>`. `<kind>` is one of
`step <n>`, `resume`, `freshness`, `pause`, `cancel`, `dispatch`, `owner`; the head field is always
present. Before step 7 the head is the primary clone's `origin/<default>`; from step 7 it is
the run branch's tip (`git -C <worktree> rev-parse HEAD`).

**Pre-dispatch record.** Before every delegate this skill starts itself (steps 6, 8 and 10)
and before each poteto-mode invocation (step 7), append
`<date time> | dispatch | step <n> <delegate> <scope> | head <sha> | base <sha> worktree <path> task <id or in-thread>`.
When poteto-mode returns, append one line per entry of its dispatch ledger:
`<date time> | dispatch | step 7 poteto-mode helper <role> | head <sha> | task <id> worktree <path or -> branch <branch or ->`.
A delegate's own children come back in its return; record them the same way. These lines are
each helper's recorded identity (step 12, **Cancel**). Completion is a separate `step <n>`
line. Stop and report when a check still fails after 2 fix attempts, an AC is wrong or
untestable, work exceeds agreed scope, or access is missing.

## Owner lock

One thread owns a run at a time. The lock is the directory
`<handoffs_dir>/<docKey>/owner.lock/`, written `<lock>` below.

- **Claim.** `mkdir <lock>`, never with `-p`: it creates the directory, or fails atomically
  when it already exists. On success, write `<lock>/owner` with two lines, `thread <threadId>`
  and `generation <n>`, where `<n>` is one more than the highest `owner | claimed gen <n>` in
  the Run log (1 when there is none). Then log
  `<date time> | owner | claimed gen <n> | head <sha> | thread <link>`. When `mkdir` fails,
  read `<lock>/owner`: if it names this thread and the generation it claimed, it already
  holds the lock. Otherwise another thread owns the run; an absent `owner` file is a claim
  or release in progress, or a crash between the two, and counts the same. What follows
  depends on the caller: "continue here" (step 6, item 7) stops and says so; a pending
  handoff retries first (**Takeover**); step 1, Resume, Start over and **Cancel** then apply
  **Stale lock**.
- **Hold.** Before every write to the run state (any file under `<handoffs_dir>/<docKey>/`,
  Run log lines included), every poteto-mode invocation and every delegate dispatch, every
  PR or ticket write (create, edit, comment, ready, merge, close), and every git write by
  this thread or its poteto-mode run (push, `worktree add` or `remove`, `update-ref` and
  other ref deletes, `pull` or `merge` on any clone, and commits in the step 7 worktree),
  read `<lock>/owner`. It must name this thread and the generation this thread claimed. If
  it does not, write nothing more and dispatch nothing: tell the user which thread owns the
  run (its link) and stop. This check is the ownership rule; polling and messages are not.
  The **Step 7 prompt** carries the same check for poteto-mode's commits, pushes and PR
  writes.
- **Release.** `rm <lock>/owner`, then `rmdir <lock>`. After a release, no write follows it
  until the thread claims the lock again ("continue here", step 6, item 7, or Resume). Only
  the step 6 handoff (item 7) and **Cancel** release; **Start over** keeps the lock.
- **Stale lock.** Recovery is confirmed by a person; no thread takes a lock over on its own.
  Exclusion comes from `mkdir`. When a claim still fails after the caller's retries:
  1. Read `<lock>/owner` for the owner thread T and its generation. When the file is
     missing, the owner is unknown.
  2. When T is known, read it with `t3_thread_read`.
  3. Check with `task_status` the task of every Run log `dispatch` line that no later
     completion line covers (`in-thread` ones are T's own run).

  When T has an active run, or any of those tasks is not terminal or has
  `hasPendingChildRuns`, stop: report the owner (its link and generation) and each live
  task. Never take over. Otherwise ask ONE question: take over the run from <T's link> gen
  <n> ("unknown owner" when the file is missing)? On anything but yes, stop. On yes:
  1. Pick `<dest>` = `<handoffs_dir>/<docKey>/owner.lock.stale-<n>-<UTC timestamp>`
     (`owner.lock.stale-unknown-<UTC timestamp>` for an unknown owner). When
     `test -e <dest>` succeeds, pick a new timestamp: never move into an existing directory.
  2. `mv <lock> <dest>`. When it fails, another thread moved it first: re-read the owner
     and stop.
  3. **Claim**, and log
     `owner | stale lock moved to <dest> (user) | head <sha> | owner <T's link or unknown> gen <n or unknown>`.

  T's next **Hold** check fails and T stops.

## 0. Preflight and repo procedure

First, check coexistence: if this session has already loaded `dev-workflow:coordinate-threads`
(or `coordinate-threads`), stop and say "start a fresh session". coordinator-gate is active
in such a session and pstack-intake does not run under it.

When this run's brief names a `Coordinator threadId`, it is a coordinator's child: send each
question this skill would ask the user, and the final result, to that thread as
`dev-workflow:coordinate-threads` section 3 describes (`OWNER QUESTION:` or `DONE:`), then end
the turn.

Then resolve the workspace paths once: `source "${CLAUDE_PLUGIN_ROOT}/lib/crew-config.sh"`,
then `crew_config_get <key>` for `workspace_root` (default `~/repos/work`),
`coordinator_home` (`~/repos/work/home`), `handoffs_dir` (`~/repos/work/handoffs`) and
`t3_worktrees_dir` (`~/.t3/worktrees`). Expand a leading `~` in each. Resolve
`<pstack-intake path>` = `${CLAUDE_PLUGIN_ROOT}/skills/pstack-intake/SKILL.md` to an absolute
path and check it exists. If the library, a key or the file is missing, stop and say so. Check
each value exactly as returned, before expanding `~` or any trimming: it is invalid when it
is empty or has leading or trailing whitespace. Then remove any trailing `/`; the rest is
invalid when it does not start with `/` or `~/`, its last component (the text after its
final `/`) is `.` or `..`, or it resolves to `/`. So `/abs/path/` is valid, while `/`, `//`,
`~/`, `/.`, `/tmp/..` and `~/.` are invalid. On an invalid value, stop and say which key is invalid and
what it holds; never fall back to the default. Step 1 records all five values in the doc's
Config section (**Paths**).

Then, in this thread:

1. **Pin** it: `t3_thread_organize` with action `pin` and no `threadId`.
2. **Register** it: append its link `t3-thread://v1/<threadId>` (`currentThreadId` in any
   `t3_thread_list` result) and the date to `<handoffs_dir>/active-coordinators.md` (create it
   if missing; skip when its line is already there), so a thread tidy never archives it.
3. **gh:** `gh issue create --help` must list `--parent` and `--blocked-by`; otherwise stop and
   say so.

Right after step 1 resolves the repo:

4. **Credentials:** `git ls-remote <remote-url> HEAD`. If your workspace has a credential
   helper that picks the GitHub account by repo owner, test the owner and report only the
   account's username. Never print or pipe `git credential … get` output: it carries the token.
5. **Default branch:** `git -C <primary> fetch origin`, then
   `git -C <primary> merge --ff-only origin/<default>` when the primary is on `<default>`,
   else `git -C <primary> fetch origin <default>:<default>`.
6. **Repo procedure:** read the target repo's `CLAUDE.md` / `AGENTS.md` from its primary
   clone, and the coordinator home's notes for it when `<coordinator_home>` has them: its repo
   overlay `docs/repo-overlays/<repo>.md` (check that its header names this repo's path) and
   its wiki note `wiki/repos/<org>-<repo>.md`. Quote what is relevant in the Step 7 prompt. Run
   any start procedure the repo defines. On any conflict the repo procedure wins. An unmet repo
   gate is a blocker: record it and stop where the repo says. Note the repo's lint/test/build
   commands for step 9.

Remove this thread's `active-coordinators.md` line on every terminal stop: the step 2 verdict,
declined sub-issues (step 6, item 4), a refused skip (**Controls**, Non-skippable stages),
**Cancel**, and step 12. After a fresh-thread handoff (step 6, item 7), the new thread removes
the old thread's line when it claims the lock (**Takeover**).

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
`git -C <primary> ls-remote --heads origin '<docKey lowercase>/main'`; a run branch with no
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
`<handoffs_dir>/<docKey>/` and **Claim** the **Owner lock** (generation 1); a failed claim
applies **Stale lock** (a live owner or task still stops it, so a real concurrent start is
refused; a crashed first claim is recovered on the user's yes). After **Start over** the
directory and lock already exist and this thread holds them: log
`owner | claimed gen <n> (start over, held) | head <sha> | thread <link>` with the generation
it holds as the new Run log's first line instead. Then write `snapshot.md` there (normalized full body and comments
of the primary and each Equivalent, each with source id, timestamp and hash), and create
`requirements.md` there from the template with Status Draft, referencing the snapshot, and its
Config section filled with step 0's five values and the primary clone path; its Run log
opens with the claim line. Save it after each step-3 answer. Steps 1-3 log into it. Then finish step 0, items 4-6.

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
   the Decision log and the Run log; step 11 depends on who merges.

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
3. Write `<handoffs_dir>/<docKey>/plan.md` from the plan skeleton in
   [template.md](template.md). poteto-mode's `multi-phase-plan` playbook is advice for phase
   splitting and its verification boxes only; its readiness rule and execution go-ahead do not
   apply here.
   - **Phases -> Slices.** Each slice: id, goal in plain words, AC ids it delivers, files it
     expects to touch, suggested playbook (`feature` / `bug-fix` / `refactoring`; a hint,
     poteto-mode routes, step 7), and a required **Verification** block:
     - **Tests:** the unit or integration tests to add or change, by file or name, and what
       each proves.
     - **Live check:** a concrete scenario on the real surface (a command, a request or a UI
       step) and its pass predicate: the exact output or state that counts as pass.
     - **Perf:** the metric, the probe and the threshold, or `n/a: <reason>`.
     - **AC map:** which of the slice's AC ids each check proves, consistent with each AC's
       verification method in the requirements doc (automated command / manual by user /
       post-merge).
   - **Coverage check.** Every active AC appears in exactly one slice, and at least one check
     in that slice's Verification block proves it; deferred and dropped AC appear in none. A
     slice with no Verification block fails the check. Fix the plan until this holds, before
     items 5 and 6.
   - **Endpoint:** one draft PR. **Tier:** from **Review tiers**, applied to the planned change.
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
6. **Approval:** user OK on `plan.md`, shown with every slice's Verification block, logged in
   the Run log before step 7.
7. **Handoff.** After Approval, before step 7:
   - Write `<handoffs_dir>/<docKey>/handoff.md`: a `# <docKey> handoff` title, then the first
     body line
     `Role: intake runner. Resume with dev-workflow:pstack-intake ("continue <docKey>"); next step 7.`
     and under it the line `Resume: continue <docKey lowercase>`, the resume memory's name.
     Then the state a fresh thread needs: absolute paths of `requirements.md` (its Run log
     included), `plan.md` and `snapshot.md`; the run branch `<docKey lowercase>/main` (created
     in step 7); the sub-issues (and a Jira item's GitHub parent); the Config values; this
     thread's link; the coordinator's threadId, when the run has one. Right after the Resume line,
     add the `## Handoff checklist` below, trimmed from the `dev-workflow:coordinate-threads`
     "Resuming" template to what an intake runner does; tick each line as it completes, and keep
     both in step when either changes. It matters only on the **Fresh thread** path; on
     **This thread** leave it unticked.
     ```markdown
     ## Handoff checklist

     Old runner: <this thread's link>
     Context at handoff: <usedTokens>/<maxTokens> or <unread: reason>

     - [ ] old: handoff.md written; resume memory saved or skipped (step 6)
     - [ ] old: fresh thread launched: <fresh thread link | launch failed: error>
     - [ ] old: fresh thread pinned
     - [ ] old: re-pointed <helper thread link>: <sent | error> (one line per helper)
     - [ ] old: handoff done; releasing the Owner lock
     - [ ] new: lock claimed (Takeover); pinned (step 0 backstop); old line marked forwarding
     - [ ] new: gap check of the old thread done; anything unhandled handled
     - [ ] new: re-sent "Coordinator moved" where a re-point failed or never went out (or: none needed)
     - [ ] new: ACK from <helper thread link>: <acked | re-sent | owner told> (one line per helper)
     - [ ] new: old thread unpinned, then settled; user told it will be deleted once drained
     - [ ] new: old thread drained; its active-coordinators.md line removed; deleted with `t3-delete-thread` from this thread (or user told "ready to delete now" if it failed)
     ```
   - When the harness gives this session a memory directory, write a resume memory there named
     `<docKey lowercase>`: "continue <docKey>" resumes pstack-intake from `<handoff.md path>`,
     with the date and 1-2 lines of state. Add or refresh its line in that directory's
     `MEMORY.md` index. With no memory directory, skip this and say so.
   - Log `step 6 | handoff written | head <sha> | handoff <path> memory <path or "skipped: no memory directory">`.
   - Read this thread's context use with the **Context budget** check in
     `dev-workflow:coordinate-threads` section 4 (read-only query, same fallbacks, same budget:
     20% of the window by default, or the fraction or token count the user sets) and write the reading on the checklist's `Context at handoff`
     line.
   - Ask ONE question (**Controls**): continue in this thread (Recommended while the reading is
     under budget), or launch a fresh thread (Recommended once it is over budget, or when it
     could not be read). Skip counts as the Recommended option.
   - **This thread:** log the choice and go to step 7.
   - **Fresh thread:** first log `step 6 | handoff: launching fresh thread | head <sha> |`,
     then `t3_thread_launch` in the coordinator home's T3 project (`t3_project_list`) with the
     brief `continue <docKey>` and the absolute path of `handoff.md`. Before launching, list in
     `handoff.md` every helper thread that reports to this thread (threadId, link, task, open
     PRs). When this run is a
     coordinator's child (its own brief names a `Coordinator threadId`), also put that line in
     `handoff.md` and the launch brief, so the fresh thread reports to the coordinator as
     `dev-workflow:coordinate-threads` section 3 describes.
     **Launch fails:** nothing has moved and this thread still holds the lock. Log
     `step 6 | handoff: launch failed | head <sha> | <error>`, mark the checklist launch line
     `launch failed: <error>`, then ask ONE question: retry the
     launch (repeat this **Fresh thread** bullet from its first log line, so **Takeover**
     still sees a pending handoff), or continue here (go to step 7).
     **Launch succeeds:** log `step 6 | handoff: fresh thread <link> | head <sha> |`. Right
     after it, pin the fresh thread (`t3_thread_organize`, action `pin`, with its threadId; its
     own step 0 pin stays as a backstop), then re-point every helper `handoff.md` lists, with the
     message and ACK request `dev-workflow:coordinate-threads` "Resuming" step 4 gives
     (`t3_thread_send`, mode `queue`, "Coordinator moved: report to `<fresh threadId>`" … reply
     `ACK coordinator moved`). Tick the matching checklist lines (each helper's with `sent` or
     the send's error), then `old: handoff done`. Then **Release** the **Owner lock**. The
     checklist ticks are this thread's last writes, made before the release, so nothing is
     written without the lock. End the
     turn, still registered. If a helper's late report wakes this thread afterwards, forward it
     to the fresh thread and do nothing else (the `Forwarded from <old threadId>:` prefix of
     "Resuming" step 4). The new thread
     runs **Resume** (step 0 first) and **Takeover**, which claims the lock and marks this
     thread's `active-coordinators.md` line as forwarding until close-out.
   - **Continue here** (the user comes back to this thread after a release): **Claim** the
     lock first. When the claim fails, another thread owns the run: tell the user which (its
     link from `<lock>/owner`) and stop. When it succeeds, re-read the Run log; when another
     thread logged anything after this thread's link line, tell the user what and ask before
     continuing. Otherwise re-add this thread's `active-coordinators.md` line if it is gone,
     log `step 6 | handoff: continued here (user) | head <sha> |` and go to step 7.

## 7. Implement

**Checkout.** Confirm the primary clone is the resolved repo
(`git -C <primary> remote get-url origin` names `<owner>/<repo>`), or ask. Then
`git -C <primary> fetch origin` and create the run's ONE worktree:
`git -C <primary> worktree add <path> -b <docKey lowercase>/main origin/<default>`. `<path>`
follows the coordinator home's worktree rules when it has them; otherwise it is a sibling of
the primary clone, `<primary>/../<repo>-<docKey lowercase>`. When this run's Run log already
records the worktree and branch, reuse them only after **Worktree identity** passes. Otherwise,
if the branch exists locally or on origin, stop: it is reused only through **Start over**'s
reconciliation (Resume), which then checks it out in place of `-b`. Log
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
artifacts. Confirm every ledger task is terminal (`task_status`, no `hasPendingChildRuns`)
before steps 8-10 touch the worktree. If it stopped for a scope or AC change, apply
**Freshness rules**. If it returned a deviation, resolve it as step 8's **Plan conformance**
item 4 says before anything else runs. If it stopped because routing picked a Prohibited playbook, log
`step 7 | routing picked <playbook>, stopped | head <sha> |` and ask: re-invoke naming the
plan's suggested playbook (Recommended), or pause.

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

**Step 7 prompt.** Fill every field with absolute paths and paste it as the invocation's
argument.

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
Repo rules: <quoted from step 0, item 6>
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
<Closes/Refs lines per Ticket references>, <the Jira issue URL>, deferred and unverified
AC, skipped steps. Commit copies of the docs above as docs/specs/<docKey>-requirements.md,
docs/specs/<docKey>-plan.md and, when Amendments is not none,
docs/specs/<docKey>-amendments.md<, unless: the repo rule that says otherwise>.
Review: tier <tier>. Run <reviewers> on the actual diff and report each verdict with the
head SHA it covered.
CI: get checks green with bounded fixes (2 attempts per failure). No babysit drive mode.
Limits: never merge or mark the PR ready; never force-push; never run shipping,
autopilot-full, autopilot-stack, autonomous-run, worktree-cleanup or orchestrate: if
routing picks one, stop and ask before running it; each ticket or issue comment or edit
needs the user's live yes (this overrides "just do it"); never write anything under
<handoffs_dir>/; before each commit, each push and each PR write, check that
<handoffs_dir>/<docKey>/owner.lock/owner still names thread <threadId> generation <n>, and
if it does not, stop and return; if scope or an AC must change, stop and return. Stay
inside each slice's Files and Tests paths in plan.md and the paths Amendments allows for
it. A file outside them, or behaviour the plan does not name, is a deviation: do not make
it; stop and return it (path or behaviour, slice, why it seems needed). Restoring a path
to its base content because the fix round asks for that revert is not a deviation. This
overrides poteto-mode's "make any choice you can undo". Before any step known to raise an
approval prompt (a hook or permission rule that answers ask, such as a terraform/tofu
apply or destroy), do not run it: stop and return the gate and the exact command, since a
prompt in a helper stalls unseen. Put these limits in every helper brief.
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

## 8. Review by tier

**Plan conformance** runs first, before the tier reviewers, because a revert changes the diff
they would review. After `git -C <worktree> fetch origin`, take `<head>` = the PR head and
`<base>` = `git -C <worktree> merge-base origin/<default> <head>`. `<amendments>` is
`<handoffs_dir>/<docKey>/amendments.md` when it exists, otherwise `-`.
1. **Script** (no model): run
   `<conformance script> <handoffs_dir>/<docKey>/plan.md <amendments> <worktree> <base> <head>`,
   where `<conformance script>` is `<pstack-intake path>` with `skills/pstack-intake/SKILL.md`
   replaced by `scripts/plan-conformance.sh`. Its first line is the verdict
   (`plan-conformance: PASS|FAIL <n> deviations @<sha>`); exit 2 is a usage error to fix, never
   a pass.
2. **Cold reviewer:** one `delegate_task`, report only, pre-dispatch record, medium effort,
   on a target from another model family than the step 7 helpers. With no such target, the
   row is `BLOCKED: independent review`. It gets the Delegate contract with its
   `Requirements:` and `Active AC:` lines removed (this overrides "verbatim" for this delegate
   only), Permitted phase `plan-conformance review base..head`, and You may write `nothing,
   report only`. Its brief carries ONLY
   `plan.md`, `amendments.md` (when it exists) and the output of
   `git -C <worktree> diff <base>..<head> -- . ':(exclude)docs/specs/<docKey>-requirements.md' ':(exclude)docs/specs/<docKey>-plan.md' ':(exclude)docs/specs/<docKey>-amendments.md'`
   saved to a file outside the worktree and `<handoffs_dir>`; no worktree path. Never pass the
   requirements doc, the sketch or the chat, so it cannot argue drift into scope. It answers
   per slice: `matches`, `extra: <hunk, why it is not in the plan>` or `missing: <plan item
   not in the diff>`.
3. Record a `conformance` Chain artifacts row: base, head, the script's first line, the
   reviewer's verdict, and the amendments.md sha256 (first 12 hex) or `none`.
4. **Resolve.** Every FAIL line and every `extra` is a deviation; each is reverted or amended,
   never left. Ask ONE question per batch of deviations (**Controls**): revert (Recommended
   when the slice's AC are met without it) or amend. A coordinator's child sends
   `OWNER QUESTION: deviation` instead, since scope belongs to the owner.
   - **Revert:** a fix round (step 7) with new commits, never a force-push.
   - **Amend:** this thread appends `A-<n>: S<id> +<path or behaviour>: <why> (owner, <date>)`
     to `amendments.md`, written from the skeleton in [template.md](template.md) on the first
     approval. An `UNTAGGED` commit already pushed gets
     `A-<n>: commit <sha> Slice: <S<id>|docs>: <why> (owner, <date>)`, since history is never
     rewritten. Copy the file into the PR as `docs/specs/<docKey>-amendments.md` (a
     `Slice: docs` commit, step 10's **Doc copy** rule). An amendment that changes an AC is a
     requirements change: apply **Freshness rules**.
   - A `missing` item or `EMPTY_SLICE` is unbuilt plan work: a fix round builds it, unless the
     owner drops it, which is a requirements change.
   - WARN lines (`CROSS_SLICE`, `UNTOUCHED`) are dispositioned like review findings: fixed or
     accepted with a reason. `REVERTED` marks an out-of-plan path a later commit undid; the
     script judges `OUT_OF_PLAN` on the endpoint diff, so a revert clears it. Record it as
     resolved by revert, with the commit it names.
   Then rerun the script, and the reviewer on the full `<base>..<head>` diff (a delta alone
   cannot show that every slice is built). The tier reviewers start
   once the script prints PASS and the reviewer reports no `extra` or `missing`.

Pick the tier from **Review tiers** on the actual diff
(`git -C <worktree> merge-base origin/<default> HEAD` to the PR head). For each reviewer the
tier requires, take poteto-mode's review row. Run that reviewer yourself on the PR diff
(Delegate contract, report only, pre-dispatch record) when its row is missing or does not
cover the PR head (**covers**, Freshness rules). Disposition every finding: fixed, accepted
with a reason, or deferred to a ticket (a live yes). Fixes go back through poteto-mode (step 7,
fix round); then a bounded re-review of the fix delta only. Record each review row with base
and head.

## 9. Verify AC

`git -C <worktree> fetch origin`; the worktree's HEAD must equal the PR head, otherwise stop
and ask. Run the repo checks once per verify pass. For each active AC, run the planned checks
its slice's Verification block maps to it, by its verification method; poteto-mode's evidence
is input, not proof. Record the result `verified / failed / unverified / not delivered`,
evidence (command plus one output line, or "user confirmed <date>" for manual), and head SHA in
the Verification table. A planned check that was not run, or was replaced, is reported as such
(with the replacement and why) and never silently passed. Post-merge AC are `unverified` with
the reason. Never edit an AC to make it pass; a mismatch is a requirements change. Record
`verify @<sha>`.

## 10. Ship (draft)

Read the PR back: `gh pr view <n> -R <owner>/<repo> --json url,isDraft,title,body,headRefName,baseRefName,headRefOid`.
Fix each gap in this thread (no extra yes, **Controls**), and record `isDraft`:
- **Draft:** not a draft: `gh pr ready <n> -R <owner>/<repo> --undo`. Head not
  `<docKey lowercase>/main`, base not `<default>`, or a second PR from this run: stop and ask.
- **Doc copy:** `docs/specs/<docKey>-requirements.md`, `docs/specs/<docKey>-plan.md` and,
  when `amendments.md` exists, `docs/specs/<docKey>-amendments.md` must be at the PR head and
  match the handoff copies, unless the repo's own rules say otherwise. Missing or stale: copy
  them from `<handoffs_dir>/<docKey>/`, commit in the worktree with the trailer `Slice: docs`
  and push (fast-forward). The copy is a
  snapshot taken at PR time; the handoff doc stays authoritative.
- **Body:** lists deferred and unverified AC and every skipped step.

**Ticket references (required).** Fix the title and body when a reference is missing:
- GitHub: one line per issue the PR touches. `Closes owner/repo#N` when the PR delivers all of
  that issue's active AC. `Refs owner/repo#N` when it delivers part of them, or for a parent
  whose other sub-issues are still open. Always use the full `owner/repo#N` form.
- Jira: the key goes in the title. Put it after the conventional-commit prefix when the repo
  requires one, e.g. `feat(scope): PROJ-571 add export`. The body links the issue URL. For a
  large Jira item, the GitHub parent and each sub-issue (step 6, item 4) also get `Closes` /
  `Refs` lines by the GitHub rule above.

CI is bounded: wait for checks. On red run `t3-pstack:fix-ci` (Delegate contract: fix CI
only; it may push the PR branch only, fast-forward; each commit ends with the trailer
`Slice: S<id>` of the slice whose files it fixes, or `Slice: docs`), then apply **Freshness rules**: re-run 8
(review bounded on the delta, conformance in full) and 9. Stop when checks are green or a human blocker is named. Do not
use the `babysit` playbook's drive mode.

## 11. Close-out

Blocked until a review row, a verify row and a conformance row (script PASS, reviewer
`matches` for every slice) all cover the current PR head
(`gh pr view <n> -R <owner>/<repo> --json headRefOid`), judged with **covers** (Freshness
rules) after `git -C <worktree> fetch origin`. A row that fails the ancestor check needs a full
re-review (step 8) and verify (step 9); one that fails only the range check needs the delta.
A conformance row always reruns in full (step 8, **Plan conformance**).

Then offer these in ONE multi-select question (**Controls**), each option skippable: mark the PR ready; once it is ready and CI is green, merge it (live
yes; only when step 3 recorded that this session merges); a Jira transition; a final ticket
comment with the PR link. GitHub issues named on `Closes` lines (for a Jira item, its GitHub
parent and sub-issues) close when the PR merges, so do not close them by hand. Repeat deferred
and unverified AC. Set Status Delivered (all active AC verified) or Partial in the handoff doc.
End with a one-line offer of `t3-pstack:reflect`; its backlog filing stays under the Delegate
contract: ask before any write. A successful merge through the merge offer goes straight into
step 12, in the same turn, once Status is set.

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
   - **Running:** its task's `task_status` is not terminal, or shows `hasPendingChildRuns`.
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
9. Remove this thread's line from `<handoffs_dir>/active-coordinators.md`, unless a kept entry
   is still running (step 12 reruns for it later). Leave this thread pinned unless the user
   says otherwise.
10. Log `<date time> | step 12 | cleanup | head <default branch sha> | removed <paths>; kept <paths and reasons>`
   in the handoff doc's Run log, and report the same list to the user, with any thread links
   `t3-delete-thread` could not delete.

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

Every Chain artifacts row records base and head SHAs. A review, verify or conformance row **covers** HEAD
when its head equals HEAD, or `git merge-base --is-ancestor <rowHead> HEAD` holds AND every
commit in `rowHead..HEAD` touches only the doc copies `docs/specs/<docKey>-requirements.md`,
`-plan.md` and `-amendments.md` (exact names; doc-only commits
never invalidate) and none of them is a merge. Check the range with
`git log --no-renames --format= --name-only <rowHead>..HEAD` (`--no-renames` lists a rename's
source too, so a file renamed onto a doc-copy name fails), and check that
`git rev-list --merges <rowHead>..HEAD` prints nothing: `git log` lists no paths for a merge,
so any merge fails the range check. Run
the ancestor check first: when it fails, the range check never runs and the row needs a full
re-review. Use this one predicate wherever a row's coverage is judged (steps 8 and 11,
Resume). The plan pass covers `plan.md` only while its sha256 matches the recorded one. A
conformance row also needs the current `amendments.md` sha256 (or its absence) to match the
recorded one: a new amendment changes what the script accepts, so the row reruns.

- Any other commit after a review, verify or conformance row (fix, CI fix, rebase, squash)
  invalidates it, whether or not the row head is an ancestor. Review reruns bounded on the
  delta `rowHead..HEAD`; verify reruns on HEAD; conformance reruns the script and the cold
  reviewer on the full `<base>..HEAD` range. Resume at the earliest invalidated stage and log a
  `freshness` line.
- A row head that is not an ancestor of HEAD is reported "not on branch", never a "behind"
  count, and needs a fresh full review, not a delta. Otherwise report "N commits behind HEAD".
- Apply this check on resume and after every tree change in the current run.
- Marking ready, transitioning Jira, or closing the issue is blocked until a review row, a
  verify row and a passing conformance row all cover the current PR head.
- A requirements change (refetch diff, user edit, AC mismatch, poteto-mode stopping for scope)
  reopens the affected checklist rows and invalidates the plan, tickets, and every later row
  for the affected AC. Past step 7, first cancel poteto-mode's running helpers (`task_cancel`
  each recorded or reported task) and confirm each with `task_status` (terminal, no
  `hasPendingChildRuns`); log `freshness | helpers cancelled: <task ids> | head <sha> |`.
  Then this thread updates the doc (Status Draft until the user OKs again, step 3 for the
  affected rows), reruns **Sub-issues** (step 6, item 4) against the sub-issues that already
  exist, the plan pass and Approval, and re-invokes poteto-mode with consolidated scope (step
  7; **Delivery choice** picks its Delivery line). Commits already on the branch are amended or reverted with new commits,
  never force-pushed.

## Resume

The handoff doc `<handoffs_dir>/<docKey>/requirements.md` is authoritative for scope,
approvals, and stage eligibility. Read it first. Use the paths in its Config section; when one
differs from what step 0 resolved, stop and ask which holds.

Resume runs step 0 first: pin and register this thread, and check `gh`.

**Takeover.** Every Resume then takes the **Owner lock** before it writes anything.
- **Already held:** `<lock>/owner` names this thread and its generation: continue.
- **Pending handoff:** the Run log's last step-6 line is
  `step 6 | handoff: launching fresh thread` (no link yet), or
  `step 6 | handoff: fresh thread <link>` naming this thread. The old thread releases the lock
  after logging the link, so **Claim** it, retrying a failed `mkdir` up to 10 times about 30
  seconds apart: T3 has no sleep tool, so between tries call `t3_thread_wait` on the old
  thread when that tool is listed, otherwise retry between your own steps. Still failing
  after the 10th try: apply **Stale lock**, which stops on a live owner and otherwise asks
  before anything moves. A link line naming another thread: stop and ask.
- **Otherwise:** **Claim**; on a failed claim apply **Stale lock**.

Once the claim succeeds, log `resume | takeover from <old link> gen <n> | head <sha> |` when
another thread held the run before, and remove that thread's line from
`<handoffs_dir>/active-coordinators.md` (step 0 registered this one); after a pending-handoff
takeover, mark it `forwarding to <this thread's link>` instead, and remove it at close-out. After a pending-handoff
takeover, run the gap check in `dev-workflow:coordinate-threads` "Resuming" step 5 before any other
action: the old thread already re-pointed the helpers `handoff.md` lists (step 6),
so re-send "Coordinator moved" only to a helper whose re-point the Run log, `handoff.md` or the
old thread shows failed or never went out. Record helper ACKs and close out the old thread as
"Resuming" step 5 says, ticking the `new:` lines of the `handoff.md` checklist as each completes.

1. Refetch the ticket and its Equivalents; diff against `<handoffs_dir>/<docKey>/snapshot.md`.
   On a diff, apply **Freshness rules** and rewrite the snapshot. If the snapshot file is missing,
   invalidate every scope-dependent stage (plan, tickets, later rows) rather than inferring an
   AC-specific diff. On a failed refetch, hold and ask for a waiver;
   continue only after logging `freshness waived (user) @<date>`.
2. Past step 7, or when the prior run was another thread or was paused, run poteto-mode's
   `session-pickup` playbook to reconstruct operational facts only (worktree, branch, running
   or interrupted helpers, pause note), reading the dispatch ledger from the Run log's
   `dispatch` lines. It returns here before any execution; its "route to playbook" step is
   replaced by this resume. Before anything reuses the recorded worktree, run **Worktree
   identity** (step 7) on it.
3. Print ONE status block: run branch @ short SHA (`origin/<default>` before step 7); Status;
   plan path and approval; ticket ids; each Chain artifacts row with "N commits behind HEAD"
   or "not on branch"; the conformance row's script line, reviewer verdict and amendment ids
   (or "none"); Verify; PR number, head, isDraft, checks; past step 7, each recorded
   helper's task id and `task_status`.
4. "Suggested next": step 12 when the PR is merged; otherwise the earliest invalidated or
   unrecorded stage. When the last stage is the step 6 handoff (`handoff.md` present, approval
   logged), that is step 7 from **Checkout**; item 7 of step 6 is not rerun. Ask ONE question:
   the suggestion (Recommended), start over, or jump to a named step.

**Start over.** Start over holds the **Owner lock** from start to finish and never moves
`owner.lock`. A thread that does not hold it first claims it (**Claim**, then **Stale lock**
on a failed claim). Then archive the run files: move everything in
`<handoffs_dir>/<docKey>/` except `owner.lock` into a new `<handoffs_dir>/<docKey>.old-<YYYYMMDD>/`
(when that exists, add `-2`, `-3`, ... until `test -e` fails). The lock stays, so this
thread keeps holding it through the reconciliation below and the new step 1. List what
the old run left: the run branch, locally and on origin
(`git -C <primary> ls-remote --heads origin '<docKey lowercase>/main'`), its worktree
(`git -C <primary> worktree list --porcelain`), the PR
(`gh pr list -R <owner>/<repo> --head <docKey lowercase>/main`) and the sub-issues (and a Jira
item's GitHub parent) from the old doc's Chain artifacts. Ask about each, one question at a
time: reuse it (a worktree only after **Worktree identity**, step 7; record it in the new
doc's Run log once step 1 has written it) or close it (a live yes; a worktree only with `git worktree remove`, never
`--force`; a remote branch only with `--force-with-lease=<b>:<tip>`). Then start at step 1
as a first entry.

Resume only chooses where to continue; it never marks a gate passed. An interrupted
poteto-mode run is not trusted: `task_cancel` each recorded helper that is not terminal,
confirm with `task_status`, and re-invoke poteto-mode (step 7; **Delivery choice** picks its
Delivery line) with consolidated scope. Its commits stay on the branch as unreviewed input that the new run reviews and
verifies like its own.

**Pausing.** When the user asks to pause, append the checkpoint line first:
`<date time> | pause | step <n> checkpoint | head <sha> | worktree <path> note <path> agents <ids>`.
Past step 7, run poteto-mode's `pause-safely` playbook in `<worktree>`; it cancels helpers,
commits WIP on the run branch and writes the note. Tell it to end the WIP commit with the
trailer `Slice: S<id>` of the slice in progress. After it returns, append
`<date time> | pause | wip committed | head <wip sha> | note <path>`.

## Cancel

On "cancel": stop. A thread that does not hold the **Owner lock** claims it first
(**Takeover**, Resume). Cancel every recorded poteto-mode helper and delegate, and any task this thread started
that the Run log does not list yet, with `task_cancel`, and confirm
each with `task_status` (terminal, no `hasPendingChildRuns`). Set Status Cancelled in the
handoff doc and log
`<date time> | cancel | cancelled at step <n> | head <sha> | dirty: <paths or none>`, with
`git -C <worktree> status --porcelain` for the paths. Remove this thread's line from
`<handoffs_dir>/active-coordinators.md`. Offer, each with Skip, to close any draft PR, to close
the open sub-issues (and a Jira item's GitHub parent), and to comment on the ticket. Report
what was written. Say "nothing is pending" only when every helper is confirmed terminal;
otherwise name the pending work. **Release** the lock last, after every write above. A Cancelled doc is never revived silently: resume asks
explicitly (revive it, resetting Status to Draft and logging it, or start over). Reviving
applies the same reconciliation as **Start over** to the existing run branch, worktree, PR and
sub-issues, without renaming the directory.

## Codex adaptation notes

- Skill syntax is `$t3-pstack:<name>` (`t3-pstack:poteto-help`).
- Codex discovers user skills in `~/.agents/skills/`; this skill is not visible there until
  linked into that directory.
- Use the question tool if the harness has one, otherwise one question in prose per message.

See [scenarios.md](scenarios.md) for the behaviour this procedure must produce.
