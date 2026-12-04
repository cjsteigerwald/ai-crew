# pstack intake: intake (steps 1-5)

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting in this stage.

## 1. Resolve and fetch

Resolve the reference ONCE into: tracker, host, repo or project, id, canonical URL, docKey.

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
a branch there. Without an entry, ask the user whether the repo is read-only. Before deciding
this is a first entry: if `<handoffs_dir>/<docKey>/requirements.md` exists, go to **Resume**.
Otherwise run
`git -C <primary> fetch origin`, then
`git -C <primary> ls-remote --heads origin '<docKey lowercase>/main'`; a run branch with no
handoff doc is left from an earlier run, so ask the user before continuing, unless **Start
over** (operations/interruption.md) already reconciled it.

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

Done when the Fetched snapshot fields in [template.md](../template.md) are all known. Then create
`<handoffs_dir>/<docKey>/` and **Claim** the **Owner lock** (generation 1); a failed claim
applies **Stale lock** (a live owner or task still stops it, so a real concurrent start is
refused; a crashed first claim is recovered on the user's yes). After **Start over** the
directory and lock already exist and this thread holds them: log
`owner | claimed gen <n> (start over, held) | head <sha> | thread <link>` with the generation
it holds as the new Run log's first line instead. Then write `snapshot.md` there (normalized full body and comments
of the primary and each Equivalent, each with source id, timestamp and hash), and create
`requirements.md` there from the template with Status Draft, referencing the snapshot, and its
Config section filled with step 0's five values and the primary clone path; its Run log
opens with the claim line. Save it after each step-3 answer. Steps 1-3 log into it. Then finish step 0, items 4-6.

## 2. Gap analysis

Rate every row of [checklist.md](../checklist.md) Present / Vague / Missing, each with a one-line
reason citing where (description, comment by X on date, linked item). Missing means you looked
in every fetched source. An AC is Present only if testable as written. Conflicts between
sources go in the Contradictions row with both statements and where each lives. Show the table,
then the ordered question agenda. For "is this ticket ready", stop here with the verdict and
deregister (step 0).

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
automated command / manual by user / post-merge. Status Draft. Show the doc; set Status Ready
only after the user's OK, logged in the Run log.

## 5. Writeback offers

Offer each separately, each with Skip: GitHub `gh issue comment -R ...` with the settled AC, or
`gh issue edit -R ... --body-file`; Jira comment via MCP or REST. Primary item and confirmed
Equivalents only. Re-read the item after each write to confirm it landed; record it.
