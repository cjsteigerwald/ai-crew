# cjsteigerwald-ai-crew-76 amendments

A-1: S1 +crew-configure set-list refuses fewer than 2 non-blank intake_interrogate_seats values (exit 2): matches the preflight 2-seat minimum so set-list cannot store a config preflight rejects (review R2) (owner, 2026-12-05)
A-2: S1 +crew-configure set-list refuses a value containing a newline for every array key: crew_config_list reads one entry per line, so an embedded newline miscounts entries (review R3) (owner, 2026-12-05)
A-3: S1 +preflight step 0 rejects a blank or newline-containing entry in intake_interrogate_seats, in addition to fewer than 2 non-blank entries: entries are counted the way crew_config_list reads them (review R3) (owner, 2026-12-05)
A-4: S1 +validate.md step 8 treats an intake-coverage.sh failure as a requirements change under Freshness rules: states the exit 1 outcome the plan left open (review R8) (owner, 2026-12-05)
A-5: S1 +validate.md Review tiers records both the diff-derived tier and the brief's tier in the Tier: line: makes the coordinator tier floor auditable (review R1) (owner, 2026-12-05)
A-6: S1 +intake_interrogate_seats is not documented in lib/crew-config.example.json (plan.md:30 named it): setting it there contradicts the documented unset default; the two key tables document it (review R4) (owner, 2026-12-05)
