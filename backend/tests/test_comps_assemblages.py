"""Separate deeds of one purchase count as one comparable sale (decision Item 176).

Near 1601 N Milwaukee Ave three neighboring parcels sold to one buyer on 2026-03-05 on three deeds (documents
2607227001-003), priced $1,780,247, $1,144,444 and $2,225,309: allocations of one purchase, which the County flags
as single-parcel sales, so they read as three comps and the middle one became the median. Every source is mocked
(the conftest guard fails network calls)."""

from unittest.mock import AsyncMock, patch

import pytest

from backend.retrieval.property import comps_far, sales
from backend.retrieval.property.sales import group_assemblages, nearby_comparable_sales

PARCELS = [
    {"pin": "17062000750000", "class": "597", "lat": "41.9115", "lon": "-87.6790"},
    {"pin": "17061070320000", "class": "597", "lat": "41.9120", "lon": "-87.6785"},
    {"pin": "17062000770000", "class": "597", "lat": "41.9116", "lon": "-87.6791"},
    {"pin": "17062000790000", "class": "597", "lat": "41.9117", "lon": "-87.6792"},
    {"pin": "17062070300000", "class": "517", "lat": "41.9118", "lon": "-87.6793"},
]
# As the County's sales dataset returns them (newest first); buyer names are public records, read for grouping only.
SALES = [
    {"pin": "17062000750000", "sale_date": "2026-09-30T00:00:00.000", "sale_price": "4125000.0", "class": "597",
     "doc_no": "2627511103", "buyer_name": "BBBTB BUCKTOWN LLC, AN ILLINOIS LIMITED LIABILITY COMPANY"},
    {"pin": "17061070320000", "sale_date": "2026-05-13T00:00:00.000", "sale_price": "16300000.0", "class": "597",
     "doc_no": "2613301001", "buyer_name": "OTHER BUYER LLC"},
    {"pin": "17062000770000", "sale_date": "2026-03-05T00:00:00.000", "sale_price": "1144444", "class": "597",
     "doc_no": "2607227002", "buyer_name": "NM STORES LLC"},
    {"pin": "17062000790000", "sale_date": "2026-03-05T00:00:00.000", "sale_price": "2225309", "class": "597",
     "doc_no": "2607227003", "buyer_name": "NM STORES LLC"},
    {"pin": "17062070300000", "sale_date": "2026-03-05T00:00:00.000", "sale_price": "1780247", "class": "517",
     "doc_no": "2607227001", "buyer_name": "NM Stores, LLC"},
]


def _fake_socrata(sales_rows):
    async def fake(dataset, params, **kw):
        where = params.get("$where", "")
        if "lat between" in where:
            return PARCELS
        if "sale_date" in where:
            return sales_rows
        return []
    return fake


@pytest.mark.asyncio
async def test_three_deeds_of_one_purchase_are_one_comp():
    with patch.object(sales, "socrata_get", side_effect=_fake_socrata(SALES)):
        out = await nearby_comparable_sales(41.9108, -87.6777, "5", whole_lots=True)
    s = out["summary"]
    assert s["sales_volume"] == 3  # three transactions, not five deeds
    assert s["comp_assemblages"] == 1
    assert s["median_sale_price"] == 5150000  # the purchase's sum, not one allocation
    assert "1 purchase of several parcels on separate deeds counted once" in s["comp_basis"]
    merged = [c for c in out["sales"] if c.get("parcels_in_sale")]
    assert len(merged) == 1
    m = merged[0]
    assert m["sale_price"] == 1144444 + 2225309 + 1780247
    assert m["parcels_in_sale"] == 3
    assert sorted(m["parcel_pins"]) == ["17062000770000", "17062000790000", "17062070300000"]
    assert m["sale_type"] is None  # classes 597 and 517 sold together: no one type


@pytest.mark.asyncio
async def test_no_buyer_name_or_document_number_is_ever_returned():
    with patch.object(sales, "socrata_get", side_effect=_fake_socrata(SALES)):
        out = await nearby_comparable_sales(41.9108, -87.6777, "5", whole_lots=True)
    text = repr(out)
    assert "NM STORES" not in text.upper() and "BUCKTOWN" not in text.upper()
    assert "2607227" not in text and not any(k.startswith("_") for c in out["sales"] for k in c)


