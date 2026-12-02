---
name: coordinate-threads
description: Coordinate parallel worker threads from the coordinator home in T3 Code. Covers preflight, launching child tasks or threads, the worker brief, answering workers, review calibration and close-out with T3 worktree removal. Use when this session hands work to T3 child tasks or threads (several jobs, or one long job run in stages), when resuming a coordinator from a handoff, or to clean up after workers.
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

1. **Pin this thread**: `t3_thread_organize` with action `pin` and no `threadId`, so the user can always find the coordinator. It stays pinned through close-out unless the user says otherwise. Also append this thread's link `t3-thread://v1/<threadId>` (the ID is `currentThreadId` in any `t3_thread_list` result) and the date to `<handoffs_dir>/active-coordinators.md` (create it if missing), so a thread tidy (`tidy-threads`, if your workspace provides it) never archives an active coordinator.
2. **Ask the user**, in one message:
   - **Scope**: which repos and what each worker delivers.
   - **Ownership** of each repo: read-only, another team's (ask before changing) or ours. Take it from the user or, when `<coordinator_home>` has one, its repo index entry. An overlay existing says nothing about ownership.
   - **Delivery**: one PR per worker or a combined PR, and who merges.
3. **Credentials.** From a worktree under `<t3_worktrees_dir>` (this thread's own, when it has one), run `git ls-remote <remote-url> HEAD` for each repo. If your workspace provides a credential helper that picks the GitHub account by repo owner (such as `git-credential-github`), test each owner, and report only the account's username, taken from the helper's owner mapping. Never print or pipe `git credential … get` output: it carries the token.
4. **Pull main.** Fast-forward the local default branch of every repo involved. `delegate_task` children start from the local commit, not origin; `t3_thread_launch` threads start from origin only with `startFromOrigin: true`.

## 2. Launch

Pick the worker by the shape of the job:

- **One-shot job** (open a PR, find a cause): `delegate_task` with `isolation: "worktree"`. It wakes this session when it finishes and stays out of the user's inbox. Keep each `taskId`. A child that stops on a question ends its run, so answer with a new `delegate_task` call that restates the brief, its findings and your answer.
- **Staged job** that stops for approvals or decisions, or a thread the user asks to watch: `t3_thread_launch` with a worktree `workspaceStrategy` including `startFromOrigin: true` (`start-cross-repo-task` step 4 gives it, if your workspace provides that skill). It keeps its context between turns: send answers with `t3_thread_send`, and only answers, since a message restarts an idle thread. It does not wake this session, so wait with `t3_thread_wait` or a `CronCreate` poll about every 4 minutes. It lands in the user's inbox at every turn end, so snooze it with `t3_thread_organize` and check the snooze held.
- **One worktree per task.** Workers never share a checkout.
- **Register each worker** in `<handoffs_dir>/active-coordinators.md`, on a line under this coordinator's, as its thread link or `taskId`, so a thread tidy never archives a worker between rounds. Remove the line when the worker is finished.
- Files every worker would touch, such as `AGENTS.md` and `README.md` in the coordinator home, belong to the coordinator. Workers report the change they need; the coordinator makes it in its own PR, from its own worktree.

The user answers only in this thread. Section 4 decides which worker questions go to the user; relay those verbatim with the worker's recommendation, and relay the answer back.

## 3. The brief

Every brief contains:

- The goal, the files in scope, and the shared files reserved for the coordinator.
- The coordinator's memories that bear on the task, quoted. A worker may run in another project, where they don't load.
- **Reporting**: "Report to the coordinator, not the user. Final message: first line `DONE:`, then branch, SHA, PR URL, the review run with the lane and model of each subagent, test results and `Open decisions:`. If blocked, end with `QUESTION FOR COORDINATOR:` and your recommendation."
- `ledger: <absolute worktree path>` on its own line, so the worker's `codex-adversary` dispatch passes the review-ledger gate first time.
- The review tier for the change (section 5).
- "Do not merge."
- For a `t3_thread_launch` worker: "Stop at each approval point with `QUESTION FOR COORDINATOR:`. The user answers only in the coordinator thread."

## 4. While workers run

- **Answer** a `QUESTION FOR COORDINATOR:` from context you already hold. Take to the user only facts and decisions only they have: ownership, scope, merge order, anything outward-facing.
- **Batch** what one worker found for another (glossary terms, repo-map edges from an audit) into one message, so the receiver runs one review round.
- **Verify** before acting on a claim: re-run its pass/fail check yourself, or have a worker read the file on the default branch (`git show origin/<default>:<path>` after a fetch), since a local clone may sit on a feature branch.
- **Explain** to the user what a script or file does, from a worker's report, before you propose a change to it.
- **Confirm** a vague instruction with the user before acting on a guess.

## 5. Review calibration

Pick the tier from `dev-workflow:review-policy` (or your user `CLAUDE.md` review tiers, when it defines them), then size the run within it. The table never lowers that tier:

| Change | Review |
|---|---|
| Wiki or README-drift notes | One `fresh-verifier` pass plus a spot-check of its citations. One round only. |
| Skills, scripts, settings, agent-instruction files | Full chain: `fresh-verifier` and `codex-adversary` in one message. |
| A one-fact wording change the user supplied, in a file that tier rates Exempt or Routine | Self-check only. |

## 6. Close-out

1. **Merge** in dependency order, with the coordinator's shared-files PR last. Merge only when the user said who merges and it is this session.
2. **Clean up each PR as it merges**, as the coordinator home's worktree rules describe when it has them; otherwise remove only worktrees that are finished, merged at the PR head, clean and not locked, with `git worktree remove` (never `--force`). Clean up worktrees, local and remote branches, and spawned threads or tasks. Leave the coordinator's own thread pinned. List in the final report what was kept and why, and any thread links the user must delete in T3.
3. **Deregister.** Remove this thread's line from `<handoffs_dir>/active-coordinators.md`.
4. **Resume memory.** If the session has a handoff, update it and its resume memory, as your user instructions describe when they define a handoff resume slug.

## Resuming

The first body line of a coordinator's handoff and resume memory is `Role: coordinator. Load dev-workflow:coordinate-threads first.` Then list each worker's thread link or `taskId`, branch, worktree path, PR URL and state, so a new round can restate its brief. A worker's handoff starts with `Role: worker for <coordinator thread link>`.

A coordinator resumed in a new thread registers that thread in `<handoffs_dir>/active-coordinators.md` (its ID is `currentThreadId` in any `t3_thread_list` result) and removes the old thread's line.

Run the coordinator in the coordinator home's T3 project. A coordinator resumed where `dev-workflow:coordinate-threads` is not listed reads this skill's `SKILL.md`, by the absolute path its handoff records, before its first action.
