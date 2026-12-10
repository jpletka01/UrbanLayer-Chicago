"""``get_parcel_profile``: one lot's Property Profile, cut down to the sections asked for (PRD §5, §6; Item 151).

Backed by the Profile's own path (``main._scorecard_payload``), with Walk Score never asked (``walkscore=False``,
PRD §9). Takes a PIN only, so the model has to pick one of ``find_parcel``'s candidates for an address that
covers several lots.

Timing (PRD §5): a cold Profile takes 15-40 s (p95 46 s). The build runs once per PIN (``inflight.shared`` with
``keep``): after ``DEADLINE_S`` the call returns ``status: building`` with ``retry_after_s`` while the build goes
on, and fills this module's cache, so the retry is answered at once. At most ``limits.COLD_BUILDS`` cold builds run
at a time across every connector user; a repeat of a PIN being built joins that build instead of starting one.
"""

from __future__ import annotations

import asyncio
import re

from fastapi import HTTPException

from backend import inflight, lot_opens
from backend.connector import facts as F
from backend.connector import limits
from backend.connector.envelope import Envelope, Fact, Identity, Source, Warning
from backend.connector.find_parcel import BadInput, profile_link
from backend.retrieval.cache import TTLCache

SECTIONS = ("zoning", "lot", "overlays", "taxes", "incentives", "area", "comps", "activity")
DEFAULT_SECTIONS = ("zoning", "lot", "overlays")
DEADLINE_S = 40.0
RETRY_AFTER_S = 15

# One Profile per PIN for 30 minutes, the Profile's own cache life; 5 minutes when a source failed, so a lot whose
# source was down is checked again soon (deep_analysis does the same).
_cache = TTLCache(ttl_seconds=1800, maxsize=128, name="mcp_profile")
_cache_partial = TTLCache(ttl_seconds=300, maxsize=64, name="mcp_profile_partial")

_TAX_IDS = ("property.assessed_value", "property.assessment_history", "property.implied_market_value",
            "property.tax_estimate", "property.effective_rate", "property.tax_class_norm", "property.exemptions",
            "property.appeals")
_ACTIVITY_IDS = ("property.violations", "property.311", "property.assessor_permits")

# What the zoning section never checks, said as unknowns so the model doesn't fill them in (the 3-flat test).
_ZONING_UNKNOWNS = (
    ("zoning.setbacks", "Front, side and rear setbacks are not checked here; read the district's bulk section."),
    ("zoning.parking", "Parking beyond the transit-served (TOD) relief shown is not computed here."),
    ("zoning.ground_floor_use", "Ground-floor use rules (e.g. residential on the ground floor of a B district) "
                                "are not checked here; search the code."),
    ("building_code", "The Chicago Building Code (Title 14B) is not checked."),
)


def section_of(fact_id: str) -> str | None:
    """Which section a provenance fact belongs to; None for one the connector never returns (Walk Score)."""
    if fact_id.startswith(F.WALK_SCORE_PREFIXES):
        return None
    if fact_id.startswith(("zoning.", "capacity.")) or fact_id == "code.vintage":
        return "zoning"
    if fact_id.startswith("regulatory.upcoming_zoning.") or fact_id in _ACTIVITY_IDS:
        return "activity"
    if fact_id.startswith(("overlay.", "regulatory.")):
        return "overlays"
    if fact_id in _TAX_IDS or fact_id.startswith("property.tax"):
        return "taxes"
    if fact_id.startswith("incentive."):
        return "incentives"
    if fact_id.startswith(("property.comps.", "property.sales")):
        return "comps"
    if fact_id.startswith(("area.", "geo.", "neighborhood.")):
        return "area"
    if fact_id.startswith(("parcel.", "property.")):
        return "lot"
    return None


def clean_pin(pin: str | None) -> str:
    raw = re.sub(r"[\s-]", "", pin or "")
    if not re.fullmatch(r"\d{10}(\d{4})?", raw):
        raise BadInput("get_parcel_profile takes a Cook County PIN (10 or 14 digits), not an address. Call "
                       "find_parcel first and pass one of the PINs it returns.")
    return raw if len(raw) == 14 else raw + "0000"


def clean_sections(sections: list[str] | None) -> list[str]:
    if not sections:
        return list(DEFAULT_SECTIONS)
    if not isinstance(sections, list) or len(sections) > len(SECTIONS):
        raise BadInput(f"sections is a list drawn from: {', '.join(SECTIONS)}.")
    out = []
    for s in sections:
        s = str(s).strip().lower()
        if s not in SECTIONS:
            raise BadInput(f"Unknown section {s[:40]!r}. Sections: {', '.join(SECTIONS)}.")
        if s not in out:
            out.append(s)
    return out


