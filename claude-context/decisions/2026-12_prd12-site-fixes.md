# Shared site fixes from the MCP review (2026-12)

The MCP PRD's §12 (`plans/2026-11-29_mcp-connector/prd.md`) lists issues found in the shared site code while
reviewing the connector. Jack asked on 2026-12-10 to fix three together in one PR: #9 comparable sales mixing
condominium unit PINs with whole buildings, #5 Address Points failing over silently, #6 `semantic_search` returning
`[]` on a Qdrant error. The house rule (`backend/CLAUDE.md`, "Patterns", Item 65): a failed source raises and
nothing partial is cached; never return the value a checked "no" returns on a failure.

## Item 173: a whole lot's comparable sales leave condominium units out (2026-12-10)

- **Decision:** `sales.nearby_comparable_sales(..., whole_lots=)`. When the subject is a whole lot
  (`subject_is_whole_lot(pin, class)`: not a unit), condominium unit PINs are left out: in the Parcel Universe
  query (`class NOT IN ('299','399','599')`, so the 100 rows go to whole lots), on the parcel rows, and on each
  sale (a building converted to condominiums sold as a unit carries the unit class on the sale). A unit is
  `is_unit_pin`: the PIN's last four digits 1001-7999, or class 299/399/599. The summary carries
  `comp_units_excluded`, the basis says "whole-lot sales", n counts only what is kept. A unit subject keeps the
  class-family comps it had. The Profile (`main._scorecard_comparables`) and the report (`report_builder`) pass the
  subject; the connector's Deep analysis caveat says "whole lots only" or "a condominium unit counts".
