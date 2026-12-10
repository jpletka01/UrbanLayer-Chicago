"""Property domain orchestrator.

Looks up the Cook County parcel at a lat/lon to get the PIN14,
then fetches CCAO characteristics, assessments, and sales in parallel.
"""

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

import httpx

import datetime

from backend.config import get_settings
from backend.timing import timed
from backend.models import (
    AssessmentRecord,
    PropertySummary,
    SaleRecord,
    TaxExemption,
    TaxLineItem,
)
from backend.retrieval.property.assessment_level import assessment_level_for_class, is_nominal_assessment
from backend.retrieval.property.assessments import get_assessments
from backend.retrieval.property.characteristics import get_characteristics
from backend.retrieval.property.parcels import lookup_parcel, lookup_parcel_by_pin
from backend.retrieval.property.sales import get_sales

log = logging.getLogger(__name__)


@dataclass
class PropertyHistory:
    """The property domain's slow, History-tab lookups (decision Item 89): tax appeals, the parcel flags (City-owned,
    scofflaw, short-term-rental lists, CHRS, tax-sale history) and the Assessor's permits. Each is None when it
    failed or wasn't asked, exactly as ``_build_summary`` receives it; none of them feeds another property figure."""

    appeals: Any = None
    flags: Any = None
    assessor_permits: Any = None


def with_history(summary: PropertySummary | None, history: PropertyHistory | None) -> PropertySummary | None:
    """The summary ``property_domain`` returns: the core summary with the History lookups set."""
    if summary is None or history is None:
        return summary
    return summary.model_copy(update={
        "appeals": history.appeals, "flags": history.flags, "assessor_permits": history.assessor_permits,
    })


async def resolve_parcel(
    lat: float, lon: float, *, pin: str | None = None, client: httpx.AsyncClient,
) -> dict | None:
    """Step 1: the parcel row. By PIN when an authoritative PIN is supplied (pure Socrata, GIS-independent),
    else, or when the PIN row is missing, the coordinate lookup (GIS point-in-polygon, Socrata nearest-centroid)."""
    if pin:
        parcel = await timed("property.parcel_by_pin", lookup_parcel_by_pin(pin, client=client))
        if parcel is None:
            # PIN row missing/unavailable — degrade to the coordinate path.
            parcel = await timed("property.parcel_by_point", lookup_parcel(lat, lon, client=client))
    else:
        parcel = await timed("property.parcel_by_point", lookup_parcel(lat, lon, client=client))
    if parcel is None:
        log.info("No parcel found at (%s, %s) pin=%s", lat, lon, pin)
    return parcel


async def property_domain(
    lat: float,
    lon: float,
    *,
    pin: str | None = None,
    workflow: str = "general",
    client: httpx.AsyncClient | None = None,
) -> PropertySummary | None:
    """Fetch all property data for a point.

    Step 1: Resolve the parcel (``resolve_parcel``).
    Step 2: the core (``property_core_for_parcel``: CCAO characteristics, assessments, sales, the PTAXSIM tax
            and outline, then the building-facts fallback) beside the History lookups (``property_history``).
    """
    owns = client is None
    if owns:
        client = httpx.AsyncClient(timeout=httpx.Timeout(15.0))
    try:
        parcel, started = await _core_with_parcel(lat, lon, pin, workflow=workflow, client=client)
        if parcel is None:
            return None
        core, history = await asyncio.gather(
            property_core_for_parcel(parcel, lat, lon, workflow=workflow, client=client, started=started),
            property_history(parcel["pin14"], lat, lon, workflow=workflow, client=client),
        )
        return with_history(core, history)
    finally:
        if owns:
            await client.aclose()


async def property_core(
    lat: float,
    lon: float,
    *,
    pin: str | None = None,
    workflow: str = "general",
    client: httpx.AsyncClient | None = None,
    city_building_facts: bool = True,
) -> PropertySummary | None:
    """``property_domain`` without the History lookups (the Profile's parts, Item 89): the summary's appeals,
    flags and Assessor permits are None until ``with_history`` sets them. The Overview asks it with
    ``city_building_facts=False`` (no City-portal building lookups; ``city_building_pending`` says whether they
    were needed); the late ``building`` part asks it again in full (the County calls are cached by then)."""
    owns = client is None
    if owns:
        client = httpx.AsyncClient(timeout=httpx.Timeout(15.0))
    try:
        parcel, started = await _core_with_parcel(lat, lon, pin, workflow=workflow, client=client)
        if parcel is None:
            return None
        return await property_core_for_parcel(
            parcel, lat, lon, workflow=workflow, client=client, started=started,
            city_building_facts=city_building_facts,
        )
    finally:
        if owns:
            await client.aclose()


