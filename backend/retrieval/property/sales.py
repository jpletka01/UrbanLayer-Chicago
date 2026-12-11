"""CCAO parcel sales history by PIN."""

import asyncio
import logging
import math
from statistics import median
from typing import Any

import httpx

from backend.config import get_settings
from backend.retrieval.cache import TTLCache
from backend.retrieval.socrata import socrata_get
from backend.retrieval.utils import MI_PER_DEG_LAT, cutoff_iso

log = logging.getLogger(__name__)

_cache = TTLCache(ttl_seconds=86400, maxsize=256, name="property_sales")
_comps_cache = TTLCache(ttl_seconds=3600, maxsize=128, name="comparable_sales")
_NOT_FOUND = object()
# How many of the nearest parcels' sales are asked for (the Parcel Universe query returns the nearest 100).
_SALES_PINS = 100


async def get_sales(
    pin14: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]]:
    """Fetch sales history for a PIN (most recent 10 sales)."""
    key = f"sales:{pin14}"
    cached = _cache.get(key)
    if cached is _NOT_FOUND:
        return []
    if cached is not None:
        return cached

    settings = get_settings()
    params = {
        "pin": pin14,
        "$order": "sale_date DESC",
        "$limit": settings.limit_ccao_sales,
    }
    try:
        result = await socrata_get(
            settings.dataset_ccao_sales,
            params,
            client=client,
            base_url=settings.cook_county_socrata_base,
            app_token=settings.cook_county_socrata_token or None,
        )
        _cache.set(key, result)
        return result
    except Exception as exc:
        # Raise, and cache nothing: a failed call is not "no sales on record" (WS6 M7).
        log.warning("CCAO sales failed for PIN %s: %s", pin14, exc)
        raise


def _normalize_pin(pin: str) -> str:
    return pin.replace("-", "").strip()


# Condominium unit classes: residential (2-99), rental (3-99) and commercial (5-99) condominium units.
CONDO_UNIT_CLASSES = ("299", "399", "599")


def is_unit_pin(pin: str | None, class_code: str | None = None) -> bool:
    """True for a condominium unit's PIN: the Assessor numbers a building's units from 1001 in the PIN's last four
    digits (a whole lot ends 0000; 8001 up are leaseholds, still whole buildings), or classes it 299/399/599.

    Measured 2026-12-10 (Item 173): within 0.6 mi of 642 W Belden all 11,059 suffix-1xxx PINs were class 299 or
    205 and no 0000 PIN was 299; near 1601 N Milwaukee all 153 were 599 and the eight 8xxx PINs were 590/597
    leaseholds. Either signal alone marks a unit."""
    digits = _normalize_pin(pin or "")
    if len(digits) == 14 and digits.isdigit() and "1" <= digits[10] <= "7":
        return True
    return (class_code or "").strip() in CONDO_UNIT_CLASSES


def subject_is_whole_lot(pin: str | None, bldg_class: str | None) -> bool:
    """A subject that is a whole lot (a house, a building, vacant land), not one condominium unit: its comps
    leave unit PINs out (Item 173). A unit subject keeps today's class-family comps."""
    return not is_unit_pin(pin, bldg_class)


# Separate deeds recorded together: same day, same buyer, document numbers at most this far apart (Item 176).
ASSEMBLAGE_DOC_GAP = 5


_ENTITY_SUFFIXES = {"LLC", "INC", "CORP", "LP", "LLP", "LTD"}


def _buyer_key(name: str | None) -> str:
    """A buyer's name for grouping only: upper case, letters and digits, cut at the first comma (", AN ILLINOIS
    LIMITED LIABILITY COMPANY"), a trailing company suffix dropped ("NM STORES LLC" = "NM Stores, LLC"). Never
    returned or logged."""
    head = (name or "").split(",")[0].upper()
    words = "".join(ch if ch.isalnum() else " " for ch in head).split()
    while words and words[-1] in _ENTITY_SUFFIXES:
        words.pop()
    return " ".join(words)


def _doc_number(doc_no: str | None) -> int | None:
    digits = "".join(ch for ch in str(doc_no or "") if ch.isdigit())
    return int(digits) if digits else None


