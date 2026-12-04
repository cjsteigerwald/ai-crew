---
name: coordinate-threads
description: Coordinate parallel worker threads from the coordinator home in T3 Code. Covers preflight, launching child tasks or threads, the worker brief, children waking the coordinator with `t3_thread_send`, answering workers, review calibration, and cleanup of each finished child and its worktree. Use when this session hands work to T3 child tasks or threads (several jobs, or one long job run in stages), when resuming a coordinator from a handoff, or to clean up after workers.
---

# Coordinate threads

This session is the **coordinator**: it briefs workers, answers them, checks their claims and closes out. This skill holds the T3- and workspace-specific parts. The general rules live elsewhere, so load them too:

- `sdlc-process:orchestrator`, if your workspace provides it: briefs grounded in skills, write fences, verifying every self-report.
- `dev-workflow:orchestrating-pieces`: the other route, `claude --bg` piece agents for a ticket's published issues, merged into one branch. Use it instead of this skill when the user picks that route.
- `dev-workflow:review-policy`, and the review tiers in your user `CLAUDE.md` when it defines them.
- `start-cross-repo-task`, if your workspace provides it: picking repos, read-only gates and per-repo instructions. Run it first when workers change repos other than the coordinator home.
- `add-repo`, if your workspace provides it: when a worker adds a repo to the workspace index.

**Paths.** Resolve these once from crew config: `source "${CLAUDE_PLUGIN_ROOT}/lib/crew-config.sh"`, then `crew_config_get <key>`, and expand a leading `~`. If the library or a key is missing, stop and say so. Check each value exactly as returned, before expanding `~` or any trimming: it is invalid when it is empty or has leading or trailing whitespace. Then remove any trailing `/`; the rest is invalid when it does not start with `/` or `~/`, its last component (the text after its final `/`) is `.` or `..`, or it resolves to `/`. So `/abs/path/` is valid, while `/`, `//`, `~/`, `/.`, `/tmp/..` and `~/.` are invalid. On an invalid value, stop and say which key is invalid and what it holds; never fall back to the default. Below, `<key>` means the resolved absolute path; put only absolute paths in briefs and handoffs, since workers may not have `CLAUDE_PLUGIN_ROOT`.

| Key | Default |
|---|---|
| `workspace_root` | `~/repos/work` |
| `coordinator_home` | `~/repos/work/home` |
| `handoffs_dir` | `~/repos/work/handoffs` |
| `t3_worktrees_dir` | `~/.t3/worktrees` |

## Role

The coordinator's context has to last the whole job, so it stays lean. Apply the **context test** to every action: if it would bring repo content, logs or command output into this thread, a worker does it. That covers reading code, digging through logs, diagnosis, every repo edit and PR except the shared files in section 2, and starting a deploy whose output needs reading.

The coordinator keeps: talking to the user and relaying decisions, cheap status checks (`gh run view --json status`, `gh pr checks`, `task_status`), re-running one check to verify a worker's claim when its result is a status or pass/fail line (a check that prints logs or file contents goes to a worker), merging a PR the user approved once CI is green, the shared files in section 2, close-out, and handoffs and memory.

The crew-gates `coordinator-gate` hook enforces this once the skill loads, and tells you what it blocked. Hand that action to a worker. Only the user can lift it, for one turn, with a line of their own. Without the crew-gates plugin, nothing enforces this role; hold to it yourself.

## 1. Preflight

Finish all four before the first launch.

1. **Pin this thread first**: a coordinator's very first action, whatever its input (a new task, "continue <slug>", a handoff brief), before it reads anything but this skill, is `t3_thread_organize` with action `pin` and no `threadId`, so the user can always find the coordinator. It stays pinned through close-out unless the user says otherwise, or until a handoff ("Resuming" step 5) unpins it. Also append this thread's link `t3-thread://v1/<threadId>` (the ID is `currentThreadId` in any `t3_thread_list` result) and the date to `<handoffs_dir>/active-coordinators.md` (create it if missing), so a thread tidy (`tidy-threads`, if your workspace provides it) never archives an active coordinator.
2. **Ask the user**, in one message:
   - **Scope**: which repos and what each worker delivers.
   - **Ownership** of each repo: read-only, another team's (ask before changing) or ours. Take it from the user or, when `<coordinator_home>` has one, its repo index entry. An overlay existing says nothing about ownership.
   - **Delivery**: one PR per worker or a combined PR, and who merges.
