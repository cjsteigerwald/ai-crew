# pstack intake: worker handoff record

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting on it.

## Handoff record

The handoff itself is the W-steps and WS-steps of **Worker handoff** (operations/worker.md); it
starts only on `intake-budget.py` exit 1 (TRIGGER) or at the ceiling (exit 3, or the gate's
ceiling signals), never on exit 2. The coordinator's own handoff is H1-H6 in
operations/coordinator.md.

At W2 the worker writes `<dir>/handoff.md` (Write, or Edit at the ceiling) under its hold. It is
the successor's only briefing besides its launch prompt, so it names everything by absolute path
or id:

```markdown
# <item-slug> worker handoff

Role: pstack-intake worker for <dir>. Read <pstack-intake path> and operations/worker.md whole, then run WS1-WS3.
Predecessor: t3-thread://v1/<threadId> gen <g>
Lock: released | left-held gen <g>
Stale question: <M-id> | none          (left-held only: the W3 OWNER QUESTION)
Context at handoff: <the intake-budget.py line> | ceiling (no Bash)
Next: <lifecycle step, e.g. "item 12, call 2 fix round for review findings">
Item files: <item-dir>/packet.md, plan.md, run-state.md, approvals/<k>/ (or none yet)
Code: worktree <path>, branch <item-slug>/main (or <item-slug>/<piece>), PR <owner>/<repo>#<n> | none
Open mail: <M-ids posted with no reply>; <R-ids consumed with no effect>
Helpers: <task id, role, terminal state>   (every one terminal, W1)
Coordinator threadId: <id>
Delete tool: <path>
```

A field with nothing to say holds `none`. The successor re-checks every value against live state
(`intake-mail.sh inbox <dir>`, the lock owner file, `git -C <path> branch --show-current`) before it
acts on it; handoff.md is a pointer, never evidence.
