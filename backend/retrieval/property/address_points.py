"""Authoritative address→PIN resolution via Cook County Address Points (78yw-iddh).

This dataset is the system-of-record map from a street address to its parcel's
14-digit PIN (plus the parcel's lat/long). It is served from the Cook County
Socrata portal and is **independent of the broken GIS spatial index**, so it
resolves correctly throughout the GIS outage — the property that closes R7.

Contract: return a PIN only on a *unique, confident* match. No match, an
unparseable address, or a multi-match (≥2 distinct PINs for the same address
components) all return None so the caller falls through to the degraded path —
we never pick a parcel arbitrarily (truth-model §5 fallback rule, INV-3).
Those are *checked* misses and are cached. A query that fails RAISES and caches
nothing (Item 174): the resolver records the address check as failed, so the
Profile can say it couldn't check the address instead of looking like an
ordinary approximate match.
"""

import logging
import re

import httpx

from backend.config import get_settings
from backend.retrieval.buildings import parse_chicago_address
from backend.retrieval.cache import TTLCache
from backend.retrieval.socrata import socrata_get

log = logging.getLogger(__name__)

# Addresses are stable; a long TTL keeps the resolver cheap on the request path.
_cache = TTLCache(ttl_seconds=86400, maxsize=2048, name="address_points")
_NOT_FOUND = object()

# 78yw-iddh stores the predirectional as the spelled-out word (e.g. "WEST"),
# while parse_chicago_address yields the single letter ("W"). Match either form
# so the query is robust to mixed encodings but still direction-constrained.
_DIRECTION_WORD = {"N": "NORTH", "S": "SOUTH", "E": "EAST", "W": "WEST"}

# A Cook County PIN is exactly 14 digits. Chicago Address Points holds 582k
# well-formed PINs and 7 corrupt ones (12–15 digits, verified 2026-07-07) —
# anything else is treated as no-match, never repaired by padding.
_PIN14_RE = re.compile(r"\d{14}")


async def _query_address_points(parsed: dict, *, client: httpx.AsyncClient | None = None) -> list[dict]:
    """The Address Points rows (pin, lat, long) for a parsed Chicago address. Raises on
    a query error so each caller decides how to degrade."""
    settings = get_settings()
    # Columns confirmed against the live 78yw-iddh schema: add_number, st_predir
    # (spelled-out word, e.g. "WEST"), st_name (no suffix), pin, lat, long (note:
    # `long`, not `lon`). inc_muni scopes the match to Chicago — the dataset is
    # county-wide, and an unscoped number+direction+street match collides with
    # suburban rows (1401 W 19th St also exists in Maywood/Berwyn): at best a
    # false multi-match fall-through, at worst a unique *suburban* parcel
    # returned as this Chicago address's identity.
    number, direction, name = parsed["number"], parsed["direction"], parsed["name"]
    dir_word = _DIRECTION_WORD.get(direction, direction)
    params = {
        "$where": (
            f"add_number='{number}' "
            f"AND upper(st_predir) in ('{direction}','{dir_word}') "
            f"AND upper(st_name)='{name.upper()}' "
            "AND inc_muni='Chicago'"
        ),
        "$select": "pin,lat,long",
        "$limit": settings.limit_address_points,
    }
    return await socrata_get(
        settings.dataset_address_points,
        params,
        client=client,
        base_url=settings.cook_county_socrata_base,
        app_token=settings.cook_county_socrata_token or None,
    )


def _distinct_pins(rows: list[dict]) -> set[str]:
    """Distinct WELL-FORMED PINs in Address Points rows. A Cook County PIN is exactly
    14 digits; the dataset carries a handful of corrupt rows (13/15-digit PINs, e.g.
    1620 N Orchard, 1401-11 W 19th, found 2026-07-07) and zfill alone would left-pad a
    short one into a *different, nonexistent* PIN served as authoritative identity.
    Malformed PINs are dropped, never repaired."""
    pins = {
        cleaned
        for r in rows
        if _PIN14_RE.fullmatch(cleaned := str(r.get("pin", "")).replace("-", ""))
    }
    pins.discard("00000000000000")
    return pins


async def address_point_pins(address: str, *, client: httpx.AsyncClient | None = None) -> list[str]:
    """EVERY distinct well-formed PIN Address Points holds for this address (sorted),
    not just a unique one: lets the Profile say "this address maps to N parcels".
    Empty on no match, an unparseable address or a query error."""
    parsed = parse_chicago_address(address)
    if not parsed:
        return []
    key = f"addr_pins:{parsed['number']}:{parsed['direction']}:{parsed['name']}"
    cached = _cache.get(key)
    if cached is not None:
        return list(cached) if cached is not _NOT_FOUND else []
    try:
        pins = sorted(_distinct_pins(await _query_address_points(parsed, client=client)))
    except Exception as exc:
        log.warning("Address-point candidate lookup failed for %r: %s", address, exc)
        return []
    _cache.set(key, pins or _NOT_FOUND)
    return pins


