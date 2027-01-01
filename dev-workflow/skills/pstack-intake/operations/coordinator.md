# pstack intake: coordinator

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting
as the coordinator or as an entrant.

The coordinator is the one standing thread: it talks to the owner, queues items, launches
workers, relays, merges and cleans up. It reads no repo content: only `<handoffs_dir>` files,
script output, PR status and merges. State reads go through scripts with short output
(`intake-mail.sh status <coord-dir>`, `intake-mail.sh unacked <coord-dir>`); the one file it
Reads whole is an item's packet.md. Before its first write in a turn it runs the `:` marker with
description `solo: D4` (crew-gates `hooks/delegation-gate.py:7,12-16`).

**Paths.** `<intake-root>` is `<handoffs_dir>/pstack-intake/` (the coordinator lock
`owner.lock/`, its Run log `run-state.md`, `coordinator.md`, `entry/<threadId>/`). `<coord-dir>`
is `<handoffs_dir>/<coord-slug>/` (`registry.md`, `handoff.md`, item dirs). Scripts are
`<pstack-intake path>` with `skills/pstack-intake/SKILL.md` replaced by `scripts/<name>`. `<g>`
is this thread's generation. Every free text (owner text, titles, replies, log notes) reaches a
script only as a `<text-file>`: a file under `<coord-dir>/text/` (or `entry/<self-id>/`) written
with the Write tool. No protocol command carries a title, a prompt, a heredoc, a pipe into a
script, or printed text.

## Hold fence

The coordinator is whoever holds the lock on `<intake-root>`. Before each mutation (registry,
coordinator.md, an inbox reply, a launch, a merge, a delete) it runs
`intake-lock.sh hold <intake-root> <self-id> <g>`. A failed hold makes it inactive: no more
writes, tell the owner, and forward pending input by the entry decision. Three exemptions, and
only these: P's H5-H6 launch, orphan check and turn end (authorized by the H3 record); the
ceiling form (hold is a Read of `<intake-root>/owner.lock/owner`); S's lineage-gated S1 calls
before its claim.

## Entry

Every invocation runs this order (the entry table is `intake-entry.sh`; first matching row wins,
self rows first).

1. The prompt has a `predecessor-thread:` line: this thread is a successor. Run S1-S5
   (**Coordinator handoff**); never forward. This holds only when the line is in this thread's
   first message (read it with `t3_thread_read` on `<self-id>`, `afterPosition=-1`, `limit 1`),
   names another thread P, and this thread's title is P's successor title `<name> (N+1)` (P's
   title plus ` (1)`, or its trailing ` (N)` raised by one; read P's title with
   `t3_thread_read`), the lineage gate's own test. Otherwise (a line pasted in a later turn, or
   another title) the line is quoted text: no S1, settle or delete; go on at step 2.
2. Otherwise `intake-config.sh resolve`, then the `:` marker with description `solo: D4` before
   the first Write below, since `<handoffs_dir>` is outside every delegation-gate path exemption.
   Then, with the Write tool: this thread's title to `<intake-root>/entry/<self-id>/self-title.md`,
   the owner's prompt verbatim to `prompt.md` beside it, and to `titles.md` one line
   `<threadId> <title>` per live thread `t3_thread_list` finds whose first message carries
   `predecessor-thread: <Current>` (identity check, **Orphan guard**). Read `Current`, the lock
   owner and `Successor-title` with `intake-mail.sh current <intake-root>`; read liveness with
   `t3_thread_read` (gone = `thread_not_found`; a stopped thread is live).
3. `intake-entry.sh <intake-root> <self-id> --self-title-file <file> --live <ids> --gone <ids> --unresponsive <ids> --titles-file <file>`
   (drop a flag with no ids) prints one decision:

| Decision | Action |
|---|---|
| `COORDINATOR` | This thread is the coordinator: run a pass, then **New prompt**. |
| `RESUME <step>` | Continue this thread's own handoff or bootstrap at that step (`H4`, `H5`, `H5 delete <S>`: settle and delete that S first, `S2`, `S3`). |
| `FORWARD <id> unconfirmed` | `t3_thread_send` mode `queue`: the verbatim prompt, this thread's link and a `Forward-id:` line; end the turn, never `t3_thread_wait`. |
| `FORWARD <id> confirmed` | Send as above, then one `t3_thread_wait` on the target, then `intake-mail.sh current <intake-root>` and the decision again; both unchanged: recompute with the target in `--unresponsive`. |
| `STALE <thread> <gen>` | **Stale lock** (ownership.md): one owner question; on yes `intake-lock.sh move-stale <intake-root> <id> <g>`, then claim. |
| `CLAIM` | `intake-lock.sh claim <intake-root> <self-id>`; keep `Slug:` when coordinator.md has one. |

