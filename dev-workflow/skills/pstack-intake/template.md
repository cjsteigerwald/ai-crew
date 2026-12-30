# Run file templates

Step 1 creates two files in `<handoffs_dir>/<docKey>/` from the blocks below, every path
absolute. Only the intake thread holding the Owner lock writes them; poteto-mode and delegates
report their rows and Run log lines. Fill every section; a section with nothing to say gets
"None" with a reason. No secrets or token values.

- `requirements.md` holds what the user approved. Step 10 copies it into the target repo as
  `docs/specs/<docKey>-requirements.md` (**Doc copy**).
- `run-state.md` holds how the run is going. It names local paths and thread ids, so it is
  never copied into the target repo.

## requirements.md

```markdown
# <docKey>: <ticket title>

## Ticket
| Field | Value |
|---|---|
| Tracker | github / jira |
| Host | <github.com or Jira site> |
| Repo / project | <owner/repo or PROJ> |
| Id | <N or PROJ-571> |
| URL | <canonical URL> |
| docKey | <owner-repo-N or PROJ-571> |

## Linked items
| Item | Class | Evidence |
|---|---|---|
| <owner/repo#N or KEY> | Equivalent / Parent / Dependency / Related | <link type or quoted line> |

## Story
As a <who>, I want <what>, so that <why>.

## Scope
**In scope**
- <behaviour / component>

**Out of scope**
- <item>: <why, or owning ticket>

## Constraints
- <non-functional limit, rollout or dependency the work must respect (checklist rows 7-9)>

## Gap table
<final checklist ratings with reasons; each contradiction (row 13) with both statements, where
each lives and its resolution; deferred rows show "deferred (user) <date>">

## Acceptance criteria
| Id | Text | Disposition | Verification method |
|---|---|---|---|
| AC-1 | Given <state>, when <action>, then <observable result> | active / deferred / dropped | automated: `<command>` / manual by user / post-merge |

## Decision log
- Q: <question> -> A: <answer> (<date>)

## Approvals
- <date>: requirements Ready (user OK) / plan approved (user), plan.md sha256 <first 12 hex>
```

## run-state.md

```markdown
# <docKey> run state

## Fetched snapshot
| Field | Value |
|---|---|
| Fetched | <YYYY-MM-DD>, source <api / mcp / pasted by user> |
| Title | <title at fetch> |
| Body | sha256 <first 12 hex> / first line: "<first line>" |
| Snapshot | <handoffs_dir>/<docKey>/snapshot.md (full body and comments, primary and Equivalents, per-source id, timestamp, hash); resume diffs against it |

## Config
| Key | Value |
|---|---|
| workspace_root | <absolute path> |
| coordinator_home | <absolute path> |
| handoffs_dir | <absolute path> |
| t3_worktrees_dir | <absolute path> |
| pstack-intake path | <absolute path to skills/pstack-intake/SKILL.md> |
| primary clone | <absolute path> |

## Repo procedure
Read <date> @<origin/<default> sha> (step 0, item 5; each Resume rewrites it)
- Rule: "<quoted repo rule>" (<file>)
- Checks: lint `<command>`; test `<command>`; build `<command>` / none named

## Status
<Draft | Ready | Partial | Delivered | Cancelled>: <last completed step; skipped steps and what each lost>
Tier: <Exempt | Routine | Full> (<matching rule>; diff <tier>, brief <tier> / brief none)

## Verification
| AC | Result | Evidence | Head |
|---|---|---|---|
| AC-1 | verified / failed / unverified / not delivered | `<command>` -> `<output line>` or "user confirmed <date>" | <sha> |

Repo checks: `<lint/test/build commands>` -> <pass/fail> @<sha>

## Chain artifacts
| Stage | Base | Head | Record | Date |
|---|---|---|---|---|
| requirements | - | <sha> | Ready (user OK) | <date> |
| architect sketch | <sha> | <sha> | <sketch path> / n.a. | <date> |
| figure-it-out | - | <sha> | phase list <path> / n.a. | <date> |
| plan | - | <sha> | <handoffs_dir>/<docKey>/plan.md, approved | <date> |
| tickets | - | - | <sub-issue ids, each against its slice; Jira: GitHub parent owner/repo#N first> / none (single slice); written into plan.md before the plan pass (step 6, item 4) | <date> |
| plan pass | - | plan.md sha256 <first 12 hex> | interrogate, findings dispositioned / n.a. (Exempt or Routine) | <date> |
| handoff | - | - | <handoffs_dir>/<docKey>/handoff.md; memory <path> / skipped (no memory directory); runner: this thread / fresh <thread link> (step 6, item 7) | <date> |
| poteto-mode run | <base sha> | <head sha> | playbook <chosen> (hint <plan's suggestion>), PR #<n>, worktree <path>, branch <docKey lowercase>/main, ledger: Run log `dispatch` lines of <date time> | <date> |
| conformance | <merge-base sha> | <sha> | `plan-conformance: PASS\|FAIL <n> deviations @<sha>`; FAIL/WARN lines <the script's lines after its first, sorted> / none; coverage PASS; reviewer <target>: <S<id> matches / extra / missing, one per slice, open extra / missing text and (Routine) open correctness findings text, inline or in a file under <handoffs_dir>/<docKey>/> / reviewer n/a (Exempt); amendments <A-ids> / none, sha256 <first 12 hex> / none; delta from <rowHead> (a fix-round delta row only) | <date> |
| review | <sha> | <sha> | <reviewers>: <n> fixed, <n> accepted, <n> deferred (Routine: reviewer `merged cold reviewer`) | <date> |
| review | - | <sha> | exempt (<reason>) @<head>; a mechanical Routine change: exempt (mechanical: <reason>) @<head> | <date> |
| review | - | - | BLOCKED: independent review (<missing reviewers>) | <date> |
| verify | - | <sha> | <n>/<m> verified; <AC-n>: failed / not delivered / unverified (<reason>) | <date> |
| pr | <base branch> | <sha> | #<n>, head <docKey lowercase>/main, isDraft true, checks <state> | <date> |

## Run log
- <date time> | <step n / resume / freshness / pause / cancel / dispatch / owner> | <event> | head <sha or -> | <note>
```

