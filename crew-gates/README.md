# crew-gates

PreToolUse gates that make an orchestrator delegate to cheaper lanes instead of doing
everything itself, plus a UserPromptSubmit hook that keeps the routing policy in front
of the model every turn, and `context-budget-gate.py`, which makes a session hand off
before its context outgrows the model's budget. Every hook except `merge-gate.py` fails
open (a broken gate must never brick a session); `merge-gate.py` fails closed for a call
that is a PR merge, and open for every other call, and `context-budget-gate.py` denies a
call at the ceiling when deciding whether it is a handoff call fails. The two PreToolUse edit/read gates (`delegation-gate.py`, `read-budget-gate.py`)
never fire inside a subagent or a T3 `delegate_task` child (see § T3 sessions), while
`lane-model-gate.py` and `routing-table.py` apply to
the main session's Agent dispatches and prompts. `coordinator-gate.py` also never fires
inside a subagent, and is inert unless the session loaded `coordinate-threads`.

## Hooks

| Hook | Fires on | What it does |
|---|---|---|
| `delegation-gate.py` | PreToolUse, `Edit\|Write\|NotebookEdit\|Bash` | Blocks an edit/write (including a file-writing Bash command) until the transcript carries a classification token since the last genuine user message. |
| `read-budget-gate.py` | PreToolUse, `Read\|Grep\|Glob\|Bash` | Caps inline bulk reading in the main session (call count + byte total, plus a one-call overdraft) since the last task boundary — a user message, a slash command, or a `Skill` launch — and denies the 3rd read-only call in a row. |
| `lane-model-gate.py` | PreToolUse, `Agent\|Task` and T3's `delegate_task\|t3_thread_launch\|create_threads` | Denies dispatching the frontier-tier model to any lane except the configured verifier lane, and denies `model: opus` without an `escalate:` reason. On the T3 tools, Fable must be explicit: denies a child that would inherit a frontier-tier parent model without naming it. |
| `coordinator-gate.py` | PreToolUse, `Edit\|MultiEdit\|Write\|NotebookEdit\|Read\|Grep\|Glob\|Bash` | In a coordinator session, keeps the main session out of repo content: denies reading, searching or changing repos, cloud CLIs and CI logs, so workers do that. |
| `merge-gate.py` | PreToolUse, `Bash` and T3's `pull_request_merge` | Bash may merge only as `gh pr merge N -R owner/repo [flags]`, and any PR merge (that form or the T3 tool) needs the owner's latest genuine message to authorize that PR (`merge #N`, optionally `when green`); every other Bash command that mentions a merge is denied. |
| `context-budget-gate.py` | UserPromptSubmit, PreToolUse and PostToolUse, every tool | Past the model's trigger, warns the session to finish its pass and hand off; at the model's ceiling, denies every tool except the handoff set. |
| `thread-lineage-gate.py` | PreToolUse, every tool; PostToolUse, T3's `t3_thread_launch` | A T3 handoff launch must carry the line `predecessor-thread: <this thread>` and be titled `<name> (N+1)` (a plain title is N=0). A launch without that line that still looks like a handoff (a title ending ` (N)` or `(continued)`, or a prompt saying "continuation of", "continue <slug>", "handed off", or a line starting `Resume:`) is denied. Until T3 reports the predecessor gone, the continuation may only read and wait on threads, and settle and delete its predecessor. Each `create_threads` item gets the same launch checks. Off switch: `CLAUDE_THREAD_LINEAGE_GATE=off`. |
| `routing-table.py` | UserPromptSubmit | Injects a compact routing table (lane names, disqualifiers, evidence rules) into context every turn, so the policy doesn't rely on a large doc the model has to remember to read. T3 threads get a T3 variant and `delegate_task` children a leaf notice (see § T3 sessions). |

### Classification tokens (`delegation-gate.py`)

After every genuine user message, before the first edit, the transcript must carry one
of:

- `dispatching <lane>` — work was routed to a subagent lane. Must be line-initial or
  arrow-preceded and name an actual lane (`dispatching my-scout-lane`,
  `mechanical -> dispatching my-writer-lane`). Passing mentions of the word do not count.
- `solo: D<n>` — kept inline, citing exactly one disqualifier:
  - **D1** single file, under ~40 changed lines
  - **D2** files share mutable state or a contract changing in this task
  - **D3** needs live cloud reads (kubectl/az/aws/gcloud/terraform) interleaved with edits
  - **D4** needs a user decision mid-task

Also accepted: a Bash tool call whose command is exactly `:` and whose `description` is
the token, run on its own with a non-error result, edit made in a later step. This
recovers sessions where mid-turn assistant text is not persisted at hook time.

Bash is covered too, but only commands that write a file need a classification.

**Detected as writes:**

- Output redirections, spaced or not: `>`, `>>`, `>|`, `&>`, `&>>`, `>&FILE`, `<>`
  (including on a line that starts a heredoc). `2>&1`, `>&2`, `1>&-` and `>(cmd)` are
  not writes.
- A heredoc script body that calls a file-write API (`open(..., "w")`, `.write(`,
  `write_text`, `writeFileSync`, `shutil.copy`/`move`, `os.replace`/`rename`/`remove`).
  Heredoc terminators match bash: `<<EOF` ends only on a line that is exactly `EOF`,
  `<<-EOF` strips leading tabs only. `<<<` is a herestring, not a heredoc, and a `<<`
  inside quotes or a `# comment` opens nothing.
- A heredoc read as a script by a shell (`bash <<EOF`, `sh -s <<EOF`, `cat <<EOF | sh`),
  analysed like top-level shell text.
- Command substitutions (`$(...)`, backticks) inside `[[ ]]`, `(( ))`, and `$(( ))`,
  analysed like top-level shell: `[[ -n $(echo x > f) ]]` is a write.
- These commands in command position, including behind `sudo`/`env`/`nice`/`time`/
  `timeout`/`nohup`/`command`/`builtin`/`exec`/`xargs` (their options are skipped) and
  after `find -exec`/`-execdir`/`-ok`/`-okdir`: `tee FILE`, `dd of=`, `sed -i` (also
  `-i.bak`, `-Ei`, `--in-place`), `perl -i` / `ruby -i` (the flag must really be set, not
  just a letter `i` somewhere in `-MFile::Find`), `cp`/`mv`/`install`/`ln` (`-t DIR` /
  `--target-directory` honoured), `rsync` (the destination plus `--log-file`,
  `--write-batch`, `--only-write-batch`, and `-T`/`--temp-dir`/`--backup-dir`/
  `--partial-dir`), `touch`, `truncate`, `patch` (not `--dry-run`), `git apply` (not
  `--check`/`--stat`), `curl -o`/`-O` and its side files (`-D`/`--dump-header`,
  `-c`/`--cookie-jar`, `--trace`, `--trace-ascii`, `--stderr` (`-` is stdout for these),
  and `--etag-save`/`--hsts` (`-` is a file named `-`; an empty `--hsts ""` is
  in-memory)), `wget` (`-O`, or cwd/`-P`; also `-o`, `-a`, `--save-cookies`,
  `--warc-file`), `tar -x` (`-C` or cwd), `unzip` (`-d` or cwd).
