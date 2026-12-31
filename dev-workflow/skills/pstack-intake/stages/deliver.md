# pstack intake: deliver

Part of [pstack-intake](../SKILL.md). The item (or integration) worker reads this file whole at
worker.md item 13, and its sections where worker.md points here; paths, mail and **Hold** are
worker.md's. A slice is a plan unit `U<n>` (short item: `S1`); below, `plan.md` means `<plan>`.

## Item kinds

| Kind | `<plan>` | Amendments | PR copies under `docs/specs/` |
|---|---|---|---|
| full | `<item-dir>/plan.md` | `<item-dir>/amendments.md`, else `-` | packet.md → `<item-slug>-requirements.md`, plan.md → `-plan.md`, amendments.md → `-amendments.md` |
| short | `<item-dir>/packet.md` (its `## Files` is `S1`) | as full | packet.md → `-requirements.md`, amendments.md → `-amendments.md` |
| adopted | the adopted run's plan.md | its amendments.md, else `-` | requirements.md → `-requirements.md`, plan.md → `-plan.md`, amendments.md → `-amendments.md` |

The copies keep these exact names, which `intake-covers.sh` and `plan-conformance.sh` exempt; no
other item file is copied (local paths, thread ids), and the sources stay authoritative.

## Conformance

After call 2 returns, `git -C <worktree> fetch origin`, take `<head>` = the PR head and `<base>` =
`git -C <worktree> merge-base origin/<default> <head>`. Then pick the tier per **Review tiers**
(brief floor included) on the actual diff `<base>..<head>`: it decides what runs at item 2 below.
**Plan conformance** (items 1-4) runs before the diff reviewers, because a revert changes the diff
they would review.

1. **Scripts** (no model, every tier): run
   `plan-conformance.sh --require-ac-ref <plan> <amendments> <worktree> <base> <head>` (an adopted
   item adds `--legacy-through A-<k>` after the flag, from its registry row's
   `Legacy amendments through:`). Its first line is the verdict
   (`plan-conformance: PASS|FAIL <n> deviations @<sha>`); exit 2 is a usage error to fix, never a
   pass. Also run `scripts/intake-coverage.sh <file> <file>` on packet.md and plan.md (packet.md
   twice when short; adopted: requirements.md and plan.md), a cheap consistency check that reads
   no diff. It must exit 0. Exit 1 (`intake-coverage: FAIL <n> problems`) means the packet and
   plan.md no longer cover each active AC: stop item 2 and fix them as a requirements change
   (**Freshness rules**), then rerun; exit 2 is a usage error to fix, never a pass.
2. **Cold reviewer**, by tier (the **Review tiers** table):
   - **Exempt:** none. The two scripts are the whole conformance check; no model reviewer runs.
   - **Routine:** the ONE merged cold reviewer, which replaces both the diff reviewer and the
     conformance reviewer. It reports correctness findings plus per-slice
     `matches` / `extra` / `missing`, from the same inputs. A mechanical change (rename, dependency
     bump) runs it conformance-only: per-slice verdicts, no correctness findings, and the review
     row `exempt (mechanical: <reason>) @<head>`.
   - **Full:** the separate cold conformance reviewer, then the diff reviewers below.

   One `delegate_task`, report only, pre-dispatch record, medium effort, on a target from another
   model family than call 2's helpers. With no such target, the row is
   `BLOCKED: independent review`. It gets the Delegate contract (SKILL.md) with its
   `Requirements:` and `Active AC:` lines removed (this overrides "verbatim" for this delegate
   only), Permitted phase `plan-conformance review base..head`, and You may write `nothing,
   report only`. Its brief carries ONLY `plan.md`, `amendments.md` (when it exists) and the output of
   `git -C <worktree> diff <base>..<head> -- . ':(exclude)docs/specs/<item-slug>-requirements.md' ':(exclude)docs/specs/<item-slug>-plan.md' ':(exclude)docs/specs/<item-slug>-amendments.md'`
   saved to a file outside the worktree and `<item-dir>`; no worktree path. Never pass the
   restatement, the AC text, a sketch or the mail, so it cannot argue drift into scope. It answers
   per slice: `matches`, `extra: <hunk, why it is not in the plan>` or `missing: <plan item not in
   the diff>`.