## plan.md skeleton

Write `<handoffs_dir>/<docKey>/plan.md` from this block (step 6, item 3). Every slice keeps its
Verification block; a slice without one fails the coverage check.

```markdown
# <docKey> plan

Tier: <Exempt | Routine | Full> (<matching rule>; diff <tier>, brief <tier> / brief none). Endpoint: one draft PR.
Design: <sketch path / none>. Phases: <phase list path / single phase>.

## S<id>: <goal in plain words>
- AC: <AC ids>
- Files: <paths it expects to touch, comma-separated, each in backticks>
- Tests paths: <adjacent test paths or globs this slice may add or change (a path ending in / covers everything beneath) / none>
- Suggested playbook: <feature / bug-fix / refactoring> (a hint; poteto-mode routes)
- Sub-issue: <owner/repo#N / none (single slice)>; Blocked by: <S<id> / none>

### Verification
- Tests: <file or test name>: <what it proves>
- Live check: <command, request or UI step>; pass when <exact output or state>
- Perf: <metric, probe, threshold> / n/a: <reason>
- AC map: <AC-n>: <which check proves it> (<automated command / manual by user / post-merge>); <AC-m>: ...

## Coverage check
<the first line of intake-coverage.sh: PASS, or FAIL and what fails>
```

`scripts/intake-coverage.sh` parses these lines (rules in its header); list AC ids singly, no ranges.

`dev-workflow/scripts/plan-conformance.sh <plan.md> <amendments.md|-> <worktree> <base> <head>`
checks a diff against this plan: each `## S<id>:` heading starts a slice, and its `Files:` and
`Tests paths:` lines are the paths that slice may change. Adjacent tests belong under
`Tests paths:`, so a slice's own tests are never a deviation. Every commit carries a git
trailer `Slice: S<id>`, or `Slice: docs` for the `docs/specs/<docKey>-requirements.md`, `-plan.md` and `-amendments.md` copies, in the
message's last paragraph with any `Co-Authored-By:` line (git ignores trailers anywhere else).
Pass `<handoffs_dir>/<docKey>/plan.md`, not the PR copy, and `git merge-base <target> <head>`
as `<base>`.

## amendments.md skeleton

Write `<handoffs_dir>/<docKey>/amendments.md` from this block when the owner approves the first
deviation; until then pass `-` to the checker. A separate file keeps plan.md and its plan-pass
hash unchanged. Step 8 copies it into the PR as `docs/specs/<docKey>-amendments.md` after each
amendment, and step 10 checks the copy is current. One line per
approved deviation, appended, never edited.

```markdown
# <docKey> amendments

A-<n>: S<id> +<path or behaviour>: <why it is needed> (owner, <YYYY-MM-DD>)
A-<n>: commit <sha, 7+ hex> Slice: <S<id> | docs>: <why> (owner, <YYYY-MM-DD>)
```

A single-word `+<path>` (a glob, or a path ending in `/`, also works) allows that path for S<id>;
a `+<behaviour>` with spaces records the approval and allows no file. A `commit` line tags a commit
that was pushed without a `Slice:` trailer, since history is never rewritten.

## Coordinator files

The coordinator ([operations/coordinator.md](operations/coordinator.md)) writes these under its
hold. `<intake-root>/coordinator.md` is rewritten whole at each claim and handoff step; the lock
owner file, not `Current:`, is the authority for who is coordinator.

```markdown
# pstack-intake coordinator

Current: <threadId>
Generation: <g>
State: active | handing-off
Title: <this thread's title>
Slug: <coord-slug>
Successor-title: <title> (N+1)       (handing-off only)
Lock: released | left-held gen <g>   (handing-off only)
```

`<coord-dir>/registry.md`: one row per item. States: `queued`, `running`, `moving`, `offered`,
`landed`, `Delivered`. The scripts append the `## Mail log` (ack, handling, seen, question,
nudged, checked) in their own format; an adopted item's row is the one `intake-adopt.sh` writes.

```markdown
# <coord-slug> registry

| Item | State | Dir | Worker, PR, notes |
|---|---|---|---|
| <item-slug> | running | <item-dir> | worker t3-thread://v1/<threadId> gen <g>; PR <owner>/<repo>#<n> |
```

`<coord-dir>/handoff.md` (H2): the coordinator's handoff record and S5's vault source.

```markdown
Role: coordinator. Load dev-workflow:coordinate-threads first.
Predecessor: t3-thread://v1/<threadId> gen <g>
vault: pending
Offered: <item-slug> #<n>, ...   (or none)
Nudged: <item-slug> <threadId> <pass>, ...   (open records, or none)
Checked: <item-slug> <pass>, ...   (each moving row's last, or none)
Pending owner questions: <M-id or Q-id>, ...
Queued and running items: <the registry rows>
Owner rules in force: <...>
```
