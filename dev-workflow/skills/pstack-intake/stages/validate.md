# pstack intake: validate (steps 8-10)

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting in this stage.

## 8. Review by tier

After `git -C <worktree> fetch origin`, take `<head>` = the PR head and `<base>` =
`git -C <worktree> merge-base origin/<default> <head>`. `<amendments>` is
`<handoffs_dir>/<docKey>/amendments.md` when it exists, otherwise `-`. Then pick the tier per
**Review tiers** (brief floor included) on the actual diff `<base>..<head>`: it decides what
runs at item 2 below. **Plan conformance** (items 1-4) runs before the diff reviewers, because a
revert changes the diff they would review.
1. **Scripts** (no model, every tier): run
   `<conformance script> <handoffs_dir>/<docKey>/plan.md <amendments> <worktree> <base> <head>`,
   where `<conformance script>` is `<pstack-intake path>` with `skills/pstack-intake/SKILL.md`
   replaced by `scripts/plan-conformance.sh`. Its first line is the verdict
   (`plan-conformance: PASS|FAIL <n> deviations @<sha>`); exit 2 is a usage error to fix, never
   a pass. Also run `<coverage script> <handoffs_dir>/<docKey>/requirements.md <handoffs_dir>/<docKey>/plan.md`
   (`<pstack-intake path>` with `skills/pstack-intake/SKILL.md` replaced by
   `scripts/intake-coverage.sh`; a cheap consistency check that reads no diff). It must exit 0.
   Exit 1 (`intake-coverage: FAIL <n> problems`) means plan.md and requirements.md no longer
   cover each active AC: stop item 2 and fix them as a requirements change (**Freshness rules**),
   then rerun; exit 2 is a usage error to fix, never a pass.
2. **Cold reviewer**, by tier (the **Review tiers** table):
   - **Exempt:** none. The two scripts are the whole conformance check; no model reviewer runs.
   - **Routine:** the ONE merged cold reviewer, which replaces both the diff reviewer and the
     conformance reviewer. It reports correctness findings plus per-slice
     `matches` / `extra` / `missing`, from the same inputs. A mechanical change (rename, dependency bump) runs
     it conformance-only: per-slice verdicts, no correctness findings, and the review row
     `exempt (mechanical: <reason>) @<head>`.
   - **Full:** the separate cold conformance reviewer, then the diff reviewers below.

   One `delegate_task`, report only, pre-dispatch record, medium effort,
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
3. Record a `conformance` Chain artifacts row: the current merge-base as Base, head, the
   script's first line, its FAIL/WARN line set (the lines after its first, sorted, or `none`),
   `coverage PASS`, the reviewer's verdict for each slice (inline, or in a file it names under
   `<handoffs_dir>/<docKey>/`, with the text of every open `extra` / `missing` and, for
   Routine, of every open correctness finding: one not yet accepted or deferred) or
   `reviewer n/a (Exempt)`, and the amendments.md sha256 (first 12 hex) or `none`. The line
   set lets a later row tell a new line from a known one; the verdicts and open findings are
   what a delta reviewer after a resume or handoff carries forward, even before any `review`
   row exists. For Routine, the merged reviewer's correctness findings are dispositioned like
   any review findings (below) and recorded as the `review` row, reviewer `merged cold reviewer`.
