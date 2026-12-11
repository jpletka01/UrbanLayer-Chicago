"""``get_deep_analysis``: the Deep analysis tab's data for one lot, as labeled facts (PRD §5, §11 Phase 2; Item 160).

The tab's own data path (``report_builder._fetch_report_data`` with ``rasters=False``; ``deep_analysis.build_payload``)
with Walk Score never asked (``walkscore=False``, PRD §9), plus the provenance the PDF report uses
(``report_provenance.entries_for_report``), so every figure is labeled the way the Profile labels it. No model is
called anywhere on this path (the tab's own guarantee).

Setbacks, parking, use lists and the zoning notes come from the zoning cache, which a model read from the code text
offline: they are facts of kind ``ai_read`` (Item 161), never ``code_rule``, and any result carrying one says so.

Its own build and cache, not the tab's: the tab's run asks Walk Score and keeps no provenance. Timing, cold-build
slots and the 60-lots-a-day counter work as ``get_parcel_profile``'s do (``profile.py``).
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict
from typing import Any

from fastapi import HTTPException

from backend import inflight, lot_opens
from backend.connector import facts as F
from backend.connector import limits
from backend.connector.envelope import MAX_CHARS, CodeCurrency, Envelope, Fact, Identity, Source, Warning
from backend.connector.find_parcel import BadInput, profile_link
from backend.connector.profile import clean_pin, not_found_envelope
from backend.retrieval.cache import TTLCache

SECTIONS = ("build", "approval", "money", "market")
DEFAULT_SECTIONS = ("build", "approval")
DEADLINE_S = 40.0
RETRY_AFTER_S = 15
NOTES_MAX = 12
USES_MAX = 15
SIGNAL_DETAIL_MAX = 200
NOTE_MAX = 200
# A result still over the 16k cap is rebuilt with these (Item 166): fewer, shorter AI notes and signal details.
COMPACT_NOTES_MAX, COMPACT_NOTE_MAX, COMPACT_DETAIL_MAX, COMPACT_SIGNALS_MAX = 6, 140, 120, 5

_cache = TTLCache(ttl_seconds=1800, maxsize=64, name="mcp_deep")
_cache_partial = TTLCache(ttl_seconds=300, maxsize=32, name="mcp_deep_partial")

# Provenance entries each section reads (the Profile's own labels: record, code rule, calculation, withheld).
_BUILD_IDS = ("zoning.district", "property.land_sqft", "property.bldg_sqft", "zoning.far", "zoning.max_height",
              "zoning.min_lot_area_per_unit", "zoning.unit_yield", "zoning.tod_benefits")
_APPROVAL_IDS = ("neighborhood.ward",)
_MONEY_IDS = ("property.assessed_value", "property.implied_market_value", "property.effective_rate",
              "property.tax_estimate", "property.exemptions", "property.comps.median_price")
_MARKET_PREFIXES = ("area.rent.",)

_CHECKS_TODO = {
    "title": "title (owner, liens, easements: a title search)",
    "survey": "a survey (exact lines, encroachments: the outline here is the County's map)",
    "utilities": "utility capacity (water, sewer, power)",
    "soil": "the lot's own soil and environmental condition (the brownfield list is nearby registered facilities only)",
}
_CHECKS_UNCHECKED = {
    "flood_unchecked": "The flood map couldn't be checked today, so flood status is unknown, not 'none'.",
    "brownfield_unchecked": "The environmental registry couldn't be checked today, so it is unknown, not 'none'.",
}

_AI_SECTION_FALLBACK = {"R": "17-2-0300", "B": "17-3-0400", "C": "17-3-0400", "D": "17-4-0400", "M": "17-5-0400",
                        "P": "17-5-0400"}


def clear_state() -> None:
    """Tests."""
    _cache._store.clear()
    _cache_partial._store.clear()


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


# --- what the connector keeps of a report (pure) ------------------------------------------------------------


def _ai_reading(report) -> dict | None:
    """The zoning cache's AI-read fields, with the section the extraction read and the code text's date. None when
    the standards came from the Title 17 table (then nothing is AI-read, and nothing is claimed)."""
    from backend.zoning_cache import get_cached_zoning_meta

    s = report.zoning_standards
    zoning = report.context.parcel_zoning
    if s is None or s.extraction_confidence not in ("high", "medium") or zoning is None:
        return None
    meta = get_cached_zoning_meta(zoning.zone_class) or {}
    zone = (zoning.zone_class or "").strip().upper()
    section = (meta.get("sections") or [None])[0] or _AI_SECTION_FALLBACK.get(zone[:1])
    return {
        "section": section,
        "as_of": meta.get("code_vintage"),
        "confidence": s.extraction_confidence,
        "setbacks": {"front_ft": s.front_setback_ft, "side_ft": s.side_setback_ft, "rear_ft": s.rear_setback_ft},
        "parking_residential": s.parking_residential,
        "parking_commercial": s.parking_commercial,
        "permitted_uses": list(s.permitted_uses or []),
        "special_uses": list(s.special_uses or []),
        "notes": list(s.notes or []),
    }


def _provenance(report) -> dict[str, dict]:
    """The PDF's provenance (the Profile's + the AI readings), with the rent entries the PDF drops added back."""
    from backend import report_provenance
    from backend.provenance import build_provenance
    from backend.retrieval.zoning_definitions import get_zone_definition

    ctx = report.context
    prov = report_provenance.entries_for_report(report, None)
    zd = asdict(get_zone_definition(ctx.parcel_zoning.zone_class)) if ctx.parcel_zoning is not None else None
    full = build_provenance(context=ctx, zone_definition=zd, resolved_pin=report.resolved_pin,
                            resolved_confidence=report.resolved_confidence, comparables=report.comparables)
    prov.update({k: v for k, v in full.items() if k.startswith(_MARKET_PREFIXES)})
    keep = set(_BUILD_IDS) | set(_APPROVAL_IDS) | set(_MONEY_IDS)
    return {k: v for k, v in prov.items() if k in keep or k.startswith(_MARKET_PREFIXES)}


def _vacant_signals() -> set[str]:
    from backend import report_i18n

    t = report_i18n.make_translator("en")
    return {t("oc.vacant_full.signal"), t("oc.vacant_oz.signal")}


def keep(report, *, pin: str) -> dict:
    """What the connector keeps of one ``ReportData`` built with ``rasters=False`` (about 6 KB). Pure."""
    from backend import deep_analysis, report_builder
    from backend.data_health import failures

    payload = deep_analysis.build_payload(report, pin=pin)
    ctx = report.context
    prop = ctx.property
    # A missing building area on a lot that isn't vacant-land class is unknown, not zero: the report's one rule
    # (report_builder.bldg_area_unknown, Item 163) already leaves out the 0% and the "vacant" signals; the filter below
    # stays as a guard so a vacant signal can never reach a client for such a lot.
    bldg_unknown = report_builder.bldg_area_unknown(prop)
    vacant_signals = _vacant_signals() if bldg_unknown else set()
    env = payload.get("envelope") or {}
    cc = ctx.code_currency or {}
    viol_label = failures.label("address_violations")
    inputs = payload.get("inputs") or {}
    return {
        "pin": pin,
        "address": report.address,
        "approximate": bool(payload.get("approximate")),
        "zone_class": (payload.get("zoning") or {}).get("zone_class"),
        "provenance": _provenance(report),
        "ai": _ai_reading(report),
        "lot": {k: v for k, v in (payload.get("lot") or {}).items() if k != "outline"},
        "envelope": {"footprint_sqft": env.get("footprint_sqft"), "approximate": env.get("approximate"),
                     "method": env.get("method")} if env else None,
        "development": payload.get("development"),
        "far_utilization": None if bldg_unknown else payload.get("far_utilization"),
        "bldg_unknown": bldg_unknown,
        "unit_yield": ctx.unit_yield,
        "adjacent": {k: v for k, v in ((payload.get("zoning") or {}).get("adjacent") or {}).items() if v},
        "approval": {k: v for k, v in (payload.get("approval") or {}).items() if k != "ward"},
        "for": [i for i in payload.get("for") or [] if i.get("signal") not in vacant_signals],
        "against": [i for i in payload.get("against") or [] if i.get("signal") not in vacant_signals],
        "open_violations": (None if not report.address or viol_label in (report.partial_failures or [])
                            else (payload.get("rules") or {}).get("open_violations")),
        "checklist": payload.get("checklist") or [],
        "unchecked_overlays": list((payload.get("rules") or {}).get("unchecked") or []),
        "money": payload.get("money") or {},
        "last_sale": inputs.get("last_sale"),
        "multi_parcel_sale": inputs.get("multi_parcel_sale"),
        "area_sales": inputs.get("area_sales") or {},
        "new_construction": inputs.get("new_construction"),
        "inputs_unchecked": list(inputs.get("unchecked") or []),
        "community_area_name": ctx.community_area_name,
        "coverage_notes": [{"id": n.get("id"), "text": n.get("text"), "section": n.get("section")}
                           for n in ctx.coverage_notes or [] if n.get("applies") == "parcel"],
        "code_currency": {"current_through": cc.get("current_through"), "since": cc.get("since")},
        "nominal_assessment": bool(prop and prop.nominal_assessment),
        "partial_failures": list(payload.get("partial_failures") or []),
    }


async def _build(pin: str) -> dict:
    """The cold build, run once per PIN, holding one of the global cold-build slots while it runs."""
    from backend import main, report_builder

    if not limits.take_cold_slot():
        raise limits.LimitReached("cold_builds", "UrbanLayer is building other lots' analyses right now. Try "
                                                 "again in a minute.", retry_after_s=60)
    try:
        rl = await main._resolve_location(None, None, None, pin)
        main._require_chicago(rl)
        report, _, _ = await report_builder._fetch_report_data(
            rl.lat, rl.lon, rl.address, pin=rl.pin, confidence=rl.confidence, language="en", rasters=False,
            walkscore=False,
        )
    finally:
        limits.give_cold_slot()
    kept = keep(report, pin=pin)
    (_cache_partial if kept["partial_failures"] else _cache).set(pin, kept)
    return kept


# --- the envelope (pure) --------------------------------------------------------------------------------------


def _whole(v: Any) -> Any:
    return int(v) if isinstance(v, float) and v.is_integer() else v


def _n(v: Any) -> str:
    return f"{v:,}" if isinstance(v, (int, float)) else str(v)


def _clip(text: Any, n: int = SIGNAL_DETAIL_MAX) -> str | None:
    if not text:
        return None
    text = str(text)
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


_CODE_DATE_NOTE = "Code text current through "


def _prov_facts(kept: dict, ids, *, arith: dict | None = None) -> tuple[list[Fact], dict[str, dict]]:
    prov = kept["provenance"]
    used = {k: prov[k] for k in ids if k in prov}
    out = []
    for k, e in used.items():
        # The code text's date rides once, as code_current_through, not on every code rule (Item 166).
        if str(e.get("note") or "").startswith(_CODE_DATE_NOTE) and (kept.get("code_currency") or {}).get(
                "current_through"):
            e = {**e, "note": None}
        out.append(F.fact_from_entry(k, e, arithmetic=(arith or {}).get(k, (None, None))[0],
                                     caveat=(arith or {}).get(k, (None, None))[1]))
    return out, used


def _unit_yield_arith(uy: dict | None) -> tuple[str | None, str | None]:
    from backend.connector.profile import _unit_yield_arithmetic

    return _unit_yield_arithmetic(uy)


def _build_section(kept: dict, compact: bool = False) -> tuple[list[Fact], dict[str, dict], list[Source]]:
    facts, used = _prov_facts(kept, _BUILD_IDS, arith={"zoning.unit_yield": _unit_yield_arith(kept.get("unit_yield"))})
    sources: list[Source] = []
    lot = kept.get("lot") or {}
    land = lot.get("land_sqft")
    dev = kept.get("development") or {}
    far = (used.get("zoning.far") or {}).get("value")
    if dev.get("max_buildable_sqft") and land and isinstance(far, (int, float)):
        facts.append(Fact(kind="calculation", id="deep.max_floor_area", value=dev["max_buildable_sqft"],
                          arithmetic=f"FAR {far} × {_n(land)} sq ft lot = {_n(dev['max_buildable_sqft'])} sq ft",
                          caveat="Floor area the base FAR allows, before setbacks, height and parking; bonuses "
                                 "(e.g. transit-served) not included."))
    fu = kept.get("far_utilization") or {}
    if kept.get("bldg_unknown"):
        facts.append(Fact(kind="unknown", id="deep.floor_area_used",
                          reason="the building's floor area isn't on record, so the share of the allowed floor area "
                                 "it uses can't be stated (the lot is not vacant land)"))
    elif fu.get("allowed_sqft"):
        facts.append(Fact(kind="calculation", id="deep.floor_area_used", value=fu.get("utilization_pct"),
                          arithmetic=(f"{_n(fu.get('existing_sqft') or 0)} sq ft existing ÷ {_n(fu['allowed_sqft'])} "
                                      f"sq ft allowed = {fu.get('utilization_pct')}%; {_n(fu.get('unused_sqft'))} "
                                      "sq ft unused"),
                          caveat="Percent of the FAR-allowed floor area the existing building uses (the Assessor's "
                                 "building area)."))
    dims = lot.get("dimensions") or {}
    if dims.get("frontage_ft") and dims.get("depth_ft"):
        facts.append(Fact(kind="calculation", id="deep.lot_dimensions",
                          value={"frontage_ft": dims["frontage_ft"], "depth_ft": dims["depth_ft"]},
                          source_id="cook.ptaxsim",
                          caveat="Measured from the County's parcel outline (a map, not a survey)."))
    ai = kept.get("ai")
    if ai:
        sb = ai["setbacks"]
        if any(v is not None for v in sb.values()):
            facts.append(Fact(kind="ai_read", id="zoning.setbacks", value=sb, section=ai["section"], as_of=ai["as_of"],
                              source_id="artifact.zoning_cache",
                              caveat="Read by AI from the district's bulk section; the notes give the conditions "
                                     "(e.g. abutting a residential district)."))
        else:
            facts.append(Fact(kind="unknown", id="zoning.setbacks", reason="not in the AI reading of the code; read "
                                                                           "the district's bulk section"))
        park = {k: v for k, v in (("residential", ai["parking_residential"]),
                                  ("commercial", ai["parking_commercial"])) if v}
        if park:
            facts.append(Fact(kind="ai_read", id="zoning.parking", value=park, section=ai["section"], as_of=ai["as_of"],
                              source_id="artifact.zoning_cache",
                              caveat="Read by AI; the parking chapter (17-10) and any transit-served reduction govern."))
        else:
            facts.append(Fact(kind="unknown", id="zoning.parking",
                              reason="not computed: the parking chapter (17-10) and transit-served relief apply"))
        for key, name in (("permitted_uses", "zoning.permitted_uses"), ("special_uses", "zoning.special_uses")):
            uses = ai[key]
            if uses:
                facts.append(Fact(kind="ai_read", id=name, value=uses[:USES_MAX], section=ai["section"],
                                  as_of=ai["as_of"], source_id="artifact.zoning_cache",
                                  caveat=f"Read by AI; {len(uses)} in all." if len(uses) > USES_MAX else "Read by AI."))
        if ai["notes"]:
            most, width = (COMPACT_NOTES_MAX, COMPACT_NOTE_MAX) if compact else (NOTES_MAX, NOTE_MAX)
            shown = ai["notes"][:most]
            facts.append(Fact(kind="ai_read", id="zoning.notes", value=[_clip(n, width) for n in shown],
                              section=ai["section"], as_of=ai["as_of"], source_id="artifact.zoning_cache",
                              caveat="Read by AI from the district's bulk section." + (
                                  f" {len(shown)} of {len(ai['notes'])} shown." if len(ai["notes"]) > len(shown)
                                  else "")))
        if ai["section"]:
            sources.append(F.code_source(ai["section"], ai["as_of"]))
    else:
        facts.append(Fact(kind="unknown", id="zoning.setbacks",
                          reason="no reading of the setbacks for this district; read its bulk section"))
        facts.append(Fact(kind="unknown", id="zoning.parking", reason="not computed: the parking chapter (17-10) "
                                                                     "and transit-served relief apply"))
    env = kept.get("envelope") or {}
    if env.get("footprint_sqft") and ai:
        facts.append(Fact(kind="calculation", id="deep.buildable_footprint", value=env["footprint_sqft"],
                          caveat="Lot area inside the AI-read setbacks, from the County outline: a screening drawing, "
                                 "not a survey" + ("; the front edge is a guess for this lot's shape" if
                                                   env.get("approximate") else "") + "."))
    adj = kept.get("adjacent") or {}
    if adj:
        facts.append(Fact(kind="record", id="deep.adjacent_zoning", value=adj, source_id="chi.zoning.districts",
                          caveat="Districts at points just outside the lot on each side."))
        src = F.source_for("chi.zoning.districts")
        if src:
            sources.append(src)
    facts += [
        Fact(kind="unknown", id="zoning.ground_floor_use", reason="ground-floor use rules (e.g. residential on the "
                                                                  "ground floor of a B district) are not checked; "
                                                                  "search the code"),
        Fact(kind="unknown", id="building_code", reason="The Chicago Building Code (Title 14B) is not checked."),
    ]
    return facts, used, sources


def _approval_section(kept: dict, compact: bool = False) -> tuple[list[Fact], dict[str, dict], list[Source]]:
    facts, used = _prov_facts(kept, _APPROVAL_IDS)
    sources: list[Source] = []
    ap = (kept.get("approval") or {})
    path = ap.get("pathway")
    if path:
        facts.append(Fact(kind="calculation", id="deep.approval_pathway",
                          value={"complexity": path.get("complexity"), "timeline": path.get("timeline"),
                                 "detail": _clip(path.get("detail")), "modifiers": path.get("modifiers") or []},
                          caveat="UrbanLayer's rule of thumb from the lot's overlays and the AI-read use lists; "
                                 "typical timelines, not a City determination or a promise."))
    unchecked = set(kept.get("unchecked_overlays") or [])
    if "planned_development" in unchecked and not ap.get("in_planned_development"):
        facts.append(Fact(kind="unknown", id="deep.planned_development",
                          reason="the planned-development map couldn't be checked today"))
    else:
        facts.append(Fact(kind="record", id="deep.planned_development", value=bool(ap.get("in_planned_development")),
                          source_id="chi.zoning.overlay.planned_development"))
    if unchecked & {"landmark_building", "historic_district"} and not ap.get("landmark"):
        facts.append(Fact(kind="unknown", id="deep.landmark", reason="the landmark maps couldn't be checked today"))
    else:
        facts.append(Fact(kind="record", id="deep.landmark", value=bool(ap.get("landmark")),
                          source_id="chi.zoning.overlay.landmark_building",
                          caveat="A Chicago Landmark building or district, or a historic district."))
    for key, fid in (("for", "deep.for"), ("against", "deep.against")):
        width = COMPACT_DETAIL_MAX if compact else SIGNAL_DETAIL_MAX
        every = kept.get(key) or []
        shown = every[:COMPACT_SIGNALS_MAX] if compact else every
        items = [{"signal": _clip(i.get("signal"), 200), "detail": _clip(i.get("detail"), width)} for i in shown]
        if items:
            facts.append(Fact(kind="calculation", id=fid, value=items,
                              caveat="UrbanLayer's rule-based reading of this lot's records; each signal rests on the "
                                     "facts in this result and the Profile, not on a person's review." + (
                                         f" {len(shown)} of {len(every)} shown." if len(every) > len(shown) else "")))
    ov = kept.get("open_violations")
    if ov is None:
        facts.append(Fact(kind="unknown", id="deep.open_violations",
                          reason="the City's violations at this address couldn't be checked"))
    else:
        facts.append(Fact(kind="record", id="deep.open_violations", value=ov, source_id="chi.violations",
                          caveat="Open building violations the City lists at this address."))
        src = F.source_for("chi.violations")
        if src:
            sources.append(src)
    keys = [i.get("key") for i in kept.get("checklist") or []]
    todo = [_CHECKS_TODO[k] for k in keys if k in _CHECKS_TODO]
    if todo:
        # One unknown for the buyer's own checks (Item 166): four facts carried the same "not checked" four times.
        facts.append(Fact(kind="unknown", id="deep.not_checked",
                          reason="Not checked by UrbanLayer, the buyer's own steps: " + "; ".join(todo) + "."))
    for k in keys:
        if k in _CHECKS_UNCHECKED:
            facts.append(Fact(kind="unknown", id=f"deep.check.{k}", reason=_CHECKS_UNCHECKED[k]))
    return facts, used, sources


def _money_section(kept: dict, compact: bool = False) -> tuple[list[Fact], dict[str, dict], list[Source]]:
    facts, used = _prov_facts(kept, _MONEY_IDS)
    sources: list[Source] = []
    m = kept.get("money") or {}
    nominal = kept.get("nominal_assessment")
    ls = kept.get("last_sale")
    multi = kept.get("multi_parcel_sale")
    if ls:
        facts.append(Fact(kind="record", id="deep.last_sale", value={"price": ls.get("price"), "date": ls.get("date")},
                          source_id="cook.assessor.sales", as_of=ls.get("date"),
                          caveat=f"The newest recorded sale of this lot alone of $10,000 or more (deed: "
                                 f"{ls.get('deed_type') or 'not given'})."))
    elif multi:
        facts.append(Fact(kind="unknown", id="deep.last_sale",
                          reason="no sale of this lot alone on record (see deep.multi_parcel_sale)"))
    if multi:
        # One deed for several parcels: the price is the whole group's, never this lot's (Item 164).
        facts.append(Fact(kind="record", id="deep.multi_parcel_sale",
                          value={"price": multi.get("price"), "date": multi.get("date"),
                                 "parcels": multi.get("parcels")},
                          source_id="cook.assessor.sales", as_of=multi.get("date"),
                          caveat=f"One price for {multi.get('parcels')} parcels sold together on one deed, not this "
                                 "lot's own price."))
    if ls or multi:
        src = F.source_for("cook.assessor.sales")
        if src:
            sources.append(src)
    elv = m.get("estimated_land_value")
    if elv and not nominal:
        facts.append(Fact(kind="calculation", id="deep.land_value",
                          value={"low": elv.get("low"), "high": elv.get("high")},
                          arithmetic=(f"${_n(elv.get('low_per_sqft'))}–${_n(elv.get('high_per_sqft'))} per land sq ft "
                                      f"(25th–75th percentile of {elv.get('sample_size')} vacant-land sales nearby) × "
                                      "the lot area"),
                          caveat="From nearby vacant-land sales only; not an appraisal."))
    cv = m.get("comp_valuation")
    comps = used.get("property.comps.median_price") or {}
    # The Profile's rule decides (Item 165): below 3 sales the median is withheld there (property.comps.median_price
    # is then unknown), so no summary of those sales is given here either.
    if cv and (cv.get("sample_size") or 0) >= 3 and comps.get("confidence") != "withheld":
        low = comps.get("confidence") == "low"
        facts.append(Fact(kind="calculation", id="deep.nearby_sales",
                          value={k: cv.get(k) for k in ("median_sale_price", "median_price_per_bldg_sqft",
                                                        "price_range_min", "price_range_max", "sample_size")
                                 if cv.get(k) is not None},
                          caveat=F.join_caveats(
                              f"{cv.get('comp_basis') or 'Nearby sales'}: same Assessor class family, any size"
                              + (", whole lots only (condominium units left out)" if cv.get("units_excluded")
                                 else " (a condominium unit counts)")
                              + ", so market context, not a valuation of this lot",
                              "low confidence (few sales)" if low else None)))
    facts.append(Fact(kind="unknown", id="deep.costs",
                      reason="Build cost, soft costs, financing, cap rates and a profit target are not returned: "
                             "UrbanLayer's calculator starts from stated industry assumptions the builder replaces. "
                             "Ask the user for their own numbers."))
    return facts, used, sources


def _market_section(kept: dict, compact: bool = False) -> tuple[list[Fact], dict[str, dict], list[Source]]:
    prov = kept["provenance"]
    ids = [k for k in prov if k.startswith(_MARKET_PREFIXES) and not k.startswith(_HUD)]
    facts, used = _prov_facts(kept, ids)
    hud = _hud_fact(prov)
    if hud is not None:
        fact, hud_used = hud
        facts.append(fact)
        used.update(hud_used)
    ca = kept.get("community_area_name")
    for group, row in (kept.get("area_sales") or {}).items():
        if row and row.get("median"):
            facts.append(Fact(kind="record", id=f"deep.area_sales.{group}", value=row["median"],
                              source_id="cook.assessor.sales", as_of=f"{row.get('year')}-12-31" if row.get("year") else None,
                              caveat=f"Median arm's-length sale price, {ca or 'the community area'}, {row.get('year')}, "
                                     f"n = {row.get('n')}."))
    nc = kept.get("new_construction")
    if nc:
        facts.append(Fact(kind="calculation", id="deep.new_construction.condo_per_sqft",
                          value={"value": nc.get("value"), "low": nc.get("low"), "high": nc.get("high")},
                          caveat=(f"What a new condo sells for per gross sq ft here: the area's condo median "
                                  f"({nc.get('level')}, n = {nc.get('n')}, {nc.get('years')}) × the citywide premium of "
                                  f"a unit's first sale ({nc.get('premium')}). An estimate with its band, not an "
                                  "appraisal.")))
        b = nc.get("building")
        if b:
            facts.append(Fact(kind="calculation", id="deep.new_construction.building_per_sqft",
                              value={"value": b.get("value"), "low": b.get("low"), "high": b.get("high")},
                              caveat=(f"What a new 2-6 unit building sells for whole, per building sq ft ({b.get('level')}, "
                                      f"n = {b.get('n')}; premium {b.get('premium')}). An estimate with its band.")))
    elif "new_construction" in (kept.get("inputs_unchecked") or []):
        facts.append(Fact(kind="unknown", id="deep.new_construction", reason="couldn't be read today"))
    if kept.get("area_sales"):
        src = F.source_for("cook.assessor.sales")
        if src:
            return facts, used, [src]
    return facts, used, []


_HUD = "area.rent.hud_safmr."
_BEDROOMS = {"0": "studio", "1": "1_bedroom", "2": "2_bedrooms", "3": "3_bedrooms", "4": "4_bedrooms"}


def _hud_fact(prov: dict[str, dict]) -> tuple[Fact, dict[str, dict]] | None:
    """HUD's five ZIP rents as one fact: the five entries carry the same 300-character caveat (Item 166)."""
    rows = {k: e for k, e in prov.items() if k.startswith(_HUD)}
    shown = {k: e for k, e in rows.items() if e.get("confidence") != "withheld" and e.get("value") is not None}
    if not shown:
        return None
    first = next(iter(shown.values()))
    value = {_BEDROOMS.get(k.rsplit(".", 1)[1], k.rsplit(".", 1)[1]): e["value"] for k, e in shown.items()}
    fact = F.fact_from_entry("area.rent.hud_safmr", {**first, "value": value})
    return fact, rows