3. Record a `conformance` Chain artifacts row: the current merge-base as Base, head, the script's
   first line, its FAIL/WARN line set (the lines after its first, sorted, or `none`),
   `coverage PASS`, the reviewer's verdict for each slice (inline, or in a file it names under
   `<item-dir>/evidence/`, with the text of every open `extra` / `missing` and, for Routine, of
   every open correctness finding: one not yet accepted or deferred) or `reviewer n/a (Exempt)`,
   and the amendments.md sha256 (first 12 hex) or `none`; a delta reviewer carries these forward.
   For Routine, the merged reviewer's correctness findings are dispositioned like any review
   findings (below) and recorded as the `review` row, reviewer `merged cold reviewer`.
4. **Resolve.** Every FAIL line and every `extra` is a deviation; each is reverted or amended,
   never left and never asked of the owner (worker.md **Scope**), as is a deviation call 2 returned.
   - **Revert** (the default): a fix round with new commits, never a force-push; work no approved
     AC needs also becomes a drafted follow-up.
   - **Amend**, only when an approved AC cannot pass without it: an `A-<n>` line in the
     template.md form naming that AC (`--require-ac-ref` refuses one that names none); an
     `UNTAGGED` pushed commit gets the `commit <sha>` form, since history is never rewritten.
     Copy the file into the PR (**Doc copy**). Widening an AC is a requirements change.
   - A `missing` item or `EMPTY_SLICE` is unbuilt plan work: a fix round builds it; dropping it is
     a requirements change.
   - WARN lines (`CROSS_SLICE`, `UNTOUCHED`) are dispositioned like review findings: fixed or
     accepted with a reason. `REVERTED` marks an out-of-plan path a later commit undid; the script
     judges `OUT_OF_PLAN` on the endpoint diff, so a revert clears it. Record it as resolved by
     revert, with the commit it names.

   Then rerun per **Fix-round conformance re-review** (below). The diff reviewers start once the
   script prints PASS and the reviewer (none for Exempt) reports no `extra` or `missing`.

**Review.** Then the tier's diff reviewers. Exempt: none. Routine: none besides the merged reviewer
of item 2. Full: call 2 runs no reviewer, so run each reviewer the tier requires yourself on the PR
diff (Delegate contract, report only, pre-dispatch record) when its row is missing; when its row
does not cover the PR head (**covers**, Freshness rules), rerun it per **Fix-round conformance
re-review** (below). `interrogate` takes its seats from **Interrogate seats** (below). Disposition
every finding: fixed, accepted with a reason, or deferred as a drafted follow-up. Fixes go back
through call 2 (fix round); then rerun per **Fix-round conformance re-review**. Record each review
row with base and head.

## Review tiers

First match wins, applied to the diff (or the planned change in worker.md item 6). A tier the brief
names is a floor: use the higher of the diff-derived tier and the brief's tier, Exempt < Routine <
Full. Record both in `run-state.md`'s `Tier:` line, as `diff <tier>, brief <tier>` (or `brief
none`), at each pick, keeping the higher `brief` tier already there, so a successor keeps the floor.
`plan.md`'s `Tier:` line is written at item 6 only; editing it later changes its sha256 (trigger
(a)).

| Tier | Matches | Diff reviewers | Conformance reviewer (**Conformance**, item 2) |
|---|---|---|---|
| Exempt | docs or comments only, no behavioural or factual load | none | none: the scripts only; the row records `reviewer n/a (Exempt)` |
| Full | infra-as-code, CI/CD, auth or credentials, hooks or settings, agent / skill / command definitions; more than 3 files; more than 150 changed lines; a signature other files call | `t3-pstack:interrogate` + `t3-pstack:thermos`; add `t3-pstack:blast-radius` when a called signature changed | the separate cold conformance reviewer |
| Routine | everything else | none: the ONE merged cold reviewer of **Conformance**, item 2 | the same merged reviewer |

pstack's minimum applies on top: every feature / bug-fix / refactoring diff gets at least one cold
model review. For Routine that is the ONE merged cold reviewer of **Conformance**, item 2, which
also says what a mechanical change runs and records. Full tier also needs the plan pass (worker.md
item 6). `interrogate` only reports; the disposition loop is the worker's. Exempt tier records the
review row `exempt (<reason>) @<head>` and a script-only conformance row; both satisfy the close-out
gate (`ready`, **Ready**). No independent reviewer able to run is a different row: `BLOCKED:
independent review`, which keeps **Ready** closed.

**Interrogate seats.** `t3-pstack:interrogate` runs at worker.md item 6 (the Full plan pass) and in
**Review** (the Full diff review). It starts one adversary per entry of the crew-config array key
`intake_interrogate_seats` and no others, in place of the sheet's `interrogate reviewers` line:
run-state.md `## Config`'s `| interrogate seat |` rows (`intake-config.sh resolve`; an invalid key
fails it and the worker stops), each in model-sheet format. When the key is absent from the config
file (`| interrogate seats | sheet |`), `interrogate` runs on the sheet's `interrogate reviewers`
line, as before. A configured seat that `delegate_task` rejects stops the run and is reported; never
substitute a model of the same family and never drop the seat. This skill edits no t3-pstack file
and never the model sheet: the seat list lives only in crew config.

