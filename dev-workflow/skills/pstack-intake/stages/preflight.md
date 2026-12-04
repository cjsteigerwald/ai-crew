# pstack intake: preflight (step 0)

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting in this stage.

## 0. Preflight and repo procedure

After the pin (Invariant 1, SKILL.md), check coexistence: if this session has already loaded `dev-workflow:coordinate-threads`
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

1. **Pin** it: `t3_thread_organize` with action `pin` and no `threadId`. Invariant 1 (SKILL.md) runs this first, before anything above, for every input.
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