async def property_history(
    pin14: str,
    lat: float,
    lon: float,
    *,
    workflow: str = "general",
    client: httpx.AsyncClient | None = None,
) -> PropertyHistory:
    """Appeals, parcel flags and the Assessor's permits, in parallel. A failure is logged and left None, as it
    always was (none of the three is a figure that reads "none" when missing)."""
    owns = client is None
    if owns:
        client = httpx.AsyncClient(timeout=httpx.Timeout(15.0))
    try:
        skip_history = workflow in ("development_feasibility",)
        from backend.retrieval.property.parcel_flags import get_parcel_flags

        coros: dict[str, Any] = {}
        if not skip_history:
            from backend.retrieval.property.appeals import get_appeals
            coros["appeals"] = timed("property.appeals", get_appeals(pin14, lat, lon, client=client))
        # Distress/opportunity flags (tax-sale history, city-owned, scofflaw, STR-prohibited) — None when all clear.
        coros["flags"] = timed("property.flags", get_parcel_flags(pin14, lat, lon, client=client))
        # Assessor-side permit record (PIN-keyed, carries declared cost and the assessor's "assessable" call).
        # Skipped on the report path with the rest of the history block.
        if not skip_history:
            from backend.retrieval.property.assessor_permits import get_assessor_permits
            coros["assessor_permits"] = timed("property.assessor_permits", get_assessor_permits(pin14, client=client))
        done = await asyncio.gather(*coros.values(), return_exceptions=True)
        got: dict[str, Any] = {}
        for key, value in zip(coros.keys(), done):
            if isinstance(value, BaseException):
                if not isinstance(value, Exception):
                    raise value
                log.warning("Property %s lookup failed: %s", key, value)
                got[key] = None
            else:
                got[key] = value
        return PropertyHistory(**got)
    finally:
        if owns:
            await client.aclose()


def _start_core(pin14: str, *, workflow: str, client: httpx.AsyncClient) -> dict[str, asyncio.Task | None]:
    """Start the core lookups for a PIN (they need only the PIN, not the parcel row)."""
    from backend import inflight

    skip_history = workflow in ("development_feasibility",)

    def task(name: str, coro) -> asyncio.Task:
        return asyncio.create_task(timed(name, coro))

    tasks: dict[str, asyncio.Task | None] = {"pin14": None}
    # Shared with the first screen's lot lookup (first_lot_facts), which the new Profile starts at the same moment.
    tasks["chars"] = task("property.characteristics", inflight.shared(
        ("ccao.characteristics", pin14), lambda: get_characteristics(pin14, client=client),
    ))
    tasks["assess"] = tasks["sales"] = None
    if not skip_history:
        tasks["assess"] = task("property.assessments", inflight.shared(
            ("ccao.assessments", pin14), lambda: get_assessments(pin14, client=client),
        ))
        tasks["sales"] = task("property.sales", get_sales(pin14, client=client))
    tasks["tax"] = None
    if get_settings().ptaxsim_enabled:
        from backend.retrieval.property.tax_estimate import estimate_tax
        tax_year = datetime.date.today().year - 1
        tasks["tax"] = task("property.tax", estimate_tax(tax_year, pin14))
    # Geometry-derived land area + parcel outline from the local PTAXSIM polygon table — the only all-class land
    # source (CCAO chars is residential-only; GIS is flaky and absent on the PIN-keyed path).
    from backend.retrieval.property.parcel_geometry import get_parcel_geometry_facts
    tasks["geom"] = task("property.geometry", get_parcel_geometry_facts(pin14))
    tasks["pin14"] = pin14  # type: ignore[assignment]
    return tasks


def _cancel_core(tasks: dict) -> None:
    for k, t in tasks.items():
        if k != "pin14" and t is not None and not t.done():
            t.cancel()


def _is_full_pin(pin: str | None) -> bool:
    return bool(pin) and len(pin) == 14 and pin.isdigit()


async def _core_with_parcel(
    lat: float, lon: float, pin: str | None, *, workflow: str, client: httpx.AsyncClient,
) -> tuple[dict | None, dict | None]:
    """The parcel row and the core lookups, started together when an exact 14-digit PIN is known (the parcel row
    is a County request of its own, 1.4 s p50, Item 81, and the core needs only the PIN). When the row names
    another parcel (the PIN row was missing and the point lookup found a neighbor), the early lookups are dropped
    and redone for that parcel, as the sequential path did."""
    early = _start_core(pin, workflow=workflow, client=client) if _is_full_pin(pin) else None
    try:
        parcel = await resolve_parcel(lat, lon, pin=pin, client=client)
    except BaseException:
        if early:
            _cancel_core(early)
        raise
    if parcel is None:
        if early:
            _cancel_core(early)
        return None, None
    if early is not None and early["pin14"] != parcel["pin14"]:
        _cancel_core(early)
        early = None
    return parcel, early


