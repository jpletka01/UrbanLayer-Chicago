# Next session: crime patterns step 0.3: exposure tables (prompt)

Start this in a fresh session. Read `claude-context/guides/crime-patterns-runbook.md` first, then the PRD it names (`plans/2026-12-11_crime-patterns-prd.md`), especially §4a and C5.5, and `decisions/2026-12_crime-patterns.md` (Items 180-181: what step 0.2 fixed).

**Approval check:** Phase 0 building is approved (Jack ticked the PRD box, 2026-12-11). The launch gate (counsel named, L1-L5 and Appendix A sent) doesn't block this step. Step 0.4 can run alongside this one.

**Goal:** build the exposure tables and the dasymetric allocation, write the suppression rule as code, and run gates X1-X4 (PRD C5) per category and candidate denominator.

**What 0.2 gives you:** `backend/crime_patterns/categories.py` (`classify`, `HISTORY_START`). Categories 1, 2, 3, 5 have full history from 2019-01; category 4 only from 2024-08-01. Burglary at an unassigned location (street, alley, blank, "OTHER") is in neither category 1 nor 2. Category 3's series is completed thefts; attempts are a separate sub-series.

**Scope (PRD C5.5, §4a):**
1. The candidate denominators in the §4a table, per category, with their sources, vintages and limits (Census 2020 H1/P1 blocks, Assessor units from the Discovery index, active business licenses, LODES workplace jobs, ACS B25046 vehicles by tract, Assessor parking classes, CTA entries; ask the City about registered vehicles only if it costs Jack nothing).
2. Dasymetric allocation to candidate cells by the §4a source-geography table, with each cell recording `allocation_method` mix and `fallback_share`. Report, per denominator, the share allocated at each step and which cells change band between dasymetric and plain area allocation. Cells: use H3 res 7, 8 and 9 (step 0.4 chooses the resolution); report the share of Census blocks that fall wholly inside one cell.
3. The suppression rule as a pure, tested function (fallback share ≥ 25%, band depends on allocation, denominator below floor 50 units / 10 premises / 50 households, sources disagree by > 30%). Confirm or adjust the floors with numbers.
4. Gates X1 (proportionality: whole 95% CI of the coefficient within 0.7-1.3, negative binomial of 36-month counts on log denominator plus land-use peer group), X2 (≥ 5% deviance gain over area-only in BOTH seasonally matched, time-aware folds, PRD §4a), X3 (coverage ≥ 98%, no community area < 90%) and X4 (Census vs Assessor housing units cell correlation ≥ 0.9). Validation data only; the 2025+ sealed data is never touched.
5. Where no candidate passes for a category, record that as the result; the fallback is Jack's call at launch (PRD C3), not yours.

**Data:** crime counts come from the live Socrata dataset through the step-0.2 classifier, as aggregates; the archive (step 0.1) may not exist yet. Raw rows stay out of git. If a source needs a download or key you don't have, say what and why in the report instead of working around it.

**Acceptance:** X1-X4 and the suppression rule decided with numbers per category and candidate; allocation code and tests merged; the exposure tables reproducible from a script (outputs gitignored, numbers in the decision Item); a decision Item; the 0.5 prompt written **only if step 0.4 has already finished** (check the runbook table on `main`), otherwise note in the report that 0.4's close-out writes it.

**Rules and close-out:** follow the runbook's working rules (branch from current `main` in your own worktree; $0 model spend; no secrets or raw crime data in git; hermetic tests; server and host commands through Jack; never touch production; the PRD C5 gate thresholds are frozen) and its step close-out checklist. Jack does not want to approve each decision: decide within the PRD, record decisions in `decisions/2026-12_crime-patterns.md`, and ask only what only he can answer. One PR, merge when green and done. End with the report for the coordinator, then stop.
