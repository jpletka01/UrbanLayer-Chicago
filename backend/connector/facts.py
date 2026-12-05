"""Profile provenance entries as §6 facts, and every source as a real URL (PRD §6; decision Item 151).

The Profile's provenance (``backend/provenance.py``) already says, for each figure, who published it, how old it
is, the exact code section behind a rule, how it was made and how far to trust it. The connector reads that and
nothing else, so a figure can't differ between the site and an outside model:

- ``tier`` ``our_calculation`` → ``calculation``; a code table or code text → ``code_rule`` with its section;
  everything else → ``record``.
- ``confidence: withheld`` → ``unknown`` with the reason, and no value (the Profile hides those too, rule 38).
- ``confidence: low`` keeps the value and says why in the caveat.
- Walk Score is dropped wherever it appears (its terms forbid passing it on, PRD §9).

URLs come from the data-health registry's locators (a Socrata dataset's page, an ArcGIS layer), the entry's own
link, or American Legal's Chicago code for a section. American Legal's section pages have node ids we don't
hold, so a code source links the code and names the exact section beside it.
"""

from __future__ import annotations

from backend.connector.envelope import Fact, Source

AMERICAN_LEGAL = "https://codelibrary.amlegal.com/codes/chicago/latest/chicago_il"
WALK_SCORE_PREFIXES = ("neighborhood.walkscore",)
_PORTALS = {"city": "https://data.cityofchicago.org/d/", "cook": "https://datacatalog.cookcountyil.gov/d/"}
_FIXED = {
    "cook.ptaxsim": ("Cook County PTAXSIM (property tax data)", "https://github.com/ccao-data/ptaxsim"),
    "census.reporter.acs": ("U.S. Census Bureau ACS, via Census Reporter", "https://censusreporter.org/"),
    "census.geocoder": ("U.S. Census Geocoder", "https://geocoding.geo.census.gov/geocoder/"),
    "chi.cta.gtfs": ("CTA schedule data (GTFS)", "https://www.transitchicago.com/developers/gtfs/"),
    "chi.clerk.legislation": ("Office of the City Clerk, legislation", "https://chicityclerkelms.chicago.gov/"),
}


def code_source(section: str, as_of: str | None = None) -> Source:
    return Source(label=f"Municipal Code of Chicago §{section}", url=AMERICAN_LEGAL, section=section, as_of=as_of)


def source_for(source_id: str | None, *, url: str | None = None, as_of: str | None = None) -> Source | None:
    """The publisher's page for a registry source id, or None when we have no public URL for it."""
    if url and url.startswith("https://") and "walkscore" not in url:
        from backend.data_health.registry import BY_ID

        spec = BY_ID.get(source_id or "")
        return Source(label=spec.name if spec else "Source", url=url, as_of=as_of)
    if not source_id or source_id.startswith(WALK_SCORE_PREFIXES) or source_id == "private.walkscore":
        return None
    if source_id in _FIXED:
        label, link = _FIXED[source_id]
        return Source(label=label, url=link, as_of=as_of)
    from backend.data_health.registry import BY_ID

    spec = BY_ID.get(source_id)
    if spec is None:
        return None
    if spec.kind == "socrata":
        portal, _, dataset = spec.locator.partition(":")
        if portal in _PORTALS:
            return Source(label=f"{spec.publisher}: {spec.name}", url=_PORTALS[portal] + dataset, as_of=as_of)
    if spec.kind == "arcgis_layer" and spec.locator.startswith("https://"):
        return Source(label=f"{spec.publisher}: {spec.name}", url=spec.locator, as_of=as_of)
    return None


def _is_code_rule(entry: dict) -> bool:
    return bool(entry.get("section")) and (
        entry.get("kind") == "code_text" or entry.get("method_key") in ("code_table", "published_text"))


# A figure the provenance carries as a bare number, with the words that give it its unit.
_UNIT_WORDS = {"zoning.tod_benefits": "Transit-served: required parking can be cut by up to {}%."}


def fact_from_entry(fact_id: str, entry: dict, *, arithmetic: str | None = None, caveat: str | None = None) -> Fact:
    confidence = entry.get("confidence") or "standard"
    reasons = ", ".join(entry.get("confidence_reasons") or []) or None
    if confidence == "withheld":
        return Fact(kind="unknown", id=fact_id,
                    reason=f"withheld: too little evidence to state ({reasons or 'low confidence'})")
    note = entry.get("note")
    if fact_id in _UNIT_WORDS and isinstance(entry.get("value"), (int, float)) and not note:
        note = _UNIT_WORDS[fact_id].format(entry["value"])
    parts = [p for p in (caveat or note, f"low confidence ({reasons})" if confidence == "low" else None) if p]
    common = dict(id=fact_id, value=entry.get("value"), source_id=entry.get("source_id"), as_of=entry.get("as_of"),
                  caveat="; ".join(parts) or None)
    if entry.get("tier") == "our_calculation" or entry.get("kind") == "derived":
        return Fact(kind="calculation", arithmetic=arithmetic, **common)
    if _is_code_rule(entry):
        return Fact(kind="code_rule", section=entry.get("section"), **common)
    return Fact(kind="record", **common)


def sources_for_entries(entries: dict[str, dict]) -> list[Source]:
    """One source per publisher page or code section the entries rest on, in first-seen order."""
    out: list[Source] = []
    seen: set[tuple[str, str | None]] = set()
    for fid, e in entries.items():
        if fid.startswith(WALK_SCORE_PREFIXES) or e.get("confidence") == "withheld":
            continue
        if e.get("section") and _is_code_rule(e):
            src = code_source(e["section"], e.get("as_of"))
        else:
            src = source_for(e.get("source_id"), url=e.get("url"), as_of=e.get("as_of"))
        if src is None:
            continue
        key = (src.url, src.section)
        if key not in seen:
            seen.add(key)
            out.append(src)
    return out


def floor2(x: float) -> str:
    """Two decimals, rounded down, so 11,951 ÷ 1,000 reads 11.95 and never "12.0 → 11" (PRD §6)."""
    return f"{int(x * 100) / 100:.2f}"


def code_currency_now():
    """The code text's date and how many Title 17 amendments passed since (None for the count when the Clerk
    check is stale: never "0" without a check, as on the site)."""
    from backend.connector.envelope import CodeCurrency
    from backend.legislation.currency import code_currency

    cc = code_currency()
    if not cc:
        return None
    since = cc.get("since")
    return CodeCurrency(date=cc.get("current_through"),
                        title17_amendments_since=since.get("title17") if since else None)