- A wrapper's own output file: `time -o FILE` / `--output=FILE`.

**Never gated:** the `:` marker, and read-only commands, including `[[ a > b ]]`,
`[ a \> b ]`, `(( 3 > 2 ))`, quoted `>` (`awk '$1 > 5'`), a `>` inside an unquoted
`# comment`, `dd` without `of=`, `tee` with no file or only `/dev/null`, `sed`/`perl`
without an in-place flag, `curl`/`wget` to stdout, `tar -t`, `unzip -l`, and
`git apply --check`.

**Exemption rule:** a write passes only when every destination resolves (relative paths
against the payload `cwd`, `..` collapsed) to an absolute path under `/tmp`,
`/private/tmp`, `/var/tmp`, `/dev/`, or `$CLAUDE_CONFIG_DIR` (default `~/.claude`)
followed by `/projects/` or `/_backups/`. A destination that cannot be resolved (it
contains `$`, a backtick, or a leading `~`, or is relative with no `cwd`) is never
exempt, so such writes are gated. So is a write whose destination is unknown, such as a
heredoc script with no path literal, or `xargs touch` reading its files from stdin. A
heredoc script counts as exempt only if every path-like string literal in it is exempt.
A Bash payload never gets the Edit/Write `file_path` exemption.

**Known limits (not detected):** writes inside `python -c`, `node -e`, `awk`, `eval`, or
`sh -c` / `bash -c` / `zsh -c` strings (including `find -exec sh -c '...'`), and in
helper scripts or shell functions/aliases that write for the command; writes in a quoted
command substitution (`"$(cmd > f)"`); destinations reached through a symlink (paths are
compared lexically, with no realpath containment check); `tar -c`/`-f` archive
creation, `sort -o`, and `find -delete`/`-fprint`; `scp`, `sftp`, and `dd`/`cat` run
over `ssh` (not treated as writers); a command wrapped in literal `[[ ` ... ` ]]` words
on one line (`echo [[ ; cp a src/b ; ]]` is read as one `[[ ]]` span, so the `cp` is
missed); a `#` after whitespace inside `${...}` (`${x:- # } > f` is read as a
comment, hiding the redirect); an arithmetic shift written `<<WORD` (`(( a<<b ))`) is
read as a heredoc opener and hides the lines after it; and a command substitution
nested deeper than four levels inside `[[ ]]`/`(( ))`, a `find -exec` nested deeper than
eight, or a shell-fed heredoc nested deeper than eight is not analysed further (it is
treated as an unknown destination, so gated); a line with more than 64 heredoc openers
is likewise treated as an unclassifiable write, so gated.

**Known false blocks:** any heredoc body is scanned for write APIs regardless of the
command consuming it, so `cat <<'EOF'` that merely displays code containing
`open(..., 'w')` is gated; a `>` in a parameter expansion (`${VAR:->}`) reads as a
redirect; a relative `rsync` `--temp-dir`/`--backup-dir`/`--partial-dir` (which rsync
resolves against the destination) is treated as unknown and gated; `ls;# > f` (a
comment not preceded by whitespace) still reads the `>`; `cd DIR && <relative write>`
resolves the write against the payload `cwd`, not `DIR` (`cd /tmp && echo x > a.py` is
gated); a read-only command nested five `[[ $( ... ) ]]` levels deep is gated as an
unknown destination. **Known asymmetry:** the Edit/Write path still uses an unanchored substring test (`/.claude/projects/` anywhere
in `file_path`), while Bash destinations are anchored to the real config dir.

### Read budget (`read-budget-gate.py`)

Default budget: 8 counted read calls or ~35 KB of read output since the last task
boundary. A `solo: D<n>` classification in the window raises the tier to 25 calls /
100 KB — `dispatching` does not, because the lane does the reading, not the orchestrator.