# An ordinance's legal description can name a range of thousands of numbers; Address Points holds
# one row per address point, so the cap is a safety net, not a tuning knob.
_RANGE_LIMIT = 5000


async def pins_in_range(
    *, direction: str, names: list[str], types: list[str], lo: int, hi: int, side: str = "both",
    client: httpx.AsyncClient | None = None,
) -> list[dict]:
    """Every well-formed parcel with an address point on one block-range of one street:
    ``[{pin, lat, lon, number, name}]`` (one row per distinct PIN, lowest number kept).

    ``names`` are the spellings to try for the street ("FIFTH", "5TH"); ``types`` the street
    type forms ("AVE", "AVENUE"). ``side`` is "odd", "even" or "both" (WS1 parity rule).
    Chicago only (the dataset is county-wide). Raises on a query error: the daily sync records
    that as a failed check rather than as "no parcels".
    """
    settings = get_settings()
    dir_word = _DIRECTION_WORD.get(direction, direction)

    def quoted(values: list[str]) -> str:
        return ",".join("'" + v.replace("'", "''").upper() + "'" for v in values)

    params = {
        "$where": (
            "inc_muni='Chicago' "
            f"AND upper(st_predir) in ('{direction}','{dir_word}') "
            f"AND upper(st_name) in ({quoted(names)}) "
            f"AND upper(st_postyp) in ({quoted(types)}) "
            f"AND add_number::number between {int(lo)} and {int(hi)}"
        ),
        "$select": "pin,lat,long,add_number,st_name",
        "$limit": _RANGE_LIMIT,
    }
    rows = await socrata_get(
        settings.dataset_address_points, params, client=client,
        base_url=settings.cook_county_socrata_base, app_token=settings.cook_county_socrata_token or None,
    )
    out: dict[str, dict] = {}
    for r in rows or []:
        try:
            number = int(str(r.get("add_number", "")).strip())
        except (TypeError, ValueError):
            continue
        if side == "odd" and number % 2 == 0 or side == "even" and number % 2 == 1:
            continue
        pin = str(r.get("pin", "")).replace("-", "")
        if not _PIN14_RE.fullmatch(pin) or pin == "00000000000000":
            continue
        try:
            lat, lon = float(r["lat"]), float(r["long"])
        except (KeyError, TypeError, ValueError):
            lat = lon = None
        row = {"pin": pin, "lat": lat, "lon": lon, "number": number, "name": str(r.get("st_name", "")).upper()}
        if pin not in out or number < out[pin]["number"]:
            out[pin] = row
    return sorted(out.values(), key=lambda x: x["pin"])


