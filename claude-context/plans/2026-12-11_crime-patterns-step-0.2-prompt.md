# Next session: crime patterns step 0.2: category tables (prompt)

Start this in a fresh session. Read `claude-context/guides/crime-patterns-runbook.md` first, then the PRD it names (`plans/2026-12-11_crime-patterns-prd.md`), especially §2, §4 and C5.

**Approval check:** Phase 0 is approved only when every box in PRD C6 is ticked. If any are open, plan but don't build, and say so in your report.

**Goal:** fix the five crime categories as versioned, tested definitions, and decide gates Q2 and Q3 (PRD C5).

**Scope (PRD C5.4):**
1. **IUCR / description / location mapping** for categories 1–5 exactly as PRD §4 defines them, plus the exclusions. Pull the full IUCR list (`c7ck-438e`) and every `location_description` value seen since 2019. Every value gets a rule; "OTHER (SPECIFY)" and similar get an explicit one.
2. **Residential/commercial location rule, hand-checked.** Draw a reproducible random sample of 200 burglary incidents (seeded), ask Jack to label it in a simple sheet (he labels, you don't), and compute agreement. **Q2 passes at ≥ 90%.**
3. **Aug 2024 continuity test (Q3):** a level-shift test at Aug 2024 for categories 1, 2, 3 and 5 overall, and for garage locations in category 1. If a category shifts, apply the PRD's rule (drop garage locations, or post-Aug-2024 history only) and record it.
4. **Deliverable:** a versioned mapping module with golden tests over a fixed sample (hermetic: fixtures, no network in tests). The analysis scripts can query Socrata live, but raw data stays out of git.

**Acceptance:** Q2 and Q3 decided with numbers; the mapping merged with tests; a decision Item recorded; the prompts for steps 0.3 (exposure) and 0.4 (boundaries + sufficiency) written, since both are unlocked by this step.

**Rules and close-out:** follow the runbook's working rules and its step close-out checklist. End with the report for the coordinator, then stop.