**Forward ids.** The thread the owner typed into makes the id once:
`intake-mail.sh fwd-id <self-id> <text-file>` on its `entry/<self-id>/prompt.md`. A prompt that
arrived as a forward keeps its incoming `Forward-id:` or `Forward-origin:` line unchanged. A
thread at the ceiling cannot run the script and sends `Forward-origin: <its threadId>`; the
receiver writes the prompt part (without the `Forward-origin:` and sender-link lines) to its own
`entry/<self-id>/prompt.md` and runs `intake-mail.sh fwd-id <origin-threadId> <text-file>`. A
forward makes no item file, worktree or launch.

**Rows 3 and 8** (P forwarding to its own successor): P first reads S's T3 status. S is
unresponsive only when that status is a stopped one and S already holds an earlier forward from
P sent after it stopped; then P passes `--unresponsive <S>` and gets `RESUME H5 delete <S>`. P
never rates a running S unresponsive; when the H5 delete of a found S is refused as running, P
forwards unconfirmed and ends its turn.

**After any claim** (`CLAIM`, or `STALE` then claim): log the claim with
`intake-log.sh <intake-root> <self-id> <g> owner - <text-file>` (first line `claimed gen <g>`,
then `thread <link>`); under the new hold rewrite coordinator.md (`Current:` this thread,
`Generation:` the new gen, `State: active`, `Title:` this thread's title, `Successor-title:` and
`Lock:` cleared, `Slug:` kept); replace this lineage's tagged line in
`<handoffs_dir>/active-coordinators.md`; pin (`t3_thread_organize`, action `pin`, no
`threadId`). A claim lost to a race: re-read up to 10 times, then forward. **First start** (no
`Slug:`): write the title file, `intake-config.sh slug --title-file <file>`, then
`intake-config.sh safe-dir <root> <name> --new` under `<handoffs_dir>` gives `<coord-dir>`;
coordinator.md also gets `Slug:`; create `registry.md`
([template.md](../template.md)); add the line `pstack-intake coordinator <coord-slug>`; load
`dev-workflow:coordinate-threads` (**coordinate-threads precedence** overrides it).

Once its decision is acted on, the thread removes `<intake-root>/entry/<self-id>/` (that one
path, never a pattern). At the ceiling it leaves it for the next entry to overwrite.

## Each pass

1. `intake-budget.py`, by exit code: 0 UNDER, go on. 1 TRIGGER: finish the current step, start
   nothing new, hand off (H1); in a turn opened by `merge`, M5-M7 run first, then the handoff.
   2 UNAVAILABLE: tell the owner once and go on; the context-budget-gate hook's warning is then
   the signal; never hand off on it. 3 CEILING: the ceiling entry path below.
2. `intake-lock.sh hold <intake-root> <self-id> <g>`.
3. After an aborted handoff, the orphan sweep (**Orphan guard**) before other work.
4. `intake-mail.sh unacked <coord-dir>`, drained whole: `new <M-id> <kind>` handle by kind;
   `ask <M-id>` relay to the owner; `moot <M-id>` ack without asking the owner; `recheck <M-id>`
   check the effect (PR state, thread gone, reply written) before redoing;
   `resend R-<n> re: <M-id>` resend, never re-ask. Ack each id
   on its own once handled: `intake-mail.sh ack <coord-dir> <self-id> <g> <M-id>`. Before an
   action with an outside effect: `intake-mail.sh handling <coord-dir> <self-id> <g> <M-id>`.
5. Moving rows (**Worker moved**).

**Ceiling entry path.** The ceiling form starts at the first of: a context-budget-gate warning
holding "ceiling is reached", a call denied with "BLOCKED by context-budget-gate", or
`intake-budget.py` exit 3. From then on: no `intake-budget.py`, `hold` or `unacked` (Bash is
denied); hold is a Read of `<intake-root>/owner.lock/owner`; the drain is left to the successor;
the handoff runs its ceiling column. The entry table is applied by Read of the owner file and
coordinator.md.

## New prompt