_SECTION_FNS = {"build": _build_section, "approval": _approval_section, "money": _money_section,
                "market": _market_section}


def envelope_for(kept: dict, sections: list[str], *, compact: bool = False) -> Envelope:
    """The envelope for a kept analysis and the sections asked for. Pure. A result over the 16k cap is rebuilt
    compact (fewer, shorter AI notes and signal details); warnings are never trimmed (Item 166)."""
    pin = kept.get("pin")
    approximate = bool(kept.get("approximate"))
    facts: list[Fact] = []
    used: dict[str, dict] = {}
    extra_sources: list[Source] = []
    for s in sections:
        f, u, src = _SECTION_FNS[s](kept, compact)
        facts += f
        used.update(u)
        extra_sources += src
    facts += [Fact(kind="unknown", id=f"section.{s}", reason=f"not requested: call again with sections including "
                                                            f"'{s}'") for s in SECTIONS if s not in sections]

    warnings: list[Warning] = []
    if approximate:
        warnings.append(Warning(code="approximate", must_say=(
            "UrbanLayer could not confirm this parcel's identity; the figures may describe a neighboring lot.")))
    if any(f.kind == "ai_read" for f in facts):
        sec = (kept.get("ai") or {}).get("section")
        warnings.append(Warning(code="ai_read", must_say=(
            "The facts marked ai_read (setbacks, parking, uses, notes) were read from the code text by AI and "
            "haven't been checked by a person. Say so, and quote the code"
            + (f" (§{sec}, via get_code_section)" if sec else "") + " before relying on them.")))
    env = kept.get("envelope") or {}
    if "build" in sections and env.get("footprint_sqft") and env.get("approximate"):
        warnings.append(Warning(code="envelope_approximate", must_say=(
            "The buildable footprint is approximate: this lot's shape or front edge couldn't be read with confidence.")))
    withheld = [k for k, e in used.items() if e.get("confidence") == "withheld"]
    if withheld:
        warnings.append(Warning(code="withheld", must_say=(
            "Some figures are withheld because the evidence behind them is too thin (" + ", ".join(withheld)
            + "). Say they are not available; don't estimate them.")))
    low = [k for k, e in used.items() if e.get("confidence") == "low"]
    if low:
        warnings.append(Warning(code="low_confidence", must_say=(
            "These figures are low-confidence estimates; say so when you use them: " + ", ".join(low) + ".")))
    multi = kept.get("multi_parcel_sale")
    if multi and "money" in sections:
        warnings.append(Warning(code="multi_parcel_sale", must_say=(
            f"The ${_n(_whole(multi.get('price')))} sale on {multi.get('date')} was one price for {multi.get('parcels')} "
            "parcels sold together, not this lot alone; don't present it as this lot's price or value.")))
    if kept.get("nominal_assessment") and "money" in sections:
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

    sources = F.sources_for_entries(used)
    for s in extra_sources:
        if all((s.url, s.section) != (x.url, x.section) for x in sources):
            sources.append(s)
    for n in kept.get("coverage_notes") or []:
        if n.get("section") and all(s.section != n["section"] for s in sources):
            sources.append(F.code_source(n["section"]))
    sources = _one_code_source(sources)
    view = profile_link(pin=pin if not approximate else None, address=None) if pin else None
    if view:
        sources.append(Source(label="This lot's Property Profile and Deep analysis on UrbanLayer", url=view))
    cc = kept.get("code_currency") or {}
    since = cc.get("since")
    currency = CodeCurrency(date=cc.get("current_through"),
                            title17_amendments_since=since.get("title17") if since else None) if cc else None
    status = "approximate" if approximate else ("partial" if kept.get("partial_failures") else "ok")
    ident = Identity(status="approximate" if approximate else "verified", pin=None if approximate else pin,
                     candidates=[pin] if pin else [])
    env = Envelope(status=status, identity=ident, facts=facts, warnings=warnings, sources=sources,
                   code_current_through=currency, view_on_urbanlayer=view, sections=sections)
    if not compact and env.size(summary_text(env)) > MAX_CHARS:
        return envelope_for(kept, sections, compact=True)
    return env