async def property_core_for_parcel(
    parcel: dict,
    lat: float,
    lon: float,
    *,
    workflow: str = "general",
    client: httpx.AsyncClient,
    started: dict | None = None,
    city_building_facts: bool = True,
) -> PropertySummary:
    """CCAO characteristics, assessments and sales, the PTAXSIM tax and outline, in parallel; the building-facts
    fallback starts as soon as the three things it reads (characteristics, assessments, outline) are in, not after
    the whole batch (Item 81, point 4: it used to wait for the parcel flags, 6.5 s p50). ``started`` = the same
    lookups already running for this parcel's PIN (``_core_with_parcel``)."""
    pin14 = parcel["pin14"]
    tasks = started if started is not None else _start_core(pin14, workflow=workflow, client=client)
    t_chars, t_assess, t_sales, t_tax, t_geom = (tasks[k] for k in ("chars", "assess", "sales", "tax", "geom"))
    pending = [t for t in (t_chars, t_assess, t_sales, t_tax, t_geom) if t is not None]

    async def outcome(t: asyncio.Task | None):
        if t is None:
            return None
        try:
            return await t
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - each failure is named below
            return exc

    try:
        data_gaps: list[str] = []
        failed_calls: list[str] = []  # the gaps that are a call failing, not a record being absent (WS6 M7)

        chars_r = await outcome(t_chars)
        chars = chars_r if not isinstance(chars_r, Exception) else None
        if isinstance(chars_r, Exception):
            log.warning("CCAO characteristics failed: %s", chars_r)
            data_gaps.append("property characteristics")
            failed_calls.append("property characteristics")

        assessments: list[dict] = []
        assess_r = await outcome(t_assess)
        assess_failed = isinstance(assess_r, Exception)
        if t_assess is not None:
            assessments = assess_r if not assess_failed else []
            if assess_failed:
                log.warning("CCAO assessments failed: %s", assess_r)

        geom_r = await outcome(t_geom)
        geometry_facts = geom_r if not isinstance(geom_r, Exception) else None
        if isinstance(geom_r, Exception):
            log.warning("Parcel geometry facts failed: %s", geom_r)

        if _chars_describe_prior_structure(parcel, assessments, chars):
            log.info(
                "Dropping stale CCAO chars for %s: row year=%s class=%s but parcel is vacant (1xx)",
                pin14, chars.get("year"), chars.get("class"),
            )
            chars = None

        t_fallback = asyncio.create_task(timed("property.building_facts", _fetch_building_fallbacks(
            parcel, chars, assessments, lat, lon,
            parcel_geojson=(geometry_facts or {}).get("parcel_geometry"),
            client=client,
            city=city_building_facts,
        )))
        pending.append(t_fallback)
        city_pending = not city_building_facts and _needs_building_fallbacks(parcel, chars, assessments)

        sales: list[dict] = []
        if t_assess is not None:
            if assess_failed:
                data_gaps.append("property assessments")
                failed_calls.append("property assessments")
            elif not assessments:
                data_gaps.append("property assessments")
            sales_r = await outcome(t_sales)
            sales = sales_r if not isinstance(sales_r, Exception) else []
            if isinstance(sales_r, Exception):
                log.warning("CCAO sales failed: %s", sales_r)
                data_gaps.append("property sales history")
                failed_calls.append("property sales history")

        tax_result = None
        if t_tax is not None:
            tax_r = await outcome(t_tax)
            tax_result = tax_r if not isinstance(tax_r, Exception) else None
            if isinstance(tax_r, Exception):
                log.warning("PTAXSIM tax estimate failed: %s", tax_r)
                data_gaps.append("property tax estimate")
                failed_calls.append("property tax estimate")
            elif tax_result is None:
                data_gaps.append("property tax estimate")
        else:
            data_gaps.append("property tax estimate")

        building_fallbacks = await t_fallback

        summary = _build_summary(parcel, chars, assessments, sales, tax_result,
                                 geometry_facts=geometry_facts,
                                 building_fallbacks=building_fallbacks,
                                 data_gaps=data_gaps, failed_calls=failed_calls)
        summary.city_building_pending = city_pending
        return summary
    finally:
        for t in pending:
            if not t.done():
                t.cancel()