## Fix-round conformance re-review

The one place for this rule; other files point here. It applies in every tier after any commit
that follows a `conformance` row (a fix round, a CI fix, a rebase, a merge of the default branch),
and after an amendment. An amendment's commit is the
`docs/specs/<item-slug>-amendments.md` copy, a doc-copy-only commit, but `amendments.md` no
longer matches the row's sha256, so it still reruns, and trigger (b) holds. Any other
doc-copy-only commit (**covers**, **Freshness rules**) starts no rerun. On each rerun,
`plan-conformance.sh` always reruns on the full `<base>..<head>`, with `<base>` the current
merge-base, and `intake-coverage.sh` reruns too (it reads no diff). The conformance reviewer (the
Routine merged reviewer or the Full cold reviewer; none for Exempt) reruns on `rowHead..<head>`
only, `rowHead` being the head of the latest `conformance` row. Its brief carries ONLY `plan.md`,
`amendments.md` (when it exists), the prior row's per-slice verdicts, the open `extra` / `missing`
text, the open correctness findings (Routine only; the Full conformance reviewer reports none),
all three read from the latest `conformance` row (inline or the file it names, **Conformance**
item 3), and the output of
`git -C <worktree> diff <rowHead>..<head> -- . ':(exclude)docs/specs/<item-slug>-requirements.md' ':(exclude)docs/specs/<item-slug>-plan.md' ':(exclude)docs/specs/<item-slug>-amendments.md'`
saved to a file outside the worktree and `<item-dir>` (the same cold rules as **Conformance**
item 2). It reports each touched slice as `matches`, `extra` or `missing`, and whether each prior
`missing` is now built; an untouched slice keeps its prior verdict. The Routine merged reviewer's
delta run also reports correctness findings on the delta, and the thread records BOTH a `review`
row and a `conformance` row at the new head (a mechanical change keeps its
`exempt (mechanical: <reason>) @<head>` review row, moved to the new head). The new `conformance`
row records Base = the current merge-base (as a full row does) and `delta from <rowHead>`, with
the script's current FAIL/WARN line set.

The triggers below govern the conformance reviewer, and so the Routine merged reviewer's single run.
The Full tier's diff reviewers (`interrogate`, `thermos`) do not follow them: each reruns, when its
row no longer covers HEAD, on the delta from its own `review` row's head to HEAD, not from the
`conformance` row's head. It reads the whole PR diff `<base>..HEAD` instead when `covers` returns
`NOT_ON_BRANCH` for its row, or when it has no `review` row yet (the tier rose to Full after a fix).

**Full-rerun triggers.** The reviewer reads the full `<base>..<head>` instead when ANY of these holds:
- (a) plan.md sha256 differs from the plan-pass / Approval record.
- (b) amendments.md sha256, or its presence, differs from the prior conformance row.
- (c) a requirements change under **Freshness rules**.
- (d) `intake-covers.sh` returns `NOT_ON_BRANCH` for the prior row's head.
- (e) the full-range script's FAIL/WARN line set has a line the prior row's set lacks. A
  `WARN REVERTED <path>` whose path was a `FAIL OUT_OF_PLAN <path>` in the prior row's set is a
  resolution, not a new line; an unchanged, already-dispositioned WARN is not new.
- (f) `git -C <worktree> merge-base origin/<default> HEAD` differs from the prior conformance
  row's Base, or `intake-covers.sh` lists a `merge` line: `rowHead..HEAD` would carry the default
  branch's own changes.
