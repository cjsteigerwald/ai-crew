# cjsteigerwald-ai-crew-89 amendments

A-1: commit 35bc467 Slice: S1: fix round 1 (R1-R5) is S1 work; its Slice: S1 trailer was split from Co-Authored-By by a blank line, so git reads none (owner, 2026-12-14)
A-2: S1 +reject a newline inside a claude_md_skip key entry or inside AI_CREW_CLAUDE_MD_SKIP, naming the key or variable: a newline split one name into two and skipped the wrong plugin (review R1) (owner, 2026-12-14)
A-3: S1 +trim claude_md_skip key entries with the same jq trim as env entries, NBSP included: one normalization so key and env resolve a name identically (review R2) (owner, 2026-12-14)
A-4: S1 +ai-crew-update SKILL.md note that a crew config without .marketplaces breaks status, update and verify until cjsteigerwald/ai-crew#92 lands: the documented setup leads a user into that crash (review R5) (owner, 2026-12-14)
