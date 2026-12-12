"""Build the exposure tables: allocate every denominator to H3 res 7, 8, 9 cells by the PRD §4a rules.

Writes to the local cache (not git): ``cells_r{res}_{vintage}.csv`` (one row per cell, every candidate denominator with its
fallback share and allocation mix), ``alloc_stats.json`` (the shares by allocation step, whole-block shares) and
``incidents.csv`` (the classified incidents with their cells). ``gates`` reads these.

Vintages (the denominators as they stood at each X2 fold's forecast origin; PRD §3 leakage rule): ``fold1`` = 2022-11-30,
``fold2`` = 2023-11-30, ``current`` = 2026-12-11. Only licenses (by term dates), LODES (latest year released at the origin)
and CTA entries (the 12 months before) change by vintage; the Census 2020 counts are fixed, the Assessor, ACS and parcel
sources are the current vintage at every origin (stated limit, Item 182).
"""

from __future__ import annotations

import collections
import json
import time

import h3
import numpy as np
import pandas as pd
import shapely
from shapely.geometry import Point

from backend.crime_patterns.categories import classify
from backend.crime_patterns.exposure import CellLedger, allocate

from . import geo
from .fetch import CACHE

RES = (7, 8, 9)
VINTAGES = {"fold1": {"date": "2022-11-30", "lodes": 2020, "cta_year": 2022},
            "fold2": {"date": "2023-11-30", "lodes": 2021, "cta_year": 2023},
            "current": {"date": "2026-12-11", "lodes": 2022, "cta_year": 2024}}
STALL_SQFT = 330  # one parking stall with its aisle share; a stated conversion for the parking-supply candidate
COMMUTE = json.loads((CACHE / "acs_commute_chicago.json").read_text()) if (CACHE / "acs_commute_chicago.json").exists() else {}


def _t() -> float:
    return time.time()


def drive_factor() -> float:
    """Vehicles parked at a workplace per job: drove alone + half the carpoolers (Chicago workplaces, ACS B08601)."""
    tot, alone, pool = (float(COMMUTE[k]) for k in ("B08601_001E", "B08601_003E", "B08601_004E"))
    return (alone + pool / 2) / tot