- (g) the prior conformance row has no reviewer verdicts (an Exempt row: the tier rose after a
  fix).

The close-out gate's "reviewer `matches` for every slice" is met by the latest full row's verdicts,
updated by the delta rows after it.

## Verify

`git -C <worktree> fetch origin`. **HEAD fast-forward:** the worktree's HEAD must equal the PR head;
when it is an ancestor of the PR head (`git -C <worktree> merge-base --is-ancestor HEAD <head>`),
run `git -C <worktree> merge --ff-only <head>` and report it in the next `DONE:`; otherwise stop (an
identity `OWNER QUESTION:`). Run the repo checks (Repo procedure) once per pass. For each active AC,
run the planned checks its unit's Unit, Live and Perf lines map to it; call 2's evidence is input,
not proof. Record result, evidence and head per worker.md **Evidence** and template.md; a manual AC
goes out as an `OWNER QUESTION:` ("owner confirmed <date>" only from that answer; the coordinator
settles a doc or content AC itself). A planned check not run, or replaced, is reported as such (with
the replacement and why), never silently passed. Post-merge AC are `unverified (post-merge)` with
the reason. Never edit an AC to make it pass; a mismatch is a requirements change. Record `verify
@<sha>`.

## Ship

Read the PR back: `gh pr view <n> -R <owner>/<repo> --json url,isDraft,title,body,headRefName,baseRefName,headRefOid`.
Fix each gap here (no owner ask), and record the `pr` row:
- **Draft:** not a draft before **Ready**: `gh pr ready <n> -R <owner>/<repo> --undo`. Head not
  `<item-slug>/main`, base not `<default>`, or a second PR for the item: an identity stop.
- **Doc copy:** the kind's copies (**Item kinds**) must be at the PR head, unless the repo's own
  rules say otherwise. Missing, or stale (its sha256 differs from its source): copy, commit in the
  worktree with the trailer `Slice: docs` and push (fast-forward). A run-state.md change never
  refreshes a copy.
- **Body:** lists every active AC not verified, with its result, and every skipped step.

**Ticket references (required).** GitHub: one line per issue the PR touches, in the full
`owner/repo#N` form: `Closes` only when every active AC of that issue is `verified` in the verify
row covering the PR head (post-merge AC excepted), else `Refs` (a parent with open sub-issues);
recheck after every verify pass. Jira: the key in the title after any conventional-commit prefix
(`feat(scope): PROJ-571 add export`), the issue URL in the body, and its GitHub sub-issues
(packet.md `## Sub-issues`) get lines by the GitHub rule.

CI is bounded: on red run `t3-pstack:fix-ci` (Delegate contract: fix CI only, push the PR branch
fast-forward only, each commit's trailer `Slice: U<n>` or `Slice: docs`), then re-run
**Conformance** (per **Fix-round conformance re-review**) and **Verify**. Stop when checks are green
or a human blocker is named; never the `babysit` playbook's drive mode.

## Ready

The PR stays draft until `intake-gate.sh <item-dir> <worktree> ready --exec` prints `MARKED ready
#<n> @<sha40>`. Run it once a review row, a verify row and a conformance row (script PASS; for
Routine and Full, reviewer `matches` for every slice; for Exempt, script PASS alone, with `reviewer
n/a (Exempt)`) all cover the current PR head, the copies are current and CI is green or its blocker
named. A `FAIL <kind>` sends the run back: `REVIEW`, `STALE`, `NOT_ON_BRANCH`, `BLOCKED`, `MATCHES`
to **Conformance**; `AC` to a fix round (dropping the AC is a requirements change); `STALE_COPY` to
**Doc copy**; `SCOPE` to **Resolve**; `HEAD` to **HEAD fast-forward**; `HEAD MOVED` (ready undone)
to **Conformance** at the new head. On `MARKED`, set run-state.md's Status Delivered (every active
AC verified) or Partial, and post `DONE: ready <owner>/<repo>#<n> @<sha40>` whose body holds `Plan
conformance:` with the covering row's first line, and every active AC not verified, with its result.

