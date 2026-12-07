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
what it holds; never fall back to the default. Step 1 records all five values in
`run-state.md`'s Config section (**Paths**).

Then check the optional crew-config key `intake_interrogate_seats` (the seats `interrogate`
uses, **Interrogate seats** in stages/validate.md). `crew_config_list` prints nothing for both
an absent key and `[]`, so read the config file itself (`crew_config_path`) with `jq`:
`jq 'has("intake_interrogate_seats")'` false, or no config file, means unset (the sheet's
`interrogate reviewers` line applies). Present, but not an array, or with fewer than 2 entries
(`[]` and a 1-entry array included, the arena's two-runner minimum), or with any entry that is
not a string, is blank or contains a newline (`crew_config_list` prints one line per entry, so
such an entry is miscounted; check each with `jq '.intake_interrogate_seats[] | type'`), stop and
say the key and what it holds; never fall back to the sheet. The duplicate check runs after
those shape and type checks: two entries that are equal after trimming leading and trailing
whitespace are a duplicate (`jq '[.intake_interrogate_seats[] | gsub("^\\s+|\\s+$"; "")] | group_by(.) | map(select(length > 1) | .[0])'`
printing a non-empty list means one), so stop and say the key and the duplicate entry; never
fall back to the sheet.

Then, in this thread:

1. **Pin** it: `t3_thread_organize` with action `pin` and no `threadId`. Invariant 1 (SKILL.md) runs this first, before anything above, for every input.
2. **Register** it: append its link `t3-thread://v1/<threadId>` (`currentThreadId` in any
   `t3_thread_list` result) and the date to `<handoffs_dir>/active-coordinators.md` (create it
   if missing; skip when its line is already there), so a thread tidy never archives it.

Run items 3-5 once this thread holds the **Owner lock**: step 1 after its claim, or Resume
after **Takeover**, with the primary clone from `run-state.md`'s Config. A readiness-only run
skips them (step 1).

3. **Credentials:** `git ls-remote <remote-url> HEAD`. If your workspace has a credential
   helper that picks the GitHub account by repo owner, test the owner and report only the
   account's username. Never print or pipe `git credential … get` output: it carries the token.
4. **Default branch:** `git -C <primary> fetch origin`, then
   `git -C <primary> merge --ff-only origin/<default>` when the primary is on `<default>`,
   else `git -C <primary> fetch origin <default>:<default>`.
5. **Repo procedure:** read the target repo's `CLAUDE.md` / `AGENTS.md` from its primary
   clone, and the coordinator home's notes for it when `<coordinator_home>` has them: its repo
   overlay `docs/repo-overlays/<repo>.md` (check that its header names this repo's path) and
   its wiki note `wiki/repos/<org>-<repo>.md`. Run any start procedure the repo defines. On
   any conflict the repo procedure wins. An unmet repo gate is a blocker: record it and stop
   where the repo says. Rewrite `run-state.md`'s **Repo procedure** section: the relevant
   rules, quoted with their file, and the lint/test/build commands. The Step 7 prompt's Repo
   rules line and step 9 read them there, so they survive a fresh-thread handoff. Run state, not
   `requirements.md`: they are read at run time, never approved, and stay out of the PR copy.

**Terminal stops.** Remove this thread's `active-coordinators.md` line, then, when it holds
the **Owner lock**, **Release** it after the stop's last Run log line, on every terminal stop:
a read-only repo or a declined leftover-branch question (step 1, before any claim), the step 2
verdict, declined sub-issues or missing `gh` flags (step 6, item 4), a refused skip
(**Controls**, Non-skippable stages), **Cancel**, and step 12. A **Stale lock** stop (a live
owner, or any answer but yes) at step 1, Resume, **Start over** or **Cancel**, and a failed
**Hold** check, are terminal stops too: they hold no lock, so they only deregister. The
coexistence and config stops above end before registration and keep the pin (Invariant 1):
nothing to remove or release. A coordinator's child (its brief names a `Coordinator threadId`)
never removes its `active-coordinators.md` line: its coordinator owns that line until it cleans
the child up (`dev-workflow:coordinate-threads` section 6: after the child's PR merges, once a
closed-unmerged PR's stop is relayed, or once a no-PR result is relayed), so "deregister" in every pointer to this rule means leave the line.
At each terminal stop it writes the stop's last Run log line, **Release**s the lock when it
holds it, unpins itself (`t3_thread_organize`, action `unpin`, no `threadId`), then sends its
coordinator a result, so only live coordinators stay pinned. At every terminal stop except
step 12's completion, its first line is `DONE: terminal stop: <reason>`, followed by
`Plan conformance: n/a (terminal stop)` and the PR URL and state when the run has a PR (none
before step 7); this form means nothing was delivered. Step 12's completion is a delivery: it
sends a normal `DONE:` with its `Plan conformance:` and `Conformance args:` lines (close.md,
step 12, item 10), never the terminal-stop form. Any other thread stays pinned unless the
user says otherwise. After a fresh-thread handoff (step 6, item 7), the new thread removes the
old thread's line when it claims the lock (**Takeover**).
