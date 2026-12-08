# cjsteigerwald-ai-crew-85 plan

Tier: Full (agent / skill / command definitions; diff Full, brief none). Endpoint: one draft PR.
Design: none. Phases: single phase.

Base: origin/main 6264d4010e4b. All skill paths below are under `dev-workflow/skills/pstack-intake/`. Text-only edits: no script changes. Each new rule gets a substring pin in `dev-workflow/tests/run.sh`, in the same style as the existing pins (`sx_has "AC-<n>" <file> "$SX_<FILE>" '<exact substring>' # <tag>`; see run.sh:1685, 1704, 1716). Keep every existing pin passing. Pinned sentences this slice touches or sits next to (all in `dev-workflow/tests/run.sh` at base): O14 :1685, L1 :1696 (`**Start over**, **Pausing** and a held Freshness stop (stages/validate.md) keep the lock.`), V2 :1704, R7 :1715 (resume.md:54 held-stop sentence), I1 :1716, X18 :1749 (`sx_not`, must stay absent). V2, I1 and O14 keep their substrings unchanged. L1 and R7 are updated in the same commit as their sentence (change 3), with the reason in the commit message; X18 is rechecked after. New pins use tags that do not collide with existing ones (e.g. `# N85-L1`, not `# L1`).

## S1: fix #82's deferred low findings L1-L4 and R2 in the pstack-intake text, pin each, bump to 0.2.29
- AC: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7
- Files: `dev-workflow/skills/pstack-intake/operations/ownership.md`, `dev-workflow/skills/pstack-intake/operations/resume.md`, `dev-workflow/skills/pstack-intake/operations/interruption.md`, `dev-workflow/skills/pstack-intake/stages/validate.md`, `dev-workflow/.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`
- Tests paths: `dev-workflow/tests/run.sh`
- Suggested playbook: bug-fix (a hint; poteto-mode routes)
- Sub-issue: none (single slice); Blocked by: none

Changes:
1. L1 (AC-1), `operations/ownership.md` **Another owner's task**, near the **Attribution** and **Line shapes** sentences (main :79-84): add one sentence: an `in-thread` line (or an `agent (Agent lane)` line, judged like one) with no `owner | claimed gen <n>` line above it has no attributed thread to read and is not live (only a run older than the owner lock has one). Keep the existing O14 sentence (:95) byte-identical.
2. L2 (AC-2): `stages/validate.md:244` `still blocks)..` -> `still blocks).`; `operations/interruption.md:17` `never cancelled..` -> `never cancelled.`. Nothing else on those lines changes.
3. L3 (AC-3): `operations/ownership.md` **Release** (main :50), the list "**Start over**, **Pausing** and a held Freshness stop (stages/validate.md) keep the lock" gains resume.md's interrupted-run held stop (resume.md:54, "a held stop: the lock is kept"). In `operations/resume.md:54`, add that a coordinator's child sends that stop to its coordinator as `OWNER QUESTION:`, reusing the clause stages/validate.md uses for its held stop (validate.md:246 region; copy its wording). Both edits land inside pinned substrings L1 (run.sh:1696) and R7 (run.sh:1715): update those two pins to the new sentences in the same commit and say why; keep X18 (:1749) passing. (Plan pass PP-2.)
4. L4 (AC-4). The held-stop record today keeps only `trigger <kind>: <AC ids>` and the old snapshot (`stages/validate.md:246-247`), so no durable copy of the blocked fetch exists (plan pass PP-1). Two edits:
   - `stages/validate.md` held stop (:246-247): when `<kind>` is `refetch diff`, also write the blocked fetch (primary and Equivalents, same format as `snapshot.md`) to `<handoffs_dir>/<docKey>/snapshot.blocked.md`; `snapshot.md` stays the comparison base until the confirm passes.
   - `operations/resume.md` item 1 (main :29-35): when the held line's trigger is `refetch diff` and the helper confirm passes, run **Freshness rules** for that change against `snapshot.blocked.md`, then rewrite `snapshot.md` (and the Fetched snapshot) from `snapshot.blocked.md` and remove it, before the refetch. The refetch then diffs against the rebuilt snapshot, so the held change is not logged a second time, while any change made after the hold still shows as its own refetch diff and gets its own Freshness pass. When the trigger is `refetch diff` and `snapshot.blocked.md` is missing (a run held before this change), fall back to today's behaviour (refetch and diff against `snapshot.md`); the change may then be logged twice, which is safe.
5. R2 (AC-5), `operations/resume.md` item 1: name the re-check that ownership.md O14 points to ("Freshness at the next Resume (resume.md item 1)"). While the held line stands, re-check each blocking task that belongs to another owner per **Another owner's task** (operations/ownership.md), never with `task_status` or `task_cancel`, and log a completion line for each not-live outcome.
6. Version (rollout): `dev-workflow/.claude-plugin/plugin.json:3` and `.claude-plugin/marketplace.json:45` go 0.2.28 -> 0.2.29. Update the version pin at `dev-workflow/tests/run.sh:987-1003` to 0.2.29 (its message text included).
7. AC-7 is delivered by the PR body (step 10): a "Known limits" section names the cross-thread settle of another thread's stalled child from a top-level thread as not verified live.

Commits carry the trailer `Slice: S1` (docs copies: `Slice: docs`), conventional titles (`fix(dev-workflow): ...`, `chore(dev-workflow): bump to 0.2.29`).

### Verification
- Tests: `dev-workflow/tests/run.sh`: new pins for L1 (ownership.md not-live sentence), L3 (pins L1 :1696 and R7 :1715 updated to the new keep-lock list and the resume.md:54 `OWNER QUESTION:` clause), L4 (validate.md writes `snapshot.blocked.md` on a `refetch diff` held stop; resume.md rebuilds `snapshot.md` from it before the refetch, and the missing-file fallback), R2 (resume.md item 1 re-check per **Another owner's task**); version pin at 0.2.29; existing V2, I1, O14 pins unchanged and passing; X18 still passing.
- Live check: from the worktree, `bash dev-workflow/tests/run.sh` exits 0 and prints no FAIL line; `grep -nE '\)\.\.|cancelled\.\.' dev-workflow/skills/pstack-intake/stages/validate.md dev-workflow/skills/pstack-intake/operations/interruption.md` prints nothing (exit 1); after the PR exists, `gh pr view <n> -R cjsteigerwald/ai-crew --json body` shows the Known limits line for the cross-thread settle.
- Perf: n/a: skill text and a test file only; no runtime path.
- AC map: AC-1: new L1 pin in run.sh (automated: `bash dev-workflow/tests/run.sh`); AC-2: the grep above prints nothing, and V2 and I1 pins pass (automated); AC-3: new L3 pins (automated: `bash dev-workflow/tests/run.sh`); AC-4: new L4 pin (automated: `bash dev-workflow/tests/run.sh`); AC-5: new R2 pin (automated: `bash dev-workflow/tests/run.sh`); AC-6: `bash dev-workflow/tests/run.sh` exits 0 on the PR head (automated); AC-7: PR body read back with `gh pr view` (automated)

## Coverage check
intake-coverage: PASS 0 problems