def cached(pin: str) -> dict | None:
    return _cache.get(pin) or _cache_partial.get(pin)


def slim(data: dict) -> dict:
    """What the connector keeps of a Profile payload (about 100 KB → the provenance and a few derived blocks)."""
    ctx = data.get("context") or {}
    prop = ctx.get("property") or {}
    cc = ctx.get("code_currency") or {}
    sales_trend = ((ctx.get("neighborhood") or {}).get("rent") or {}).get("sales_trend")
    prov = {k: v for k, v in (data.get("provenance") or {}).items() if section_of(k)}
    return {
        "pin": data.get("resolved_pin"),
        "confidence": data.get("resolved_confidence"),
        "unverified": bool(data.get("nearest_parcel_unverified")),
        "provenance": F.with_sales_series(prov, sales_trend),
        "partial_failures": list(data.get("partial_failures") or []),
        "coverage_notes": [{"id": n.get("id"), "text": n.get("text"), "section": n.get("section")}
                           for n in ctx.get("coverage_notes") or [] if n.get("applies") == "parcel"],
        "unit_yield": ctx.get("unit_yield"),
        "code_currency": {"current_through": cc.get("current_through"), "since": cc.get("since")},
        "nominal_assessment": bool(prop.get("nominal_assessment")),
    }


async def _build(pin: str) -> dict:
    """The cold build, run once per PIN. Takes one of the global cold slots for as long as it runs."""
    from backend import main

    if not limits.take_cold_slot():
        raise limits.LimitReached("cold_builds", "UrbanLayer is building other lots' Profiles right now. Try "
                                                 "again in a minute.", retry_after_s=60)
    try:
        data = await main._scorecard_payload(None, None, None, pin, walkscore=False)
    finally:
        limits.give_cold_slot()
    kept = slim(data)
    (_cache_partial if kept["partial_failures"] else _cache).set(pin, kept)
    return kept


def _unit_yield_arithmetic(uy: dict | None) -> tuple[str | None, str | None]:
    if not uy:
        return None, None
    lot, mla, units = uy.get("lot_sqft"), uy.get("min_lot_area_per_unit"), uy.get("units")
    if lot and mla and units == uy.get("base_units"):
        arith = f"{lot:,} sq ft ÷ {mla:,} sq ft per unit = {F.floor2(lot / mla)} → {units}"
    else:
        arith = uy.get("arithmetic")
    return arith, uy.get("caveat")


def envelope_for(kept: dict, sections: list[str]) -> Envelope:
    """The envelope for a kept Profile and the sections asked for. Pure."""
    pin = kept.get("pin")
    approximate = kept.get("confidence") != "authoritative" or kept.get("unverified")
    entries = {k: v for k, v in kept["provenance"].items() if section_of(k) in sections}
    arith, caveat = _unit_yield_arithmetic(kept.get("unit_yield"))
    facts = [F.fact_from_entry(k, e, arithmetic=arith if k == "zoning.unit_yield" else None,
                               caveat=caveat if k == "zoning.unit_yield" else None) for k, e in entries.items()]
    if "zoning" in sections:
        facts += [Fact(kind="unknown", id=i, reason=r) for i, r in _ZONING_UNKNOWNS]
    facts += [Fact(kind="unknown", id=f"section.{s}", reason=f"not requested: call again with sections "
                                                             f"including '{s}'") for s in SECTIONS if s not in sections]

    warnings: list[Warning] = []
    if approximate:
        warnings.append(Warning(code="approximate", must_say=(
            "UrbanLayer could not confirm this parcel's identity; the figures may describe a neighboring lot.")))
    withheld = [k for k, e in entries.items() if e.get("confidence") == "withheld"]
    if withheld:
        warnings.append(Warning(code="withheld", must_say=(
            "Some figures are withheld because the evidence behind them is too thin (" + ", ".join(withheld)
            + "). Say they are not available; don't estimate them.")))
    low = [k for k, e in entries.items() if e.get("confidence") == "low"]
    if low:
        warnings.append(Warning(code="low_confidence", must_say=(
            "These figures are low-confidence estimates; say so when you use them: " + ", ".join(low) + ".")))
    if kept.get("nominal_assessment") and "taxes" in sections:
        warnings.append(Warning(code="nominal_assessment", must_say=(
            "The Assessor's value for this parcel is nominal (a placeholder, e.g. common area), so no market value "
            "or tax rate can be drawn from it.")))
    for n in kept.get("coverage_notes") or []:
        if n.get("text"):
            warnings.append(Warning(code=f"note.{n.get('id')}", must_say=n["text"]))
    if kept.get("partial_failures"):
        warnings.append(Warning(code="unchecked", must_say=(
            "UrbanLayer couldn't check these sources today, so they are unknown, not none: "
            + ", ".join(kept["partial_failures"]) + ".")))

    sources: list[Source] = F.sources_for_entries(entries)
    for n in kept.get("coverage_notes") or []:
        if n.get("section") and all(s.section != n["section"] for s in sources):
            sources.append(F.code_source(n["section"]))
    view = profile_link(pin=pin if not approximate else None, address=None) if pin else None
    if view:
        sources.append(Source(label="This lot's Property Profile on UrbanLayer", url=view))
    cc = kept.get("code_currency") or {}
    since = cc.get("since")
    from backend.connector.envelope import CodeCurrency

    currency = CodeCurrency(date=cc.get("current_through"),
                            title17_amendments_since=since.get("title17") if since else None) if cc else None
    status = "approximate" if approximate else ("partial" if kept.get("partial_failures") else "ok")
    ident = Identity(status="approximate" if approximate else "verified", pin=None if approximate else pin,
                     candidates=[pin] if pin else [])
    return Envelope(status=status, identity=ident, facts=facts, warnings=warnings, sources=sources,
                    code_current_through=currency, view_on_urbanlayer=view, sections=sections)


