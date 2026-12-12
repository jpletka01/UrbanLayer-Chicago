# Next session: crime patterns step 0.6: forecast harness, sealed test, K, perturbation, stability (prompt)

Start this in a fresh session. Read `claude-context/guides/crime-patterns-runbook.md` first, then `plans/2026-12-11_crime-patterns-prd.md` §3, §5, §6, §6c and C5.10, and `decisions/2026-12_crime-patterns.md` Items 180-184. Build on the branch that holds step 0.5 (`main` once #313-#315 and 0.5's PR have landed; say which in the report).

**Approval check:** Phase 0 building is approved (PRD box ticked, 2026-12-11). The launch gate doesn't block this step.

**Goal:** build the rolling-origin forecast harness (baselines B0-B4, challengers C1-C3), choose on validation data (2024), freeze everything in a decision Item, then score the sealed test **once** (origins from 2025-01-01, outcome windows ending ≤ 2026-10-31) and decide O1, O2, O4 and K1-K2.

**What step 0.5 leaves you (Item 184), and it narrows this step:**
- **Sufficiency (Q1) leaves few eligible cases:** 28-day horizon, only category 3 (vehicle stolen) at community areas; 91-day, categories 1, 3, 5 at community areas. Categories 1 and 3 are the ones PRD §4 gives a forecast. Don't score an ineligible case to get a result. Census tracts weren't tested (about res 8's size, where 28 days fails); say so.
- **Exposure:** category 1 per occupied home passes at community areas; category 3 has no passing denominator (counts; area or a failed candidate only as a model covariate, never a shown rate).
- **The flag almost never fires** (0-1% of cells on real 2024 quarters; FDR 5%, `descriptive.benjamini_hochberg`), so K1-K2 will have very few flagged cell-quarters. Count them on validation first. If there are too few for a bootstrap interval, record K as not testable; don't loosen the flag.
- **The typical and recent readings don't pass Phase 0 as specified** (B2, D1, D2), and the outlook ships only if the typical reading ships. Ask the coordinator before starting whether Jack has decided B2 / D1 (Item 184, "What a launch decision would have to choose"); if Jack says the sealed test isn't worth unsealing while nothing can ship, **stop: a sealed set can only be opened once.** Run the harness on validation data either way.
- Code to reuse: `backend/crime_patterns/{categories,footprints,exposure,descriptive}.py`, `eval/crime_descriptive.py` (`Assignment`, `load_rows`, `cells_table`).

**At the unseal, and only then** (frozen definitions, recorded in the same Item): S1's 2024→25 pair (already decided, report it) and **S2** (2022-23 vs 2024-25 top-fifth retention, ≥ 50%, CI lower bound ≥ 40%, at Item 184's typical units); A1 on the 2025-01 → 2026-09 quarters.

**Acceptance:** O1, O2, O4, K1-K2 (and S2, A1) decided per eligible case with intervals from the two-way block bootstrap and effective sample sizes (§6); the freeze Item committed before any 2025+ row is read; code and hermetic tests merged; the 0.7 prompt written.

**Open for Jack:** whether to unseal now (above); whether category 4's own schedule (test origins from 2025-10) is run at all.

**Rules and close-out:** the runbook's working rules (own worktree; $0 model spend; no secrets or raw crime data in git; hermetic tests; server commands through Jack; never touch production; PRD C5 thresholds frozen) and its step close-out checklist, including the 0.7 prompt. One PR, merge when green and done. End with the report for the coordinator, then stop.
