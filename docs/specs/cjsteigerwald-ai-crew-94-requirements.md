# cjsteigerwald-ai-crew-94: fix(crew-gates): PR-landing gate refuses natural owner approvals and the pstack-intake close-out answer

## Ticket
| Field | Value |
|---|---|
| Tracker | github |
| Host | github.com |
| Repo / project | cjsteigerwald/ai-crew |
| Id | 94 |
| URL | https://github.com/cjsteigerwald/ai-crew/issues/94 |
| docKey | cjsteigerwald-ai-crew-94 |

## Linked items
| Item | Class | Evidence |
|---|---|---|
| cjsteigerwald/ai-crew#93 | Related | issue body: "Proven on 2026-12-14 (PR #93)"; #93 landed at 1b2747a |

## Story
As the repo owner, I want my natural typed merge approvals ("merge pr #93", or just "merge" after the agent lists PRs to merge) to authorize those PRs, so that merges I asked for are not refused and I don't have to retype `merge #N`.

## Scope
**In scope**
- `crew-gates/hooks/merge-gate.py` `_line_auths`: filler words `pr`, `pull request`, `please` around `merge` and before a ref.
- Bare approvals with no ref (`merge`, `merge it`, `merge pr`, `merge prs`, `merge them`, `merge all`, `merge the prs`, `please merge`, optionally `when green`): approve every PR ref on the lines of the agent's last user-visible message that start with `Ready to merge:` (visible text only: HTML comments and link targets never count).
- The agent's last user-visible message: the latest assistant text (all text blocks of the assistant records sharing that record's `message.id`) or `mcp__t3-code__send_to_user` `message` input, whichever is latest before the owner record; tool_use / tool_result plumbing in between is skipped.
- AskUserQuestion answers (a user `tool_result` whose `tool_use_id` matches an `AskUserQuestion` tool_use) become owner interactions that never approve, so they revoke an earlier typed approval. Reason: the relay probe proved a model can author a dialog answer indistinguishable from the owner's.
- `crew-gates/README.md`: document the new forms, bare binding, the dialog rule and the probe evidence; fix the `when green` contradiction (README.md:303-305 vs :397).
- `dev-workflow/skills/pstack-intake/stages/close.md` step 11: the merge offer is not a dialog approval: the runner ends its message with a `Ready to merge: #N` line and tells the owner to type `merge` (or `merge #N`) as its own message.
- Tests: `crew-gates/tests/test_merge_gate.py` per AC; a dev-workflow test for the close.md wording.
- Version bumps: crew-gates 0.1.9 -> 0.1.10, dev-workflow 0.2.29 -> 0.2.30 (plugin.json, `.claude-plugin/marketplace.json`, the version pin in `dev-workflow/tests/run.sh:988-1001`).

**Out of scope**
- A bare `merge #N` matching any repo (merge-gate.py:469): unchanged existing behaviour.
- Bash commands containing the word "merge" being blocked (`classify_bash`): separate friction, not this issue.
- Dialog answers approving merges: dropped (owner, 2026-12-15) because model-relayed answers are indistinguishable.
- Other non-AskUserQuestion tool results: stay skipped as today.

## Constraints
- Fail-closed for merge calls is unchanged; only the owner's latest genuine interaction counts; any unknown word still voids a line; nothing a model wrote approves on its own: model text only selects which PRs a bare owner approval covers, and only on its `Ready to merge:` lines.
- No new runtime dependencies; Python stdlib only, as today.

## Gap table
| # | Row | Rating | Reason |
|---|---|---|---|
| 1 | Goal and problem | Present | owner confirmed the restatement (Decision log, 2026-12-15); dialog approvals later dropped by owner decision |
| 2 | Users / actors | Present | owner, intake runner, merge-gate, other agents that can answer dialogs (relay probe) |
| 3 | In scope | Present | Scope above, owner-approved, amended by the plan-pass decisions |
| 4 | Out of scope | Present | list above |
| 5 | Acceptance criteria | Present | AC table below |
| 6 | Data shapes | Present | answer record: type user, message.content [tool_result with tool_use_id], toolUseResult {questions[...], answers {<question>: <labels joined ", " or free text>}}; send_to_user is an assistant tool_use with input.message |
| 7 | Non-functional | Present | Constraints above |
| 8 | Dependencies | Present | none; #93 landed (origin/main 1b2747a) |
| 9 | Rollout | Present | version bumps; owner updates installed plugins after the PR lands |
| 10 | Verification | Present | AC table methods |
| 11 | Definition of done | Present | PR landed on main, AC verified, owner's installed crew-gates and dev-workflow updated |
| 12 | Risks | Present | widening the gate: negative tests AC-2/AC-2b/AC-4/AC-6; model-chosen refs limited to `Ready to merge:` lines of the last visible message (owner, 2026-12-16) |
| 13 | Contradictions | Present | dialog pick vs CI: moot, dialogs no longer approve |

