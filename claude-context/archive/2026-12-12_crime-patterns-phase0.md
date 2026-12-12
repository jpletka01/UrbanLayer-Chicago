# Area crime patterns, Phase 0

**Completed**: 2026-12-12
**Status**: Closed, no-go. Nothing user-facing shipped; analysis code and docs merged (#313-#317).

Phase 0 tested four readings from the City's `ijzp-q8t2` data (typical pattern, recent activity, an "unusual increase" label, a 28-day outlook) against gates fixed in advance, and all four failed ([Report 1](../plans/2026-12-12_crime-patterns-report-1.md)). Lesson: freeze the gates and seal the test period before modelling, so a no-go is a result rather than an argument. Decisions, including what would reopen it: [`decisions/2026-12_crime-patterns.md`](../decisions/2026-12_crime-patterns.md) (Items 180-188). Code kept: `backend/crime_patterns/`, `eval/crime_*`. The PRD and runbook stay in `plans/` and `guides/` as the record. No About page entry: nothing shipped.