def group_assemblages(comps: list[dict]) -> tuple[list[dict], int]:
    """One buyer buying neighboring parcels on one day records one deed per parcel, each with a share of the price.
    The County flags none of them as a multi-parcel sale (each deed names one parcel), so they read as several comps
    whose odd prices are allocations ($1,144,444 + $2,225,309 + $1,780,247 near 1601 N Milwaukee, documents
    2607227001-003, 2026-03-05). Merge such deeds into one comp: the summed price, the summed land area (only when
    every parcel's is known), ``parcels_in_sale`` and ``parcel_pins``. Grouped by sale day + buyer, chained by
    document number within ``ASSEMBLAGE_DOC_GAP`` so a common trustee buying unrelated lots the same day stays apart.
    Returns the comps (each group at its first member's place) and how many groups were merged. Each comp's private
    ``_buyer`` / ``_doc`` keys are removed."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for c in comps:
        buyer, doc = c.get("_buyer") or "", c.get("_doc")
        if buyer and doc is not None and c.get("sale_date"):
            groups.setdefault((str(c["sale_date"])[:10], buyer), []).append(c)

    merged_into: dict[int, list[dict]] = {}  # id(first member) -> members
    absorbed: set[int] = set()
    for members in groups.values():
        if len(members) < 2:
            continue
        members.sort(key=lambda c: c["_doc"])
        chain = [members[0]]
        for c in members[1:] + [None]:
            if c is not None and c["_doc"] - chain[-1]["_doc"] <= ASSEMBLAGE_DOC_GAP:
                chain.append(c)
                continue
            if len(chain) >= 2:
                first = min(chain, key=comps.index)
                merged_into[id(first)] = chain
                absorbed.update(id(m) for m in chain if m is not first)
            if c is not None:
                chain = [c]

    out: list[dict] = []
    for c in comps:
        if id(c) in absorbed:
            continue
        chain = merged_into.get(id(c))
        if chain:
            c = _merge_assemblage(c, chain)
        c.pop("_buyer", None)
        c.pop("_doc", None)
        out.append(c)
    return out, len(merged_into)


def _merge_assemblage(first: dict, chain: list[dict]) -> dict:
    price = sum(m["sale_price"] for m in chain)
    lands = [m.get("land_sqft") for m in chain]
    land = sum(lands) if all(lands) else None
    bldgs = [m.get("bldg_sqft") for m in chain]
    bldg = sum(bldgs) if all(b is not None for b in bldgs) else None
    dists = [m["distance_mi"] for m in chain if m.get("distance_mi") is not None]
    types = {m.get("sale_type") for m in chain}
    merged = dict(first)
    merged.update({
        "sale_price": price,
        "land_sqft": land,
        "bldg_sqft": bldg,
        "price_per_land_sqft": round(price / land, 2) if land else None,
        "price_per_bldg_sqft": round(price / bldg, 2) if bldg else None,
        "sale_type": types.pop() if len(types) == 1 else None,
        "distance_mi": min(dists) if dists else first.get("distance_mi"),
        "parcels_in_sale": len(chain),
        "parcel_pins": [m["pin"] for m in chain],
    })
    return merged


def _distance_order_expr(lat: float, lon: float) -> str:
    """Nearest-first ``$order`` for Parcel Universe rows (squared planar distance; lon is negative in Chicago)."""
    return f"(lat-{lat})*(lat-{lat})+(lon-({lon}))*(lon-({lon}))"


def _haversine_mi(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 3958.8
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(dlon / 2) ** 2
    )
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _deg_to_mi(radius_deg: float) -> float:
    """Latitude-degree radius → miles (shared MI_PER_DEG_LAT scale)."""
    return round(radius_deg * MI_PER_DEG_LAT, 2)


async def nearby_comparable_sales(
    lat: float,
    lon: float,
    class_prefix: str,
    *,
    years: int | None = None,
    radius_deg: float | None = None,
    limit: int | None = None,
    whole_lots: bool = False,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Comparable sales with progressive widening.

    Tries same-class @ base radius/window, then widens radius, then extends the
    window, returning the first non-empty tier with a ``basis`` label so the
    report can disclose comparability. Returns {"summary": {...}, "sales": [...]}.

    ``whole_lots`` (a subject that is a whole lot, not a condominium unit: ``subject_is_whole_lot``) leaves
    condominium unit PINs out, so a building's comps are buildings, never a $455,000 unit beside a $1,175,000
    building (Item 173). The summary says so (``comp_units_excluded``) and n counts only what is kept.
    """
    settings = get_settings()
    base_years = years or settings.comparable_sales_years
    base_radius = radius_deg or settings.comparable_sales_radius_deg
    limit = limit or settings.limit_comparable_sales

    key = f"comps:{round(lat, 4)}:{round(lon, 4)}:{class_prefix}:{base_years}:{'whole' if whole_lots else 'any'}"
    cached = _comps_cache.get(key)
    if cached is not None:
        return cached

    # Escalating (radius, window) tiers — stop at the first that yields comps.
    tiers = [
        (base_radius, base_years),
        (base_radius * 2, base_years),
        (base_radius * 2, base_years + 2),
    ]
    result: dict[str, Any] = {"summary": {}, "sales": []}
    for tier_i, (rad, yrs) in enumerate(tiers):
        result = await _query_comps(lat, lon, class_prefix, yrs, rad, limit, client, whole_lots=whole_lots)
        if result["sales"]:
            result["summary"]["comp_radius_mi"] = _deg_to_mi(rad)
            result["summary"]["comp_window_years"] = yrs
            result["summary"]["comp_widened"] = tier_i > 0
            result["summary"]["comp_units_excluded"] = whole_lots
            kind = "whole-lot sales" if whole_lots else "sales"
            result["summary"]["comp_basis"] = (
                f"Class {class_prefix}xx {kind} within {_deg_to_mi(rad)} mi, last {yrs} yr "
                f"(n={len(result['sales'])})"
            )
            if merged := result["summary"].get("comp_assemblages"):
                # Item 176: said, so a reader doesn't count the deeds back up.
                result["summary"]["comp_basis"] += (
                    "; 1 purchase of several parcels on separate deeds counted once" if merged == 1
                    else f"; {merged} purchases of several parcels on separate deeds each counted once")
            break

    _comps_cache.set(key, result)
    return result