The pairs are calibrated against measured local history (193 transcripts, 1070 windows,
4233 read results classified by the hook's own `is_read_shaped`): per-result size median
858 chars and mean 1909, with 66% at or under the 1500-char threshold and therefore free;
per window, counted calls median 1 / p95 5 / p99 11 and read bytes median 2806 / p95
31638 / p99 60986. Against that corpus the old default (3/20000) interrupted 13.6% of
windows with the CALL cap binding first, leaving the byte cap vestigial; 8/35000
interrupts 4.4% with the BYTE cap binding first (4.0% vs 2.0%), which is the intended
order since bytes are what cost context. Solo at 25/100000 clears the p99 window while
still being a real ceiling: it binds 0.2% of windows, where 40/150000 bound 0.1% —
i.e. nothing.
The corpus is censored (it was produced under the old gate, so blocked and delegated
reads are absent and true demand is higher), so re-measure before retuning.

**One-call overdraft.** The small-read exemption is decided from a result that does not
exist yet at PreToolUse time, so at the cap even a 50-byte read used to be blocked before
it could prove itself small. Exactly one call is therefore allowed past the CALL cap. It
is charged normally: if it came back large the next call hard-blocks, and if it came back
small it cost nothing and the overdraft is available again — so at most one oversized
read slips through per block, and two consecutive large overdrafts are impossible. The
byte cap has no overdraft. This is also what lets the small local commands that set up an
(ungated) cloud command through — `command -v tilt`, `cat tilt_config.json`, `tail -40
<logfile>` — with no second exemption mechanism.

**Known limits of the byte cap.** It is *retrospective*: a result's size is only known
once it lands, so the cap blocks the NEXT call rather than the one that overshot it. A
parallel batch is admitted before any of its results land, so a window can exceed the cap
by up to one full batch, and the raised caps amplify that worst case proportionally.
Statically exempt Reads (memory files, files under 4 KB, re-reads after an edit) return
before the byte check, so they are not bounded by it at all. Relatedly, a ledger file
that fails to parse is recovered by starting its entry list over, which silently discards
any in-flight reservations — the window's parallel-admission ceiling briefly doubles and
nothing is printed. All three predate the
round-4 caps and none is a regression — but do not read the byte cap as a hard ceiling.

**Task boundary.** The window resets on a genuine user message, on a slash-command
invocation (the harness's `<command-name>…</command-name>` user record), and on a `Skill`
tool_use. A slash command like `/implement` is explicitly a multi-phase task that runs
inside one user message, so a per-message budget would starve it. Task notifications
still do not reset it: the slash-command match is anchored to the start of the record's
content and harness envelopes are excluded, because a notification is also a user record
with string content and it carries a subagent's authored text — and the stall notifier
appends raw background stdout after the envelope — so an unanchored match would let a
lane be instructed to emit the wrapper and refill the orchestrator's budget. A `Skill`
launch must also have not errored.

**Deliberate property (user decision):** the model emits `Skill` itself, so it can reset
its own window at will by launching a skill. This is accepted: the gate is enforcing
against accidental bulk reading, not against a determined agent. Both caps still bind
inside each window, and every other boundary is harness-controlled.

Exempt from the call count: small-output reads, memory files, files under 4 KB, and
re-reads of files just edited successfully in the window (bytes still count). Never
gated: `git diff`/`git status`/summary-only `git log`, and live cloud CLIs
(kubectl/az/aws/gcloud/terraform — by policy they stay in the main loop).

**Read run (consecutive read-only calls).** Separately from the window budget, the main
session may make at most 2 read-only calls in a row (`CLAUDE_READ_BUDGET_RUN`, default
2); the 3rd is denied with "3rd read-only call in a row — dispatch
claude-crew:claude-scout (search) or claude-crew:claude-reader (digest), or declare
solo: D<n> and edit". This enforces the routing table's "at most 2 consecutive read-only
calls" rule, which the window budget cannot: small results cost it no call, so a run of
`grep -c` calls was never counted.

- **Counted, whatever the output size:** every read-shaped Read/Grep/Glob/Bash call, as
  classified for the window budget — including errored reads, small results, files
  under 4 KB, re-reads after an edit, and a Bash command that also writes (any read
  segment makes the whole call a read). `cat` with a file operand or an input redirect
  reads, whatever its output redirection (`cat f > /dev/stdout`); only an operand-less
  `cat > file` (the heredoc form) is a pure write. Parallel calls count individually: each allowed
  call holds a run slot in the reservation ledger until it lands, so the 3rd of three
  parallel reads is denied. When the harness has already persisted the current call
  with its siblings, only the calls before it are walked.
- **Resets the run — only these:** a new task window (a genuine user message, a slash
  command, a `Skill` launch); an agent dispatch (`Agent`/`Task`, or an MCP delegate tool
  `mcp__*__delegate_task` / `mcp__*__t3_thread_launch`); an Edit/Write/MultiEdit/
  NotebookEdit edit, in flight (no result yet) or done. A dispatch or edit that errored
  or was denied did not happen and does not reset. **No Bash call ever resets the run**
  — make inline edits with the Edit tool. "Not recognised as a read" is not evidence of
  a write (`tee dst < src`, `sed s/a/b/ src > dst` and `python3 -c '...' > dst` all read),
  and a write classifier only sees potential writes. Each run reservation remembers the
  newest transcript reset at the time it was made and counts only while that is still
  the newest, so reads reserved before an Edit or dispatch that has since landed stop
  counting.
- **Neutral (neither counted nor resetting):** every Bash call that is not read-shaped
  (writes such as `sed -i` included, `git diff`/`git status`/summary-only `git log`,
  live cloud CLIs, the `:` marker, tests and builds), memory-file reads, calls denied by
  a crew gate, and every other tool — MCP reads, `AskUserQuestion`, `ToolSearch`,
  `TodoWrite`. A denial is recognised only as an `is_error` result that starts with the
  harness's `PreToolUse:<tool> hook error:` envelope and whose record has no
  execution result (`toolUseResult` is not an object) — never by a marker string in
  ordinary output (a read of the gate's own source would otherwise go free), and not by
  an aborted Bash command, whose raw stdout comes first in its `is_error` result. Neutral is
  the safe default: such a call can neither launder a run of reads nor add a block
  nobody asked for.
- **`solo: D<n>` does not lift it.** Solo raises only the window budget; inline work
  resets the run by editing with the Edit tool.

Known gaps: reads the shared classifier does not recognise — `sed s/a/b/ src > dst`,
`tee dst < src`, interpreter one-liners — are neutral rather than counted (they cannot
reset, though). **Accepted lag cost:** a reset counts only once its record is in the
transcript, so an Edit or dispatch whose record lags a parallel read can cause one false
block of that read; a dispatch or a new user message recovers. A payload without a
`tool_use_id` (real payloads carry one) is not matched against the transcript: if the
harness already persisted that call it is counted twice — once from the transcript and
once as a reservation that stays live — so the next read may be denied one call early.

### Coordinator (`coordinator-gate.py`)

Pairs with the `dev-workflow:coordinate-threads` skill. A session becomes a coordinator
once its main chain holds a successful `Skill` launch of `coordinate-threads` (bare or
`<plugin>:coordinate-threads`), or a genuine user slash command for it. In any other
session the gate allows everything, and it reads the transcript only when a call would
be denied. The Bash checks are best-effort guard rails that keep a cooperative agent in
the coordinator role, not a security sandbox against hostile input.

When active it denies:

- **Writes** (Edit, MultiEdit, Write, NotebookEdit, and Bash writes) outside the
  coordinator's areas: memory and plans under the Claude config dir, the handoffs dir,
  the coordinator home's worktrees, `/tmp`, `$TMPDIR` and `/dev`. The primary clone of
  the coordinator home is read-only.
- **Repo reads**: Read of a repo file, Grep or Glob over a repo or any ancestor of one,
  and Bash content readers (`cat`, `grep`, `rg`, `find`, `jq`, ...), `git show/diff/blame`
  and `git log -p` on a repo.
- **Repo changes**: file mutators (`rm`, `mv`, `cp`, ...) and git mutators in a repo;
  `git commit`/`push` and `gh pr create` outside a home worktree. Close-out stays allowed:
  `fetch`, `pull --ff-only`, `worktree remove` (not forced), `branch -d`, and remote
  branch deletion.
- **`gh pr create -R`** unless it names the same host/owner/repo as the coordinator
  home's `origin` (any URL form, or `owner/repo` for `$GH_HOST`, else github.com); when
  that origin cannot be read, it is denied (the gate's only fail-closed rule). When the
  command line sets `GH_HOST` or `GH_REPO` (`GH_HOST=x gh ...`, `env GH_REPO=x gh ...`, or
  an earlier assignment or `export`), a hostless `-R` is denied, and so is `GH_REPO` with
  no `-R`.
- **Checkout changes in the primary home clone**: there git may only read, `fetch`,
  `ls-remote`, `pull --ff-only`, `merge --ff-only`, `worktree add/remove/list/prune` (no
  `--force`), `branch -d/-D` and listing, and delete remote branches; `checkout`, `reset`,
  `commit`, `stash`, `update-ref`, any other merge, git aliases and the rest are denied, as
  are options that write a file or run a program (`-c`, also attached as `-c<name>=<value>`,
  `--config-env`, `--exec-path=`, `--upload-pack`, `--receive-pack`, `--exec`, `--output`,
  `--output-directory`, `--ext-diff`, `--textconv`, and `-u`/`--update-head-ok` on fetch,
  pull and ls-remote), `--open-files-in-pager` and `-O` (`git grep`), including any unique prefix that git would
  expand to one of them (`--upload-pa=`). The primary home counts as the
  target when the `-C` dir, `--git-dir` or `--work-tree` resolves there; relative ones
  resolve against the `-C` dir, as git does. Home worktrees are not limited this way.
- **`GIT_*` environment on git calls**: `GIT_DIR=x git ...`, `env GIT_...=x git ...`, and
  `export`/`declare` of a `GIT_*` variable, wherever they point.
- **Diagnostics**: `kubectl`, `az`, `terraform`, `tofu`, `helm`, `kubelogin`,
  `gh run view --log`, `gh run download`, `gh pr diff`, and `gh api` for logs or
  archives.

A repo is anything under `workspace_root` except the coordinator home, its worktrees
and the handoffs dir, plus anything under `t3_worktrees_dir` except
`<t3_worktrees_dir>/<home name>/`. Home worktrees are the coordinator home's siblings
named `<home name>-*` and T3 worktrees under `<t3_worktrees_dir>/<home name>/`, where
`<home name>` is the basename of `coordinator_home`.

Layout keys, read from the crew config each run (`$CREW_CONFIG_FILE`, else
`${CLAUDE_CONFIG_DIR:-~/.claude}/plugins/data/crew/config.json`; set them with
`crew-configure set key=value`):

| Key | Default |
|---|---|
| `workspace_root` | `~/repos/work` |
| `coordinator_home` | `~/repos/work/home` |
| `handoffs_dir` | `~/repos/work/handoffs` |
| `t3_worktrees_dir` | `~/.t3/worktrees` |

A missing or malformed file, or an invalid value, uses that key's default. A value is
checked raw, before any trimming: it is invalid when it is empty or has leading or trailing
whitespace. Trailing `/`s are then removed, and the rest is invalid when it does not start
with `/` or `~/`, ends in `/.` or `/..`, or resolves to `/` (so `/abs/path/` is valid, while
`/`, `//`, `~/`, `/.` and `/tmp/..` are invalid).
Invalid values fall back to defaults here, while `pstack-intake`, `coordinate-threads` and
`crew-configure set` refuse them.

**Override:** a line of its own reading `coordinator: solo` in the latest genuine user
message lifts the gate until the next genuine user message. Quoting it mid-sentence does
not count, and neither do task notifications or T3 wake-ups.

### PR merges (`merge-gate.py`)

A PR merge happens only when the owner authorizes it in the thread, and never otherwise.
A plain approval lets the agent merge at once; `when green` lets it merge only once CI is
green. There is no shell parser: Bash may merge in ONE exact form, and every other Bash
command that mentions a merge is denied.

**The one Bash form.** The whole command, with leading and trailing blanks stripped, must
fully match this, with single spaces and no other characters (no quotes, `$`, `;`, `&`
beyond the `&&`, pipes, redirects or newlines):

    [cd PATH && ]gh pr merge N -R OWNER/REPO [--merge|--squash|--rebase] [--match-head-commit SHA40] [--delete-branch]

    ^(cd P && )?gh pr merge N -R O/R( --(merge|squash|rebase))?( --match-head-commit [0-9a-f]{40})?( --delete-branch)?$
    P = (/|~/)[A-Za-z0-9_./~-]*     N = [1-9][0-9]{0,6}     O, R = [A-Za-z0-9_.-]+

The flags go in the order shown. The repo is always the explicit `-R OWNER/REPO` (two
segments, no host): the hook assumes github.com, and GitHub Enterprise hosts are not
supported (the CI check runs on `gh`'s default host). `cd PATH &&` only sets the directory
`gh pr checks` runs in for `when green`, which is what picks the `gh` account. `PATH` is
absolute or starts with `~/`; a relative path, `-` or `~user` is denied, since bash could
resolve it (CDPATH, OLDPWD) to a directory other than the one the hook checks.

**T3 merge tool** (`mcp__t3-code__pull_request_merge`): needs an integer `number` and an
explicit `repository` (`owner/repo`), and `stack` must not be set, else it is denied.

**Everything else is denied, authorized or not.** A Bash command that is not the form
above is denied when its decoded text (backslash-newline removed; numeric escapes `\xHH`,
`\0nnn`, `\nnn`, `\uHHHH`, `\UHHHHHHHH` and URL `%HH` decoded; the characters `'` `"`
`` ` `` `\` and `$` dropped, so `g$""h` reads as `gh`; lower-cased) contains any of: the word `gh` and a word
starting with `merge` (any distance, across lines), `graphql`, `mergepullrequest`,
`enablepullrequestautomerge`, `pulls/` together with `/merge`, `automerge`. It is also
denied when it names `gh` or `merge` and has an unquoted brace expansion (`{a,b}` or
`{a..b}` outside quotes, as in `gh pr mer{g,}e`); a quoted jq object such as
`--jq '{number,title}'` is fine. The deny reason points at the Grep tool: search with
Grep, not Bash, for text that mentions merges. A command whose decoded text has none of
`merge`, `graphql`, `automerge` and no such brace expansion exits at once.

Read-only state checks pass: before the scan the gate drops gh's merge-related JSON fields
(`mergeable`, `mergedAt`, `mergedBy`, `mergeCommit`, `mergeStateStatus`,
`autoMergeRequest`) from a `--json` field list and drops a `--state merged` / `-s merged`
filter, so `gh pr view N --json state,mergeCommit,headRefOid` and
`gh pr list --state merged` run. Any other field or word starting with `merge` still counts.

Accepted false positives, the price of a gate that shell syntax cannot fool: any other Bash
command that mentions `gh` and a word starting with `merge` (`git merge main && gh pr view
5`, `grep 'gh pr merge' f`, `gh pr list --search merge`, `gh pr create --title '... merge
...'`), and any `gh api graphql` call, read-only ones included. T3's `pull_request_read`
reads PR state without Bash.

**Threat model.** It stops cooperating agents from merging by mistake or by misreading the
owner. It is not a sandbox. Out of scope: text assembled at runtime (`p=mer; gh pr
${p}ge`, brace expansions that build both `gh` and `merge`), scripts on disk run by name,
`gh` aliases made earlier, `curl` and other HTTP clients, and pushes to the default branch.

**Authorization** comes from the owner's LATEST interaction in the transcript: a genuine
message, or a dialog answer, which authorizes nothing (below). Whether
a record is the owner is decided from its fields (`origin.kind`, `turnOrigin`,
`promptSource`, the meta/sidechain flags, tool-result blocks); text prefixes are an extra
exclusion only where the fields cannot tell (T3 writes an owner-typed message, a message
another agent sent through `t3_thread_send`, a scheduled task's prompt and its wake
notices with identical fields): the `[T3 Code: ` prefix T3 puts on every message it writes
for someone else, the automated harness tags (`<system-reminder>`, `<local-command`,
`<task-notification>`), T3's wake prefixes and the shape of T3's PR-watch notice. Such a
record neither authorizes nor revokes. Any other record whose text starts with `<` (`!`
command output `<bash-stdout>` / `<bash-input>`, `<pasted_content>`, a slash command's
`<command-message>` with arguments) authorizes nothing but still revokes, whatever its
fields say (`!` command output carries `turnOrigin: "human"`). So command output cannot
authorize, and an owner who pastes a log and writes "stop" does revoke; to authorize,
send `merge #N` in a message that does not start with a tag. Known limit: an owner message that begins with text
copied from a PR-watch notice is read as a notice and does not revoke. Notices must not
revoke, or `merge #N when green` would end as soon as a CI-finished notice arrives.

This section is the one description of the approval grammar; the hook's docstrings point
here. A line of the message authorizes when the whole line, case-insensitive, with trailing
blanks ignored and no leading whitespace, is

    [<lead> ]merge [pr |pull request ][number ]<refs>[ when green][.!]
    <lead> = please | yes | ok | okay | go ahead | go ahead and     (one, optional comma)

`<refs>` is one or more of `N`, `#N` or `owner/name#N` (`N` is 1 to 9 ASCII digits
`0-9`; the `#` is optional), separated by spaces and the connectors `,` `and` `&` `+`
`then` (`merge 74`, `Merge number 74`, `merge #74`, `Merge #74 and #75.`, `merge pr 74`,
`please merge PR #74`, `merge pull request number 74`, `yes, merge 74`,
`merge o/r#74, o/r#75 when green`, `merge #118 & #46`, `merge #118 and then #46`). A ref
is a word of its own: glued to a word, `#`, `/` or `.` on either side it is no ref, so
`merge PR#74`, `merge pr74`, `merge #74abc`, `merge 74.5`, `merge 1234567890` and
`merge #118#46` authorize nothing. A bare `N` has no leading `0` and is not glued by
`,` `+` `&` to another number: `merge 1,000`, `merge 95+1` and `merge 074` authorize
nothing (`merge 95, 96` does). `merge` may repeat
before later refs (`merge #118, then merge #46`). `when green` binds every ref of its own
`merge` clause: `merge #118 then #46 when green` gates both, `merge #118 when green, then
merge #46` gates only #118, and a clause after `when green` must restart with `merge`. Any
unknown word voids the whole line (`merge #118 after lunch maybe`, `merge pr #74 now`,
`merge pull #74`, `merge #74 and deploy`).

**Bare approval.** `merge`, `merge it`, `merge pr`, `merge prs`, `merge them`, `merge all`,
`merge the prs`, `merge pull request` or `do the merge`, each optionally after one
`<lead>` word (`ok merge`, `yes, merge`) and before `when green`, names no PR. It counts only when it is the owner's whole message (exactly one
non-blank line), and it approves the refs on the **Ready line** of the agent's offer, and
nothing else. The offer is the agent's last user-visible message before the owner's: its
latest non-blank text (the text blocks, or plain-string content, of the consecutive agent
records sharing that message id, each its own paragraph; any other record in between ends
the offer) or its latest `mcp__t3-code__send_to_user` message, whichever is newer. An
agent record whose content is a non-empty plain string, not a block list, is such text.
Tool calls and tool results after it are skipped; the search for the offer stops at an
earlier owner message.

The offer binds nothing, fail closed, when any of these holds:

- it contains `<` followed by a letter, `!`, `/` or `?` (raw HTML, a comment, a
  declaration or a processing instruction, anywhere, inline code included);
- it has a fence marker line (a line starting with ``` or `~~~` after optional
  whitespace);
- its last non-blank line is not a Ready line, or that line follows a non-blank line;
- it is a `send_to_user` call whose result is an error;
- a genuine agent record sharing its message id calls AskUserQuestion, answered or not,
  whichever block is the offer: the search for them goes on past any record that is not a
  genuine agent record (owner messages included) and stops at the first genuine agent
  record of another message;
- any genuine agent record between it and the owner's message calls AskUserQuestion,
  answered or not, whatever its message id;
- an AskUserQuestion is answered after it.

A Ready line starts at column 0 with exactly `Ready to merge:` (case-sensitive; no bullet,
bold, backticks, blockquote or indent) and holds after the colon nothing but refs and
separators, with an optional final `.`:

    Ready to merge: <ref>( <sep> <ref>)*[.]
    <ref> = #N | owner/name#N | https://github.com/owner/name/pull/N     (N: 1-9 digits)
    <sep> = `,` | `, and` | ` and `                                       (spaces or tabs)

The last two ref forms carry their repo. Anything else on the line (a word, `PR`,
parentheses, brackets or a link, `~~`, `?`, a URL with a longer path such as
`/pull/96/merge`, `#96abc`) voids it. Text is split on `\n` only, a trailing `\r`
dropped: U+2028 and form feeds do not start a line, on the owner's side too. So after an
agent message ending

    PR #95 is ready.

    Ready to merge: #95

the owner's `merge` approves #95. Refs anywhere else in the offer, in earlier messages, a
second Ready line above the last one, and decorated or lower-case labels approve nothing:
the pstack-intake close-out writes a short final message with no code fence and no HTML
whose last line is the plain Ready line, and widening the match would reopen hidden-text
cases. Model text only picks which PRs the owner's bare approval covers; it never approves
on its own. A line with a ref uses only its own refs (`merge #93` on one line and `merge`
on another approves #93 alone).

**Dialog answers only revoke.** An AskUserQuestion answer (a tool result whose
`tool_use_id` is an `AskUserQuestion` call) is an owner interaction that authorizes
nothing, whatever the label or free text, so it revokes an earlier typed approval. Reason:
a probe on 2026-12-15 had a model answer another thread's dialog through
`t3_pending_request respond`, and the answer record had the same fields as an
owner-clicked one (type user, not sidechain, entrypoint t3-code, `permissionDecision`
accept / `user_temporary`). The gate cannot tell them apart, so a dialog cannot approve
a merge. An answer revokes wherever it lies, in a genuine record or not (meta, sidechain,
compact summary), once the AskUserQuestion call it answers is found: revoking only removes
authorizations, so counting more answers is fail closed. Such records still never
approve. The results of other tools are skipped as before, even when they carry
`questions` and `answers` keys.

A message sent while the agent's turn is running never counts (the harness records it
without a sender, so it could be another agent's report): the owner resends it after the
turn ends. Nothing else authorizes: `looks good`, `don't merge #74`, `merge #74 please`,
`merge #７４`. If the message contains any fence marker line (a line starting with ``` or
`~~~`) it authorizes nothing; a line starting with `>` or with whitespace (an indented
example) never authorizes.

**Decision.** No authorization for the PR number: deny, with a reason that tells the owner
to type `merge N` and points here for the other forms. An authorization naming a repo
must equal the merge's repo (case-insensitive). With `when green` (and no plain
authorization for the same PR) the gate runs `gh pr checks N -R OWNER/REPO --required
--json name,bucket` (all checks when none are required) in the merge directory: at least
one check, every bucket `pass` or `skipping`; a `gh` error or a 10 s timeout denies. A
plain `merge #N` allows without looking at CI.

**Failure policy.** Fails **closed** for a merge-related call (any error denies with
`merge-gate internal error`, and so does an unparseable payload that mentions merge or
graphql), and open for everything else. There is no off switch.

**settings.json ask rules are a separate decision.** The gate does not remove the
`Bash(gh pr merge:*)` and `Bash(gh api *pulls/*/merge*)` ask rules. While they exist,
every Bash merge still prompts the owner, because Claude Code evaluates ask rules
regardless of a hook's result. Removing them is an owner decision, taken separately.

### Model tier (`lane-model-gate.py`)

No lane may run on the frontier-tier model alias except the configured verifier lane
(default `fresh-verifier`); `model: opus` requires an `escalate: <reason>` first line in
the dispatch prompt so the escalation is visible in the transcript.

An Agent|Task dispatch with no `model` parameter is checked too, by **Fable must be
explicit**. Its effective model is the agent definition's frontmatter `model`, else
`CLAUDE_CODE_SUBAGENT_MODEL`, else the parent's model. Definitions are found through the
installs recorded in `plugins/installed_plugins.json` (every scope; every cached version
only if that file is unreadable); for an unqualified lane a project or user agent file
shadows plugins. The lane counts as pinned only when every candidate definition pins a
model. Without a YAML parser the gate accepts exactly one top-level `model:` key with a
plain or quoted model name; block scalars, anchors, lists, empty or duplicate keys and
`inherit` count as no pin, so the check errs toward a deny that passing `model` fixes. A definition pin or the env var counts as explicit, so pinned lanes,
including `fresh-verifier-high` (pins Fable), pass. A lane whose definition pins nothing
(or `inherit`), and built-ins such as `general-purpose` / `Plan`, are denied when they
would inherit a frontier-tier parent, unless the lane is the exempt verifier. This
matters in profiles that leave `CLAUDE_CODE_SUBAGENT_MODEL` unset;
`CLAUDE_CODE_SUBAGENT_MODEL=inherit` counts as unset, as it does in Claude Code.
Two built-ins follow Claude Code 2.1.333's own resolver: `Explore` is capped at opus on
first-party providers (no `CLAUDE_CODE_USE_BEDROCK` / `_VERTEX` / `_FOUNDRY`, and
`CLAUDE_CODE_DISABLE_EXPLORE_INHERIT_CAP` unset), so it is allowed there; a `fork`
ignores `model` and always runs on the parent's model, so forking a frontier-tier session
is denied whatever `model` says.

On T3 Code's child-starting tools (`mcp__t3-code__delegate_task`,
`mcp__t3-code__t3_thread_launch`, `mcp__t3-code__create_threads`) the rule is **Fable
must be explicit**:

- A child that names its model is allowed, Fable included: the choice is visible in the
  transcript. The model is `target.model` (delegate_task, each `threads[].target` of
  create_threads) or `modelSelection.model` (t3_thread_launch); a target sent as a
  JSON-encoded string, which T3 also accepts, is decoded first.
- `default` / `best` on the Claude provider are denied: they resolve per account and can
  reach the frontier tier without naming it. Other providers use `default` as a real
  model id, so it is allowed there.
- A child with no model and another provider named (`codex`, ...) runs that provider's
  default, and is allowed. The provider counts as another one when `driverKind` /
  `modelSelection.provider` names a non-Claude driver, or, with no driver given, when the
  instance id is a known non-Claude driver name, alone or followed by `-`, `_`, `.`, `:`
  or a digit (`codex`, `codex-2`). Anything else, including a custom Claude instance id
  such as `work-account`, counts as Claude, so the parent-model check runs.
- A child with no model on the Claude provider (or none) runs on the parent's model. It
  is denied when that model is the frontier tier, with a message saying to name the
  model, and allowed otherwise (Opus parents, including poteto-mode research delegates
  that omit `target`). The parent's model is the newest main-session assistant record's
  `message.model` in the transcript, read backward to the start if needed; a call made
  from a subagent reads the parent session's transcript (`<session>.jsonl` beside its
  `subagents/` directory). `ANTHROPIC_MODEL` is not used: a haiku
  delegate_task child was observed with `ANTHROPIC_MODEL=claude-opus-5-5`. When the
  model cannot be read, the call is allowed (fail open).

No `escalate:` line is required on the T3 tools, and the verifier exemption does not
apply to them.

### Context budget (`context-budget-gate.py`)

The context is the newest main-chain assistant record's `input_tokens +
cache_read_input_tokens + cache_creation_input_tokens + output_tokens`, read backward from
the tail of the transcript. Sidechain and `<synthetic>` records are skipped, and so is a
record whose `usage` has no numeric counter. The scan stops at a `compact_boundary`
system record, so after `/compact` the pre-compaction count no longer applies. The count
lags one model call: tool results written since the newest assistant record are not in
it yet. Its `message.model` picks the budget by substring, so gateway and Bedrock
prefixes match:

| Model id contains | Trigger | Ceiling |
|---|---|---|
| `haiku-5` | 100,000 | 100,000 |
| `4-5` (the 200K-window 4.5 models) | 130,000 | 130,000 |
| anything else, or no model | 200,000 | 300,000 |

- **Warn** (at or past the trigger): every user prompt gets a short note naming the
  count and the trigger: finish the current pass only, start no new pass, PR or fix
  round, then hand off. PostToolUse adds the same note when one call takes the context
  across the trigger (even straight past the ceiling) or, below the ceiling, across a
  new 10,000-token step. It warns at most once per assistant message id; the last
  warned id is kept in `<config-dir>/state/context-budget/<session>.json` (the
  `read-budget-gate.py` ledger layout). Each write removes the state files there
  untouched for 7 days.
- **Block** (at or past the ceiling): PreToolUse denies every tool except `Read`, `Grep`,
  `Glob`, `ToolSearch`, `TodoWrite`, `AskUserQuestion`, `Skill`; T3's `t3_thread_launch`,
  `t3_thread_update`, `t3_thread_configure`, `t3_thread_organize`, `t3_thread_read`,
  `t3_thread_send`, `t3_thread_list`, `t3_thread_wait`, `send_to_user`, `task_status`,
  `task_cancel`; `Write`/`Edit`/`MultiEdit` of a `.md` or `.json` file (lowercase
  suffix) into a `projects/<project>/memory/` dir of `~/.claude*` or
  `$CLAUDE_CONFIG_DIR`, the crew config's `handoffs_dir` (default
  `~/repos/work/handoffs`) and `delivery_dir`, or a dir in
  `CLAUDE_CONTEXT_BUDGET_WRITE_DIRS`, with no path component below that dir starting
  with `.` once symlinks are resolved and no `.git` component anywhere, as written or
  resolved (so no git metadata such as `HEAD`, `config`, `objects/` or a `.git` file can
  be planted, and no symlink inside the dir leads out of it); and Bash that is `:`, one
  simple `git status|diff|log|add|commit|push` (also `git -C <dir> ...`), or
  `python3 -I <script> <args>` for a script listed in `CLAUDE_CONTEXT_BUDGET_SCRIPTS`,
  written as the exact normalized absolute path or `~/...`. Every one of these dirs,
  memory dirs included, is ignored when, with symlinks resolved, it is, holds or lies in
  a config dir: `$CLAUDE_CONFIG_DIR` (default `~/.claude`) or any `.claude*` entry of
  `$HOME` (`~/.claude-personal`, `~/.claude.json`). The one exception is a memory dir at
  its own place, `<config>/projects/<project>/memory`. A dir is also ignored when it has
  a component starting with `.` with symlinks resolved, and a handoffs, delivery or
  extra dir also as written (`~/.claude`, `~/.config/notes`); a memory dir at its own
  place is exempt. So no write dir can open a config dir, not even a memory dir that is
  a symlink to `~/.claude`, `~/.docker` or a parent of the config dir. Git stays denied
  in every memory dir, ignored or not. A `file_path` or `cwd` the OS cannot take as a
  path (a lone surrogate or a NUL) is denied, and so is one with a `..` component: the
  OS applies `..` after the symlink before it (`<dir>/link/../settings.json` with `link`
  pointing into `~/.claude`), where a textual normalization would drop both. A file that
  exists must be a regular file with one link, so a hard link to a config file is never
  written. A memory dir's config dir must already exist, so no write creates a new
  `.claude*` entry. Git is also denied wherever it could reach a config entry: when the
  `-C` dir (or the cwd, with no `-C`) is in or holds one, or the repo git finds from
  there has its work tree, its git dir (a `gitdir:` file followed) or that git dir's
  `commondir` in or holding one, or its `config` or `config.worktree` sets
  `core.worktree` or an include (anywhere on a line, so `[core] worktree = ~/.claude`
  too), or one of those metadata files is not a plain file of at most 1 MiB (a FIFO
  would hang the hook), or the git dir is one git would not take (no `HEAD` naming a ref
  or object id, or no `objects/` and `refs/`: git would walk past it to a repo above,
  such as a `$HOME` dotfiles repo). Git is denied too when the hook's environment sets
  `GIT_DIR`, `GIT_WORK_TREE`, `GIT_COMMON_DIR`, `GIT_INDEX_FILE`,
  `GIT_OBJECT_DIRECTORY`, `GIT_CONFIG`, `GIT_CONFIG_GLOBAL`, `GIT_CONFIG_SYSTEM`,
  `GIT_CONFIG_COUNT` or `GIT_CONFIG_PARAMETERS`. "In a dir"
  is judged by file identity: each ancestor of the path, symlinks resolved, is compared
  with the dir by device and inode, so a symlinked spelling or a case variant
  (`vault/SESSIONS` on case-insensitive APFS) is the same dir; a part that does not
  exist yet compares by resolved path. The `projects` and `memory` names of a memory dir
  match case-insensitively.
- **The Bash command is checked as raw text**, before it is split into words, against
  a grammar that bash, zsh and POSIX shlex read the same way, with these shell options:
  bash with its defaults or `extglob`, `failglob`, `nocaseglob`, `dotglob`;
  zsh with its defaults or any of `EXTENDED_GLOB`, `KSH_GLOB`, `MAGIC_EQUAL_SUBST` and
  the other glob options `test_bash_words_match_what_bash_and_zsh_pass` sets. An option
  outside that list, or an alias or function named `git` or `python3`, is not covered.
  Outside single quotes the command may hold only `A-Z a-z 0-9 _ @ % + = : , . / ~ -`
  and the space between words.
  Inside single quotes any character but a control character (newline, tab, NUL) is
  literal. Everything else is denied: `"`, `\`, `$`, backtick, `;`, `|`, `&`, `<`,
  `>`, `(`, `)`, `{`, `}`, `*`, `?`, `[`, `]`, `!`, `#`, `^`, tab, newline, any non-ASCII
  character, an unbalanced `'`, and `''`. So the command has no `;`, operator,
  redirect, substitution, variable, glob, brace or comment outside single quotes, and
  nothing inside them expands. `^` is a glob under zsh's `EXTENDED_GLOB` (`^zz` is
  every file name but `zz`, such as a planted `--receive-pack=<cmd>;:.md`), so quote
  it: `'HEAD^'`. A mid-word `~` stays (`HEAD~1`): with no other glob character in the
  word, zsh passes it on as written. Also denied: a word that starts with `=` (zsh's
  `=cmd`), an unquoted `=` after `=` or `:` (`MAGIC_EQUAL_SUBST` expands `a==cmd`), and
  an unquoted `~` after `=` or `:`, or at a word start other than as `~` or `~/...`,
  which expands to `$HOME` as in the shell. The gate then judges the same words the
  shell passes on.
- **git** must run outside every dir the handoff may write: any `git ...` is denied
  when the payload's `cwd`, or the `-C <dir>` joined to that `cwd` (an absolute `<dir>`
  replaces it), is or lies in a memory dir or one of the write dirs above, by the same
  file-identity match (so through a symlink or a case variant too). Every git word must
  match `[\w@%+=:,./~^-]+`, except a `commit` message (the word after `-m`, `-<flags>m`
  or `--message`, or a `--message=` word). A message may hold any single-quoted text,
  which reaches git as written, but must not itself be a denied argument. `git stash`
  is denied in every form: it rewrites work-tree files, and a config entry can be a
  symlink to one (`~/.claude/CLAUDE.md` linked into a repo). Git is denied `--output`,
  `--exec`, `--upload-pack`, `--receive-pack`, `--config-env` and any abbreviation of
  them, any short option
  cluster with `c`, and on push `-f`, `-d`, `-o` (also in a cluster), `--force`,
  `--force-with-lease`, `--mirror`, `--delete`, `--prune`, `--repo`,
  `--recurse-submodules`, `--push-option` (and their abbreviations), a `+<refspec>` and a
  `--` word. An empty or all-hex refspec source is denied because a null object ID
  deletes the destination ref. A denied option attached as a value (`--message=--output=X`,
  `-m=--output=X`) is denied too. A push names its destination only as a plain remote
  name (`[A-Za-z0-9_.-]+`) or not at all, never a path or URL. The repo's `config` and
  `config.worktree` must then show where it goes: the named remote's `pushurl` and `url`
  (a name with no `url` is a path to git, so it is denied), or with no name every remote
  that `remote.pushDefault`, `branch.*.remote` or `branch.*.pushRemote` names, and
  `origin`; and every `url.<base>` with `insteadOf` or `pushInsteadOf`. Each must be a
  network URL, or an absolute or `~/` path or `file://` URL that, also with `.git`
  appended, neither reaches a config entry as above nor lies in a write dir. A relative
  path, `submodule.recurse` or `push.recurseSubmodules` set to push submodules, or a
  nonempty `remotes/` or `branches/` directory in the git dir or common dir denies the push.

  For push, every line in `config` and `config.worktree` must be blank, a full-line
  `#` or `;` comment, a single section header (`[name]`, `[name "sub"]` or `[name.sub]`),
  or a key in a section, optionally followed by `= value`. Spaces and tabs are allowed
  around lines and the equals sign. Quoted subsections cannot contain quotes or
  backslashes. Keys match `[A-Za-z][A-Za-z0-9-]*`. Values accept only ASCII letters,
  digits and `@%+=:,./~^*_-`. Even an unrelated setting like `name = A B` or an inline
  comment blocks the push. The gate accepts LF, CRLF and one leading UTF-8 BOM. It
  rejects NULs anywhere, other line breaks and odd runs of backslashes at line end.

Recovery depends on the session, read from `T3CODE_THREAD_ID`. The warning names the
one path that fits; the deny message lists all three, the fitting one first:

- **T3 thread** (`T3CODE_THREAD_ID` set): write the handoff and resume memory, then
  `t3_thread_launch` the continuation.
- **T3 `delegate_task` child** (`T3CODE_THREAD_ID` starts with `thread:delegated-task:`):
  put the handoff in the final reply to the parent and stop.
- **Terminal session** (no `T3CODE_THREAD_ID`): write the handoff file, then tell the
  user to start a new session from it.

Environment:

| Variable | Effect |
|---|---|
| `CLAUDE_CONTEXT_BUDGET_GATE=off` | Turns the gate off. |
| `CLAUDE_CONTEXT_BUDGET_WRITE_DIRS` | Extra dirs the handoff may write at the ceiling, `os.pathsep`-separated, `~` allowed (for example a notes vault's session folder). Only `.md` and `.json` files with no hidden path component, and git is denied inside them. A dir that is, holds or lies in the config dir is ignored. |
| `CLAUDE_CONTEXT_BUDGET_SCRIPTS` | Absolute script paths, `os.pathsep`-separated, `~` allowed, that may run at the ceiling as `python3 -I <path> <args>`. The command's path may start with an unquoted `~/`, which expands to `$HOME`; the result must equal a listed path exactly, with no `.`, `..` or `//` segment. |

`read-budget-gate.py` denies the third read-only call in a row and points to a dispatch,
which this gate denies at the ceiling. So `read-budget-gate.py` calls this gate's
`over_ceiling()` and does not budget reads while the session is at or past its ceiling
(unless this gate is off).

A subagent's hooks receive the parent's `transcript_path`, so its own count is not
readable there: a payload with a non-empty `agent_id`, or a transcript directly inside a
`subagents/` dir (`projects/<project>/<session>/subagents/agent-<id>.jsonl`), is never
warned or blocked. `agent_type` alone does not exempt (a main session started with a
settings agent carries it). A T3 `delegate_task` child is its own session with its own
transcript and is measured like any other. A missing transcript, or one with no usage
yet, is a silent no-op. At the ceiling, an error while deciding whether a PreToolUse call
is a handoff call denies the call, and the reason names it
(`context-budget-gate: internal error, call denied: ...`). Any other internal error
prints `context-budget-gate: internal error, gate inactive` and lets the call through.
JSON the model shapes (a `tool_use` input in a transcript record or in the hook payload)
that nests past the json module's recursion limit is no such error: only its outer
levels are read, so the count still comes from that record and a too-deep `tool_input`
is judged as empty.

### T3 sessions

T3 Code sets `T3CODE_THREAD_ID` in every session it starts. A `delegate_task` child's id
starts with `thread:delegated-task:` (observed 2026-12-03; a `t3_thread_launch` thread's
starts with `mcp:launch:`). Such a child is a leaf worker, so `delegation-gate.py` and
`read-budget-gate.py` treat it like a subagent and do not fire, and `routing-table.py`
injects a short leaf notice instead of the table. Other T3 threads stay gated and get
a T3 table: writers, panels, reviewers and swarm workers go through `delegate_task` with
model-sheet models; `claude-scout` / `claude-reader` Agent lanes handle quick read-only
lookups and digests. Terminal sessions (no `T3CODE_THREAD_ID`) get today's lane table.

`merge-gate.py` has no subagent or `delegate_task` child exemption: a child has no owner
message of its own, so it cannot merge until the owner's message is in its own transcript.

## Crew config

`routing-table.py` and `lane-model-gate.py` read lane names from
`${CLAUDE_CONFIG_DIR:-~/.claude}/plugins/data/crew/config.json`, key `lanes` — an object
with any of these keys: `scout`, `reader`, `implementer_haiku`, `implementer_sonnet`,
`implementer_opus`, `writer`, `verifier`, `adversary`. Any key that is absent, or whose
value isn't a non-empty string, falls back to its default. A missing or malformed
config file falls back to all defaults; the gates never crash on it.

Lane names may be plugin-qualified (`<plugin>:<name>`, e.g. `dev-workflow:fresh-verifier`)
— a verifier that itself ships inside a plugin arrives at `lane-model-gate.py` with that
prefix. If `lanes.verifier` is set qualified, only that exact `<plugin>:<name>` string is
exempt (not the bare name, not a different plugin's copy); if it's left unqualified
(the default `fresh-verifier`), both the bare name and any `<plugin>:fresh-verifier` are
exempt — but never as a substring: `other:fresh-verifier-x` does NOT match
`fresh-verifier`.

Defaults:

```json
{
  "scout": "claude-crew:claude-scout",
  "reader": "claude-crew:claude-reader",
  "implementer_haiku": "claude-crew:claude-implementer-haiku",
  "implementer_sonnet": "claude-crew:claude-implementer-sonnet",
  "implementer_opus": "claude-crew:claude-implementer-opus",
  "writer": "code-writer",
  "verifier": "fresh-verifier",
  "adversary": "codex-adversary"
}
```

## Off switches

Each gate except `merge-gate.py` (no off switch) can be disabled independently, per
session:

- `CLAUDE_DELEGATION_GATE=off`
- `CLAUDE_READ_BUDGET=off`
- `CLAUDE_LANE_MODEL_GATE=off`
- `CLAUDE_COORDINATOR_GATE=off`
- `CLAUDE_CONTEXT_BUDGET_GATE=off`
- `CLAUDE_THREAD_LINEAGE_GATE=off`

## Install

Enable the plugin and let `ai-crew-update` reconcile settings.json — it merges
`settings.fragment.json` (currently just the `CLAUDE_CODE_SUBAGENT_MODEL` env default)
and removes any legacy hook entries so hooks stay resolved from this plugin's
`hooks/hooks.json` rather than a version-pinned path.

### Manual install

1. Enable the plugin — hooks load from `hooks/hooks.json` automatically once the
   plugin is active; you do not need to add PreToolUse/UserPromptSubmit entries by hand.
2. Add the env default from `settings.fragment.json` to your `settings.json`:

   ```json
   {
     "env": { "CLAUDE_CODE_SUBAGENT_MODEL": "sonnet" }
   }
   ```

3. If your `settings.json` has older, absolute-path hook entries pointing directly at
   `<plugin-root>/hooks/*.py` (from before hooks.json-based loading), remove them —
   run `"${CLAUDE_PLUGIN_ROOT}/skills/ai-crew-update/ai-crew.sh" reconcile --dry-run`
   first to preview, then the same without `--dry-run` to apply. Version-keyed install
   paths written into settings.json go stale on update, since the harness sweeps old
   version directories; `hooks.json` is resolved per session by the harness instead.
4. Run `/reload-plugins` to pick up the hooks, or open a new session. The `env` change needs a full restart.

The off-switch env vars above still work regardless of install method.
