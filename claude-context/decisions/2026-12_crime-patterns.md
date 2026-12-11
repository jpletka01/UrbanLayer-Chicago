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

**Q2 (hand check): PENDING.** 200 seeded 2025 non-vehicle burglaries with coordinates (`random.Random(180)` over the id-sorted list of 6,165), the rule split 131 residential / 61 commercial / 8 unassigned. Jack labels from satellite and Street View at the published point, blind to the City's location text: Home / Business or institution / Not a building / Can't tell. Agreement = the rule's class equals his label, can't-tell excluded (also reported counted as disagreement). Gate: ≥ 90%. Reproduce: `python -m eval.crime_categories draw` then `score labels.json`. The sheet and answer key stay out of git (block-level rows).

**Revisit if** the City adds or renames a location value (the golden test fails on an unknown value only if it's in the snapshot: the data-quality alarm in the build covers new ones), or Q2 fails.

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
