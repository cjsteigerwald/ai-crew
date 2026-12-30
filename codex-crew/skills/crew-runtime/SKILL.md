---
name: crew-runtime
description: Internal contract for invoking the shared codex-companion runtime from codex-crew agents
user-invocable: false
---

# Crew Runtime

The primary session reads this contract to dispatch and supervise `codex-crew`
agents. The worker execution rules apply inside `codex-implementer-astra`,
`codex-implementer-sol`, `codex-implementer-terra`, `codex-implementer-luna` and
`codex-reviewer`; reading it does not make the primary a forwarding worker.
Claude → Grok inject is
[grok-crew-runtime](../../../grok-crew/skills/grok-crew-runtime/SKILL.md).

## Review evidence

The primary supplies the governing review skill/checklist, accepted human scope,
base and candidate revisions (or, for uncommitted work, the base plus exact patch
identity applied to the isolated checkout). Reviewer findings may challenge the primary’s brief
or implementation assumptions; a bounded re-review retains applicable standards
for new or changed code and substantive new findings.

For a governing code review that permits regression proof, provision the
proof-capable isolated task at dispatch; do not wait for the read-only reviewer
to return an unsupported hypothesis. The reviewer owns any focused regression
test and run needed to establish a behavioral finding. Set up a separate clean
checkout pinned to the candidate (including the identified WIP patch when
applicable) and include its absolute path, permitted test/fixture paths and test
commands in the dispatch. The primary may prepare isolation and consolidate the
result; it does not write the reviewer’s proof. The reviewer may write only that
proof and necessary test fixtures, not production code, shared worktree files,
or runtime configuration. Use existing test conventions and the smallest test
that discriminates the claimed failure. Keep production code at the pinned
revision; run the test against that unchanged candidate and report the actual
assertion failure, not a build/setup error as a reproduction.

Use `codex-reviewer`’s `task --write` route for this isolated proof. Launch and all
supervision calls use that same isolated checkout as cwd. Never pass `--write` to
`review` or `adversarial-review`. The companion maps `task --write` to
`workspace-write`; it does not enforce a test-file allowlist. Brief path fences
are agent instructions, not filesystem security. A shared parent root grants too
much workspace access for this mode; use the isolated checkout root and preserve
host permission restrictions. If explicit human instructions prohibit writes or
execution, honor them and report the behavioral finding as unverified with the
missing capability. Never change permissions or request repeated authorization
for evidence work already allowed by the governing review task.

The review return distinguishes:

- **Proven behavioral defect**: pinned candidate, regression patch/path, exact
  command, expected behavior and observed assertion failure. Retain the proof for
  the implementer’s repair and later green run; do not silently apply it to the
  delivery branch.
- **Static finding**: source and governing criterion support duplication, wrong
  layering or another inspectable violation; no artificial failing test required.
- **Unverified behavioral concern**: hypothesis and precise missing evidence,
  permission or environment. Neither a confirmed defect nor a passing check.

Stop reproducing once the focused test establishes the claimed defect. The
implementer owns the repair; the reviewer rechecks affected findings against the
new revision. Existing findings unsupported by their attempted reproduction are
retracted or revised, not preserved by weakening the test.

## Session project (gateways that ask each session to pick a project)

Some Bifrost gateways run a session-project plugin: an unbound session's first
request gets a numbered project picker instead of a model answer. No
non-interactive Codex run can answer it, so the run returns the picker and does
no work. `crew-codex task`, `review`, `adversarial-review` and the `redirect`
relaunch therefore settle the project **before** anything is dispatched, through
`bin/crew-session-project bind`:

1. Active provider from `${CODEX_HOME:-~/.codex}/config.toml`. A provider not
   defined under `[model_providers]` (built-in `openai`) needs nothing: no
   network call.
2. `GET <origin>/api/plugins` with the provider's token (its `auth` command,
   `env_key` or bearer token). Plugin not active, or no plugin API (404):
   nothing to do. A 401/403 or 5xx fails closed (exit 4): an unknown answer
   must not launch an unbound run. `CREW_CODEX_SESSION_PROJECT=off` overrides.
3. A fresh child session `crew-codex-<uuid>` sends `inherit`, naming the
   calling Claude Code session (`CLAUDE_CODE_SESSION_ID`, else
   `CODEX_COMPANION_SESSION_ID`) as parent. A bound parent binds the child to
   the same project.
4. Else the default project: `CREW_CODEX_DEFAULT_PROJECT`, else
   `codex_default_project` in the crew config
   (`crew-configure set codex_default_project=<id or name>`), chosen from the
   gateway's offer by id, name or capital code.
