"""``neighborhood_snapshot``: the area around an address or PIN (PRD §5, §11 Phase 2; Item 162).

The neighborhood domain the Profile and chat use (``retrieval.neighborhood.neighborhood_domain``) with Walk Score
never asked (``include_walkscore=False`` and no address passed, PRD §9): the community area's population and income,
the census tract's ACS figures with their margins, transit, Divvy, the nearest traffic count, the ward and alderman,
and the official rents. Each figure is labeled by the Profile's own provenance (``build_provenance`` over a context
that holds only the neighborhood), so a high-CV tract figure is withheld or captioned exactly as on the Profile.

Area figures, not a parcel's: an approximate point is fine (said in a warning), nothing counts toward the 60 lots a
day, and zoning, lot, taxes and overlays are unknowns pointing to ``get_parcel_profile``.
"""

from __future__ import annotations

from fastapi import HTTPException

from backend import inflight
from backend.connector import facts as F
from backend.connector.envelope import Envelope, Fact, Identity, Source, Warning
from backend.connector.find_parcel import clean_input, not_found_envelope, profile_link

UNITS = 2
_PREFIXES = ("area.", "geo.", "neighborhood.")
_NOT_HERE = ("zoning", "lot", "taxes", "overlays")


def _entries(summary, *, ca: int | None, ca_name: str | None) -> dict[str, dict]:
    from backend.models import ContextObject
    from backend.provenance import build_provenance

    ctx = ContextObject(neighborhood=summary, community_area=ca, community_area_name=ca_name)
    prov = build_provenance(context=ctx, zone_definition=None, resolved_pin=None, resolved_confidence=None)
    entries = {k: v for k, v in prov.items()
               if k.startswith(_PREFIXES) and not k.startswith(F.WALK_SCORE_PREFIXES)}
    st = getattr(getattr(summary, "rent", None), "sales_trend", None)
    return F.with_sales_series(entries, st.model_dump() if st is not None else None)


def envelope_for(entries: dict[str, dict], *, data_gaps: list[str], approximate: bool, pin: str | None,
                 address: str | None) -> Envelope:
    """The envelope for one point's neighborhood. Pure."""
    facts = [F.fact_from_entry(k, e) for k, e in entries.items()]
    facts += [Fact(kind="unknown", id=f"parcel.{s}", reason="not in a neighborhood snapshot: call get_parcel_profile "
                                                            "with the lot's PIN") for s in _NOT_HERE]
    warnings: list[Warning] = []
    if approximate:
        warnings.append(Warning(code="approximate", must_say=(
            "UrbanLayer placed this address by the Census geocoder's point on the street, not a parcel record; the "
            "tract and nearest-station figures are for that point.")))
    withheld = [k for k, e in entries.items() if e.get("confidence") == "withheld"]
    if withheld:
        warnings.append(Warning(code="withheld", must_say=(
            "Some figures are withheld because the evidence behind them is too thin (" + ", ".join(withheld)
            + "). Say they are not available; don't estimate them.")))
    low = [k for k, e in entries.items() if e.get("confidence") == "low"]
    if low:
        warnings.append(Warning(code="low_confidence", must_say=(
            "These figures are low-confidence estimates; say so when you use them: " + ", ".join(low) + ".")))
    if any(f.moe is not None for f in facts):
        warnings.append(Warning(code="survey_estimates", must_say=(
            "Figures with a moe field are American Community Survey 5-year estimates; moe is the margin of error "
            "(90%) in the figure's own unit. Give it with the figure when you compare places.")))
    if data_gaps:
        warnings.append(Warning(code="unchecked", must_say=(
            "UrbanLayer couldn't check these sources today, so they are unknown, not none: "
            + ", ".join(data_gaps) + ".")))
    sources: list[Source] = F.sources_for_entries(entries)
    view = profile_link(pin=pin, address=None if pin else address)
    sources.append(Source(label="This place on UrbanLayer", url=view))
    status = "approximate" if approximate else ("partial" if data_gaps else "ok")
    ident = Identity(status="approximate" if approximate else "verified", pin=pin, candidates=[pin] if pin else [])
    return Envelope(status=status, identity=ident, facts=facts, warnings=warnings, sources=sources,
                    view_on_urbanlayer=view)


async def neighborhood_snapshot(address: str | None = None, pin: str | None = None) -> Envelope:
    from backend import main
    from backend.retrieval.geo import community_area_by_point, community_area_name
    from backend.retrieval.neighborhood import neighborhood_domain

    address, pin = clean_input(address, pin)
    try:
        rl = await inflight.shared(("resolve", address, None, None, pin),
                                   lambda: main._resolve_location(address, None, None, pin))
        main._require_chicago(rl)
    except HTTPException as exc:
        reason = ("That place is outside Chicago; UrbanLayer covers Chicago only." if "outside Chicago" in
                  str(exc.detail) else "No location was found for this input. Check the spelling, or try the PIN.")
        return not_found_envelope(reason, address=address)
    ca = community_area_by_point(rl.lat, rl.lon)
    ca_name = community_area_name(ca) if ca else None
    # address=None as well as the switch: Walk Score needs an address, so it can't be asked from here.
    summary = await neighborhood_domain(rl.lat, rl.lon, community_area=ca, address=None, include_walkscore=False)
    entries = _entries(summary, ca=ca, ca_name=ca_name)
    approximate = rl.confidence == "approximate" or not rl.pin
    return envelope_for(entries, data_gaps=list(summary.data_gaps or []), approximate=approximate,
                        pin=None if approximate else rl.pin, address=address or rl.address)


def summary_text(env: Envelope) -> str:
    if env.status == "not_found":
        return env.warnings[0].must_say
    where = next((f.value for f in env.facts if f.id == "geo.community_area" and f.value), "this area")
    lines = [f"Neighborhood snapshot for {where}: {sum(f.kind != 'unknown' for f in env.facts)} facts, each labeled "
             "record, calculation or unknown, with its source and date."]
    lines += [w.must_say for w in env.warnings]
    if env.view_on_urbanlayer:
        lines.append(f"On UrbanLayer: {env.view_on_urbanlayer}")
    lines.append(env.disclaimer)
    return "\n".join(lines)
