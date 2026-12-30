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
   - **Endpoint:** one draft PR. **Tier:** pick per **Review tiers** (stages/validate.md; brief floor included), applied to the planned change.
4. **Sub-issues.** Replaced in U6/U7 (AC-21, AC-77(c)).
5. Full tier: run `t3-pstack:interrogate` on the plan doc (Delegate contract, report only),
   with the seats resolved per **Interrogate seats** (stages/validate.md; crew-config key
   `intake_interrogate_seats`).
   Disposition each finding per **Review tiers** (stages/validate.md); record `plan pass @<plan.md sha256, first 12 hex>`.
6. **Approval:** replaced in U6/U7 (AC-20, AC-25, AC-75).
7. **Handoff.** After Approval, before step 7: read [operations/handoff.md](../operations/handoff.md) whole and run it.
