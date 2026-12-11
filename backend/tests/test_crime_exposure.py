"""Crime patterns step 0.3 (decision Item 182): the allocation steps, the cell ledger and the suppression rule. Hermetic."""

import pytest

from backend.crime_patterns.exposure import (
    FLOORS,
    CellLedger,
    allocate,
    rate_bands,
    source_gap,
    suppress,
)


def test_whole_block_needs_no_allocation():
    a = allocate("A", [{"B": 5}, {}, {}, {"A": 1, "B": 1}])
    assert a.method == "whole" and a.shares == {"A": 1.0}


def test_split_block_uses_first_step_with_any_weight():
    # step 1 (units) has weight: it wins even though the later steps would split differently
    a = allocate(None, [{"A": 30, "B": 10}, {"A": 1}, {"B": 1}, {"A": 1, "B": 1}])
    assert a.method == "assessor" and a.shares == pytest.approx({"A": 0.75, "B": 0.25})
    # step 1 empty -> footprints
    assert allocate(None, [{}, {"A": 2, "B": 6}, {}, {"A": 1}]).method == "footprint"
    # steps 1-2 empty or zero -> land use
    a = allocate(None, [{"A": 0}, {}, {"B": 4}, {"A": 1}])
    assert a.method == "land_use" and a.shares == {"B": 1.0}
    # nothing but plain area -> the flagged fallback
    a = allocate(None, [{}, {}, {}, {"A": 1, "B": 3}])
    assert a.method == "area" and a.shares == pytest.approx({"A": 0.25, "B": 0.75})
    assert allocate(None, [{}, {}, {}, {}]) is None


def test_ledger_values_mix_and_fallback_share():
    led = CellLedger()
    led.add(100, allocate("A", []))  # whole block
    led.add(100, allocate(None, [{}, {}, {}, {"A": 1, "B": 1}]))  # area fallback, half to each
    assert led.value("A") == pytest.approx(150) and led.value("B") == pytest.approx(50)
    assert led.fallback_share("A") == pytest.approx(50 / 150) and led.fallback_share("B") == 1.0
    assert led.mix("A") == pytest.approx({"whole": 2 / 3, "area": 1 / 3})
    assert led.value("Z") == 0 and led.fallback_share("Z") == 0 and led.mix("Z") == {}
    led.add_direct("A", 10, "point")
    assert led.value("A") == pytest.approx(160)


def test_source_gap():
    assert source_gap(100, 70) == pytest.approx(0.30)
    assert source_gap(0, 0) == 0
    assert source_gap(0, 5) == 1.0


def test_rate_bands_are_quantiles_and_keep_none():
    out = rate_bands([None, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10], bands=5)
    assert out[0] is None
    assert out[1:] == [1, 1, 2, 2, 3, 3, 4, 4, 5, 5]


OK = {"denominator": 400, "floor": FLOORS["residential"], "fallback_share": 0.0, "band_dasymetric": 3, "band_plain": 3}


def test_clean_cell_is_shown():
    assert suppress(**OK).suppressed is False


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"denominator": 49}, "below_floor"),
        ({"fallback_share": 0.25}, "fallback_share"),  # at the line counts
        ({"band_plain": 4}, "band_depends_on_allocation"),
        ({"source_gap_value": 0.31}, "sources_disagree"),
    ],
)
def test_each_rule_suppresses_on_its_own(change, reason):
    r = suppress(**{**OK, **change})
    assert r.suppressed and r.reasons == (reason,)


def test_edges_that_do_not_suppress():
    assert not suppress(**{**OK, "denominator": 50}).suppressed  # the floor itself is allowed
    assert not suppress(**{**OK, "fallback_share": 0.2499}).suppressed
    assert not suppress(**{**OK, "source_gap_value": 0.30}).suppressed  # exactly 30% is not "more than"
    assert not suppress(**{**OK, "source_gap_value": 0.6, "gap_resolved": True}).suppressed  # one source shown right


def test_reasons_accumulate():
    r = suppress(denominator=5, floor=50, fallback_share=0.9, band_dasymetric=None, band_plain=2, source_gap_value=0.5)
    assert r.suppressed and set(r.reasons) == {"below_floor", "fallback_share", "band_depends_on_allocation", "sources_disagree"}
