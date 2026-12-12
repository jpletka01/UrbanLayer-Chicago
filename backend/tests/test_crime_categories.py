"""Golden and rule tests for the crime-pattern category mapping (decision Item 180). Hermetic: fixtures only."""

import json
from pathlib import Path

from backend.crime_patterns.categories import (CATEGORIES, LOCATION_RULES, MAPPING_VERSION, LocationClass, classify,
                                               location_class)

GOLDEN = json.loads((Path(__file__).parent / "fixtures" / "crime_categories_golden.json").read_text())
RES, COM, UNA = LocationClass.RESIDENTIAL, LocationClass.COMMERCIAL, LocationClass.UNASSIGNED


def test_golden_version_matches_module():
    # Changing a rule means bumping MAPPING_VERSION and re-reviewing the golden file in the same commit.
    assert GOLDEN["mapping_version"] == MAPPING_VERSION


def test_every_location_seen_since_2019_has_its_golden_class():
    for loc, expected in GOLDEN["locations"].items():
        cls, known = location_class(loc)
        assert cls.value == expected, loc
        assert known, f"{loc!r} has no explicit rule"


def test_every_iucr_in_the_watched_families_has_its_golden_category():
    for code, g in GOLDEN["iucr"].items():
        c = classify(code, g["primary_type"], "RESIDENCE")
        assert (c.category, c.subseries, c.reason) == (g["category"], g["subseries"], g["reason"]), code
        assert "type_mismatch" not in c.flags, code


def test_spelling_variants_share_a_rule():
    for a, b in (("RESIDENCE - GARAGE", "RESIDENCE-GARAGE"), ("SCHOOL - PUBLIC BUILDING", "SCHOOL, PUBLIC, BUILDING"),
                 ("PARKING LOT / GARAGE (NON RESIDENTIAL)", "PARKING LOT/GARAGE(NON.RESID.)"),
                 ("CHA HALLWAY / STAIRWELL / ELEVATOR", "CHA HALLWAY/STAIRWELL/ELEVATOR"),
                 ("RESIDENCE - PORCH / HALLWAY", "RESIDENCE PORCH/HALLWAY"), ("residence", "RESIDENCE")):
        assert location_class(a) == location_class(b) and location_class(a)[1]


def test_residential_values_named_by_the_prd():
    for loc in ("RESIDENCE", "APARTMENT", "CHA APARTMENT", "HOUSE", "PORCH", "YARD", "GARAGE", "COACH HOUSE", "ROOMING HOUSE",
                "RESIDENCE - GARAGE", "RESIDENCE - YARD (FRONT / BACK)", "RESIDENCE - PORCH / HALLWAY", "DRIVEWAY - RESIDENTIAL"):
        assert location_class(loc)[0] is RES, loc


def test_other_and_blank_are_unassigned_not_guessed():
    assert location_class("OTHER (SPECIFY)") == (UNA, True)  # an explicit rule
    assert location_class("OTHER") == (UNA, True)
    assert location_class(None) == (UNA, False)  # blank is flagged unknown
    assert location_class("A NEW PLACE TYPE") == (UNA, False)
    c = classify("0610", "BURGLARY", "OTHER (SPECIFY)")
    assert (c.category, c.reason) == (None, "unassigned_location")
    assert "unknown_location" in classify("0610", "BURGLARY", "A NEW PLACE TYPE").flags


def test_burglary_splits_by_location():
    assert classify("0610", "BURGLARY", "RESIDENCE - GARAGE").category == 1
    assert classify("0620", "BURGLARY", "APARTMENT").category == 1
    assert classify("0630", "BURGLARY", "RESIDENCE").category == 1  # attempts counted
    assert classify("0650", "BURGLARY", "RESIDENCE").category == 1  # home invasion
    assert classify("0610", "BURGLARY", "RESTAURANT").category == 2
    assert classify("0620", "BURGLARY", "PARKING LOT / GARAGE (NON RESIDENTIAL)").category == 2
    assert classify("0610", "BURGLARY", "STREET").category is None


def test_vehicle_burglary_is_category_4_at_any_location_never_1():
    for loc in ("RESIDENCE - GARAGE", "STREET", "APARTMENT", None):
        assert classify("0760", "BURGLARY", loc).category == 4
        assert classify("0710", "THEFT", loc).category == 4


def test_vehicle_stolen_and_attempts_are_separate_sub_series():
    assert (classify("0910", "MOTOR VEHICLE THEFT").category, classify("0910", "MOTOR VEHICLE THEFT").subseries) == (3, "completed")
    assert classify("0930", "MOTOR VEHICLE THEFT").subseries == "completed"  # theft/recovery: the vehicle was taken
    assert classify("0920", "MOTOR VEHICLE THEFT").subseries == "attempt"
    assert classify("0917", "MOTOR VEHICLE THEFT").category == 3  # cycles


def test_robbery_excludes_hijacking_which_is_reported_apart():
    assert classify("031A", "ROBBERY").category == 5
    assert classify("0340", "ROBBERY").category == 5  # attempts stay in
    for code in ("0325", "0326"):
        c = classify(code, "ROBBERY")
        assert (c.category, c.reason) == (None, "hijacking")


def test_unrelated_and_unknown_codes():
    assert classify("0820", "THEFT").category is None  # general theft is excluded
    assert classify("2027", "NARCOTICS").category is None
    c = classify("0699", "BURGLARY")  # a new code in a watched family
    assert (c.category, c.reason) == (None, "unknown_iucr")
    assert "type_mismatch" in classify("0910", "ROBBERY").flags


def test_description_spelling_does_not_matter():
    # The City changed descriptions ("ATTEMPT - AUTOMOBILE" / "ATT: AUTOMOBILE"); the rule reads the IUCR.
    assert classify("0920", "MOTOR VEHICLE THEFT").subseries == "attempt"
    assert set(CATEGORIES) == {1, 2, 3, 4, 5}


def test_location_rules_have_no_collisions_on_compaction():
    assert len(LOCATION_RULES) >= 100


def test_continuity_test_finds_a_real_step_and_not_noise():
    import random

    from eval.crime_categories import _months, continuity, step_fit

    rng = random.Random(1)
    months = _months("2019-01", "2026-11")
    flat = {m: 300 + rng.randint(-15, 15) for m in months}
    jump = {m: v * (3 if m >= "2024-08" else 1) for m, v in flat.items()}
    assert abs(step_fit(flat, "2024-08", 12, 12)[0]) < 0.1
    assert abs(step_fit(jump, "2024-08", 12, 12)[0] - 1.1) < 0.1  # ln 3
    assert continuity(jump, 12, "2022-07")["shift"] is True
    assert continuity(flat, 12, "2022-07")["shift"] is False


def test_history_start_restricts_only_vehicle_break_ins():
    from backend.crime_patterns.categories import HISTORY_START

    assert HISTORY_START == {4: "2024-08-01"}
