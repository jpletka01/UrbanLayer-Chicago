"""The five crime categories as versioned, tested definitions (crime patterns PRD §4, decision Item 180).

Pure functions, no I/O. An incident of the City's ``ijzp-q8t2`` dataset is classified from three fields:
``iucr`` (the code; stable across the City's spelling changes of the description), ``primary_type`` (a
consistency check only) and ``location_description`` (only for burglary, to split residential from commercial).

Categories (PRD §4):
  1 residential burglary   IUCR 0610/0620/0630/0650 at a RESIDENTIAL location
  2 commercial burglary    the same codes at a COMMERCIAL location
  3 vehicle stolen         MOTOR VEHICLE THEFT; sub-series ``completed`` (incl. theft/recovery) and ``attempt``
  4 break-ins to vehicles  IUCR 0710 (theft from motor vehicle) + 0760 (burglary from motor vehicle), any location
  5 robbery of a person    ROBBERY, except vehicular hijacking (0325/0326), which is reported apart

Burglary at a location that is neither (street, alley, vacant lot, "OTHER (SPECIFY)", blank, ...) belongs to
neither category 1 nor 2 and is counted as ``unassigned_location`` so the share stays visible.

Bump ``MAPPING_VERSION`` on any change to a rule, and update the golden fixture in the same commit.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

MAPPING_VERSION = "2026-12-11.1"


class LocationClass(str, Enum):
    RESIDENTIAL = "residential"  # a home: house, apartment, its garage, porch, yard, driveway, a CHA unit or hallway
    COMMERCIAL = "commercial"  # non-residential premises: a business or an institution's building
    UNASSIGNED = "unassigned"  # public way, open land, a vehicle, group quarters, unspecified: neither


R, C, U = LocationClass.RESIDENTIAL, LocationClass.COMMERCIAL, LocationClass.UNASSIGNED

# Every ``location_description`` seen on burglary (all four codes plus 0760) since 2019-01-01 (checked 2026-12-11), plus the PRD's named
# residential values. The key is compacted (letters and digits only) so spelling variants the City changed over
# time ("RESIDENCE - GARAGE" / "RESIDENCE-GARAGE", "SCHOOL, PUBLIC, BUILDING" / "SCHOOL - PUBLIC BUILDING") share one entry.
_LOCATION_TABLE: tuple[tuple[str, LocationClass], ...] = (
    # --- residential ---
    ("APARTMENT", R), ("CHA APARTMENT", R), ("RESIDENCE", R), ("RESIDENCE - GARAGE", R),
    ("RESIDENCE - PORCH / HALLWAY", R), ("RESIDENCE - YARD (FRONT / BACK)", R), ("RESIDENTIAL YARD (FRONT/BACK)", R),
    ("DRIVEWAY - RESIDENTIAL", R), ("CHA HALLWAY / STAIRWELL / ELEVATOR", R),
    ("HOUSE", R), ("COACH HOUSE", R), ("ROOMING HOUSE", R), ("PORCH", R), ("YARD", R), ("GARAGE", R),
    # --- commercial: a business or an institution's building ---
    ("RESTAURANT", C), ("SMALL RETAIL STORE", C), ("COMMERCIAL / BUSINESS OFFICE", C), ("CONVENIENCE STORE", C),
    ("BAR OR TAVERN", C), ("GROCERY FOOD STORE", C), ("TAVERN / LIQUOR STORE", C), ("DEPARTMENT STORE", C),
    ("PARKING LOT / GARAGE (NON RESIDENTIAL)", C), ("CHURCH / SYNAGOGUE / PLACE OF WORSHIP", C), ("WAREHOUSE", C),
    ("GAS STATION", C), ("DRUG STORE", C), ("BARBERSHOP", C), ("AUTO / BOAT / RV DEALERSHIP", C),
    ("SCHOOL - PUBLIC BUILDING", C), ("SCHOOL - PRIVATE BUILDING", C), ("HOTEL / MOTEL", C),
    ("MEDICAL / DENTAL OFFICE", C), ("CLEANING STORE", C), ("CURRENCY EXCHANGE", C), ("CAR WASH", C),
    ("FACTORY / MANUFACTURING BUILDING", C), ("DAY CARE CENTER", C), ("APPLIANCE STORE", C), ("BANK", C),
    ("ATHLETIC CLUB", C), ("GOVERNMENT BUILDING / PROPERTY", C), ("PAWN SHOP", C),
    ("OTHER COMMERCIAL TRANSPORTATION", C), ("HOSPITAL BUILDING / GROUNDS", C), ("MOVIE HOUSE / THEATER", C),
    ("LIBRARY", C), ("ATM (AUTOMATIC TELLER MACHINE)", C), ("ANIMAL HOSPITAL", C), ("FIRE STATION", C),
    ("CREDIT UNION", C), ("SPORTS ARENA / STADIUM", C), ("BOWLING ALLEY", C), ("POOL ROOM", C),
    ("SAVINGS AND LOAN", C), ("NEWSSTAND", C), ("KENNEL", C), ("FEDERAL BUILDING", C),
    ("AIRPORT BUILDING NON-TERMINAL - NON-SECURE AREA", C),
    # --- unassigned: not a home and not a business premises ---
    ("OTHER (SPECIFY)", U), ("OTHER", U),  # unspecified: no rule can place it, so none is guessed
    ("STREET", U), ("ALLEY", U), ("SIDEWALK", U), ("PARK PROPERTY", U), ("BRIDGE", U), ("CEMETARY", U),
    ("LAKEFRONT / WATERFRONT / RIVERBANK", U), ("VACANT LOT / LAND", U), ("CONSTRUCTION SITE", U),
    ("ABANDONED BUILDING", U),  # no occupant, so neither a home nor a business
    ("VEHICLE NON-COMMERCIAL", U), ("VEHICLE - COMMERCIAL", U), ("VEHICLE - DELIVERY TRUCK", U),
    ("FOREST PRESERVE", U), ("VEHICLE - COMMERCIAL: ENTERTAINMENT / PARTY BUS", U),
    ("VEHICLE - OTHER RIDE SHARE SERVICE (LYFT, UBER, ETC.)", U), ("TAXICAB", U), ("BOAT / WATERCRAFT", U),
    ("COIN OPERATED MACHINE", U),
    ("NURSING / RETIREMENT HOME", U), ("COLLEGE / UNIVERSITY - RESIDENCE HALL", U),  # group quarters, not housing units
    ("SCHOOL - PUBLIC GROUNDS", U), ("SCHOOL - PRIVATE GROUNDS", U), ("COLLEGE / UNIVERSITY - GROUNDS", U),
    ("OTHER RAILROAD PROPERTY / TRAIN DEPOT", U), ("CTA TRAIN", U), ("CTA STATION", U), ("CTA BUS STOP", U),
    ("CTA TRACKS - RIGHT OF WAY", U), ("CTA PARKING LOT / GARAGE / OTHER PROPERTY", U),
    ("CHA PARKING LOT / GROUNDS", U), ("POLICE FACILITY / VEHICLE PARKING LOT", U),
    ("AIRPORT PARKING LOT", U), ("AIRPORT EXTERIOR - NON-SECURE AREA", U),
    ("AIRPORT TERMINAL LOWER LEVEL - NON-SECURE AREA", U), ("AIRPORT TERMINAL UPPER LEVEL - SECURE AREA", U),
    ("AIRPORT TERMINAL UPPER LEVEL - NON-SECURE AREA", U),
)


def _key(text: str | None) -> str:
    """Compact form used to match a location: upper-case letters and digits only."""
    return re.sub(r"[^A-Z0-9]+", "", (text or "").upper())


LOCATION_RULES: dict[str, LocationClass] = {}
for _label, _cls in _LOCATION_TABLE:
    assert _key(_label) not in LOCATION_RULES, f"duplicate location rule {_label}"
    LOCATION_RULES[_key(_label)] = _cls
# The City's variants that don't compact to the canonical label above.
for _variant, _label in (("RESIDENCE PORCH/HALLWAY", "RESIDENCE - PORCH / HALLWAY"),
                         ("PARKING LOT/GARAGE(NON.RESID.)", "PARKING LOT / GARAGE (NON RESIDENTIAL)"),
                         ("CHURCH/SYNAGOGUE/PLACE OF WORSHIP", "CHURCH / SYNAGOGUE / PLACE OF WORSHIP"),
                         ("SCHOOL, PUBLIC, BUILDING", "SCHOOL - PUBLIC BUILDING"),
                         ("SCHOOL, PRIVATE, BUILDING", "SCHOOL - PRIVATE BUILDING"),
                         ("SCHOOL, PUBLIC, GROUNDS", "SCHOOL - PUBLIC GROUNDS"),
                         ("SCHOOL, PRIVATE, GROUNDS", "SCHOOL - PRIVATE GROUNDS"),
                         ("NURSING HOME/RETIREMENT HOME", "NURSING / RETIREMENT HOME"),
                         ("OTHER RAILROAD PROP / TRAIN DEPOT", "OTHER RAILROAD PROPERTY / TRAIN DEPOT"),
                         ("VEHICLE-COMMERCIAL", "VEHICLE - COMMERCIAL"),
                         ("CHA PARKING LOT/GROUNDS", "CHA PARKING LOT / GROUNDS"),
                         ("TAVERN/LIQUOR STORE", "TAVERN / LIQUOR STORE")):
    LOCATION_RULES.setdefault(_key(_variant), LOCATION_RULES[_key(_label)])


def location_class(location_description: str | None) -> tuple[LocationClass, bool]:
    """(class, known). A blank or unseen value is UNASSIGNED with known=False, so a data-quality check can flag it."""
    k = _key(location_description)
    if not k:
        return U, False  # blank: the dataset leaves it null on ~0.1% of burglaries
    cls = LOCATION_RULES.get(k)
    return (cls, True) if cls is not None else (U, False)


# --- IUCR rules ---------------------------------------------------------------------------------------------------
_BURGLARY = {"0610", "0620", "0630", "0650"}  # forcible entry, unlawful entry, attempt forcible entry, home invasion
_VEHICLE_BREAKIN = {"0710", "0760"}  # theft from motor vehicle, burglary from motor vehicle
_VEHICLE_STOLEN = {"0910", "0915", "0917", "0918", "0930", "0935", "0937", "0938"}  # completed, incl. theft/recovery
_VEHICLE_ATTEMPT = {"0920", "0925", "0927", "0928"}
_HIJACKING = {"0325", "0326"}  # vehicular hijacking, aggravated: reported apart from robbery of a person
_ROBBERY = {"0312", "0313", "031A", "031B", "0320", "0330", "0331", "0334", "0337", "033A", "033B", "0340"}

# What the IUCR table (c7ck-438e) calls each code's family; a mismatch is flagged, not silently trusted.
_EXPECTED_TYPE = {**{c: "BURGLARY" for c in _BURGLARY}, "0760": "BURGLARY", "0710": "THEFT",
                  **{c: "MOTOR VEHICLE THEFT" for c in _VEHICLE_STOLEN | _VEHICLE_ATTEMPT},
                  **{c: "ROBBERY" for c in _ROBBERY | _HIJACKING}}

# Where a category's usable history starts when the City's coding makes earlier months not comparable (Item 181).
# Category 4's codes (0710, 0760) barely existed before Aug 2024. The other four use the full history from 2019-01.
HISTORY_START: dict[int, str] = {4: "2024-08-01"}

CATEGORIES: dict[int, str] = {1: "Residential burglary", 2: "Commercial burglary", 3: "Vehicle stolen",
                              4: "Break-ins to vehicles", 5: "Robbery of a person"}


@dataclass(frozen=True)
class Classification:
    category: int | None  # 1-5, or None (not one of the five)
    subseries: str | None = None  # category 3: "completed" | "attempt"
    location: LocationClass | None = None  # burglary only
    reason: str = ""  # why category is None, or a flag: "unassigned_location", "hijacking", "unknown_iucr", "type_mismatch"
    flags: tuple[str, ...] = ()


def classify(iucr: str | None, primary_type: str | None = None, location_description: str | None = None) -> Classification:
    code = (iucr or "").strip().upper()
    flags: list[str] = []
    expected = _EXPECTED_TYPE.get(code)
    if expected is not None and primary_type and primary_type.strip().upper() != expected:
        flags.append("type_mismatch")  # the rule still follows the IUCR code
    if code in _BURGLARY:
        loc, known = location_class(location_description)
        if not known:
            flags.append("unknown_location")
        if loc is R:
            return Classification(1, None, loc, flags=tuple(flags))
        if loc is C:
            return Classification(2, None, loc, flags=tuple(flags))
        return Classification(None, None, loc, "unassigned_location", tuple(flags))
    if code in _VEHICLE_BREAKIN:
        return Classification(4, None, None, flags=tuple(flags))
    if code in _VEHICLE_STOLEN:
        return Classification(3, "completed", None, flags=tuple(flags))
    if code in _VEHICLE_ATTEMPT:
        return Classification(3, "attempt", None, flags=tuple(flags))
    if code in _HIJACKING:
        return Classification(None, None, None, "hijacking", tuple(flags))
    if code in _ROBBERY:
        return Classification(5, None, None, flags=tuple(flags))
    if (primary_type or "").strip().upper() in {"BURGLARY", "MOTOR VEHICLE THEFT", "ROBBERY"}:
        return Classification(None, None, None, "unknown_iucr", tuple(flags))  # a new code in a watched family
    return Classification(None)
