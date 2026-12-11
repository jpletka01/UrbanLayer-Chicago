"""``find_parcel``: an address or PIN to the parcel it names, with every candidate (PRD §5, Phase 0's one tool).

The same resolution the Property Profile uses (``main._resolve_location``) plus the same candidate lookups
(``main._address_candidates``) and the same record (``resolution.build_resolution``), so the connector and the
site say the same thing about the same address. No model call, no Walk Score, nothing cached here.
"""

from __future__ import annotations

import asyncio
import re
from urllib.parse import urlencode

from fastapi import HTTPException

from backend.connector import config
from backend.connector.envelope import Envelope, Fact, Identity, Source, Warning

_SOURCES = {
    "address_points": Source(label="Cook County Address Points",
                             url="https://datacatalog.cookcountyil.gov/d/78yw-iddh"),
    "assessor_addresses": Source(label="Cook County Assessor, Parcel Addresses",
                                 url="https://datacatalog.cookcountyil.gov/d/3723-97qp"),
    "parcel_universe": Source(label="Cook County Assessor, Parcel Universe",
                              url="https://datacatalog.cookcountyil.gov/d/pabr-t5kh"),
    "geocoder": Source(label="U.S. Census Geocoder", url="https://geocoding.geo.census.gov/geocoder/"),
}
_SOURCE_ID = {
    "address_points": "cook.address_points",
    "assessor_addresses": "cook.parcel_addresses",
    "pin": "cook.parcel_universe",
    "geocode_nearest": "census.geocoder",
}
_NOT_CHECKED = ("zoning.district", "property.land_sqft", "zoning.standards", "taxes", "overlays")


class BadInput(ValueError):
    pass


def clean_input(address: str | None, pin: str | None) -> tuple[str | None, str | None]:
    address = (address or "").strip() or None
    pin = re.sub(r"[\s-]", "", pin or "") or None
    if bool(address) == bool(pin):
        raise BadInput("Give exactly one of address or pin.")
    if address and len(address) > 200:
        raise BadInput("The address is too long.")
    if pin and not re.fullmatch(r"\d{10}(\d{4})?", pin):
        raise BadInput("A PIN is 10 or 14 digits.")
    if pin and len(pin) == 10:
        pin += "0000"
    return address, pin


def profile_link(*, pin: str | None, address: str | None) -> str:
    params = {"pin": pin} if pin else {"address": address or ""}
    params["utm_source"] = "mcp"
    return f"{config.public_origin()}/scorecard?{urlencode(params)}"


def envelope_for(resolution: dict, *, address: str | None) -> Envelope:
    """The find_parcel envelope from a ``build_resolution`` record. Pure."""
    pin = resolution.get("pin")
    method = resolution.get("method")
    candidates = [c["pin"] for c in resolution.get("candidates") or []]
    condo = int(resolution.get("condo_units") or 0)
    multiple = bool(resolution.get("multiple_parcels")) and not condo
    approximate = not pin or resolution.get("confidence") == "approximate"
    if approximate:
        ident = Identity(status="approximate", pin=None, candidates=candidates, multiple_parcels=multiple)
        status = "approximate"
    elif multiple:
        ident = Identity(status="multiple", pin=pin, candidates=candidates, multiple_parcels=True)
        status = "multiple"
    else:
        ident = Identity(status="verified", pin=pin, candidates=candidates or [pin], multiple_parcels=False)
        status = "ok"

    facts: list[Fact] = []
    if pin and not approximate:
        facts.append(Fact(kind="record", id="parcel.pin", value=pin, source_id=_SOURCE_ID.get(method or "")))
    point = resolution.get("point") or {}
    if point:
        facts.append(Fact(kind="record", id="parcel.point", value={"lat": point.get("lat"), "lon": point.get("lon")},
                          source_id=_SOURCE_ID.get(method or "", "cook.parcel_universe"),
                          caveat=("The Census geocoder's point on the street, not a parcel's."
                                  if approximate else None)))
    if condo:
        facts.append(Fact(kind="record", id="parcel.condo_units", value=condo, source_id="cook.parcel_addresses",
                          caveat="A condominium building: each unit has its own PIN sharing the first 10 digits."))
    facts.extend(Fact(kind="unknown", id=f, reason="not checked by find_parcel") for f in _NOT_CHECKED)

    warnings: list[Warning] = []
    if approximate and resolution.get("address_check_failed"):
        # A failed check, not a miss (Item 174): retrying later may find the parcel.
        warnings.append(Warning(code="address_check_failed", must_say=(
            "UrbanLayer couldn't check this address against Cook County's address records just now (the "
            "records didn't answer). The point is the Census geocoder's position on the street, so a parcel "
            "found near it may be a neighboring lot; try again later for an exact match.")))
    elif approximate:
        warnings.append(Warning(code="approximate", must_say=(
            "UrbanLayer could not match this address to a parcel record. The point is the Census geocoder's "
            "position on the street, so a parcel found near it may be a neighboring lot.")))
    if multiple:
        n = len(candidates)
        warnings.append(Warning(code="multiple_parcels", must_say=(
            f"This address covers {n} lots ({', '.join(candidates)}). Figures for one PIN describe that lot only."
            + (f" The address points first to {pin}." if pin and not approximate else ""))))
    if resolution.get("sources_disagree"):
        warnings.append(Warning(code="sources_disagree", must_say=(
            "Cook County's two address records name different parcels for this address.")))

    used = {"address_points": ("address_points",), "assessor_addresses": ("assessor_addresses", "parcel_universe"),
            "pin": ("parcel_universe",), "coordinates": (), "geocode_nearest": ("geocoder",),
            "geocode_nearest_verified": ("geocoder", "address_points")}.get(method or "", ())
    listed = set(used)
    for c in resolution.get("candidates") or []:
        listed.update(c.get("sources") or ())
    sources = [_SOURCES[k] for k in _SOURCES if k in listed]
    view = profile_link(pin=pin if not approximate else None, address=address)
    sources.append(Source(label="This lot on UrbanLayer", url=view))
    return Envelope(status=status, identity=ident, facts=facts, warnings=warnings, sources=sources,
                    view_on_urbanlayer=view)