3. **Credentials.** From a worktree under `<t3_worktrees_dir>` (this thread's own, when it has one), run `git ls-remote <remote-url> HEAD` for each repo. If your workspace provides a credential helper that picks the GitHub account by repo owner (such as `git-credential-github`), test each owner, and report only the account's username, taken from the helper's owner mapping. Never print or pipe `git credential … get` output: it carries the token.
4. **Pull main.** Fast-forward the local default branch of every repo involved. `delegate_task` children start from the local commit, not origin; `t3_thread_launch` threads start from origin only with `startFromOrigin: true`.

## 2. Launch

Pick the worker by the shape of the job:

- **One-shot job** (open a PR, find a cause): `delegate_task` with `isolation: "worktree"`. It wakes this session when it finishes and stays out of the user's inbox. Keep each `taskId`. A child that stops on a question ends its run, so answer with a new `delegate_task` call that restates the brief, its findings and your answer. Its brief carries this thread's ID too (section 3), but it reports in its final message, not with `t3_thread_send`: its finish already wakes this session, and a send would start a second turn here.
- **Staged job** that stops for approvals or decisions, or a thread the user asks to watch: `t3_thread_launch` with a worktree `workspaceStrategy` including `startFromOrigin: true` (`start-cross-repo-task` step 4 gives it, if your workspace provides that skill). It keeps its context between turns: send answers with `t3_thread_send`, and only answers, since a message restarts an idle thread. It wakes this session itself: its brief (section 3) has it `t3_thread_send` each `OWNER QUESTION:` and its `DONE:` to this thread, and a send to an idle thread starts a turn here, so this session can end its turn instead of polling. Fallback, for a child that ends a turn without sending (it crashed or ignored the brief): before ending a turn while any `t3_thread_launch` child is running and none of its PRs is watched, schedule a `CronCreate` check about every 10 minutes that `t3_thread_read`s each child that went idle since it last reported, and flags any child whose `pendingRequestCount` is above 0, and delete that check once no such child remains. Watch each child's PR (`watch_pull_request`) once it opens. Block on `t3_thread_wait` instead only when the user is waiting in this turn on one child's answer. It lands in the user's inbox at every turn end, so snooze it with `t3_thread_organize` and check the snooze held.
- **One worktree per task.** Workers never share a checkout.
- **Register each worker** in `<handoffs_dir>/active-coordinators.md`, on a line under this coordinator's, as its thread link or `taskId`, so a thread tidy never archives a worker between rounds. Remove the line when section 6 says to: when a no-PR child is done, or after a child's PR merges.
- **Keep a worker record**: one table, one row per running child, in your notes and in the handoff file once one exists. Update a row at each `DONE:`, `OWNER QUESTION:` or relay (section 4 reads context use then too). A handoff ("Resuming") copies it, so the retiring coordinator can re-point each `t3_thread_launch` child and the new one can re-send on a gap.

  | Worker (thread link and ID, or `taskId`) | Task | Phase | Waiting on | PRs | Last relayed (to or from) | Context |
  |---|---|---|---|---|---|---|
- Files every worker would touch, such as `AGENTS.md` and `README.md` in the coordinator home, belong to the coordinator. Workers report the change they need; the coordinator makes it in its own PR, from its own worktree.

The user answers only in this thread and never deals with a child thread. Section 4 decides which worker questions go to the user; relay those verbatim with the worker's recommendation, and send the answer back to the child (`t3_thread_send`, or for a one-shot job a new `delegate_task`).

## 3. The brief

Every brief contains:

- The goal, the files in scope, and the shared files reserved for the coordinator.
- The coordinator's memories that bear on the task, quoted. A worker may run in another project, where they don't load.
- **Coordinator**: `Coordinator threadId: <this thread's ID>` (the ID is `currentThreadId` in any `t3_thread_list` result), and for a `t3_thread_launch` worker: "The user talks only to the coordinator; never ask the user anything in this thread. When you need an owner decision, or when you finish, call `t3_thread_send` (load it with ToolSearch if deferred) with that threadId, mode `queue`, and a message whose first line starts `OWNER QUESTION:` (the question, 2-3 options, recommendation first) or `DONE:`. Then end your turn. Stop at each approval point the same way. Before any step known to raise an approval prompt (a hook or permission rule that answers `ask`, such as a terraform/tofu apply or destroy), send that `OWNER QUESTION:` first, naming the gate and the exact command, and end your turn: a prompt in this thread stalls it unseen. Run the step only after the coordinator relays the owner's yes, and say the owner must then approve the prompt in this thread. If a later message from the coordinator names a new coordinator threadId, send every future `OWNER QUESTION:` or `DONE:` to that ID instead; the newest message wins over this brief. Reply to that message right away: `t3_thread_send` to the new ID, mode `queue`, message `ACK coordinator moved`." A `delegate_task` worker starts its final message with the same `OWNER QUESTION:` or `DONE:` first line instead of sending it.
- **Reporting**: "`DONE:` carries the branch, SHA, PR URL, the review run with the lane and model of each subagent, test results and `Open decisions:`." For a worker with a plan (a `dev-workflow:pstack-intake` child), add: "`DONE:` also carries `Plan conformance: <script line>; reviewer <verdict> @<head>; amendments <A-ids or none>`, then `Conformance args: <plan.md> <amendments.md or -> <worktree>`, as step 8 ran it. At a terminal stop (its step 0) other than its step 12 completion, `DONE:` is instead `DONE: terminal stop: <reason>` with `Plan conformance: n/a (terminal stop)`, and the PR URL and state when it has a PR; step 12 completion after merge is a delivery and reports a normal `DONE:` with both lines (or, when no step 11 row covers the merged head, `Plan conformance: none (merged at <sha> without a step 11 row)` with `Conformance args:` for that head)."
- `ledger: <absolute worktree path>` on its own line, so the worker's `codex-adversary` dispatch passes the review-ledger gate first time.
- The review tier for the change (section 5).
- "Do not merge."

## 4. While workers run

- **Pending prompts.** A child with `pendingRequestCount` above 0 (in `t3_thread_list` or `t3_thread_read`) is stalled on an approval prompt it cannot relay. Bring it to the user at once, with the child's thread link and the pending command.
- **Answer** an `OWNER QUESTION:` from context you already hold, and send the answer back. Take to the user only facts and decisions only they have: ownership, scope (always relay an `OWNER QUESTION: deviation`), merge order, anything outward-facing.
- **Batch** what one worker found for another (glossary terms, repo-map edges from an audit) into one message, so the receiver runs one review round.
- **Context budget.** At each `DONE:`, `OWNER QUESTION:` or relay, read this thread's context use and each running `t3_thread_launch` child's. The budget is a fraction of the thread's window: hand off once `usedTokens` reaches that fraction of `maxTokens`, 20% by default (200K on a 1M window), or the fraction your user instructions or memory set (a budget they give as a token count applies as that count). T3 exposes no tool for context use, so query its state DB read-only, never read-write (the schema is internal to T3 and may change):
  ```
  sqlite3 -readonly "file:$HOME/.t3/userdata/statev2.sqlite?mode=ro" "select json_extract(payload_json,'$.contextUsage.usedTokens'), json_extract(payload_json,'$.contextUsage.maxTokens') from orchestration_v2_projection_provider_threads where thread_id='<threadId>' and json_extract(payload_json,'$.contextUsage') is not null order by updated_at desc limit 1;"
  ```
  This thread's ID is `currentThreadId` in any `t3_thread_list` result. If the query fails or returns nothing, use the last usage entry in that thread's session transcript; it carries no `maxTokens`, so measure it against the budget directly when that is a token count, against the fraction of the model's context window when you know it, and otherwise tell the owner. If no reading is available at all, tell the owner which thread could not be read. When this thread is over budget, hand off by the "Resuming" protocol. When a child is over budget, tell it (`t3_thread_send`, mode `queue`) to finish its current step, then write a worker handoff and continue in a fresh thread, with its first `t3_thread_send` here naming the fresh threadId; update its worker record to the fresh thread. Record the readings in the handoff checklist's `Context at handoff` line.
- **Verify** before acting on a claim: re-run its pass/fail check yourself, or have a worker read the file on the default branch (`git show origin/<default>:<path>` after a fetch), since a local clone may sit on a feature branch.
- **Explain** to the user what a script or file does, from a worker's report, before you propose a change to it.
- **Confirm** a vague instruction with the user before acting on a guess.
- **On `DONE:`**, verify its claims (above), relay the result to the user in this thread, then clean the child up (section 6). Check first for a `dev-workflow:pstack-intake` child's terminal stop, `DONE: terminal stop: <reason>` with `Plan conformance: n/a (terminal stop)`, and verify it before you exempt it. Here the **docKey** is the child's pstack-intake run key, which names its `<handoffs_dir>/<docKey>/` directory and `<docKey lowercase>/main` branch: a Jira key as given (`PROJ-571`), or `<owner>-<repo>-<N>` for GitHub issue `owner/repo#N` (pstack-intake `stages/intake.md` step 1). It is known when the brief or the `DONE:` names the ticket. `<owner>/<repo>` is the repository in the PR URL (`https://github.com/<owner>/<repo>/pull/<N>`), or, with no PR named, the code repo the run pushes to: the repo the brief names for code, else the GitHub issue's repo (`stages/intake.md` step 1). With no PR named and both the docKey and that repo known, first run `gh pr list -R <owner>/<repo> --head <docKey lowercase>/main --state all --json number,state,isDraft`: a PR it lists is handled by its state as a named PR, below. When that list call fails, relay the stop to the owner as not accepted. With no PR named or listed by a successful lookup, or with no PR named and the docKey or repo unknown (no lookup runs; say the lookup was skipped), accept the stop: relay it and its reason to the user, don't send it back and don't restart its work, skip the conformance check below, and section 6 cleans it up as a no-PR child. When it names a PR, read the PR's state yourself (`gh pr view <PR URL> --json state,isDraft,headRefOid`, or the T3 `pull_request_read` tool), never the child's word. When that read fails (wrong account, private fork, bad URL), relay the stop to the owner as not accepted and never fall back to the child's stated state. Otherwise: an open non-draft PR, or a `MERGED` PR whose `headRefOid` has no `plan-conformance: PASS 0 deviations @<head>` you already got for this child, is a delivery, so treat the message as a normal `DONE:` and apply the conformance gate below (send it back for the `Plan conformance:` and `Conformance args:` lines). An open draft or a `CLOSED` PR from a stopped run is an unaccepted delivery: relay the stop, its reason and the PR to the owner as not accepted, never mark it accepted or done, don't restart its work, and clean it up by the PR's state (section 6: PR open, or Closed unmerged). A `MERGED` PR with that prior PASS on its head is accepted and cleaned up as PR merged; so is a normal `DONE:` naming a `MERGED` PR whose `headRefOid` has that prior PASS: don't rerun the script. Otherwise, a child you briefed to run `dev-workflow:pstack-intake` whose `DONE:` lacks the `Plan conformance:` or `Conformance args:` line is not done: send it back. Otherwise take the range from the PR, not the child: `gh pr view <PR URL> --json headRefOid,baseRefName,state,mergeCommit` gives `<head>`. For an open PR, or a `MERGED` one whose head is not an ancestor of its base branch (a squash or rebase merge), `gh api repos/<owner>/<repo>/compare/<baseRefName>...<head> --jq .merge_base_commit.sha` gives `<base>`. For a `MERGED` PR whose head is an ancestor (a merge-commit merge), that merge base is `<head>` itself, an empty range that fails `EMPTY_SLICE`, so `<base>` is `git merge-base <mergeCommit.oid>^1 <head>`, from the merge commit's first parent. When `mergeCommit.oid` equals `<head>` (a fast-forward push to the base branch, which GitHub's merge buttons never do), that first parent is inside the run, so compute no base: relay it to the owner as not accepted. Test which applies in the clone `Conformance args:` names, after `git fetch origin`: `git merge-base --is-ancestor <head> origin/<baseRefName>` exits 0 for an ancestor, 1 for not; any other exit is an error: fetch once and retry, then relay to the owner as not accepted; never relay the result as done. Check that `plan.md`, and `amendments.md` unless it is `-`, sit in `<handoffs_dir>/<docKey>/`, then run `"${CLAUDE_PLUGIN_ROOT}/scripts/plan-conformance.sh" <Conformance args> <base> <head> | head -1` yourself. Anything but `plan-conformance: PASS 0 deviations @<head>` is not relayed as done: send the line back for the child to resolve under its step 8 **Plan conformance**. For a `MERGED` PR the child cannot amend it (it is merged), so relay the line to the owner as a post-merge deviation instead of sending it back, then clean the child up as PR merged (section 6).

## 5. Review calibration

Pick the tier from `dev-workflow:review-policy` (or your user `CLAUDE.md` review tiers, when it defines them), then size the run within it. The table never lowers that tier:

| Change | Review |
|---|---|
| Wiki or README-drift notes | One `fresh-verifier` pass plus a spot-check of its citations. One round only. |
| Skills, scripts, settings, agent-instruction files | Full chain: `fresh-verifier` and `codex-adversary` in one message. |
| A one-fact wording change the user supplied, in a file that tier rates Exempt or Routine | Self-check only. |

A `dev-workflow:pstack-intake` child runs its own **Review tiers** and may not run `fresh-verifier` or `codex-adversary`. Map, don't add: its review, verify and passing `conformance` Chain artifacts rows covering the PR head satisfy the Full chain (its `interrogate` panel is the adversarial pass, its cold conformance reviewer the independent verifier). A `BLOCKED: independent review` row does not.

## 6. When a child is done

Clean up each child as soon as its work is finished, not only at close-out.

A child is in one of four cases:

- **Done, no PR** (including a `dev-workflow:pstack-intake` `DONE: terminal stop:` that names no PR): once its `DONE:` is relayed, remove its worktree under the no-PR rule below, then finish the thread ("Then the thread").
- **Closed unmerged** (a PR whose `state` is `CLOSED`, such as a `dev-workflow:pstack-intake` **Cancel** that closed its draft; section 4 routes its terminal stop here): once the stop is relayed, never treat its commits as merged. Keep its branch, local and on origin, unless the owner says otherwise: its commits are not on the default branch. Remove its worktree only when `git -C <path> status --porcelain --ignored` lists nothing or only caches and its entry has no `locked` line, then `git worktree remove <path>` (never `--force`, never `rm -rf`); otherwise keep it and say why. Then finish the thread ("Then the thread"), as in the no-PR case.
- **Done, PR open but not merged**: when its `DONE:` is relayed, settle the thread with `t3_thread_organize`, action `settle`, and tell the owner "settled; ready to delete after PR #N merges". Deleting it earlier would leave no one to handle PR feedback. Keep its worktree, its branch and its line in `active-coordinators.md` until the PR merges; "Then the thread" does not apply yet.
- **PR merged**: remove its worktree and branch under the PR rule below, then finish the thread ("Then the thread").

Rules per case:

- **A child that opened a PR**: once the PR is `MERGED`, remove its worktrees and branches by the coordinator home's worktree rules when it has them (`dev-workflow:pstack-intake` step 12 applies a variant to an intake run's helpers, with an ancestor check and an atomic `update-ref`; don't borrow it here). Without them, this is the minimum, from the primary clone after `git fetch origin` and `gh pr view <n> --json state,headRefName,headRefOid,isCrossRepository`: remove a worktree only when the PR's `state` is `MERGED`, the worktree's HEAD equals `headRefOid`, `git -C <path> status --porcelain --ignored` lists nothing or only caches, and its `git worktree list --porcelain` entry has no `locked` line. Then `git worktree remove <path>` (never `--force`, never `rm -rf`) and `git branch -d <branch>` (`-D` only when the branch tip equals `headRefOid`). Delete the remote branch only with `git push --force-with-lease=<branch>:<headRefOid> origin :<branch>`, and never for a fork's branch (`isCrossRepository`).
- **A child with no PR** (research, a question): once its `DONE:` result is relayed to the user. Remove a worktree it made only when it is clean (as above) and has no unpushed commits: `git -C <path> rev-list @{u}..HEAD` (or `<default>..HEAD` when it has no upstream) exits 0 and prints nothing. Any error counts as unpushed; keep the worktree. Otherwise `git worktree remove <path>` and `git branch -d <branch>`.
- **Then the thread** (no-PR, closed-unmerged and merged cases only; a child whose PR is open is settled now and stays so): delete the child's thread with `t3-delete-thread <childThreadId>` (from the plugin's `bin/`; fallback `"${CLAUDE_PLUGIN_ROOT}/bin/t3-delete-thread"`) and tell the owner it was deleted, once the child's work is done (merged child: its worktree and branch cleanup is done; closed-unmerged child: its stop is relayed and its worktree removed or kept by that case's rule; no-PR child: its `DONE:` is relayed). The tool refuses a thread that is unsettled, running or has a pending request, so first settle it with `t3_thread_organize`, action `settle` (skip this for a thread already settled under the open-PR rule), and confirm it has gone idle (`t3_thread_read`, or `t3_thread_wait` on its run). A child that just sent `DONE:` may still be finishing its run. Then run the tool. If it refuses the thread as running while it has an active run, wait for idle and retry once. A `not-found` result means it is already gone: done, and do not settle it. **Pending children:** when the tool refuses with `running (status is waiting, has N pending background task(s))` while the thread has no active run, its own children hold it. List them (`t3_thread_list` with `includeSubagents`, or each `pendingBackgroundTasks[].childThreadId`). Idle is not finished. A child this coordinator briefed qualifies only when this section would clean it up (its `DONE:` relayed, and its PR merged, closed, or never opened). A child the held thread launched itself (its own `delegate_task` task or side chat) never reports here; it qualifies when it has no pending request and no open PR of its own (`gh pr list -R <owner>/<repo> --head <its branch> --state open` when it has a worktree). Either way it must also be idle with no active run (`t3_thread_wait` one that is running; never interrupt it). A child that is still working, awaits an owner decision or holds an open PR (such as a worker a handoff moved to a new coordinator) stays, and so does the parent: leave the parent settled and tell the owner which child holds it. When every child qualifies, settle and delete them deepest first. Deleting a child can wake the parent for one more run, so `t3_thread_wait` the parent until idle, settle it again, and retry the delete. Run this rule at most twice for one thread, then tell the owner which children still hold it. Never stop at "ready to delete now" while this rule can still delete a child. When the tool still fails for another reason or T3 is not local, leave it settled and tell the owner "ready to delete now". Deleting a thread also deletes its side chats and cancels their runs. Never archive a thread (an archived thread disappears from the owner's list). For a `delegate_task` child, confirm with `task_status` that it is no longer running. Remove its line from `<handoffs_dir>/active-coordinators.md`.

Keep anything that fails a check, and say why in the report to the user.

## 7. Close-out

1. **Merge** in dependency order, with the coordinator's shared-files PR last. Merge only when the user said who merges and it is this session.
2. **Clean up any child section 6 has not**, by the same rules. Leave the coordinator's own thread pinned. List in the final report what was kept and why, and any thread links `t3-delete-thread` could not delete.
3. **Deregister.** Remove this thread's line from `<handoffs_dir>/active-coordinators.md`.
4. **Resume memory.** If the session has a handoff, update it and its resume memory, as your user instructions describe when they define a handoff resume slug.

## Resuming

The first body line of a coordinator's handoff and resume memory is `Role: coordinator. Load dev-workflow:coordinate-threads first.` Then list each worker's thread link or `taskId`, branch, worktree path, PR URL and state, so a new round can restate its brief. A worker's handoff starts with `Role: worker for <coordinator thread link>`.

**Coordinator handoff protocol.** Every coordinator handoff runs these five steps in order, every time. Each running child still holds the old coordinator's threadId from its launch brief, so without them its `OWNER QUESTION:` and `DONE:` would go to the retired thread. The `<slug>` is the resume slug your user instructions define (session name, lowercased, spaces to hyphens), or the ticket key when they define none.

The **old** (retiring) coordinator does steps 1-4:

1. **Write the handoff note** at `<handoffs_dir>/<slug>.md`, starting with the role line above, then the **Handoff checklist** (template below) with one re-point line per running child. Tick each line in the note as its step completes, so a reader of the note alone sees what has and has not happened. The note always lists:
   - this (old) coordinator's thread ID and link, which step 5 waits on, reads, unpins and settles;
   - each running child, from the worker record (section 2): thread ID and link (or `taskId` for a `delegate_task` child), its task, its branch, worktree path and PR URL with state, and the last message relayed to or from it;
   - what to do when each child reports `DONE:`, including every owner pre-approval in force (for example "owner approved merging #N after fix X");
   - the owner rules in force, the queued work, and what is done.
2. **Save a resume memory** so "continue <slug>" in any session points to the handoff note, as your user instructions describe when they define a handoff resume slug.
3. **Launch the new coordinator** with `t3_thread_launch` in the coordinator home's T3 project, briefed with "continue <slug>", the handoff note's absolute path, `Old coordinator threadId: <this thread's ID>`, and this skill's `SKILL.md` absolute path. Right after the launch returns, pin the new thread: `t3_thread_organize`, action `pin`, with the new threadId, as section 1 pins a coordinator. When the launch fails, nothing has moved: this thread stays coordinator, keeps its line in `active-coordinators.md`, marks the launch line `launch failed: <error>` (so a reader of the note or the resume memory sees no takeover happened), skips step 4, and asks the owner whether to retry; a retry repeats step 3.
4. **Re-point every running child**, right after the launch returns the new threadId: `t3_thread_send`, mode `queue`, to each listed `t3_thread_launch` child, message "Coordinator moved: report to `<new threadId>`; send all future OWNER QUESTION:/DONE: there. Reply now to `<new threadId>` with `t3_thread_send`, mode `queue`, message `ACK coordinator moved`." This later message supersedes the ID in the child's brief. A `delegate_task` child cannot receive a send; its result lands in this thread. Tick each child's re-point line in the checklist with the send's result (`sent`, or the error). Last, tick `old: handoff done` and `t3_thread_send` the new threadId, mode `queue`, "Handoff complete: steps 1-4 done; see the checklist in <note path>." Then end the turn. From now on, when a late child message or `delegate_task` result wakes this thread, forward it to the new threadId with `t3_thread_send`, as `Forwarded from <old threadId>:` followed by the verbatim message, and take no other action.

The **new** coordinator does step 5 and finishes the protocol:

5. **Take over.** Before any other action, and ticking each `new:` line in the note's checklist as it completes:
   - Pin this thread as your very first action, before reading the handoff note or anything but this skill, even when step 3 already pinned it (a backstop, per section 1 step 1). Then register it in `<handoffs_dir>/active-coordinators.md` (its ID is `currentThreadId` in any `t3_thread_list` result). Mark the old thread's line `forwarding to <new thread link>` instead of removing it, so a thread tidy never archives the forwarder; remove it at close-out (below).
   - **Wait for the old side.** The old coordinator may still be pinning or re-pointing. Before the gap check, re-sends or close-out, confirm `old: handoff done` is ticked in the note or the "Handoff complete" message has arrived. If neither, `t3_thread_wait` on the old thread until its turn ends, then re-read the note. A re-point line still unticked once the old thread is idle counts as never sent.
   - **Gap check.** `t3_thread_read` the old coordinator thread, newest first, for any `OWNER QUESTION:`, `DONE:` or `delegate_task` result a child sent after the handoff note was written, and relay or handle each one as section 4 and section 6 say. Skip any report already received as a forward; a forward of a report this check already handled is ignored, so each report is handled once.
   - **Re-send only on a gap.** The old coordinator already re-pointed the children. Send "Coordinator moved" again only to a child whose re-point the handoff note or the old thread shows failed or never went out. A duplicate carries the same ID and is harmless.
   - **Record ACKs.** Each `ACK coordinator moved` a child sends here ticks that child's ACK line in the checklist; so does any other message it sends here. When a child's next run finishes (it goes idle, as the section 2 checks see) with no ACK or message here, re-send "Coordinator moved" to it once, mark its ACK line `re-sent`, and tell the owner which child has not ACKed (then mark it `owner told`).
   - Tell the owner, briefly, that this thread has taken over and what is pending.
   - **Close out the old thread.** Unpin it first (`t3_thread_organize`, action `unpin`, with the old threadId), so only the live coordinator stays pinned. Then settle it with `t3_thread_organize`, action `settle`. Never archive it. While a child may still send to the old thread, that thread still forwards: settling does not stop forwarding, but deleting would, so tell the owner it will be deleted once drained. If a send to the settled old thread fails to wake it (no forward arrives), read it with `t3_thread_read` during the drain check instead. The old thread is **drained** when every `t3_thread_launch` child has sent `ACK coordinator moved` or at least one other message to this thread, `task_status` shows no `delegate_task` child still running, and a final `t3_thread_read` of the old thread, taken after both hold and while it is idle, shows every report it received either forwarded here or handled by the gap check (handle any it missed now). An acknowledgement alone does not prove an earlier report to the old thread was forwarded, so the final read is required. Until drained, it stays settled and its `active-coordinators.md` line stays: tell the owner "ready to delete once every child has reported here". Once drained (the old thread is already settled and idle by then), remove its line and delete it with `t3-delete-thread <oldThreadId>` (this also deletes its side chats), run from this new thread (the tool refuses the caller's own thread); tell the owner it was deleted. When it refuses the old thread for pending background tasks, apply **Pending children** (section 6, "Then the thread"). When the tool fails for another reason or T3 is not local, tell the owner "ready to delete now".

**Handoff checklist template.** Copy it into the note right after the role line; keep its lines in step with steps 1-5 above when either changes.

```markdown
## Handoff checklist

Old coordinator: <old thread link>
Context at handoff (section 4): <thread link>: <usedTokens>/<maxTokens> or <unread: reason> (this thread and each running child)

- [ ] old: note written (step 1)
- [ ] old: resume memory saved: "continue <slug>" (step 2)
- [ ] old: new coordinator launched: <new thread link | launch failed: error> (step 3)
- [ ] old: new coordinator pinned (step 3)
- [ ] old: re-pointed <child thread link>: <sent | error> (step 4; one line per running t3_thread_launch child)
- [ ] old: handoff done; "Handoff complete" sent to the new coordinator (step 4)
- [ ] new: pinned (step 5 backstop) and registered in active-coordinators.md; old line marked forwarding
- [ ] new: old side confirmed done (or old thread idle) before the gap check
- [ ] new: gap check of the old thread done; anything unhandled relayed or handled
- [ ] new: re-sent "Coordinator moved" where a re-point failed or never went out (or: none needed)
- [ ] new: ACK from <child thread link>: <acked | re-sent | owner told> (one line per running t3_thread_launch child)
- [ ] new: owner told of the takeover and what is pending
- [ ] new: old thread unpinned, then settled
- [ ] new: owner told the old thread will be deleted once drained
- [ ] new: old thread drained; its active-coordinators.md line removed; deleted with `t3-delete-thread`, after **Pending children** (section 6) if it refused for pending tasks (or owner told "ready to delete now" if it failed otherwise)
```

**Fallbacks still apply.** A re-point can be missed, so the `CronCreate` check and `watch_pull_request` in section 2 stay in force for every child.

Run the coordinator in the coordinator home's T3 project. A coordinator resumed where `dev-workflow:coordinate-threads` is not listed reads this skill's `SKILL.md`, by the absolute path its handoff records, before its first action.
