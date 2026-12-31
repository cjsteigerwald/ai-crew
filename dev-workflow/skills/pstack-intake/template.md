# Run file templates

A worker creates its item files in `<item-dir>` from the blocks below, every path absolute,
under its hold (operations/worker.md). Fill every section; a section with nothing to say gets
"None" with a reason. No secrets or token values. The coordinator writes `prompt.md` (the owner's
text, never edited) and its own files (**Coordinator files**).

- `packet.md` holds what the owner approves; `plan.md` (full items only) the R7 plan. The
  approved snapshot `approvals/<k>/` copies both (`intake-gate.sh` `approve`).
- `run-state.md` holds how the item is going. It names local paths and thread ids, so it is
  never copied into the target repo; neither are `prompt.md`, `outbox.md`, `inbox.md`,
  `handoff.md` and `approvals/`.

## packet.md

`intake-gate.sh` hashes the canonical fields: each AC row's `Text` and `Disposition` cells,
`## Files`, `## Pieces`, `## Sub-issues` and `## Planned issues`. Everything else is editorial.
packet.md carries no Approvals line. A short item (call 1 stopped at its step 1) has no plan.md:
its `## Files` is the one unit `S1`.

```markdown
# <item title>

## Restatement
<the goal and the smallest change, in plain words>

## Acceptance criteria
| Id | Text | Disposition | Verification method |
|---|---|---|---|
| AC-1 | Given <state>, when <action>, then <observable result> | active / deferred / dropped | automated: `<command>` / manual by owner / post-merge |

## Assumed by the agent
- <fact>: assumed (agent) <evidence: file:line or command and output line>

## Deferred
- <question>: deferred (owner) <date>: "<the owner's words>"

## Changes to your plan
- <each edit to an owner-supplied plan, with why> / none (no owner plan)

## Plan pass
<Full: round <n>/2, findings dispositioned in plan.md; round-2 leftovers here> / n.a. (<tier>)

## Files
- `<path>` (short items: every path the change may touch)

## Pieces
- <piece>: units <U<n>, ...> / none (one worker)

## Sub-issues
- <title>: units <U<n>> / none (single PR)

## Planned issues
- <title>: <why> / none
```

## plan.md (R7)

Call 1 writes it in the multi-phase-plan format; `intake-coverage.sh`, `plan-conformance.sh` and
`intake-gate.sh` read it. A unit's `Files:` and `Tests paths:` are the paths it may change; its
`Unit:`, `Live:` and `Perf:` lines are its verification; ticking a box changes no hash.

```markdown
# <item title> plan

Tier: <Exempt | Routine | Full> (<matching rule>). Endpoint: one draft PR.

## U<n>. <title>

- [ ] Depends on: <U<m> / none>
- [ ] Files: `<path>`, `<path>`
- [ ] Tests paths: `<path>/` / none
- [ ] Change: <what changes>
- [ ] Result: <the observable result>
- [ ] Unit: <test file or name>: <what it proves>
- [ ] Live: <command, request or UI step>; pass when <exact output or state>
- [ ] Perf: <metric, probe, threshold> / n/a: <reason>
- AC map: AC-<n>, AC-<m> (<which check proves each>)
```

List AC ids singly, no ranges. Every commit carries the git trailer `Slice: U<n>` (`Slice: S1`
for a short item), or `Slice: docs` for the `docs/specs/<item-slug>-requirements.md`, `-plan.md`
and `-amendments.md` copies, in the message's last paragraph with any `Co-Authored-By:` line.

## run-state.md

