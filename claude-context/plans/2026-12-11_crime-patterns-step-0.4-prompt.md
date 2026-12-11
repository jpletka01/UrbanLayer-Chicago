# Next session: crime patterns step 0.4: block footprints, boundary gates, sufficiency (prompt)

Start this in a fresh session. Read `claude-context/guides/crime-patterns-runbook.md` first, then the PRD it names (`plans/2026-12-11_crime-patterns-prd.md`), especially §4b, §6 and C5.6-C5.7, and `decisions/2026-12_crime-patterns.md` (Items 180-181: what step 0.2 fixed).

**Approval check:** Phase 0 building is approved (Jack ticked the PRD box, 2026-12-11). The launch gate (counsel named, L1-L5 and Appendix A sent) doesn't block this step. Step 0.3 can run alongside this one.

**Goal:** build block-footprint incident weights, run boundary gates B1-B2, and run the sufficiency check Q1 that picks the candidate resolutions.

**What 0.2 gives you:** `backend/crime_patterns/categories.py` (`classify`, `HISTORY_START`): use it for every category definition. Categories 1, 2, 3, 5 have history from 2019-01; category 4 only from 2024-08-01. Burglary at an unassigned location is in neither category 1 nor 2; incidents without coordinates are excluded from cell rates and counted at community-area level.

**Scope (PRD C5.6-C5.7, §4b, §6):**
1. **Block footprints:** for each block label, the set of coordinates the City has published for it (from the live dataset now; the archive's history later). Incident weight *w(b,c)* = the share of the block's published points in cell *c*; blocks with fewer than 5 published points use the incident's own point. Never estimate where on the block an incident happened and never derive an address. Pure, tested code; the cell grid is H3 res 7, 8 and 9, plus equal-area square grids at four half-cell offsets for method 3.
2. **Gates B1-B2** at each resolution, per category: each reading computed (1) from raw points, (2) from block-footprint weights, (3) from footprint weights on the offset grids. B1: ≥ 90% of cells keep the same band across 1 and 2. B2: ≥ 85% across the grid variants. Use the same provisional band definition for both (state it; step 0.5 owns the final one). If B1 or B2 fails at a resolution, that resolution is out; flipped cells show as "about typical".
3. **Sufficiency Q1** (§6): ≥ 80% of exposed cells have expected count ≥ 3 in the reading's window, per category and resolution. Exposure tables aren't built yet (step 0.3), so define "exposed" as cells with any land use that can host the category (Assessor residential / commercial classes, parking, streets for robbery) and say so; 0.3 or 0.5 re-checks it with the real tables.
4. **Resolution choice:** per category, the finest resolution that passes B1, B2 and Q1; record the table.

**Data:** live Socrata aggregates through the step-0.2 classifier; raw rows stay out of git. The block's published points need row-level coordinates in memory or a gitignored cache only.

**Acceptance:** B1, B2, Q1 decided with numbers per category and resolution; the chosen resolutions recorded; weights code and tests merged; a decision Item; the 0.5 prompt (`plans/2026-12-11_crime-patterns-step-0.5-prompt.md`: descriptive D1-D3, persistence S1-S2, anomaly A1-A2) written **only if step 0.3 has already finished** (check the runbook table on `main`), otherwise note in the report that 0.3's close-out writes it.

**Rules and close-out:** follow the runbook's working rules (branch from current `main` in your own worktree; $0 model spend; no secrets or raw crime data in git; hermetic tests; server and host commands through Jack; never touch production; the PRD C5 gate thresholds are frozen) and its step close-out checklist. Jack does not want to approve each decision: decide within the PRD, record decisions in `decisions/2026-12_crime-patterns.md`, and ask only what only he can answer. One PR, merge when green and done. End with the report for the coordinator, then stop.