5. Else **fail fast**: exit 3, `No Codex job was started`. A gateway or provider
   it cannot read exits 4, also before Codex starts.

On success it prints one `-c model_providers.<id>.http_headers.x-bf-session-id="<child>"`
override. The companion starts `codex app-server` by bare name with no extra
arguments, so `crew-codex` puts `libexec/codex-shim` first on PATH: the shim
execs the real codex (`CREW_CODEX_REAL_BIN`) with that override
(`CREW_CODEX_SESSION_CONFIG`). The per-job broker, the task worker and the
companion's fallback stdio app-server all inherit it. The token is never
printed. `CREW_CODEX_SESSION_PROJECT=off` skips the step.

Not handled: a job that lands on a shared broker started **outside**
`crew-codex` (for example by `/codex:` commands, or with
`CREW_CODEX_NO_JOB_BROKER` set while such a broker is alive) runs on that
broker's app-server, which never saw the override, and can still get the picker.

## Runtime

Primary helper — `crew-codex`, on PATH while the plugin is enabled:

- `crew-codex task [--background] [--write] [--resume-last] [--model <m>] [--effort <none|minimal|low|medium|high|xhigh>] "<prompt>"`
- `crew-codex review [--wait|--background] [--base <ref>] [--scope <auto|working-tree|branch>] [--model <m>]`
- `crew-codex adversarial-review [--wait|--background] [--base <ref>] [--scope <...>] [--model <m>] [--effort <none|minimal|low|medium|high|xhigh>] [focus text]`
  **`--effort` is honored on `adversarial-review` only.** codex-companion still
  cannot set reasoning effort on any review path, so `crew-codex` runs EVERY
  `adversarial-review` through its own driver, `lib/review-with-effort.mjs`,
  which composes the codex plugin's *exported* modules — no vendor file is
  patched — and threads the effort into the turn the companion leaves `null`.
  Without `--effort` the driver sends `medium` explicitly; it never inherits
  `model_reasoning_effort` from `${CODEX_HOME:-~/.codex}/config.toml`.
  The driver also detaches properly under `--background` (the vendor's
  adversarial review is foreground-only, so a plain Bash call to it dies at the
  120s tool timeout and orphans the job), and stamps the effort and model into
  the job record itself.
  If a codex plugin upgrade renames one of the modules it imports, the driver
  fails **loudly** — naming the version, module and symbol — and exits non-zero.
  It never silently falls back to the vendor path, because that would run the
  review at an effort you did not ask for while reporting success. Update
  codex-crew, or pin the codex plugin to a version the driver supports.
- **Effort is the caller's.** The turn runs at exactly the `--effort` given.
  With no `--effort` at all, `adversarial-review` still goes through the
  driver and runs at `medium`, sent explicitly — never at the codex config's
  `model_reasoning_effort`. Nothing raises or lowers it. `high` and `xhigh`
  are levels the orchestrator may request per dispatch (an auth change,
  extremely complex code) — a choice, never a rule or a floor.
- **Sensitivity labels.** Before the turn starts, the driver classifies the
  diff's changed files — Terraform, Bicep/ARM, CloudFormation, Kubernetes
  RBAC/NetworkPolicy manifests, CI/CD pipeline definitions,
  key/cert/dotenv-shaped secret material, and auth/identity source paths —
  and names any matched rule(s) and paths on stderr and in the job record.
  Informational only: it changes nothing. (It used to raise a match to
  `xhigh`; that floor and `CREW_CODEX_SENSITIVITY_OVERRIDE` were removed on
  2026-09-10, and a still-set override variable is reported as ignored.)
  ⚠️ **Scope limit**: labels are produced only on `adversarial-review`; the
  `task` path is not classified.
- `crew-codex review` (the native reviewer) still takes **no `--effort`** and
  rejects it with exit 2: it runs through a different companion code path
  (`runAppServerReview`) that the driver does not model.
- `crew-codex task --help` / `-h` — intercepted too: the companion has no help
  handler for `task` either, so this used to dispatch a real job whose prompt was
  the literal string `--help`. A bare `help` is NOT intercepted for `task` — a
  prompt is a positional, so `task help` is a plausible real dispatch.
- `crew-codex review --help` / `adversarial-review --help` (also `-h`, `help`)
  prints the real flag list and exits 0 **without dispatching**. The companion
  has no help handler, so before this guard `--help` became review focus text
  and ran a full review against `main` — ~10 minutes, twice on 2026-08-22.
  Bare `crew-codex` and `crew-codex --help|-h|help` print top-level usage the
  same way, forwarding nothing.
