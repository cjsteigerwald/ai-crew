# Gap-analysis checklist

Rate each row Present / Vague / Missing with a one-line reason citing where in the fetched
sources it lives. Missing means every fetched source was checked. A row the user defers is
recorded "deferred (user) <date>", never Present.

| # | Row | What Present looks like |
|---|---|---|
| 1 | Goal and problem | One sentence of the outcome and the problem it removes, confirmed by the user's restatement check in step 3. |
| 2 | Users / actors | Every person, role, or system that triggers or observes the behaviour is named. |
| 3 | In scope | A list of behaviours, components, and environments this ticket changes. |
| 4 | Out of scope | Nearby work a reader would assume is included, each with why it is excluded or which ticket owns it. |
| 5 | Acceptance criteria | Each AC is testable as written: Given/When/Then, or a command plus expected output. "Works", "fast", "handles errors" are Vague. |
| 6 | Data shapes and interfaces touched | The types, schemas, APIs, CLI flags, or files whose shape changes are named, with before and after. |
| 7 | Non-functional constraints | Performance, security, compatibility, or limits stated as measurable values, or "none beyond current behaviour" confirmed. |
| 8 | Dependencies and blockers | Every item that must land first is linked with its state; repo gates named. |
| 9 | Rollout / migration / flags | How it ships: flag, migration, backfill, ordering, or "plain deploy" confirmed. |
| 10 | Verification method | Each AC maps to automated command, manual by user, or post-merge check. |
| 11 | Definition of done | The state that closes the ticket: merged, deployed, verified where, who signs off. |
| 12 | Risks | Known ways this breaks something else, each with a mitigation or explicit acceptance. |
| 13 | Contradictions | No conflict between sources remains; each listed conflict shows both statements, where each lives, and the user's resolution. |

Rules:

- Rate what this ticket says, not similar tickets.
- A question asked in the ticket's comments and never answered is its own gap.
- A row touched by a contradiction cannot be Present until the contradiction is resolved or
  deferred.
- On resume, a refetch diff reopens every row the change touches.
