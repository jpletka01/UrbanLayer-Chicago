"""Fairness dimension F3 by community area (PRD §6b), the part that depends on no reading (step 0.7, Item 187).

    PYTHONPATH=. python -m eval.crime_missing_data

Share of incidents with no coordinates, and share of burglaries at a location that can't be placed as residential or
commercial, citywide and per community area. Reads the local row caches of steps 0.5 and 0.6; writes aggregates only.
"""

from __future__ import annotations

import gzip
import json
from collections import Counter
from pathlib import Path

from backend.crime_patterns.categories import classify
from eval import crime_descriptive as cd
from eval.crime_forecast import CACHE

OUT = Path("eval/results/2026-12-12-crime-forecast/missing_data.json")
SINCE = "2022-01-01"
MIN_INCIDENTS = 200  # smaller areas are too thin for a share to mean much


def shares(total: Counter, missing: Counter) -> dict:
    citywide = sum(missing.values()) / sum(total.values())
    big = {a: missing[a] / n for a, n in total.items() if a and n >= MIN_INCIDENTS}
    over = {str(a): round(v, 4) for a, v in sorted(big.items()) if v > 2 * citywide}
    return {"incidents": sum(total.values()), "citywide": round(citywide, 4), "areas_measured": len(big),
            "areas_over_twice_citywide": over, "highest": round(max(big.values()), 4)}


def main() -> None:
    rows = []
    for path in (cd.CACHE / "rows.json.gz", CACHE / "sealed_rows.json.gz"):
        with gzip.open(path, "rt") as handle:
            rows += json.load(handle)
    all_n, no_point, burglary, unplaced = Counter(), Counter(), Counter(), Counter()
    for r in rows:
        if r["date"][:10] < SINCE:
            continue
        c = classify(r.get("iucr"), r.get("primary_type"), r.get("location_description"))
        area = int(r.get("community_area") or 0)
        all_n[area] += 1
        no_point[area] += not r.get("latitude")
        if c.location is not None:
            burglary[area] += 1
            unplaced[area] += c.category is None
    out = {"from": SINCE, "to": max(r["date"][:10] for r in rows), "no_coordinates": shares(all_n, no_point),
           "burglary_location_unplaced": shares(burglary, unplaced)}
    OUT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
