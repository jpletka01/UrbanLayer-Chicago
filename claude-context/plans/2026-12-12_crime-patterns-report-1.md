# Crime patterns: Report 1 (2026-12-12)

For Jack. This is the retrospective report the approved PRD (`2026-12-11_crime-patterns-prd.md`, C5 item 12) asks for. Decision Items 180-187 in `decisions/2026-12_crime-patterns.md` hold the detail.

## The short answer

**Nothing can launch under the rules you approved. All four readings are no-go.**

| Reading | What it would have said | Verdict | Main reason |
|---|---|---|---|
| **Typical pattern** | "This area's reported burglary is higher than most similar areas" | **No-go** | The ranges are too wide, and the "higher / typical / lower" label flips too often |
| **Recent activity** | "14 reports in 90 days; typical here is 3-10" | **No-go** | It borrows the typical pattern's range, so it is blocked with it |
| **"Unusual increase" label** | "Something is unusual right now" | **No-go** | It misses almost every real increase |
| **Outlook** | "Next 4 weeks: likely above this area's usual" | **No-go** | The model is no better than a simple average of past counts |

One thing did hold up well: **which areas rank high stays high.** That is not enough to ship under the PRD, which shows it only beside a typical pattern.

My recommendation: **launch nothing, don't set up the archive server, and close Phase 0 here.**

Words used below: a **gate** is a pass mark fixed before the numbers were seen. A **community area** is one of Chicago's 77. A **grid** means hexagons about 5 km² ("res 7") or 0.74 km² ("res 8"). Categories: 1 residential burglary, 2 commercial burglary, 3 vehicle stolen, 4 break-ins to vehicles, 5 robbery.

## Typical pattern: no-go

Data 2022-2024. Categories 2, 3 and 5 were already set not to ship as typical readings (below), so only category 1 was in play.

| Gate | Needs | Category 1 on a grid (127 cells) | Category 1 by community area |
|---|---|---|---|
| Enough reports (Q1) | ≥ 80% of areas have 3+ | pass | pass |
| A rate per home makes sense (X1-X3) | | pass | pass |
| Street-level location error doesn't move labels (B1) | ≥ 90% agree | pass | pass |
| Shifting the grid doesn't move labels (B2) | ≥ 85% agree | **fail** (every grid: 51-64%) | no grid to shift |
| Honest ranges (D1) | 75-85% of years inside | **fail**, 93% | **fail**, 91% |
| Labels survive resampling (D2) | ≥ 90% of areas keep theirs | **fail**, 69% | **fail**, 70% |
| Areas really differ (D3) | ≥ 0.7 | pass, 0.90 | pass, 0.92 |
| Fairness (F1-F4) | | not run | not run |

- Categories 2, 3, 5 fail D1 and D2 too (by community area: D1 86-91%, D2 84-88%), and have no usable "per home or business" figure.
- Category 4 has only five months of comparable data before 2025. It was not judged.
- Judging community areas on their own gates does not rescue them: D1 and D2 still fail.
- A note on D1: checked a different way, after seeing the result (each year against a range built from the other two), category 1 would pass at 78%. It was **not** adopted, and it would not change the verdict, because D2 fails anyway.

**What would reopen it.** A change to how the label is built, so that it holds in at least 9 of 10 areas (three bands of equal size and five bands both do worse; showing only the clear cases as "higher" or "lower" and everything else as "about typical" has not been tried). Plus a corrected definition of D1. Both are changes to your gates, so they need your approval, a new decision Item, and a test on years not used to design them.

## Recent activity: no-go

Needs enough reports (Q), location checks (B), fairness (F) and the typical pattern's range (D). At community areas Q passes for categories 1, 3, 5 (91 days), but the range it would print beside the count is the one that fails D1.

**What would reopen it.** The typical pattern passing. Nothing else.

## "Unusual increase" label: no-go

| Gate | Needs | Result |
|---|---|---|
| False alarms (A1) | ≤ 5% | pass almost everywhere (0.0-1.3% on 2025-26) |
| Catches a 50% rise (A2) | ≥ 50% of the time | **fail**: 1-23% |
| Catches a doubling (A2) | ≥ 80% of the time | **fail**: 3-56% |

Only a rise to about three times normal is reliably caught. In ten real quarters it flagged 2 to 4 area-quarters per category, out of 700 or more.

**What would reopen it.** A much larger unit (which says less about a property) or a looser false-alarm rule (which changes what the label means). I don't recommend either.