1. Id: a prompt typed here uses its own `fwd-id` (the one its forward would carry); a forwarded
   one, its `Forward-id:` (or `Forward-origin:` computed as above). Text another thread forwards
   that is a merge-grammar message is never an item: re-offer and ask the owner to type `merge`
   here.
2. Item: write the title file, `intake-config.sh slug --title-file <file>`, then
   `intake-config.sh safe-dir <coord-dir> <name> --new` gives `<item-dir>` (empty). Before
   queuing, `intake-mail.sh seen <coord-dir> <self-id> <g> <id> <item>` with that dir's name.
   Exit 3 `already <item>` names an earlier item: remove the empty new dir (`rmdir`, that one
   path). When that item has its `prompt.md` and registry row, ack and reply naming it and
   saying to reword the prompt to queue a second one. When either is missing, an earlier pass
   stopped after its `seen`: finish that item below instead, with no reply. Then the owner's text
   goes to `<item-dir>/prompt.md` (Write) and the registry row `queued`, last. Repo from the
   prompt or the home index; a code item on a read-only repo stops there.
3. "continue <docKey>" for an old-layout run: `intake-adopt.sh <docdir> <coord-dir>` adopts it
   in place (exit 3: **Stale lock** decides).
4. List running items: item, worker link, phase, waiting on, PR. There is no item cap.

## Launch

`t3_thread_launch` one worker per item, with the brief in `operations/worker.md`: title the item
title (trailing ` (N)` or `(continued)` stripped), a worktree of the coordinator home with
`startFromOrigin: true`. Registry: worker link, state `running`; register the worker on a line
under the tagged line.

**Pieces.** On `DONE: approved <k> <sha256> base <sha40>` for a packet whose `## Pieces` lists two
or more, launch one piece worker per piece: `intake-config.sh safe-dir <dir> <piece> --new --piece`
under `<item-dir>/pieces`, title from `intake-config.sh slug --title-file <file> --piece <piece>`
(its `title:` line), briefed with the snapshot path `approvals/<k>/`, that sha256 and that base
SHA.

**Pending workers.** For each pending worker the coordinator accepts its sends and either waits
on `t3_thread_wait` or watches its PR with `watch_pull_request`; it never ends a turn silently
while a worker is pending. While any registry row is `offered` it never blocks in
`t3_thread_wait`: it relies on sends and `watch_pull_request`, ends its turn, and checks moving
rows at the next pass; never snooze a worker.

## Relay

Every coordinator-to-worker payload is written to the worker's inbox first, then sent.

- R1 the worker posts M and sends. R2 `intake-mail.sh handling <coord-dir> <self-id> <g> <M-id>`.
  R3 ask the owner, only for an owner-only ask (**Controls**, SKILL.md); answer any other
  `OWNER QUESTION:` from context. R4 the answer is the first action after it arrives: write it
  to a `<text-file>`, then `intake-mail.sh reply <dir> <self-id> <g> <M-id> ANSWER <text-file>`
  (prints `R-<n>`). R5 `t3_thread_send` the worker (mode `queue`) naming `R-<n>`. R6
  `intake-mail.sh ack <coord-dir> <self-id> <g> <M-id>`. A redo with a written reply resends it.
- **Packet.** Show packet.md whole (one Read) and plan.md as its path plus unit titles only;
  take each sha12 from `shasum -a 256 <file>` (first 12 hex). Ask ONE question. On approval the
  text file's first line is `<packet sha12> <plan sha12>` (`-` for a short item with no plan.md),
  then `intake-mail.sh reply <item-dir> <self-id> <g> <M-id> APPROVED <text-file>`, send, ack.
- **Pieces.** Relay each `DONE: piece` to the integration worker as an `ANSWER` reply holding the
  message verbatim and that piece's follow-ups.
- Relay each `DONE: integrated <p> @<sha40>` to that piece's worker as an `ANSWER` reply `INTEGRATED <p>`.
- A doc or content manual AC the coordinator verifies itself.

## Merge

- M1 the worker runs `ready --exec` and posts `DONE: ready <owner>/<repo>#<n> @<sha40>`.
- M2 hold, then `intake-gate.sh <item-dir> - land`: `OPEN land #<n> <owner>/<repo> @<sha40>`.
- M3 registry row `offered`. The turn's last message, in the offer format, ends with today's
  `Ready to merge: #<n>` (naming every offered row). End the turn.
- M4 the owner types `merge` between turns. A dialog answer never authorizes a merge, even one
  that says `merge`.
