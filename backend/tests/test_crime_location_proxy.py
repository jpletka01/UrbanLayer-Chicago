"""The Q2 proxy's pure rules (decision Item 185). Hermetic: hand-written rows only."""

from eval.crime_location_proxy import address_key, block_key, block_verdict, parcel_side, score


def test_block_label_and_address_meet_on_the_same_hundred_block():
    assert block_key("012XX N MILWAUKEE AVE") == address_key("1234 N MILWAUKEE AV") == (12, "N", "MILWAUKEE AVE")
    assert block_key("0000X W TEST ST") is None  # not the portal's form
    assert address_key("~950 W 63RD PL") != address_key("950 W 63RD ST")
    assert address_key("5 N STATE ST")[0] == 0


def test_parcel_classes():
    assert parcel_side("2-99", False) == parcel_side("3-15", False) == "res"
    assert parcel_side("5-17", False) == parcel_side("EX", False) == "non"
    assert parcel_side("2-12", False) == "mixed"
    assert parcel_side("1-00", False) is None and parcel_side("5-90", False) is None and parcel_side("2-03", True) is None


def test_block_verdict_needs_four_fifths():
    assert block_verdict(["res"] * 4 + ["non"]) == "residential"
    assert block_verdict(["non"] * 4 + ["mixed"]) == "commercial"
    assert block_verdict(["res"] * 3 + ["non"]) == "ambiguous"
    assert block_verdict([]) == "no_match"


def test_score_counts_only_unambiguous_claims():
    sides = {(1, "N", "A ST"): ["res"] * 5, (2, "N", "A ST"): ["res", "non"]}
    rows = [{"block": "001XX N A ST", "rule": "residential"}, {"block": "001XX N A ST", "rule": "commercial"},
            {"block": "001XX N A ST", "rule": "unassigned"}, {"block": "002XX N A ST", "rule": "residential"}]
    s = score(rows, sides)
    assert (s["agree"], s["scored"], s["blocks"]) == (1, 2, {"residential": 3, "ambiguous": 1})
    assert s["agreement_counting_unassigned"] == 1 / 3