def not_found_envelope(reason: str, *, address: str | None) -> Envelope:
    return Envelope(status="not_found", identity=Identity(status="not_found"),
                    facts=[Fact(kind="unknown", id="parcel.pin", reason=reason)],
                    warnings=[Warning(code="not_found", must_say=reason)])


async def find_parcel(address: str | None = None, pin: str | None = None) -> Envelope:
    """Resolve and describe. ``BadInput`` for malformed input; everything else is an envelope."""
    from backend import main
    from backend.resolution import build_resolution

    address, pin = clean_input(address, pin)
    cand_task = await main._address_candidates(address, None, None, pin)
    try:
        rl = await main._resolve_location(address, None, None, pin)
        main._require_chicago(rl)
    except HTTPException as exc:
        if cand_task is not None:
            cand_task.cancel()
            await asyncio.gather(cand_task, return_exceptions=True)
        reason = ("That address is outside Chicago; UrbanLayer covers Chicago parcels only."
                  if "outside Chicago" in str(exc.detail) else
                  "No parcel or location was found for this input. Check the spelling, or try the 14-digit PIN.")
        return not_found_envelope(reason, address=address)
    ap_pins: list[str] = []
    assessor_pins: list[str] = []
    if cand_task is not None:
        got = await cand_task
        ap_pins = got[0] if isinstance(got[0], list) else []
        assessor_pins = got[1] if isinstance(got[1], list) else []
    record = build_resolution(address=address, method=rl.method, lat=rl.lat, lon=rl.lon, pin=rl.pin,
                              confidence=rl.confidence, ap_pins=ap_pins, assessor_pins=assessor_pins,
                              address_check_failed=rl.confidence == "approximate" and bool(rl.unchecked))
    return envelope_for(record, address=address or rl.address)


def summary_text(env: Envelope) -> str:
    """The short plain-text line that goes beside the structured content (``content``)."""
    ident = env.identity
    lines = []
    if env.status == "not_found":
        lines.append(env.warnings[0].must_say if env.warnings else "No parcel found.")
    elif ident and ident.status == "approximate":
        lines.append("No parcel record matched; only an approximate street point was found.")
    elif ident and ident.status == "multiple":
        lines.append(f"PIN {ident.pin}; the address covers {len(ident.candidates)} lots: "
                     f"{', '.join(ident.candidates)}.")
    elif ident:
        lines.append(f"PIN {ident.pin} (verified).")
    lines.extend(w.must_say for w in env.warnings if w.code != "not_found")
    if env.view_on_urbanlayer:
        lines.append(f"Profile: {env.view_on_urbanlayer}")
    lines.append(env.disclaimer)
    return "\n".join(lines)
