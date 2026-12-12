# Monthly code review

The monthly review of what City Council passed (`claude-context/guides/code-refresh.md`), when it changes code as well as `backend/code_amendments.json`.

## Item 189: the December 8 meeting: Lawrence and Belmont TOD streets applied ahead of codification (2026-12-12)

**What passed.** Six code amendments were final between 2026-10-21 and 2026-12-12 (Clerk API, recorded at `backend/tests/fixtures/clerk/code_amendments_2026-10-21_to_2026-12-12.json`). One is Title 17: **SO2026-0026237**, passed 2026-12-08, published 2026-12-10, effective on passage and publication. The committee substitute (1 page, a scan, read in session) designates **W Lawrence Ave, Clark to Western (1500–2400 W)** and **W Belmont Ave, Western to Campbell (2400–2460 W)** as TOD streets. The Clerk's title names only Lawrence. The other five (liquor licenses at 4-60-023 twice, parking-meter concession payments at 2-32-385, vehicle transfers at 11-12, debt checks across Titles 1, 2, 4 and 14) touch nothing the product cites and the title classifier files them as `other`, so they get no entry.

**Decision.** Reviewed with `product_effect: applied`. `retrieval/tod_streets.py` now gives each segment the ordinance that designated it (`TodSegment.record`), and a segment speaks only while its own ordinance is reviewed and applied. The Profile, chat and report notes on Lawrence and Belmont cite SO2026-0026237 and its date. Western and Ravenswood still cite SO2026-0025391. The report's TOD sentence takes the record as a parameter (it named SO2026-0025391 in both languages).

**Pending side.** The pending-review alarm (`internal.pending_impact_review`, Sentry PYTHON-FASTAPI-J) cleared on 2026-12-11 because the matter passed and left the pending store, not because of PR #276. That PR re-reviewed the substitute as a pending proposal; it was closed unmerged on 2026-12-12. Its `pending_impacts.json` entry stays: the 2026-10-28 pending recording still lists the matter, and the entry does nothing once the matter is no longer pending.

**Interpretive calls (for the reviewer).**
- **Belmont ends at 2460 W.** The ordinance's coordinates column says 2460W, though Campbell crosses Belmont at 2500 W. We match the coordinates, inclusive, like the other segments, so 2461–2499 W Belmont is not flagged. The note already says we match by address and to confirm with the Department of Planning and Development.
- **Section number.** The ordinance heads its table "17-3-0602-F", but §17-3-0600 as passed (SO2026-0025391) puts the segment table at §17-3-0603, and §17-3-0602 ends at E. Its Section 3 amends §17-3-0600, so the review cites `17-3-0600`.
- **The section 404.** Since two ordinances now touch §17-3-0600, the "isn't in the published text yet" message names the oldest (the one that created the section and holds its full text); the list still carries both, newest first.

**Alternatives.**
- A second module or a second `RECORD` check in `applied.py`: two places to keep in step. One table with a record per row keeps the transcription test and the review's `map_effects` test per ordinance.
- Matching Belmont to 2499 W (the block before Campbell): reads the segment names over the ordinance's own coordinates.
- Re-recording the October Clerk list: it would move the classifier's pinned counts (97 passed, 74 other). A second recording keeps both pins.

**Revisit if** American Legal codifies §17-3-0600 (the tests then pin the segments to the code text), the City's zoning map gains a TOD layer, or DPD's map shows Belmont reaching Campbell.

**Numbers**
- Before → after (2026-12-12): TOD segments applied 2 → 4; Title 17 amendments passed since the June 17, 2026 text and not in it 10 → 11; reviewed entries in `code_amendments.json` 23 → 24.
- Reproduce: `python -m backend.retrieval.clerk passed-since 2026-10-14` (free, the Clerk API); `python -m pytest backend/tests/test_applied_law.py backend/tests/test_legislation_currency.py -q`.
- Not measured: how many parcels abut the new segments (the match is by address, not geometry).