async def _fetch_building_fallbacks(
    parcel: dict,
    chars: dict | None,
    assessments: list[dict],
    lat: float,
    lon: float,
    *,
    parcel_geojson: dict | None = None,
    client: httpx.AsyncClient | None = None,
    city: bool = True,
) -> dict | None:
    """Phase 2: building-fact fallbacks, fetched only when the primary CCAO
    characteristics left gaps (x54s-btds covers regression-class residential
    only — the 2026-07-02 benchmark measured 0% bldg facts everywhere else).

    Returns {"condo": ..., "commercial": ..., "footprint": ...} (each
    possibly None) or None when nothing was needed/fetched. ``city=False`` asks only the County's datasets
    (condo, Commercial Valuation) and leaves the City portal's (energy benchmarking, building footprints) to
    the Profile's late ``building`` part (decision Item 89: they were the Overview's slow tail, up to 23 s).
    """
    if not _needs_building_fallbacks(parcel, chars, assessments):
        return None

    from backend.retrieval.property.building_facts import (
        get_commercial_facts,
        get_condo_characteristics,
        get_footprint_facts,
    )

    coros: dict[str, Any] = {}
    if chars is None:
        # x54s-covered parcels never appear in the condo/commercial datasets;
        # only bother when the primary lookup came back empty.
        from backend.retrieval.property.energy import get_energy_benchmark
        coros["condo"] = get_condo_characteristics(parcel["pin14"], client=client)
        coros["commercial"] = get_commercial_facts(parcel["pin14"], client=client)
        # ≥50k-sqft buildings live outside x54s by definition — the energy
        # benchmarking lookup rides the same no-chars gate (CRE opex facts +
        # sqft/year-built fill for the large-building segment).
        if city:
            coros["energy"] = get_energy_benchmark(lat, lon, client=client)
    # Point-in-parcel when the PTAXSIM polygon is available (the 25 m circle
    # missed large parcels and risks the neighbor's building on narrow lots).
    if city:
        coros["footprint"] = get_footprint_facts(
            lat, lon, parcel_geojson=parcel_geojson, client=client
        )
    if not coros:
        return None

    done = await asyncio.gather(
        *(timed(f"property.building_facts.{k}", c) for k, c in coros.items()), return_exceptions=True,
    )
    fallbacks: dict[str, Any] = {}
    for key, value in zip(coros.keys(), done):
        if isinstance(value, Exception):
            log.warning("Building fallback %s failed: %s", key, value)
            fallbacks[key] = None
        else:
            fallbacks[key] = value
    return fallbacks


def _needs_building_fallbacks(parcel: dict, chars: dict | None, assessments: list[dict]) -> bool:
    """The fallbacks' gate: not vacant land (class 1xx has no building to find), and the CCAO characteristics row
    left a building fact (floor area, year built, stories) missing."""
    cls = str(
        parcel.get("bldg_class")
        or (assessments[0].get("class") if assessments else "")
        or ""
    ).strip().upper().replace("-", "")
    if cls[:1] == "1":
        return False
    has_bldg = bool(chars and _safe_int(chars.get("char_bldg_sf")))
    has_year = bool(chars and _safe_int(chars.get("char_yrblt")))
    has_stories = bool(chars and _decode_stories(chars))
    return not (has_bldg and has_year and has_stories)


def _safe_int(val) -> int | None:
    if val is None:
        return None
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return None


def _safe_float(val) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


# x54s-btds ships DECODED strings, not numbers (verified against the live
# dataset + column metadata 2026-07-02): `char_apts` is "Two".."Six" (apartment
# count, classes 211/212 only), `char_type_resd` is "1 Story"/"1.5 Story"/
# "2 Story"/"3 Story +"/"Split Level", `char_use` is "Single-Family"/
# "Multi-Family". `char_ncu` is the number of COMMERCIAL units — it was
# previously (wrongly) surfaced as stories.
_APTS_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}

_TYPE_RESD_STORIES = {
    "1 story": 1.0,
    "1.5 story": 1.5,
    "2 story": 2.0,
    "3 story +": 3.0,
    # "Split Level" has no defensible story count -> None
}


def _decode_units(chars: dict) -> int | None:
    """Dwelling units: decoded apartment count when CCAO provides one (211/212),
    else 1 for a confirmed single-family parcel, else unknown."""
    apts = _APTS_WORDS.get(str(chars.get("char_apts") or "").strip().lower())
    if apts:
        return apts
    if str(chars.get("char_use") or "").strip().lower() == "single-family":
        return 1
    return None


def _decode_stories(chars: dict) -> float | None:
    return _TYPE_RESD_STORIES.get(str(chars.get("char_type_resd") or "").strip().lower())