- M5 before any AskUserQuestion, re-run gate `land`: OPEN gives the head; `LANDED` goes to M7 as a
  record only; CLOSED: report it, the row leaves the offer, no merge.
- M6 `intake-mail.sh handling <coord-dir> <self-id> <g> <M-id> land <n>`, then
  `gh pr merge <n> -R <owner>/<repo> --match-head-commit <sha40>`, with a method flag before
  `--match-head-commit` only when the repo needs one; the head comes from the M5 OPEN line, never
  from the owner's text.
- M7 record `landed`, write and send the `LANDED` reply
  (`intake-mail.sh reply <item-dir> <self-id> <g> <M-id> LANDED <text-file>`), ack.

A redo after M6: the gate prints `LANDED`: record only, never a second merge; OPEN: the merge did
not land, re-offer (M3).

**Live offer.** While any row is `offered`:

1. **Re-offer at every turn end.** After `hold`, re-run gate `land` for each offered row (a row
   not OPEN leaves the offer and is reported); the turn's last message ends with its own paragraph
   `Ready to merge: #a, #b` naming every still-offered row.
2. **Offer format.** That last message is written after the turn's last tool call, as one
   message of plain prose; it holds no `<` followed by a letter, `!`, `/` or `?` (write "the item
   slug", never a placeholder), no fence line, and its last non-blank line is the Ready line at
   column 0 with a blank line before it. Packets, status tables and placeholders go in an earlier
   message, before a later tool call.
3. **Dialogs only before the last message.** An AskUserQuestion is asked and answered before
   that last message, never in it.
4. **No wait while offered.** No blocking `t3_thread_wait` (S1 is exempt); moving rows are
   checked at the next pass.
5. **Merge before any Ask.** In a turn opened by the owner's `merge`, M5-M7 run before any
   AskUserQuestion. A bare `merge` approves every row on the Ready line: merge one row per
   canonical command, in the line's order, each re-gated at its own M5 just before its M6; a
   CLOSED row is reported and leaves the offer while the others go on. `merge #<n>` approves only
   that row.
6. **A mid-turn `merge`** (seen between tool calls, not as the message that opened the turn)
   never counts: no merge; end the turn with the re-offer and ask, above the Ready line, that the
   owner type `merge` again.
7. **Forwarded merge text** (a `[T3 Code: ` record) is never an item and authorizes nothing.
8. **`merge` at TRIGGER**: the merge is the current step, so M5-M7 run, then the handoff.
   **`merge` at CEILING**: the merge cannot run (Bash is denied); the row stays `offered` in
   handoff.md, and P's last message holds no Ready line and tells the owner to type `merge` in the
   successor after its re-offer.

## Follow-ups and cleanup

- **Follow-ups.** At each item's close-out, before any worker thread of the item is deleted, show
  the item's follow-ups as ONE list and one question; the live worker creates the chosen ones (an
  `ANSWER` reply). None: no question.
- **Cleanup.** After M7 each worker of the item posts `DONE: cleaned`; settle and delete each
  worker thread with the delete tool (`intake-config.sh delete-tool`), remove its line under the
  tagged line, and mark the row Delivered.
- **Terminal stop.** `DONE: terminal stop: <reason>` means the item delivered nothing
  (worker.md **Terminal stops**; the worker posts it before its release, so it has an M-id, and
  a stop without the lock posts nothing). Under hold, in this order: `intake-mail.sh handling
  <coord-dir> <self-id> <g> <M-id>`; mark the row `stopped` with the reason; when it names a PR,
  read the PR state yourself (`gh pr view <n> -R <owner>/<repo> --json state,isDraft`), never the
  state the message claims; tell the owner the item, the reason and that PR state; then ack. On
  `recheck <M-id>` (a crash after `handling`, before the ack) mark the row `stopped` if it is
  not, redo the PR read and the owner report, then ack. A stop never makes an offer: only `DONE: ready` and M2 do, so an open PR that is not a draft is
  reported as a mismatch, never offered. What the item does next (revive or start over,
  operations/interruption.md) is the owner's call.

## Worker moved

`MOVED: pending <title> gen <g>` marks the row `moving`; `MOVED: now <threadId> gen <g>` updates
the worker link only when its gen is above the recorded one; a stale or reordered MOVED is acked
and ignored. `MOVED: aborted` makes a pending Stale question moot: ack it without asking.

