# pstack intake: intake (steps 1-5)

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting in this stage.

## 1. Resolve and fetch

Resolve the reference ONCE into: tracker, host, repo or project, id, canonical URL, docKey.

**Readiness-only.** For "is this ticket ready", step 1 only resolves and fetches: no
read-only or leftover-branch check, no step 0 items 3-5, and nothing written under
`<handoffs_dir>/<docKey>/` (no directory, lock, snapshot or run files). When
`requirements.md` already exists, read it and `run-state.md` without **Takeover** (a legacy
run doc has no `run-state.md`: read `requirements.md` alone, operations/resume.md **Legacy run
doc**, and never migrate it here), report their Status and Gap table, and suggest
"continue <docKey>" (no **Resume**). Pin and register still run (Invariant 1).

| Input | Tracker | docKey |
|---|---|---|
| `owner/repo#N`, `https://github.com/owner/repo/issues/N` | github | `<owner>-<repo>-<N>` |
| `#N` | github; repo from the user or the coordinator home's repo index, never from a checkout | `<owner>-<repo>-<N>` |
| `PROJ-571`, a Jira `/browse/PROJ-571` URL | jira | `PROJ-571` |

Every GitHub command carries `-R <owner>/<repo>`. The code repo is the issue's repo unless the
user names another; for Jira, take it from the user or the index. The **index** is the Repos
list in `<coordinator_home>/CLAUDE.md`, when the coordinator home has one. The primary clone is
the repo's path under `<workspace_root>` from the index; without an index entry, it is the
clone under `<workspace_root>` whose `origin` names `<owner>/<repo>` (ask when there is none
or more than one). Check the repo's index entry: stop on a read-only repo, since step 7 pushes
a branch there (a terminal stop, step 0). Without an entry, ask the user whether the repo is
read-only. Before deciding this is a first entry: if `<handoffs_dir>/<docKey>/requirements.md`
exists, go to **Resume**. Otherwise run `git -C <primary> fetch origin`, then
`git -C <primary> ls-remote --heads origin '<docKey lowercase>/main'`; a run branch with no
`requirements.md` is left from an earlier run, so ask the user before continuing (declining is
a terminal stop, step 0), unless **Start over** (operations/interruption.md) already
reconciled it.

- **GitHub:** `gh issue view <N> -R <owner>/<repo> --json number,title,body,labels,assignees,milestone,state,url`
  and `gh issue view <N> -R <owner>/<repo> --comments`.
- **Jira:** Atlassian MCP `getJiraIssue` when those tools are listed. Else REST
  `curl -u "$JIRA_EMAIL:$JIRA_API_TOKEN" "https://<site>/rest/api/3/issue/<KEY>?expand=renderedFields"`,
  site from a Jira conventions skill if listed, otherwise ask. No credentials: ask the user to
  paste the ticket text and record "pasted by user" as the fetch source.
- **Linked items:** fetch each and classify as exactly one of Equivalent (identity evidence:
  link type, "mirrors"/"tracked in", same key in title, or user confirms), Parent, Dependency,
  Related. Record the evidence line for each. A plain remote link is Related. A dependency's AC
  never becomes this item's AC. Writebacks go only to the primary item and confirmed
  Equivalents.

Done when the Ticket and Fetched snapshot fields in [template.md](../template.md) are all
known. Then create `<handoffs_dir>/<docKey>/` and **Claim** the **Owner lock** (generation 1);
a failed claim applies **Stale lock** (a live owner or task still stops it, so a real
concurrent start is refused; a crashed first claim is recovered on the user's yes). After
**Start over** the directory and lock already exist and this thread holds them: log `owner |
claimed gen <n> (start over, held) | head <sha> | thread <link>` with the generation it holds
as the new Run log's first line instead. Then write `snapshot.md` there (normalized full body
and comments of the primary and each Equivalent, each with source id, timestamp and hash), and
create `requirements.md` and `run-state.md` there from [template.md](../template.md): Status
Draft, Fetched snapshot referencing `snapshot.md`, Config filled with step 0's five values and
the primary clone path, and a Run log opening with the claim line. Save `requirements.md` after
each step-3 answer. Then finish step 0, items 3-5.

## 2. Gap analysis

Rate every row of [checklist.md](../checklist.md) Present / Vague / Missing, each with a one-line
reason citing where (description, comment by X on date, linked item). Missing means you looked
in every fetched source. An AC is Present only if testable as written. Conflicts between
sources go in the Contradictions row with both statements and where each lives. Show the table,
then the ordered question agenda. For "is this ticket ready", stop here with the verdict, a
terminal stop (step 0): this run holds no lock, so it only deregisters.