**PR-tied writes before merge** (a ticket comment or a Jira transition that reports the PR as ready)
run only right after a fresh `intake-gate.sh <item-dir> <worktree> ready` OPEN at the current head
in the same pass, each with read-back (worker.md **Ticket writes**). The worker never merges: the
coordinator offers and merges (coordinator.md **Merge**) and replies `LANDED`.

## After merge

On the consumed `LANDED` reply, or a Resume that finds the PR merged. Run git with `git -C
<primary>`, and never remove this thread's own checkout.

1. **Gate.** `intake-gate.sh <item-dir> - land` must print `LANDED #<n> @<sha40>`; anything else:
   write nothing and report it (`OWNER QUESTION:`). Then
   `gh pr view <n> -R <owner>/<repo> --json state,headRefName,headRefOid,isCrossRepository`.
2. **PR-tied writes after merge**, only after that `LANDED`, each with read-back (worker.md
   **Ticket writes**): a `Closes` issue still open (`gh issue view <N> -R <owner>/<repo> --json state`,
   for example when the PR merged into a branch other than the default) is closed; a Jira item's
   done transition and the merged-result comment with the PR link. Only the item's own tickets.
3. **Eligibility set.** Build ONE list up front from the Run log: the item worktree and branch
   `<item-slug>/main` (the **Checkout** line), each piece branch `<item-slug>/<p>` (its piece
   worker removed its worktree on `INTEGRATED`), and one entry per `dispatch` line that records a
   worktree or branch, with its task id, path and branch. An entry is **kept**, with the reason:
   - **Running:** for a task the Run log attributes to this thread (**Another owner's task**, operations/ownership.md), its `task_status` is not terminal, or shows `hasPendingChildRuns`, unless the task is a stall per **Helper wait** (operations/worker.md): read it, `task_cancel` it, and confirm with `task_status` that it is terminal; the entry is then judged on the rules below.
     A descendant run in progress, `pendingRequestCount` above 0, or an inspection you could not complete keeps it Running.
     Another owner's task is handled per **Another owner's task** (operations/ownership.md): a settled stall, a `thread_not_found` thread or a completed task is not kept Running, and a live one keeps it Running and is checked again after the **Helper wait** interval.
     A task a completion line already covers is skipped. An `in-thread` entry is judged per **Line shapes** (**Another owner's task**, operations/ownership.md), never by `task_status`.
   - **Identity mismatch:** the `git worktree list --porcelain` entry at the recorded path has
     another branch (match by the record, never by branch name; no entry and no dir: removed).
   - **Locked:** the worktree's entry has a `locked` line.
   - **Dirty:** `git -C <path> status --porcelain --ignored` lists anything but caches.
   - **Not landed:** its worktree HEAD or branch tip (local or `ls-remote`) fails
     `git merge-base --is-ancestor <sha> <headRefOid>`.
   - **Retained:** the owner asked to keep it.

   The rest is the **eligible set**. The items below act only on eligible entries; an entry that
   fails one becomes kept, with the reason, and drops out of the items after it.
4. When the primary clone is on the default branch (`git branch --show-current`), run
   `git pull --ff-only`. Otherwise report it; never switch the primary's branch.
5. Each eligible worktree: `git worktree remove <path>` (never `--force`, never `rm -rf`).
6. Each eligible local branch, `<item-slug>/main` included: read its tip ONCE
   (`git rev-parse --verify --quiet refs/heads/<branch>`; none: gone); it must be an ancestor of
   `<headRefOid>` and checked out in no worktree; then `git update-ref -d refs/heads/<branch> <tip>`
   (atomic on `<tip>`). A failed check keeps it. Never `--force`.
7. Remote branches of eligible entries, unless `isCrossRepository` is true; skip a branch whose
   `git ls-remote --heads origin <branch>` is empty. `<item-slug>/main`:
   `git push --force-with-lease=<item-slug>/main:<headRefOid> origin :<item-slug>/main`. Any other
   (a piece or helper branch), only when its `ls-remote` tip passes
   `git merge-base --is-ancestor <tip> <headRefOid>`: `git push --force-with-lease=<b>:<tip> origin :<b>`.
8. Each eligible helper's T3 thread, if it has one: settle it (`t3_thread_organize`, action
   `settle`), confirm it is idle, then run the delete tool (`intake-config.sh delete-tool`) on it.
   Refused as running: wait for idle and retry once; `not-found`: already gone. Never archive it.
9. Log `<date time> | step-13 | cleanup | head <default branch sha> | removed <paths>; kept <paths and reasons>`.
10. Unless a kept entry is still running (cleanup reruns for it later): worker.md item 13, whose
    `DONE: cleaned` names what was removed and kept, with the reasons and any thread the delete
    tool could not delete. Release the lock after that post, last.

## Freshness rules

Every Chain artifacts row records base and head SHAs. Whether a review, verify or conformance row
**covers** HEAD is decided by `intake-covers.sh`, given the worktree, the item slug, the row's head
and HEAD. It covers when the heads are equal, or the row's head is an ancestor and every commit
since touches only the doc copies `docs/specs/<item-slug>-requirements.md`, `-plan.md` and
`-amendments.md` (exact names, no merge, no rename onto one): doc-only commits never invalidate.
Exit 0 `COVERS`; exit 1 `DELTA <n> commits behind` (later lines name each merge and file); exit 3
`NOT_ON_BRANCH`, a full re-review; exit 2 is an error, never a pass. Use this one predicate wherever
a row's coverage is judged (**Conformance**, **Ready**, Resume; the primary clone stands in for a
removed worktree). The plan pass covers `plan.md` only while its sha256 matches the recorded one. A
conformance row also needs the current `amendments.md` sha256 (or its absence) to match the recorded
one: a new amendment changes what the script accepts, so the row reruns.

