"""``screen_parcels``: 1-10 addresses at a time, each to its parcel, zoning district and lot area (PRD §5; Item 151).

Per address, the functions behind the Profile's first screen (``/api/scorecard/first``, Item 82, about 2 s cold):
the resolution (shared with ``find_parcel``, so the same candidates and identity status), the zoning district at
the point (``lookup_zoning``) with its Title 17 row, and for a PIN-resolved lot ``first_lot_facts`` (County
characteristics and assessments plus the local PTAXSIM outline). The unit yield is the Profile's own
``max_units_by_lot_area``. Addresses run 3 at a time; one that fails is its own row, never the whole call's.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict

from fastapi import HTTPException

from backend import inflight
from backend.connector import facts as F
from backend.connector.envelope import MAX_CHARS, Envelope, Fact, Identity, ScreenRow, Source, Warning
from backend.connector.find_parcel import BadInput
from backend.connector.find_parcel import envelope_for as identity_envelope
from backend.connector.limits import SCREEN_PER_CALL

log = logging.getLogger(__name__)

ROWS_AT_ONCE = 3
ROW_CANDIDATES = 10
_ZONING = Source(label="City of Chicago GIS: Zoning districts (layer 1)",
                 url="https://gisapps.chicago.gov/arcgis/rest/services/ExternalApps/Zoning/MapServer/1")
_LAND_SOURCE = {"assessor": ("cook.assessor.characteristics", "record"), "geometry": ("cook.ptaxsim", "calculation")}


def clean_addresses(addresses) -> list[str]:
    if not isinstance(addresses, list) or not addresses:
        raise BadInput(f"addresses is a list of 1 to {SCREEN_PER_CALL} Chicago addresses.")
    if len(addresses) > SCREEN_PER_CALL:
        raise BadInput(f"screen_parcels takes at most {SCREEN_PER_CALL} addresses a call; this list has "
                       f"{len(addresses)}. Split it into calls of {SCREEN_PER_CALL}.")
    out = []
    for a in addresses:
        a = str(a or "").strip()
        if not a or len(a) > 200:
            raise BadInput("Each address must be 1 to 200 characters.")
        out.append(a)
    return out


def _cut(ident: Identity, n: int) -> Identity:
    """At most ``n`` candidates, the resolved PIN first among them."""
    if len(ident.candidates) <= n:
        return ident
    keep = [c for c in ident.candidates if c == ident.pin][:1]
    return ident.model_copy(update={"candidates": keep + [c for c in ident.candidates if c not in keep][:n - len(keep)]})


async def _row(index: int, address: str, sem: asyncio.Semaphore) -> tuple[ScreenRow, list[Source]]:
    from backend import main
    from backend.resolution import build_resolution
    from backend.retrieval.property import first_lot_facts
    from backend.retrieval.zoning import lookup_zoning
    from backend.retrieval.zoning_definitions import get_zone_definition, max_units_by_lot_area

    async with sem:
        cand_task = await main._address_candidates(address, None, None, None)
        try:
            rl = await inflight.shared(("resolve", address, None, None, None),
                                       lambda: main._resolve_location(address, None, None, None))
            main._require_chicago(rl)
        except HTTPException as exc:
            if cand_task is not None:
                cand_task.cancel()
                await asyncio.gather(cand_task, return_exceptions=True)
            reason = ("Outside Chicago; UrbanLayer covers Chicago parcels only." if "outside Chicago" in str(exc.detail)
                      else "No parcel or location was found for this address.")
            return ScreenRow(index=index, address=address, status="not_found", identity=Identity(status="not_found"),
                             facts=[Fact(kind="unknown", id="parcel.pin", reason=reason)],
                             warnings=[Warning(code="not_found", must_say=reason)]), []
        lot_coro = first_lot_facts(rl.pin) if rl.pin else asyncio.sleep(0, result=None)
        zoning_res, lot_res, cands = await asyncio.gather(
            inflight.shared(("zoning", rl.lat, rl.lon), lambda: main._limited(lookup_zoning(rl.lat, rl.lon), "zoning")),
            lot_coro,
            cand_task if cand_task is not None else asyncio.sleep(0, result=None),
            return_exceptions=True,
        )
    ap_pins: list[str] = []
    assessor_pins: list[str] = []
    if isinstance(cands, list | tuple) and len(cands) == 2:
        ap_pins = cands[0] if isinstance(cands[0], list) else []
        assessor_pins = cands[1] if isinstance(cands[1], list) else []
    record = build_resolution(address=address, method=rl.method, lat=rl.lat, lon=rl.lon, pin=rl.pin,
                              confidence=rl.confidence, ap_pins=ap_pins, assessor_pins=assessor_pins,
                              address_check_failed=rl.confidence == "approximate" and bool(rl.unchecked))
    ident_env = identity_envelope(record, address=rl.address or address)
    ident = ident_env.identity
    total = len(ident.candidates)
    # A condominium tower lists every unit's PIN; ten rows of those would bury the screen.
    ident = _cut(ident, ROW_CANDIDATES)
    approximate = ident.status == "approximate"
    facts: list[Fact] = []
    sources: list[Source] = []
    # The identity warnings, with the candidate list said once (it is identity.candidates): ten rows of a 13-lot
    # address repeated it to 19,800 characters.
    warnings = [Warning(code=w.code, must_say=(
        f"This address covers {total} lots (identity.candidates); figures for one PIN describe that lot only.")
        if w.code == "multiple_parcels" else w.must_say) for w in ident_env.warnings]
    if total > ROW_CANDIDATES:
        warnings.append(Warning(code="candidates_cut", must_say=(
            f"Only some of this address's {total} PINs are listed here; find_parcel lists them all.")))
    partial = False

    zone = None
    if isinstance(zoning_res, BaseException):
        log.warning("screen: zoning lookup failed: %s", type(zoning_res).__name__)
        facts.append(Fact(kind="unknown", id="zoning.district", reason="the City's zoning map didn't answer"))
        partial = True
    else:
        zone = (zoning_res or {}).get("zone_class")
        if zone:
            facts.append(Fact(kind="record", id="zoning.district", value=zone, source_id="chi.zoning.districts",
                              caveat="At the geocoded street point, not a parcel's." if approximate else None))
            sources.append(_ZONING)
        else:
            facts.append(Fact(kind="unknown", id="zoning.district", reason="no zoning district at this point"))
    if zone:
        from backend.provenance import BULK_SECTIONS, bulk_family

        zd = asdict(get_zone_definition(zone))
        fam = bulk_family(zone)
        for key in ("far", "min_lot_area_per_unit"):
            section = (BULK_SECTIONS.get(fam) or {}).get(key) if fam else None
            if zd.get(key) not in (None, "") and section:
                facts.append(Fact(kind="code_rule", id=f"zoning.{key}", value=zd[key], section=section))
                sources.append(F.code_source(section))

    land = None
    if approximate or not rl.pin:
        facts.append(Fact(kind="unknown", id="property.land_sqft", reason="no parcel confirmed for this address"))
    elif isinstance(lot_res, BaseException):
        log.warning("screen: lot facts failed: %s", type(lot_res).__name__)
        facts.append(Fact(kind="unknown", id="property.land_sqft", reason="the County's records didn't answer"))
        partial = True
    elif (lot_res or {}).get("shared_outline_with"):
        facts.append(Fact(kind="unknown", id="property.land_sqft", reason=(
            "withheld: the County draws one outline for a divided development, so this lot has no area of its own")))
    elif (lot_res or {}).get("land_sqft"):
        land = int(lot_res["land_sqft"])
        source_id, kind = _LAND_SOURCE.get(lot_res.get("land_sqft_source") or "", ("cook.ptaxsim", "calculation"))
        facts.append(Fact(kind=kind, id="property.land_sqft", value=land, source_id=source_id,
                          caveat=f"For PIN {rl.pin} only." if ident.multiple_parcels else None))
        src = F.source_for(source_id)
        if src:
            sources.append(src)
    else:
        facts.append(Fact(kind="unknown", id="property.land_sqft", reason="no lot area on record"))

    uy = max_units_by_lot_area(zone, land) if zone and land else None
    if uy:
        arith = (f"{uy['lot_sqft']:,} sq ft ÷ {uy['min_lot_area_per_unit']:,} sq ft per unit = "
                 f"{F.floor2(uy['lot_sqft'] / uy['min_lot_area_per_unit'])} → {uy['units']}"
                 if uy["units"] == uy["base_units"] else uy["arithmetic"])
        facts.append(Fact(kind="calculation", id="zoning.unit_yield", value=uy["units"], arithmetic=arith,
                          caveat="By lot area only (see warnings: unit_yield)."))

    status = ident_env.status
    if partial and status == "ok":
        status = "partial"
    view = ident_env.view_on_urbanlayer
    return ScreenRow(index=index, address=rl.address or address, status=status, identity=ident, facts=facts,
                     warnings=warnings, view_on_urbanlayer=view), sources


async def screen_parcels(addresses) -> Envelope:
    addrs = clean_addresses(addresses)
    sem = asyncio.Semaphore(ROWS_AT_ONCE)
    done = await asyncio.gather(*(_row(i, a, sem) for i, a in enumerate(addrs)))
    rows = [r for r, _ in done]
    sources: list[Source] = []
    seen: set[tuple[str, str | None]] = set()
    for _, srcs in done:
        for s in srcs:
            if (s.url, s.section) not in seen:
                seen.add((s.url, s.section))
                sources.append(s)
    status = "ok" if all(r.status == "ok" for r in rows) else "partial"
    warnings = [Warning(code="screen", must_say=(
        "A screen gives the zoning district, lot area and a lot-area unit count only; overlays, height, setbacks "
        "and every other standard are unknown here and can change the answer. Use get_parcel_profile on a PIN "
        "before saying more."))]
    if any(f.id == "zoning.unit_yield" for r in rows for f in r.facts):
        from backend.retrieval.zoning_definitions import _UNIT_YIELD_CAVEAT

        warnings.append(Warning(code="unit_yield", must_say=_UNIT_YIELD_CAVEAT))
    # No envelope-level link: each row carries its own lot's Profile link.
    env = Envelope(status=status, rows=rows, warnings=warnings, sources=sources,
                   code_current_through=F.code_currency_now())
    if env.size(summary_text(env)) > MAX_CHARS:
        # Ten rows of many-lot addresses: list 3 candidates a row (each row's warning says find_parcel has all).
        for r in env.rows or []:
            if len(r.identity.candidates) > 3:
                r.identity = _cut(r.identity, 3)
                if not any(w.code == "candidates_cut" for w in r.warnings):
                    r.warnings.append(Warning(code="candidates_cut", must_say=(
                        "Only some of this address's PINs are listed here; find_parcel lists them all.")))
    return env


def summary_text(env: Envelope) -> str:
    lines = [f"Screened {len(env.rows or [])} addresses:"]
    for r in env.rows or []:
        zone = next((f.value for f in r.facts if f.id == "zoning.district" and f.kind == "record"), None)
        land = next((f.value for f in r.facts if f.id == "property.land_sqft" and f.kind != "unknown"), None)
        pin = r.identity.pin or "no PIN"
        bits = [f"{r.index + 1}. {r.status}", pin, zone or "zoning unknown",
                f"{land:,} sq ft" if land else "lot area unknown"]
        if r.identity.multiple_parcels:
            bits.append(f"{len(r.identity.candidates)} lots")
        lines.append(", ".join(bits))
    lines += [w.must_say for w in env.warnings]
    lines.append(env.disclaimer)
    return "\n".join(lines)
