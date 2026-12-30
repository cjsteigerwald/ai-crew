# pstack intake: intake (steps 1-5)

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting in this stage.

## 1. Resolve and fetch

The ticket-first resolve (docKey table, repo checks, leftover-branch ask) is replaced in U6
(AC-1, AC-45).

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

## 2-3. Gap analysis and gap questions

Replaced in U7 (AC-15, AC-16).

## 4-5. Requirements doc and writeback

Replaced in U6/U7 (AC-20, AC-28).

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