- `crew-codex await <job-id> [--for <seconds>]` — block until the job leaves
  `running`, or until the deadline; prints ONE line. Exit 0 completed,
  1 failed/cancelled, 2 job not found, 3 job died silently, 4 job hung,
  5 SUPERSEDED by a redirect, 10 still running (call again). It waits on the
  job's own process
  (`tail --pid`), so it wakes the instant the job ends rather than on a poll
  timer.
  Exit 3 (STALE) means the process vanished without ever reporting terminal —
  report it verbatim; that job needs a resume or re-dispatch, not more waiting.
  Exit 4 (HUNG) means the pid is alive but the job log has not moved for
  `CREW_CODEX_HUNG_SECS` (default 900) — the signature of a lost model turn
  (app-server keeps the pid alive forever; cancel later says "thread not
  found"). Recovery: `cancel` the job, kill leftover `app-server`/`broker`/
  `code-mode-host` processes so the wedged runtime is not reused by the next
  dispatch, then re-dispatch ONCE on the fresh runtime; if that also hangs,
  report HUNG verbatim and stop.
  Exit 5 (SUPERSEDED) means the job was redirected onto new instructions; the
  line names the successor id. Await that one and own it to the end. A redirect
  is never a failure. ⚠️ This fork returns **5**, where upstream codex-crew
  returns 4 — 4 has meant HUNG here since v0.4.2 and downstream agents key a
  recovery protocol to it.
- `crew-codex steer <job-id> "<message>"` — interject into the turn the job is
  running RIGHT NOW. Nothing is stopped: the in-flight tool call finishes and
  the model reads the message at its next step, so it can change course before
  doing all the wrong work. Its reply is part of that same turn, so it lands in
  the job's own result. Prints `STEERED <job-id> | ...`. This is the normal
  correction path. Requires `crew-codex patch --apply`.
- `crew-codex queue <job-id> "<message>"` — a message for AFTER the current
  turn. A turn is the WHOLE task, so this arrives once the work is finished:
  right for "when you are done, also do X", wrong for a correction. Prints
  `QUEUED <job-id> | ... | id crew-<job-id>-<n>`. `await` waits for the queued
  turn's answer and appends it to the archived result — relay a
  `QUEUED-REPLIES n/n captured` result in full, and say so plainly on
  `QUEUED-REPLIES 0/n` rather than implying the message was acted on.
  Requires `crew-codex patch --apply`.
  ⚠️ The message TEXT is never archived. Only the client id and its length are
  recorded, because the crew archive deliberately outlives the vendor's session
  cleanup and a queued message carries the same free-form operator text the
  `.dispatch.json` redaction and the `.meta.json` sanitizer exist to keep out.
- `crew-codex redirect <job-id> [--model <m>] [--effort <e>] "<instruction>"` —
  **destructive**, and the exception rather than the rule. It INTERRUPTS the
  live turn, then resumes the same Codex thread with the new text. Interrupting
  stops the turn wherever it stands, so a job mid-way through a multi-file edit
  can be left half written. Use it only when a job is genuinely off the rails;
  for an ordinary course correction use `steer`. Prints
  `REDIRECTED <old> -> <new>`; await the NEW id. Model, effort and write posture
  carry over unless overridden.
- `crew-codex patch [--status|--apply|--revert]` — apply the queue-passthrough
  fix to whichever codex plugin version is installed. Stock, the plugin's broker
  forwards only `turn/interrupt` while a turn streams, so `steer` and `queue`
  are refused — note what that left behind: interrupt, the one destructive
  option, was the only thing that got through. Idempotent and reversible, keeps
  `*.crew-orig` backups; a SessionStart hook applies it automatically and
  `CREW_CODEX_NO_AUTO_PATCH=1` opts out.
- `crew-codex reap [--dry-run] [--brokers] [--state]` — sweep every state dir
  for jobs stuck in `running`/`queued` whose process is dead or whose log has
  been frozen past `CREW_CODEX_REAP_LOG_AGE` (default 3600s), and mark them
  failed in place. The companion never does this itself, so stuck entries
  otherwise accumulate forever and make `/codex:status` lie. A workspace that
  holds a live-pid job, or whose records cannot be read, is skipped whole —
  the state dir is shared with every other Claude Code session on the machine.
  Two further sweeps are opt-in:
  - `--brokers` **reports only — it kills nothing.** It lists broker processes
    whose `--cwd` workspace no longer exists (delete a worktree and its broker
    stays resident forever) and prints a paste-ready
    `pkill -P <pid>; kill -TERM <pid>` for a human to run after confirming the
    pid. A cwd that cannot be *proven* absent is reported `unknown`, never as a
    candidate, and no socket dir is removed. The automated kill was withdrawn
    after failing open five distinct times (permission-denied reading as
    "workspace gone" twice over) plus an unclosable scan-then-kill race; a
    candidate may be another session's live broker. `--dry-run` is accepted
    here and has no effect.
  - `--state` **reports only — it deletes nothing.** It lists state dirs whose
    recorded cwd is gone, that hold no non-terminal job and no live pid, and
    whose records were all read and parsed, and prints a paste-ready
    `rm -rf <dir>` for a human to run after confirming the registry is not
    another session's. A dir whose cwd cannot be parsed is `unresolved`; one
    that cannot be read or parsed is `blocked`. The delete was withdrawn for
    the same reason the broker kill was: the dir is the registry the companion
    serves `status`/`result`/`cancel` from, the state root is shared with every
    other Claude Code session, and nothing locks it between the scan and the
    delete. `--dry-run` is accepted here and has no effect.
  Exit codes: `0` everything was classified, `2` usage error, `3` the sweep ran
  but at least one entry was **blocked, unresolved or skipped** (read the lines
  — do NOT treat exit 3 as a clean sweep), `1` reap itself failed. Plain `reap`
  behaves exactly as before apart from that exit code. Main-thread
  housekeeping, not for crew agents mid-job.
- `crew-codex result <job-id>` — the finished job's output (plus its resume id)
- `crew-codex --resolve` — print the resolved companion script path (diagnostics only)

What it does: resolves the official `codex@openai-codex` plugin's
`codex-companion.mjs` via `installed_plugins.json` and execs it, ensuring
`CLAUDE_PLUGIN_DATA` points at the codex plugin's data dir so all jobs share
one state namespace with `/codex:status`, `/codex:result`, `/codex:cancel`
and the codex plugin's session-end cleanup.

Execution rules:

- **Launch → await → report.** Codex jobs run for hours; Claude Code caps a
  single Bash call at 600s. So every dispatch detaches the job
  (`--background`), then loops `crew-codex await <id> --for 540` (each call
  made with Bash `timeout: 600000`) until it stops returning exit 10, then
  returns `crew-codex result <id>`. The agent owns the job for its entire
  life — a launch handle is NEVER a result, and the loop has no iteration
  limit. Waiting happens inside the shell, so hours of supervision cost only
  one short status line per ~9 minutes.
- Each agent's model/effort/write pins are defaults; only an explicit
  model or effort named in the request overrides them. Sol, Terra and Luna
  pin `xhigh`; Astra and the reviewer pin `medium`. There is no `spark`
  alias: the AIDEA gateway does not serve `gpt-5.3-codex-spark`, and
  `crew-codex` refuses `--model spark` before dispatch. `astra` maps to
  `--model gpt-6.3-astra --effort medium`, and an effort named in the request
  still wins.
- `cancel`, `redirect` and cross-job triage belong to the main thread
  (`/codex:status`, `/codex:cancel`); a crew agent only awaits the one job it
  launched, or the successor a redirect hands it via exit 5.
- **Changing a running job's instructions.** A turn is the WHOLE task, not one
  step, so anything that waits for the turn to end arrives after the work is
  done. To correct a job, `crew-codex steer` it: the message goes into the
  running turn and the model reads it at its next step. `crew-codex queue` is
  for work that should FOLLOW the current task. `crew-codex redirect` is
  destructive — it interrupts first, so an edit in flight can be left half
  applied — and `cancel` plus a fresh dispatch is worse still, throwing away
  everything the job had already done.
- **Every job is reachable, whatever else is running.** A broker carries one
  streaming turn per directory, and the companion's answer to a busy broker is
  to run the job on a private app-server that nothing can reach. In a shared
  parent directory that left exactly one steerable job: whichever won the broker
  first. `crew-codex` now gives each launch its own broker and routes later
  calls back to it, so concurrency no longer decides which jobs can be
  corrected. Brokers are retired when their job ends — on every launch, on
  terminal `await`, on `cancel`, and on `crew-codex reap` after an abnormal
  exit. `CREW_CODEX_NO_JOB_BROKER=1` opts out.
- **Pin every call to the directory the job was launched from.** The companion
  keys job state to a hash of the working directory and Claude Code resets that
  between Bash calls, so `cd <sandbox root> && crew-codex ...` is the shape of
  every dispatch, await, steer, queue and result call. A call made elsewhere
  reports a live job as missing; on "not found" `crew-codex` probes the sibling
  state directories and names the cwd to re-run from, so check that before
  treating exit 2 as a dead job.
- Every `task`/`review`/`adversarial-review` dispatch also drops
  `<id>.dispatch.json` in the crew archive below, recording the model, the requested
  effort and the `model_reasoning_effort` actually in force. Companion-written
  review job records carry neither model nor effort (task records do, under
  `storedJob.request`), so for a vendor-path review this sidecar is the sole
  proof of what it ran at. An `adversarial-review --effort` dispatch is stamped
  twice over: the sidecar records it flag-sourced, and the job record itself
  carries `effort`, `model` and `codexPluginVersion`.
- Results are archived by `await` on terminal state to
  `~/.claude/plugins/data/codex-crew/jobs/<id>.{result.txt,meta.json,sanitized,log}`,
  which the companion's 50-job pruner cannot delete. `<id>.sanitized` is a
  provenance sentinel — a SHA-256 of the archived `result.txt` and nothing else.
  It is what lets a later `await` tell "this result was already sanitized" from
  "this is a legacy unsanitized render", so a transient sanitizer failure fails
  closed without destroying an unrepeatable model answer. Jobs still die with the
  Claude session by design (its SessionEnd hook terminates them); the archived
  transcript and the `threadId` in the meta file survive, so interrupted work
  resumes (`--resume-last` / `codex resume <threadId>`) instead of restarting.
- Failures are loud: relay raw stderr and exit code verbatim; never return
  empty output on error.
- Model-capacity rejections are retried automatically by `crew-codex` itself
  (3 attempts, jittered 5/15/45s backoff — write-safe because capacity is an
  admission-time rejection; the turn never started). Retry notices appear on
  stderr; relay them like any other output. If it still fails after retries,
  report that verbatim — the orchestrator decides whether to re-dispatch on
  another tier. Do NOT add your own retry loop on top.

⚠️ **Coverage is not universal, and the gap runs the wrong way.** The stamp is
written after the dispatch returns, by scraping a job id out of its output. The
vendor review path (the native `review`) runs foreground and prints **no job
id**, so those dispatches get **no sidecar** — exactly the reviews with no
other audit trail. Driver dispatches (every `adversarial-review`, with or
without `--effort`) and `task` dispatches do print an id and are stamped. Closing the vendor-path gap needs an id minted before dispatch rather
than scraped after it: tracked, not done.

⚠️ The sidecar stores **routing metadata only**. Positionals — review focus text
and task prompts — are replaced by a `<redacted: N positional token(s)>` marker,
because focus text routinely carries pasted incident logs, internal hostnames and
secret-bearing commands, and this archive deliberately outlives the vendor's
session cleanup.

⚠️ The archived `<id>.meta.json` is **sanitized the same way, for the same
reason**. `result --json` returns `storedJob` verbatim, and that record carries
the request: a background task's prompt (`storedJob.request.prompt`), a
background effort review's focus text (`storedJob.request.focusText`) and a
task's prompt-derived `summary`.

The rule is a **structural allowlist**, not a key-shape filter: a field is kept
because of **where it sits**, and anything unrecognized is replaced by a
`<redacted: N chars>` marker regardless of its name or its length. Only `job`
and `storedJob` are recognized at the top; inside them, `request` keeps a
routing allowlist, `result` and `rendered` are the **only** preserved output
subtrees (verbatim, unbounded, at that exact depth), `summary` is kept only for
job kinds known to put model output there (`review-`) and capped like any other
scalar, and a fixed list of ids, timings, status and routing fields is kept as
length-capped scalars. Everything else is markered. A new vendor field — and a
job kind under an unrecognized id prefix — therefore fails **closed** until
somebody adds it here deliberately.

⚠️ Those comparisons are against the **exact** key spelling, with no
normalization step. Normalizing first tightens a denylist but can only loosen an
allowlist: `r-e-s-u-l-t` would alias into the verbatim-output branch and
`t-h-r-e-a-d-I-d` into the metadata allowlist. Over-redaction is a bug report;
under-redaction is a disclosure nobody notices.

⚠️ Marker trust is a privilege of `sanitize-archive` alone (`CREW_TRUST_MARKERS`),
because that is the one caller re-reading this script's own output — which is
all idempotence ever needed. The live `await` path reads companion data that is
user-controlled end to end, so a prompt that IS a canonical marker is still
re-markered there rather than passed through.

A payload that cannot be parsed, or that is not a mapping, is withheld rather
than archived raw. `.log` files are copied verbatim and are **not** sanitized by
any path. Do not read a prompt back out of the archive; it is not there by
design.

`crew-codex sanitize-archive [--dir <path>] [--dry-run]` applies the identical
sanitizer to what is already on disk, for jobs archived by an earlier version.
It never deletes an archived job, rewrites only when the sanitized bytes differ,
and a second pass is byte-for-byte a no-op.

Model ladder (Codex CLI 0.159.3; the astra and sol ids are from the AIDEA gateway catalog): **gpt-6.3-astra** = frontier flagship,
replacing gpt-6-astra, which the AIDEA gateway no longer serves (2026-12-29).
The gateway's Codex catalog lists its default effort as `low`; the astra lane
pins `medium` explicitly. Reserved for the hardest work —
cross-cutting changes whose evidence is
scattered across many files or subsystems, multi-hour jobs that will outlive
a context window, debugging that Sol already needed a second round on, or
logic spanning retries, ownership and persisted state. Astra's cross-window
note-taking (retaining notes instead of compressing them as the window fills)
is experimental and opt-in per OpenAI's own announcement, requiring a
`config.toml` setting this fork does not set — **UNVERIFIED** whether it is
active for any dispatch made here, and not on its own a reason to pick this
lane.

**gpt-6.2-sol** = workhorse under Astra and the default implementer pin,
replacing gpt-6-sol, which the AIDEA gateway no longer serves (2026-12-29);
the catalog's default effort for it is `low`, so the sol lane pins `xhigh` and
the reviewer pins `medium` explicitly;
**gpt-6-luna** = fast/affordable low tier; **gpt-5.6-terra** = the Terra
lane's pin, kept on purpose even though the AIDEA gateway also serves
**gpt-6.1-terra**; it is not cheaper than GPT-6 Sol, so choose it only when the
brief names Terra. The gateway catalog also lists gpt-6.1-sol. The Codex CLI
also lists gpt-5.6-sol, gpt-5.6-luna, gpt-5.5 and gpt-5.3-codex-spark
(ultra-fast, not in the API); the AIDEA gateway serves none of those four, so
this plugin has no `spark` alias and `crew-codex` refuses `--model spark` and
`--model gpt-5.3-codex-spark` before dispatch.
GPT-5.4 Mini was retired on 2026-08-31 in favour of Luna and is no longer
listed. These models accept up to `xhigh` (Luna's ceiling is `max`; Astra and
Sol also list `ultra`). The companion runtime still rejects `max`/`ultra`, so
`xhigh` is the ceiling through this plugin, and `crew-codex`'s effort driver
keeps that same ceiling rather than widening it.

The practical **floor** is narrower than the validator's: the GPT-5.6 family
(sol/terra/luna), the retired gpt-6-astra, the retired gpt-6-sol *and*
gpt-6-luna return a 400 on `reasoning.effort` for `none` and `minimal`, and the
AIDEA gateway's Codex catalog lists neither for gpt-6.3-astra or gpt-6.2-sol,
so the usable ladder there is
`low|medium|high|xhigh`.
Both values are still accepted by the validator — it mirrors the runtime's
contract, not one family's — but on the `adversarial-review --effort` driver
path `crew-codex` warns on stderr before dispatching when `none`/`minimal` is
paired with a `gpt-5.6*` model, `gpt-6.3-astra` or `gpt-6-astra`,
`gpt-6.2-sol` or `gpt-6-sol`, `gpt-6-luna`, or no `--model` at all (the model
is then whatever `~/.codex/config.toml` sets, so the driver assumes the strict
case) — see `modelRejectsMinimalEfforts()` in
`lib/review-with-effort.mjs`. It warns, never blocks: the dispatch still goes
out and then fails at the API, not in the wrapper. That warning is scoped to
the driver, so a `task` dispatch with `none`/`minimal` gets no local warning
at all and fails straight at the API.
`codex-implementer-astra.md` is the only agent file that pre-empts this: it
instructs its lane to treat a request for `none` or `minimal` as `low` before
ever dispatching, so an Astra job launched through that agent never reaches
the 400. Other lanes pin `xhigh` and forward an explicitly requested effort
as given, letting the warning (or the API failure) surface.