def _chars_describe_prior_structure(
    parcel: dict, assessments: list[dict], chars: dict | None
) -> bool:
    """True when the CCAO characteristics row cannot describe the CURRENT parcel:
    the parcel is classed vacant land (1xx — no improvement on the books, $0
    building AV) while the row asserts building facts. x54s-btds keeps the last
    regression-class row forever, so a demolished/reclassified structure keeps
    reporting its rooms/beds/year-built (622 W Deming Pl: a 2013 class-207
    coach-house row on a now-class-100 lot, caught 2026-07-06)."""
    if not chars:
        return False
    current = str(
        parcel.get("bldg_class")
        or (assessments[0].get("class") if assessments else "")
        or ""
    ).strip().upper().replace("-", "")
    if current[:1] != "1":
        return False
    has_building_facts = any(
        _safe_int(chars.get(f))
        for f in ("char_bldg_sf", "char_yrblt", "char_rooms", "char_beds")
    ) or bool(str(chars.get("char_type_resd") or "").strip())
    return has_building_facts


def lot_area(
    land_sqft: int | None, source: str | None, geometry_facts: dict | None,
) -> tuple[int | None, str | None]:
    """The lot area the Profile shows and its source, after the stated areas (GIS, then the Assessor's
    characteristics row): the PTAXSIM outline's area fills a gap. A shared outline is a whole development's
    (Items 46, 59): its area is no lot's, so it never becomes the land area. One rule for the full Profile
    (``_build_summary``) and its first-content request (``first_lot_facts``), so the two can't disagree."""
    shared = int((geometry_facts or {}).get("shared_outline_with") or 0)
    if not land_sqft and geometry_facts and geometry_facts.get("land_sqft_geom") and not shared:
        return geometry_facts["land_sqft_geom"], "geometry"
    return land_sqft, source


async def first_lot_facts(pin14: str, *, client: httpx.AsyncClient | None = None) -> dict:
    """The lot the Profile's first screen draws (decision Item 82): outline and lot area, by the same rules as
    ``property_domain`` on the PIN path (the PIN row carries no land area, the Assessor's characteristics row
    wins, a stale vacant-lot row is dropped, the outline fills the gap). Three calls in parallel: two cached
    County requests and the local PTAXSIM table. A failed characteristics or assessments call raises (the
    page then waits for the full response rather than show an area the full one might correct)."""
    from backend.retrieval.property.parcel_geometry import get_parcel_geometry_facts

    from backend import inflight

    chars, assessments, geometry_facts = await asyncio.gather(
        timed("first.characteristics", inflight.shared(
            ("ccao.characteristics", pin14), lambda: get_characteristics(pin14, client=client),
        )),
        timed("first.assessments", inflight.shared(
            ("ccao.assessments", pin14), lambda: get_assessments(pin14, client=client),
        )),
        timed("first.geometry", get_parcel_geometry_facts(pin14)),
    )
    if _chars_describe_prior_structure({}, assessments or [], chars):
        chars = None
    land = _safe_int((chars or {}).get("char_land_sf")) or None
    land, source = lot_area(land, "assessor" if land else None, geometry_facts)
    return {
        "pin14": pin14,
        "land_sqft": land,
        "land_sqft_source": source,
        "parcel_geometry": (geometry_facts or {}).get("parcel_geometry"),
        "shared_outline_with": int((geometry_facts or {}).get("shared_outline_with") or 0),
    }


# A building footprint may exceed the lot by this factor before we conclude the
# building spans several lots (see _build_summary's footprint fallback).
_FOOTPRINT_SPAN_SLACK = 1.1


_SALE_FILTERS = ("sale_filter_less_than_10k", "sale_filter_deed_type", "is_multisale")


def arms_length(row: dict) -> bool | None:
    """Whether a County sales row is a market sale by the County's own filters (decision Item 89): the three
    lines the comparables already draw (``sales.nearby_comparable_sales``): under $10,000, an excluded deed type,
    one sale of several parcels. Any filter set = not a market sale; all three false = a market sale; any filter
    missing and none set = unknown (None). The dataset spells booleans as JSON booleans or the strings
    "true"/"false"."""
    seen_all = True
    for name in _SALE_FILTERS:
        v = row.get(name)
        if v is None or v == "":
            seen_all = False
            continue
        if v is True or str(v).strip().lower() == "true":
            return False
    return True if seen_all else None


def parcels_in_sale(row: dict) -> int | None:
    """How many parcels one deed sold together (Item 164): the County's ``num_parcels_sale`` ("5.0"), else 2 when
    ``is_multisale`` is set without a count, 1 when it is false, None when the row says neither."""
    n = row.get("num_parcels_sale")
    try:
        if n not in (None, ""):
            return max(1, int(float(n)))
    except (TypeError, ValueError):
        pass
    multi = row.get("is_multisale")
    if multi is None or multi == "":
        return None
    return 2 if multi is True or str(multi).strip().lower() == "true" else 1


