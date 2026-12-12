# Area crime patterns: PRD v2.2 (2026-12-11)

Supersedes `2026-12-11_crime-forecast-map-brief.md` (v1). Status: **Phase 0 closed: no-go (Report 1)**, 2026-12-12 (decision Item 188); Phase 0 code is kept, nothing launched. Owner: Jack.

**How to read this document.** Every claim carries one of three tags:

- **[Confirmed]**: checked during this review, with the source or the query that showed it.
- **[Assumption]**: believed but not yet checked; Phase 0 or a named person must confirm it.
- **[Rec]**: my recommendation; Jack decides.

**v2.1 amendments (2026-12-11, Jack's review).** These are targeted changes; the product vision and the feature set are unchanged.

| # | Amendment | Where |
|---|---|---|
| 1 | The typical reading is validated as a *description* of the past, persistence as a *description of stability*, and only the outlook as a *forecast*. Each has its own gates | §6 (what each reading claims), C5 |
| 2 | Persistence uses complete years only; every outcome window in the sealed test must have matured | §1, §6 periods, C5 |
| 3 | The shadow-run timeline is recomputed with the horizon, lag, maturity and 90-day revision re-pull; generation and final-evaluation dates are separated | §3 tier 3 |
| 4 | Exposure: exact denominator, source, resolution, update schedule and limitations per category; every proxy is tested, none assumed | §4a |
| 5 | Boundary sensitivity measured; incidents are assigned to cells by block label | §4b |
| 6 | Anomaly detection and "will it persist?" are validated separately | §6c, C5 |
| 7 | Fairness audit covers calibration and missing data by community area, income and aggregate demographic group | §6b |
| 8 | Fully reproducible archive spec; storage recalculated from a measured sample | §3a |

**v2.2 corrections (2026-12-11, final review before Phase 0 approval).** These are targeted changes; no new features, and the conditional launch requirements are unchanged.

| # | Correction | Where |
|---|---|---|
| 1 | No permanent object lock until counsel confirms retention. Interim storage is encrypted, versioned and deletable, with a deletion runbook | §3a |
| 2 | 26 forecast origins is the minimum for an outlook launch, with 13 as an interim milestone. Confidence intervals account for overlapping windows and spatial dependence; effective sample sizes are reported | §3, §6 |
| 3 | The "unusual increase" label requires A3 (revision stability) *before* it appears. Typical pattern and descriptive recent activity can launch first | §6c, §7, B5, C5 |
| 4 | Exposure is allocated to cells using residential parcel, building and land-use weights where appropriate, with a documented fallback and suppression rule | §4a |
| 5 | X1: the *whole* 95% CI must lie within 0.7–1.3 | §4a |
| 6 | Odd/even-month splits replaced by seasonally matched, time-aware validation (X2, D1, D3) | §4a, §6a, C5 |
| 7 | B5 R4 now references O1–O4 | B5 |

Jack's approval decisions are recorded in C3; the draft City/CPD questions are in Appendix A; the approval checklist and task split are in C6–C7.

---

## 0. What changed from v1, and why

| v1 said | v2 says | Main reason |
|---|---|---|
| Forecast the next 7 days | Three readings with different time windows: **typical pattern** (3 years), **recent change** (90 days), and an **outlook** (4 weeks) that ships only if it earns its place | A buyer decides for years, and at block level a week holds almost no data (§1, §4) |
| ~500 ft hexagons | The resolution is chosen per reading by a measured data-sufficiency rule. The likely result: about half-mile cells or census tracts for the typical pattern, community areas for recent change | Locations are only accurate to a block (~660 ft) and incidents are sparse (§2, §6) |
| Hawkes/ETAS model | A count-regression model with exposure, season and recent-activity terms. Hawkes is a challenger, not the default | It is easier to calibrate, handles the publishing delay naturally, and its precision isn't lost to block-level location shifts (§5) |
| "Burglary, car theft, theft, robbery" | Five defined categories built from IUCR codes and location type, each with its own exposure denominator. General theft is dropped | Residential and commercial burglary differ, and car break-ins were re-coded in Aug 2024 (§4) |
| "Backtest on 2023–2025" | Retrospective test labeled as optimistic, a perturbation test, and a **prospective shadow run on our own frozen snapshots** | The past can't be reconstructed exactly: the City overwrites records without keeping versions (§3) |
| Fair housing as a footnote | HUD's April 2026 letter read; the safeguards are product rules; counsel review is a launch blocker | §8 |
| — | The City's Data Terms of Use require a disclaimer that UrbanLayer does not show today | §2 |

The vision is unchanged: help someone judge an area's crime pattern while evaluating a property, and separate **steady risk** from a **recent flare-up**. That split is still the core idea; v2 makes each half something we can defend.

---

## Part A: The nine questions

### 1. Is the prediction horizon right?

**Short answer: no. Seven days is the wrong main horizon for this audience.** A developer or buyer holds a property for 5–30 years. Next week's burglary outlook doesn't change a purchase decision. Whether this block's residential burglary rate has been persistently high for years, and whether something unusual is happening now, does.

**The data says the same** [Confirmed, query 2026-12-11 on `ijzp-q8t2`]. In 2025 there were 4,237 residential burglaries (as defined in §4) citywide. Chicago is about 589 km², which holds about 5,600 cells of ~0.1 km² (H3 resolution 9, roughly the v1 "500 ft hexagon"). That averages **about 0.015 residential burglaries per cell per week**. Almost every cell sees zero in any given week, so a weekly forecast at that size is mostly noise dressed up as precision.

**Recommendation [Rec]: three readings, each with its own window and resolution.**

| Reading | Question it answers | Window | Likely resolution (Phase 0 decides) | Refresh |
|---|---|---|---|---|
| **Typical pattern** | "Is this area's rate of residential burglary (etc.) usually high or low for places like it?" | The 36 most recent *matured* months (ending ≥ 45 days before computation, §6), seasonally adjusted, per unit of exposure | H3 res 8 (~0.74 km², about half a mile across) or census tract | Monthly |
| **Recent change** | "Is something unusual happening now?" | Last 90 days vs. what the typical pattern predicts for those 90 days | Community area (77) or H3 res 7 (~5 km²) | Weekly |
| **Outlook** (conditional) | "Is the next month likely to run above or below this area's own normal?" | Next 28 days | Whatever resolution passes §6 | Weekly |

**Should we forecast longer (1–5 years)?** No, not as a forecast. The citywide series shows structural breaks that no crime model predicts [Confirmed]:
- Motor vehicle theft went from 10,605 (2021) to 29,258 (2023), the Kia/Hyundai wave, then back down to 17,266 (2025).
- Robbery fell from 11,059 (2023) to 5,816 (2025).

A three-year "forecast" would be speculation. The honest long-horizon answer is **persistence**: measure how stable an area's *relative* standing has been over past **complete** years. For example: "areas in the top fifth for this crime in 2022–23 were still in the top fifth in 2024–25 N% of the time". Show that number. Persistence is a description of the past, not a forecast, and it is validated as one (§6). It answers "will this last while I own it?" with evidence instead of a model. Crime-concentration research supports this: concentration is stable over time, though the specific hot street segments do move, and less so for rarer crimes like auto theft and robbery [Confirmed, Levin, Rosenfeld & Deckard 2017, as summarized]. That is why persistence must be measured here rather than assumed.

### 2. Problems with the data source

**Facts about `ijzp-q8t2`** [Confirmed, from the dataset's own metadata, read 2026-12-11]:
- **Reported incidents only**, from CPD's CLEAR system, "minus the most recent seven days". Homicides are one row per victim; everything else is one row per incident.
- **Preliminary classifications:** "may be changed at a later date based upon additional investigation".
- **Block-level location:** coordinates are "shifted from the actual location for partial redaction but falls on the same block". A Chicago block is about 660 ft (800 address numbers per mile), so **anything finer than a block is false precision**. That alone rules out sub-block cells.
- **The disclaimer says the information "should not be used for comparison purposes over time"**, and CPD "will not be responsible … for the use of, or the results obtained from the use of this information".
- **"Attempts to derive specific addresses are strictly prohibited."** Map visualizations "should be considered approximate".
- **Unauthorized use of the words "Chicago Police Department"** or its logo is unlawful. Attribution can't imply endorsement.
- License field: "See Terms of Use". Updated daily.

**What we measured ourselves** [Confirmed, queries 2026-12-11]:
- **Publishing lag is about 8 days, not 7.** On Dec 10 the newest full day was Dec 2, with Dec 3 partial (12 rows).
- **A classification break in August 2024.** IUCR 0710 "theft from motor vehicle" and 0760 "burglary from motor vehicle" barely existed before (single digits per month), then started in volume in Aug 2024: 288 + 92 that month, ~9,459 combined in 2025. So "burglary" totals before and after Aug 2024 are not comparable: 2025's 9,744 burglaries include 3,529 from vehicles, and excluding those, burglary *fell* from 7,661 to 6,215. **This is the CPD disclaimer in action.**
- **`updated_on` is overwritten by bulk refreshes.** Of 2024's incidents, 134,476 carry `updated_on` = 2025-05-17, 89,302 carry 2024-12-21 and 32,008 carry 2025-11-02. Individual corrections trickle in for years: January 2024 incidents still received edits in late 2026. We can't tell from the portal which records changed, how, or when.
- **2,817 of 238,317 incidents in 2025 (1.2%) have no coordinates.** These can't be mapped; the rate of missing coordinates may differ by type and area (**[Assumption]**, to measure in the fairness audit, §6b).
- **Shifted points for one block spread out.** Across 2025's burglaries, vehicle thefts and robberies with coordinates (32,562 incidents), the farthest-apart points published for the same block label are a median 95 ft apart; p90 359 ft, p99 627 ft (§4b).

**What this means for using the comparison-over-time disclaimer.** The disclaimer is aimed at exactly what a model does: compare periods. My reading [Rec, needs counsel] is that it is a *reliability warning* ("we don't guarantee consistency"), not a *license restriction* ("you may not"). The Terms of Use don't list it as a condition of use. Either way, we must handle it in the product:
1. Define categories so they're consistent across code changes, or restrict history to after the break (§4).
2. Never present year-over-year change without checking for code changes in the window.
3. Say on the page that classifications are preliminary.

(The existing Profile tile already shows a year-over-year badge for violent crime. That deserves the same check.)

**City of Chicago Data Terms of Use** [Confirmed, chicago.gov/city/en/narr/foia/data_disclaimer.html, read 2026-12-11]:
- **Derivative and commercial applications are not forbidden.** Any "software application, or other secondary or derivative application" must show a fixed disclaimer ("This site provides applications using data that has been modified for use from its original source, www.cityofchicago.org …"). It must also comply with any additional terms from the department that supplied the data, here CPD's disclaimer above.
- **UrbanLayer does not show that disclaimer today** [Confirmed: no match for its text in `frontend/src`, `frontend/public` or `backend`]. That gap exists independently of this feature and applies to every City dataset we use.
- **The City "may require a user … to terminate any and all display, distribution or other use"** for any reason. So every derived dataset must be deletable and rebuildable, and the product must degrade gracefully if crime data is withdrawn.
- **A broad indemnity:** every user must indemnify *and defend* the City against claims arising from secondary or derivative use, "even if the allegations are … groundless". For a product that publishes crime *predictions*, this is a real commercial exposure **[needs counsel]**.
- **Storing snapshots and creating derived datasets:** nothing in the Terms forbids it. They contemplate derivative use and set conditions on it, and UrbanLayer already caches and derives from City data throughout [Confirmed]. Whether *publishing a forecast* is covered the same way as *displaying the data* is the open question for counsel.

**Must be confirmed by the City, CPD or counsel** (see blockers, Part C §4):
1. Is a commercial, subscription-adjacent site showing derived crime forecasts acceptable under the Terms (counsel), and what does the indemnity mean for us (counsel)?
2. Is "should not be used for comparison purposes over time" a restriction or a warning (counsel, optionally CPD Data Fulfillment and Analysis at the address the metadata gives)?
3. Does CPD document IUCR code changes (like Aug 2024) anywhere, and does it hold point-in-time extracts we could request (CPD DFA, or a FOIA request)?
4. The attribution wording: "Source: City of Chicago Data Portal (Chicago Police Department data)". Is that factual attribution rather than an implied endorsement (counsel)?

### 3. Can we run a reliable historical backtest?

**Not an exact one.** To know what our model *would have said* on 15 January 2024, we need the dataset as it stood that day. The portal can't give us that [Confirmed in part]:
- Records are edited in place; prior values aren't exposed.
- `updated_on` is overwritten by bulk refreshes, so it can't even tell us *which* records changed.
- Deleted records (for example, reports later found unfounded) simply vanish.
- Late-reported incidents carry their *occurrence* date, with no field for when they first appeared.
- Socrata doesn't keep queryable historical versions of this dataset **[Assumption, to confirm with the portal team]**.

**So today's data is cleaner than the data the model would have seen**: re-classified, de-duplicated, with late reports filled in. A backtest on today's data **overstates** live accuracy. The size of that overstatement is unknown until we measure revisions ourselves.

**Recommended validation in three tiers [Rec]:**

1. **Retrospective "pseudo-real-time" backtest (an optimistic upper bound).** Rolling forecasts over history with a data cutoff of *forecast date minus 8 days* (the measured lag). Category definitions, exposure data and model choices are frozen before the test period is touched. Results are labeled "optimistic" everywhere they appear.
2. **Perturbation test (how fragile are the gains?).** Re-run tier 1 after degrading the most recent 30 days of input the way live data is degraded: drop 10% of records (late reports), re-label 5% to a neighboring category (re-classification), and remove the most recent 2 days (lag variation). If the model's advantage over baselines disappears under this mild noise, it won't survive live data.
3. **Prospective shadow run (the real test).** Archive the source data as specified in §3a. Every week, generate and freeze forecasts from the snapshot *as it was*, then score each one twice (definitions below). Each day without a snapshot is history we can never get back, so the archiver is the first thing to build once this PRD is approved.

   **Timeline.** S = first archived snapshot. Forecast origins: S, S+7, …, one per week.
   - Origin *k* forecasts the window (origin, origin + 28 days]; call its end E.
   - The City publishes that window's last day around **E + 8**.
   - **Primary score** at **E + 45**: the 8-day lag plus a 37-day maturity buffer for late reports and re-codes. That buffer is an assumption to replace with the revision distribution the archive measures.
   - **Revision score** at **E + 98**: 90 days after the window's data first became available, scored on a fresh pull. The gap between the two scores measures revision noise.

   | Run | Forecast generation (origins) | Last window ends | Last primary score | **Final evaluation (last revision score)** | Calendar length | Effective independent periods* |
   |---|---|---|---|---|---|---|
   | **Interim milestone:** 13 origins | S → S + 84 d | S + 112 d | S + 157 d | **S + 210 d** | ~7 months | ≈ 4 |
   | **Minimum for an outlook launch:** 26 origins | S → S + 175 d | S + 203 d | S + 248 d | **S + 301 d** | ~10 months | ≈ 7 |

   \*Weekly origins with 28-day windows overlap: each outcome day is covered by up to four consecutive forecasts. The nominal count of independent periods is the number of non-overlapping 28-day windows in the outcome span: (112 ÷ 28) = 4 and ⌊203 ÷ 28⌋ = 7. The reported figure is the *measured* effective number (§6, "How we decide an improvement is real"), which may be lower.

   Example with S = 2027-01-04:
   - **13 origins (interim):** generation through 2027-03-29; last primary score 2027-06-10; **interim evaluation 2027-08-02**.
   - **26 origins (launch minimum):** generation through 2027-06-28; last primary score 2027-09-09; **final evaluation 2027-11-01**.

   The 13-origin result is an interim milestone only. It can stop the outlook early (if the gain is ≤ 0) but can't approve it. Gate O3 (C5) is decided only at the 26-origin final evaluation. With about 7 effective periods, the prospective confidence interval will be wide. That is intended: the outlook launches only if its gain is still clearly above zero under that honest uncertainty.

**Preventing leakage** (applies to all three tiers):
- **Data:** only incidents with occurrence date ≤ cutoff, and the cutoff is ≥ 8 days before the forecast origin.
- **Exposure data:** use the vintage available at the forecast date. ACS 5-year releases appear about a year after their end year; the Census 2020 counts are fine for 2021 onward.
- **Model choices:** hyperparameters, category definitions, resolution and thresholds are set using the validation period only. The test period is scored **once**, after everything is frozen, and that run is recorded in a decision Item.
- **Code changes:** for vehicle categories, train only on data after Aug 2024, or use a harmonized definition (§4) whose consistency across the break is shown, not assumed.
- **No future-derived features:** for example, "this cell later became a hotspot" can't feed a background rate used at an earlier origin. The background is recomputed at each origin.

**If even the prospective run is impossible** (say the City withdraws the data), fall back to tiers 1 and 2 only, and ship only the descriptive readings (typical pattern, recent change). Those make no forward claim.

### 3a. Archive specification (reproducible, tamper-evident, deletable)

**Pulls.**

| Pull | Coverage (by occurrence `date`) | Frequency | Rows per pull |
|---|---|---|---|
| Daily | Trailing 120 days | Every day, once the City's daily refresh is done. On 2026-12-11 `X-SODA2-Truth-Last-Modified` read 11:46 GMT; pull at ~15:00 UTC, and re-pull if that header shows the refresh hasn't happened yet | ~78k (measured ~650 incidents/day) |
| Weekly | Jan 1 four years back → today | Weekly | ~950k **[Assumption: ~238k/yr]** |
| Metadata | `api/views/ijzp-q8t2.json` (description, disclaimer, columns, `rowsUpdatedAt`) | With every pull | 1 |

**Query rules.**
- SoQL selects every source column named in the response's `X-SODA2-Fields`, with `$order=:id`, pages of `$limit=50000` / `$offset`.
- Run a `count(*)` with the same `$where` before and after paging.
- If the two counts differ, the page totals don't match, or `X-SODA2-Truth-Last-Modified` changes mid-pull, the pull is discarded and retried, and the failure is logged.

**Stored per pull** (path `crime-archive/ijzp-q8t2/{daily|weekly}/{YYYY}/{MM}/{DD}/{pull_id}/`):
- **Raw bytes as received:** one gzipped CSV per page. Never modified.
- `metadata.json`: the dataset metadata at pull time.
- `manifest.json` with:
  - identity: `pull_id` (UTC timestamp + random suffix), pull type, dataset ID;
  - the exact request URL and SoQL per page, and start and finish times in UTC;
  - per-page HTTP status and response headers (`ETag`, `Last-Modified`, `X-SODA2-Truth-Last-Modified`, `X-SODA2-Fields`, `X-SODA2-Types`, `X-SODA2-Data-Out-Of-Date`; all confirmed present on 2026-12-11);
  - row counts per page and in total, and both `count(*)` checks;
  - a **source schema hash** (SHA-256 of fields + types), **our normalized `schema_version`** (semver) and the archiver's git SHA;
  - a **SHA-256 for every raw file** and for the canonical normalized table, and the previous `pull_id`.
- **The ledger:** each manifest's own hash is appended to an append-only ledger in which every entry includes the previous entry's hash. A rewritten or deleted snapshot is therefore detectable.

**Immutable in content, deletable as a whole.** The City's Terms let it "require a user … to terminate any and all display, distribution or other use" of its data. Storage that can't be deleted (permanent object lock, compliance-mode retention) could make that demand impossible to meet. So:
- **No permanent object lock, retention lock or legal hold may be enabled until counsel answers L5** (retention requirements, and whether a termination demand covers the archive).
- **Content never changes.** Files are set read-only once checksummed, and a correction is always a new pull, never an edit. The hash-chained ledger makes any rewrite or silent removal detectable. That is the reproducibility guarantee, and it doesn't depend on storage locking.
- **Interim storage (until L5 is answered):**
  - **Primary:** the dedicated always-on archive host (decided, C3), on an encrypted volume.
  - **Off-site backup:** files encrypted client-side *before* upload with a key we hold (the provider never sees plaintext). The storage uses bucket versioning (protects against accidental overwrite or deletion), with versioning **not** locked and every version deletable by us.
  - **Keys:** the encryption key and a sealed backup of it are held apart from the storage credentials.
  - **Retention:** no automatic expiry, but no lock either.
- **Deletion runbook (written in Phase 0, tested once on a dummy archive):** on a City termination demand or counsel's instruction:
  1. stop the archiver;
  2. delete all objects *and all versions* on the host and off-site;
  3. destroy the encryption key, so any copy missed is unreadable;
  4. record the deletion (date, scope, reason, who) in a separate deletion log kept outside the archive;
  5. confirm completion to Jack.

  Target: done within 5 working days of the instruction **[Rec; counsel may set a different period]**.
- **After counsel answers L5:** retention period, any lock mode and the deletion obligation are fixed from that answer and recorded in a decision Item before any lock is turned on.
- A monthly job re-hashes every file and verifies the ledger.

**Schema versions.**
- A change in `X-SODA2-Fields` or `-Types` raises a Data health alarm and starts a new source schema version.
- The normalizer is versioned separately, and old raw pulls can always be re-normalized.

**Change detection (the record-event log).**
- For every record, compute a **content hash**: canonical form of all source fields *except* `updated_on` and the portal's computed-region columns. Compute a **full hash** including `updated_on`.
- Each pull is compared with the previous pull covering the same dates. Every `id` is classified:
  - **new** (first seen; this gives the reporting-lag distribution);
  - **unchanged**;
  - **touched** (only `updated_on` moved, as in bulk refreshes);
  - **changed** (content hash differs; the changed fields are recorded: IUCR/type, location description, `date`, coordinates, block, arrest …);
  - **missing** (its previous `date` falls inside this pull's window but the `id` is absent).
- Missing IDs are queried directly (`id in (…)`). Returned with a new date outside the window → **moved out of window**; not returned → **disappeared**; seen again later → **reappeared**.
- Events are stored with pull ID, old and new hashes and changed fields. This log is the input for the revision buffer in §3, the boundary-stability check in §4b, the missing-data audit in §6b, and the A3 gate.

**Reproducing any past state.** `as_of(T)` = the most recent weekly pull finished at or before T, overlaid with the most recent daily pull finished at or before T for its 120-day window, merged by `id`. It is deterministic and documented. Every forecast artifact records the `pull_id`s it was built from.

**Storage, recalculated from a measured sample.** October 2026 (19,609 rows, all columns) is 289 bytes/row as raw CSV and **61 bytes/row gzipped** [Confirmed].

| Component | Per pull | Per year |
|---|---|---|
| Daily, 120 days (~78k rows) | ~4.8 MB | ~1.75 GB |
| Weekly, 4 years (~950k rows) | ~58 MB | ~3.0 GB |
| Metadata, manifests, ledger, event log | — | < 0.2 GB **[Assumption]** |
| **Total, one copy** | | **≈ 5 GB/year** (≈ 10 GB per off-site replica over two years; versioning adds little because files are never overwritten) |

v2's "low GBs over years" was too low. Weekly full pulls are decided (C3); a monthly full pull would have saved ~2.3 GB/year but detected deletions of older records up to a month late. Normalized Parquet would add roughly 20–30% **[Assumption]**. `pyarrow` is not in the project's environment today [Confirmed], so gzipped CSV is the archive format and Parquet is derived.

### 4. Are we modelling the right crime types?

**Definitions [Rec; 2025 counts Confirmed]:**

| # | Category | Rule (IUCR / description / location) | 2025 count | Exposure candidates (none adopted until it passes §4a) | Readings |
|---|---|---|---|---|---|
| 1 | **Residential burglary** | BURGLARY, *excluding* "from motor vehicle" (0760), at residential locations (RESIDENCE*, APARTMENT, CHA APARTMENT, HOUSE, PORCH, YARD, GARAGE, coach/rooming house …). Includes forcible and unlawful entry, attempts and home invasion | 4,237 | Housing units (Census 2020 block counts; Assessor units from the Discovery index as a cross-check) | All three |
| 2 | **Commercial burglary** | Same codes, at non-residential locations (restaurant, retail, office, non-residential parking …) | 1,986 | Business establishments (active business licenses) or commercial building area | Typical and recent change only (too sparse to forecast) |
| 3 | **Vehicle stolen** | MOTOR VEHICLE THEFT: automobile, truck, cycle. Attempts counted as a separate sub-series, not mixed in | ~15,400 completed + ~2,100 attempts (from the description split) | Households' vehicles available (ACS tract) **[Assumption: weak proxy]**; alternatively, a rate per km² with that caveat | All three if the forecast test passes |
| 4 | **Break-ins to vehicles** | THEFT "from motor vehicle" (0710) + BURGLARY "from motor vehicle" (0760) | ~9,459 | Same as 3 | Typical and recent change, **using data after Aug 2024 only** until a harmonized definition is proven |
| 5 | **Robbery of a person** | ROBBERY, excluding vehicular hijacking (shown separately or dropped) | ~5,300 | Residents plus a commercial-activity term **[Assumption]**. Street robbery follows foot traffic, not population | Typical and recent change only |

**Excluded [Rec]:**
- **General theft and retail theft.** Retail theft reflects stores' reporting practices more than area risk.
- **Enforcement-driven types:** narcotics, weapons, prostitution, gambling, liquor, public peace. These record where police look, not where crime happens.
- **Homicide and shootings** as forecast categories: too rare at area-month level. The existing violent-crime tile can stay, with the same peer and context rules.

**Residential vs. commercial environments.** Raw counts would compare a 30-unit block of three-flats to a commercial strip. Instead:
- **Rate per exposure.** For example, residential burglaries per 1,000 housing units, with empirical-Bayes shrinkage toward the peer-group mean so that small denominators don't produce extreme rates.
- **Peer comparison.** Compare each area with areas like it: grouped by land-use mix (from the Assessor classes we already hold, M5 land in use) and housing density. Use citywide comparison only as a secondary view. "Higher than most mostly-residential areas with similar density" is a fairer statement than "top 10% of Chicago".
- **Mask cells with too little exposure.** Parks, water, rail yards and industrial land with near-zero housing units are shown as *not applicable* for residential burglary, never as "low".

**[Assumption to test in Phase 0]:** the location-description field reliably separates residential from commercial locations. The 2025 split looks clean (STREET 2,249 burglaries are mostly the vehicle code), but "OTHER (SPECIFY)" and similar values need a rule.

**[Assumption to test in Phase 0]:** the Aug 2024 vehicle re-coding didn't pull incidents out of residential burglary. For example, a car burglarized inside a residential garage may once have been coded 0610 at RESIDENCE - GARAGE. Test for a level shift in category 1 at Aug 2024, overall and for garage locations. If there is one, category 1 either drops garage locations or uses post-Aug-2024 history only.

### 4a. Exposure methodology

Every denominator is a **candidate** until it passes the exposure gates below. "Per 1,000 homes" (or per anything) appears on the page only for a denominator that passed. Denominators are allocated to cells by the dasymetric rules below, not by plain area overlay. Backtests use the vintage that existed at each forecast origin (§3, leakage rules).

| Category | Candidate denominator | Source | Native resolution | Update schedule | Known limitations |
|---|---|---|---|---|---|
| 1. Residential burglary | **a.** Occupied housing units | 2020 Census P.L. 94-171, table H1 | Census block | Fixed (2020); next in 2030 | Six years old; misses new construction and demolitions |
| | **b.** Residential units | Assessor, via the Discovery index | Parcel | Monthly (index rebuild) | Unit counts imperfect for large and mixed buildings (lot-info provenance); counts vacant units |
| | *Plan:* use a; replace with b where a and b disagree by > 30% in a cell (new construction). Exposure test X4 checks that a and b agree | | | | |
| 2. Commercial burglary | **a.** Active business licenses, de-duplicated to distinct addresses | City "Business Licenses – Current Active" | Point (licensed address) | Daily at source; refreshed monthly | One business can hold several licenses; home-based licenses; some businesses are unlicensed or exempt; a license isn't a premises |
| | **b.** Commercial parcels and building area | Assessor classes (commercial and mixed-use) | Parcel | Annual reassessment cycle; monthly index | Building-area gaps on some lots; exempt properties |
| | **c.** Jobs by workplace | LEHD LODES, workplace area characteristics | Census block | Annual, ~2–3-year lag **[Assumption: latest vintage to check]** | Jobs ≠ premises; noise added for confidentiality; lag |
| 3. Vehicle stolen and 4. Break-ins to vehicles | **a.** Vehicles available to households | ACS 5-year, table B25046 | Census tract | Annual (December) | Residents' vehicles only; misses commuters', visitors' and commercial parking; tract-level; has a margin of error |
| | **b.** a + daytime commuter vehicles | LODES workplace jobs × drive-to-work share **[Assumption: suitable ACS workplace-geography table to confirm]** | Block / tract | Annual | Two modeled inputs multiplied; no visitor or nightlife parking |
| | **c.** Off-street parking supply | Assessor parking-lot and garage classes | Parcel | Monthly | Partial; no street parking |
| | **d.** Area only (per km²) | Cell geometry | Cell | Fixed | Not exposure at all; the null model the others must beat |
| | **e.** Registered vehicles by area (City vehicle sticker or state registrations) | **Availability unknown: ask the City** | ? | ? | — |
| 5. Robbery of a person | **a.** Residents + workers | 2020 Census P1 + LODES workplace jobs | Block | Fixed / annual | Foot traffic and visitors unmeasured |
| | **b.** a + transit entries | CTA 'L' station entries (public) | Station point | Monthly | Bus stops not covered by a current stop-level dataset **[Assumption]** |

**Allocating denominators to cells [Rec].** Plain area weighting assumes homes, jobs or cars are spread evenly over land, which puts housing units on rail yards and parks. Instead, the rule depends on the source's geography:

| Source geography | Examples | Allocation to cells |
|---|---|---|
| Point | Business licenses, CTA stations | Direct: the cell containing the point. No interpolation |
| Parcel | Assessor residential units, commercial parcels, parking classes | Parcel → cell by the parcel's position; a parcel crossing a cell edge is split by its area share |
| Census block | Housing units (H1), residents (P1), LODES jobs | A block wholly inside one cell goes to that cell. **[Assumption: most Chicago blocks are one city block and fall inside one cell; Phase 0 measures the share.]** A block split across cells is divided by the first available weight, in order: (1) Assessor residential units in the block's parcels (for housing and residents), or commercial and industrial building area (for jobs); (2) footprint area of buildings on residential (or commercial) parcels, from the LiDAR building footprints we already serve; (3) residential (or commercial) land-use area from the Assessor classes / M5 land in use; (4) **fallback:** plain area weighting, flagged |
| Census tract | ACS vehicles (B25046) | Tract → blocks in proportion to 2020 occupied housing units (vehicles assumed proportional to households within a tract: a stated limitation), then blocks → cells as above. If the chosen resolution is tracts, no allocation is needed |

Each cell records its `allocation_method` mix and `fallback_share` (the share of its denominator that came from step 4). Phase 0 reports, per denominator, the share allocated at each step, and which cells change band between dasymetric and plain area allocation.

**Rates are suppressed where the denominator can't be defended.** A cell shows "Can't estimate the number of homes (businesses, vehicles) here reliably", with no rate and no band, when:
- **≥ 25% of its denominator came from the area-weighting fallback;**
- its band differs between dasymetric and plain area allocation (the rate depends on an allocation choice we can't verify);
- the denominator is below a floor: residential < 50 occupied units, commercial < 10 distinct premises, vehicles < 50 households **[Rec; floors confirmed in Phase 0]**;
- or Census and Assessor counts disagree by > 30% and neither can be shown to be right (X4).

Suppressed cells count in the fairness audit's suppression dimension (§6b).

**Exposure gates (per category × candidate; computed on the validation period only):**
- **X1. Proportionality.** In a negative binomial model of 36-month counts on log(denominator) plus the land-use peer group, **the entire 95% CI of the coefficient lies within 0.7–1.3.** Otherwise, a "per unit" rate doesn't mean what it says. The candidate may still serve as a model covariate, but not as the rate shown on the page.
- **X2. It helps.** Out-of-sample deviance improves by ≥ 5% over the area-only model (d). **Seasonally matched, time-aware folds:** fit on 24 consecutive months, skip 28 days (so near-repeat carry-over can't leak across), then score the next 12 months. Twelve months is a full seasonal cycle, so fit and score periods contain every season. Folds, each scoring exactly 365 days:
- fit 2020-12-01 → 2022-11-30, score 2022-12-29 → 2023-12-28;
- fit 2021-12-01 → 2023-11-30, score 2023-12-29 → 2024-12-28.

Both stay within the validation data; the 2025+ sealed data is never used. The gain must hold in both folds.
- **X3. Coverage.** Non-missing for ≥ 98% of cells that have incidents, with no community area below 90% (also checked in §6b).
- **X4. Agreement.** Where two independent sources measure the same thing (housing units: Census vs. Assessor), the cell-level correlation is ≥ 0.9; disagreeing cells are listed.

**If no candidate passes for a category,** it can't be shown as a rate. Two options, for Jack to decide (C3):
- **(i)** Show it peer-compared by land-use group only ("compared with other commercial strips"), with no per-unit figure and a stated caveat.
- **(ii)** Don't ship that category.

Vehicle categories are the most likely to land here, because vehicle crime concentrates where *visitors'* cars are.

### 4b. Assigning incidents to cells (boundary sensitivity)

**Measured [Confirmed, 2025 burglary + vehicle theft + robbery, 32,562 incidents with coordinates; square cells of equal area stood in for H3, a stated approximation].** The City's shifted points for the same block label spread out, so a block near a cell edge can land in different cells for different incidents. Share of block labels (with ≥ 2 incidents) whose incidents fall in more than one cell:

| Cell size | Blocks split | Incidents on split blocks |
|---|---|---|
| ~H3 res 9 (~0.1 km²) | 13.7–14.6% | 17.0–17.8% |
| ~H3 res 8 (~0.74 km²) | 5.1–5.3% | 6.1–6.6% |
| ~H3 res 7 (~5 km²) | 1.9–2.0% | 2.2–2.3% |

Some splits are genuine (long blocks that really do cross an edge), but for those blocks the cell an incident lands in is chance. That is material at res 9 and minor at res 8.

**Unknown, measured by the archive:** whether the City re-draws the shifted point when it refreshes a record. That shows up as "coordinates changed" events with no other field changed. If it does, raw-point cell assignment can also change from one pull to the next.

**Handling [Rec]: assign by block label, not by the individual point.**
- Each block label's footprint is the set of all coordinates the City has ever published for that label in the archive and history.
- An incident on block *b* adds weight *w(b,c)* to cell *c*, equal to the share of *b*'s published points that fall in *c*.
- This uses only the City's own block label and its published shifted points. It never estimates where on the block an incident happened, never moves points onto parcels, and never derives an address.
- Blocks with fewer than 5 published points use the incident's own point.
- Incidents without coordinates are excluded from cell rates, counted at community-area level, and their share is reported (§6b).
- The map's recent-reports dots keep the City's coordinates as published.

**Gate B (boundary sensitivity, at the chosen resolution):** each reading is computed three ways:
1. raw points;
2. block-footprint weights;
3. block-footprint weights on an alternative grid: an equal-area square grid at four half-cell offsets, since an H3 grid can't be shifted.

- **B1:** ≥ 90% of cells keep the same band across methods 1 and 2.
- **B2:** ≥ 85% of cells keep the same band across the grid variants.

If B1 or B2 fails, move to the next coarser resolution. Bands of cells that flip in either test are shown as "about typical", never as high or low.

### 5. Is Hawkes/ETAS the best approach?

**Probably not as the production model.** The argument:

1. **The near-repeat signal is real but partly eaten by the lag.** Burglary research finds elevated risk within ~200–400 m for about 2 to 8 weeks after an incident. The effect is strongest in the first week, and it varies by city [Confirmed, Bowers/Johnson/Pease 2004; Johnson et al. 2007, as summarized]. With an ~8-day lag, we lose the strongest week but keep some of the tail. The leftover gain is an empirical question, not a given.
2. **The triggering kernel works at a scale our data blurs.** Hawkes's advantage comes from fine space-time structure (tens to hundreds of metres, days). Block-level shifts of up to ~660 ft blur exactly that.
3. **We have to aggregate to cells anyway** for display, peers and exposure. Count regression on cells handles exposure, season and peers directly. A continuous point process has to have them added on.
4. **Calibration and uncertainty are easier in count models** (Poisson/negative binomial intervals), and §7 depends on honest intervals.
5. **The evidence that self-excitation helps is mixed and mostly short-horizon.** The NIJ Real-Time Crime Forecasting Challenge winner (Flaxman et al.) used kernel/Gaussian-process methods *informed* by both kernel-density and self-exciting smoothing. They beat a KDE baseline, especially for sparse crimes over short horizons [Confirmed, as summarized]. Mohler's own 2014 Chicago paper frames the problem as short-term maps being noisy and long-term maps missing near-repeats, and combines the two [Confirmed, abstract]. Neither shows that a pure Hawkes model beats a well-built long-term-plus-recent blend at a 4-week horizon with an 8-day lag.

**What we keep from Hawkes:** the *decomposition*. The production model is a "self-exciting lite" regression:

```
expected count (cell, window) = exposure × exp( long-term level of the cell (shrunk toward peers)
                                              + seasonal term (month-of-year)
                                              + Σ γ_k · recent counts in the cell and its neighbors, by age band (e.g. 8–21 d, 22–56 d)
                                              + citywide trend term )
```

This is fit as a negative binomial GLM, or as gradient boosting with a Poisson loss if that clearly wins. The "recent counts" terms are a discrete version of the aftershock kernel, built only from data at least 8 days old. **Steady risk** = the long-term level and season; **flare-up** = the recent terms. So the background-vs-flare-up story survives intact, and each part is directly readable.

**Model ladder for Phase 0 [Rec].** We ship the simplest model that passes §6.

| ID | Model | Role |
|---|---|---|
| B0 | Exposure only (every unit equally likely) | Floor |
| B1 | Long-term average rate per cell (36 months) | Main baseline: "the typical pattern" on its own |
| B2 | Recent density (last 90 days, kernel-smoothed) | The "plain crime map" baseline |
| B3 | Seasonal naive (same weeks last year, smoothed) | Seasonal baseline |
| B4 | B1 + B2 fixed blend | Strong simple baseline |
| C1 | Negative binomial GLM above | **Expected production model** |
| C2 | Discrete-time Hawkes (EM-fit, cells × days) | Challenger: does real self-excitation add anything? |
| C3 | Gradient boosting, Poisson loss, same features + land use | Challenger: does flexibility add anything? |

Risk Terrain Modeling (place features like bars, transit and vacant lots as risk factors) can enter C1/C3 as covariates if Phase 0 shows they help. It isn't a separate track.

### 6. Backtesting and accuracy requirements

**Periods (per category; vehicle break-ins get their own schedule):**

| Period | Dates | Use |
|---|---|---|
| Warm-up | 2019-01 → 2021-12 | History for the first 36-month windows only; 2020 flagged as anomalous (COVID) |
| Train/fit | 2022-01 → 2023-12 | Fit model parameters at each rolling origin |
| Validation | 2024-01 → 2024-12 | Choose models, resolutions, thresholds and band cut-points |
| **Test (sealed)** | Origins from 2025-01-01; **every outcome window ends on or before 2026-10-31** | Scored once, after freezing, and reported |
| Prospective | Per §3 tier 3 | Shadow run on frozen snapshots |

**Maturity rule (applies to every result, retrospective or prospective):** an outcome window counts only if it ended **≥ 45 days before the data pull used to score it**: the 8-day lag plus a 37-day buffer for late reports and re-codes. The archive's revision log (§3a) replaces the 37-day buffer with a measured figure once it exists.
- The sealed outcome cutoff of **2026-10-31** satisfies the rule for any scoring pull on or after 2026-12-15.
- Last sealed origins: **2026-10-03** for the 28-day horizon, **2026-08-01** for the 91-day horizon.
- The 7-day horizon is measured for completeness only.
- Anything after 2026-10-31 is excluded from the sealed test, not partially counted.

**Complete-period rules for descriptive checks:**
- **Persistence** compares complete calendar years only, 2019–2025: year-to-year pairs 2022→23, 2023→24 and 2024→25 (2019–21 reported but not gated because of COVID), plus the window pair **2022–23 vs. 2024–25**.
- 2026 becomes usable when its last day has matured (data pull on or after 2027-02-14).

Vehicle break-ins (category 4): train 2024-08 → 2025-03, validate 2025-04 → 2025-09, test origins from 2025-10 with outcome windows ending ≤ 2026-10-31. Its persistence needs three complete consistent years (2025–2027), so **category 4 can't show persistence before early 2028**. If the forecast test is too thin, it ships descriptive readings only.

**Rolling-origin procedure (forecast checks only):**
1. At each origin t (weekly for the 28-day outlook, monthly for the 91-day horizon), set the data cutoff to t − 8 days.
2. Refit (or update) using only data ≤ cutoff.
3. Predict counts for each cell over (t, t + H], for H = 7, 28 and 91 days, keeping only windows that satisfy the maturity rule.
4. The typical pattern is **not** scored as a 12-month forecast. It is a description of the past (§6a).
5. Recent change and "will it persist?" are validated separately (§6c).

**Resolutions tested:** H3 res 7 / 8 / 9, census tracts, community areas. A resolution is **eligible** for a reading only if, at that resolution and window, **≥ 80% of cells with exposure have expected count ≥ 3**. Below that, the counts are mostly Poisson noise. Among eligible resolutions, we pick the finest one that passes the skill gates.

**Metrics (in priority order):**
1. **Poisson / negative binomial deviance skill vs. the best baseline:** skill = 1 − D(model) / D(best of B0–B4). This is a proper score, so it rewards both ranking and calibration; it is the primary metric.
2. **Hit rate at fixed area coverage:** the share of incidents in the top 5 / 10 / 20% of exposure-weighted area. Also PAI, the hit rate divided by the area share. Easy to explain on the page.
3. **Calibration:** observed ÷ expected in each decile of predicted rate, with bootstrap intervals, plus the calibration slope. The page's words ("about 2× typical") are only allowed if the deciles bear them out.
4. **Uncertainty:** coverage of 80% and 90% predictive intervals on cell counts (target within ±5 points of nominal), and their width.
5. **Stability:** the share of cells that change band between consecutive forecasts. Users shouldn't see a cell flicker between "high" and "typical" week to week.
6. **Fairness audit:** see §6b.

**How we decide an improvement is real (overlap and spatial dependence):** weekly origins with 28-day (or 91-day) windows overlap in time, and neighboring cells share near-repeat clusters, so per-cell, per-origin losses are far from independent. Treating them as independent would make confidence intervals much too narrow. So:
- **Two-way block bootstrap.** Resample **time blocks** of consecutive origins whose length covers the horizon (4 weekly origins for 28 days, 13 for 91 days; moving blocks), *jointly with* **spatial blocks**: the 77 community areas, resampled whole so neighboring cells stay together. 2,000 replicates give the 95% interval for every skill difference. The same scheme serves sealed and prospective results, and K1.
- **Cross-check:** a Diebold–Mariano test on the per-origin citywide loss difference, with a Newey–West (HAC) variance whose lag is the horizon minus one origin (3 for 28 days, 12 for 91 days).
- **Effective number of independent periods, always reported** next to every interval:
  - n_eff (time) = n_origins ÷ (1 + 2 Σ ρ_k), from the measured autocorrelation ρ_k of the per-origin loss difference, summed up to the horizon lag;
  - the nominal count of non-overlapping windows alongside;
  - the number of spatial blocks (77) and the measured spatial design effect (variance with community-area blocks ÷ variance assuming independent cells).
- Nominal non-overlapping periods: sealed test ≈ 23 (28-day) and ≈ 7 (91-day) for outcome windows 2025-01-01 → 2026-10-31; prospective ≈ 4 (13 origins) and ≈ 7 (26 origins).
- A model "beats" a baseline only if the **lower bound of the 95% interval is above 0** *and* the point gain clears the threshold in Part C §5.
- **Accuracy figures from papers are never quoted as evidence for our model.** The page shows only our own test and shadow-run numbers, with their dates.

### 6a. What each reading claims, and how it is validated

| Reading | Claim | Kind | Validated by | Gates (C5) |
|---|---|---|---|---|
| Typical pattern | "Over the last 36 matured months, reported X here ran at about R per unit (range), which is higher / about / lower than similar areas" | **Description of the past** | Whether the stated range is honest, whether bands survive resampling and boundary handling, whether areas are genuinely distinguishable | D1–D3, X, B |
| Persistence | "This area has ranked in the top fifth in each of the last 3 complete years" | **Description of past stability** | Whether rankings at this resolution have historically been stable enough to be worth stating | S1–S2 |
| Recent activity (descriptive) | "Last 90 days: 14 reports. This area's typical range for this season is 3–10" (numbers only; no "unusual" label, no highlight) | **Description of the recent past** | Same checks as the typical reading it is compared against, plus boundaries and fairness | Q, B, F (+ D for the typical range) |
| "Unusual increase" label | "The last 90 days are unusual compared with what this area's pattern predicts for this season" | **Anomaly detection** | False-alarm rate under no change, power to detect real changes, **and demonstrated stability under data revisions before first use** | A1–A3 |
| Will an elevated rate persist? | Not a separate reading: what the **outlook** says for an area currently flagged | **Forecast** | Beating both "it reverts" and "it continues" on flagged areas | K1–K2 |
| Outlook | "Next 4 weeks: likely above / near / below this area's usual" | **Forecast** | Rolling-origin skill, robustness, prospective run (26 origins), stability | O1–O4 |

**No reading may make a claim of a kind it wasn't validated for.** In particular, the typical and persistence readings never say "will", and recent activity never says "unusual" until A1–A3 have all passed.

**Descriptive validation design (seasonally matched, time-aware) [Rec].** The 36-month window is split into **three consecutive 12-month blocks**. Each block is a full seasonal cycle, so every comparison is seasonally matched, and the blocks keep their time order.
- **D1. Honest ranges.** After removing the citywide year-to-year change, each cell's three yearly rates should fall inside the model's stated 80% range for a 12-month rate 80% of the time. Pass: coverage 75–85% across cells. This checks the range we *display*, using the same window, so it stays a description, not a forecast.
- **D3. Distinguishable areas.** Compute the mean pairwise Spearman correlation of the three yearly exposure-adjusted rates, stepped up to 36 months with Spearman–Brown. Pass: ≥ 0.7. Real year-to-year change lowers this figure, so it is conservative.
- **D2** (band robustness under bootstrap resampling) is unchanged. Resampling is done within each 12-month block, so season stays balanced.

### 6b. Internal fairness audit

**Groups.**
- **Community areas:** all 77.
- **Income:** terciles of tract median household income (ACS B19013).
- **Aggregate demographic groups:** tracts grouped by majority (else plurality) race/ethnicity from ACS B03002 (Hispanic; non-Hispanic Black; non-Hispanic white; non-Hispanic Asian; no group > 40%), and by renter-share tercile (ACS B25003).

Demographic groupings are used **only** for this internal audit, at aggregate tract level. They are never model inputs, never tuning targets, and never displayed with or near crime readings. The method page reports audit results in aggregate.

**Measured for every group:**

| Dimension | Metric |
|---|---|
| Calibration (description) | Year-block observed ÷ expected (D1 method) and 80% interval coverage |
| Calibration (forecast) | Forward observed ÷ expected and interval coverage for the outlook (O-checks), and on flagged areas (K-checks) |
| Missing location | Share of incidents with no coordinates (they keep `community_area`/`beat`, so they can be attributed) |
| Missing or ambiguous category | Share with "OTHER" or unmappable location descriptions (affects the residential/commercial split) |
| Missing exposure | Denominator coverage and Census vs. Assessor disagreement (X3, X4) |
| Suppression | Share of cells shown as "too few reports", masked, or band withheld by gate B |
| Revisions (from the archive) | Share of records changed, moved or disappeared within 90 days |
| Output distribution | Share of cells per band and flag rate. *Reported, not gated*: real differences in reported crime aren't errors |

**Gates:**
- **F1.** Observed ÷ expected within 0.8–1.25 for every group with ≥ 200 expected incidents. Smaller groups are reported with confidence intervals and flagged if the interval excludes 1.
- **F2.** 80% interval coverage within ±10 points of nominal in every group.
- **F3.** If any group's missing-coordinate or ambiguous-location share is > 2× the citywide share, Phase 0 tests attributing those incidents at community-area level. Readings in the affected areas carry a stated caveat until the gap is fixed.
- **F4.** If any group's suppression share is > 2× citywide, it is reported, and a coarser fallback is tested for those areas.

A failed F1 or F2 blocks that reading for that category. **The fix may not be group-specific tuning:** it must be a change to definitions, exposure or resolution that applies to all areas. Limitation, stated on the method page: differences in how often people report crimes to police can't be measured from this data.

### 6c. Recent anomaly vs. "will it persist?"

These are two different questions and are validated separately.

**Anomaly detection (recent-change reading).** A cell is flagged when its last-90-day count exceeds the upper bound of the model's predictive range for that season and trend. The false-discovery rate across cells is controlled at 5%.
- **A1. Null calibration.** On validation and sealed-test quarters (2024-Q1 → 2026-Q3, all matured), replace each cell's recent 90 days with a random same-season 90 days from an earlier year (a placebo). The flag rate must be ≤ 5%.
- **A2. Power.** Inject synthetic increases (+50% and +100% for 90 days, by adding resampled incidents to real cells). Among cells with expected count ≥ 10, detection is ≥ 50% for +50% and ≥ 80% for +100%. The method page states the smallest change the reading can detect at the chosen resolution.
- **A3. Revision stability: must pass *before* any "unusual increase" label is shown.** It is measured on the archive, in shadow (computed, never displayed).
  - **Procedure:** compute flags weekly from the live snapshot at flag dates S, S+7, …, then recompute each one from the pull taken 90 days after its flag date.
  - **Pass:** ≥ 90% of flagged cells keep their flag, over ≥ 13 weekly flag dates and ≥ 50 flagged cell-dates in total. If there are fewer, the run extends week by week. The confidence interval uses the same two-way block bootstrap (§6), and its lower bound must be ≥ 85%.
  - **Earliest pass date:** S + 84 + 90 = **S + 174 days**. For S = 2027-01-04, that's 2027-06-27.
  - **Until A3 passes,** the product shows only *descriptive recent activity*: plain counts beside the typical range, with no "unusual" wording and no highlight color.
  - **If A3 fails,** the label stays off and the descriptive reading continues.
  - **After launch,** A3 keeps running as monitoring; a later 13-week window below 90% withdraws the label.

**Persistence of an elevated rate (part of the outlook).** For cells flagged at quarter-end q (q = 2024-Q1 → 2026-Q2, so q+1 has matured), forecast the next 28 and 91 days and compare against two naive baselines on the flagged cells:
- **full reversion:** the rate returns to typical;
- **full continuation:** the rate stays at the recent level.

Gates:
- **K1.** Model deviance skill > 0 against *both* baselines, with the 95% block-bootstrap lower bound > 0.
- **K2.** Observed ÷ expected within 0.8–1.25 on flagged cells.

If K fails, the outlook isn't shown for flagged cells, and the recent-change reading says "This doesn't tell us whether it will continue." Descriptive recent activity ships independently of A and K; the "unusual increase" label needs A1–A3.

### 7. User experience

**Three readings, shown as three separate statements, never merged into one score:**

1. **Typical pattern.** For example: "Residential burglary here is **higher than most** similar residential areas: about 9 reported per 1,000 homes a year (likely range 7–11), based on 64 reports over 3 years. It has ranked in the top fifth in each of the last 3 complete years."
2. **Recent change.** Launched in two steps:
   - **First, descriptive recent activity:** "Last 90 days: 14 reports. Typical for this season here: 3–10." Numbers only, in the neutral style, with no label and no highlight.
   - **Only after A1–A3 pass** (§6c), the label is added: "**No unusual change** in the last 90 days", or, when it clears the statistical bar, "**Unusual increase**: 14 reports in the last 90 days where about 6 would be typical for this season (range 3–10)."
3. **Outlook** (only if it passes Phase 0). "Next 4 weeks: **likely above this area's usual**." Always relative to the area's *own* typical level, never a citywide rank and never a probability.

**Wording rules [Rec; candidates for the page-design-rules skill]:**
- Always "reported"; always the area, never the property ("this area", "this cell", never "this home's chance of burglary"). **No per-property probability, ever.**
- Use band words with ranges ("higher than most, about 9 per 1,000 homes, range 7–11"), never a bare number and never a percentage chance.
- **No composite "crime score", "safety grade", "safe/unsafe", "good/bad area", or red-green colors.** Use a neutral single-hue sequential ramp.
- Include a sample size and window every time ("based on 64 reports, Dec 2023 – Nov 2026").
- Freshness on every reading: "Reports through Dec 2 · police data is published about a week late · updated Dec 10".
- "Too few reports to say" is a first-class state, shown whenever the sufficiency rule fails. It is never rendered as "low".
- "Why?" popovers with the method in one sentence, the check that reading passed, worded for its kind (§6a), a link to the method page, and the limitations: reported only, classifications change, block-level locations. Example wordings:
  - typical: "areas can be told apart reliably at this size";
  - persistence: "rankings at this size have stayed about the same from year to year";
  - outlook only: "in testing on 2025–26, this outlook beat simple rules".
- The recent-change reading never says whether a rise will continue. Only the outlook can, and only where gates K1–K2 passed.
- Spanish in es-MX, usted, from the same source strings.

**Map [Rec]:**
- Cells at the chosen resolution, with masked cells (no exposure) hatched and labeled, plus the black lot pin.
- Layer switch: **Typical · Recent change · Outlook**, with a crime-category chip row.
- **The ripple idea survives as "Recent reports":** incidents from the last 90 days as small dots whose opacity fades with age. That shows *why* a cell reads as a flare-up. The dots stay at the City's block-shifted coordinates: no snapping to parcels, no address labels (CPD's address-derivation prohibition).
- The weather-style contour bands from v1 are dropped. Smoothed contours imply finer precision than the data supports.
- Must use the Cities: Skylines style (Item 80); no satellite by default.

**Where it lives:**
- **Profile → Neighborhood:** the safety block becomes the three readings for the lot's area, with the category chips.
- **Chat:** the safety lens shows the same readings and map. Any chat or MCP answer must use the same wording rules.
- **Standalone map:** later.
- **All free** (free tier is never punished).

**Not in this product [Rec]:** filtering or ranking Discovery results by crime. "Show me lots in low-crime areas" is the mechanism most like steering. Decision for Jack (Part C §3).

### 8. Legal and ethical considerations

**HUD, April 2026** [Confirmed, HUD press release No. 26-028, 24 April 2026]: Assistant Secretary Craig Trainor sent a "Dear Colleague" letter. It says real estate professionals don't violate the Fair Housing Act by sharing neighborhood crime and school-quality information "consistently without discriminatory intent", and that unlawful steering "requires intentional discrimination based on protected characteristics". Fair Housing Assistance Programs "should not issue discrimination findings solely" on that basis, and Fair Housing Initiatives Programs shouldn't use federal funds to pursue such complaints. The letter responded to listing platforms (Realtor.com, Redfin, Trulia) having removed crime data. A separate 6 April 2026 Federal Register notice withdrew several FHEO guidance documents **[Assumption: its scope relative to crime data was not checked]**.

**What it means for us [Rec; counsel to confirm]:**
- It lowers the federal enforcement risk of *showing* crime information. It does **not** change the Fair Housing Act, bind courts or private plaintiffs, or bind state and local enforcers: the Illinois Human Rights Act (IDHR) and the Chicago Human Rights Ordinance (Commission on Human Relations). It could also be reversed by a later administration.
- It's framed around professionals *sharing* crime rates *consistently*. A platform that *generates predictions* is a step beyond. Consistency must be structural in our product: every parcel gets the same readings computed the same way, with no tailoring to who's asking.
- "Without discriminatory intent" is necessary but may not be the only standard courts apply. Whether disparate-impact theories are live under current federal or Illinois law **[needs counsel]**. Our design should hold up under either.
- Our *users* (agents, developers) are the professionals the letter addresses. Clear, neutral readings help them share information consistently.

**How to communicate objectively (rules already in §7):** category-specific, exposure-adjusted, peer-compared, reported-only, with uncertainty and sample size. No neighborhood grades or composite scores. Never shown alongside race or ethnicity data on the same view.

**Extra safeguards [Rec]:**
1. No crime-based filtering or sorting in Discovery (Jack decides).
2. Run the fairness audit (§6b), publish it in aggregate on the method page, and don't ship a reading that fails it.
3. Don't overlay demographic layers on the crime map.
4. A method and limitations page, linked from every reading.
5. Counsel review of the copy, the method page and the Terms-of-Use questions before launch.
6. Show the City's required derivative-use disclaimer and a CPD data note (also fixes the existing gap).
7. A correction path: the existing "Suggest a correction" flow (Item 129) accepts crime-reading reports.
8. A kill switch: a config flag that hides all crime readings at once, in case the City withdraws the data, counsel advises, or the data breaks.

### 9. What's missing technically

| Concern | Specification [Rec] |
|---|---|
| **Ingest and snapshots** | As specified in §3a (daily 120-day + weekly 4-year pulls, raw gzipped CSV, manifests, ledger, record-event log; ≈ 5 GB/year per copy). Snapshots are the input to everything; nothing reads Socrata at request time. |
| **Refresh** | Typical pattern monthly; recent change and outlook weekly; model refit monthly; full model and resolution re-selection quarterly, or on a drift alarm. |
| **Data quality monitoring** (into the existing Data health admin, WS6) | Alarms for: daily rows per category vs. a 28-day expectation (< 70%); lag > 12 days; share missing coordinates; **any new IUCR code or description, or a share shift > 20% between codes** (this would have caught Aug 2024 automatically); location-description share shifts; revision rate measured from consecutive snapshots. |
| **Expiry and stale handling** | Every artifact carries `data_through`, `computed_at`, `valid_until` and `model_version`. Outlook past its window is **hidden**, not shown stale; recent change hidden after 14 days without refresh; typical pattern labeled "as of" after 60 days and hidden after 120. Stale states use the existing honest-failure UI. |
| **Model versioning** | `model_version` = semver + git SHA + snapshot ID + parameter hash. Artifacts are stored per version, the last 3 kept for rollback. Each version links to its test report, and each version change gets a decision Item. The method popover shows the version. |
| **Confidence and uncertainty** | Negative binomial predictive intervals; empirical-Bayes shrinkage toward the peer mean; "too few reports" suppression; band words assigned only when the interval sits clearly inside one band *and* the cell passes gate B, otherwise "about typical". |
| **Cell assignment** | Block-footprint weights (§4b), recomputed when the archive adds points for a block. |
| **Geographic queries** | Lot → cell by H3 index (constant time) or a tract lookup already available through shapely. Per-cell readings are precomputed in SQLite (as Discovery does). A Profile reading is a key lookup, which also **removes today's live crime queries** (7 s p50 / 21 s p95 per cold Profile, Item 81). |
| **Map serving** | Vector tiles generated with the readings as properties, the same pipeline as our other tiles. Res 8 / tract is ~800–900 features, small enough for a single GeoJSON per category if simpler. Recent-report dots come from the latest snapshot, trimmed to 90 days. |
| **Insufficient data** | Hierarchy fallback (cell → coarser cell → community area), always labeled with the level actually used; masked no-exposure cells; a "too few reports" state; no forecast shown for categories that failed §6. |
| **Compute** | The model fit is small (≈ 1M cell-weeks), and there's no LLM spend. Where it runs (the Mac or a scheduled job on the server, given the CX22's memory history) is an ops decision for Jack. |
| **Testing** | Unit tests with mocked snapshots; golden tests for category definitions (IUCR mapping); an `eval/crime_patterns.py` harness that reproduces the Phase 0 numbers and appends to `eval/results/history.csv` like other suites. |
| **Surfaces** | Profile payload field, chat lens, MCP connector (`neighborhood_snapshot` gains the readings with the same `must_say` caveats), Spanish catalog. |

---

## Part B: The revised PRD

### B1. Problem
People evaluating a Chicago property can see raw crime counts by community area (Profile) or dots near a lot (chat). They can't tell three things: whether an area's level is normal *for that kind of place*, whether a recent spike is unusual or noise, or what to expect next. Raw counts mislead: they compare dense residential blocks to commercial strips, mix crime types, ignore that police data is preliminary and re-coded, and imply more precision than block-level data has.

### B2. Goals
1. For any lot, state the area's **typical pattern** for each of five defined crime categories, exposure-adjusted and peer-compared, with uncertainty and sample size.
2. Flag a **recent unusual change** only when it is statistically unusual.
3. Offer a **short-term outlook** only if it passes the Phase 0 gates, retrospective and prospective.
4. Be honest about the data (reported, preliminary, block-level, published late) and the method, and stay neutral (no grades).

### B3. Non-goals
Per-property probabilities; composite safety scores; forecasts beyond 4 weeks; homicide or shooting forecasts; enforcement-driven crime types; crime-based search or ranking of lots (pending Jack); any policing or personal-safety use.

### B4. Users and jobs
- **Small developer:** "Will burglary or vehicle crime affect leasing or security costs at this site over my hold period?" → typical pattern + persistence.
- **Agent or broker:** "A client asks about safety; I need consistent, neutral facts I can share." → the three readings, the same for every lot.
- **Buyer doing diligence:** "Is the recent news about break-ins on this street a real change?" → recent change.

### B5. Requirements

| ID | Requirement | Acceptance |
|---|---|---|
| R1 | Five categories defined by IUCR/description/location exactly as in §4, versioned | Golden test over a fixed sample; the definitions table is in the method page |
| R2 | Typical pattern per cell: rate per exposure (only if §4a passed), shrunk, peer band, 80% interval, n, window; persistence line | Typical passes D1–D3, X and B; the persistence line is shown only if S1–S2 pass |
| R3 | Recent change per area, in two steps: (a) descriptive recent activity, the last-90-day count beside the typical seasonal range, no label; (b) the "unusual increase" / "no unusual change" label | (a) passes Q, B, F and the typical reading's D-gates; (b) passes A1–A2 **and A3 before first display**, monitored after |
| R4 | Outlook (conditional) relative to own typical, 28 days | Passes O1–O4 and F, with O3 decided at the 26-origin final evaluation; shown for flagged cells only if K1–K2 pass |
| R5 | "Too few reports", masked-cell and stale states | Shown, never rendered as "low" |
| R6 | Freshness and limitations on every reading | Test checks presence |
| R7 | Neutral wording and color rules (§7) | Added to the page-design-rules skill; review checklist |
| R8 | City and CPD disclaimers site-wide | Present on the data/legal page and near crime readings |
| R9 | Snapshot archive and data-quality alarms | Alarms visible in Data health; a new IUCR code triggers one in a test |
| R10 | Versioned, expiring artifacts; kill switch | A stale artifact hides; the flag hides all readings |
| R11 | Profile, chat and MCP use the same readings and wording | Snapshot test across the three payloads |
| R12 | Spanish (es-MX, usted) | Catalog keys complete |

### B6. Success measures (after launch)
- Engagement: opens of the safety block and method popovers per Profile view (existing analytics).
- Trust: correction reports about crime readings; zero complaints about grading neighborhoods.
- Quality: live calibration from the ongoing shadow scoring stays inside the launch gates (monthly check).
- Performance: cold Profile time drops by removing live crime queries (target: crime no longer in the Item 81 tail).

---

## Part C: Recommendations, decisions, blockers, Phase 0

### C1. Recommended product design
A **Crime patterns** block on the Profile's Neighborhood tab and in chat, with a map. It shows **three separate readings** (typical pattern, recent change, outlook) for **five defined categories**, each exposure-adjusted and compared with similar areas. Each carries band words, ranges, sample size and freshness, with no score and no per-property probability. **Launch with typical pattern + descriptive recent activity** (robust, lowest legal risk). The "unusual increase" label joins only after revision stability (A3) is shown. The outlook joins only after it passes the retrospective *and* prospective gates. The background-vs-flare-up idea is carried by "typical" vs. "recent change" and by the fading recent-reports dots that show why.

### C2. Recommended technical and modelling architecture
```
Socrata ijzp-q8t2 ──daily/weekly pull──▶ append-only snapshots (Parquet, checksummed)
                                              │
                        data-quality checks ──┤──▶ Data health alarms (new codes, lag, volume, revisions)
                                              ▼
            category mapping (versioned IUCR/location rules) + exposure tables (Census units, licenses, ACS vehicles, land use)
                                              ▼
            cell aggregation at the chosen resolution per reading (H3 res 7/8 or tract/community area)
                                              ▼
            NB-GLM "self-exciting lite" (long-term level + season + recent lags + trend), EB shrinkage, NB intervals
            (challengers C2 Hawkes / C3 boosting kept in the eval harness only)
                                              ▼
            readings artifact per category × cell (typical, recent change, outlook*), model_version, valid_until
                       │                                   │
                SQLite lookup (Profile, chat, MCP)    vector tiles / GeoJSON (map)
                                              ▼
            weekly shadow scoring of frozen forecasts → eval/results/history.csv → method page numbers
```
No request-time Socrata calls for crime; no LLM anywhere in the pipeline.

### C3. Approval decisions (recorded 2026-12-11)

**Decided by Jack:**

| # | Decision | Effect on the plan |
|---|---|---|
| 1 | Phase 0 approved as **evidence-only** research and engineering | No user-facing change; no model spend |
| 2 | **All five categories** in the analysis | Launch scope per category is decided later, from Report 1 |
| 3 | **Weekly full snapshots** | §3a; ≈ 5 GB/year per copy |
| 4 | **Dedicated always-on archive host**, not the Mac | §3a primary storage |
| 5 | **Encrypted off-site backup** with legally compliant retention and deletion | §3a interim storage; no object lock until L5 |
| 6 | **Aggregate demographic data** for the internal fairness audit only | §6b |
| 7 | **45-day maturity buffer** (8-day lag + 37 days) to start, replaced by the measured figure | §3, §6 |
| 8 | **Legal review starts immediately** | L1–L5 go out at approval |
| 9 | **Draft the City and CPD questions** | Appendix A |
| 10 | Phase 0 runs **alongside** existing priorities | — |
| 11 | **C5 gate thresholds approved as one set** (2026-12-11) | Frozen before any sealed result is seen; a change needs a new decision Item |
| 12 | **Archive host: Hetzner Cloud, smallest current plan (CX23 or CAX11), in its own project separate from production** (2026-12-11) | Own project, API tokens, SSH keys and firewall; encrypted volume; price confirmed in the Hetzner console at signup |
| 13 | **Off-site backup: Backblaze B2, files encrypted client-side with restic, key held by Jack** (password manager + one sealed offline copy, apart from storage credentials) (2026-12-11) | Bucket versioning on; object lock **off** until L5. Deletion runbook: restic snapshots forgotten and pruned → every object and version in the bucket deleted → host volume wiped → restic key destroyed |

**Still open, needed for approval (see C6):**
- ~~(a) Approve the C5 gate thresholds~~: approved 2026-12-11 (decision 11).
- ~~(b) Name the archive host and the off-site backup provider~~: Hetzner Cloud + Backblaze B2, 2026-12-11 (decisions 12–13).
- (c) Name counsel.

**Decided later, before any launch (unchanged):**
- launch scope (descriptive readings first; outlook only if it passes);
- the exposure fallback when a category fails §4a (peer comparison only, or not shipped);
- crime filtering in Discovery (recommended: no);
- whether the existing violent-crime tile comes under the same rules;
- the method-page and reading copy.

### C4. External confirmations and blockers

**Needs legal counsel** (goes out at approval):
- **L1.** The City Data Terms of Use for a commercial site publishing *derived forecasts*, including the clause requiring users to indemnify *and defend* the City even against groundless claims.
- **L2.** CPD's "should not be used for comparison purposes over time": a restriction or a warning? And do block-footprint cell assignment (§4b) and the recent-reports dots comply with "attempts to derive specific addresses are strictly prohibited"?
- **L3.** Attribution wording that names the Chicago Police Department as the data source without implying endorsement.
- **L4.** The fair-housing posture under the Fair Housing Act after HUD's 24 April 2026 letter (guidance only), the Illinois Human Rights Act and the Chicago Human Rights Ordinance, including whether disparate-impact theories apply. Also how the internal demographic audit should be handled and retained.
- **L5.** Retention: may we keep a long-term archive of City data, including records the City later deletes? What does a City termination demand oblige us to delete, and how fast? May any storage lock be enabled, and of what kind? **Until answered, no object lock** (§3a).

**Needs the City or CPD** (drafts in Appendix A):
- **CPD1.** Documentation of IUCR changes such as the Aug 2024 vehicle codes (0710, 0760), and of any others.
- **CPD2.** Whether point-in-time extracts or a version history of `ijzp-q8t2` exist (FOIA if necessary).
- **CPD3.** Whether the block-level shifted coordinates are re-drawn when records are refreshed.
- **CPD4.** The daily refresh time and the intended lag (we measured about 8 days).
- **CPD5.** Whether vehicle registration counts by area (City vehicle stickers or state registrations) are available, for exposure candidate 3e.

**Blockers by stage:**

| Blocks | Items |
|---|---|
| Starting Phase 0 | None. The Terms don't forbid storing data or internal analysis, and interim storage stays deletable until L5 is answered |
| Enabling any storage lock or fixing retention | L5 |
| Launching any reading | L1–L4; the City's required derivative-use disclaimer shown site-wide (already owed for every City dataset we show) |
| Showing the "unusual increase" label | The above + A1–A2 (Report 1) + A3 (S + 174 days at the earliest) |
| Launching the outlook | The above + O1, O2, O4, K, F (Report 1) + O3 at the **26-origin** final evaluation (S + 301 days at the earliest) |
| Specific categories | Vehicle break-ins: persistence not before early 2028; vehicle and commercial categories: exposure gates and the suppression rule (§4a), helped by CPD5 |

### C5. Phase 0 plan (evidence only; no production feature)

**Work items:**
1. **Archive host and storage:** dedicated always-on host; encrypted, versioned, deletable off-site backup with **no object lock** (§3a); the deletion runbook written and tested once on a dummy archive.
2. **Archiver** per §3a. Its first successful pull is day S.
3. **Questions out:** L1–L5 to counsel; Appendix A to the City and CPD (Jack sends).
4. **Category tables:** the IUCR/location mapping; the residential/commercial rule checked on 200 incidents (an automated block proxy, decision Item 185, in place of the hand check); the Aug 2024 continuity test.
5. **Exposure tables, dasymetric allocation and suppression rule** (§4a); gates X1–X4 on the seasonally matched folds.
6. **Block footprints and boundary gates** B1–B2 (§4b).
7. **Sufficiency check** (Q1), which picks the candidate resolutions.
8. **Descriptive checks:** D1–D3 (three 12-month blocks) and S1–S2 (complete years only).
9. **Anomaly checks** A1–A2 (retrospective).
10. **Forecast harness:** baselines B0–B4 and challengers C1–C3 on the validation period. Then freeze, run the sealed test once (outcome windows ending ≤ 2026-10-31), K1–K2, the perturbation test and stability. Every interval comes from the two-way block bootstrap, with effective sample sizes reported (§6).
11. **Fairness audit** F1–F4 across all readings.
12. **Report 1 (retrospective) + decision Item.** Decides typical, persistence line and descriptive recent activity per category, and whether the outlook and the "unusual" label continue into prospective testing.
13. **A3 shadow run** from S. **Earliest pass at S + 174 days.** Its result goes into a short A3 note + decision Item.
14. **Prospective outlook run** from S, with three milestones:
    - **interim read** at 13 origins (S + 210 days): can stop the outlook, can't approve it;
    - **Report 2** at the 26-origin final evaluation (S + 301 days): decides the outlook;
    - **revision buffer:** after ~90 days of archive, the 45-day maturity buffer is replaced by the measured figure (decision Item).

**Gates** (thresholds as specified; all computed at the chosen resolution, per category; every confidence interval from the two-way block bootstrap of §6):

| Group | Gate | Pass condition | Where defined |
|---|---|---|---|
| Feasibility | Q1 Sufficiency | ≥ 80% of exposed cells have expected count ≥ 3 in the reading's window | §6 |
| | Q2 Location rule | Agrees on ≥ 90% with the Assessor classes of the block, unambiguous blocks only, 200-incident sample (hand check waived by Jack, 2026-12-12; decision Item 185). A small hand check re-opens before any residential/commercial launch | §4 |
| | Q3 Code continuity | No significant level shift at Aug 2024 for categories 1, 2, 3, 5 (else restricted history) | §4 |
| Exposure | X1 Proportionality | **Entire** 95% CI of the exposure coefficient within 0.7–1.3 | §4a |
| | X2 It helps | ≥ 5% deviance gain over area-only in **both** seasonally matched, time-aware folds | §4a |
| | X3–X4 | Coverage ≥ 98% (no community area < 90%); Census vs. Assessor correlation ≥ 0.9 | §4a |
| | Suppression rule | Rate withheld where fallback share ≥ 25%, band depends on allocation, the denominator is below its floor, or sources disagree | §4a |
| Boundaries | B1–B2 | ≥ 90% band agreement (raw vs. footprint); ≥ 85% across grid offsets | §4b |
| **Description** (typical) | D1 Honest ranges | Yearly rates (three 12-month blocks, citywide year effect removed) fall inside the stated 80% range for 75–85% of cell-years | §6a |
| | D2 Band robustness | ≥ 90% of banded cells keep their band in ≥ 85% of 200 within-year bootstrap resamples | §6a |
| | D3 Distinguishable | Mean pairwise Spearman of the three yearly rates, Spearman–Brown to 36 months, ≥ 0.7 | §6a |
| **Persistence** | S1 Year-to-year | Median Spearman of adjusted rates over 2022→23, 2023→24, 2024→25 ≥ 0.6 | §6 |
| | S2 Top-fifth retention | ≥ 50% of 2022–23 top-fifth cells are top fifth in 2024–25; 95% CI lower bound ≥ 40% (chance 20%) | §6 |
| **Anomaly** ("unusual" label) | A1 Null | Placebo flag rate ≤ 5% | §6c |
| | A2 Power | Detects +50% in ≥ 50% and +100% in ≥ 80% of cells with expected count ≥ 10 | §6c |
| | A3 Revisions (**before first display**) | ≥ 90% flag agreement on the 90-day re-pull, ≥ 13 weekly flag dates and ≥ 50 flagged cell-dates, CI lower bound ≥ 85% | §6c |
| **Persistence of elevation** | K1 | Skill > 0 vs. full reversion *and* full continuation, lower bound > 0 | §6c |
| | K2 | Observed ÷ expected 0.8–1.25 on flagged cells | §6c |
| **Forecast** (outlook) | O1 Retrospective | Deviance skill ≥ 5% over the best baseline (lower bound > 0); hit rate at 10% area ≥ baseline + 3 pts; calibration slope 0.8–1.2 | §6 |
| | O2 Robust | Skill > 0 under the perturbation test | §3 |
| | O3 Prospective | At the **26-origin** final evaluation: skill gain ≥ 70% of retrospective, with lower bound > 0, on both the primary and the revision score; effective periods reported. The 13-origin interim can only stop the outlook | §3 |
| | O4 Stable | ≤ 15% of cells change band week to week | §6 |
| **Fairness** | F1–F4 | Group calibration 0.8–1.25; coverage ±10 pts; missing-data and suppression disparity rules | §6b |

**Outcome rules** (the conditional launch requirements; unchanged in substance):
- **Typical reading** ships for a category if Q, X (or the chosen fallback), the suppression rule, B, D1–D3 and F pass, plus legal. The persistence line is added only if S1–S2 pass.
- **Descriptive recent activity** ships with the typical reading if Q, B and F pass.
- **The "unusual increase" / "no unusual change" label** appears only after A1–A3 have all passed; afterwards A3 keeps running as monitoring.
- **Outlook** ships only if the typical reading shipped, O1, O2 and O4, K (for flagged cells) and F pass, and O3 passes at 26 origins.
- **Legal blockers L1–L4** apply to every launch; **L5** to any storage lock.
- A failing reading doesn't ship, and the method page says what was tested. No reading makes a claim of a kind it wasn't validated for (§6a).

**Time and cost:** $0 model spend; storage ≈ 5 GB/year per copy, plus the host and backup subscription. Example dates assume S = 2027-01-04:

| Milestone | When |
|---|---|
| Report 1 | About 3–4 working sessions after the category tables, independent of the archive |
| Measured maturity buffer | ≈ S + 90 days (2027-04-04) |
| A3 earliest pass | S + 174 days (2027-06-27) |
| Outlook interim read (13 origins) | S + 210 days (2027-08-02) |
| Report 2: outlook decision (26 origins) | S + 301 days (2027-11-01) |

### C6. Implementation approval checklist

Phase 0 is approved when every box is ticked. **Jack changed the gate on 2026-12-11:** Phase 0 work may start once the PRD-approval box is ticked; the boxes for counsel named and L1–L5 sent, and Appendix A sent, must be ticked before any reading launches (C4 already says nothing blocks starting Phase 0).

- [x] PRD v2.2 read and **approved as written**, as an evidence-only Phase 0 (Jack, 2026-12-11)
- [x] **C5 gate thresholds approved as one set** (Jack, 2026-12-11)
- [x] C3 recorded decisions confirmed as stated (Jack, 2026-12-11)
- [x] **Archive host named:** Hetzner Cloud smallest current plan, own project separate from production (Jack, 2026-12-11). Server access and any `sudo` steps go through Jack
- [x] **Off-site backup provider named:** Backblaze B2 with restic client-side encryption, Jack holding the key, versioning on, **object lock off** until L5 (Jack, 2026-12-11)
- [ ] **Counsel named** and L1–L5 sent
- [ ] Appendix A questions reviewed and sent by Jack (I can't send them)
- [x] Jack accepts the timeline: the outlook can't launch before S + 301 days, nor the "unusual" label before S + 174 days (Jack, 2026-12-11)
- [x] Jack acknowledges that **any launch is a separate approval**, after Report 1 and legal clearance (Jack, 2026-12-11)

### C7. What can start when

| Starts immediately on approval | Needs legal clearance first | Needs further evidence first |
|---|---|---|
| Provision the archive host and the encrypted, versioned, deletable off-site backup | Enabling any object lock, retention lock or fixed retention period (L5) | Typical reading per category: Report 1 (Q, X or fallback, suppression, B, D, F) |
| Build and start the archiver (day S); write and dry-run the deletion runbook | Any public display of any crime reading (L1–L4) | Persistence line: S1–S2 in Report 1 (vehicle break-ins: early 2028 at the earliest) |
| Send L1–L5 to counsel and Appendix A to the City and CPD | Final attribution wording naming CPD (L3) | Descriptive recent activity: Report 1 (Q, B, F, D) |
| Phase 0 work items 4–12: category tables, exposure and allocation, footprints and boundaries, sufficiency, D/S, A1–A2, forecast harness and sealed test, K, fairness, Report 1 | Method-page and reading copy sign-off against the fair-housing posture (L4) | "Unusual increase" label: A1–A2 (Report 1) + A3 (≥ S + 174 days) |
| A3 shadow run and prospective outlook run (they start automatically with the archive) | Long-term retention beyond the interim policy (L5); the interim archive continues unless counsel says otherwise | Outlook: O1, O2, O4, K, F (Report 1) → interim at 13 origins → O3 at 26 origins (≥ S + 301 days) |
| *Outside Phase 0, on Jack's separate go-ahead:* add the City's required derivative-use disclaimer site-wide (already owed; mandated text, no clearance needed) | | Choice of exposure fallback for any category failing §4a: Jack decides after Report 1 |
| | | Replacing the 45-day maturity buffer with the measured figure (≈ S + 90 days) |

---

## Appendix A: Draft questions for the City and CPD

For Jack to review and send. They contain no personal data beyond the sender's own signature. The contact for CPD comes from the dataset's own metadata. The portal and City Clerk routes are **[Assumption: confirm the right inbox before sending]**.

**A1. To CPD Data Fulfillment and Analysis Division (the address in the dataset description of `ijzp-q8t2`)**

> Subject: Questions about the "Crimes – 2001 to Present" dataset (ijzp-q8t2)
>
> Hello,
>
> I run UrbanLayer, a Chicago property-research site that uses the City's open data. We'd like to describe reported crime patterns accurately and are working from the "Crimes – 2001 to Present" dataset. Could you help with four questions?
>
> 1. **Classification changes.** From August 2024 we see incidents under IUCR 0710 (theft from motor vehicle) and 0760 (burglary from motor vehicle), which barely appear before then. Is there documentation of when these and any other IUCR or classification changes took effect, and which codes were used for those incidents before?
> 2. **Historical versions.** Records are updated after publication. Does CPD keep, or can it provide, point-in-time extracts of the dataset (for example, the dataset as published on a given date)? If this needs a FOIA request, could you tell us how to word it?
> 3. **Block-level locations.** Are an incident's block-level shifted coordinates fixed once published, or can they be re-drawn when a record is refreshed?
> 4. **Publication timing.** At what time of day is the dataset refreshed, and is the "minus the most recent seven days" window intended to be exactly seven days?
>
> We present the data as reported incidents, at block level, and never try to identify specific addresses. Thank you for your help.
>
> [Name], UrbanLayer

**A2. To the City of Chicago Data Portal team (via the portal's dataset contact or feedback route)**

> Subject: Version history for dataset ijzp-q8t2
>
> Hello,
>
> Does the Data Portal keep earlier versions of the "Crimes – 2001 to Present" dataset (ijzp-q8t2) that can be retrieved, or a changelog of updates to it? We're trying to reproduce what the dataset contained on past dates for a careful accuracy study. Separately, is there a published change history for this dataset beyond its description page?
>
> Thank you,
> [Name], UrbanLayer

**A3. To the Office of the City Clerk (City Sticker program), or the department that holds vehicle registration counts**

> Subject: Aggregate vehicle counts by area
>
> Hello,
>
> Does the City publish, or could it provide, **aggregate** counts of vehicles registered for City Stickers by geographic area (for example by ZIP code, ward or census tract) for recent years? We need only totals by area, never individual records. If this needs a FOIA request, could you tell us where to send it?
>
> Thank you,
> [Name], UrbanLayer

---

## Sources
- City of Chicago, *Crimes – 2001 to Present* metadata (description, disclaimer, columns): https://data.cityofchicago.org/api/views/ijzp-q8t2.json (read 2026-12-11). Counts in this document come from SoQL queries against `https://data.cityofchicago.org/resource/ijzp-q8t2.json` on 2026-12-11.
- City of Chicago, Data Terms of Use: https://www.chicago.gov/city/en/narr/foia/data_disclaimer.html (read 2026-12-11)
- HUD press release No. 26-028, 24 Apr 2026: https://www.hud.gov/news/hud-no-26-028
- Federal Register public inspection 2026-06624 (FHEO guidance withdrawals; scope not checked): https://public-inspection.federalregister.gov/2026-06624.pdf
- Mohler et al. 2011, self-exciting point process for burglary: https://mshort9.math.gatech.edu/papers/crime3.pdf
- Mohler 2014, marked point process hotspot maps, Chicago (Int. J. Forecasting 30(3)): https://ideas.repec.org/a/eee/intfor/v30y2014i3p491-497.html
- Review of self-exciting point processes: https://arxiv.org/pdf/1708.02647
- Flaxman et al., NIJ Real-Time Crime Forecasting Challenge winning solution: https://arxiv.org/pdf/1801.02858 ; NIJ challenge page: https://nij.ojp.gov/funding/real-time-crime-forecasting-challenge
- Bowers, Johnson & Pease 2004, prospective hot-spotting: https://krimdok.uni-tuebingen.de/Record/164012568X ; near-repeat summary: https://carleton.ca/policeresearchlab/wp-content/uploads/Near-repeat.pdf
- Levin, Rosenfeld & Deckard 2017, law of crime concentration: https://doi.org/10.1007%2Fs10940-016-9332-7
- Lum & Isaac 2016, "To predict and serve?": https://academic.oup.com/jrssig/article/13/5/14/7029190
- Ensign et al., runaway feedback loops: https://arxiv.org/pdf/1706.09847v1
- The Markup, Geolitica accuracy (Plainfield): https://themarkup.org/show-your-work/2023/10/02/how-we-assessed-the-accuracy-of-predictive-policing-software
- Chattopadhyay et al. 2022 (UChicago): https://pdf.arxiv.org/pdf/1911.05647