def _one_code_source(sources: list[Source]) -> list[Source]:
    """The code's sections as one source: each section was its own entry with the same American Legal link (Item 166).
    Each fact still names its own section."""
    code = [s for s in sources if s.url == F.AMERICAN_LEGAL and s.section]
    if len(code) < 2:
        return sources
    sections = list(dict.fromkeys(s.section for s in code))
    as_of = next((s.as_of for s in code if s.as_of), None)
    merged = Source(label="Municipal Code of Chicago", url=F.AMERICAN_LEGAL, section=", ".join(sections), as_of=as_of)
    out, placed = [], False
    for s in sources:
        if s in code:
            if not placed:
                out.append(merged)
                placed = True
        else:
            out.append(s)
    return out


def building_envelope(pin: str, sections: list[str]) -> Envelope:
    return Envelope(
        status="building", identity=Identity(status="verified", pin=pin, candidates=[pin]),
        facts=[Fact(kind="unknown", id="deep_analysis", reason="still being built")],
        warnings=[Warning(code="building", must_say=(
            f"UrbanLayer is still building this lot's Deep analysis. Call get_deep_analysis again with the same PIN "
            f"in about {RETRY_AFTER_S} seconds; don't state any of its figures until then."))],
        retry_after_s=RETRY_AFTER_S, sections=sections, view_on_urbanlayer=profile_link(pin=pin, address=None))


def estimate_units(pin: str | None) -> int:
    """What a call will cost, before it runs: 1 for an analysis already built, 5 for a cold one."""
    try:
        p = clean_pin(pin)
    except BadInput:
        return limits.UNIT_LOOKUP
    return limits.UNIT_PROFILE_WARM if cached(p) else limits.UNIT_PROFILE_COLD


async def get_deep_analysis(pin: str | None, sections: list[str] | None, *, user_id: str, ticket) -> Envelope:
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
    key = ("mcp_deep", pin)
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
    if env.status in ("building", "not_found"):
        return env.warnings[0].must_say
    ident = env.identity
    head = f"Deep analysis for PIN {ident.pin}" if ident and ident.pin else "Deep analysis (parcel unconfirmed)"
    lines = [f"{head}: sections {', '.join(env.sections or [])}; {sum(f.kind != 'unknown' for f in env.facts)} "
             "facts, each labeled record, code rule, calculation, AI reading or unknown."]
    lines += [w.must_say for w in env.warnings]
    if env.view_on_urbanlayer:
        lines.append(f"Profile: {env.view_on_urbanlayer}")
    lines.append(env.disclaimer)
    return "\n".join(lines)
