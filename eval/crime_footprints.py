"""Crime patterns step 0.4 (PRD C5.6-C5.7, decision Item 182): boundary gates B1-B2 and sufficiency Q1.

Live Socrata (``ijzp-q8t2``) through the step-0.2 classifier; no model calls. Row-level points stay in
``--out`` (git-ignored); only ``results.json`` (aggregate numbers) is committed.

    PYTHONPATH=. python -m eval.crime_footprints pull [--out DIR]
    PYTHONPATH=. python -m eval.crime_footprints run  --index discovery_index.db [--out DIR]

Definitions (all provisional where marked; step 0.5 owns the final band definition, step 0.3 the exposure tables):
* Window: the 36 matured months 2023-11-01 .. 2026-10-31 (category 4: 2024-08-01 on, its history start).
* Footprints: every point the City published for a block label, from all pulled incidents of the five families (2019+).
* Band (provisional): three bands by terciles of the exposed cells' RAW window counts (method 1); the same cut-points
  are applied to every method, so a flip means the method moved the cell, not that the cut-points moved.
* Exposed cell (provisional, no exposure tables yet): a cell containing a parcel (Discovery index, ``land_use_class``)
  of a class that can host the category. 1: residential, multi_family. 2: commercial, industrial. 3/4: those four plus
  unclassed (exempt/parking/public) land. 5: any parcel (streets, which have no parcel, are not modelled).
* B1: share of exposed cells with the same band under methods 1 and 2 (>= 90%).
* B2: base = H3 cell under method 2. Variants = equal-area squares at the four half-cell offsets with footprint
  weights, read at the H3 cell's centroid. Gate (strict reading of the PRD): share of exposed cells whose band is the
  same in the base and all four variants (>= 85%). The mean and the worst single variant are reported beside it.
* Q1: share of exposed cells whose expected count (method 2 count scaled to the window) is >= 3 (>= 80%).
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sqlite3
from collections import defaultdict
from pathlib import Path

import numpy as np

from backend.crime_patterns import footprints as fp
from backend.crime_patterns.categories import CATEGORIES, HISTORY_START, classify

DATASET = "https://data.cityofchicago.org/resource/ijzp-q8t2.json"
OUT = Path("eval/results/2026-12-11-crime-footprints")
WINDOW_END = "2026-10-31"
WINDOW_START = "2023-11-01"
FIELDS = "id,date,block,iucr,primary_type,location_description,latitude,longitude,community_area"
WHERE = ("date >= '2019-01-01' and date < '2026-12-01' and (primary_type in ('BURGLARY','MOTOR VEHICLE THEFT','ROBBERY') "
         "or iucr in ('0710','0760'))")
# Cell series: category 3 = completed only.
SERIES = {1: "Residential burglary", 2: "Commercial burglary", 3: "Vehicle stolen (completed)",
          4: "Break-ins to vehicles", 5: "Robbery of a person"}
HOSTS = {1: {"residential", "multi_family"}, 2: {"commercial", "industrial"},
         3: {"residential", "multi_family", "commercial", "industrial", ""}, 4: {"residential", "multi_family", "commercial", "industrial", ""},
         5: None}  # None = any parcel
B1_MIN, B2_MIN, Q1_MIN, Q1_COUNT = 0.90, 0.85, 0.80, 3.0


def cmd_pull(out: Path) -> None:
    import httpx
    out.mkdir(parents=True, exist_ok=True)
    headers = {"X-App-Token": os.environ["SOCRATA_APP_TOKEN"]} if os.environ.get("SOCRATA_APP_TOKEN") else {}
    n = 0
    with gzip.open(out / "rows.jsonl.gz", "wt") as f:
        offset = 0
        while True:
            q = f"select {FIELDS} where {WHERE} order by id limit 50000 offset {offset}"
            r = httpx.get(DATASET, params={"$query": q}, headers=headers, timeout=180)
            r.raise_for_status()
            rows = r.json()
            for row in rows:
                f.write(json.dumps(row) + "\n")
            n += len(rows)
            print("pulled", n)
            if len(rows) < 50000:
                break
            offset += 50000


def load_rows(out: Path) -> list[dict]:
    rows = []
    with gzip.open(out / "rows.jsonl.gz", "rt") as f:
        for line in f:
            r = json.loads(line)
            c = classify(r.get("iucr"), r.get("primary_type"), r.get("location_description"))
            cat = c.category
            if cat == 3 and c.subseries != "completed":
                cat = None
            r["cat"] = cat
            r["day"] = r["date"][:10]
            r["lat"] = float(r["latitude"]) if r.get("latitude") else None
            r["lon"] = float(r["longitude"]) if r.get("longitude") else None
            rows.append(r)
    return rows


def grid_ids(lat, lon, grid):
    """grid = ('h3', res) or ('sq', res, offset)."""
    return fp.h3_cells(lat, lon, grid[1]) if grid[0] == "h3" else fp.square_cells(np.asarray(lat), np.asarray(lon), grid[1], grid[2])


def exposed_cells(index: Path, res: int) -> dict[int, set]:
    con = sqlite3.connect(f"file:{index}?mode=ro", uri=True)
    rows = con.execute("select lat, lon, coalesce(json_extract(attrs,'$.land_use_class'),'') from parcels where lat is not null").fetchall()
    lat = [r[0] for r in rows]
    lon = [r[1] for r in rows]
    cells = fp.h3_cells(lat, lon, res)
    by_class: dict[str, set] = defaultdict(set)
    for c, r in zip(cells, rows, strict=True):
        by_class[r[2]].add(c)
    allc = set().union(*by_class.values())
    return {k: (allc if h is None else set().union(*[by_class.get(x, set()) for x in h])) for k, h in HOSTS.items()}


def days(a: str, b: str) -> int:
    from datetime import date
    return (date.fromisoformat(b) - date.fromisoformat(a)).days + 1


def run_resolution(rows, res, exposed, windows):
    pts = [r for r in rows if r["lat"] is not None]
    blocks_all = [r["block"] for r in pts]
    lat_all = np.array([r["lat"] for r in pts])
    lon_all = np.array([r["lon"] for r in pts])
    base_cells = grid_ids(lat_all, lon_all, ("h3", res))
    base_fp = fp.build_footprints(blocks_all, base_cells)
    sq_cells = {off: grid_ids(lat_all, lon_all, ("sq", res, off)) for off in fp.GRID_OFFSETS}
    sq_fp = {off: fp.build_footprints(blocks_all, sq_cells[off]) for off in fp.GRID_OFFSETS}
    import h3
    out = {}
    for cat in SERIES:
        start = max(windows[0], HISTORY_START.get(cat, windows[0]))
        idx = [i for i, r in enumerate(pts) if r["cat"] == cat and start <= r["day"] <= WINDOW_END]
        ex = sorted(exposed[cat])
        exs = set(ex)
        blocks = [blocks_all[i] for i in idx]
        own = [base_cells[i] for i in idx]
        raw = fp.raw_counts(own)
        m2 = fp.footprint_counts(blocks, own, base_fp)
        v1 = [raw.get(c, 0.0) for c in ex]
        v2 = [m2.get(c, 0.0) for c in ex]
        cuts = fp.band_cutpoints(v1)
        b1, b2 = [fp.band_of(v, cuts) for v in v1], [fp.band_of(v, cuts) for v in v2]
        B1 = fp.agreement(b1, b2)
        cen = np.array([h3.cell_to_latlng(c) for c in ex])
        var_bands, raw_var_bands = [], []
        for off in fp.GRID_OFFSETS:
            sq_own = [sq_cells[off][i] for i in idx]
            cnt = fp.footprint_counts(blocks, sq_own, sq_fp[off])
            rcnt = fp.raw_counts(sq_own)
            at = fp.square_cells(cen[:, 0], cen[:, 1], res, off)
            var_bands.append([fp.band_of(cnt.get(c, 0.0), cuts) for c in at])
            raw_var_bands.append([fp.band_of(rcnt.get(c, 0.0), cuts) for c in at])
        # Control: the same test on RAW points (raw H3 band vs raw squares): how much of the disagreement is the grid
        # change and the band definition, not the footprint weights.
        raw_per_var = [fp.agreement(b1, vb) for vb in raw_var_bands]
        raw_strict = float(np.mean([all(b1[k] == vb[k] for vb in raw_var_bands) for k in range(len(ex))]))
        per_var = [fp.agreement(b2, vb) for vb in var_bands]
        strict = float(np.mean([all(b2[k] == vb[k] for vb in var_bands) for k in range(len(ex))]))
        n_days = days(start, WINDOW_END)
        q1 = {name: float(np.mean([v * d / n_days >= Q1_COUNT for v in v2])) for name, d in (("36mo", n_days), ("91d", 91), ("28d", 28))}
        coords_total = sum(1 for r in rows if r["cat"] == cat and start <= r["day"] <= WINDOW_END)
        out[cat] = {
            "window": [start, WINDOW_END], "exposed_cells": len(ex), "incidents_with_coords": len(idx),
            "incidents_without_coords": coords_total - len(idx),
            "incidents_in_unexposed_cells": sum(1 for c in own if c not in exs),
            "band_cutpoints": [round(c, 3) for c in cuts], "B1": round(B1, 4),
            "B2_strict": round(strict, 4), "B2_per_variant": [round(x, 4) for x in per_var],
            "B2_mean": round(float(np.mean(per_var)), 4),
            "B2_control_raw": {"strict": round(raw_strict, 4), "mean": round(float(np.mean(raw_per_var)), 4), "worst": round(min(raw_per_var), 4)}, "B2_worst": round(min(per_var), 4),
            "Q1": {k: round(v, 4) for k, v in q1.items()},
            "pass": {"B1": B1 >= B1_MIN, "B2": strict >= B2_MIN, "Q1_36mo": q1["36mo"] >= Q1_MIN},
        }
    return out


def cmd_run(out: Path, index: Path) -> None:
    rows = load_rows(out)
    results: dict = {"window_end": WINDOW_END, "gates": {"B1": B1_MIN, "B2": B2_MIN, "Q1": Q1_MIN, "Q1_count": Q1_COUNT},
                     "footprint_points": sum(1 for r in rows if r["lat"] is not None),
                     "min_footprint_points": fp.MIN_FOOTPRINT_POINTS, "resolutions": {}, "chosen": {}}
    blocks = defaultdict(int)
    for r in rows:
        if r["lat"] is not None:
            blocks[r["block"]] += 1
    results["blocks"] = len(blocks)
    results["blocks_thin"] = sum(1 for n in blocks.values() if n < fp.MIN_FOOTPRINT_POINTS)
    for res in fp.H3_RESOLUTIONS:
        print("res", res)
        results["resolutions"][str(res)] = run_resolution(rows, res, exposed_cells(index, res), (WINDOW_START,))
    for cat in SERIES:
        ok = [res for res in sorted(fp.H3_RESOLUTIONS, reverse=True)
              if all(results["resolutions"][str(res)][cat]["pass"].values())]
        results["chosen"][str(cat)] = ok[0] if ok else None
    (out / "results.json").write_text(json.dumps(results, indent=1, default=str))
    print(f"{'cat':32s} res  exposed   B1     B2s   B2worst  Q1-36m  Q1-91d  Q1-28d  pass")
    for cat, name in SERIES.items():
        for res in sorted(fp.H3_RESOLUTIONS, reverse=True):
            x = results["resolutions"][str(res)][cat]
            print(f"{name:32s} {res}  {x['exposed_cells']:7d} {x['B1']:6.1%} {x['B2_strict']:6.1%} {x['B2_worst']:7.1%} "
                  f"{x['Q1']['36mo']:7.1%} {x['Q1']['91d']:7.1%} {x['Q1']['28d']:7.1%} mean {x['B2_mean']:.1%} raw-ctl mean {x['B2_control_raw']['mean']:.1%} strict {x['B2_control_raw']['strict']:.1%}  {sorted(k for k, v in x['pass'].items() if v)}")
    print("chosen:", results["chosen"], "blocks", results["blocks"], "thin", results["blocks_thin"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["pull", "run"])
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--index", type=Path)
    a = ap.parse_args()
    cmd_pull(a.out) if a.cmd == "pull" else cmd_run(a.out, a.index)


if __name__ == "__main__":
    assert CATEGORIES
    main()