async def _query_comps(
    lat: float,
    lon: float,
    class_prefix: str,
    years: int,
    radius_deg: float,
    limit: int,
    client: httpx.AsyncClient | None,
    *,
    whole_lots: bool = False,
) -> dict[str, Any]:
    """Single-pass 3-hop comparable sales query (Parcel Universe → Sales → Characteristics)."""
    settings = get_settings()
    try:
        # Hop 1: Nearby PINs from Parcel Universe. Longitude degrees shrink by
        # cos(lat) (~0.74 at Chicago), so the east-west delta is scaled to keep
        # the box square in ground miles; comps are then haversine-filtered to
        # the disclosed radius below (a bbox corner is √2 × the radius out).
        dlon = radius_deg / math.cos(math.radians(lat))
        parcel_where = (
            f"lat between '{lat - radius_deg}' and '{lat + radius_deg}' "
            f"AND lon between '{lon - dlon}' and '{lon + dlon}' "
            f"AND class LIKE '{class_prefix}%'"
        )
        if whole_lots:
            # Spend the 100 rows on whole lots: unit PINs were 79% of a Lincoln Park box (Item 173).
            parcel_where += " AND class NOT IN (" + ",".join(f"'{c}'" for c in CONDO_UNIT_CLASSES) + ")"
        parcels = await socrata_get(
            settings.dataset_ccao_parcels,
            {
                "$where": parcel_where,
                "$select": "pin,class,lat,lon",
                # Nearest first: an unordered 100 of the box's 2,800 rows (then a set's random 50) made the comps
                # a different handful on every process (Item 173).
                "$order": _distance_order_expr(lat, lon),
                "$limit": 100,
            },
            client=client,
            base_url=settings.cook_county_socrata_base,
            app_token=settings.cook_county_socrata_token or None,
        )
        if whole_lots:
            parcels = [p for p in parcels if not is_unit_pin(p.get("pin"), p.get("class"))]
        if not parcels:
            return {"summary": {}, "sales": []}

        pin_list = list(dict.fromkeys(p["pin"] for p in parcels if p.get("pin")))
        pin_coords = {
            _normalize_pin(p["pin"]): (float(p.get("lat", 0)), float(p.get("lon", 0)))
            for p in parcels
            if p.get("pin")
        }

        # Hop 2: Sales for those PINs (arm's-length only)
        pin_in = ",".join(f"'{p}'" for p in pin_list[:_SALES_PINS])
        sales_where = (
            f"pin IN ({pin_in}) "
            f"AND sale_date > '{cutoff_iso(years * 365)}' "
            f"AND sale_filter_less_than_10k = 'false' "
            f"AND sale_filter_deed_type = 'false' "
            f"AND is_multisale = 'false'"
        )
        sales_task = socrata_get(
            settings.dataset_ccao_sales,
            {
                "$where": sales_where,
                "$select": "pin,sale_date,sale_price,deed_type,class,buyer_name,doc_no",
                "$order": "sale_date DESC",
                "$limit": limit * 3,
            },
            client=client,
            base_url=settings.cook_county_socrata_base,
            app_token=settings.cook_county_socrata_token or None,
        )

        # Hop 3 (parallel with hop 2): Characteristics for all PINs
        normalized_pins = [_normalize_pin(p) for p in pin_list[:_SALES_PINS]]
        chars_in = ",".join(f"'{p}'" for p in normalized_pins)
        chars_task = socrata_get(
            settings.dataset_ccao_characteristics,
            {
                "$where": f"pin IN ({chars_in})",
                "$select": "pin,char_land_sf,char_bldg_sf",
                "$limit": 100,
            },
            client=client,
            base_url=settings.cook_county_socrata_base,
            app_token=settings.cook_county_socrata_token or None,
        )

        sales_raw, chars_raw = await asyncio.gather(sales_task, chars_task)

        # The characteristics dataset has multiple rows per PIN (cards/years), and
        # many rows null out char_land_sf/char_bldg_sf. Keep the most *complete*
        # row per PIN — (has land, has building) as a lexicographic score — so we
        # recover every dimension the dataset actually has instead of whichever
        # row sorts first. (The previous branch logic kept a land-only row over a
        # later land+building row, silently dropping the building sqft.)
        def _completeness(c: dict) -> tuple[bool, bool]:
            return (bool(c.get("char_land_sf")), bool(c.get("char_bldg_sf")))

        chars_by_pin: dict[str, dict] = {}
        for c in chars_raw:
            np = _normalize_pin(c.get("pin", ""))
            prev = chars_by_pin.get(np)
            if prev is None or _completeness(c) > _completeness(prev):
                chars_by_pin[np] = c

        # Merge and build ComparableSale-shaped dicts
        seen_pins: set[str] = set()
        comps: list[dict] = []
        for s in sales_raw:
            pin = s.get("pin", "")
            if pin in seen_pins:
                continue
            seen_pins.add(pin)
            # The sale's own class can differ from today's parcel class (a building converted to condominiums).
            if whole_lots and is_unit_pin(pin, s.get("class")):
                continue

            price = float(s["sale_price"]) if s.get("sale_price") else None
            # A comp without a price contributes nothing to any valuation stat
            # but would still inflate sales_volume (the "n=" the report
            # discloses) — drop it.
            if price is None:
                continue
            norm_pin = _normalize_pin(pin)
            chars = chars_by_pin.get(norm_pin, {})
            land_sf = int(float(chars["char_land_sf"])) if chars.get("char_land_sf") else None
            bldg_sf = int(float(chars["char_bldg_sf"])) if chars.get("char_bldg_sf") else None

            # Three-state: the characteristics dataset is residential-only, so a
            # missing building sqft means UNKNOWN improvement status — it must
            # not be conflated with a vacant-land sale (the old `(bldg_sf or 0)
            # == 0` labeled most non-residential comps "LAND").
            if bldg_sf is None:
                sale_type = None
            elif bldg_sf == 0:
                sale_type = "LAND"
            else:
                sale_type = "LAND AND BUILDING"

            coords = pin_coords.get(norm_pin, (0, 0))
            dist = _haversine_mi(lat, lon, coords[0], coords[1]) if coords[0] else None
            # The comp_basis line discloses "within X mi" — enforce it. Comps
            # with unknown coordinates are kept (distance shows as null).
            if dist is not None and dist > radius_deg * MI_PER_DEG_LAT:
                continue

            comp: dict[str, Any] = {
                "pin": pin,
                "sale_date": s.get("sale_date"),
                "sale_price": price,
                "class_code": s.get("class"),
                "land_sqft": land_sf,
                "bldg_sqft": bldg_sf,
                "price_per_land_sqft": round(price / land_sf, 2) if price and land_sf else None,
                "price_per_bldg_sqft": round(price / bldg_sf, 2) if price and bldg_sf else None,
                "deed_type": s.get("deed_type"),
                "sale_type": sale_type,
                "distance_mi": round(dist, 2) if dist is not None else None,
                "lat": coords[0] if coords[0] else None,
                "lon": coords[1] if coords[1] else None,
                # Grouping only (group_assemblages removes them): never returned.
                "_buyer": _buyer_key(s.get("buyer_name")),
                "_doc": _doc_number(s.get("doc_no")),
            }
            comps.append(comp)

        # Separate deeds of one purchase count once (Item 176); then the limit, so n counts transactions.
        comps, merged = group_assemblages(comps)
        comps = comps[:limit]

        # Summary statistics
        prices = [c["sale_price"] for c in comps if c["sale_price"]]
        ppl = [c["price_per_land_sqft"] for c in comps if c["price_per_land_sqft"]]
        ppb = [c["price_per_bldg_sqft"] for c in comps if c["price_per_bldg_sqft"]]

        summary: dict[str, Any] = {
            "median_sale_price": round(median(prices), 0) if prices else None,
            "median_price_per_land_sqft": round(median(ppl), 2) if ppl else None,
            "median_price_per_bldg_sqft": round(median(ppb), 2) if ppb else None,
            "price_range_min": min(prices) if prices else None,
            "price_range_max": max(prices) if prices else None,
            "sales_volume": len(comps),
            "comp_assemblages": merged,
        }

        return {"summary": summary, "sales": comps}

    except Exception as exc:
        # Raise: an empty result here meant "no comps nearby" to the caller, which cached it for an hour and
        # showed the market module as absent. The callers already turn an exception into "comparable sales"
        # in partial_failures (WS6 M7).
        log.warning("Comparable sales failed for (%s, %s): %s", lat, lon, exc)
        raise