## Outlook: no-go

The models were chosen on 2024 and then scored **once** on 2025 to October 2026, data none of them had seen. The gate is to beat the best simple rule by at least 5%.

| Case | Against the best simple rule | With slightly messy recent data | Week-to-week label changes (≤ 15%) |
|---|---|---|---|
| Vehicle stolen, next 28 days (the only one that could have become the outlook) | 3% **worse** | 4% worse | 12%, pass |
| Residential burglary, next 91 days | 3% better (not clearly) | 3% better | 6%, pass |
| Vehicle stolen, next 91 days | 5% worse | 6% worse | 11%, pass |
| Robbery, next 91 days | 49% worse | 43% worse | 13%, pass |

In plain terms: the model can tell **where** reports concentrate about as well as an average of past counts, and can't tell **how much** there will be. Citywide counts fell in 2025-26, and forecasts ran 11-15% high for burglary and vehicle theft, and 49% high for robbery.

- "Will a flagged area stay elevated?" (K1-K2) could not be tested: 2-4 flagged cases, 30 needed.
- One design change was made while choosing models on 2024: every model takes its citywide total from the simple blend of recent and three-year counts. The verdict doesn't depend on it; against that blend alone no case reaches 5%.

**What would reopen it.** New, unseen data (2025-26 is now used up as a test), which means at least a year's wait, and an idea for predicting the citywide level. Vehicle theft would be the case to try again.

## What did hold up

| Check | Result |
|---|---|
| A high-ranking area last year ranks high this year (S1, gate 0.6) | pass for categories 1, 2, 3, 5: 0.76-0.97 |
| Top fifth in 2022-23 still top fifth in 2024-25 (S2, gate 50%) | pass: 76-90% on grids, 80-93% by community area |
| Category definitions don't break at the August 2024 recoding (Q3) | pass for 1, 2, 3, 5 |
| Home vs business can be told from the data (Q2) | passed narrowly, on an automated stand-in for your hand check |

So a sentence like "this community area was in the city's top fifth for reported vehicle theft in each of the last three years" would be true and stable. **The PRD does not allow it on its own.** Allowing it would be a new product decision, with its own fairness check and legal clearance (L1-L4). It would also be coarse: a community area is several square kilometres, and the Profile already shows its crime counts.

## Fairness audit

Not run. It audits a reading that is about to ship, and none is. To run it, a reading has to pass everything else first; it then needs incidents and areas grouped by census tract income, renter share and majority group (PRD §6b), which has not been built.

The part that needs no reading was measured (2022 to October 2026):
- **Missing location:** 0.4% of incidents citywide; only O'Hare is above twice that (1.4%).
- **Burglaries that can't be placed as home or business:** 5.6% citywide; East Garfield Park (11%), Near South Side (14%) and Douglas (12%) are above twice that. Any future burglary reading would need a note there.

## What I recommend for the remaining steps

| Step | What it is | Recommendation |
|---|---|---|
| 0.1 archive server (Hetzner + B2) | Daily snapshots of police data | **Don't set it up.** Its jobs are to test the label (fails anyway) and to run the outlook forward (fails anyway). The one thing lost: snapshots can't be recreated later. If you want to keep the option of trying again in a year or two, it is the only reason to pay for it |
| 0.8 measure the revision buffer | Needs 0.1 | **Drop** |
| 0.9 shadow run for the "unusual" label | 6 months, proves flags survive data revisions | **Not worth running.** It would validate a label that already misses real increases |
| 0.10 / 0.11 forward test of the outlook, Report 2 | 7-10 months | **Cancel.** A model that doesn't beat a simple average on past data has nothing to prove going forward |

**Legal and City questions:** with nothing to launch, there is no need to hire counsel or send L1-L5 for this feature. The City's required data notice, which the PRD found missing, has since been added.

**Keep:** the code and tests (category definitions, exposure tables, the checks). They are what a second attempt would start from.

## Decisions already taken for you

Taken by the main session under your "carry on, I don't want to be stopped" (2026-12-12): D1 keeps its original definition; B2 stays as written; categories 2, 3, 5 don't ship as typical readings; the shadow run is deferred; the sealed test was opened once.

## What is yours to decide

1. **Close Phase 0 here?** (My recommendation: yes. No server, no money, no legal work.)
2. Or **keep the option open** by setting up the archive (0.1): a small monthly cost and some setup on your side.
3. Or ask for the **"ranked in the top fifth" line** as a new, separate feature. I don't recommend it now.
