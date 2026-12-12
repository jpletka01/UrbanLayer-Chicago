# Crime patterns step 0.7: fairness audit F1-F4, Report 1, decision Item (prompt)

Read `claude-context/guides/crime-patterns-runbook.md` first, then `plans/2026-12-11_crime-patterns-prd.md` §6a, §6b, §6c, C4, C5 and C7, and `decisions/2026-12_crime-patterns.md` (Items 180-186; Item 185, Q2, is on `main`). Build on the branch that holds step 0.6.

**Goal:** run F1-F4 on whatever reading passed, then write **Report 1** (`plans/2026-12-12_crime-patterns-report-1.md`) in plain language for Jack: go or no-go with gate numbers for the typical reading, recent activity, the "unusual increase" label and the outlook; what, if anything, could launch and where; what would reopen each no-go; a recommendation on steps 0.1 and 0.8-0.11.

**What the earlier steps leave you:** typical fails (B2 on any grid; D1 and D2 at every unit, community areas included), so recent activity is blocked; "unusual" fails A2; the outlook fails O1 and O2 (Item 186). S1, S2 and A1 pass, but the persistence line only ships beside a typical reading. **If no reading passed, don't run the audit on a failed one:** say why it doesn't apply and what it would need. The missing-data dimensions that depend on no reading (F3) may be measured.

**Decided by the main session** (Jack's standing "Carry on... I don't want to be stopped", 2026-12-12): D1 keeps its fixed definition; B2 stays as written and community-area readings are judged on their own gates; categories 2, 3, 5 don't ship as typical readings; the A3 shadow run is deferred and Report 1 says whether it's worth running.

**Open for Jack:** only host setup, money, legal and any launch.

**Rules and close-out:** the runbook's working rules and checklist; $0 model spend; no secrets or raw crime data in git; one PR stacked on step 0.5's (`feat/crime-descriptive`), merge when green and its base has landed. Then stop.