```markdown
# <item-slug> run state

State: active | handing-off
Successor-title: <title> (N+1)          (handing-off only)
Lock: released | left-held gen <g>      (handing-off only)
Implementation playbook: <feature / bug-fix / refactoring / ...>

## Config
<the `intake-config.sh resolve` block>
| repo | <owner>/<repo> |
| primary clone | <absolute path> |

## Repo procedure
Read <date> @<origin/<default> sha>
- Rule: "<quoted repo rule>" (<file>)
- Checks: lint `<command>`; test `<command>`; build `<command>` / none named

## Status
<Draft | Approved | Partial | Delivered | Cancelled>: <last completed step>
Tier: <Exempt | Routine | Full> (<matching rule>; diff <tier>, brief <tier> / brief none)

## Verification
| AC | Result | Evidence | Head |
|---|---|---|---|
| AC-1 | verified / failed / unverified / unverified (post-merge) / not delivered | `<command>` -> `<output line>`, `<item-dir>/evidence/<file>`, or "owner confirmed <date>" | <sha> |

Repo checks: `<lint/test/build commands>` -> <pass/fail> @<sha>

## Follow-ups
- F-<n>: <title> (<item-dir>/followups/F-<n>.md) drafted / created <url> / not chosen

## Chain artifacts
| Stage | Base | Head | Record | Date |
|---|---|---|---|---|
| plan pass | - | plan.md sha256 <first 12 hex> | interrogate round <n>/2, findings dispositioned / n.a. (Exempt or Routine) | <date> |
| approval | - | base <sha40> | approvals/<k>/, R-<n> | <date> |
| poteto-mode run | <base sha> | <head sha> | playbook <chosen>, PR #<n>, worktree <path>, branch <item-slug>/main, ledger: Run log `dispatch` lines of <date time> | <date> |
| conformance | <merge-base sha> | <sha> | `plan-conformance: PASS\|FAIL <n> deviations @<sha>`; FAIL/WARN lines <the script's lines after its first, sorted> / none; coverage PASS; reviewer <target>: <U<n> (short: S1) matches / extra / missing, one per unit, open extra / missing text and (Routine) open correctness findings text, inline or in a file under <handoffs_dir>/<docKey>/> / reviewer n/a (Exempt); amendments <A-ids> / none, sha256 <first 12 hex> / none; delta from <rowHead> (a fix-round delta row only) | <date> |
| review | <sha> | <sha> | <reviewers>: <n> fixed, <n> accepted, <n> deferred (Routine: reviewer `merged cold reviewer`) | <date> |
| review | - | <sha> | exempt (<reason>) @<head>; a mechanical Routine change: exempt (mechanical: <reason>) @<head> | <date> |
| review | - | - | BLOCKED: independent review (<missing reviewers>) | <date> |
| verify | - | <sha> | <n>/<m> verified; <AC-n>: failed / not delivered / unverified (<reason>) | <date> |
| pr | <base branch> | <sha> | #<n>, head <item-slug>/main, isDraft true, checks <state> | <date> |

## Run log
- <date time> | <owner / step-N / resume / freshness / pause / cancel / dispatch> | <event> | head <sha or -> | <note>
```

## amendments.md skeleton

Write `<item-dir>/amendments.md` from this block for the first amendment; until then pass `-` to
the checker. One line per amendment, appended, never edited. A new amendment names the approved
AC it is needed for (`plan-conformance.sh --require-ac-ref`); an adopted run's lines up to its
`Legacy amendments through:` keep the old form.

```markdown
# <item-slug> amendments

A-<n>: U<n> +<path or behaviour>: AC-<m> needs it: <why> (<YYYY-MM-DD>)
A-<n>: commit <sha, 7+ hex> Slice: <U<n> | docs>: AC-<m> needs it: <why> (<YYYY-MM-DD>)
```

A single-word `+<path>` (a glob, or a path ending in `/`, also works) allows that path for the
unit; a `+<behaviour>` with spaces records the amendment and allows no file. A `commit` line tags
a commit that was pushed without a `Slice:` trailer, since history is never rewritten.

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
`landed`, `Delivered`, `stopped` (a `DONE: terminal stop:`). The scripts append the `## Mail log` (ack, handling, seen, question,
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
