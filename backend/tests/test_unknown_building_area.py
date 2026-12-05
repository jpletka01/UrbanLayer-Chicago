"""A building whose floor area isn't on record is not a vacant lot (Item 163).

1601 N Milwaukee Ave (PIN 14313320180000) has a two-story building and no floor area on record. The report read the
missing area as 0: "0% of allowed floor area used", a development surplus of the whole envelope, and the signals
"Vacant lot with full development capacity" / the vacant Opportunity Zone one. The rule now shared by the report, the
Deep analysis tab's payload and the MCP connector: a missing area on a lot that isn't vacant-land class (Assessor class
1-xx) is unknown; on vacant-land class it is still a vacant lot.
"""

from backend import report_i18n
from backend.deep_analysis import build_payload
from backend.models import (
    ContextObject,
    IncentivesSummary,
    PropertySummary,
    ReportData,
    ZoningStandards,
    ZoningSummary,
)
from backend.report_builder import (
    _compute_far_utilization,
    _synthesize_opportunities_constraints,
    bldg_area_unknown,
    is_vacant_lot,
)
from backend.zoning_extract import calculate_development_potential

T = report_i18n.make_translator("en")
VACANT_SIGNALS = {T("oc.vacant_full.signal"), T("oc.vacant_oz.signal")}


def _report(bldg_class: str | None, bldg_sqft: int | None, *, land: int = 3_000, far: float = 3.0) -> ReportData:
    prop = PropertySummary(pin="14313320180000", land_sqft=land, bldg_sqft=bldg_sqft, bldg_class=bldg_class)
    ctx = ContextObject(
        property=prop,
        parcel_zoning=ZoningSummary(zone_class="B3-3"),
        incentives=IncentivesSummary(in_opportunity_zone=True),
    )
    standards = ZoningStandards(far=far)
    bldg = None if bldg_area_unknown(prop) else (bldg_sqft or 0)
    r = ReportData(
        context=ctx, zoning_standards=standards, address="1601 N Milwaukee Ave",
        development_potential=calculate_development_potential(standards, land, bldg),
    )
    r.far_utilization = _compute_far_utilization(r)
    r.opportunities, r.constraints = _synthesize_opportunities_constraints(r)
    return r


def _signals(r: ReportData) -> set[str]:
    return {o["signal"] for o in r.opportunities + r.constraints}


# --- the rule ------------------------------------------------------------------------------------------------------

def test_rule_unknown_only_off_vacant_land_class():
    assert bldg_area_unknown(PropertySummary(pin="1", bldg_class="2-12", bldg_sqft=None))
    assert bldg_area_unknown(PropertySummary(pin="1", bldg_class=None, bldg_sqft=None))  # no class: can't say vacant
    assert not bldg_area_unknown(PropertySummary(pin="1", bldg_class="1-00", bldg_sqft=None))
    assert not bldg_area_unknown(PropertySummary(pin="1", bldg_class="2-12", bldg_sqft=0))
    assert not bldg_area_unknown(PropertySummary(pin="1", bldg_class="2-12", bldg_sqft=2_400))
    assert not bldg_area_unknown(None)
    assert is_vacant_lot(PropertySummary(pin="1", bldg_class="1-00", bldg_sqft=None))
    assert is_vacant_lot(PropertySummary(pin="1", bldg_class="2-12", bldg_sqft=0))
    assert not is_vacant_lot(PropertySummary(pin="1", bldg_class="5-17", bldg_sqft=None))
    assert not is_vacant_lot(None)


# --- a lot with a building and no floor area on record (1601 N Milwaukee) ------------------------------------------

def test_building_without_area_is_unknown_not_vacant():
    r = _report("5-17", None)
    fu = r.far_utilization
    assert fu["unknown"] is True and fu["vacant"] is False
    assert fu["utilization_pct"] is None and fu["existing_sqft"] is None and fu["unused_sqft"] is None
    assert fu["allowed_sqft"] == 9_000  # the allowance is still known
    assert r.development_potential.max_buildable_sqft == 9_000
    assert r.development_potential.development_surplus_sqft is None  # not "all 9,000 sq ft unused"
    assert not (_signals(r) & VACANT_SIGNALS)
    assert not any(o["signal"].startswith(T("oc.under_improved.signal", pct=0)[:12]) for o in r.opportunities)


def test_building_without_area_payload_and_pdf_say_unknown():
    r = _report("5-17", None)
    payload = build_payload(r, pin="14313320180000")
    assert payload["far_utilization"]["unknown"] is True
    assert payload["far_utilization"]["utilization_pct"] is None
    assert not ({i["signal"] for i in payload["for"] + payload["against"]} & VACANT_SIGNALS)

    from backend.main import render_report_html

    html = render_report_html(r, "en", report_date="December 5, 2026")
    assert "floor area isn&#39;t on record" in html
    assert "Vacant lot" not in html and "0% of the" not in html
    assert "Development surplus" not in html
    html_es = render_report_html(r.model_copy(update={"language": "es"}), "es", report_date="5 de diciembre de 2026")
    assert "no consta en los registros" in html_es and "Lote vacante" not in html_es


# --- a real vacant-land lot ----------------------------------------------------------------------------------------

def test_vacant_land_class_without_area_is_still_vacant():
    r = _report("1-00", None)
    fu = r.far_utilization
    assert fu["vacant"] is True and fu["unknown"] is False and fu["utilization_pct"] == 0
    assert r.development_potential.development_surplus_sqft == 9_000
    assert VACANT_SIGNALS <= _signals(r)

    from backend.main import render_report_html

    assert "Vacant lot" in render_report_html(r, "en", report_date="December 5, 2026")


def test_known_building_area_unchanged():
    r = _report("2-11", 2_000)
    fu = r.far_utilization
    assert fu["unknown"] is False and fu["vacant"] is False and fu["utilization_pct"] == 22
    assert r.development_potential.development_surplus_sqft == 7_000
    assert not (_signals(r) & VACANT_SIGNALS)