4. **Resolve.** Every FAIL line and every `extra` is a deviation; each is reverted or amended,
   never left. Ask ONE question per batch of deviations (**Controls**): revert (Recommended
   when the slice's AC are met without it) or amend. A coordinator's child sends
   `OWNER QUESTION: deviation` instead, since scope belongs to the owner.
   - **Revert:** a fix round (step 7) with new commits, never a force-push.
   - **Amend:** this thread appends `A-<n>: S<id> +<path or behaviour>: <why> (owner, <date>)`
     to `amendments.md`, written from the skeleton in [template.md](../template.md) on the first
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

   Then rerun per **Fix-round conformance re-review** (below). The diff reviewers start once
   the script prints PASS and the reviewer (none for Exempt) reports no `extra` or `missing`.

Then the tier's diff reviewers. Exempt: none. Routine: none besides the merged reviewer of
item 2. Full: for each reviewer the tier requires, take poteto-mode's review row. Run that
reviewer yourself on the PR diff (Delegate contract, report only, pre-dispatch record) when its
row is missing; when its row does not cover the PR head (**covers**, Freshness rules), rerun it
per **Fix-round conformance re-review** (below). `interrogate` takes its seats from
**Interrogate seats** (below). Disposition every finding: fixed, accepted
with a reason, or deferred to a ticket (a live yes). Fixes go back through poteto-mode (step 7,
fix round); then rerun per **Fix-round conformance re-review**. Record each review row with
base and head.

## 9. Verify AC

`git -C <worktree> fetch origin`; the worktree's HEAD must equal the PR head, otherwise stop
and ask. Run the repo checks (`run-state.md`'s Repo procedure) once per verify pass. For each
active AC, run the planned checks its slice's Verification block maps to it, by its
verification method; poteto-mode's evidence is input, not proof. Record the result
`verified / failed / unverified / not delivered`, evidence (command plus one output line, or
"user confirmed <date>" for manual, from the owner's answer only, **Controls**), and head SHA in `run-state.md`'s Verification table. A
planned check that was not run, or was replaced, is reported as such (with the replacement and
why) and never silently passed. Post-merge AC are `unverified` with the reason. Never edit an
AC to make it pass; a mismatch is a requirements change. Record `verify @<sha>`.

## 10. Ship (draft)

Read the PR back: `gh pr view <n> -R <owner>/<repo> --json url,isDraft,title,body,headRefName,baseRefName,headRefOid`.
Fix each gap in this thread (no extra yes, **Controls**), and record `isDraft`:
- **Draft:** not a draft: `gh pr ready <n> -R <owner>/<repo> --undo`. Head not
  `<docKey lowercase>/main`, base not `<default>`, or a second PR from this run: stop and ask.
- **Doc copy:** `docs/specs/<docKey>-requirements.md`, `docs/specs/<docKey>-plan.md` and,
  when `amendments.md` exists, `docs/specs/<docKey>-amendments.md` must be at the PR head,
  unless the repo's own rules say otherwise. Missing, or stale because `requirements.md`,
  `plan.md` or `amendments.md` changed (its sha256 differs from its copy at the PR head):
  copy from `<handoffs_dir>/<docKey>/`, commit in the worktree with the trailer `Slice: docs`
  and push (fast-forward). A `run-state.md` change never refreshes the copy, and
  `run-state.md`, `snapshot.md` and `handoff.md` are never copied (local paths, thread ids).
  The files under `<handoffs_dir>/<docKey>/` stay authoritative.
- **Body:** lists every active AC not verified, with its result, and every skipped step.

**Ticket references (required).** Fix the title and body when a reference is missing or wrong:
- GitHub: one line per issue the PR touches. `Closes owner/repo#N` only when every active AC of
  that issue is `verified` in the verify row covering the PR head (post-merge AC excepted).
  Otherwise `Refs owner/repo#N`, as for a parent whose other sub-issues are still open. Recheck
  the lines after every verify pass. Always use the full `owner/repo#N` form.
- Jira: the key goes in the title. Put it after the conventional-commit prefix when the repo
  requires one, e.g. `feat(scope): PROJ-571 add export`. The body links the issue URL. For a
  large Jira item, the GitHub parent and each sub-issue (step 6, item 4) also get `Closes` /
  `Refs` lines by the GitHub rule above.

CI is bounded: wait for checks. On red run `t3-pstack:fix-ci` (Delegate contract: fix CI
only; it may push the PR branch only, fast-forward; each commit ends with the trailer
`Slice: S<id>` of the slice whose files it fixes, or `Slice: docs`), then apply **Freshness rules**: re-run 8
(per **Fix-round conformance re-review**) and 9. Stop when checks are green or a human blocker is named. Do not
use the `babysit` playbook's drive mode.

## Review tiers

First match wins, applied to the diff (or the planned change in step 6). A tier named in the
run's brief (a coordinator's brief names one, `dev-workflow:coordinate-threads` section 5) is a
floor: use the higher of the diff-derived tier and the brief's tier, Exempt < Routine < Full.
Record both in `run-state.md`'s `Tier:` line, as `diff <tier>, brief <tier>` (or `brief none`),
at each pick (step 6 and step 8). The brief's tier is the higher of the one this thread's brief
names and the `brief` tier already in that line, so a resume, or a fresh thread after the step 6
handoff, keeps the floor. `plan.md`'s `Tier:` line is written at step 6 only; editing it later
changes its sha256 (trigger (a)).

| Tier | Matches | Diff reviewers | Conformance reviewer (step 8, item 2) |
|---|---|---|---|
| Exempt | docs or comments only, no behavioural or factual load | none | none: the scripts only; the row records `reviewer n/a (Exempt)` |
| Full | infra-as-code, CI/CD, auth or credentials, hooks or settings, agent / skill / command definitions; more than 3 files; more than 150 changed lines; a signature other files call | `t3-pstack:interrogate` + `t3-pstack:thermos`; add `t3-pstack:blast-radius` when a called signature changed | the separate cold conformance reviewer |
| Routine | everything else | none: the ONE merged cold reviewer of step 8, item 2 | the same merged reviewer |

pstack's minimum applies on top: every feature / bug-fix / refactoring diff gets at least one
cold model review. For Routine that is the ONE merged cold reviewer of step 8, item 2, which
also says what a mechanical change runs and records. Full tier also needs the plan pass from
step 6. `interrogate` only reports; the disposition loop is intake's. Exempt tier records the review row `exempt (<reason>) @<head>` and a script-only
conformance row; both satisfy the close-out gate. The step 7 prompt runs no diff reviewer for
Exempt or Routine, since step 8 owns it. No independent reviewer able to run is a different
row: `BLOCKED: independent review`, which keeps steps 10-11 closed.

**Interrogate seats.** `t3-pstack:interrogate` runs at step 6 (the Full plan pass) and at step 8
(the Full diff review, and the step 7 prompt's Review line). It starts one adversary per entry
of the crew-config array key `intake_interrogate_seats` and no others, in place of the sheet's
`interrogate reviewers` line. Read the entries with `crew_config_list intake_interrogate_seats`
(step 0 sources the library); each entry is in model-sheet format,
`<providerInstanceId>/<modelId> <optionId>=<value>...`. When the key is absent from the config
file, `interrogate` runs on the sheet's `interrogate reviewers` line, as before. Step 0 stops
when the key is set but invalid. A configured seat that `delegate_task` rejects stops the run
and is reported; never substitute a model of the same family and never drop the seat. This skill
edits no t3-pstack file and never the model sheet: the seat list lives only in crew config.

## Fix-round conformance re-review

The one place for this rule; other files point here.

It applies in every tier after any commit that follows a `conformance` row (a fix round, a CI
fix, a rebase, a merge of the default branch), and after an amendment. An amendment's commit is
the `docs/specs/<docKey>-amendments.md` copy, a doc-copy-only commit, but `amendments.md` no
longer matches the row's sha256, so it still reruns, and trigger (b) holds. Any other
doc-copy-only commit (**covers**, **Freshness rules**) starts no rerun. On each rerun,
`plan-conformance.sh` always reruns on the full `<base>..<head>`, with `<base>` the current
merge-base, and `intake-coverage.sh` reruns too (it reads no diff). The conformance reviewer
(the Routine merged reviewer or the Full cold reviewer; none for Exempt) reruns on
`rowHead..<head>` only, `rowHead` being the head of the latest `conformance` row. Its brief
carries ONLY `plan.md`, `amendments.md` (when it exists), the prior row's per-slice verdicts, the
open `extra` / `missing` text, the open correctness findings (Routine only; the Full
conformance reviewer reports none), all three read from the latest `conformance` row (inline or
the file it names, step 8 item 3), and the output of
`git -C <worktree> diff <rowHead>..<head> -- . ':(exclude)docs/specs/<docKey>-requirements.md' ':(exclude)docs/specs/<docKey>-plan.md' ':(exclude)docs/specs/<docKey>-amendments.md'`
saved to a file outside the worktree and `<handoffs_dir>` (the same cold rules as step 8,
item 2). It reports each touched slice as `matches`, `extra` or `missing`, and whether each
prior `missing` is now built; an untouched slice keeps its prior verdict. The Routine merged
reviewer's delta run also reports correctness findings on the delta, and the thread records BOTH
a `review` row and a `conformance` row at the new head (a mechanical change keeps its
`exempt (mechanical: <reason>) @<head>` review row, moved to the new head). The new
`conformance` row records Base = the current merge-base (as a full row does) and
`delta from <rowHead>`, with the script's current FAIL/WARN line set.

The triggers below govern the conformance reviewer, and so the Routine merged reviewer's single
run. The Full tier's diff reviewers (`interrogate`, `thermos`) do not follow them: each reruns,
when its row no longer covers HEAD, on the delta from its own `review` row's head to HEAD, not
from the `conformance` row's head. It
reads the whole PR diff `<base>..HEAD` instead when `covers` returns `NOT_ON_BRANCH` for its
row, or when it has no `review` row yet (the tier rose to Full after a fix).

**Full-rerun triggers.** The reviewer reads the full `<base>..<head>` instead when ANY of these
holds:
- (a) plan.md sha256 differs from the plan-pass / Approval record.
- (b) amendments.md sha256, or its presence, differs from the prior conformance row.
- (c) a requirements change under **Freshness rules**.
- (d) `intake-covers.sh` returns `NOT_ON_BRANCH` for the prior row's head.
- (e) the full-range script's FAIL/WARN line set has a line the prior row's set lacks. A
  `WARN REVERTED <path>` whose path was a `FAIL OUT_OF_PLAN <path>` in the prior row's set is a
  resolution, not a new line; an unchanged, already-dispositioned WARN is not new.
- (f) `git -C <worktree> merge-base origin/<default> HEAD` differs from the prior conformance
  row's Base, or `intake-covers.sh` lists a `merge` line: `rowHead..HEAD` would carry the
  default branch's own changes.
- (g) the prior conformance row has no reviewer verdicts (an Exempt row: the tier rose after a
  fix).

The close-out gate's "reviewer `matches` for every slice" is met by the latest full row's
verdicts, updated by the delta rows after it.

## Freshness rules

Every Chain artifacts row records base and head SHAs. Whether a review, verify or conformance
row **covers** HEAD is decided by `<covers script> <worktree> <docKey> <rowHead> <HEAD>`, where
`<covers script>` is `<pstack-intake path>` with `skills/pstack-intake/SKILL.md` replaced by
`scripts/intake-covers.sh`. It covers when the heads are equal, or `<rowHead>` is an ancestor
and every commit since touches only the doc copies `docs/specs/<docKey>-requirements.md`,
`-plan.md` and `-amendments.md` (exact names, no merge, no rename onto one): doc-only commits
never invalidate. Exit 0 `COVERS`; exit 1 `DELTA <n> commits behind` (later lines name each
merge and file); exit 3 `NOT_ON_BRANCH`, a full re-review; exit 2 is an error, never a pass.
Use this one predicate wherever a row's coverage is judged (steps 8 and 11, Resume; the
primary clone stands in for a removed worktree). The plan pass covers `plan.md` only while its
sha256 matches the recorded one. A conformance row also needs the current `amendments.md`
sha256 (or its absence) to match the recorded one: a new amendment changes what the script
accepts, so the row reruns.

- Any other commit after a review, verify or conformance row (fix, CI fix, rebase, squash)
  invalidates it, whether or not the row head is an ancestor. Verify reruns on HEAD; review and
  conformance rerun per **Fix-round conformance re-review**. Resume at the earliest invalidated
  stage and log a `freshness` line.
- Report the script's verdict: "N commits behind HEAD", or "not on branch" (never a count),
  which needs a fresh full review, not a delta.
- Apply this check on resume and after every tree change in the current run.
- Marking ready, merging, transitioning Jira or closing an issue: step 11's gate.
- A requirements change (refetch diff, user edit, AC mismatch, poteto-mode stopping for scope) reopens nothing until its helpers are handled: past step 7, first cancel and confirm them, before any checklist row, `requirements.md`, the plan or the snapshot changes:
  `task_cancel` each of this thread's tasks the Run log attributes to it, and any task this thread started that the Run log does not list yet, and confirm each with `task_status` (terminal; a task that still reads not terminal or shows `hasPendingChildRuns` is checked per **Helper wait** (stages/implement.md): a stall does not block once cancelled and confirmed terminal, while a descendant run in progress, `pendingRequestCount` above 0, or an inspection you could not complete still blocks).
  Another owner's task is never `task_cancel`ed or `task_status`ed here: it is handled per **Another owner's task** (operations/ownership.md).
  When a task still blocks (this thread's task that the confirm above does not pass, or another owner's task that **Another owner's task** finds live), stop the requirements change: log `freshness | requirements change blocked by <task ids> | head <sha> | trigger <kind>: <AC ids>` (`<kind>` one of `refetch diff`, `user edit`, `AC mismatch`, `poteto-mode scope stop`), report each task by its link, and hold: a held stop keeps the **Owner lock**, the pin and the registration (not a terminal stop), and a coordinator's child sends `OWNER QUESTION:` naming each blocking task link, never `DONE: terminal stop:`.
  The snapshot is not rewritten and no row reopens until the confirm passes; Resume item 1 reruns the confirm while that `blocked by` line has no later `freshness | helpers cancelled` line (operations/resume.md).
  When `<kind>` is `refetch diff`, also write the blocked fetch (primary and Equivalents, same format as `snapshot.md`) to `<handoffs_dir>/<docKey>/snapshot.blocked.md`; `snapshot.md` stays the comparison base until the confirm passes.
  Once no task blocks, run the reopen part first: reopen the affected checklist rows, invalidate the plan, tickets, and every later row for the affected AC, and update `requirements.md` (step 3 for the affected rows); for a `refetch diff` trigger with `snapshot.blocked.md` present, then rewrite `snapshot.md` from it and remove it. Then log `freshness | helpers cancelled: <task ids> | head <sha> |` (past step 7 only). Past step 7, the rest runs only after that line; before step 7, it runs right after the reopen part. The rest: `run-state.md`'s Status Draft until the user's OK (a new Approvals line when the user OKs again), the **Sub-issues** rerun (step 6, item 4) against the
  sub-issues that already exist, the plan pass and Approval, and re-invoking poteto-mode with
  consolidated scope (step 7; **Delivery choice** picks its Delivery line). Commits already on
  the branch are amended or reverted with new commits, never force-pushed.
