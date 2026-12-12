# Crime patterns

Decisions from the area crime patterns work (`plans/2026-12-11_crime-patterns-prd.md`; run from `guides/crime-patterns-runbook.md`).

## Item 180: the five categories as versioned rules, and the residential/commercial location rule (2026-12-11, step 0.2)

**Decision.** The five categories are code in `backend/crime_patterns/categories.py` (`MAPPING_VERSION` 2026-12-11.1), pure functions, golden-tested over a committed snapshot (`backend/tests/fixtures/crime_categories_golden.json`: every distinct location value and every IUCR code seen, no incident rows). Rules:
- **By IUCR code, not description.** The City respelled descriptions over time ("ATT: AUTOMOBILE" / "ATTEMPT - AUTOMOBILE"; 0917 "W-VIN" / "WITH VIN"), the codes held. `primary_type` is only a consistency flag. A new code in a watched family returns `unknown_iucr` (the future data-quality alarm hooks here).
- **1 / 2:** 0610, 0620, 0630 (attempts stay in), 0650 (home invasion), split by location. **3:** all MOTOR VEHICLE THEFT; completed = 0910/0915/0917/0918 plus theft/recovery 0930/0935/0937/0938 (the vehicle was taken); attempts 0920/0925/0927/0928 are a separate sub-series. **4:** 0710 + 0760 at any location. **5:** ROBBERY incl. attempts and armed/strong-arm codes, except vehicular hijacking (0325, 0326), returned as `hijacking` and reported apart.
- **Location rule, three classes, every value explicit.** Residential = a home (RESIDENCE and its garage/porch/yard, APARTMENT, CHA APARTMENT and CHA hallways, driveway, plus the PRD's HOUSE, COACH HOUSE, ROOMING HOUSE, PORCH, YARD, GARAGE). Commercial = non-residential premises (businesses and institutions' buildings, including non-residential parking). **Unassigned = neither**: STREET, ALLEY, SIDEWALK, parks, vacant lots, construction sites, abandoned buildings, vehicles, transit and airport property, railroad, school/college grounds, nursing homes and dorms (group quarters aren't housing units), and the blank/"OTHER (SPECIFY)"/"OTHER" values. 114 distinct values since 2019 (+ blank), each with a rule; spelling variants share one through a compact key (letters and digits only); an unseen value is Unassigned and flagged `unknown_location`.
- **Unassigned burglaries belong to neither category 1 nor 2** and are counted. The PRD table said category 2 is "non-residential locations"; putting a street or an unspecified location in "commercial" would pair it with a business-license denominator it doesn't belong to.

**Alternatives.** (a) Two classes, everything not residential is commercial: simplest, but 6.1% of burglaries (3,616 of 59,502 since 2019) would be sent to the business denominator for no reason; rejected. (b) Description text matching: the spelling changes make it brittle; rejected. (c) Counting theft/recovery (0930-0938) as separate: they are thefts that were later recovered, so the theft happened; kept in completed.

**Numbers.** Since 2019, burglary (0610-0650) locations: residential 68.4%, commercial 25.5%, unassigned 6.1% (101 blank). 2025 by the module: category 1 4,179, category 2 1,671, unassigned 365, category 3 15,138 completed + 2,128 attempts, category 4 9,459, category 5 5,337, hijacking 479 apart. The PRD's measured 2025 figures were 4,237 / 1,986 / ~15,400 + ~2,100 / 9,459 / ~5,300: categories 1 + 2 sum to the same 6,215 + 8 once unassigned (365) is counted; the difference is that the PRD's rough count put unassigned locations in category 2.

**Q2.** The PRD's 200-incident hand check was drawn (`random.Random(180)` over the id-sorted 6,165 non-vehicle 2025 burglaries with coordinates; rule split 131 residential / 61 commercial / 8 unassigned) and then waived by Jack; Item 185 scores the same sample against an automated proxy. The label sheet and answer key are kept outside git in case a hand check is ever wanted.

**Revisit if** the City adds or renames a location value (the golden test fails on an unknown value only if it's in the snapshot: the data-quality alarm in the build covers new ones), or a hand check is run (Item 185).

## Item 181: Aug 2024 continuity (Q3): categories 1, 2, 3, 5 keep their full history; category 4 starts 2024-08 (2026-12-11, step 0.2)

**Decision.** Gate Q3 **passes** for categories 1, 2, 3 and 5: the Aug 2024 re-coding of vehicle burglaries did not move incidents out of residential burglary (garage included), and no category has an abrupt level shift at Aug 2024 that a re-coding could explain. All four keep 2019-01 history. **Category 4 (break-ins to vehicles) uses 2024-08-01 onward only** (`HISTORY_START`), as the PRD already says: 0710 and 0760 had 3, 2, 2, 4, 6, 6, 16 incidents in Jan-Jul 2024, then 380, 605, 773 in Aug-Oct. Nothing was restricted by this test.

**The step test is unstable, and I say so.** The test is a quasi-Poisson step at Aug 2024 on a 12-month window either side (trend + two seasonal harmonics + step, robust SEs), flagged only if the CI excludes 0, the size beats the 95th percentile of 14 placebo steps (same model at every month 2022-07 to 2023-08), and it is ≥ 10%. Primary result:

| Series | Step | 95% CI | Placebo p95 | Shift |
|---|---|---|---|---|
| 1 residential burglary | -19.6% | -34.0 to -2.1 | 23.1% | **yes (primary only)** |
| 2 commercial burglary | +9.9% | -54.5 to +165.4 | 57.6% | no |
| 3 vehicle stolen (completed) | -6.5% | -21.2 to +11.0 | 52.6% | no |
| 5 robbery | -7.3% | -19.3 to +6.5 | 38.7% | no |
| 1, garage only | -31.2% | -54.8 to +4.7 | 40.3% | no (CI spans 0) |
| 1, without garage | -16.3% | -30.4 to +0.6 | 26.3% | no |

With a ±6-month window nothing is flagged (category 5 has a CI below 0 but sits under the placebo bar, -18.8%); with the first attempt (±18 months, placebos from 2020-07) category 5 is flagged (-20.2%) and category 1 is not. A flag in one window and not the others is what a smooth decline looks like to a step test: burglary and robbery fell through 2024-2026 for reasons unrelated to coding. I therefore did not accept a shift on the step test alone, and used the mechanism the PRD names, which the trend can't fake:
- **Composition.** Garage locations' share of category 1, by 12 months from Aug: 18.2% (2021-22), 17.1%, 17.1%, **17.2% (2024-25, the break)**, 16.3%. The change at the break is z = +0.06, the same size as the placebo year pairs (-1.49, -0.03, -1.05). If car burglaries in garages had been re-coded out of 0610, the share would have fallen.
- **Where the new codes land.** Of 25,447 incidents under 0710/0760 since Aug 2024, 79.6% are at unassigned places (68.1% STREET), 14.9% commercial and 5.5% residential (1,405 over 28 months, about 50 a month; garage 216). Even if every one had been residential burglary before, the drain is ~50 a month against a category 1 level of ~410, and it did not appear: category 1 averaged 417 in Aug-Oct 2024 vs 410 in Feb-Jul 2024 (ratio 1.02; 1.08 and 1.09 in the two prior years, so the seasonal rise was, if anything, smaller), and its fall began in Nov 2024 (318), in garage and non-garage alike.
- Robbery shows no break either: Aug 2024 was 682 after 794 in July, on a decline that began in late 2023.

**Alternatives.** (a) Restrict category 1 to post-Aug-2024 history because the primary test flagged it: would leave two 12-month blocks, so the descriptive gates D1-D3 (three yearly blocks) couldn't run on the main category, for a break the composition evidence says isn't there; rejected, and this is the call Jack may want to overrule (revisit below). (b) Drop garage locations from category 1: the garage share did not move; rejected. (c) A control-series difference-in-differences: no unaffected control series is available at the same grain.

**Revisit if** CPD answers question CPD1 (Appendix A) with documented re-coding that touched residential burglary, or the archive's snapshots show reclassifications from 0610/0620 into 0760 after Aug 2024.

**Evidence.** `python -m eval.crime_categories continuity` (live Socrata aggregates, no raw rows); summary in `eval/results/2026-12-11-crime-categories/continuity.json`. The window, the placebo set and the 10% floor are my choices (the PRD says "significant"), made before reading the primary results but after seeing that the first attempt's placebo set (windows spanning 2020-21) was unusable; both are reported above.

## Item 182: block-footprint weights built; B1 passes, B2 fails everywhere (and fails for raw points too); Q1 picks res 8 or 7 for the typical reading (2026-12-11, step 0.4)

**Decision.** `backend/crime_patterns/footprints.py` (pure, tested in `test_crime_footprints.py`) builds the block-footprint weights of PRD §4b and the grids (H3 res 7/8/9; equal-area squares at the four half-cell offsets (0,0), (½,0), (0,½), (½,½)). `eval/crime_footprints.py` pulls the live rows through the step-0.2 classifier (283,902 rows since 2019, kept in a git-ignored cache; only `eval/results/2026-12-11-crime-footprints/results.json` is committed) and runs the gates. Frozen thresholds unchanged. **No resolution passes B1 + B2 + Q1 for any category, so no resolution is chosen yet** (table below); I did not move a threshold or the definitions to get one.

**Definitions I chose (the PRD leaves them open).**
- *Footprint:* every point published for a block label, one entry per incident point, from all pulled rows of the five families (28,559 labels; 10,622 have under 5 points and use the incident's own point). Archive history adds points later; the footprint is in-sample (an incident's own point is in it).
- *Window:* 36 matured months 2023-11-01 to 2026-10-31; category 4 from 2024-08-01; category 3 = completed only; hijackings and unassigned burglaries excluded as in Item 180.
- *Provisional band:* three bands by terciles of the exposed cells' raw window counts. The **same cut-points** apply to every method, so a flip means the method moved the cell. Step 0.5 owns the final band definition.
- *Exposed cell (no exposure tables yet):* a cell holding a Discovery-index parcel (882,328 lots, `land_use_class`) of a class that can host the category: 1 residential or multi-family; 2 commercial or industrial; 3/4 those four plus unclassed (exempt, parking, public) land; 5 any parcel. Streets without parcels aren't modelled. Step 0.3 or 0.5 re-checks with the real tables.
- *B2 as measured:* base = H3 cell under method 2; variants = square grids at the four offsets with footprint weights, read at the H3 cell's centroid. **Gate = strict reading of "keep the same band across the grid variants": same band in the base and all four variants.** Worst single variant and mean shown beside it.
- *Q1:* share of exposed cells whose expected count (method-2 count scaled to the window) is ≥ 3, for the 36-month typical window, and 91 and 28 days for recent change and the outlook.

**Numbers (B1 raw vs footprint, B2 strict / worst variant, Q1 36 months).** Gates: B1 ≥ 90%, B2 ≥ 85%, Q1 ≥ 80%.

| Category | Res | Exposed cells | B1 | B2 strict | B2 worst | Q1 36 mo | Q1 91 d |
|---|---|---|---|---|---|---|---|
| 1 Residential burglary | 9 / 8 / 7 | 4,491 / 778 / 138 | 91.7 / 97.0 / 100 | 40.7 / 46.8 / 50.0 | 70.1 / 76.3 / 76.1 | 36.0 / **82.3** / **93.5** | 0.1 / 10.4 / 65.9 |
| 2 Commercial burglary | 9 / 8 / 7 | 3,490 / 788 / 149 | **89.9** / 95.7 / 98.0 | 46.4 / 40.2 / 47.6 | 72.5 / 69.4 / 73.2 | 20.7 / 59.6 / **80.5** | 0.0 / 1.9 / 41.6 |
| 3 Vehicle stolen (completed) | 9 / 8 / 7 | 5,309 / 875 / 154 | 95.8 / 98.7 / 99.4 | 49.8 / 57.4 / 53.9 | 76.7 / 80.3 / 78.6 | 70.2 / **87.3** / **90.9** | 2.5 / 56.8 / 76.6 |
| 4 Break-ins to vehicles | 9 / 8 / 7 | 5,309 / 875 / 154 | 93.3 / 98.1 / 98.7 | 44.5 / 56.0 / 54.5 | 73.7 / 80.3 / 78.6 | 50.8 / **83.8** / **90.3** | 1.1 / 36.9 / 70.8 |
| 5 Robbery of a person | 9 / 8 / 7 | 5,344 / 876 / 154 | 93.6 / 98.6 / 99.4 | 49.9 / 54.4 / 55.8 | 75.8 / 79.2 / 78.6 | 34.8 / 69.9 / **84.4** | 0.6 / 20.7 / 56.5 |

- **B1 passes** at every resolution except commercial burglary at res 9 (89.9%, one tenth of a point short). Footprint weights move at most 10% of cells' bands there, 1-5% at res 8.
- **B2 fails at every resolution and category** (best strict 57.4%, best worst-variant 80.3%, best mean 81.7%), so by the PRD rule every H3 resolution is out for the typical reading.
- **Q1 (36 months)** passes at res 8 for categories 1, 3, 4 and at res 7 for all five. **Q1 for 91 days passes nowhere** (best: category 3 at res 7, 76.6%); for 28 days nowhere. Recent change and the outlook can't be offered at any H3 resolution on counts alone; they'd need tracts or community areas (not tested here: the prompt scoped this step to H3).
- **Control that matters:** the same B2 test on **raw points** (raw H3 band vs raw squares) gives the same numbers (mean 69.5-81.3% against footprint 70.7-81.7%; strict 39.6-56.6%). So the B2 failure is **not** caused by the footprint weights, and they neither help nor hurt it. It comes from comparing two different tilings (a hexagon and a square at its centroid cover different ground; counts of 0-3 sit on the tercile cut-points). Whether it is the provisional bands or the geometry change, I can't separate with this design.

**Resolution table (per category, the finest passing B1, B2 and Q1):** none. For reference, the finest passing B1 and Q1 alone: 1 → res 8; 2 → res 7; 3 → res 8; 4 → res 8; 5 → res 7.

**Alternatives.** (a) Read B2 as the mean (or worst) variant agreement rather than strict: also fails (best 81.7% mean, below 85%); not used. (b) Loosen to five bands or change cut-points until B2 passes: that is step 0.5's band definition and the PRD says thresholds are frozen; not done here. (c) Compare squares with squares (offset against offset, same tiling) so geometry change drops out: a cleaner test of footprint sensitivity, but not the PRD's wording (base H3 vs the grid variants); recommended as the first re-run, see below. (d) A "no resolution passes" outcome stands as a finding: the PRD's fallback is the next coarser level (tracts, community areas), which step 0.5/0.6 can test.

**Revisit if** step 0.5 fixes the band definition (rerun `python -m eval.crime_footprints run --index <discovery_index.db>` with `BAND_QUANTILES` / `band_of` replaced; the `B2_control_raw` block shows what footprints add), step 0.3's exposure tables change the exposed-cell sets, the archive adds published points per block (footprints grow, thin blocks shrink from 37% of labels), or Q2 (Item 180) changes the residential/commercial table: categories 1 and 2 would need rerunning (about 3 minutes, no new pulls needed beyond `pull`).

**Limits stated.** Bands are provisional; exposure is a land-use proxy; the footprint points come from the five families' incidents only, not every crime on the block; the in-sample footprint can only reduce disagreement, not add it; no row-level data is committed.

## Item 183: exposure tables, dasymetric allocation, the suppression rule and gates X1-X4 (2026-12-11, step 0.3)

**Result.** Run on validation data only (incidents 2020-12-01 to 2024-12-31; the pull is capped before 2025 and the gate script asserts it). **Only category 1 (residential burglary) at H3 res 7 passes all four gates** (Census occupied units, Assessor units and the plan hybrid all pass; ~140 cells of ~5 km², coarse). **No candidate passes for categories 2, 3 and 5 at any resolution; category 4 can't be tested on validation data** (5 months, needs 36). The fallback for a category with no passing candidate (peer comparison only, or not shipped) is Jack's call at launch (PRD C3), not made here. The resolution is step 0.4's choice; the table below is the input to it.

**Code.** `backend/crime_patterns/exposure.py` (pure, tested in `backend/tests/test_crime_exposure.py`): `allocate` (PRD steps 1-4 in order), `CellLedger` (per-cell mass by method, `fallback_share`, mix), `suppress` (the §4a rule with reasons), `rate_bands` (quintiles), `source_gap`. `eval/crime_exposure/` is the reproducible pipeline (`fetch`, `build`, `gates`; tables stay in `~/urbanlayer-local-data/crime-exposure/`, only `eval/results/2026-12-11-crime-exposure/gates.json` is committed). Packages it needs (h3, statsmodels, pandas, pyshp, pyproj) are in `eval/crime_exposure/requirements.txt`, not the app's.

**Denominators built** (each allocated to H3 res 7, 8, 9; three vintages: forecast origin of fold 1, fold 2, current): Census 2020 occupied and total housing units (H1) and residents (P1) by block; Assessor units per lot (characteristics for class 2, Commercial Valuation for apartments, condo unit PINs, class defaults; 1.30M units, 94.9% of residential lots have a stated count; a first build double-counted hotel rooms and key-PIN changes, fixed); active business licenses de-duplicated to distinct addresses by term dates; commercial building area; LODES 2020/2021/2022 jobs; ACS 2018-22 B25046 vehicles by tract (→ blocks by occupied units → cells); commuter vehicles = vehicles + 0.494 × jobs (**ACS B08601 is published only down to the place, not the tract**, so one citywide drive-to-work factor: drove alone + half of carpoolers over all workers); off-street parking supply (parcels flagged parking, 330 sq ft a stall); residents + jobs; plus CTA weekday entries. **Registered vehicles (e): not available in a public dataset; asking the City costs Jack a message, so not asked.**

**Allocation measured** (share of housing units by step; blocks wholly inside one cell):

| Res | Blocks whole | Whole | Assessor units | Footprints | Land use | Area (fallback) |
|---|---|---|---|---|---|---|
| 7 | 87.8% | 86.1% | 13.4% | 0.04% | 0.02% | 0.4% |
| 8 | 69.2% | 66.1% | 32.7% | 0.3% | 0.03% | 1.0% |
| 9 | 32.2% | 27.1% | 70.5% | 0.6% | 0.2% | 1.8% |

The PRD's assumption that most blocks fall in one cell holds at res 7, partly at 8, and fails at 9. Jobs lean on the fallback more (res 9: 12.0% by plain area). Lots crossing a cell edge: 2.7%, 6.8%, 17.6%. Cells that change band between dasymetric and plain area: category 1 Census 2.9%, 5.8%, 8.6% of banded cells at res 7, 8, 9; vehicles 21%, 33%, 37% at res 7, 8, 9 (tract → block → cell leans on the allocation choice).

**Suppression rule and floors.** Written as code with the PRD's thresholds (fallback ≥ 25%, band depends on allocation, below floor, sources > 30% apart unless shown right). **Floors 50 occupied units / 10 distinct premises / 50 households confirmed, unchanged:** at res 8 category 1 the proportionality coefficient is 0.92-0.94 for floors 0 to 50 and 0.86 (CI 0.64-1.07) at 200; the floor 50 drops 12 cells holding 0.1% of incidents; the premises floor 10 drops 24% of cells holding 2.4% of incidents. Share of cells suppressed (category 1, Census): 12.6%, 19.6%, 32.0% at res 7, 8, 9 (6.8%, 8.7%, 16.7% of incidents); vehicles 28%, 41%, 53%. The "one source shown right" exception (the Assessor's excess is buildings built since 2020) fired in 0, 1 and 16 cells, so the plan hybrid ≈ Census.

**Gates** (cluster-robust by community area; X1 36 months 2022-01 to 2024-12 on cells at or above the floor; X2 both PRD folds; the null is the area-only model, no peer groups, and the stricter version with peer groups is in the JSON beside it):

| Cat, candidate | X1 coef (95% CI) res 7 / 8 / 9 | X2 gain, fold1, fold2 at res 7 / 8 | X3 | Verdict |
|---|---|---|---|---|
| 1 Census occupied | 1.03 (0.86-1.19) / 0.93 (0.75-1.11) / 0.61 | 17.5%, 6.1% / 11.2%, 4.3% | pass at all | **pass at res 7**; fails X2 fold 2 at res 8 by 0.7 point |
| 1 Assessor units | 0.99 / 0.85 (0.63-1.07, fails) / 0.57 | 18.8%, 6.5% / 11.7%, 4.95% | res 8, 9 fail (small areas) | pass at res 7 only |
| 2 licenses | 0.96 (0.87-1.04) / 0.95 (0.84-1.07) / 0.90 (0.75-1.04) | res 8: 18.8%, 10.4% | **fails** (worst community area 0.75 / 0.5 / 0.43) | X1, X2 pass at res 8; fails X3 on 3 to 8 small areas |
| 2 building area, jobs | 0.68, 0.67 / 0.39, 0.38 / 0.22, 0.34 | pass at 7 only | mixed | fail X1 |
| 3 vehicles (ACS) | 0.93 (0.72-1.14) / 0.21 / -0.15 | -5.4%, 7.2% / -1.0%, 3.3% | fails | fail |
| 3 commuter, parking | 0.79, 0.52 / 0.18, 0.11 / 0.05, -0.04 | < 5% | fails | fail |
| 5 residents + jobs, + transit | 1.26, 1.26 / 1.11, 1.13 / 0.57, 0.54 | negative | pass at 7, 8 | fail X2 |
| 5 residents | 1.39 / 0.94 / 0.51 | negative | fails | fail |

Category 4 (v_acs, 5-month exploratory X1 only, not a gate): 1.15 / 0.29 / 0.03.

**X4.** Census total housing units vs Assessor units (like for like: the Assessor counts vacant units): Pearson 0.963, 0.938, 0.925, Spearman 0.99, 0.99, 0.96: **pass at all three**. Cells > 30% apart: 8 of 137, 46 of 757, 368 of 4,111 above the floor (Loop and Near North largest: Assessor ~1.6-2.0× the Census in a few cells). Totals: Census 1.263M total (1.143M occupied), Assessor 1.301M.

**Reading it.** (1) Exposure helps where the thing exposed is a place people live or run a business: residential burglary per housing unit and commercial burglary per licensed address are proportional (coefficient near 1). (2) Vehicle crime fails exactly as the PRD expected: the coefficient collapses at finer cells (0.93, 0.21, -0.15), and a vehicle rate is mostly a function of how the tract's vehicles were spread. (3) At res 9 every coefficient falls (category 1: 0.61): incidents shifted to a neighboring cell by the City's block-level points break proportionality; step 0.4's block-footprint weights are the remedy to test, so revisit X1 at res 9 after B1. (4) X2 is the binding gate for category 1 at res 8; the gate is frozen and I did not move it. (5) X3's "no community area below 90%" is brittle at coarse resolutions: a community area with 2 cells and one without a license fails it. Reported as the gate reads.

**Limits stated.** Assessor, ACS and the parcel layer are the current vintage at both fold origins (only licenses, LODES and CTA vary by origin); peer groups use the current land-use classes; parcel polygons are PTAXSIM's with 609 point stand-ins; the cell's community area is the one holding its center; some X2 fold gains are numerically unstable where a model fits Poisson-like (category 2, res 7, fold 1, treated as inconclusive: -1.8e15 / 1.0 values in the JSON mark them); category 4's X1/X2 wait for 36 months of the post-Aug-2024 coding.

**Q2 (Item 185, 2026-12-12):** passed, weakly, with the location table unchanged, so no rerun. If a later hand check changes the table, rerun `build` (classification only; denominators unchanged) and `gates`; categories 1 and 2 would move, 3-5 would not.

**Alternatives.** X2 null with peer groups (stricter): kept as a sensitivity (category 1 res 7 then fails fold 2: 4.4%); the literal reading, the PRD's "area-only model (d)", is the gate. Assessor-only housing denominator: passes X1, but its unit counts are 1.30M vs 1.26M Census total and its large-building counts carry the Commercial Valuation's quirks. **Revisit if** step 0.4 changes the cell assignment (block footprints), the resolution is chosen above res 7, or the City publishes registered vehicles by area.

**Evidence.** `python -m eval.crime_exposure fetch; build; gates` (≈10 min with the cache); numbers in `eval/results/2026-12-11-crime-exposure/gates.json`.

## Item 184: resolution per category; D1-D3, S1, A1-A2 decided; no typical reading and no "unusual" label passes as specified (2026-12-12, step 0.5)

**Result.** Validation data only (incidents 2019-01-01 to 2024-12-31; the pull is capped before 2025 and `run` asserts it). **As the PRD is written, no category's typical reading passes Phase 0** (B2 fails everywhere, D1 fails everywhere, D2 fails at every chosen unit), **so the descriptive recent reading is blocked too (it needs B), and the "unusual increase" label fails A2 everywhere.** The persistence inputs look good (S1 passes for categories 1, 2, 3, 5); S2 waits for 2025. No threshold was moved.

**Definitions, committed before the first run** (`a8eba72`; `backend/crime_patterns/descriptive.py`, `eval/crime_descriptive.py`): incidents counted by the §4b block-footprint weights; bands = three, cut at the 20th and 80th percentile of the shrunk value inside the peer group (land-use mix, plus density tercile below res 7; groups under 10 pooled), "top fifth" matching the persistence line, with terciles and quintiles reported beside; typical model = gamma-Poisson per peer group plus a year-to-year noise term φ; category 1 = rate per Census occupied home; categories 2, 3, 5 have no passing denominator (Item 183), so they are peer-compared counts (PRD §4a option i, **used to evaluate; the launch choice stays Jack's**); community areas are the one coarser unit; the resolution rule = finest unit passing Q1 (36 months), B1 and, for a rate, X1-X3.

**Resolution per category.**

| Cat | Typical: unit, quantity | 90-day recent (Q1 91 d) | 28-day outlook (Q1 28 d) |
|---|---|---|---|
| 1 Residential burglary | **res 7**, rate per occupied home (res 8 passes Q1 but fails X2 fold 2) | community area (91%) | none (62% at community area) |
| 2 Commercial burglary | **res 7**, counts (fallback) | none (74% at community area) | none |
| 3 Vehicle stolen | **res 8**, counts (fallback) | community area (99%) | **community area (95%)**, the only forecast-eligible case |
| 4 Break-ins to vehicles | **waits** (5 months of history; provisionally community area) | community area (94%, 5 months) | none |
| 5 Robbery of a person | **res 7**, counts (fallback) | community area (91%) | none (69%) |

**Boundaries re-run on validation data** (supersedes Item 182's numbers, whose window, 2023-11 to 2026-10, reached into the sealed period; same conclusions; no model had been chosen on them). B1 passes at every resolution and unit with the primary bands (≥ 91.9%). **B2 fails under both readings and all three band sets:** at the chosen units, strict agreement is 51-64% on the PRD's reading (hexagon against shifted squares) and 51-62% on the second one (squares against shifted squares, so the shape change drops out); mean agreement 78-85% and 74-79%. The second reading, which Item 182 recommended testing, does not rescue the gate. At community areas there is no alternative grid, so B2 has no meaning there; treating that as "not applicable" rather than "failed" is **Jack's call**.

**Block footprints don't fix the res 9 attenuation** (X1 re-run with footprint counts, category 1 Census: 0.614 against 0.613 raw; no verdict changes at any resolution). Res 9 stays out.

**The coarser unit (community areas).** Category 1 passes X1-X3 there too (coefficient 0.97, CI 0.79-1.14; X2 gains 14.8% and 5.4%; with peer groups in the null, fold 2 is -1.6%). Categories 2, 3, 5 still have no passing denominator.

**Descriptive, persistence, anomaly at the chosen units** (community areas in the last column, same order):

| Cat (unit, cells) | D1 coverage (75-85%) | D2 (≥ 90%) | D3 (≥ 0.7) | S1 pairs 22→23, 23→24 (median ≥ 0.6) | A1 (≤ 5%) | A2 +50% / +100% (≥ 50 / 80%) | Community areas: D1, D2, D3, A1, A2 |
|---|---|---|---|---|---|---|---|
| 1 (res 7, 127) | 93.4% fail | 69% fail | 0.90 pass | 0.76, 0.78 **pass** | 0.1% pass | 2% / 15% fail | 91.4 fail, 70 fail, 0.92, 0.0% pass, 2/24 fail |
| 2 (res 7, 151) | 91.6% fail | 78% fail | 0.96 pass | 0.87, 0.92 **pass** | 0.1% pass | 1% / 3% fail | 90.9 fail, 84 fail, 0.95, 0.1% pass, 1/6 fail |
| 3 (res 8, 910) | 93.7% fail | 80% fail | 0.98 pass | 0.95, 0.95 **pass** | 0.0% pass | 1% / 8% fail | 88.7 fail, 86 fail, 0.99, **6.1% fail**, 23/56 fail |
| 5 (res 7, 156) | 91.5% fail | 88% fail | 0.99 pass | 0.97, 0.97 **pass** | 0.2% pass | 2% / 7% fail | 85.7 fail, 88 fail, 0.98, 0.7% pass, 4/21 fail |
| 4 | waits | waits | waits | waits (early 2028) | waits | waits | waits |

- **D1.** Every unit over-covers: the ranges are too wide. Part of this is the definition fixed here: a range for a *new* year, checked on the three years it was fitted to, over-covers by construction. A **leave-one-year-out check, added after seeing the result** (each year against a range from the other two), gives 78.0%, 83.0%, 83.0%, 79.7% for categories 1, 2, 3, 5 at the chosen units (all inside 75-85%) and 78.1%, 80.1%, 71.9%, 68.8% at community areas. **It is a diagnostic, not the verdict.** Adopting it as D1's definition would be a change made after seeing results: Jack's call, before Report 1. It would change no category's outcome at the chosen units, since B2 and D2 still fail there.
- **D2.** Only category 3 at res 7 reaches 90% (90.4%; terciles 97.4%) anywhere tested. Terciles are sometimes more stable than the chosen 20/80 cut and sometimes less; quintiles are worst everywhere.
- **Category 2 per licensed address** (the denominator that fails only X3): D1, D2 and D3 fail at res 7 and S1 fails (0.38, 0.54). The rate adds noise; counts are the steadier reading.
- **S1 decided without 2025.** The gate is a median of three pairs; with both validation pairs on the same side of 0.6 the third can't change it. Reported, not gated: 2019→20 to 2021→22 are also ≥ 0.6 at the chosen units except category 1's 2021→22 (0.57).
- **S2 waits** (its later window is 2024-25). Interim, not the gate (top fifth of 2022-23 still top fifth in 2024 alone): cat 1 68% (CI 54-86), cat 2 80% (63-90), cat 3 81% (73-85), cat 5 90% (73-96).
- **A1-A2.** 2024 quarters only (later ones belong to 0.6). With false discoveries held at 5% across all cells and real quarter-to-quarter noise (φ 0.04-0.17), the flag almost never fires: 0-1% of cells on the real 2024 quarters. Even at community areas only about a tripling (+200%) is reliably detected (90-97% of cells for categories 1, 3, 5). Cells with expected ≥ 10 per quarter: about 45 of 127 (cat 1), 13 of 151 (cat 2), 139 of 910 (cat 3), 68 of 156 (cat 5). Drawing the placebo from a year left out of the baseline raises A1 (cat 3: 8.1% at res 7, 15.3% at community areas), so the in-sample A1 the PRD describes is optimistic there. **A3 and its 174-day shadow run would validate a label that already fails A2**: whether to still run it is a coordinator/Jack question.

**What a launch decision would have to choose** (not decided here; PRD C3):
1. **Categories 2, 3, 5:** show peer-compared counts with no per-unit figure (ranks are stable: D3 ≥ 0.96, S1 ≥ 0.87 at the chosen units), or don't ship.
2. **B2:** keep it (then nothing descriptive ships on a grid), decide it doesn't apply to community areas (then B passes there, and D1/D2 are what remain), or change its definition by a new decision Item.
3. **D1:** keep the fixed definition or adopt leave-one-year-out.
4. **"Unusual" label:** keep it off; plain counts beside the typical range remain possible if B and F pass.

**Alternatives considered.** Bands: terciles (Item 182's provisional) and quintiles, reported in `results.json`. Exposure for 2, 3, 5: per km² or a failed candidate (rejected: §4a forbids an unvalidated per-unit figure). Coarser unit: res 6 (about 20 cells, too few to band) or tracts (about res 8's size, so no help with sufficiency). A2 without false-discovery control would detect far more and break the PRD's §6c definition.

**Limits.** Exposure, peer groups and parcel sources are the current vintage (Item 183); community-area denominators sum res 9 cells by each cell's center; the A1 placebo draws from years inside the baseline, as the PRD describes; Q2 passed only weakly, on an automated proxy (Item 185, location table unchanged); a hand check before any launch could still move categories 1 and 2; fairness (F1-F4) is step 0.7's.

**Revisit if** Jack changes a definition above, Q2 changes the location table, or the archive adds history. **Evidence:** `python -m eval.crime_descriptive fetch; run --index <discovery_index.db>` (after step 0.3's `fetch; build`); numbers in `eval/results/2026-12-12-crime-descriptive/results.json`; tests `backend/tests/test_crime_descriptive.py`.

## Item 185: Q2 scored against an automated proxy instead of the hand check: passes, weakly (2026-12-12, step 0.2)

**Decision.** Jack waived the hand check (relayed by the coordinating session, 2026-12-12: "I'd rather just go with the thing on this than having to actually go through 200 different scenarios"). Q2 is scored on the same 200 incidents against the Assessor's classes of the parcels on each incident's published hundred block, and **passes**: 110 of 119 scored incidents agree, **92.4%** (95% Wilson 86.2% to 96.0%; gate ≥ 90%). The location table was not changed.

**The rule (committed before the first run; `eval/crime_location_proxy.py`).** The City's block label is matched to parcel addresses with the same direction, street and hundred (both sides of the street); the shifted point isn't used. One vote per distinct address. Residential = classes 2, 3, 9; non-residential = 4 to 8 and exempt; mixed-use 2-12 and 3-18 count for neither; vacant land, 5-90 and railroad aren't counted. A block is unambiguous when ≥ 80% of counted addresses are on one side. Parcels: the citywide Discovery index `idx-20261029-1793256750-882328p` (step 0.3's download holds no parcel addresses, so it couldn't be reused).

**Numbers.** Of 200 blocks: 104 residential, 18 commercial, **67 ambiguous**, **11 with no parcel matched**. 119 scored (the other 81: ambiguous, unmatched, or the rule made no claim). Rule residential agrees 98/102 (96%); **rule commercial agrees 12/17 (71%)**. Counting the 3 unassigned-rule incidents on unambiguous blocks as disagreements: 90.2%. Disagreeing values: APARTMENT 3, SMALL RETAIL STORE 2, COMMERCIAL / BUSINESS OFFICE 2, RESTAURANT 1, RESIDENCE 1; none points to a wrong table entry (a shop on a mostly residential block is the expected cause).

**How weak this is. Read before relying on it.**
- **It tests the block, not the incident.** A burgled corner store on a residential block counts as a disagreement, and a mis-filed home on the same block counts as agreement.
- **It barely beats a constant.** 103 of the 119 scored blocks are residential, so calling every one of those incidents residential would score 86.6%.
- **It depends on the unit of count.** Counting every PIN (each condo unit a vote) gives 110/127 = **86.6%, a fail**. Per address was fixed before the run, because a condo tower would otherwise outvote its block; the coordinator's note had said "≥80% of parcels" as an example.
- **81 of 200 incidents aren't checked at all,** mostly on the mixed arterial blocks where the rule is hardest.
- The interval reaches below 90%.

**Alternatives.** (a) Jack labels all 200 (the PRD's gate): the only direct test; waived. (b) A smaller hand sample, say 50 weighted to commercial and mixed blocks: the cheapest way to test the weak side; not asked of him now. (c) This proxy: free and reproducible, weaker. (d) Parcels by distance from the shifted point: the point can be up to about 660 ft off, so the block label is the better key.

**Revisit if** any residential / commercial split is about to launch (categories 1 and 2): a small hand check re-opens first, weighted to commercial-rule incidents. Also if the location table changes.

**Evidence.** `python -m eval.crime_location_proxy --key <sample_key.json> --index <citywide discovery_index.db>`; counts in `eval/results/2026-12-11-crime-categories/location_proxy.json`.

## Item 186: the forecast harness and the sealed test (2026-12-12, step 0.6)

### Definitions, committed before any 2025 row was requested

Code: `backend/crime_patterns/forecast.py` (tested in `backend/tests/test_crime_forecast.py`) and `eval/crime_forecast.py`. The choices made on 2024 are in `eval/results/2026-12-12-crime-forecast/frozen.json`. `fetch-sealed` and `sealed` refuse to run until all three are committed, and `sealed` refuses a second run.

**Decisions taken by the main session** under Jack's standing instruction "Carry on... I don't want to be stopped" (2026-12-12), not reopened here:
- D1 keeps the definition fixed before step 0.5, so it fails. The leave-one-year-out check stays a footnote.
- B2 stays as written, so nothing descriptive ships on a grid. Community-area readings are judged on their own gates.
- Categories 2, 3 and 5 don't ship as typical readings.
- The A3 shadow run (step 0.9) is deferred; Report 1 says whether it's worth running.
- The sealed test is opened once, in step 0.6, for vehicle theft at community areas for 28 days and categories 1, 3 and 5 at 91 days.

**Scope.** 77 community areas; incidents spread by block footprints built from 2019-2024 points only. Census tracts weren't tested (about res 8's size, where 28 days fails Q1). The 7-day horizon isn't scored. Category 4 has no eligible case, so its own test schedule isn't run.

**Periods.** Origins weekly from 1 January (28 days) or monthly on the 1st (91 days); the data cutoff is the origin minus 8 days. Models are refitted at every origin, on every weekly origin from 2022 whose window had ended. The pull is made 2026-12-12, so under the 45-day maturity rule sealed windows end **2026-10-28**, not 10-31: the 91-day origin of 2026-08-01 is left out rather than waiting three days.

**Models.** Baselines B0-B4 as in PRD §5. B0 spreads the city total by homes (category 1) or land area (3, 5). B2 and B3 use a Gaussian smoother, B4 a blend of B1 and B2. Challengers: C1 negative binomial regression (shrunk 36-month level, recent departures of the area and its neighbours, city trend, month), C2 discrete Hawkes fitted by EM, C3 gradient boosting with a Poisson loss. Smoother widths, blend weight, lag bands, boosting settings and **one candidate per case** were chosen on 2024; C2 or C3 replaces C1 only if its 2024 deviance is at least 2% lower.

**Pass rules.** Deviance is Poisson. Only the candidate is judged; the rest are reported.
- **O1:** skill over the best baseline (the one with the lowest sealed deviance) ≥ 5% with the 95% lower bound > 0; hit rate at 10% of area (of homes for category 1) ≥ the best baseline hit rate + 3 points; calibration slope 0.8-1.2.
- **O2:** the newest 30 days of input are degraded (10% of reports missing, 5% re-labelled out and 5% of the neighbouring category re-labelled in: commercial burglary for 1, break-ins to vehicles for 3, none for 5; the last 2 days absent). Skill over the best baseline, degraded the same way, keeps a lower bound > 0.
- **O4:** at most 15% of areas change band between weekly origins. Bands compare the forecast with the area's own usual count (36-month level × the city's month factor): below ≤ 0.8×, above ≥ 1.25×.
- **Bootstrap:** 2,000 replicates, moving blocks of 4 weekly or 3 monthly origins together with whole community areas. Newey-West lag 3 or 2. At this unit the spatial blocks are the cells, so the spatial design effect is 1 by construction.
- **K1, K2:** step 0.5's flag on quarters 2024 Q1 to 2026 Q2; forecast origin = quarter end + 8 days; skill against both "back to usual" and "stays at the flagged level" with lower bounds > 0, and observed ÷ expected 0.8-1.25. **Fewer than 30 flagged area-quarters: not testable.** The flag is not loosened.
- **S1, S2** at Item 184's typical units (community areas beside): S1 with the 2024→25 pair added; S2 = top fifth of 2022-23 still top fifth of 2024-25, ≥ 50% with lower bound ≥ 40%.
- **A1:** the placebo on the seven quarters 2025 Q1 to 2026 Q3.

**One design change made on 2024, before the freeze.** In the first run no challenger beat the best baseline in any case (skill -0.1% to -39%; `validation_first_design.json`). The split across areas was competitive, but each model's own citywide total extrapolated 2022-23's trend and season badly. So every challenger now takes its citywide total from B4 (the recent/36-month blend) and is judged on how it splits it. On 2024 the candidate is C1 in all four cases, with skill over B4 of -2.6% (vehicle theft 28 d), +1.3% (burglary 91 d), -3.3% (vehicle theft 91 d) and +2.6% (robbery 91 d): none reaches 5% on validation.

### Results (sealed, scored once on 2026-12-12)

**No outlook case passes O1 or O2. No case can test K. S1, S2 and A1 pass.** 69,653 rows dated 2025-01-01 to 2026-10-31 were pulled; windows were scored to 2026-10-28. Numbers: `eval/results/2026-12-12-crime-forecast/sealed.json`.

| Case | Best baseline | C1 skill (95% CI) | Degraded | Hit rate at 10% area: C1 / best baseline | Slope | Observed ÷ expected | Areas changing band a week | Flagged area-quarters |
|---|---|---|---|---|---|---|---|---|
| Vehicle theft, 28 d (92 origins, n_eff 43) | B4 | -2.6% (-6.2 to +0.7) | -4.1% | 24.2% / 24.3% | 1.06 | 0.90 | 12% | 4 |
| Residential burglary, 91 d (19, n_eff 14) | B4 | +3.0% (-1.0 to +6.5) | +2.8% | 27.8% / 27.5% | 1.01 | 0.87 | 6% | 4 |
| Vehicle theft, 91 d (19, n_eff 19) | B4 | -4.6% (-12.5 to +3.3) | -6.1% | 24.1% / 24.4% | 1.09 | 0.90 | 11% | 4 |
| Robbery, 91 d (19, n_eff 6) | B2 | -48.8% (-114 to -15) | -42.7% | 29.3% / 29.0% | 1.01 | 0.67 | 13% | 2 |

- **O1 fails in all four cases** (skill and hit rate; the calibration slope passes). **O2 fails in all four. O4 passes in all four.**
- **The models know where, not how much.** They rank areas as well as the simple rules (every model's top 10% of area holds 24-29% of incidents, the same as a 36-month average), and add nothing on top. The loss that remains is the city's level: observed counts ran 10-33% under forecast as vehicle theft, burglary and robbery fell in 2025-26.
- **The design change doesn't decide the verdict.** Against B4 alone the candidate's skill is -2.6%, +3.0%, -4.6% and +1.9%: under 5% everywhere. Robbery loses to B2 because recent counts follow the fall faster than the blend. An unanchored C1 was not run on the sealed data (that would be a second look).
- **Intervals:** 80% and 90% ranges cover 82/91% (vehicle 28 d), 78/87% (burglary), 79/89% (vehicle 91 d), 58/70% (robbery, far outside ±5).
- **K1-K2: not testable.** 2 to 4 flagged area-quarters in ten quarters, against a minimum of 30.

**Persistence and the flag, at Item 184's units** (community areas in brackets):

| Cat | S1 2024→25 | S1 median of three | S2 retention (95% CI) | A1, 2025 Q1 - 2026 Q3 |
|---|---|---|---|---|
| 1 (res 7) | 0.75 (0.86) | 0.76 (0.81) pass | 76% (65-92) (86%) pass | 0.01% (0.2%) pass |
| 2 (res 7) | 0.92 (0.86) | 0.92 (0.86) pass | 83% (63-90) (87%) pass | 0.00% (0.1%) pass |
| 3 (res 8) | 0.94 (0.97) | 0.95 (0.97) pass | 83% (77-87) (93%) pass | 0.03% (1.3%) pass |
| 5 (res 7) | 0.97 (0.97) | 0.97 (0.95) pass | 90% (73-95) (80%) pass | 0.2% (0.7%) pass |

**Limits.** Community areas only, so nothing here says whether a finer unit would forecast better (none passes Q1). The degraded test invents its noise rates; the archive (step 0.1) would measure them. Exposure, peer groups and geography are current vintage (Item 183). Sealed windows stop three days short of the PRD's 10-31.

**Alternatives.** Waiting until 2026-12-15 for the last 91-day window (one of 20 origins; it can't move a -49% to +3% result past a 5% gate). Loosening K's flag to get more cases (rejected: that would test a different product). Judging every challenger and taking the best (rejected: that chooses on the sealed data).

**Revisit if** the archive gives a year of point-in-time data (a new, unseen test period is the only honest way to try another model), a finer unit becomes sufficient, or a modelling approach appears that forecasts the citywide level. **The 2025-2026 data is now spent as a test set.**

## Item 187: Report 1: all four readings are no-go; no fairness audit on a failed reading (2026-12-12, step 0.7)

**Decision.** Report 1 (`plans/2026-12-12_crime-patterns-report-1.md`): **typical pattern, descriptive recent activity, the "unusual increase" label and the outlook are all no-go** under the PRD's C5 rules. Recommendation to Jack: launch nothing, don't set up step 0.1, drop 0.8, don't run 0.9, cancel 0.10-0.11, keep the code. **Closing Phase 0, funding the archive and any launch are Jack's.**

**Gate basis.** Typical: B2 fails on every grid; D1 and D2 fail at every unit including community areas (Item 184). Recent: needs the typical range. Label: A2 fails. Outlook: O1 and O2 fail, K not testable (Item 186). S1, S2 and A1 pass, but the persistence line is defined only beside a typical reading.

**Fairness audit (F1-F4) not run:** there is no reading to audit, and auditing a failed one would decide nothing. It would need a passing reading, plus incidents and areas grouped by tract income, renter share and majority group. The one dimension that depends on no reading was measured, F3 by community area, 2022-01 to 2026-10 (`eval/crime_missing_data.py`, `eval/results/2026-12-12-crime-forecast/missing_data.json`): no coordinates 0.4% citywide, only O'Hare over twice that (1.4%); burglary location unplaced 5.6% citywide, over twice that in East Garfield Park (11.3%), Near South Side (14.2%) and Douglas (11.8%). Community areas are the unit F3 would fall back to, so its remedy (attribute at community area) is already in place there; the unplaced-location share would need a stated caveat on any burglary reading in those three.

**Decisions by the main session** (Jack's standing "Carry on... I don't want to be stopped", 2026-12-12): D1 keeps the definition fixed before the run; B2 stays as written and community-area readings are judged on their own gates; categories 2, 3, 5 don't ship as typical readings; A3 (step 0.9) deferred, and Report 1 recommends not running it.

**Alternatives.** Running F1-F2 on the failed typical reading as information (rejected: the fix for a failed reading would change what is audited). Proposing the persistence line as its own reading (named in the report as an option, not recommended: it is a new reading outside the approved PRD, coarse, and close to the counts the Profile already shows).

**Revisit if** Jack changes a gate or approves a new reading, or an archive gives a new unseen test period.

## Item 188: Phase 0 closed, no-go, without the archive host (2026-12-12)

**Decision.** Phase 0 is closed on Report 1's recommendation (Item 187). Steps 0.1 and 0.8-0.11 are cancelled, nothing launches, and the code and tests stay. **Taken by the main session under Jack's delegation** ("I don't want to be stopped", 2026-12-12), not by Jack himself; Items 187 and Report 1 had left it to him.

**Evidence.** All four readings are no-go (Item 187). The archive's jobs were to test the "unusual" label and run the outlook forward, and both already fail.

**Cost accepted.** Daily snapshots of `ijzp-q8t2` that aren't collected can't be recreated later.

**Alternatives.** Running the archiver anyway, for snapshots that can't be replaced (rejected: a monthly cost and host setup for a second attempt nobody has planned). Shipping only a "ranked in the top fifth" persistence line (rejected: a new reading outside the approved PRD, coarse, and close to counts the Profile already shows).

**Revisit if** the data or the method changes, per Report 1's "What would reopen it" lines: a changed label definition or a corrected D1 (a gate change needs Jack, a new Item and a test on years not used to design it); a new unseen test period with an idea for forecasting the citywide level; or Jack wants the archive kept as an option.
