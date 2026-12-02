# Requirements doc template

Copy the block to `<handoffs_dir>/<docKey>/requirements.md`, with `<handoffs_dir>` and every
other Config path written as an absolute path. Only the coordinator
writes it; workers report their rows and Run log lines. Step 10 copies it into the target repo
as `docs/specs/<docKey>-requirements.md`, a snapshot at PR time. Fill every section; a section
with nothing to say gets "None" with a reason. No secrets or token values.

```markdown
# <docKey>: <ticket title>

## Fetched snapshot
| Field | Value |
|---|---|
| Tracker | github / jira |
| Host | <github.com or Jira site> |
| Repo / project | <owner/repo or PROJ> |
| Id | <N or PROJ-571> |
| URL | <canonical URL> |
| docKey | <owner-repo-N or PROJ-571> |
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
| coordinate-threads path | <absolute path to skills/coordinate-threads/SKILL.md> |
| pstack-intake path | <absolute path to skills/pstack-intake/SKILL.md> |
| primary clone | <absolute path> |

## Status
<Draft | Ready | Partial | Delivered | Cancelled>: <last completed step; skipped steps and what each lost>
Tier: <Exempt | Routine | Full> (<matching rule>)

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

## Gap table
<final checklist ratings with reasons; deferred rows show "deferred (user) <date>">

## Acceptance criteria
| Id | Text | Disposition | Verification method |
|---|---|---|---|
| AC-1 | Given <state>, when <action>, then <observable result> | active / deferred / dropped | automated: `<command>` / manual by user / post-merge |

## Decision log
- Q: <question> -> A: <answer> (<date>)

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
| plan pass | - | plan.md sha256 <first 12 hex> | interrogate, findings dispositioned / n.a. (Routine) | <date> |
| handoff | - | - | <handoffs_dir>/<docKey>/handoff.md; memory <path> / skipped (no memory directory); coordinator: this thread / fresh <thread link> (step 6, item 7) | <date> |
| implemented S<id> | <parent sha before> | <parent sha after> | playbook <chosen by poteto-mode> (hint <plan's suggestion>), fast-forwarded onto the parent from <docKey lowercase>/s<id> @<slice sha>; or "superseded by s<id>-r<n> @<parent sha>" (requirements-change barrier) | <date> |
| review | <sha> | <sha> | <reviewers>: <n> fixed, <n> accepted, <n> deferred | <date> |
| review | - | <sha> | exempt (<reason>) @<head> | <date> |
| review | - | - | BLOCKED: independent review (<missing reviewers>) | <date> |
| verify | - | <sha> | <n>/<m> verified | <date> |
| pr | <base branch> | <sha> | #<n>, head <docKey lowercase>/main, isDraft true, checks <state> | <date> |

## Run log
- <date time> | <step n / resume / freshness / pause / cancel / dispatch> | <event> | head <sha or -> | <note>
```