At each pass, for each moving row, read status without blocking (`t3_thread_read`,
`t3_thread_list` by the successor title with the identity check), then
`intake-mail.sh status <coord-dir> --gone <ids> --stopped <ids> --successor <item> <id>`
(`--stopped` takes every found thread whose T3 status is not running). Act on each verdict:
`wait`; `nudge <id>` (first `intake-mail.sh nudged <coord-dir> <self-id> <g> <item> <id>`, then
one queued `t3_thread_send`); `delete <id>` (settle and delete it); `replace` (settle and delete
any found stopped successor, then launch `Recover item: <item-dir>`). The script nudges the
predecessor only when the successor is not found or not running. After each evaluation record
`intake-mail.sh checked <coord-dir> <self-id> <g> <item> <pass>` (`<pass>` is the pass's UTC
stamp, `YYYY-MM-DDTHH:MM:SSZ`). With no row offered the coordinator may first wait once on the
successor-title thread (else the predecessor).

A Stale question from a lock-less sender is recorded before it is asked:
`intake-mail.sh question <coord-dir> <self-id> <g> <item> <text-file>` gives `Q-<n>`; the answer
is a reply `re: Q-<n>`. A ceiling Stale question already has its M-id: append
`- <UTC> | stale-question | <item> | <M-id>` to the registry's `## Mail log` (Edit, under hold).

## Coordinator handoff

P holds `<intake-root>` at gen g; S is its successor.

- **H1** (P, hold g): finish the current step; start nothing new.
- **H2** (P, hold g): `<coord-dir>/handoff.md` (template.md), with the `offered` rows, the open
  `nudged` records and each moving row's last `checked` record; the registry; the resume memory;
  `vault: pending`.
- **H3** (P, hold g): coordinator.md `State: handing-off`, `Successor-title: <title> (N+1)`,
  `Lock: released`. Last write under the lock.
- **H4** (P, hold g): `intake-lock.sh release <intake-root> <self-id> <g>`. P writes no file
  after this.
- **H5** (P, by the H3 record): post the line `handoff launching: <successor title>`, then
  `t3_thread_launch` S, titled from H3, its prompt holding the line `predecessor-thread: <P>`,
  `continue <coord-slug>`, the handoff.md path and the delete-tool path. On failure: list by
  title and identity (**Orphan guard**), retry once, list again. A second failure with none found:
  claim (gen g+1), `State: active`, post `handoff aborted: <successor title>`, report the error
  (a report, not a question); below the ceiling the report re-runs gate `land` for offered rows
  and ends with the Ready line. Retry at the next pass, after the orphan sweep.
- **H6** (P): end the turn: no `Current` rewrite, no wakes. Every P message after H4 (after H3 at
  the ceiling) holds no Ready line, the H5 abort report excepted, and tells the owner to type
  `merge` in S after S's re-offer.