def _comp(pin, date, price, buyer, doc, land=None):
    return {"pin": pin, "sale_date": date, "sale_price": price, "land_sqft": land, "bldg_sqft": None,
            "sale_type": None, "distance_mi": 0.1, "_buyer": sales._buyer_key(buyer), "_doc": doc}


def test_the_same_trustee_on_the_same_day_with_far_apart_documents_stays_apart():
    """A land trust buys unrelated lots the same day: its deeds are recorded far apart."""
    comps = [_comp("1", "2026-03-05", 300000, "CHICAGO TITLE LAND TRUST CO", 2607227001),
             _comp("2", "2026-03-05", 900000, "Chicago Title Land Trust Co.", 2607298440)]
    out, merged = group_assemblages(comps)
    assert merged == 0 and [c["pin"] for c in out] == ["1", "2"]


def test_another_buyer_or_another_day_stays_apart():
    comps = [_comp("1", "2026-03-05", 300000, "A LLC", 100),
             _comp("2", "2026-03-05", 300000, "B LLC", 101),
             _comp("3", "2026-03-06", 300000, "A LLC", 102)]
    out, merged = group_assemblages(comps)
    assert merged == 0 and len(out) == 3


def test_no_buyer_name_never_groups():
    comps = [_comp("1", "2026-03-05", 300000, "", 100), _comp("2", "2026-03-05", 300000, None, 101)]
    assert group_assemblages(comps)[1] == 0


def test_land_is_summed_only_when_every_parcel_has_it():
    known = [_comp("1", "d", 100, "A", 1, land=2000), _comp("2", "d", 300, "A", 2, land=3000)]
    m = group_assemblages(known)[0][0]
    assert m["land_sqft"] == 5000 and m["price_per_land_sqft"] == 0.08
    partial = [_comp("1", "d", 100, "A", 1, land=2000), _comp("2", "d", 300, "A", 2)]
    m = group_assemblages(partial)[0][0]
    assert m["land_sqft"] is None and m["price_per_land_sqft"] is None


def test_a_gap_splits_one_buyers_deeds_into_two_purchases():
    comps = [_comp(str(i), "d", 100, "A", doc) for i, doc in enumerate([10, 11, 40, 42])]
    out, merged = group_assemblages(comps)
    assert merged == 2 and [c["parcels_in_sale"] for c in out] == [2, 2]


@pytest.mark.asyncio
async def test_land_backfill_sums_every_parcel_or_leaves_it_unknown():
    areas = {"17062000770000": 3000, "17062000790000": 5000, "17062070300000": 4000}

    async def geom(pin):
        return {"land_sqft_geom": areas.get(pin)}

    whole = {"pin": "17062000770000", "parcel_pins": list(areas), "land_sqft": None}
    with patch.object(comps_far, "get_parcel_geometry_facts", new=AsyncMock(side_effect=geom)):
        await comps_far._fill_missing_land_area([whole])
    assert whole["land_sqft"] == 12000 and whole["land_sqft_source"] == "geometry"

    areas["17062070300000"] = None
    missing = {"pin": "17062000770000", "parcel_pins": list(areas), "land_sqft": None}
    with patch.object(comps_far, "get_parcel_geometry_facts", new=AsyncMock(side_effect=geom)):
        await comps_far._fill_missing_land_area([missing])
    assert missing["land_sqft"] is None  # one parcel's area under the whole price would overstate it


def test_one_buyer_written_several_ways_is_one_buyer():
    assert sales._buyer_key("NM STORES LLC") == sales._buyer_key("NM Stores, LLC") == "NM STORES"
    assert sales._buyer_key("BBBTB BUCKTOWN LLC, AN ILLINOIS LIMITED LIABILITY COMPANY") == "BBBTB BUCKTOWN"
    assert sales._buyer_key("CHICAGO TITLE LAND TRUST CO") == "CHICAGO TITLE LAND TRUST CO"
    assert sales._buyer_key(None) == "" and sales._buyer_key("LLC") == ""