def _zip5(value) -> str | None:
    """A five-digit ZIP from the parcel record ("60622", "60622-1234", 60622.0), else None."""
    if value is None:
        return None
    digits = str(value).split("-")[0].split(".")[0].strip()
    return digits.zfill(5) if digits.isdigit() and 3 <= len(digits) <= 5 and int(digits) > 0 else None


def _build_summary(
    parcel: dict,
    chars: dict | None,
    assessments: list[dict],
    sales: list[dict],
    tax_result: dict | None = None,
    *,
    geometry_facts: dict | None = None,
    building_fallbacks: dict | None = None,
    appeals_summary=None,
    parcel_flags=None,
    assessor_permits=None,
    data_gaps: list[str] | None = None,
    failed_calls: list[str] | None = None,
) -> PropertySummary:
    pin14 = parcel["pin14"]
    address = parcel.get("address")
    bldg_class = parcel.get("bldg_class")
    bldg_sqft = _safe_int(parcel.get("bldg_sqft"))
    land_sqft = _safe_int(parcel.get("land_sqft"))
    land_sqft_source = "gis" if land_sqft else None
    bldg_sqft_source = "gis" if bldg_sqft else None
    commercial_valuation_year: int | None = None

    bldg_class_description = None
    stories = None
    units = None
    commercial_units = None
    rooms = None
    bedrooms = None
    full_baths = None
    half_baths = None
    bldg_age = None
    year_built = None

    exterior_wall = None
    roof_type = None
    basement = None
    garage_size = None
    air_conditioning = None

    if chars:
        # NOTE: dataset x54s-btds column names — `char_apts` (not char_units),
        # `char_air` (not char_ac); there is no char_age or char_class_description.
        ccao_bldg = _safe_int(chars.get("char_bldg_sf"))
        if ccao_bldg:
            bldg_sqft = ccao_bldg
            bldg_sqft_source = "assessor"
        ccao_land = _safe_int(chars.get("char_land_sf"))
        if ccao_land:
            land_sqft = ccao_land
            land_sqft_source = "assessor"
        stories = _decode_stories(chars)
        units = _decode_units(chars)
        ncu = _safe_int(chars.get("char_ncu"))
        commercial_units = ncu if ncu is not None and ncu > 0 else None
        rooms = _safe_int(chars.get("char_rooms"))
        bedrooms = _safe_int(chars.get("char_beds"))
        full_baths = _safe_int(chars.get("char_fbath"))
        half_baths = _safe_int(chars.get("char_hbath"))
        year_built = _safe_int(chars.get("char_yrblt"))
        # Derive age from year built (dataset has no precomputed age column).
        if year_built:
            bldg_age = datetime.date.today().year - year_built
        exterior_wall = chars.get("char_ext_wall") or None
        roof_type = chars.get("char_roof_cnst") or None
        basement = chars.get("char_bsmt") or None
        garage_size = chars.get("char_gar1_size") or None
        air_conditioning = chars.get("char_air") or None

    assessment_history = []
    total_assessed_value = None
    for row in assessments:
        # Prefer the most FINAL value for each year: board (post-Board-of-Review
        # appeals — what taxes are actually computed on) > certified (post-
        # assessor review) > mailed (the initial notice; the only one present
        # for an in-progress year). The old mailed-first order silently ignored
        # every appeal reduction, overstating AV → implied market value for
        # exactly the parcels whose owners won a cut (2026-07-06 audit).
        rec = AssessmentRecord(
            year=_safe_int(row.get("year")),
            land=_safe_float(
                row.get("board_land")
                or row.get("certified_land")
                or row.get("mailed_land")
            ),
            building=_safe_float(
                row.get("board_bldg")
                or row.get("certified_bldg")
                or row.get("mailed_bldg")
            ),
            total=_safe_float(
                row.get("board_tot")
                or row.get("certified_tot")
                or row.get("mailed_tot")
            ),
        )
        # The CCAO's in-progress year (e.g. 2026) carries NULL value columns until
        # values are mailed, and Socrata omits NULL fields — so the latest row comes
        # back valueless (land/building/total all None). Skip it: every consumer
        # already filters null totals, but a phantom valueless record would still
        # pollute assessment_history (and the synthesizer context). See known-issues
        # "CCAO latest assessment year is VALUELESS until mailed".
        if rec.total is None and rec.land is None and rec.building is None:
            continue
        assessment_history.append(rec)
        if total_assessed_value is None and rec.total is not None:
            total_assessed_value = rec.total

    sales_history = []
    for row in sales:
        rec = SaleRecord(
            date=row.get("sale_date"),
            price=_safe_float(row.get("sale_price")),
            deed_type=row.get("deed_type"),
            arms_length=arms_length(row),
            parcels_in_sale=parcels_in_sale(row),
        )
        sales_history.append(rec)

    # Geometry-derived fill: assessor-stated area wins when present; the
    # polygon-computed area covers every class the assessor datasets don't
    # (commercial/multifamily/exempt/industrial — 0% before 2026-07-02).
    parcel_geometry = parcel.get("geometry")
    shared_outline_with = int((geometry_facts or {}).get("shared_outline_with") or 0)
    land_sqft, land_sqft_source = lot_area(land_sqft, land_sqft_source, geometry_facts)
    if geometry_facts and parcel_geometry is None:
        parcel_geometry = geometry_facts.get("parcel_geometry")

    # Building-fact fallbacks (condo unit chars → commercial valuation →
    # city footprints), applied ONLY into holes the assessor data left, with
    # per-field provenance so the UI/report can label non-assessor numbers.
    complex_bldg_sqft: int | None = None
    complex_member_pins: list[str] | None = None
    year_built_source = "assessor" if year_built else None
    stories_source = "assessor" if stories else None
    units_source = "assessor" if units else None
    energy_summary = None
    if building_fallbacks:
        condo = building_fallbacks.get("condo")
        if condo:
            if not bldg_sqft and condo.get("unit_sqft"):
                bldg_sqft = condo["unit_sqft"]
                bldg_sqft_source = "condo_unit"
            if not year_built and condo.get("year_built"):
                year_built = condo["year_built"]
                year_built_source = "assessor"  # CCAO condo dataset — same authority
                bldg_age = datetime.date.today().year - year_built
            if not bedrooms and condo.get("bedrooms"):
                bedrooms = condo["bedrooms"]
        commercial = building_fallbacks.get("commercial")
        if commercial:
            if not bldg_sqft and commercial.get("bldg_sqft"):
                bldg_sqft = commercial["bldg_sqft"]
                bldg_sqft_source = "commercial_valuation"
                commercial_valuation_year = commercial.get("valuation_year")
            # A member of a multi-PIN complex: the valuation total describes the
            # whole complex, so it is carried beside — never as — this parcel's area.
            if commercial.get("complex_bldg_sqft"):
                complex_bldg_sqft = commercial["complex_bldg_sqft"]
                complex_member_pins = commercial.get("member_pins")
            if not year_built and commercial.get("year_built"):
                year_built = commercial["year_built"]
                year_built_source = "commercial_valuation"
                commercial_valuation_year = commercial.get("valuation_year")
                bldg_age = datetime.date.today().year - year_built
            if not units and commercial.get("units"):
                # Filled only for single-PIN economic units (get_commercial_facts).
                units = commercial["units"]
                units_source = "commercial_valuation"
                commercial_valuation_year = commercial.get("valuation_year")
        energy = building_fallbacks.get("energy")
        if energy:
            from backend.models import EnergyBenchmark
            energy_summary = EnergyBenchmark(**energy)
            # Owner-reported GFA fills the ≥50k-sqft segment the assessor
            # datasets don't cover; footprints stay the last resort.
            # year_built is deliberately NOT merged: first live probe returned
            # 2000 for the 1894 Old Colony Building — the column is owner-typed
            # and materially wrong on exactly the historic buildings where the
            # year matters. It stays inside `energy` as owner-reported context.
            if not bldg_sqft and energy.get("gross_floor_area"):
                bldg_sqft = energy["gross_floor_area"]
                bldg_sqft_source = "energy_benchmark"
        footprint = building_fallbacks.get("footprint")
        if footprint:
            # A footprint larger than the lot belongs to a building that spans several
            # lots (the same strip-center problem as a multi-PIN valuation total) —
            # not this parcel's own area. 10% slack for polygon measurement error.
            spans_lots = bool(
                land_sqft and footprint.get("bldg_sqft") and footprint["bldg_sqft"] > land_sqft * _FOOTPRINT_SPAN_SLACK
            )
            if not bldg_sqft and footprint.get("bldg_sqft") and not spans_lots:
                bldg_sqft = footprint["bldg_sqft"]
                bldg_sqft_source = "footprint"
            if not year_built and footprint.get("year_built"):
                year_built = footprint["year_built"]
                year_built_source = "footprint"
                bldg_age = datetime.date.today().year - year_built
            if not stories and footprint.get("stories"):
                stories = float(footprint["stories"])
                stories_source = "footprint"

    # Exempt parcels (class "EX") carry zero assessed value / tax — a real,
    # decision-relevant fact (institutional ownership), not a data gap.
    # assessments[0] is the newest raw row — possibly the valueless in-progress
    # year filtered out of assessment_history above; its CLASS column is still
    # populated and current, which is all we read here.
    assessment_class = assessments[0].get("class") if assessments else None
    tax_exempt = any(
        (c or "").strip().upper().startswith("EX")
        for c in (bldg_class, assessment_class)
    )

    estimated_annual_tax = None
    tax_code = None
    tax_year = None
    tax_breakdown: list[TaxLineItem] = []
    tax_exemptions: list[TaxExemption] = []
    if tax_result:
        estimated_annual_tax = tax_result.get("tax_bill_total")
        tax_code = tax_result.get("tax_code")
        tax_year = tax_result.get("year")
        for item in tax_result.get("line_items", []):
            tax_breakdown.append(TaxLineItem(
                agency=item["agency"],
                rate=item["rate"],
                amount=item["amount"],
            ))
        for exe in tax_result.get("exemptions", []):
            tax_exemptions.append(TaxExemption(
                kind=exe["kind"],
                eav_reduction=exe["eav_reduction"],
            ))

    # Class-aware market value + effective rate — assessed value alone invites
    # the reader to divide by the wrong level (see assessment_level.py).
    assessment_level = assessment_level_for_class(bldg_class or assessment_class)

    # A token assessment ($1 common area, remnant of a divided lot) is not a value: keep the County's number
    # in its own field and give no assessed value, market value, tax or rate to divide (decision Item 46).
    prior_total = next((r.total for r in assessment_history[1:] if r.total is not None), None)
    nominal_assessment = not tax_exempt and is_nominal_assessment(
        total_assessed_value, bldg_class or assessment_class, prior_total=prior_total
    )
    nominal_assessed_value = total_assessed_value if nominal_assessment else None
    if nominal_assessment:
        total_assessed_value = None
        estimated_annual_tax = None
        tax_breakdown = []

    implied_market_value = None
    effective_tax_rate = None
    if not tax_exempt and not nominal_assessment and assessment_level:
        if total_assessed_value and total_assessed_value > 0:
            implied_market_value = round(total_assessed_value / assessment_level)
        # Effective rate is a SAME-YEAR fact: the PTAXSIM bill divided by that
        # bill year's own assessed value (av_clerk), not the newest assessment.
        # PTAXSIM lags 1-2 years, so pairing the bill with a post-reassessment
        # AV understated the rate materially in reassessment years (2026-07-06
        # audit). Falls back to the latest AV only when av_clerk is missing.
        av_for_rate = _safe_float(tax_result.get("assessed_value")) if tax_result else None
        rate_base = av_for_rate or total_assessed_value
        if estimated_annual_tax and estimated_annual_tax > 0 and rate_base and rate_base > 0:
            effective_tax_rate = round(
                estimated_annual_tax / (rate_base / assessment_level), 4
            )

    return PropertySummary(
        pin14=pin14,
        address=address,
        zip_code=_zip5(parcel.get("zip_code")),
        bldg_class=bldg_class,
        bldg_class_description=bldg_class_description,
        bldg_sqft=bldg_sqft,
        land_sqft=land_sqft,
        land_sqft_source=land_sqft_source,
        shared_outline_with=shared_outline_with or None,
        bldg_sqft_source=bldg_sqft_source,
        commercial_valuation_year=commercial_valuation_year,
        complex_bldg_sqft=complex_bldg_sqft if not bldg_sqft else None,
        complex_member_pins=complex_member_pins if not bldg_sqft else None,
        year_built_source=year_built_source,
        stories_source=stories_source,
        units_source=units_source,
        stories=stories,
        units=units,
        commercial_units=commercial_units,
        rooms=rooms,
        bedrooms=bedrooms,
        full_baths=full_baths,
        half_baths=half_baths,
        bldg_age=bldg_age,
        year_built=year_built,
        exterior_wall=exterior_wall,
        roof_type=roof_type,
        basement=basement,
        garage_size=garage_size,
        air_conditioning=air_conditioning,
        tax_exempt=tax_exempt,
        total_assessed_value=total_assessed_value,
        nominal_assessment=nominal_assessment,
        nominal_assessed_value=nominal_assessed_value,
        estimated_annual_tax=estimated_annual_tax,
        assessment_level=assessment_level,
        implied_market_value=implied_market_value,
        effective_tax_rate=effective_tax_rate,
        tax_year=tax_year,
        tax_code=tax_code,
        tax_breakdown=tax_breakdown,
        tax_exemptions=tax_exemptions,
        appeals=appeals_summary,
        flags=parcel_flags,
        assessor_permits=assessor_permits,
        energy=energy_summary,
        assessment_history=assessment_history,
        sales_history=sales_history,
        parcel_geometry=parcel_geometry,
        data_gaps=data_gaps or [],
        failed_calls=failed_calls or [],
    )
