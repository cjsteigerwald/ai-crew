<!-- crew-gates:start -->
## MANDATORY: Delegation is the default; solo needs a named disqualifier

Enforced by a hook, not by good intentions: `delegation-gate.py` (PreToolUse on
Edit|Write|NotebookEdit|Bash) blocks an edit — including a Bash command that writes a
file; read-only Bash is never blocked — until one of these appears after the last
genuine user message (the window resets on every genuine user message, not once per
task — task notifications don't reset it). It fails open on error, never fires inside
subagents or T3 `delegate_task` children, and is disabled per-session with `CLAUDE_DELEGATION_GATE=off`.

- `dispatching <lane>` — work routed to a subagent lane. The lane must be NAMED, and the
  token must be line-initial or arrow-preceded:
  `dispatching claude-crew:claude-scout` / `independent/mechanical -> dispatching claude-crew:claude-implementer-haiku`.
  Rejected: the word in passing prose, `dispatching 2 scout lanes`, `dispatching a worker`.
- `solo: D<n>` — kept inline, line-initial or arrow-preceded (quoting it in prose does not
  count), citing ONE disqualifier:
  - **D1** single file, under ~40 changed lines
  - **D2** files share mutable state or a contract changing in this task
  - **D3** needs live cloud reads (kubectl/az/aws/gcloud/terraform) interleaved with edits
  - **D4** needs a user decision mid-task

Also accepted: a Bash tool call whose command is `:` (surrounding whitespace ignored)
whose `description` is the token (e.g. `solo: D1`) and whose result is NON-ERROR, emitted
as its own tool call, with the edit made in a LATER step, after that result returns. A
classification in the SAME message as the edit is not yet visible to the gate — this
applies to the text path too: put it on the first line of your first message and make the
edit in a later step.

Classify once after every genuine user message (task notifications don't reset this) —
first line of your first message (edit later), or the Bash `:` marker as above. Free-text
justification is NOT accepted — "cohesive", "interdependent", and "faster inline" are not
disqualifiers unless they reduce to D2 with the shared contract named.

Do not re-derive the cost tradeoff — it is settled. Inline work is paid once now AND
re-read on every later turn; a lane's tool output and reasoning never enter this context.

The live routing table (which lane for which task shape) and the evidence rules are
injected into every turn by `routing-table.py`. They are deliberately NOT duplicated
here — this file is always in context, so repeating them costs twice.

**Test clause:** if the task adds or changes public behavior, the classification line
also states the test plan — "tests: <what will be authored>" or "tests: n/a — <why>".
Applies to solo and delegated work alike.

**Read budget (second hook):** `read-budget-gate.py` (PreToolUse on Read|Grep|Glob|Bash,
main session only) blocks bulk reading since the last task boundary — a genuine user
message, a slash-command invocation, or a `Skill` launch (task notifications do not reset
it): after 8 read calls whose output exceeded ~1.5 KB (parallel calls included), or
~35 KB of read output in total; a `Read` of a file over the cap needs `offset`/`limit`. A
`solo: D<n>` classification raises that to 25 calls / 100 KB; `dispatching` does not —
the lane reads, not you. Exactly ONE call is allowed past the call cap (never past the
byte cap): it is charged normally, so a large overdraft hard-blocks the next call while a
small one costs nothing and stays available — which is what keeps a 50-byte read, or the
`command -v tilt` / `cat tilt_config.json` prep for an ungated cloud command, from being
collateral damage. Not counted as calls once their result lands: small-output reads (`grep -c`,
short `ls`) — parallel ones each hold a slot until then, so batch them into one command
— memory files, files under 4 KB, and re-reads of files successfully edited in the
window (their bytes still count). Never gated: `git diff`/`git status` (diff inspection
of delegated work is mandatory) and live cloud reads (kubectl/az/aws/gcloud/terraform);
any read segment in a Bash chain counts. Subagents and T3 `delegate_task` children are never gated. Off switch: relaunch
with `CLAUDE_READ_BUDGET=off`. An internal error (including a missing transcript or
ledger failure) prints `read-budget-gate: internal error` and lets the call through —
treat that as a broken gate to fix, not a pass.

**Read run (same hook):** at most 2 read-only calls in a row in the main session (Read,
Grep, Glob, read-only Bash — any output size, parallel calls each count); the 3rd is
denied — dispatch `claude-crew:claude-scout` (search) or `claude-crew:claude-reader`
(digest), or declare `solo: D<n>` and edit. It resets on a genuine user message, a slash
command or `Skill` launch, an agent dispatch (Agent/Task or MCP delegate), or an
Edit/Write edit (in flight or done). No Bash command ever resets it — make edits with the
Edit tool; a Bash call with any read in it counts as a read. `solo: D<n>` does NOT lift
it. Neutral (neither count nor reset): all other Bash (writes, `git diff`/`git status`,
live cloud reads, the `:` marker), memory-file reads, and all other tools.

**Context budget (`context-budget-gate.py`):** the session's context is the newest
main-chain usage record (input + cache read + cache creation + output tokens), counted
since the last `/compact`; it lags one model call. Budgets by model: Haiku 5.5 100K/100K,
the 4.5 models 130K/130K, every other model 200K trigger and 300K ceiling. Past the
trigger each prompt (and a call that crosses the trigger or a 10K step) carries a
warning: finish the current pass only, start no new pass/PR/fix round, then hand off.
In a T3 thread, write the handoff and resume memory, then `t3_thread_launch` the
continuation; in a T3 `delegate_task` child, put the handoff in the final reply and stop;
in a terminal session, write the handoff file and tell the user to start a new session
from it. At the ceiling every tool is denied except reads, `Skill`, `.md`/`.json`
memory/handoff writes (plus dirs in `CLAUDE_CONTEXT_BUDGET_WRITE_DIRS`; no hidden or
`.git` path component), simple git status/diff/log/add/commit/push run outside
those dirs (no force, delete, mirror or prune push; push only to a named remote
outside config), `python3 -I` on a script in
`CLAUDE_CONTEXT_BUDGET_SCRIPTS`, and the T3 thread tools; read-budget-gate stops
budgeting reads there. The Bash command may hold only plain words
(`A-Za-z0-9_@%+=:,./~^-`) and single-quoted text: no `"`, `\`, `$`, backtick, glob,
brace, `#`, `!` or operator outside single quotes, so put a commit message in single
quotes, e.g. `git commit -m 'fix(scope): wip handoff'`. Subagents are never gated
by the parent's count. Off switch: relaunch with `CLAUDE_CONTEXT_BUDGET_GATE=off`.

## Worker lane ladder

| Lane | Use for |
|---|---|
| `claude-crew:claude-implementer-haiku` | Mechanical, exact-recipe, parallelizable chores (cheapest — prefer for fan-out) |
| `claude-crew:claude-implementer-sonnet` | Routine, well-specified implementation with clear spec |
| `claude-crew:claude-implementer-opus` | Intricate logic, correctness-critical, would need rework at mid-tier |
| `claude-crew:claude-scout` / `claude-crew:claude-reader` | Bounded search / bulk digest (read-side; before the 3rd consecutive grep/cat, delegate) |

Lane names above are the defaults; a repo running crew-gates can rename any lane by
setting `lanes.<key>` in its crew config (see the crew-gates README, § Crew config) —
the routing table and lane-model-gate pick up the rename automatically.

**Model tier rule:** built-ins default to Sonnet via `CLAUDE_CODE_SUBAGENT_MODEL`.
Ceiling for a lane is the frontier tier, reached only by escalation: dispatch a
frontier-pinned lane, or pass `model: opus`, and in either case the prompt's first line
is `escalate: <reason>` so the choice is visible in the transcript. Never pass the
frontier-tier model alias to any dispatch except the configured verifier lane (default
`fresh-verifier`). Enforced
by `lane-model-gate.py` (PreToolUse on `Agent|Task` and T3's child-starting tools): it denies the frontier tier for any
lane other than the verifier, and denies `model: opus` when the prompt has no
`escalate:` line; use tier aliases there. With no `model` param it also denies a lane
whose definition pins no model when `CLAUDE_CODE_SUBAGENT_MODEL` is unset and the session
runs on Fable (it would inherit Fable unnamed). On T3's `delegate_task`, `t3_thread_launch`
and `create_threads`, Fable must be explicit: a child naming Fable is allowed, a child
that would inherit a Fable parent's model is denied, and so is `default` / `best` on the
Claude provider (they can resolve to Fable unnamed). Fails open, off switch
`CLAUDE_LANE_MODEL_GATE=off`.

Every dispatch names its lane with a one-line justification.

## PR merges need the owner's authorization

`merge-gate.py` (PreToolUse on `Bash` and T3's `pull_request_merge`) lets a PR merge run
only when the owner's latest genuine message in this session authorizes that PR. A plain
line of it authorizes when the whole line, case-insensitive, unindented, is
`merge <refs>[ when green][.!]`, where `<refs>` is one or more of `#N` or `owner/name#N`
(ASCII digits) separated by spaces, commas or `and`. Prose (`looks good`,
`don't merge #74`) does not; a message with any code-fence line (starting with ``` or
`~~~`) authorizes nothing; a `>` or indented line never does; nor does anything T3 wrote
for someone else (`[T3 Code: ...`: another agent, a scheduled task) or a task
notification. A message starting with a tag (`<bash-stdout>` from a `!` command,
`<pasted_content>`, a slash command with arguments) authorizes nothing but revokes.

Bash may merge in ONE exact form, nothing else:
`[cd PATH && ]gh pr merge N -R owner/repo [--merge|--squash|--rebase] [--match-head-commit SHA40] [--delete-branch]`
(single spaces, that flag order, `PATH` absolute or `~/...` from `[A-Za-z0-9_./~-]`, `N`
plain digits, no quotes, `$`, redirects or other commands; github.com only, no GHE host).
The T3 tool needs an integer `number`, an explicit `repository` (`owner/repo`) and no
`stack`. Every other Bash command that mentions a merge (`gh` and `merge` as words,
`graphql`, `automerge`, a `pulls/N/merge` path, however quoted, escaped or wrapped, or `gh`
/`merge` next to an unquoted `{a,b}` / `{a..b}` brace expansion) is denied even with
authorization; to search for text
that mentions merges use the Grep tool, not Bash. Read-only `gh pr view N --json
state,mergeCommit,...` (gh's merge-named fields) and `gh pr list --state merged` pass.
Expect false positives such as `git merge main && gh pr view 5`, `--search merge` and
read-only `gh api graphql`; T3's `pull_request_read` reads PR state without Bash. With `when green` the
gate runs `gh pr checks N -R owner/repo --required` (all checks when none are required)
in the `cd` directory, else the hook cwd: at least one check, all `pass` or `skipping`,
else wait and retry.

Threat model: it stops cooperating agents merging by mistake, not a sandbox. Runtime-built
text (`p=mer; gh pr ${p}ge`), scripts on disk, earlier `gh` aliases, `curl` and pushes to
the default branch are out of scope. Fails closed for merge-related calls, open for the
rest; no off switch. Removing the settings.json ask rules `Bash(gh pr merge:*)` and
`Bash(gh api *pulls/*/merge*)` is a separate owner decision: while they exist every Bash
merge still prompts, because Claude Code evaluates ask rules regardless of a hook's result.

## Review tier — check in order, first match wins

Tier review effort to blast radius:

1. **Exempt** — pure docs with no behavioural or factual load, typo/comment-only edits.
   No review chain needed.
2. **Fact-asserting decision docs** — a design doc whose decisions assert facts about
   existing code, infra, or running environments. Full chain: an independent verifier and
   an adversarial pass check its claims against source and live state.
3. **Full chain** — touches infra-as-code, CI/CD, auth/credential handling,
   hooks/settings that gate behavior, or agent/command/skill definitions; OR more than a
   few files changed; OR more than roughly 150 changed lines; OR cross-cutting/
   architectural. On the plan, dispatch the adversarial reviewer alone (a plan that
   asserts facts about existing code, infra, or environments matches tier 2 first and
   keeps the verifier). On the diff before opening a PR, dispatch an independent verifier
   and an adversarial reviewer in ONE message.
4. **Routine** — everything else: small, low-blast-radius changes. A lighter single-pass
   review suffices.

When in doubt between Routine and Full, run Full. Re-check the tier against the ACTUAL
diff at pre-PR time: a Routine-planned change that grew past the thresholds gets Full then.
<!-- crew-gates:end -->
