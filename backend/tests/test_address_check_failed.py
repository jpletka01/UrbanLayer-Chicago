"""A failed Address Points check is a failure, never an ordinary approximate match (PRD §12 #5, Item 174).

Address Points used to return None on a query error, so the resolver fell through to the geocoder and the Profile
looked like a normal "Approximate match". Now the resolver records the failed source (``ResolvedLocation.unchecked``),
identity reconciliation carries ``address_check_failed``, and the payload says "parcel address check" under
"couldn't check". Every source is mocked."""

from unittest.mock import AsyncMock, patch

import pytest

from backend import main
from backend.connector.find_parcel import envelope_for
from backend.data_health import failures
from backend.models import ContextObject, PropertySummary
from backend.resolution import build_resolution

pytestmark = pytest.mark.asyncio

GEOCODE = (41.88, -87.63)


@pytest.fixture(autouse=True)
def _no_candidate_lookups():
    with patch("backend.retrieval.property.address_points.address_point_pins", new=AsyncMock(return_value=[])), \
         patch("backend.retrieval.property.parcel_addresses.assessor_address_pins", new=AsyncMock(return_value=[])):
        yield


def _down():
    return AsyncMock(side_effect=RuntimeError("portal down"))


async def test_a_failed_address_points_query_is_recorded_not_read_as_a_miss():
    with patch("backend.retrieval.property.address_points.address_to_pin", new=_down()), \
         patch("backend.retrieval.property.parcel_addresses.assessor_address_to_pin",
               new=AsyncMock(return_value=None)), \
         patch.object(main, "geocode_address", new=AsyncMock(return_value=GEOCODE)):
        rl = await main._resolve_location(address="642 W Belden Ave")
    assert rl.confidence == "approximate" and rl.method == "geocode_nearest"
    assert rl.unchecked == ("address_points",)


async def test_both_address_sources_failing_are_both_recorded():
    with patch("backend.retrieval.property.address_points.address_to_pin", new=_down()), \
         patch("backend.retrieval.property.parcel_addresses.assessor_address_to_pin", new=_down()), \
         patch.object(main, "geocode_address", new=AsyncMock(return_value=GEOCODE)):
        rl = await main._resolve_location(address="642 W Belden Ave")
    assert rl.unchecked == ("address_points", "assessor_addresses")


async def test_a_checked_miss_leaves_nothing_unchecked():
    with patch("backend.retrieval.property.address_points.address_to_pin", new=AsyncMock(return_value=None)), \
         patch("backend.retrieval.property.parcel_addresses.assessor_address_to_pin",
               new=AsyncMock(return_value=None)), \
         patch.object(main, "geocode_address", new=AsyncMock(return_value=GEOCODE)):
        rl = await main._resolve_location(address="642 W Belden Ave")
    assert rl.confidence == "approximate" and rl.unchecked == ()


def _data(pin14):
    return {"context": ContextObject(property=PropertySummary(pin14=pin14) if pin14 else None),
            "comparables": None, "partial_failures": [], "failed_sources": []}


async def _scorecard(rl, data, *, matches):
    with patch.object(main, "_resolve_location", new=AsyncMock(return_value=rl)), \
         patch.object(main, "_fetch_scorecard_data", new=AsyncMock(return_value=data)), \
         patch("backend.retrieval.property.address_points.parcel_address_matches", new=matches):
        return await main.scorecard(address=rl.address)


async def test_the_profile_says_the_address_check_failed():
    rl = main.ResolvedLocation(*GEOCODE, "642 W Belden Ave", None, "approximate", "geocode_nearest",
                               ("address_points",))
    out = await _scorecard(rl, _data("14331030120000"), matches=AsyncMock(return_value=False))
    assert out["resolved_confidence"] == "approximate"
    assert out["address_check_failed"] is True
    assert "parcel address check" in out["partial_failures"]
    assert {"key": "address_check", "labels": ["parcel address check"]} in out["failed_sources"]
    assert out["resolution"]["address_check_failed"] is True


async def test_a_failed_round_trip_is_not_a_mismatch():
    """The nearest parcel's own address couldn't be read: withheld, but said as a failed check."""
    rl = main.ResolvedLocation(*GEOCODE, "642 W Belden Ave", None, "approximate", "geocode_nearest")
    out = await _scorecard(rl, _data("14331030110000"), matches=_down())
    assert out["resolved_pin"] is None and out["nearest_parcel_unverified"] is True
    assert out["resolution"]["unverified_reason"] == "address_check_failed"
    assert out["address_check_failed"] is True
    assert "parcel address check" in out["partial_failures"]


async def test_an_ordinary_approximate_match_says_nothing_failed():
    rl = main.ResolvedLocation(*GEOCODE, "481 W Deming Pl", None, "approximate", "geocode_nearest")
    out = await _scorecard(rl, _data("14283180160000"), matches=AsyncMock(return_value=False))
    assert out["address_check_failed"] is False
    assert out["resolution"]["unverified_reason"] == "nearest_parcel_address_mismatch"
    assert "parcel address check" not in out["partial_failures"]


async def test_a_failure_that_changed_nothing_is_not_reported():
    """Address Points failed but the nearest parcel round-tripped: the identity is confirmed."""
    rl = main.ResolvedLocation(*GEOCODE, "642 W Belden Ave", None, "approximate", "geocode_nearest",
                               ("address_points",))
    out = await _scorecard(rl, _data("14331030110000"), matches=AsyncMock(return_value=True))
    assert out["resolved_confidence"] == "authoritative"
    assert out["address_check_failed"] is False


async def test_the_first_screen_carries_the_flag():
    rl = main.ResolvedLocation(*GEOCODE, "642 W Belden Ave", None, "approximate", "geocode_nearest",
                               ("address_points",))
    with patch.object(main, "lookup_zoning", new=AsyncMock(return_value=None)):
        out = await main._scorecard_first_payload("642 W Belden Ave", None, None, None, rl=rl)
    assert out["address_check_failed"] is True


async def test_old_lookup_tokens_still_load():
    from backend import profile_parts

    rec = profile_parts._record_from_claims({
        "i": "x", "a": "642 W Belden Ave", "rl": [*GEOCODE, "642 W Belden Ave", None, "approximate", "geocode_nearest"],
        "id": [None, "approximate", "geocode_nearest", True, "nearest_parcel_address_mismatch"],
    })
    assert rec.rl.unchecked == () and rec.identity.address_check_failed is False
    rec.rl = rec.rl._replace(unchecked=("address_points",))
    claims = profile_parts._claims(rec)
    assert claims["rl"][6] == ["address_points"] and len(claims["id"]) == 6
    assert profile_parts._record_from_claims(claims).rl.unchecked == ("address_points",)


def test_the_connector_warns_of_a_failed_check():
    record = build_resolution(address="642 W Belden Ave", method="geocode_nearest", lat=GEOCODE[0], lon=GEOCODE[1],
                              pin=None, confidence="approximate", address_check_failed=True)
    env = envelope_for(record, address="642 W Belden Ave")
    assert [w.code for w in env.warnings] == ["address_check_failed"]
    assert "couldn't check" in env.warnings[0].must_say
    plain = envelope_for(build_resolution(address="x", method="geocode_nearest", lat=1, lon=1, pin=None,
                                          confidence="approximate"), address="x")
    assert [w.code for w in plain.warnings] == ["approximate"]


def test_the_label_has_a_key_and_a_module():
    assert failures.key_for_label("parcel address check") == "address_check"
    assert failures.MODULES["address_check"] == "economics"
