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