## Acceptance criteria
| Id | Text | Disposition | Verification method |
|---|---|---|---|
| AC-1 | Given a genuine latest owner message `merge pr #93`, `merge PR #93`, `please merge #93`, `please merge PR #93` or `merge pull request #93`, when `parse_auths` runs, then it returns `Auth(pr=93)` (no `when green`), and `merge pr #93 when green` returns it with `when green` | active | automated: `python3 -m unittest discover -s crew-gates/tests -p 'test_merge_gate.py'` |
| AC-2 | Given `merge pr #93 now`, `merge pull #93`, `merge #93 and deploy` or `don't merge`, when `parse_auths` runs, then it returns `[]` | active | automated: same command |
| AC-2b | Given a bare owner approval (`merge`, `merge it`, `merge pr`, `merge prs`, `merge them`, `merge all`, `merge the prs`, `please merge`, each optionally ending `when green`), when the merge of N is attempted, then it is allowed exactly when a plain line that starts with `Ready to merge:` in the visible text of the agent's last user-visible message, and holds nothing after the colon but refs and separators (any other content voids the line; plan design note 2), names N (`#N`, `owner/repo#N` or `https://github.com/owner/repo/pull/N`); several refs on such lines are all approved; refs on other lines (including lines that merely contain `merge`, such as `Do not merge #96`), inside HTML comments or link targets, in earlier messages, or a last message with no such line approve nothing; the last visible message is found past later tool_use/tool_result records and includes `send_to_user` messages | active | automated: same command |
| AC-3 | Given the latest owner interaction is an AskUserQuestion answer (any label, including `Merge #N`, or free text), when the merge of N is attempted, then it is denied | active | automated: same command |
| AC-4 | Given a non-AskUserQuestion tool_result (for example a Bash result) whose `toolUseResult` has `questions` and `answers` keys, then it is neither an approval nor an owner interaction: a typed `merge #N` before it still allows | active | automated: same command |
| AC-5 | Given a typed `merge #N` followed by a later AskUserQuestion answer, or by a later plain owner message, when the merge is attempted, then it is denied | active | automated: same command |
| AC-6 | Given an assistant, sidechain, meta or compact-summary record containing `merge #N`, then it never approves | active | automated: same command |
| AC-7 | `crew-gates/README.md` documents the new forms, bare binding, the dialog rule with the relay-probe evidence, and no longer contradicts itself on `when green` | active | automated: same command passes + README diff reviewed in step 8 |
| AC-8 | Given `dev-workflow/skills/pstack-intake/stages/close.md` step 11, then its merge offer has the runner end with a `Ready to merge: #N` line and tells the owner to type `merge` (or `merge #N`) as its own message, and no longer treats a dialog pick as the merge approval; a dev-workflow test asserts the wording | active | automated: `bash dev-workflow/tests/run.sh` |
| AC-9 | All suites and the scrub pass: `bash crew-gates/tests/run.sh`, `bash dev-workflow/tests/run.sh`, `bash scripts/scrub-check.sh --check-overbroad --allow scripts/scrub-allow.txt .`; versions bumped (crew-gates 0.1.10, dev-workflow 0.2.30) | active | automated: those commands |
| AC-10 | Live: the worktree's `merge-gate.py`, fed a PreToolUse input for `gh pr merge <this PR> -R cjsteigerwald/ai-crew` with this intake thread's real transcript, allows after the owner types a bare `merge` in reply to a message whose `Ready to merge: #<PR>` line names the PR, and denies after a later dialog answer | active | manual by user (owner types `merge`; runner runs the hook and shows both decisions) |

## Decision log
- Q: restatement (step 3.1) correct? -> A: Correct (2026-12-15). Row 1 Present.
- Q: does a later non-merge dialog answer revoke a typed approval? -> A: Yes, revokes; any dialog answer is the owner's latest interaction (2026-12-15).
- Q: how does the gate treat a dialog merge pick? -> A: as `when green` (2026-12-15). Superseded by the "Dialog auth" decision below.
- Q: relayed dialog answers (coordinator over T3 WS)? -> A: probe for a marker; reject relayed answers if visible, else accept the risk and document it (2026-12-15). Superseded below.
- Q: must an approval name the PR? -> A: No. Owner: "As part of natural dialogue I don't [want] it required to include PR number. I should be able to simple request merge pr or give a specific pr number" and "I want to be able to merge multiple PRs if they are listed in the last message" (2026-12-15).
- Q: repo owner and who merges? -> A: ours (owner's repo); this session merges after the owner's OK (typed `merge #N` while crew-gates 0.1.9 is installed) (2026-12-15).
- Plan pass (interrogate, 4 seats) + relay probe: `t3_pending_request respond` from this thread produced a dialog answer record identical to owner-clicked ones (c74c9c36...jsonl:35); "label contains merge" approved ownership answers and free text (plan-pass-findings.md).
- Q: should a dialog merge pick approve? -> A: "No: dialogs only revoke" (2026-12-15). AC-3/AC-4/AC-5/AC-8/AC-10 rewritten.
- Q: which refs does a bare approval cover? -> A: "Refs on 'merge' lines" of the agent's last message (2026-12-15). AC-2b rewritten.
- Step 8 round 1 (thermos M1): "Do not merge #96" on a merge line approved #96. Q: which lines bind a bare approval? -> A: only lines that start with `Ready to merge:` in the agent's last visible message, visible text only (no HTML comments, no link targets) (owner, dialog, 2026-12-16). AC-2b, Scope, Constraints and Risks rewritten.

## Approvals
- 2026-12-15: requirements Ready (user OK: "Approve as written" on scope, rollout, done, AC-1..AC-10 + AC-2b)
- 2026-12-15: requirements amended by owner decisions "Dialog auth: No: dialogs only revoke" and "Bare scope: Refs on 'merge' lines" (plan pass); re-shown with the plan for approval
- 2026-12-15: plan approved (user), plan.md sha256 1524a5c0de89; amended requirements accepted with it
- 2026-12-16: AC-2b amended by owner decision (dialog, step 8 round 1): bare approval binds only `Ready to merge:` lines, visible text only; this is the owner's OK for the amended requirements
- 2026-12-16: plan pass 2 fixes narrow AC-2b to plain Ready lines holding only refs (fail closed); plan.md sha256 00bd3ad4fa4b recorded under the owner's decision (decide and report)
