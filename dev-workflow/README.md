# dev-workflow

Engineering workflow skills — ticket intake, PR gates, orchestrated plan
implementation, incident investigation and write-ups, skill retrospectives, and Copilot
readiness — plus the review agents those skills dispatch: a cold-context
verifier, an adversarial cross-model reviewer, a general-purpose worker, and
two domain specialists.

## Skills

| Skill | Purpose |
|---|---|
| `intaking-work-items` | Single resumable entry point for a ticket: fetch context, gap-analyze story/scope/requirements/AC into an agenda, grill it with `sdlc-process:grill-with-docs` (escalating to `sdlc-process:wayfinder` when the work is more than one session can hold), write `docs/specs/<KEY>-requirements.md`, then run the sdlc-process chain spec → tickets → implement (`sdlc-process:implement` for one ticket, `dev-workflow:implement-spec` for two or more), with a checkpoint between stages, review by tier, verify each AC, open a draft PR, and close out; it detects the ticket's stage from its artifacts and resumes there, and at the implement stage it can run long-running published issues as parallel pieces via orchestrating-pieces |
| `implement-spec` | Implements a published spec and its tickets (two or more) on one integration branch with isolated implementer subagents, then code-reviews it. Agent-callable; intake calls it in intake mode, which publishes nothing. Adapted from mattpocock/skills (MIT; license in the skill directory). |
| `opening-pull-requests` | The ordered gate sequence before and during PR creation: branch hygiene, sync, lint/test, CI mirror, review-tier decision, review chain, ticket references, confirm, create, verify. The PR body is written from a template (`pr-body.md`): header block, Summary, Evidence, Merge Danger, Review. Adapted from mattpocock/skills (MIT; the Summary visuals menu is from HumanLayer show-me; licenses in the skill directory). |
| `plan-implementation` | Orchestrated implementation of an approved plan through tiered worker lanes — decompose, route, spec, verify, close. |
| `authoring-incident-docs` | Produces RCA, findings, and runbook artifacts with correct placement, metadata, and section structure. |
| `investigating-incidents` | Orchestrates a root-cause investigation: ticket gate, evidence ordering, hypothesis refutation, confidence gates, artifact production, close-out. |
| `skill-retrospective` | Capture-and-consolidate loop that keeps a skill library self-improving. |
| `copilot-agent-readiness` | Audits and remediates a repo to maximize GitHub Copilot coding agent output quality. |
| `orchestrating-pieces` | Piece orchestration: builds a ticket's published GitHub issues in parallel, one piece agent (a `claude --bg` session) per issue, each in its own worktree and branch, talking to you directly. The orchestrating session tracks pieces with the `piece-track.sh` CLI, fast-forwards finished pieces into the ticket branch one at a time and hands back one draft PR. Needs `jq` and `perl` (the CLI locks its tracking file with `flock` through perl). |
| `review-policy` | The tiered review policy (Exempt / Routine / Full chain, codex-adversary governance, evidence rule) that the other skills and agents here cite. |
| `setting-up-project-boards` | Sets up a GitHub Projects (v2) board for a repo: copy a template project, link the repo, install the board's agent docs (issue tracker lifecycle, triage labels, optional phase gates) from templates, add open issues, move closed items to Done or Won't do, list the workflows to enable in the UI, then triage each issue onto the board. |
| `pstack-intake` | Resumable intake for T3 Code sessions on the t3-pstack plugin, entered by a ticket reference or URL, "continue <docKey>", or a plain prompt. One standing coordinator thread holds the intake lock, talks to the owner, queues one item per prompt, launches a worker thread per item (or per piece), relays and merges; workers never ask the owner. A worker writes a packet (restatement and testable AC) and a plan with a verification block per slice under the crew-config `handoffs_dir`, gets the owner's one packet approval, then creates one worktree and runs `t3-pstack:poteto-mode`, which opens a single draft PR. Reviews by tier (Exempt: scripts only; Routine: one merged cold reviewer; Full: `t3-pstack:interrogate`, `thermos` and a separate cold conformance reviewer, with `interrogate`'s seats from the crew-config key `intake_interrogate_seats`), bounds fix-round conformance re-review to the fix delta, verifies each AC, offers `Ready to merge: #N` and merges only when the owner types `merge`, then cleans up branches and worktrees. Needs the t3-pstack plugin. |
| `coordinate-threads` | Coordinates parallel T3 worker threads from the coordinator home: preflight, launch, the worker brief, children waking the coordinator, answering workers, review calibration, and per-child cleanup with worktree removal. Workspace paths come from crew config (`workspace_root`, `coordinator_home`, `handoffs_dir`, `t3_worktrees_dir`). Standalone: `pstack-intake` does not use it; run as a coordinator's child, it reports with `t3_thread_send`. |
| `thread-id` | Reports the current T3 thread's ID, link and title. |