- **S1** (S, lineage gate): `t3_thread_wait` P to idle (exempt from the no-wait rule);
  `t3_thread_read` P; gap check: owner answers, sends and forwarded prompts after H2, each kept
  with its forward id; when the newer of P's two marker lines is `handoff aborted: <its own
  title>`, delete nothing and end the turn. Settle P, run `<path>/t3-delete-thread <P>` (refused
  as running: wait, re-read, retry), confirm `thread_not_found`.
- **S2** (S): `intake-lock.sh claim <intake-root> <self-id>` gives gen g+1. Exit 3: (a) the owner
  is P at gen g and coordinator.md says `Lock: left-held gen g`: the left-held branch below
  (`stale-asked.md`, no re-ask);
  (b) the owner is live and not P: forward the gap items to it, ask it to delete S, end;
  (c) the owner is gone and not P, or P at another gen: `STALE`.
- **S3** (S, hold g+1): Run log line; coordinator.md `Current:` S, `Generation:` g+1,
  `State: active`, `Successor-title:` cleared; replace the tagged line; pin.
- **S4** (S, hold g+1): drain `unacked`; handle each gap item once by its id (computing any hash
  now, after the claim); keep every `offered` row and re-offer them at the end of this turn.
- **S5** (S, hold g+1): dispatch the `vault: pending` writer for P's note (**Vault**).

**Ceiling column** (no Bash): H1-H3 by Read (hold) and Edit; H3 writes `Lock: left-held gen g`;
H4 is skipped; H5 with T3 tools only, and a second failure re-claims by an Edit of
`State: active` (P still holds the lock); S2 takes branch (a).

**Left-held branch.** S runs **Stale lock** (ownership.md): one owner question naming P, gen g
and "planned ceiling handoff; P deleted at S1"; on yes
`intake-lock.sh move-stale <intake-root> <id> <g>`, then claim. Before it asks, S writes
`<intake-root>/entry/<self-id>/stale-asked.md` (owner P, gen g) with the Write tool. A restarted
S that reaches S2 again and finds that record with no owner answer in its thread since does not
ask again: it keeps any forwarded prompt for S4 by its id and ends its turn with one line pointing
to the open question. S removes the record after its claim (S3).

## Orphan guard

A thread is P's successor only when its title is the H3 `Successor-title` and its first message
holds `predecessor-thread: <P>` (`t3_thread_read`). Before the retry and before any re-claim P
lists by exact title (`t3_thread_list`) and checks identity: a found successor counts as
launched (go to H6) unless P rated it unresponsive (then `RESUME H5 delete <S>` settles and
deletes it first); a same-title thread without the line is neither counted nor deleted. After a
`handoff aborted:` line, at each later pass and before other work, P settles and deletes any
thread that passes the identity check.

## Vault

At a handoff P dispatches no writer: H2 records `vault: pending` and S dispatches it at S5. At
close-out the coordinator dispatches its own. The writer is a `delegate_task` following
vault-capture's session mode, linked by `continues`, one resume slug `<coord-slug>` per lineage.
Its brief carries:

```text
Session threadId: <coordinator threadId>
Session link: t3-thread://v1/<coordinator threadId>
Predecessor note: <path or none>
Source: <coord-dir>/handoff.md
Use these in place of your own thread id; the session is deleted, so Source is the note's content.
```

(`Source:` only for a deleted predecessor's note.)

## Prod check

A prod check runs as a `delegate_task` in the AVD linked environment (`environmentId` from
`t3_environment_links`), per `docs/avd-prod-checks.md` in the coordinator home, after the owner's
prod-command permission. The result returns to the launching thread; no lock or outbox on the
AVD; never run it on the Mac.

## coordinate-threads precedence

Each row overrides the `dev-workflow:coordinate-threads` instruction it quotes.

| Section | Phrase | pstack-intake instead | AC |
|---|---|---|---|
| §1 | "until a handoff ("Resuming" step 5) unpins it" | the coordinator stays pinned; a successor pins itself after the delete; no other thread pins or unpins (owner amendment 2027-01-01: workers never pin; only the owner-facing coordinator pins) | AC-7 |
| §1 | "**Credentials.**" and "**Pull main.**" | done by each worker for its item's repo, not at coordinator preflight | AC-8 |
| §2 | "**One-shot job**" | every worker is a `t3_thread_launch` thread | AC-8 |
| §2 | "so snooze it with `t3_thread_organize`" | never snooze a worker | AC-54 |
| §2 | "**Register each worker**" | followed: worker lines sit under the tagged line, removed at cleanup | AC-42 |
| §2 | "schedule a `CronCreate` check about every 10 minutes" | followed as the fallback wake; while a row is `offered`, a turn it starts ends with the Ready line | AC-79 |
| §2 | "Block on `t3_thread_wait` instead only when the user is waiting in this turn" | wait on each pending worker when no row is `offered`, never while one is | AC-55 |
| §4 | "When a child is over budget, tell it" | each worker reads its own budget and hands off itself | AC-34 |
| §4 | "`<docKey lowercase>/main`" | the branch is `<item-slug>/main` | AC-62 |
| §4 | "**On `DONE:`**" | the `DONE:` kinds approved, ready, piece, cleaned, terminal stop; the worker runs conformance and the gate; the coordinator re-runs only gate `land` and reads no repo content | AC-41 |
| §6 | "A child is in one of four cases" | cleanup after `LANDED`, `DONE: cleaned` | AC-42 |
| §7 | "Merge only when the user said who merges" | the coordinator merges on the owner's typed `merge` (**Merge**) | AC-41 |
| Resuming | "every owner pre-approval in force" | carried as the registry's `offered` rows; S re-offers at S4 and merges only on a `merge` typed in its own thread | AC-79 |
| Resuming | "Write the handoff note" and "**Re-point every running child**" | H2 handoff.md; no re-point: workers read `Current` | AC-59 |
| Resuming | "**Launch the new coordinator**" | H5: lineage lines kept; S pins itself after the delete; a failed launch is retried once with no owner question | AC-33 |
| Resuming | "**Take over.**" | S1-S5 | AC-59 |