- Any other commit after a review, verify or conformance row (fix, CI fix, rebase, squash)
  invalidates it, whether or not the row head is an ancestor. Verify reruns on HEAD; review and
  conformance rerun per **Fix-round conformance re-review**. Resume at the earliest invalidated
  stage and log a `freshness` line.
- Report the script's verdict: "N commits behind HEAD", or "not on branch" (never a count), which
  needs a fresh full review, not a delta.
- Apply this check on resume and after every tree change in the current run.
- Marking ready and every PR-tied write: the gates of **Ready** and **After merge**.
- A requirements change (an owner answer that changes an AC, a refetch diff of an adopted run's ticket, an AC mismatch, call 2 stopping for scope) reopens nothing until its helpers are handled: past call 2, first cancel and confirm them, before packet.md, plan.md, requirements.md or a snapshot changes:
  `task_cancel` each of this thread's tasks the Run log attributes to it, and any task this thread started that the Run log does not list yet, and confirm each with `task_status` (terminal; a task that still reads not terminal or shows `hasPendingChildRuns` is checked per **Helper wait** (operations/worker.md): a stall does not block once cancelled and confirmed terminal, while a descendant run in progress, `pendingRequestCount` above 0, or an inspection you could not complete still blocks).
  Another owner's task is never `task_cancel`ed or `task_status`ed here: it is handled per **Another owner's task** (operations/ownership.md).
  When a task still blocks, stop the requirements change: log `freshness | requirements change blocked by <task ids> | head <sha> | trigger <kind>: <AC ids>` (`<kind>` one of `refetch diff`, `user edit`, `AC mismatch`, `poteto-mode scope stop`) and hold: a held stop keeps the lock and the pin (not a terminal stop) and posts an `OWNER QUESTION:` naming each blocking task link, never `DONE: terminal stop:`.
  Nothing is rewritten and no row reopens until the confirm passes; Resume reruns the confirm while that `blocked by` line has no later `freshness | helpers cancelled` line (operations/resume.md).
  When `<kind>` is `refetch diff`, also write the blocked fetch (same format as `snapshot.md`) to `snapshot.blocked.md` beside it; `snapshot.md` stays the comparison base until the confirm passes.
  Once no task blocks, run the reopen part first: update packet.md (adopted: requirements.md) and plan.md for the affected AC and invalidate every later row for them; for a `refetch diff` trigger with `snapshot.blocked.md` present, then rewrite `snapshot.md` from it and remove it. Then log `freshness | helpers cancelled: <task ids> | head <sha> |` (past call 2 only). Past call 2, the rest runs only after that line; before it, right after the reopen part.
  The rest: `intake-gate.sh <item-dir> - ac-delta`, whose `REAPPROVE` posts a new packet question (worker.md item 8); the consumed `APPROVED` writes a new snapshot (item 9); then call 2 with consolidated scope (**Delivery choice** picks its Delivery line). Commits already on the branch are amended or reverted with new commits, never force-pushed.
