"""Deterministic zoning district definitions sourced from Chicago Municipal Code Title 17.

Every value in this module is traceable to a specific section of Title 17. Values change
only when the ordinance is amended. This is NOT a probabilistic retrieval layer — it is
a structured reference table for known, published zoning standards.

Source sections:
  - Residential districts: Title 17, Chapter 17-2 (§17-2-0100 descriptions, §17-2-0300 bulk)
  - Business/Commercial districts: Title 17, Chapter 17-3 (§17-3-0100, §17-3-0400 bulk)
  - Downtown districts: Title 17, Chapter 17-4 (§17-4-0100, §17-4-0400 bulk)
  - Manufacturing districts: Title 17, Chapter 17-5 (§17-5-0100, §17-5-0400 bulk)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any

# The code vintage (code_vintage.json:current_through) this table was last checked against.
# Evidence is test_zoning_ordinance_parity.py, which compares every value here with the
# ingested ordinance text. Data health alarms when this no longer equals the served vintage,
# so after each code refresh: run that test, fix the table, then move this date.
VERIFIED_AGAINST = "2026-06-17"


@dataclass(frozen=True)
class ZoneDefinition:
    zone_class: str
    name: str
    code_section: str
    far: float | None = None
    # Display string. Frontage-tiered districts carry the full range with the
    # LOWEST (as-of-right-everywhere) bound first — numeric consumers parse the
    # leading integer, so the floor is what flows into calculations. Districts
    # with no numeric cap carry a digit-free explanation (parses to None).
    max_height: str | None = None
    # Title 17 sets NO lot-coverage standard for any base district (verified
    # against the bulk tables 2026-07-06); the field remains for API stability
    # but is never populated. R-district bulk is governed by setbacks and
    # rear-yard open space, not a coverage percentage.
    lot_coverage: str | None = None
    # Minimum lot AREA for the zoning lot (Table 17-2-0303 — R districts only;
    # B/C/M/D districts have no minimum lot size). Distinct from the per-unit
    # density minimums in _MIN_LOT_AREA_PER_UNIT below.
    min_lot_sqft: int | None = None
    # Minimum lot area PER DWELLING UNIT (Table 17-2-0303-A for R districts,
    # 17-3-0402-A for B/C, 17-4-0300 for D) — the number that caps unit count on a
    # given lot. Not stored per row: ``get_zone_definition`` fills it from the one
    # parity-tested table (``min_lot_area_per_unit``), so it can't drift from it.
    min_lot_area_per_unit: int | None = None
    # Exemptions / caveats that change the per-unit number (e.g. the RS-3
    # Predominance-of-the-Block 1,500 sq ft rule). Empty when none apply.
    lot_area_note: str = ""
    uses: str = ""
    notes: str = ""
    is_fallback: bool = field(default=False, repr=False)


# ---------------------------------------------------------------------------
# Zone category names (prefix → human-readable name)
# ---------------------------------------------------------------------------

ZONE_NAMES: dict[str, str] = {
    "RS": "Residential Single-Unit (Detached House)",
    "RT": "Residential Two-Flat, Townhouse & Multi-Unit",
    "RM": "Residential Multi-Unit",
    "B1": "Neighborhood Shopping",
    "B2": "Neighborhood Mixed-Use",
    "B3": "Community Shopping",
    "C1": "Neighborhood Commercial",
    "C2": "Motor Vehicle-Related Commercial",
    "C3": "Commercial, Manufacturing & Employment",
    "M1": "Limited Manufacturing / Business Park",
    "M2": "Light Industry",
    "M3": "Heavy Industry",
    "DX": "Downtown Mixed-Use",
    "DC": "Downtown Core",
    "DR": "Downtown Residential",
    "DS": "Downtown Service",
    "POS": "Parks & Open Space",
    "PMD": "Planned Manufacturing District",
    "PD": "Planned Development",
    "T": "Transportation",
}


# ---------------------------------------------------------------------------
# Full zone class data — every standard Chicago zone class
# ---------------------------------------------------------------------------

_RES_USES = "Detached houses, two-flats, townhouses, multi-unit buildings (3+ units), parks, schools, religious institutions, home occupations"
_RS_USES = "Detached houses, parks, schools, religious institutions, home occupations"
_RS3_USES = "Detached houses, two-flats, parks, schools, religious institutions, home occupations"
_RM_USES = "Detached houses, two-flats, townhouses, multi-unit buildings, parks, schools, community centers"
_B1_USES = "Small-scale retail, restaurants, personal services, offices; residential above the ground floor (ground-floor multi-unit housing needs a special use, §17-3-0207). All operations indoors."
_B2_USES = "Retail, restaurants, services, offices; residential on or above the ground floor (§17-3-0207). All operations indoors."
_B3_USES = "Broad retail, restaurants, services, entertainment, offices; residential above the ground floor (ground-floor multi-unit housing needs a special use, §17-3-0207). Destination-oriented, higher parking."
_C1_USES = "Retail, restaurants, offices, personal services, auto-oriented commercial (no new gas stations, §17-3-0207); residential above the ground floor (ground-floor multi-unit housing needs a special use, §17-3-0207)."
_C2_USES = "Broadest commercial: nearly any business/service/commercial use including outdoor operations and storage (no new gas stations, §17-3-0207); residential above the ground floor (ground-floor multi-unit housing needs a special use, §17-3-0207)."
_C3_USES = "Commercial and light manufacturing mix; warehousing, distribution, offices, retail. Outdoor operations permitted. No dwelling units (§17-3-0207)."
_M_NO_HOUSING = " No residential: housing is not in the M-district use table and unlisted uses are prohibited, so it needs a rezoning or a Planned Development (§17-5-0204)."
_M1_USES = "Light manufacturing, offices, business parks, warehousing." + _M_NO_HOUSING
_M2_USES = "Moderate manufacturing, warehousing, distribution. Limited retail." + _M_NO_HOUSING
_M3_USES = "Heavy manufacturing, processing, warehousing. Most intensive industrial uses." + _M_NO_HOUSING
_DX_USES = "Mixed-use: offices, retail, hotels, entertainment, residential. High-density urban core. Dwelling units above the ground floor are permitted; on the ground floor they need a special use (§17-4-0207)."
_DC_USES = "Highest-density core: offices, retail, hotels, entertainment, residential. Dwelling units above the ground floor are permitted; ground-floor multi-unit housing needs a special use and ground-floor houses, townhouses and two-flats are not allowed (§17-4-0207)."
_DR_USES = "High-density residential with limited ground-floor commercial. Dwelling units are permitted on every floor (§17-4-0207)."
_DS_USES = "Service and support uses for downtown: parking, utilities, warehousing, offices. No dwelling units (§17-4-0207)."

ZONE_CLASS_DATA: dict[str, ZoneDefinition] = {
    # --- Residential Single-Unit (§17-2-0102, §17-2-0300) ---
    # Heights from Table 17-2-0305 (principal residential buildings; nonresidential
    # buildings in R districts have no numeric cap). Verified against the ingested
    # ordinance text 2026-07-06 — see tests/test_zoning_ordinance_parity.py.
    "RS-1": ZoneDefinition("RS-1", "Residential Single-Unit", "§17-2-0102", far=0.50, max_height="30 ft", min_lot_sqft=6250, uses=_RS_USES, notes="Largest lot size. Detached houses only."),
    "RS-2": ZoneDefinition("RS-2", "Residential Single-Unit", "§17-2-0102", far=0.65, max_height="30 ft", min_lot_sqft=5000, uses=_RS_USES, notes="Standard single-family. Detached houses only."),
    "RS-3": ZoneDefinition("RS-3", "Residential Single-Unit", "§17-2-0102", far=0.90, max_height="30 ft", min_lot_sqft=2500, uses=_RS3_USES, notes="Most common RS district. Smaller lots."),

    # --- Residential Two-Flat/Townhouse (§17-2-0103, §17-2-0300) ---
    "RT-3.5": ZoneDefinition("RT-3.5", "Residential Two-Flat, Townhouse & Multi-Unit", "§17-2-0103", far=1.05, max_height="35 ft", min_lot_sqft=2500, uses=_RES_USES),
    "RT-4": ZoneDefinition("RT-4", "Residential Two-Flat, Townhouse & Multi-Unit", "§17-2-0103", far=1.20, max_height="38 ft", min_lot_sqft=1650, uses=_RES_USES),

    # --- Residential Multi-Unit (§17-2-0104, §17-2-0300) ---
    "RM-4.5": ZoneDefinition("RM-4.5", "Residential Multi-Unit", "§17-2-0104", far=1.70, max_height="45–47 ft (varies by lot frontage)", min_lot_sqft=1650, uses=_RM_USES, notes="Transition district between RT-4 and RM-5."),
    "RM-5": ZoneDefinition("RM-5", "Residential Multi-Unit", "§17-2-0104", far=2.00, max_height="45–47 ft (varies by lot frontage)", min_lot_sqft=1650, uses=_RM_USES, notes="Moderate-density multi-unit."),
    "RM-5.5": ZoneDefinition("RM-5.5", "Residential Multi-Unit", "§17-2-0104", far=2.50, max_height="47–60 ft (varies by lot frontage)", min_lot_sqft=1650, uses=_RM_USES),
    "RM-6": ZoneDefinition("RM-6", "Residential Multi-Unit", "§17-2-0104", far=4.40, max_height="No fixed cap — tall buildings require PD review", min_lot_sqft=1650, uses=_RM_USES, notes="High-density. FAR premium may apply (§17-2-0304). Table 17-2-0305 sets no numeric height limit; 'tall' buildings need Planned Development approval (§17-13-0600)."),
    "RM-6.5": ZoneDefinition("RM-6.5", "Residential Multi-Unit", "§17-2-0104", far=6.60, max_height="No fixed cap — tall buildings require PD review", min_lot_sqft=1650, uses=_RM_USES, notes="Highest-density residential. Table 17-2-0305 sets no numeric height limit; 'tall' buildings need Planned Development approval (§17-13-0600)."),

    # --- Business: B1 Neighborhood Shopping (§17-3-0102, §17-3-0400) ---
    "B1-1": ZoneDefinition("B1-1", "Neighborhood Shopping", "§17-3-0102", far=1.2, max_height="38 ft", uses=_B1_USES),
    "B1-1.5": ZoneDefinition("B1-1.5", "Neighborhood Shopping", "§17-3-0102", far=1.5, max_height="38 ft", uses=_B1_USES),
    "B1-2": ZoneDefinition("B1-2", "Neighborhood Shopping", "§17-3-0102", far=2.2, max_height="45–50 ft (varies by lot frontage & ground-floor commercial)", uses=_B1_USES),
    "B1-3": ZoneDefinition("B1-3", "Neighborhood Shopping", "§17-3-0102", far=3.0, max_height="50–65 ft (varies by lot frontage & ground-floor commercial)", uses=_B1_USES),
    "B1-5": ZoneDefinition("B1-5", "Neighborhood Shopping", "§17-3-0102", far=5.0, max_height="50–80 ft (varies by lot frontage & ground-floor commercial)", uses=_B1_USES),

    # --- Business: B2 Neighborhood Mixed-Use (§17-3-0103, §17-3-0400) ---
    "B2-1": ZoneDefinition("B2-1", "Neighborhood Mixed-Use", "§17-3-0103", far=1.2, max_height="38 ft", uses=_B2_USES),
    "B2-2": ZoneDefinition("B2-2", "Neighborhood Mixed-Use", "§17-3-0103", far=2.2, max_height="45–50 ft (varies by lot frontage & ground-floor commercial)", uses=_B2_USES, notes="Residential permitted on or above ground floor."),
    "B2-3": ZoneDefinition("B2-3", "Neighborhood Mixed-Use", "§17-3-0103", far=3.0, max_height="50–65 ft (varies by lot frontage & ground-floor commercial)", uses=_B2_USES),
    "B2-5": ZoneDefinition("B2-5", "Neighborhood Mixed-Use", "§17-3-0103", far=5.0, max_height="50–80 ft (varies by lot frontage & ground-floor commercial)", uses=_B2_USES),

    # --- Business: B3 Community Shopping (§17-3-0104, §17-3-0400) ---
    "B3-1": ZoneDefinition("B3-1", "Community Shopping", "§17-3-0104", far=1.2, max_height="38 ft", uses=_B3_USES),
    "B3-1.5": ZoneDefinition("B3-1.5", "Community Shopping", "§17-3-0104", far=1.5, max_height="38 ft", uses=_B3_USES),
    "B3-2": ZoneDefinition("B3-2", "Community Shopping", "§17-3-0104", far=2.2, max_height="45–50 ft (varies by lot frontage & ground-floor commercial)", uses=_B3_USES),
    "B3-3": ZoneDefinition("B3-3", "Community Shopping", "§17-3-0104", far=3.0, max_height="50–65 ft (varies by lot frontage & ground-floor commercial)", uses=_B3_USES),
    "B3-5": ZoneDefinition("B3-5", "Community Shopping", "§17-3-0104", far=5.0, max_height="50–80 ft (varies by lot frontage & ground-floor commercial)", uses=_B3_USES),

    # --- Commercial: C1 Neighborhood Commercial (§17-3-0105, §17-3-0400) ---
    "C1-1": ZoneDefinition("C1-1", "Neighborhood Commercial", "§17-3-0105", far=1.2, max_height="38 ft", uses=_C1_USES),
    "C1-1.5": ZoneDefinition("C1-1.5", "Neighborhood Commercial", "§17-3-0105", far=1.5, max_height="38 ft", uses=_C1_USES),
    "C1-2": ZoneDefinition("C1-2", "Neighborhood Commercial", "§17-3-0105", far=2.2, max_height="45–50 ft (varies by lot frontage & ground-floor commercial)", uses=_C1_USES),
    "C1-3": ZoneDefinition("C1-3", "Neighborhood Commercial", "§17-3-0105", far=3.0, max_height="50–65 ft (varies by lot frontage & ground-floor commercial)", uses=_C1_USES),
    "C1-5": ZoneDefinition("C1-5", "Neighborhood Commercial", "§17-3-0105", far=5.0, max_height="50–80 ft (varies by lot frontage & ground-floor commercial)", uses=_C1_USES),

    # --- Commercial: C2 Motor Vehicle-Related (§17-3-0106, §17-3-0400) ---
    "C2-1": ZoneDefinition("C2-1", "Motor Vehicle-Related Commercial", "§17-3-0106", far=1.2, max_height="38 ft", uses=_C2_USES),
    "C2-2": ZoneDefinition("C2-2", "Motor Vehicle-Related Commercial", "§17-3-0106", far=2.2, max_height="45–50 ft (varies by lot frontage & ground-floor commercial)", uses=_C2_USES),
    "C2-3": ZoneDefinition("C2-3", "Motor Vehicle-Related Commercial", "§17-3-0106", far=3.0, max_height="50–65 ft (varies by lot frontage & ground-floor commercial)", uses=_C2_USES),
    "C2-5": ZoneDefinition("C2-5", "Motor Vehicle-Related Commercial", "§17-3-0106", far=5.0, max_height="50–80 ft (varies by lot frontage & ground-floor commercial)", uses=_C2_USES),

    # --- Commercial: C3 Commercial/Manufacturing (§17-3-0107, §17-3-0400) ---
    "C3-1": ZoneDefinition("C3-1", "Commercial, Manufacturing & Employment", "§17-3-0107", far=1.2, max_height="38 ft", uses=_C3_USES),
    "C3-2": ZoneDefinition("C3-2", "Commercial, Manufacturing & Employment", "§17-3-0107", far=2.2, max_height="45–50 ft (varies by lot frontage & ground-floor commercial)", uses=_C3_USES),
    "C3-3": ZoneDefinition("C3-3", "Commercial, Manufacturing & Employment", "§17-3-0107", far=3.0, max_height="50–65 ft (varies by lot frontage & ground-floor commercial)", uses=_C3_USES),
    "C3-5": ZoneDefinition("C3-5", "Commercial, Manufacturing & Employment", "§17-3-0107", far=5.0, max_height="50–80 ft (varies by lot frontage & ground-floor commercial)", uses=_C3_USES),

    # --- Manufacturing: M1 Limited (§17-5-0102, §17-5-0400) ---
    "M1-1": ZoneDefinition("M1-1", "Limited Manufacturing / Business Park", "§17-5-0102", far=1.2, max_height="No height standard in the zoning code", uses=_M1_USES, notes="Title 17 sets no maximum building height for M districts (bulk is governed by FAR and setbacks)."),
    "M1-2": ZoneDefinition("M1-2", "Limited Manufacturing / Business Park", "§17-5-0102", far=2.2, max_height="No height standard in the zoning code", uses=_M1_USES, notes="Title 17 sets no maximum building height for M districts (bulk is governed by FAR and setbacks)."),
    "M1-3": ZoneDefinition("M1-3", "Limited Manufacturing / Business Park", "§17-5-0102", far=3.0, max_height="No height standard in the zoning code", uses=_M1_USES, notes="Title 17 sets no maximum building height for M districts (bulk is governed by FAR and setbacks)."),

    # --- Manufacturing: M2 Light Industry (§17-5-0103, §17-5-0400) ---
    "M2-1": ZoneDefinition("M2-1", "Light Industry", "§17-5-0103", far=1.2, max_height="No height standard in the zoning code", uses=_M2_USES, notes="Title 17 sets no maximum building height for M districts (bulk is governed by FAR and setbacks)."),
    "M2-2": ZoneDefinition("M2-2", "Light Industry", "§17-5-0103", far=2.2, max_height="No height standard in the zoning code", uses=_M2_USES, notes="Title 17 sets no maximum building height for M districts (bulk is governed by FAR and setbacks)."),
    "M2-3": ZoneDefinition("M2-3", "Light Industry", "§17-5-0103", far=3.0, max_height="No height standard in the zoning code", uses=_M2_USES, notes="Title 17 sets no maximum building height for M districts (bulk is governed by FAR and setbacks)."),

    # --- Manufacturing: M3 Heavy Industry (§17-5-0104, §17-5-0400) ---
    "M3-1": ZoneDefinition("M3-1", "Heavy Industry", "§17-5-0104", far=1.2, max_height="No height standard in the zoning code", uses=_M3_USES, notes="Title 17 sets no maximum building height for M districts (bulk is governed by FAR and setbacks)."),
    "M3-2": ZoneDefinition("M3-2", "Heavy Industry", "§17-5-0104", far=2.2, max_height="No height standard in the zoning code", uses=_M3_USES, notes="Title 17 sets no maximum building height for M districts (bulk is governed by FAR and setbacks)."),
    "M3-3": ZoneDefinition("M3-3", "Heavy Industry", "§17-5-0104", far=3.0, max_height="No height standard in the zoning code", uses=_M3_USES, notes="Title 17 sets no maximum building height for M districts (bulk is governed by FAR and setbacks)."),

    # --- Downtown: DX Mixed-Use (§17-4-0102, §17-4-0400) ---
    "DX-3": ZoneDefinition("DX-3", "Downtown Mixed-Use", "§17-4-0102", far=3.0, max_height="No max (bonuses available)", uses=_DX_USES),
    "DX-5": ZoneDefinition("DX-5", "Downtown Mixed-Use", "§17-4-0102", far=5.0, max_height="No max (bonuses available)", uses=_DX_USES),
    "DX-7": ZoneDefinition("DX-7", "Downtown Mixed-Use", "§17-4-0102", far=7.0, max_height="No max (bonuses available)", uses=_DX_USES),
    "DX-12": ZoneDefinition("DX-12", "Downtown Mixed-Use", "§17-4-0102", far=12.0, max_height="No max (bonuses available)", uses=_DX_USES),
    "DX-16": ZoneDefinition("DX-16", "Downtown Mixed-Use", "§17-4-0102", far=16.0, max_height="No max (bonuses available)", uses=_DX_USES),

    # --- Downtown: DC Core (§17-4-0103, §17-4-0400) ---
    "DC-12": ZoneDefinition("DC-12", "Downtown Core", "§17-4-0103", far=12.0, max_height="No max (bonuses available)", uses=_DC_USES),
    "DC-16": ZoneDefinition("DC-16", "Downtown Core", "§17-4-0103", far=16.0, max_height="No max (bonuses available)", uses=_DC_USES),

    # --- Downtown: DR Residential (§17-4-0104, §17-4-0400) ---
    "DR-3": ZoneDefinition("DR-3", "Downtown Residential", "§17-4-0104", far=3.0, max_height="No max (bonuses available)", uses=_DR_USES),
    "DR-5": ZoneDefinition("DR-5", "Downtown Residential", "§17-4-0104", far=5.0, max_height="No max (bonuses available)", uses=_DR_USES),
    "DR-7": ZoneDefinition("DR-7", "Downtown Residential", "§17-4-0104", far=7.0, max_height="No max (bonuses available)", uses=_DR_USES),
    "DR-10": ZoneDefinition("DR-10", "Downtown Residential", "§17-4-0104", far=10.0, max_height="No max (bonuses available)", uses=_DR_USES),

    # --- Downtown: DS Service (§17-4-0105, §17-4-0400) ---
    "DS-3": ZoneDefinition("DS-3", "Downtown Service", "§17-4-0105", far=3.0, max_height="No max (bonuses available)", uses=_DS_USES),
    "DS-5": ZoneDefinition("DS-5", "Downtown Service", "§17-4-0105", far=5.0, max_height="No max (bonuses available)", uses=_DS_USES),

    # --- Special districts ---
    "POS-1": ZoneDefinition("POS-1", "Parks & Open Space", "§17-6-0200", uses="Parks, recreation, cultural facilities, forest preserves"),
    "POS-2": ZoneDefinition("POS-2", "Parks & Open Space (Cemeteries)", "§17-6-0200", uses="Cemeteries, memorial parks"),
}


# ---------------------------------------------------------------------------
# Lookup functions
# ---------------------------------------------------------------------------


def floor2(x: float) -> str:
    """Two decimals, rounded down, so 11,951 ÷ 1,000 reads 11.95 → 11 and never "12.0 → 11", where the rounding
    looked like a wrong answer (MCP PRD §12 #4). Shared with the connector (``connector.facts.floor2``)."""
    return f"{int(x * 100) / 100:.2f}"

def _parse_zone_prefix(zone_class: str) -> tuple[str, str | None]:
    """Parse a zone class into (sub-category prefix, dash number).

    Examples:
        "C1-2" → ("C1", "2")
        "RS-3" → ("RS", "3")
        "PD 799" → ("PD", "799")
        "B3-1.5" → ("B3", "1.5")
        "PMD 12" → ("PMD", "12")
    """
    s = zone_class.strip().upper()
    m = re.match(r"^([A-Z]+[\d]?\.?\d?)[\s-]*([\d.]+)?$", s)
    if m:
        return m.group(1), m.group(2)
    m2 = re.match(r"^([A-Z]+)", s)
    if m2:
        return m2.group(1), None
    return s, None


def get_zone_name(zone_class: str) -> str:
    """Return a one-line human-readable name for a zone class.

    Used as a Jinja filter for inline descriptions. Always returns a string —
    falls back to prefix name, then the raw zone code.
    """
    normalized = zone_class.strip().upper()
    exact = ZONE_CLASS_DATA.get(normalized)
    if exact:
        suffix = f" (FAR {exact.far})" if exact.far is not None else ""
        return f"{exact.name}{suffix}"

    prefix, _ = _parse_zone_prefix(zone_class)

    if prefix in ("PD", "PMD"):
        name = ZONE_NAMES.get(prefix, prefix)
        return f"{name} (site-specific standards)"

    if prefix in ZONE_NAMES:
        return ZONE_NAMES[prefix]

    broad = re.match(r"^([A-Z]+)", prefix)
    if broad and broad.group(1) in ZONE_NAMES:
        return ZONE_NAMES[broad.group(1)]

    return zone_class


def get_zone_definition(zone_class: str) -> ZoneDefinition:
    """Return a full ZoneDefinition for a zone class.

    Fallback chain:
    1. Exact match in ZONE_CLASS_DATA
    2. PD/PMD → generic planned development definition
    3. Prefix match → generic category definition
    4. Unknown → definition with raw code and advisory note
    """
    normalized = zone_class.strip().upper()
    exact = ZONE_CLASS_DATA.get(normalized)
    if exact:
        return replace(
            exact,
            min_lot_area_per_unit=min_lot_area_per_unit(normalized),
            lot_area_note=_lot_area_note(normalized),
        )

    prefix, dash = _parse_zone_prefix(zone_class)

    if prefix == "PD" or prefix == "PMD":
        name = ZONE_NAMES.get(prefix, "Planned Development")
        return ZoneDefinition(
            zone_class=normalized,
            name=name,
            code_section="§17-8-0500" if prefix == "PD" else "§17-6-0400",
            uses="Standards are site-specific per the approved planned development ordinance.",
            notes="Planned developments have individually negotiated standards approved by City Council. "
                  "Consult the specific PD ordinance for FAR, height, use, and setback requirements.",
            is_fallback=True,
        )

    for candidate_prefix in (prefix, re.match(r"^([A-Z]+)", prefix).group(1) if re.match(r"^([A-Z]+)", prefix) else prefix):
        if candidate_prefix in ZONE_NAMES:
            return ZoneDefinition(
                zone_class=normalized,
                name=ZONE_NAMES[candidate_prefix],
                code_section="Title 17",
                uses=f"See Title 17 for uses permitted in {candidate_prefix} districts.",
                notes="Non-standard designation. Verify standards with the City of Chicago Zoning Division.",
                is_fallback=True,
            )

    return ZoneDefinition(
        zone_class=normalized,
        name=normalized,
        code_section="Title 17",
        notes="Zone class not recognized. Verify with the City of Chicago Zoning Division.",
        is_fallback=True,
    )


def collect_report_zone_definitions(
    subject_zone: str | None,
    adjacent_zones: dict[str, str | None] | None,
) -> list[ZoneDefinition]:
    """Collect definitions for all unique zone classes in a report.

    Returns definitions sorted with the subject zone first, then adjacent
    zones alphabetically by zone class.
    """
    zones: dict[str, ZoneDefinition] = {}

    if subject_zone:
        zones[subject_zone.strip().upper()] = get_zone_definition(subject_zone)

    if adjacent_zones:
        for zone in adjacent_zones.values():
            if zone:
                norm = zone.strip().upper()
                if norm not in zones:
                    zones[norm] = get_zone_definition(zone)

    if not zones:
        return []

    result: list[ZoneDefinition] = []
    if subject_zone:
        subj_norm = subject_zone.strip().upper()
        if subj_norm in zones:
            result.append(zones.pop(subj_norm))

    result.extend(sorted(zones.values(), key=lambda d: d.zone_class))
    return result


# ---------------------------------------------------------------------------
# Minimum lot area per dwelling unit (density)
# ---------------------------------------------------------------------------
# Square feet of lot area required per *dwelling* unit — the binding as-of-right
# density control (separate from FAR), used to estimate as-of-right unit yield.
# Values transcribed verbatim from the indexed Chicago Zoning Ordinance and
# guarded against the ingested ordinance text by
# tests/test_zoning_ordinance_parity.py:
#   - R districts: Table 17-2-0303-A ("Dwelling units" column)
#   - B/C districts: the dash-number table in §17-3-0400 (per dwelling unit)
#   - D districts: the dash-number table in §17-4-0400 (per dwelling unit)
_MIN_LOT_AREA_PER_UNIT: dict[str, int] = {
    "RS-1": 6250,
    "RS-2": 5000,
    "RS-3": 2500,
    "RT-3.5": 1250,
    "RT-4": 1000,
    "RM-4.5": 700,
    "RM-5": 400,
    "RM-5.5": 400,
    "RM-6": 300,
    "RM-6.5": 300,
}

# B/C districts share one per-dwelling-unit table keyed on the dash number.
# C3 and M districts permit no dwelling units, so they have no entry.
_BC_PER_UNIT_BY_DASH: dict[str, int] = {
    "1": 2500,
    "1.5": 1350,
    "2": 1000,
    "3": 400,
    "5": 200,
}
_BC_RESIDENTIAL_PREFIXES = ("B1", "B2", "B3", "C1", "C2")

# Downtown districts (DS permits no dwelling units).
_D_PER_UNIT_BY_DASH: dict[str, int] = {
    "3": 400,
    "5": 200,
    "7": 145,
    "10": 115,
    "12": 115,
    "16": 100,
}
_D_RESIDENTIAL_PREFIXES = ("DX", "DC", "DR")


def min_lot_area_per_unit(zone_class: str | None) -> int | None:
    """Return the minimum lot area (sq ft) per dwelling unit for a district.

    Covers R districts (exact class), B/C and D districts (dash-number rule).
    Returns ``None`` for districts that permit no dwelling units (C3, M, DS) or
    unknown classes so callers skip an as-of-right unit-yield estimate rather
    than fabricate one.
    """
    if not zone_class:
        return None
    norm = zone_class.strip().upper()
    if norm in _MIN_LOT_AREA_PER_UNIT:
        return _MIN_LOT_AREA_PER_UNIT[norm]
    # Normalise spacing variants like "RM 5" → "RM-5", then fall through to the
    # dash-number families.
    prefix, num = _parse_zone_prefix(norm)
    if num is None:
        return None
    candidate = f"{prefix}-{num}"
    if candidate in _MIN_LOT_AREA_PER_UNIT:
        return _MIN_LOT_AREA_PER_UNIT[candidate]
    if prefix in _BC_RESIDENTIAL_PREFIXES:
        return _BC_PER_UNIT_BY_DASH.get(num)
    if prefix in _D_RESIDENTIAL_PREFIXES:
        return _D_PER_UNIT_BY_DASH.get(num)
    return None


# --- Transit-served benefits (17-3-04xx-B, 17-4-04xx-B, 17-10-0102-B) ---------
#
# Being "near transit" buys two different things, and the code gives them to
# different districts:
#   * PARKING relief (17-10-0102-B.1): up to 100% off the minimum within 2,640 ft
#     of a CTA rail entrance / 1,320 ft of a CTA bus corridor in every district
#     except D (50%); Metra-only locations get up to 50% in all districts.
#   * FAR / height / lot-area-per-unit increases (17-3-0402-B, -0403-B, -0408-B
#     for B/C; the D-district equivalents): ONLY dash-3 districts ("B-3 and C-3",
#     "D-3"), and only through a Type 1 map amendment, a Planned Development or
#     an ARO entitlement. B1-2, RS-3, RT-4, B3-2 ... get none of it.
# The kit (P3 B1-2, P6 RS-3, P7 RT-4) caught the product saying "density bonus"
# wherever a parcel was transit-served. This is the one place that decides.

_TOD_BONUS_PREFIXES = ("B1", "B2", "B3", "C1", "C2", "C3", "DX", "DR", "DS", "DC")
_TOD_BONUS_CITATION = "17-3-0402-B, 17-3-0403-B, 17-3-0408-B (B/C districts); 17-4 (D districts)"
_TOD_PARKING_CITATION = "17-10-0102-B"


def tod_benefits(
    zone_class: str | None,
    in_tod_area: bool,
    layer_types: tuple[str, ...] | list[str] = (),
) -> dict | None:
    """What transit-served status does and does not change for a district.

    Returns ``None`` when the parcel is not in a transit-served area. Otherwise:
    ``parking_relief`` (True, or None for a Planned Development whose ordinance
    governs), ``parking_max_reduction_pct`` (100 / 50 / None when the CTA-vs-Metra
    split is unknown), ``density_bonus_eligible`` (dash-3 B/C and D-3 districts
    only; even then entitlement-gated), ``entitlement_required`` and a one-line
    ``note`` the UI and the model can restate.
    """
    if not in_tod_area:
        return None
    norm = (zone_class or "").strip().upper()
    prefix, dash = _parse_zone_prefix(norm) if norm else ("", None)
    is_pd = prefix == "PD"
    is_d = prefix in ("DX", "DR", "DS", "DC")
    cta = "tod_cta" in layer_types
    metra = "tod_metra" in layer_types

    if is_pd:
        pct: int | None = None
    elif is_d:
        pct = 50
    elif cta:
        pct = 100
    elif metra:
        pct = 50
    else:
        pct = None  # transit-served, but we don't know by which kind of station

    eligible = prefix in _TOD_BONUS_PREFIXES and dash == "3"
    if is_pd:
        note = "Planned Development: the PD ordinance governs parking and density."
    elif eligible:
        note = (
            f"{norm} is a dash-3 district, so FAR, height and lot-area-per-unit increases for "
            f"transit-served sites are possible, but only with a Type 1 map amendment, Planned "
            f"Development or ARO entitlement ({_TOD_BONUS_CITATION}). "
            + (f"Minimum parking can be reduced by up to {pct}% by right ({_TOD_PARKING_CITATION})." if pct is not None else f"Parking relief applies by right ({_TOD_PARKING_CITATION}).")
        )
    else:
        label = norm or "this district"
        by = f" by up to {pct}%" if pct is not None else ""
        note = (
            f"Transit-served: minimum parking can be reduced{by} ({_TOD_PARKING_CITATION}). "
            f"No density, FAR or height bonus at {label}: those apply only in dash-3 districts "
            f"({_TOD_BONUS_CITATION})."
        )
    return {
        "parking_relief": None if is_pd else True,
        "parking_max_reduction_pct": pct,
        "density_bonus_eligible": eligible,
        "entitlement_required": eligible,
        "note": note,
    }


# --- Unit yield by lot area (F3) -------------------------------------------------
#
# "How many units fit?" is answered first by lot area per dwelling unit
# (Table 17-2-0303-A / 17-3-0402-A / 17-4-0300). Chat used to guess this number
# from memory (kit: RM-4.5 stated as 1,000 sq ft instead of 700 → 3 units instead
# of 4). The arithmetic is deterministic, so compute it, show its inputs, and say
# plainly that it is only one of several limits.

_UNIT_YIELD_CAVEAT = (
    "Lot area per unit only: FAR, height, parking and other standards can allow fewer units, "
    "and exemptions (efficiency/SRO units, ground-floor Type A units) can allow more."
)


def _lot_area_note(zone_class: str) -> str:
    """Exemptions that change the per-unit number for this district (§17-2-0303-B)."""
    prefix, _ = _parse_zone_prefix(zone_class)
    notes: list[str] = []
    if zone_class == "RS-3":
        notes.append(
            "Reduced to 1,500 sq ft per unit (two-unit building only) when the parcel is in the "
            "Predominance of the Block (606) district or 60% or more of the lots on the block face "
            "already hold two or more units (§17-2-0303-B.1)."
        )
    if zone_class in ("RS-3", "RT-3.5", "RT-4"):
        notes.append("Ground-floor Type A accessible units are exempt from this count (§17-2-0303-B.2).")
    if prefix in ("RT", "RM", "B1", "B2", "B3", "C1", "C2", "DX", "DC", "DR"):
        notes.append("Efficiency and SRO units count at smaller areas than a dwelling unit (see the density table).")
    return " ".join(notes)


# §17-2-0303-B.1: in RS-3, inside the Predominance of the Block (606) district (or where 60% of the block face
# already holds two or more units), a TWO-UNIT building needs only 1,500 sq ft of lot per unit.
RULE_606_MLA = 1_500
RULE_606_MAX_UNITS = 2


def _units_word(n: int) -> str:
    return f"{n} unit{'s' if n != 1 else ''}"


def _face_words(face: Any) -> str:
    """ "the block face (odd side of N AVERS AVE, W BELDEN AVE to W FULLERTON AVE)" """
    if face.street and face.from_street and face.to_street:
        return f"the block face ({face.side} side of {face.street}, {face.from_street} to {face.to_street})"
    return "the block face"


def max_units_by_lot_area(
    zone_class: str | None, lot_sqft: float | int | None, *, in_606: bool | None = None, block_face: Any = None,
) -> dict | None:
    """Maximum dwelling units the lot's AREA allows, with the arithmetic shown.

    None when the district has no per-unit minimum (C3, M, DS, PD, unknown) or the
    lot area is unknown — never a fabricated number.

    ``in_606`` is whether the parcel is in the Predominance of the Block (606) district: True, False, or None
    when the overlay check failed.  It only matters for RS-3, where the 606 rule allows a two-unit building at
    1,500 sq ft per unit.  The rule adds a path, it does not cap the base rule, so the yield is the larger of
    the two (a 7,500 sq ft RS-3 lot keeps its 3 units).  ``rule_606`` says what happened: ``applied`` (in the
    district; ``units`` may or may not have changed), ``not_in_district``, ``unchecked`` (the base number
    stands and the response says the 606 check failed), or None for any other district.

    ``block_face`` is the other trigger of the same rule (Item 67): a ``BlockFaceTest`` (or None when not run).
    ``met`` opens the same two-unit path; ``rule_block_face`` repeats its state, and the arithmetic names the face.
    """
    mla = min_lot_area_per_unit(zone_class)
    if not mla or not lot_sqft or lot_sqft <= 0:
        return None
    zone = (zone_class or "").strip().upper()
    lot = int(round(lot_sqft))
    base_units = lot // mla
    units = base_units
    ratio = lot / mla
    arithmetic = f"{lot:,} sq ft ÷ {mla:,} sq ft per unit = {floor2(ratio)} → {_units_word(base_units)}"
    caveat = _UNIT_YIELD_CAVEAT
    note = _lot_area_note(zone)
    rule_606: str | None = None
    if zone == "RS-3":
        if in_606 is True:
            rule_606 = "applied"
            # The rule is for a two-unit building only: it gives two units or nothing (never a single unit).
            via_606 = RULE_606_MAX_UNITS if lot >= RULE_606_MLA * RULE_606_MAX_UNITS else 0
            if via_606 > base_units:
                units = via_606
                arithmetic += (f"; in the Predominance of the Block (606) district a two-unit building needs "
                               f"{RULE_606_MLA:,} sq ft per unit: {lot:,} ÷ {RULE_606_MLA:,} = {floor2(lot / RULE_606_MLA)} "
                               f"→ {_units_word(units)} (§17-2-0303-B.1)")
            else:
                arithmetic += "; the parcel is in the Predominance of the Block (606) district, whose two-unit rule does not raise this number"
        elif in_606 is None:
            rule_606 = "unchecked"
            caveat += (" We could not check whether the parcel is in the Predominance of the Block (606) district; "
                       "there, RS-3 allows a two-unit building at 1,500 sq ft per unit (§17-2-0303-B.1).")
        else:
            rule_606 = "not_in_district"
            caveat += " Not in a Predominance of the Block (606) district, so its two-unit rule (§17-2-0303-B.1) does not apply."
    rule_block_face: str | None = None
    if zone == "RS-3" and block_face is not None:
        rule_block_face = block_face.state
        face = _face_words(block_face)
        if block_face.state == "met":
            via_face = RULE_606_MAX_UNITS if lot >= RULE_606_MLA * RULE_606_MAX_UNITS else 0
            arithmetic += (f"; {face}: {block_face.two_plus} of {block_face.lots} lots hold two or more units by the "
                           f"Assessor's records (60% or more), so a two-unit building may use {RULE_606_MLA:,} sq ft per unit "
                           "(§17-2-0303-B.1; whether each was lawfully improved is not on record)")
            if via_face > units:
                arithmetic += f": {lot:,} ÷ {RULE_606_MLA:,} = {floor2(lot / RULE_606_MLA)} → {_units_word(via_face)}"
                units = via_face
        elif block_face.state == "not_met":
            arithmetic += f"; {face}: {block_face.two_plus} of {block_face.lots} lots hold two or more units, under the 60% the block-face rule needs"
        elif block_face.state == "not_computable":
            arithmetic += (f"; {face}: too few lots with a unit count on record to apply the block-face rule"
                           if block_face.lots else "; the block-face rule could not be applied (no block face found)")
        else:
            caveat += (" We could not check the block-face rule (60% of the block face with two or more units allows a "
                       "two-unit building at 1,500 sq ft per unit, §17-2-0303-B.1).")
    return {
        "units": units,
        "base_units": base_units,
        "lot_sqft": lot,
        "min_lot_area_per_unit": mla if units == base_units else RULE_606_MLA,
        "rule_block_face": rule_block_face,
        "arithmetic": arithmetic,
        "basis": "Minimum lot area per dwelling unit for the district",
        "caveat": caveat,
        "lot_area_note": note,
        "rule_606": rule_606,
    }


# --- Accessory dwelling units: coach houses and conversion units (F7) -----------------
#
# The ADU map layer returns a hit for any point inside an "ADU zone" polygon, but the
# zones only matter for RS districts (§17-7-0570): coach houses and conversion units are
# permitted by right in RT, RM and the B/C districts, and in an RS district only inside
# an ADU-Allowed RS Area, with that zone's limitations. The Profile used to say
# "ADU-eligible" for anything the layer hit and never named the zone or its limits
# (kit P6: Zone 10 = annual limit + owner occupancy).

_ADU_BY_RIGHT_PREFIXES = ("RT", "RM", "B1", "B2", "B3", "C1", "C2")


def adu_status(
    zone_class: str | None,
    in_adu_area: bool,
    adu_name: str | None = None,
    adu_limits: str | None = None,
) -> dict | None:
    """Can a coach house / conversion unit be added, and under what limits?

    ``allowed_with_limits`` (RS in an ADU-Allowed Area, with the zone and its limits),
    ``not_allowed`` (RS outside one), ``allowed_by_right`` (RT, RM, B1-C2). None for
    districts the use tables don't cover this way (C3, M, D, PD, POS, unknown).
    """
    if not zone_class:
        return None
    prefix, _ = _parse_zone_prefix(zone_class.strip().upper())
    if prefix == "RS":
        if in_adu_area:
            label = f"the {adu_name}" if adu_name else "an ADU-Allowed RS Area"
            note = (
                f"Coach houses and conversion units are permitted by right in this RS district because the "
                f"parcel is in {label} (§17-7-0570)."
            )
            if adu_limits:
                note += f" {adu_limits}"
            return {"status": "allowed_with_limits", "zone": adu_name, "limits": adu_limits, "note": note}
        return {
            "status": "not_allowed",
            "zone": None,
            "limits": None,
            "note": (
                "Coach houses and conversion units are permitted in an RS district only inside an "
                "ADU-Allowed RS Area (§17-7-0570); this parcel is not in one."
            ),
        }
    if prefix in _ADU_BY_RIGHT_PREFIXES:
        section = "§17-2-0207" if prefix in ("RT", "RM") else "§17-3-0207"
        return {
            "status": "allowed_by_right",
            "zone": None,
            "limits": None,
            "note": f"Coach houses and conversion units are permitted by right in this district ({section}).",
        }
    return None