def building_envelope(pin: str, sections: list[str]) -> Envelope:
    return Envelope(
        status="building", identity=Identity(status="verified", pin=pin, candidates=[pin]),
        facts=[Fact(kind="unknown", id="profile", reason="still being built")],
        warnings=[Warning(code="building", must_say=(
            f"UrbanLayer is still building this lot's Profile. Call get_parcel_profile again with the same PIN in "
            f"about {RETRY_AFTER_S} seconds; don't state any of its figures until then."))],
        retry_after_s=RETRY_AFTER_S, sections=sections, view_on_urbanlayer=profile_link(pin=pin, address=None))


def not_found_envelope(pin: str, detail: str) -> Envelope:
    reason = ("That PIN is outside Chicago; UrbanLayer covers Chicago parcels only." if "outside Chicago" in detail
              else "No Chicago parcel was found for this PIN. Check it, or call find_parcel with the address.")
    return Envelope(status="not_found", identity=Identity(status="not_found"),
                    facts=[Fact(kind="unknown", id="parcel.pin", reason=reason)],
                    warnings=[Warning(code="not_found", must_say=reason)])


def estimate_units(pin: str | None) -> int:
    """What a call will cost, before it runs: 1 for a Profile already built, 5 for a cold one."""
    try:
        p = clean_pin(pin)
    except BadInput:
        return limits.UNIT_LOOKUP
    return limits.UNIT_PROFILE_WARM if cached(p) else limits.UNIT_PROFILE_COLD


async def get_parcel_profile(pin: str | None, sections: list[str] | None, *, user_id: str, ticket) -> Envelope:
    pin = clean_pin(pin)
    secs = clean_sections(sections)
    if not await lot_opens.open_lot(user_id, pin):
        ticket.units = 0
        raise limits.LimitReached("daily_profiles", f"This account has opened {lot_opens.LOTS_PER_DAY} different "
                                                    "lots today (connector and Deep analysis together). Lots "
                                                    "already opened today still work.")
    kept = cached(pin)
    if kept is not None:
        ticket.units = limits.UNIT_PROFILE_WARM
        return envelope_for(kept, secs)
    key = ("mcp_profile", pin)
    ticket.units = limits.UNIT_PROFILE_WARM if inflight.running(key) else limits.UNIT_PROFILE_COLD
    try:
        kept = await asyncio.wait_for(inflight.shared(key, lambda: _build(pin), keep=True), DEADLINE_S)
    except TimeoutError:
        return building_envelope(pin, secs)
    except limits.LimitReached:
        ticket.units = 0
        raise
    except HTTPException as exc:
        return not_found_envelope(pin, str(exc.detail))
    return envelope_for(kept, secs)


def summary_text(env: Envelope) -> str:
    if env.status == "building":
        return env.warnings[0].must_say
    if env.status == "not_found":
        return env.warnings[0].must_say
    ident = env.identity
    head = f"Property Profile for PIN {ident.pin}" if ident and ident.pin else "Property Profile (parcel unconfirmed)"
    lines = [f"{head}: sections {', '.join(env.sections or [])}; {sum(f.kind != 'unknown' for f in env.facts)} "
             "facts, each labeled record, code rule, calculation or unknown."]
    lines += [w.must_say for w in env.warnings]
    if env.view_on_urbanlayer:
        lines.append(f"Profile: {env.view_on_urbanlayer}")
    lines.append(env.disclaimer)
    return "\n".join(lines)