async def address_to_pin(
    address: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> dict | None:
    """Resolve an address to its authoritative parcel via Address Points (78yw-iddh).

    Returns {"pin14", "lat", "lon", "address"} on a unique confident match,
    else None (no match, unparseable, multi-match): checked misses, cached a day.
    A query error raises and caches nothing (Item 174).
    """
    parsed = parse_chicago_address(address)
    if not parsed:
        return None

    number = parsed["number"]
    direction = parsed["direction"]
    name = parsed["name"]

    key = f"addr_pin:{number}:{direction}:{name}"
    cached = _cache.get(key)
    if cached is _NOT_FOUND:
        return None
    if cached is not None:
        return cached

    try:
        rows = await _query_address_points(parsed, client=client)
    except Exception as exc:
        # Raise: None here read as "no Address Points match" and the Profile fell back to the geocoder as an
        # ordinary approximate match (PRD §12 #5).
        log.warning("Address-point lookup failed for %r: %s", address, exc)
        raise

    if not rows:
        _cache.set(key, _NOT_FOUND)
        return None

    # A confident match is a single distinct WELL-FORMED PIN (see _distinct_pins).
    distinct_pins = _distinct_pins(rows)
    if len(distinct_pins) != 1:
        log.info(
            "Address-point multi/zero-match for %r (%d distinct PINs) — not confident",
            address, len(distinct_pins),
        )
        _cache.set(key, _NOT_FOUND)
        return None

    row = rows[0]
    pin14 = distinct_pins.pop()
    try:
        lat = float(row["lat"])
        lon = float(row["long"])
    except (KeyError, TypeError, ValueError):
        # Authoritative PIN but no usable point — let the caller geocode for coords.
        _cache.set(key, _NOT_FOUND)
        return None

    result = {"pin14": pin14, "lat": lat, "lon": lon, "address": address}
    _cache.set(key, result)
    return result


_ORDINAL_RE = re.compile(r"^(\d+)(ST|ND|RD|TH)$")


def _format_display_address(raw: str) -> str:
    """Format an ALL-CAPS Address Points address for display.

    "642 W BELDEN AVE" → "642 W Belden Ave"; keeps single-letter directionals
    uppercase and lowercases ordinal suffixes ("63RD" → "63rd").
    """
    words = []
    for w in raw.split():
        m = _ORDINAL_RE.match(w)
        if m:
            words.append(f"{m.group(1)}{m.group(2).lower()}")
        elif len(w) == 1 or w.isdigit():
            words.append(w)
        else:
            words.append(w.capitalize())
    return " ".join(words)


async def pin_to_address(
    pin: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> str | None:
    """Reverse lookup: 14-digit PIN → display address via Address Points.

    Display-only — never used for coordinate or identity resolution (the parcel
    centroid stays Parcel Universe per truth-model §5). A parcel may carry
    several address points (corner/multi-address buildings); the lowest house
    number is returned for determinism. Returns None on no match or any error.
    """
    key = f"pin_addr:{pin}"
    cached = _cache.get(key)
    if cached is _NOT_FOUND:
        return None
    if cached is not None:
        return cached

    settings = get_settings()
    params = {
        "$where": f"pin='{pin}'",
        "$select": "cmpaddabrv",
        "$order": "addrnocom",
        "$limit": 1,
    }
    try:
        rows = await socrata_get(
            settings.dataset_address_points,
            params,
            client=client,
            base_url=settings.cook_county_socrata_base,
            app_token=settings.cook_county_socrata_token or None,
        )
    except Exception as exc:
        log.warning("Address-point reverse lookup failed for pin %s: %s", pin, exc)
        return None

    raw = (rows[0].get("cmpaddabrv") or "").strip() if rows else ""
    if not raw:
        _cache.set(key, _NOT_FOUND)
        return None

    result = _format_display_address(raw)
    _cache.set(key, result)
    return result


# A parcel can carry several address points (corner lots, multi-address buildings);
# fetch enough to check them all without scanning the whole dataset.
_REVERSE_MATCH_LIMIT = 50


async def parcel_address_matches(
    pin14: str,
    address: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> bool:
    """True iff ``pin14``'s own Address Points address round-trips to ``address``.

    The gate that keeps a *fallback/nearest-centroid* PIN from being surfaced as
    confirmed identity. A parcel is accepted as the subject only when one of its
    address points matches the input on **house number, directional, street name,
    and side-of-street parity**. The neighbour parcels the nearest-centroid grabs
    (470 vs 481 W Deming; 2401/2403 vs 2400 N Milwaukee) all fail and stay
    withheld; an exact round-trip (642 W Belden) passes. A query error RAISES
    (Item 174): the caller withholds the PIN and says the check couldn't run,
    never "the address doesn't match". See 2026-06-21_resolver-investigation.md.
    """
    parsed = parse_chicago_address(address)
    if not parsed:
        return False
    try:
        in_number = int(parsed["number"])
    except (KeyError, TypeError, ValueError):
        return False
    in_direction = parsed["direction"]
    in_name = parsed["name"].upper()
    dir_word = _DIRECTION_WORD.get(in_direction, in_direction)

    settings = get_settings()
    params = {
        "$where": f"pin='{pin14}'",
        "$select": "add_number,st_predir,st_name",
        "$limit": _REVERSE_MATCH_LIMIT,
    }
    try:
        rows = await socrata_get(
            settings.dataset_address_points,
            params,
            client=client,
            base_url=settings.cook_county_socrata_base,
            app_token=settings.cook_county_socrata_token or None,
        )
    except Exception as exc:
        log.warning("Parcel address round-trip lookup failed for pin %s: %s", pin14, exc)
        raise

    for r in rows or []:
        try:
            r_number = int(str(r.get("add_number", "")).strip())
        except (TypeError, ValueError):
            continue
        r_dir = str(r.get("st_predir", "")).strip().upper()
        r_name = str(r.get("st_name", "")).strip().upper()
        if r_name != in_name:
            continue
        if r_dir not in (in_direction, dir_word):
            continue
        if r_number % 2 != in_number % 2:  # opposite side of the street
            continue
        if r_number == in_number:          # exact house-number round-trip
            return True
    return False