## 3. Close the gaps (HARD GATE)

1. Run `t3-pstack:in-your-own-words` on the ticket plus the gap table: restate goal and
   problem. Done when the user confirms or corrects the restatement.
2. When the ask is broad and shallow, run `t3-pstack:sharpen` on it; offer its rewrite as an
   option, never adopt it silently.
3. Work the agenda one question per message (see **Controls**). You may propose draft AC,
   phrased testably; the user accepts, edits, or rejects each. Log `Q -> A (date)`. Re-rate
   after each answer.
4. If the work clearly exceeds one session, record "multi-session: figure-it-out in step 6" and
   keep closing gaps.
5. Ask (see **Controls**) who owns the repo (ours, or another team's: ask before changing) and
   who merges the PR (the user, or this session once the user approves). Log both answers in
   the Decision log and the Run log; step 11 depends on who merges.

**Gate:** zero Vague or Missing rows and zero unresolved contradictions, except rows the user
explicitly deferred or marked out of scope (recorded with their words). No design, plan, or code
before the gate passes. "Just build it" does not pass the gate: name the open rows, offer to
defer each explicitly, and ask the next question.

## 4. Requirements doc

Fill the remaining sections of `<handoffs_dir>/<docKey>/requirements.md`. Fill the AC
table: every AC numbered `AC-n`, disposition active / deferred / dropped, verification method
automated command / manual by user / post-merge. Status Draft. Show the doc; only after the
user's OK, append it to Approvals, set `run-state.md`'s Status Ready and log it.

## 5. Writeback offers

Ask ONE multi-select question (**Controls**), one option per write, each skippable: per
primary item and confirmed Equivalent, a GitHub `gh issue comment -R ...` with the settled AC
or `gh issue edit -R ... --body-file`, or a Jira comment via MCP or REST. Make only the
chosen writes.

**Own ticket writes.** After every ticket write this thread makes (here, step 6's Jira
comment, step 11, **Cancel**, step 12), re-read the item and compare it with `snapshot.md`
plus that write. Bodies are compared normalized (trimmed, LF line endings); timestamp and hash
fields are ignored. Two checks run on every read-back, independently of each other:

- **Write confirmed?** An edit is confirmed when the read-back body equals the written text. A
  comment is confirmed when the read-back has a comment with the id the create call returned,
  this account as author, and text equal to the posted text, both canonicalized (trimmed, LF
  line endings, each run of whitespace collapsed to one space). For Jira, when the create call
  returned the stored body, compare the read-back body with that stored body in the same
  representation: re-read it in the format the create call returned (both ADF, or both wiki
  markup), or render both to plain text as below. Otherwise render
  BOTH sides to plain text before canonicalizing: the read-back from ADF or wiki markup, the
  posted text by stripping its markdown or wiki markers (list bullets and numbers, heading,
  emphasis, code and link markup, keeping link text), so a formatted comment can confirm.
  Matching id and author alone never confirm it: a comment someone edited before the
  read-back, or whose content cannot be shown equal, is not confirmed. A transition or close is
  confirmed when the read-back state is the one set; the fields the tracker sets together with
  that state change (Jira resolution, status category and resolved date; GitHub `closed_at`,
  `closed_by` and `state_reason`) are part of that write, not a difference. An unconfirmed write is logged
  `step <n> | write not confirmed | head <sha> | <write>` and the user is told.
- **Anything else differs?** Every difference between the read-back and `snapshot.md` that a
  confirmed write does not explain, including an unconfirmed write's own comment or body, is a
  refetch diff: handle it as Resume item 1 does, whatever the first check found.

Only when the write is confirmed and nothing else differs, rewrite `snapshot.md` and the
Fetched snapshot from the read-back and log
`step <n> | snapshot refreshed (own write) | head <sha> | <write>`. When the write is not
confirmed and the read-back is otherwise unchanged, the log line and telling the user are
all: leave the snapshot. During **Cancel** and step 12 the run is ending, so a refetch
difference is only logged, `freshness | pending (cancel) | head <sha> | <what differs>`
(`pending (step 12)` in step 12), and the snapshot is left as it was: it never starts
Freshness rules there, and a later explicit revive (**Cancel**) meets it in Resume item 1. A
later Resume then sees no diff from this thread's own writes.