## Agents

| Agent | Model | Purpose |
|---|---|---|
| `fresh-verifier` | Opus, medium effort (cold context) | Cold-context verification of a diff against its stated objective — no author bias. |
| `fresh-verifier-high` | Fable, high effort (cold context) | High-effort variant of `fresh-verifier` — dispatch only when deeper verification is explicitly requested. |
| `codex-adversary` | Sonnet (dispatcher) | Adversarial cross-model review via Codex (GPT family) — mandatory at least once per full-tier review. |
| `code-writer` | Sonnet | Focused implementer for a single well-scoped coding task. |
| `performance-reviewer` | Sonnet | Specialist reviewer for runtime performance and resource usage — opt-in. |
| `terraform-best-practices-reviewer` | Sonnet | Specialist Terraform reviewer for module structure, conventions, secrets, and cloud security posture. |

Invoke these with the `dev-workflow:` prefix, e.g. `dev-workflow:fresh-verifier`,
`dev-workflow:codex-adversary`.

`codex-adversary` needs the `codex-crew` plugin (or a plain Codex CLI install) to actually
dispatch a Codex job — without either, it returns a blocking message rather than
fabricating a review.

## Tools

`bin/t3-delete-thread` deletes T3 Code threads on the local T3 server. Claude Code
puts an enabled plugin's `bin/` on the Bash tool's `PATH`, so agents call it by bare
name; `"${CLAUDE_PLUGIN_ROOT}/bin/t3-delete-thread"` also works from a skill's text.

```bash
t3-delete-thread [--dry-run] [--only-if-unused] [--allow-unsettled] [--port N] [--json] <threadId>...
```

- **Guards** (each refusal is reported per thread): never the caller's own thread
  (`$T3CODE_THREAD_ID`), never a running thread or one with pending approvals or user
  input, and never an unsettled one unless `--allow-unsettled`. They run for the whole
  batch, then again just before each thread's delete.
- **Side chats are deleted with their parent.** The server deletes a thread's side
  chats along with it and cancels their runs. No read-only `t3` command lists side
  chats (`thread show --json` has no field for them and `thread list` leaves them
  out), so the guards cannot see them. A thread whose side chat is still working
  passes the guards, and that side chat's run is cancelled.
- **`--dry-run`** runs the guards and prints `would-delete` lines. It issues no session.
- **Session**: one bearer session per batch (`orchestration:read` and
  `orchestration:operate`, 30-minute TTL), with the token kept in a 0600 temp file and
  never printed. It is revoked and the file removed on exit, on failure and on
  SIGINT/SIGTERM/SIGHUP. Each run labels its session uniquely. If the issue fails,
  times out or prints truncated JSON, the tool revokes the id it can read. When there
  is none, it revokes any session in `t3 auth session list` that carries the label.
- **Verification**: a thread counts as deleted only once `t3 thread show <id>` says it
  is no longer available.
- **Output**: one line per thread, `deleted`, `would-delete`, `refused`, `not-found`
  (the id does not exist and may already be deleted) or `failed`, with a reason.
  `--json` prints one `{"threadId","status","reason"}` object per line.
- **Exit status**:

  | Code | Meaning |
  |---|---|
  | 0 | Every thread was deleted (or would be, with `--dry-run`). |
  | 1 | A thread was not deleted, the session could not be revoked, or stdout or stderr was closed (EPIPE). On EPIPE the remaining deletes are skipped and the session is still revoked. |
  | 2 | Bad usage, or an invalid `$T3_PORT`. |
  | 128+n | Stopped by signal n (129 SIGHUP, 130 SIGINT, 143 SIGTERM), after revoking the session. |
- **Port**: `--port`, else `$T3_PORT`, else the running server's
  `$T3CODE_HOME/userdata/server-runtime.json` (default `~/.t3`), else `lsof`, else 3773.

It needs Node 22 or newer and the `t3` CLI (`$T3CODE_CLI_PATH`, else `t3` on `PATH`).

`scripts/plan-conformance.sh <plan.md> <amendments.md|-> <worktree> <base> <head>` checks a
pstack-intake run's diff against its plan: every commit carries a `Slice:` trailer, and every
file in the `<base>..<head>` diff sits in its slice's `Files:` or `Tests paths:` or an
approved amendment (an out-of-plan file a later commit reverted is only a warning). It prints
`plan-conformance: PASS|FAIL <n> deviations @<head>` and exits 0 pass, 1 deviations, 2 usage
error. `pstack-intake` step 8 runs it before the tier reviewers; the report kinds and the
amendment line format are in the script's header.

