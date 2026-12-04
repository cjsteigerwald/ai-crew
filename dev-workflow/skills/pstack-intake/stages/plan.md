# pstack intake: plan (step 6)

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting in this stage.

## 6. Plan and tickets

1. When the work is shaped by a data type or interface, run `t3-pstack:architect` with its
   checkpoint (paste the Delegate contract: design sketch only, stop before code). Save the
   sketch as `<handoffs_dir>/<docKey>/sketch.md` and record that path.
2. If step 3 flagged multi-session, run `t3-pstack:figure-it-out` to design the phase list only
   (Delegate contract, stop point "phase list reported"). Its execution belongs to step 7.
3. Write `<handoffs_dir>/<docKey>/plan.md` from the plan skeleton in
   [template.md](../template.md). poteto-mode's `multi-phase-plan` playbook is advice for phase
   splitting and its verification boxes only; its readiness rule and execution go-ahead do not
   apply here.
   - **Phases -> Slices.** Each slice: id, goal in plain words, AC ids it delivers, files it
     expects to touch, suggested playbook (`feature` / `bug-fix` / `refactoring`; a hint,
     poteto-mode routes, step 7), and a required **Verification** block:
     - **Tests:** the unit or integration tests to add or change, by file or name, and what
       each proves.
     - **Live check:** a concrete scenario on the real surface (a command, a request or a UI
       step) and its pass predicate: the exact output or state that counts as pass.
     - **Perf:** the metric, the probe and the threshold, or `n/a: <reason>`.
     - **AC map:** which of the slice's AC ids each check proves, consistent with each AC's
       verification method in the requirements doc (automated command / manual by user /
       post-merge).
   - **Coverage check.** Run `<coverage script> <handoffs_dir>/<docKey>/requirements.md <handoffs_dir>/<docKey>/plan.md`
     (`<pstack-intake path>`, `skills/pstack-intake/SKILL.md` replaced by `scripts/intake-coverage.sh`:
     each active AC in one slice and its AC map, inactive AC in none, Verification blocks
     complete) until it exits 0, before items 5 and 6; exit 2 is a usage error. Whether each
     mapped check proves its AC stays your judgment.
   - **Endpoint:** one draft PR. **Tier:** from **Review tiers** (stages/validate.md), applied to the planned change.
4. **Sub-issues.** Run this before items 5 and 6, so the ids are in `plan.md` before its hash
   is recorded. **Large** means the plan has two or more slices. A multi-session item
   (flagged in step 3) is always large: plan at least one slice per phase. A large item gets
   one sub-issue per slice. This is required, not an offer. A single-slice item gets none.
   - Before showing the list, check `gh`: `gh issue create --help` must list `--parent` and
     `--blocked-by`; otherwise log it and stop like a decline. Then show the list (title, AC
     ids, `Blocked by` lines; for Jira, the GitHub parent first) and ask ONE question: create
     as listed (Recommended) or edit the list. There is no Skip, and "skip" here counts as
     declining. If the user declines, log it and stop before step 7 (a terminal stop, step 0).
     Never implement a large item without sub-issues, and never cut a multi-session item to one
     slice to avoid them.
   - GitHub: `gh issue create -R <parent's owner>/<repo> --parent <N> --blocked-by <M,...> --title ... --body-file ...`
     (`-R` names the parent issue's repo, which may differ from the code repo; create blockers
     first so `--blocked-by` can name them). The body lists the slice's AC ids,
     `Part of owner/repo#N`, and `Blocked by owner/repo#M` lines, which stay the record.
     Read back `gh api repos/<owner>/<repo>/issues/<N>/sub_issues --jq '.[].number'` and confirm
     every child is listed.
   - Jira: there are no Jira sub-tasks. First create a GitHub parent issue in the code repo:
     `gh issue create -R <owner>/<repo> --title "<KEY>: <ticket title>" --body-file ...`, its
     body linking the Jira issue URL and listing the slices. Then create the sub-issues under
     that parent exactly as for GitHub (`--parent <parent N>`, `--blocked-by`), and read them
     back the same way. After the read-back, offer (live yes, with Skip) a Jira comment that
     links the GitHub parent.
   - Write each sub-issue id against its slice in `plan.md` (and the GitHub parent of a Jira
     item), and record them in Chain artifacts.
   - When item 5's review or item 6's approval changes the slice list, rerun this item against
     the sub-issues that already exist (add or edit them under the same one-yes rule, offer
     each close with Skip), then rerun item 5.
5. Full tier: run `t3-pstack:interrogate` on the plan doc (Delegate contract, report only),
   with its adversaries on the entries of crew-config array key `intake_interrogate_seats`
   (`crew_config_list intake_interrogate_seats`; **Interrogate seats**, stages/validate.md), or,
   when that key is absent from the config file, on the sheet's `interrogate reviewers` line.
   Disposition each finding per **Review tiers** (stages/validate.md); record `plan pass @<plan.md sha256, first 12 hex>`.
6. **Approval:** user OK on `plan.md`, shown with every slice's Verification block, appended
   to `requirements.md`'s Approvals with the plan.md sha256 and logged, before step 7.
7. **Handoff.** After Approval, before step 7: read [operations/handoff.md](../operations/handoff.md) whole and run it.