def build() -> None:
    t0 = _t()
    CACHE.mkdir(parents=True, exist_ok=True)
    cas, city = geo.load_city()
    print("blocks...", flush=True)
    blocks = geo.load_blocks(city)
    bgeoms = np.array([b["geom"] for b in blocks], dtype=object)
    bidx = {b["geoid"]: i for i, b in enumerate(blocks)}
    print(f"  {len(blocks)} blocks, {sum(b['Hocc'] for b in blocks):,} occupied units, {sum(b['P'] for b in blocks):,} residents ({_t()-t0:.0f}s)", flush=True)
    print("parcels...", flush=True)
    parcels = geo.load_parcels()
    geo.attach_polygons(parcels)
    standin = sum(1 for p in parcels if p.get("geom_standin"))
    pgeoms = np.array([p["geom"] for p in parcels], dtype=object)
    print(f"  {len(parcels)} PIN10 lots ({standin} with a point stand-in polygon); {sum(p['units'] for p in parcels):,.0f} Assessor units ({_t()-t0:.0f}s)", flush=True)
    src_mix = collections.Counter(s for p in parcels for s in p["sources"])
    resid = [p for p in parcels if p["use"] in ("residential", "multi_family")]
    unit_cov = sum(1 for p in resid if p["units"] > 0) / max(1, len(resid))

    # parcel -> block, parcel use groups
    from shapely.strtree import STRtree
    btree = STRtree(bgeoms)
    ppts = shapely.point_on_surface(pgeoms)
    pi, bi = btree.query(ppts, predicate="within")
    parcel_block = {}
    for a, b in zip(pi, bi, strict=True):
        parcel_block.setdefault(int(a), int(b))
    print(f"  {len(parcel_block)} lots fall in a city block ({_t()-t0:.0f}s)", flush=True)
    # footprints -> parcel (use group) -> block
    print("footprints...", flush=True)
    fp_area, fp_pts = geo.load_footprints()
    ptree = STRtree(pgeoms)
    fi, fj = ptree.query(fp_pts, predicate="within")
    fp_parcel = {}
    for a, b in zip(fi, fj, strict=True):
        fp_parcel.setdefault(int(a), int(b))
    print(f"  {len(fp_parcel)}/{len(fp_area)} footprints on a lot ({_t()-t0:.0f}s)", flush=True)

    use_group = lambda p: "res" if p["use"] in ("residential", "multi_family") else ("job" if p["use"] in ("commercial", "industrial") else "other")  # noqa: E731
    groups = [use_group(p) for p in parcels]
    p_area = np.array([g.area for g in pgeoms]) * geo.FT2_PER_DEG2  # ft^2 from the polygon
    p_land = np.array([p["land_sqft"] or 0.0 for p in parcels])
    p_land = np.where(p_land > 0, p_land, p_area)

    lodes = {y: {g: j for g, j in json.loads((CACHE / f"lodes_{y}.json").read_text())} for y in (2020, 2021, 2022)}
    acs = json.loads((CACHE / "acs_tracts.json").read_text())
    lic = json.loads((CACHE / "licenses.json").read_text())
    cta = json.loads((CACHE / "cta.json").read_text())
    k_drive = drive_factor()

    stats: dict = {"blocks": len(blocks), "parcels": len(parcels), "parcel_standin_polygons": standin, "units_sources": dict(src_mix),
                   "residential_lots_with_units": round(unit_cov, 4), "drive_factor": round(k_drive, 4), "res": {}}
    # tract -> its blocks (vehicles)
    tract_blocks = collections.defaultdict(list)
    for b in blocks:
        tract_blocks[b["geoid"][:11]].append(b["geoid"])

    for res in RES:
        print(f"== res {res} ==", flush=True)
        # --- parcel -> cell shares (area split) ---
        p_shares: list[dict[str, float]] = [geo.area_shares(g, res) for g in pgeoms]
        print(f"  parcel shares ({_t()-t0:.0f}s); crossing {sum(1 for s in p_shares if len(s) > 1)/len(p_shares):.3%}", flush=True)
        # --- block -> cell shares and per-step weights ---
        b_shares = [geo.area_shares(b["geom"], res) for b in blocks]
        whole = [len(s) == 1 for s in b_shares]
        # weights by (block, cell): step 1 (units/commercial area), 2 (footprints), 3 (land use), 4 (plain area)
        w1 = {"res": collections.defaultdict(lambda: collections.defaultdict(float)), "job": collections.defaultdict(lambda: collections.defaultdict(float))}
        w2 = {"res": collections.defaultdict(lambda: collections.defaultdict(float)), "job": collections.defaultdict(lambda: collections.defaultdict(float))}
        w3 = {"res": collections.defaultdict(lambda: collections.defaultdict(float)), "job": collections.defaultdict(lambda: collections.defaultdict(float))}
        for k, p in enumerate(parcels):
            b = parcel_block.get(k)
            if b is None or whole[b]:
                continue
            g = groups[k]
            if g not in ("res", "job"):
                continue
            for cell, sh in p_shares[k].items():
                if g == "res":
                    w1["res"][b][cell] += p["units"] * sh
                else:
                    w1["job"][b][cell] += p["bldg_sqft"] * sh
                w3[g][b][cell] += p_land[k] * sh
        for f, k in fp_parcel.items():
            b = parcel_block.get(k)
            if b is None or whole[b]:
                continue
            g = groups[k]
            if g in ("res", "job"):
                for cell, sh in p_shares[k].items():
                    w2[g][b][cell] += fp_area[f] * sh
        allocs = {"res": [], "job": []}
        plain = []
        for i, b in enumerate(blocks):
            plain.append(allocate(None if not whole[i] else next(iter(b_shares[i])), [{}, {}, {}, b_shares[i]]))
            for kind in ("res", "job"):
                allocs[kind].append(allocate(next(iter(b_shares[i])) if whole[i] else None, [w1[kind][i], w2[kind][i], w3[kind][i], b_shares[i]]))
        # report: shares allocated at each step
        hocc = np.array([b["Hocc"] for b in blocks], float)
        jobs22 = np.array([lodes[2022].get(b["geoid"], 0) for b in blocks], float)
        step_stats = {}
        for name, kind, mass in (("housing_units", "res", hocc), ("jobs", "job", jobs22)):
            c = collections.Counter()
            for a, m in zip(allocs[kind], mass, strict=True):
                if a is not None:
                    c[a.method] += m
            tot = sum(c.values()) or 1
            step_stats[name] = {k: round(v / tot, 4) for k, v in c.items()}
        stats["res"][res] = {"blocks_whole": round(sum(whole) / len(blocks), 4), "housing_in_whole_blocks": round(float(hocc[np.array(whole)].sum() / hocc.sum()), 4),
                             "by_step": step_stats, "parcels_crossing_cells": round(sum(1 for s in p_shares if len(s) > 1) / len(p_shares), 4)}
        print("  ", stats["res"][res], f"({_t()-t0:.0f}s)", flush=True)

        # --- cells ---
        cells = sorted({c for s in b_shares for c in s})
        print(f"  {len(cells)} cells", flush=True)
        city_area = {c: geo.city_cell_area_km2(c, city) for c in cells}
        lat_lon = {c: h3.cell_to_latlng(c) for c in cells}

        def led_blocks(totals: np.ndarray, kind: str, use_plain: bool = False) -> CellLedger:
            led = CellLedger()
            for i, tot in enumerate(totals):
                if tot > 0:
                    a = plain[i] if use_plain else allocs[kind][i]
                    if a is not None:
                        led.add(float(tot), a)
            return led

        def led_tract_vehicles(use_plain: bool) -> CellLedger:
            led = CellLedger()
            for tract, geoids in tract_blocks.items():
                v = (acs.get(tract) or [None])[0]
                if not v:
                    continue
                idx = [bidx[g] for g in geoids]
                w = np.array([blocks[i]["Hocc"] for i in idx], float)
                method_area = use_plain
                if use_plain or w.sum() <= 0:
                    w = np.array([blocks[i]["geom"].area for i in idx], float)  # plain: by block area
                    method_area = True
                for i, wi in zip(idx, w, strict=True):
                    if wi <= 0:
                        continue
                    amount = v * wi / w.sum()
                    a = plain[i] if method_area else allocs["res"][i]
                    if a is not None:
                        led.add(float(amount), a)
            return led

        parcel_led = {n: CellLedger() for n in ("units", "units_new", "comm_bsf", "park_stalls", "land_res", "land_comm", "land_all")}
        for k, p in enumerate(parcels):
            for cell, sh in p_shares[k].items():
                if p["units"]:
                    parcel_led["units"].add_direct(cell, p["units"] * sh, "parcel")
                if p["units_new"]:
                    parcel_led["units_new"].add_direct(cell, p["units_new"] * sh, "parcel")
                if groups[k] == "job":
                    parcel_led["comm_bsf"].add_direct(cell, p["bldg_sqft"] * sh, "parcel")
                    parcel_led["land_comm"].add_direct(cell, p_land[k] * sh, "parcel")
                elif groups[k] == "res":
                    parcel_led["land_res"].add_direct(cell, p_land[k] * sh, "parcel")
                if p["parking"]:
                    parcel_led["park_stalls"].add_direct(cell, p_land[k] * sh / STALL_SQFT, "parcel")
                parcel_led["land_all"].add_direct(cell, p_land[k] * sh, "parcel")

        htot = np.array([b["H"] for b in blocks], float)
        census_tot, census_tot_plain = led_blocks(htot, "res"), led_blocks(htot, "res", True)
        census = led_blocks(hocc, "res")
        census_plain = led_blocks(hocc, "res", True)
        res_pop = led_blocks(np.array([b["P"] for b in blocks], float), "res")
        res_pop_plain = led_blocks(np.array([b["P"] for b in blocks], float), "res", True)
        veh = led_tract_vehicles(False)
        veh_plain = led_tract_vehicles(True)
        stats["res"][res]["vehicle_tracts_without_housing_weight"] = sum(1 for t, g in tract_blocks.items() if acs.get(t, [None])[0] and sum(blocks[bidx[x]]["Hocc"] for x in g) <= 0)

        for vname, v in VINTAGES.items():
            jobs = np.array([lodes[v["lodes"]].get(b["geoid"], 0) for b in blocks], float)
            jobs_led, jobs_plain = led_blocks(jobs, "job"), led_blocks(jobs, "job", True)
            # licenses: distinct addresses active on the vintage date, assigned to their cell
            seen, lic_led = set(), CellLedger()
            for acct, site, addr, la, lo, st, en, _ in lic:
                if st <= v["date"] <= en:
                    key = (addr or "").upper().split(" ")[:4] and " ".join((addr or "").upper().split()[:4]) or (round(la, 5), round(lo, 5))
                    key = (key, round(la, 4), round(lo, 4))
                    if key not in seen:
                        seen.add(key)
                        lic_led.add_direct(h3.latlng_to_cell(la, lo, res), 1.0, "point")
            # CTA: mean weekday entries over the vintage's 12 months
            rides = collections.defaultdict(list)
            for sid, ym, r in cta["rides"]:
                y = int(ym[:4])
                if y == v["cta_year"]:
                    rides[sid].append(r)
            cta_led = CellLedger()
            for sid, rs in rides.items():
                s = cta["stations"].get(sid)
                if s:
                    cta_led.add_direct(h3.latlng_to_cell(s["lat"], s["lon"], res), float(np.mean(rs)), "point")

            rows = []
            for c in cells:
                lat, lon = lat_lon[c]
                r = {"cell": c, "lat": lat, "lon": lon, "area_km2": city_area[c]}
                spec = {
                    "h_census": (census, census_plain), "h_total": (census_tot, census_tot_plain), "h_assessor": (parcel_led["units"], None), "c_licenses": (lic_led, None),
                    "c_bldg_area": (parcel_led["comm_bsf"], None), "c_jobs": (jobs_led, jobs_plain), "v_acs": (veh, veh_plain),
                    "v_parking": (parcel_led["park_stalls"], None), "pop_res": (res_pop, res_pop_plain),
                }
                for name, (led, led_pl) in spec.items():
                    r[name] = led.value(c)
                    r[name + "_fallback"] = led.fallback_share(c)
                    r[name + "_plain"] = led_pl.value(c) if led_pl else r[name]
                r["h_assessor_new"] = parcel_led["units_new"].value(c)
                r["v_commuter"] = r["v_acs"] + k_drive * r["c_jobs"]
                r["v_commuter_plain"] = r["v_acs_plain"] + k_drive * r["c_jobs_plain"]
                r["v_commuter_fallback"] = (r["v_acs_fallback"] * r["v_acs"] + r["c_jobs_fallback"] * k_drive * r["c_jobs"]) / r["v_commuter"] if r["v_commuter"] > 0 else 0.0
                r["p_resjobs"] = r["pop_res"] + r["c_jobs"]
                r["p_resjobs_plain"] = r["pop_res_plain"] + r["c_jobs_plain"]
                r["p_resjobs_fallback"] = (r["pop_res_fallback"] * r["pop_res"] + r["c_jobs_fallback"] * r["c_jobs"]) / r["p_resjobs"] if r["p_resjobs"] > 0 else 0.0
                r["transit"] = cta_led.value(c)
                r["p_transit"] = r["p_resjobs"] + r["transit"]
                r["p_transit_plain"] = r["p_resjobs_plain"] + r["transit"]
                r["p_transit_fallback"] = r["p_resjobs_fallback"] * r["p_resjobs"] / r["p_transit"] if r["p_transit"] > 0 else 0.0
                lt = parcel_led["land_all"].value(c)
                r["land_res"], r["land_comm"] = parcel_led["land_res"].value(c), parcel_led["land_comm"].value(c)
                r["land_parcel_share"] = lt / (city_area[c] * geo.SQFT_PER_KM2) if city_area[c] > 0 else 0.0
                r["mix_h_census"] = json.dumps({k: round(x, 3) for k, x in census.mix(c).items()})
                rows.append(r)
            df = pd.DataFrame(rows)
            # community area of each cell: the one holding its center, else the nearest (cells straddling the edge)
            ca_of = []
            for lat, lon in zip(df["lat"], df["lon"], strict=True):
                pt = Point(lon, lat)
                hit = [n for n, g in cas.items() if g.contains(pt)]
                ca_of.append(hit[0] if hit else min(cas, key=lambda n: cas[n].distance(pt)))
            df["ca"] = ca_of
            df.to_csv(CACHE / f"cells_r{res}_{vname}.csv", index=False)
            print(f"  wrote cells_r{res}_{vname}.csv ({len(df)}) ({_t()-t0:.0f}s)", flush=True)
    (CACHE / "alloc_stats.json").write_text(json.dumps(stats, indent=1, default=str))

    # --- incidents: classify, assign to cells ---
    print("incidents...", flush=True)
    rows, skipped = [], collections.Counter()
    for r in json.loads((CACHE / "crime.json").read_text()):
        c = classify(r.get("iucr"), r.get("primary_type"), r.get("location_description"))
        key = None
        if c.category == 3:
            key = "3" if c.subseries == "completed" else None
        elif c.category:
            key = str(c.category)
        if not key:
            skipped[c.reason or "other_family"] += 1
            continue
        if "latitude" not in r or "longitude" not in r:
            skipped["no_coordinates:" + key] += 1
            continue
        lat, lon = float(r["latitude"]), float(r["longitude"])
        rows.append({"id": r["id"], "date": r["date"][:10], "cat": key, "lat": lat, "lon": lon,
                     **{f"c{res}": h3.latlng_to_cell(lat, lon, res) for res in RES}})
    pd.DataFrame(rows).to_csv(CACHE / "incidents.csv", index=False)
    (CACHE / "incident_stats.json").write_text(json.dumps({"kept": len(rows), "skipped": dict(skipped)}, indent=1))
    print(f"  {len(rows)} incidents kept; skipped {dict(skipped)}  (total {_t()-t0:.0f}s)", flush=True)


def main(*args) -> None:
    build()