Three more scripts do pstack-intake's bookkeeping, each with its interface and exit codes in
its header (exit 2 is a usage error, never a pass):

- `scripts/intake-lock.sh claim|hold|release <docdir> <threadId> [<gen>]` and
  `move-stale <docdir> <threadId|unknown> <gen|unknown>`: the Owner lock (`owner.lock`
  directory, generation from the Run log); exit 3 names another owner, and `move-stale`
  moves only the owner the user was asked about.
- `scripts/intake-covers.sh <worktree> <docKey> <rowHead> <head>`: the **covers** predicate;
  exit 0 covers, 1 needs the delta, 3 not on branch.
- `scripts/intake-coverage.sh <requirements.md> <plan.md>`: the step 6 plan Coverage check;
  exit 0 pass, 1 one `FAIL` line per problem.

## Review policy

The tiered review policy (Exempt / Routine / Full chain, codex-adversary governance, and
the evidence rule) now lives in the `review-policy` skill
(`skills/review-policy/SKILL.md`), loadable by qualified name as
`dev-workflow:review-policy` from this or any other plugin.

## Piece orchestration

A **piece** is one GitHub issue. When intake's sdlc-process chain reaches stage 5 with two
or more published issues that are long-running and each need direct user interaction, you
can choose parallel pieces (otherwise `implement-spec` builds them) and the `orchestrating-pieces`
skill takes over:

- The orchestrator launches one piece agent per issue whose blockers are merged, as a
  `claude --bg` session handed a self-contained handoff prompt
  (`skills/orchestrating-pieces/references/handoff-prompt.md`).
- `skills/orchestrating-pieces/scripts/piece-track.sh` is the single reader and writer of the
  orchestrator's tracking file: `register`, `launchable`, `launch`, `record`, `merged`,
  `reconcile`, `summary` and the rest. Writes hold a per-file `flock`; `reconcile` rebuilds
  state after a restart from the session listing, GitHub and git.
- A piece agent runs intake in **piece mode** (`skills/intaking-work-items/piece-mode.md`):
  steps 0 to 7 against its own issue, attended, with you answering directly. It never pushes
  or opens a PR; it reports done with a branch and a full commit SHA.
- `ff-merge.sh` fast-forwards each finished piece into the ticket branch, one at a time. The
  top level then opens one draft PR through intake's ship step, after your go.
- A piece that turns out to be several issues becomes an orchestrator itself (depth cap 2, 3
  live children each).

## Install

```bash
# from GitHub
claude plugin marketplace add cjsteigerwald/ai-crew
# or from a local checkout
claude plugin marketplace add /path/to/ai-crew

claude plugin install dev-workflow@cjs-plugins
```

## Requirements

`codex-adversary` benefits from the `codex-crew` plugin (or a plain Codex CLI) being
installed; every other skill and agent here works standalone. The tiered worker lanes
named in `plan-implementation` (`claude-scout`, `claude-reader`,
`claude-implementer-*`) come from the separate `claude-crew` plugin.
The `NEEDS_LOOKUP` recipient enforcement for `code-writer` (only `main` may be
messaged) also comes from `claude-crew`'s `sendmessage-recipient-gate` hook;
without claude-crew installed, that rule is prose only.

dev-workflow ships two hooks, both PreToolUse on `Agent|Task`.

`codex-cap-gate` counts
every `codex-adversary`, `dev-workflow:codex-adversary` and `codex-crew:codex-reviewer`
dispatch in a per-clone review ledger and denies round 4 and later unless the brief
declares `cap-override: <trigger>`. It never shows a human prompt. Each Codex brief must
carry one `ledger: <repo-path>[ | plan:<ticket>]` line outside code fences, or the
dispatch is denied with a recovery message. `scripts/review-ledger.sh` inspects and
corrects the count (`show`, `count`, `link`, `void`, `reset`, `record`); see
`review-policy` § Codex round ledger. Turn the hook off with `CLAUDE_CODEX_CAP_GATE=off`.
It needs `python3` and `git`.

`verifier-dispatch-gate` acts only when the caller is a `fresh-verifier` or
`fresh-verifier-high` (subagent or `claude --agent` session). Such a caller may dispatch
only `claude-crew:claude-scout` or `claude-crew:claude-reader`, with no `model` and no
`isolation`; anything else is denied, and the verifier reads inline instead. The two
names are hardcoded: crew config renames (`lanes.scout` / `lanes.reader`) are
not honoured for verifiers, so a renamed read lane means the verifier reads inline.
Unreadable hook input is denied, with a reason telling the caller how to go on; the hook never
shows a human prompt. Turn the hook off with `CLAUDE_VERIFIER_DISPATCH_GATE=off`.
It needs `python3`.
