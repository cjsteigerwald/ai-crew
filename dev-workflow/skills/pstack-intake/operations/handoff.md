# pstack intake: handoff (step 6, item 7)

Part of [pstack-intake](../SKILL.md). Read the router first; read this file whole before acting on it.

## Handoff

   - Write `<handoffs_dir>/<docKey>/handoff.md`: a `# <docKey> handoff` title, then the first
     body line
     `Role: intake runner. Resume with dev-workflow:pstack-intake ("continue <docKey>"); next step 7.`
     and under it the line `Resume: continue <docKey lowercase>`, the resume memory's name.
     Then the state a fresh thread needs: absolute paths of `requirements.md`, `run-state.md`
     (Run log included), `plan.md` and `snapshot.md`; the run branch `<docKey lowercase>/main`
     (created in step 7); the sub-issues (and a Jira item's GitHub parent); the Config values;
     this thread's link; the coordinator's threadId, when the run has one. Right after the
     Resume line, add the `## Handoff checklist` below, trimmed from the
     `dev-workflow:coordinate-threads` "Resuming" template to what an intake runner does; tick
     each line as it completes, and keep both in step when either changes. It matters only on
     the **Fresh thread** path; on **This thread** leave it unticked.
     ```markdown
     ## Handoff checklist

     Old runner: <this thread's link>
     Context at handoff: <usedTokens>/<maxTokens> or <unread: reason>

     - [ ] old: handoff.md written; resume memory saved or skipped (step 6)
     - [ ] old: fresh thread launched: <fresh thread link | launch failed: error>
     - [ ] old: fresh thread pinned
     - [ ] old: re-pointed <helper thread link>: <sent | error> (one line per helper)
     - [ ] old: handoff done; releasing the Owner lock
     - [ ] new: lock claimed (Takeover); pinned (step 0 backstop); old line marked forwarding
     - [ ] new: gap check of the old thread done; anything unhandled handled
     - [ ] new: re-sent "Coordinator moved" where a re-point failed or never went out (or: none needed)
     - [ ] new: ACK from <helper thread link>: <acked | re-sent | owner told> (one line per helper)
     - [ ] new: old thread unpinned, then settled; user told it will be deleted once drained
     - [ ] new: old thread drained; its active-coordinators.md line removed; deleted with `t3-delete-thread` from this thread (or user told "ready to delete now" if it failed)
     ```
   - When the harness gives this session a memory directory, write a resume memory there named
     `<docKey lowercase>`: "continue <docKey>" resumes pstack-intake from `<handoff.md path>`,
     with the date and 1-2 lines of state. Add or refresh its line in that directory's
     `MEMORY.md` index. With no memory directory, skip this and say so.
   - Log `step 6 | handoff written | head <sha> | handoff <path> memory <path or "skipped: no memory directory">`.
   - Read this thread's context use with the **Context budget** check in
     `dev-workflow:coordinate-threads` section 4 (read-only query, same fallbacks, same budget:
     20% of the window by default, or the fraction or token count the user sets) and write the reading on the checklist's `Context at handoff`
     line.
   - Ask ONE question (**Controls**): continue in this thread (Recommended while the reading is
     under budget), or launch a fresh thread (Recommended once it is over budget, or when it
     could not be read). Skip counts as the Recommended option.
   - **This thread:** log the choice and go to step 7.
   - **Fresh thread:** first log `step 6 | handoff: launching fresh thread | head <sha> |`,
     then `t3_thread_launch` in the coordinator home's T3 project (`t3_project_list`) with the
     brief `continue <docKey>` and the absolute path of `handoff.md`. Before launching, list in
     `handoff.md` every helper thread that reports to this thread (threadId, link, task, open
     PRs). When this run is a
     coordinator's child (its own brief names a `Coordinator threadId`), also put that line in
     `handoff.md` and the launch brief, so the fresh thread reports to the coordinator as
     `dev-workflow:coordinate-threads` section 3 describes.
     **Launch fails:** nothing has moved and this thread still holds the lock. Log
     `step 6 | handoff: launch failed | head <sha> | <error>`, mark the checklist launch line
     `launch failed: <error>`, then ask ONE question: retry the
     launch (repeat this **Fresh thread** bullet from its first log line, so **Takeover**
     still sees a pending handoff), or continue here (go to step 7).
     **Launch succeeds:** log `step 6 | handoff: fresh thread <link> | head <sha> |`. Right
     after it, pin the fresh thread (`t3_thread_organize`, action `pin`, with its threadId; its
     own step 0 pin stays as a backstop), then re-point every helper `handoff.md` lists, with the
     message and ACK request `dev-workflow:coordinate-threads` "Resuming" step 4 gives
     (`t3_thread_send`, mode `queue`, "Coordinator moved: report to `<fresh threadId>`" … reply
     `ACK coordinator moved`). Tick the matching checklist lines (each helper's with `sent` or
     the send's error), then `old: handoff done`. Then **Release** the **Owner lock**. The
     checklist ticks are this thread's last writes, made before the release, so nothing is
     written without the lock. End the
     turn, still registered. If a helper's late report wakes this thread afterwards, forward it
     to the fresh thread and do nothing else (the `Forwarded from <old threadId>:` prefix of
     "Resuming" step 4). The new thread
     runs **Resume** (step 0 first) and **Takeover**, which claims the lock and marks this
     thread's `active-coordinators.md` line as forwarding until close-out.
   - **Continue here** (the user comes back to this thread after a release): **Claim** the
     lock first. When the claim fails, another thread owns the run: tell the user which (its
     link from `<lock>/owner`) and stop. When it succeeds, re-read the Run log; when another
     thread logged anything after this thread's link line, tell the user what and ask before
     continuing. Otherwise re-add this thread's `active-coordinators.md` line if it is gone,
     log `step 6 | handoff: continued here (user) | head <sha> |` and go to step 7.