- **Also changed (found while measuring):** the Parcel Universe query had no order, so it returned an arbitrary 100
  of the box's rows (2,809 near 642 W Belden), and the sales query then took 50 of them from a Python `set`, whose
  order changes per process. The same lot got different comps on every restart (n 0, 1 or 2 across three runs).
  The query is now ordered nearest first (the parcel fallback's `$order` expression) and the sales query asks for
  all 100 nearest PINs (`_SALES_PINS`), in that order.
- **Alternatives:** dropping class 599 only (rejected: residential condominium units, class 299, were 79% of the
  parcels in a Lincoln Park box, and a house's comps were units too); the PIN suffix alone or the class alone
  (rejected: either alone misses a few; the measured data has both agreeing almost everywhere, so either marks a
  unit); units-only comps for a unit subject (not done: out of this item's scope, see Revisit); keeping 50 sales
  PINs (rejected: 1601 N Milwaukee got n=0 with 50 nearest, n=5 with 100).
- **Evidence (Cook County Socrata, 2026-12-10):** within 0.008° of 642 W Belden, all 11,059 PINs with a 1xxx
  suffix were class 299 (11,057) or 205 (2), and no 0000 PIN was 299. Near 1601 N Milwaukee all 153 suffix-1xxx
  PINs were 599, and the eight 8xxx PINs (leaseholds) were 590/597 whole buildings, so 8001 up stays a whole lot.
  Tests: `backend/tests/test_comps_unit_pins.py`.
- **Revisit if:** a unit subject's comps should be units only (a condo's comps today mix houses and units); the
  Assessor numbers units differently; the 100-PIN sales query nears Socrata's URL limit (about 1.7 KB of PINs now).

**Numbers** (2026-12-10, no model call; three "before" runs are three processes):

| Subject | Before n (units), 3 runs | After n (units) | After median |
|---|---|---|---|
| 1601 N Milwaukee, 14313320180000, class 592 | 2 (2), 1 (1), 1 (1): $290k-$330k | 5 (0) | $2,225,309 (range $1,144,444-$16,300,000) |
| 642 W Belden, 14331030110000, class 205 | 0, 2 (2), 1 (1) | 10 (0) | $1,987,500 |
| 2-flat, 14331090130000, class 211 | 0, 1 (0), 0 | 10 (0) | $1,482,500 |
| Condo unit, 14331080391001, class 299 (unit subject) | 1, 0, 1 | 10 (4) | $1,735,000 |
| Commercial, 14313250530000, class 597 | 2 (2), 1 (1), 1 (1) | 2 (0), widened to 0.55 mi / 5 yr | $1,950,000 |

- **Reproduce:** a script loading HEAD~'s `sales.py` beside the new one and calling `nearby_comparable_sales` for
  each subject's Parcel Universe point (`PYTHONHASHSEED=1..3`); raw output kept in the planning session's notes
  (`2026-12-10_prd12-comps-measure-before-after.txt`).
- **Not measured:** the comps query's latency with 100 PINs instead of 50 (one request each way, same count); the
  Profile's comps across the 100-address lot panel.

## Item 174: a failed address check is a failure, not an approximate match (2026-12-10)

- **Decision:** `address_points.address_to_pin`, `parcel_addresses.assessor_address_to_pin` and
  `address_points.parcel_address_matches` raise on a query error and cache nothing; a checked miss (no rows,
  several PINs, a malformed PIN, no point) is still cached for a day, since it is an answer. `_resolve_location`
  catches each failure, carries on to the next step, and records the failed source in
  `ResolvedLocation.unchecked`. `_reconcile_identity` treats a failed round trip as `unverified_reason:
  address_check_failed` (never "the nearest parcel's address doesn't match") and sets
  `ProfileIdentity.address_check_failed` when the identity stayed approximate because of a failure. The payload
  then carries `address_check_failed`, the `partial_failures` label "parcel address check" (key `address_check`,
  module `economics`), and `resolution.address_check_failed`; `/api/scorecard/first` carries the flag too. The
  Profile's pill reads "Couldn't check the address" instead of "Approximate match"; the connector's
  `find_parcel` / `screen_parcels` warn `address_check_failed`. The lookup token carries both new fields; older
  tokens still load.
- **Alternatives:** returning a sentinel instead of raising (rejected: the house rule, and every other source
  raises); flagging any failure even when another step then confirmed the parcel (rejected: the identity is right
  then, so "couldn't check" would be noise); caching nothing at all, multi-PIN misses included (rejected: several
  PINs at an address is the County's answer, stable for a day).
- **Evidence:** `backend/tests/test_address_check_failed.py` (resolver, payload, first screen, old tokens,
  connector), `test_address_points.py` (error raises and the next call asks again; a multi-PIN miss is one query),
  `test_parcel_addresses.py`.
- **Not done (follow-ups):** chat's typed-address path still only says "approximate" when the address sources
  fail; `address_point_pins` / `assessor_address_pins` (the candidate lists behind "this address maps to N
  parcels") still return `[]` on an error; `pin_to_address` (display only) returns None on one.
- **Revisit if:** the address sources fail often enough that the pill is common (then retry once before
  falling back).

**Numbers:** none measured; the change is in failure handling only. **Not measured:** how often Address Points
fails in production (the data-health live counts would show it per source).

## Item 175: a failed code search is "couldn't search", never "the code says nothing" (2026-12-10)

- **Decision:** `vector_search.semantic_search` always raises `CodeSearchUnavailable` when Qdrant doesn't answer;
  the `raise_on_error` flag is gone (only the connector passed it). Chat's `_retrieve` catches it and adds
  "Municipal Code search" (key `code_search`) to `partial_failures`, so the footer's "Couldn't check today" line
  names it, and prompt rule 16 now says the model must not call the code silent on the question when that label
  is present. The report's code-excerpt fallback adds the same label to its data gaps when its search fails (it
  used to `pass`). The connector is unchanged in behavior (`status: unavailable`).
- **Alternatives:** keeping `[]` as the default and opting chat in (rejected: the empty default is the bug; a new
  caller would inherit it); failing the whole chat turn (rejected: the turn's other sources still answer).
- **Evidence:** `test_chat_scorecard_grounding.py::test_a_failed_code_search_is_couldnt_check_never_an_empty_answer`,
  `test_mcp_tools.py::test_the_search_raises_by_default_on_error`.
- **Not done:** `get_full_section` and `get_by_section_ids_batch` (chat's cross-reference expansion) still return
  None / `{}` on an error; a chat turn then loses only the extra referenced sections.
- **Revisit if:** the prompt sentence needs a chat check (not run: no Anthropic spend during build work).

**Numbers:** none measured. **Not measured:** chat answers with Qdrant down (would need model calls).

## Item 176: separate deeds of one purchase count as one comparable sale (2026-12-10)

- **Found (live, after Item 173):** 1601 N Milwaukee's comps were 5 whole-lot sales with a median of $2,225,309, but 3 of them were one purchase: three neighboring parcels sold to one buyer on 2026-03-05 on three deeds (documents 2607227001, -002, -003), priced $1,780,247, $1,144,444 and $2,225,309. Each deed names one parcel, so the County's own flags (`is_multisale` false, `num_parcels_sale` 1) don't catch it, and the median was one of three price allocations.
- **Decision:** `sales.group_assemblages` merges deeds with the same sale day, the same buyer and document numbers chained within 5 (`ASSEMBLAGE_DOC_GAP`) into one comp: the summed price, the summed land and building areas (only when every parcel's is known, else unknown), `parcels_in_sale`, `parcel_pins`, the nearest member's distance, no `sale_type` when the members differ. It runs before the comp limit, so n counts transactions. `ComparablesSummary.comp_assemblages` counts the merges and `comp_basis` says so ("1 purchase of several parcels on separate deeds counted once"). `comps_far` backfills a merged comp's land from every parcel's outline or leaves it unknown. The Money tab labels a merged sale "3 lots, one purchase" (en/es).
- **Buyer names** come from the County's public sales records and are read only to group: `_buyer_key` (upper case, cut at the first comma, a trailing LLC/INC/CORP/LP/LLP/LTD dropped, so "NM STORES LLC" = "NM Stores, LLC") lives in a private key that is removed before anything is cached or returned; never logged.
- **Why the document-number chain:** a land trustee (e.g. a title company's land trust) buys unrelated lots for different beneficiaries on the same day; their deeds are recorded far apart. Consecutive recording is what marks one closing.
- **Measured 2026-12-10 against the County's live data (no model calls):** 1601 N Milwaukee n 5 → 3, median $2,225,309 → $5,150,000 (1 purchase merged); 642 W Belden (n 10) and a Logan Square 2-flat (n 10) unchanged; the 100-address lot panel: 79 lots resolved, 0 with a merged purchase (the panel is mostly homes; this is a commercial pattern).
- **Alternatives:** dropping the grouped deeds (loses real transactions); keeping them with a caveat only (the median still rests on an allocation); grouping by day + nearby parcels without the buyer (merges unrelated sales on busy days).
- **Not done:** the report/PDF comps table shows the merged sale's first PIN and summed price without the "lots" label (the data carries `parcels_in_sale`).
- **Revisit if:** a buyer's deeds of one closing are recorded more than 5 numbers apart, or a merge shows up where the buyers are unrelated.

## Item 178: the site's unit math rounds down to two decimals (2026-12-10)

- **Found (MCP PRD §12 #4):** the Build tab's "Unit math" read "11,951 sq ft ÷ 1,000 sq ft per unit = 12.0 → 11 units": the one-decimal rounding made 11.95 look like 12 and the answer look wrong. The connector already printed 11.95 (`connector.facts.floor2`).
- **Decision:** `zoning_definitions.floor2` (two decimals, rounded down, so it never reaches the next whole number) for all three ratios in `unit_yield_from_lot_area` (base, the 606 rule, the block-face rule); the connector imports the same function. The About page's example now reads "4.55 → 4".
- **Alternatives:** one decimal rounded down (11.9 reads as if more were lost than is); no ratio at all (hides why it is 11).
- **Revisit if:** a lot's ratio needs more than two decimals to explain its answer.
