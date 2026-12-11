"""Comparable sales leave condominium unit PINs out for a whole-lot subject (PRD §12 #9, decision Item 173).

A run near 1601 N Milwaukee Ave (a whole commercial building) used to put a $455,000 class-599 unit beside a
$1,175,000 building. Every source is mocked (the conftest guard fails network calls)."""

from unittest.mock import patch

import pytest

from backend.retrieval.property import sales
from backend.retrieval.property.sales import is_unit_pin, nearby_comparable_sales, subject_is_whole_lot


def test_a_unit_pin_is_numbered_from_1001_or_classed_as_a_condominium():
    assert is_unit_pin("14313320181001")
    assert is_unit_pin("14-31-332-018-1003")
    assert is_unit_pin("14313320187001")
    assert is_unit_pin("14313320180000", "599")  # a unit class on a whole-lot PIN still counts
    assert is_unit_pin("14313320180000", "299")
    assert not is_unit_pin("14313320180000", "592")
    assert not is_unit_pin("14313320188001", "590")  # 8001 up = a leasehold, a whole building
    assert not is_unit_pin("1431332018", "211")  # a 10-digit PIN has no unit digits
    assert not is_unit_pin(None, None)


def test_the_subject_decides_whole_lot():
    assert subject_is_whole_lot("14313320180000", "592")  # 1601 N Milwaukee
    assert subject_is_whole_lot("14331030110000", "205")  # 642 W Belden
    assert subject_is_whole_lot(None, "211")  # a withheld PIN: the class decides
    assert not subject_is_whole_lot("14331080391001", "299")
    assert not subject_is_whole_lot(None, "599")


PARCELS = [
    {"pin": "14313320180000", "class": "592", "lat": "41.9108", "lon": "-87.6777"},
    {"pin": "14313320191001", "class": "599", "lat": "41.9109", "lon": "-87.6778"},
    {"pin": "14313320200000", "class": "597", "lat": "41.9110", "lon": "-87.6779"},
    {"pin": "14313320210000", "class": "597", "lat": "41.9107", "lon": "-87.6776"},
]
SALES = [
    {"pin": "14313320191001", "sale_date": "2025-05-01", "sale_price": "455000", "class": "599"},
    {"pin": "14313320200000", "sale_date": "2025-03-01", "sale_price": "1175000", "class": "597"},
    # Classed as a unit when it sold (converted since): left out too.
    {"pin": "14313320210000", "sale_date": "2024-11-01", "sale_price": "390000", "class": "599"},
]


def _socrata():
    calls: list[dict] = []

    async def fake(dataset, params, **kw):
        calls.append(params)
        where = params.get("$where", "")
        if "lat between" in where:
            rows = PARCELS
            if "NOT IN" in where:
                rows = [p for p in rows if p["class"] not in sales.CONDO_UNIT_CLASSES]
            return rows
        if "sale_date" in where:
            return SALES
        return []

    return fake, calls


@pytest.mark.asyncio
async def test_a_whole_lot_subject_gets_no_unit_sales_and_an_honest_n():
    fake, calls = _socrata()
    with patch.object(sales, "socrata_get", side_effect=fake):
        out = await nearby_comparable_sales(41.9108, -87.6777, "5", whole_lots=True)
    assert [c["pin"] for c in out["sales"]] == ["14313320200000"]
    s = out["summary"]
    assert s["sales_volume"] == 1 and s["median_sale_price"] == 1175000
    assert s["comp_units_excluded"] is True
    assert s["comp_basis"].startswith("Class 5xx whole-lot sales within")
    parcel_q = calls[0]
    assert "class NOT IN ('299','399','599')" in parcel_q["$where"]
    assert parcel_q["$order"].startswith("(lat-41.9108)")  # nearest first, not an arbitrary slice
    assert "14313320191001" not in calls[1]["$where"]  # no unit asked for


@pytest.mark.asyncio
async def test_a_unit_subject_keeps_the_class_family_and_a_separate_cache_entry():
    fake, _ = _socrata()
    with patch.object(sales, "socrata_get", side_effect=fake):
        units_ok = await nearby_comparable_sales(41.9108, -87.6777, "5")
        whole = await nearby_comparable_sales(41.9108, -87.6777, "5", whole_lots=True)
    assert {c["pin"] for c in units_ok["sales"]} == {"14313320191001", "14313320200000", "14313320210000"}
    assert units_ok["summary"]["comp_units_excluded"] is False
    assert units_ok["summary"]["comp_basis"].startswith("Class 5xx sales within")
    assert len(whole["sales"]) == 1


@pytest.mark.asyncio
async def test_the_sales_query_keeps_the_nearest_order():
    parcels = [{"pin": f"1431332{i:03d}0000", "class": "211", "lat": "41.9", "lon": "-87.6"} for i in range(120)]
    asked: list[str] = []

    async def fake(dataset, params, **kw):
        where = params.get("$where", "")
        if "lat between" in where:
            return parcels
        if "sale_date" in where:
            asked.append(where)
        return []

    with patch.object(sales, "socrata_get", side_effect=fake):
        await sales._query_comps(41.9, -87.6, "2", 3, 0.004, 10, None, whole_lots=True)
    inside = asked[0][asked[0].index("(") + 1:asked[0].index(")")]
    pins = [p.strip("'") for p in inside.split(",")]
    assert pins == [p["pin"] for p in parcels[: sales._SALES_PINS]]


@pytest.mark.asyncio
async def test_the_profile_and_the_report_pass_the_subject(monkeypatch):
    """Both callers ask for whole lots when the subject is a whole lot (the Profile via _scorecard_comparables)."""
    from types import SimpleNamespace

    from backend import main

    seen = {}

    async def fake_comps(lat, lon, prefix, **kw):
        seen.update(kw)
        return {"summary": {}, "sales": []}

    monkeypatch.setattr(sales, "nearby_comparable_sales", fake_comps)
    ctx = SimpleNamespace(property=SimpleNamespace(bldg_class="592", pin14="14313320180000"), parcel_zoning=None)
    assert await main._scorecard_comparables(ctx, 41.9108, -87.6777) is None
    assert seen == {"whole_lots": True}
    ctx.property = SimpleNamespace(bldg_class="299", pin14="14331080391001")
    await main._scorecard_comparables(ctx, 41.92, -87.64)
    assert seen == {"whole_lots": False}
