# Next session: crime patterns Phase 0 — plan the archiver first (prompt)

Paste this into a fresh session and start it in **plan mode**.

---

You're planning **Phase 0 of the area crime patterns feature** for UrbanLayer. The specification is final: `claude-context/plans/2026-12-11_crime-patterns-prd.md` (PRD v2.2). Read `claude-context/guides/crime-patterns-runbook.md` (this is step 0.1 there) and then the PRD, especially §3, §3a, §4–§4b, §6–§6c and Part C (C3–C7). Don't re-research or re-open its decisions; the PRD records what was decided and why. The superseded v1 brief beside it is history only.

**Before writing any code, check the approval state.** Phase 0 is approved only when every box in PRD C6 is ticked. As of 2026-12-11 three are ticked (thresholds, archive host, backup provider). Jack still needs to:
- approve the PRD as written;
- confirm the C3 decisions;
- name counsel and send L1–L5;
- send the Appendix A questions;
- accept the timeline;
- acknowledge that launches are separate approvals.

If any are still open, ask Jack in one message. Plan mode itself is fine either way; **no code until C6 is complete.**

**Scope of this session: work item C5.2, the archiver** (§3a), plus the deletion runbook (C5.1). The rest of Phase 0 (category tables, exposure, boundaries, the analyses, Report 1) gets its own later sessions, one per milestone.

The plan should cover:
1. **Where the code lives and how it runs.** It goes in this repo (public data; no secrets in git). It runs on the dedicated Hetzner Cloud host in its own project, separate from production (C3 decision 12), as a scheduled job. Daily pull of the trailing 120 days, weekly pull of the trailing 4 years, metadata with every pull.
2. **Pull mechanics** exactly as §3a specifies:
   - every source column, `$order=:id`, pages of 50,000;
   - `count(*)` before and after paging;
   - discard and retry if the counts or `X-SODA2-Truth-Last-Modified` change mid-pull;
   - use the Socrata app token from the host's environment.
3. **Storage layout, manifest, ledger.** Raw gzipped CSV per page, never modified. The manifest carries every field §3a lists, and the hash-chained ledger gets a monthly re-hash and verify job.
4. **Record-event log.** Content hash vs. full hash (excluding `updated_on` and computed-region columns); classify new, unchanged, touched, changed, missing, moved, disappeared and reappeared, with a direct `id in (…)` follow-up for missing records.
5. **`as_of(T)`**, deterministic and documented.
6. **Off-site backup:**
   - Backblaze B2 via restic, with client-side encryption and **Jack holding the key** (C3 decision 13);
   - bucket versioning on, **object lock off** until counsel answers L5;
   - access key limited to one bucket.
7. **Deletion runbook:** restic snapshots forgotten and pruned → every object and version deleted → host volume wiped → key destroyed → deletion logged outside the archive. Dry-run it once on a dummy archive.
8. **Monitoring:** Data health alarms (§9 table) for missed pulls, count mismatches, source schema changes, new IUCR codes, lag over 12 days.
9. **Tests:** hermetic, with mocked Socrata responses (the conftest network guard stays), including a fixture that reproduces a bulk `updated_on` rewrite and a deleted record.
10. **What Jack does by hand**, as exact steps: Hetzner project and server, B2 account, bucket and scoped key, generating and storing the restic key, any `sudo` on the host. The archive's first successful pull on the host is **day S**; record that date in a decision Item.

**Rules:**
- No Anthropic API or model spend.
- Server commands go through Jack (hand him exact commands).
- Secrets never in the public repo.
- Every engineering decision gets an Item in `claude-context/decisions/` in the same PR.
- `main` is protected: branch → PR → `test` + `lint` → merge when green and done.
- Don't touch production (`docker-compose.prod.yml`, the prod host).
- Facts verified on 2026-12-11 (dataset lag ~8 days, Aug 2024 vehicle re-codes, bulk `updated_on` rewrites, 61 bytes/row gzipped) are in the PRD; don't re-measure them unless the plan depends on a change.
- Close out with the runbook's step close-out checklist (decision Item, status row, report for the coordinator), then stop.
