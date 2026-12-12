"""Crime patterns step 0.5 (PRD C5.8-C5.9, decision Item 184): resolution choice, D1-D3, S1-S2, A1-A2.

Validation data only: ``fetch`` asks for nothing on or after 2025-01-01 (the sealed test) and ``run`` asserts it.
Needs step 0.3's cell tables (``python -m eval.crime_exposure fetch; build``) and the packages in
``eval/crime_exposure/requirements.txt``. Rows stay in the local cache; only ``results.json`` (aggregates) is committed.

    PYTHONPATH=. python -m eval.crime_descriptive fetch
    PYTHONPATH=. python -m eval.crime_descriptive run --index <discovery_index.db>

Definitions fixed before the first run:
* Cells counted by the PRD §4b block-footprint weights (footprints from the 2019-2024 points); raw points beside it.
* Units: H3 res 7, 8, 9 and community areas (``ca``, the one coarser unit tested).
* Window: 2022-01-01 .. 2024-12-31 (36 months), three blocks = calendar years. Anomaly quarters: 2024 Q1-Q4, each
  against the 36 months before it.
* Quantity: category 1 = rate per Census occupied home (passes X1-X3 at res 7). Categories 2, 3, 5 have no passing
  denominator, so they are read as peer-compared counts (PRD §4a fallback i, no per-unit figure). Category 2 per
  licensed address is reported beside it.
* Bands: ``descriptive.PRIMARY_BANDS`` inside peer groups.
* Resolution choice: the finest unit passing Q1 (36 months), B1 and, where a per-unit rate is shown, X1-X3. B2 is
  reported under the PRD's reading and under a second one (squares against shifted squares); it is not moved.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
from collections import Counter
from pathlib import Path

import h3
import numpy as np
import pandas as pd
from scipy import sparse

from backend.crime_patterns import descriptive as d
from backend.crime_patterns import footprints as fp
from backend.crime_patterns.categories import HISTORY_START, classify
from backend.crime_patterns.exposure import FLOORS, SOURCE_GAP_MAX, suppress
from eval import crime_footprints as cf
from eval.crime_exposure import gates

CACHE = Path(os.environ.get("CRIME_DESCRIPTIVE_CACHE", "~/urbanlayer-local-data/crime-descriptive")).expanduser()
OUT = Path("eval/results/2026-12-12-crime-descriptive")
SEALED_FROM = "2025-01-01"
FIRST_DAY = "2019-01-01"
YEARS = (2022, 2023, 2024)
WINDOW = ("2022-01-01", "2024-12-31")
QUARTERS = (("01-01", "03-31"), ("04-01", "06-30"), ("07-01", "09-30"), ("10-01", "12-31"))
CATS = (1, 2, 3, 4, 5)
UNITS = (7, 8, 9, "ca")
DESC_UNITS = (7, 8, "ca")  # res 9 passes Q1 for no category
RESAMPLES = 200
PLACEBO_REPS = 500
SEED = 184


# --- data -------------------------------------------------------------------------------------------------------
def cmd_fetch() -> None:
    import httpx
    CACHE.mkdir(parents=True, exist_ok=True)
    headers = {"X-App-Token": os.environ["SOCRATA_APP_TOKEN"]} if os.environ.get("SOCRATA_APP_TOKEN") else {}
    where = (f"date >= '{FIRST_DAY}' and date < '{SEALED_FROM}' and (primary_type in ('BURGLARY','MOTOR VEHICLE THEFT','ROBBERY') "
             "or iucr in ('0710','0760'))")
    rows: list[dict] = []
    with httpx.Client(timeout=180, headers=headers) as c:
        while True:
            q = f"select {cf.FIELDS} where {where} order by id limit 50000 offset {len(rows)}"
            r = c.get(cf.DATASET, params={"$query": q})
            r.raise_for_status()
            page = r.json()
            rows += page
            print("pulled", len(rows), flush=True)
            if len(page) < 50000:
                break
    assert all(r["date"] < SEALED_FROM for r in rows), "sealed data in the pull"
    with gzip.open(CACHE / "rows.json.gz", "wt") as f:
        json.dump(rows, f)


def load_rows() -> pd.DataFrame:
    with gzip.open(CACHE / "rows.json.gz", "rt") as f:
        raw = json.load(f)
    out = []
    for r in raw:
        c = classify(r.get("iucr"), r.get("primary_type"), r.get("location_description"))
        cat = c.category
        if cat == 3 and c.subseries != "completed":
            cat = None
        day = r["date"][:10]
        if cat and day < HISTORY_START.get(cat, FIRST_DAY):
            cat = None
        lat = float(r["latitude"]) if r.get("latitude") else np.nan
        lon = float(r["longitude"]) if r.get("longitude") else np.nan
        out.append((day, cat or 0, r.get("block") or "", lat, lon, int(r.get("community_area") or 0)))
    df = pd.DataFrame(out, columns=["date", "cat", "block", "lat", "lon", "ca"])
    assert df["date"].max() < SEALED_FROM, "sealed data in the cache"
    return df


# --- cell tables --------------------------------------------------------------------------------------------------
_file_cells = gates._cells


def cells_table(unit, vintage: str) -> pd.DataFrame:
    """Step 0.3's table for an H3 resolution; community areas are summed from res 9 cells (by the cell's center)."""
    if unit != "ca":
        return _file_cells(unit, vintage)
    df = _file_cells(9, vintage)
    values = [c for c in df.columns if c + "_fallback" in df.columns]
    for c in values:
        df[c + "_fallback"] = df[c + "_fallback"] * df[c]
    df["_parcel_km2"] = df["land_parcel_share"] * df["area_km2"]
    drop = {"cell", "lat", "lon", "mix_h_census", "gap_h", "gap_h_resolved", "land_parcel_share", "ca"}
    g = df.groupby("ca")[[c for c in df.columns if c not in drop]].sum()
    for c in values:
        g[c + "_fallback"] = (g[c + "_fallback"] / g[c].where(g[c] > 0)).fillna(0)
    g["land_parcel_share"] = g.pop("_parcel_km2") / g["area_km2"]
    g["gap_h"] = [abs(a - b) / max(a, b) if max(a, b) > 0 else 0.0 for a, b in zip(g["h_total"], g["h_assessor"], strict=True)]
    g["gap_h_resolved"] = (g["h_assessor"] > g["h_total"]) & ((g["h_assessor"] - g["h_total"]) <= 1.2 * g["h_assessor_new"])
    g = g.reset_index()
    g["ca"] = g["ca"].astype(int)
    g["cell"] = g["ca"].astype(str)
    return g


gates._cells = cells_table  # so X1/X2 also run on community areas


# --- incidents on units -------------------------------------------------------------------------------------------
class Assignment:
    """Each incident's weight over the units of one grid: raw point and block footprint (incidents x units)."""

    def __init__(self, pts: pd.DataFrame, ids: list[str]) -> None:
        self.units = sorted(set(ids))
        col = {u: i for i, u in enumerate(self.units)}
        foot = fp.build_footprints(pts["block"], ids)
        weights = {b: fp.block_weights(c) for b, c in foot.items()}
        rows, cols, vals = [], [], []
        for i, (b, own) in enumerate(zip(pts["block"], ids, strict=True)):
            for u, v in (weights[b] or {own: 1.0}).items():
                rows.append(i)
                cols.append(col[u])
                vals.append(v)
        shape = (len(pts), len(self.units))
        self.footprint = sparse.csr_matrix((vals, (rows, cols)), shape=shape)
        self.raw = sparse.csr_matrix((np.ones(len(pts)), (np.arange(len(pts)), [col[u] for u in ids])), shape=shape)
        self.col = col

    def counts(self, mask: np.ndarray, units: list[str], method: str = "footprint") -> np.ndarray:
        total = np.asarray(getattr(self, method)[np.nonzero(mask)[0]].sum(axis=0)).ravel()
        return np.array([total[self.col[u]] if u in self.col else 0.0 for u in units])

    def matrix(self, mask: np.ndarray, units: list[str], method: str = "footprint") -> sparse.csr_matrix:
        """Weights of the masked incidents, columns in the order of ``units`` (other units dropped)."""
        pick = sparse.csr_matrix((np.ones(len(units)), ([self.col.get(u, 0) for u in units], np.arange(len(units)))),
                                 shape=(len(self.units), len(units)))
        present = sparse.diags([1.0 if u in self.col else 0.0 for u in units])
        return getattr(self, method)[np.nonzero(mask)[0]] @ pick @ present


def assignments(pts: pd.DataFrame) -> dict:
    out = {}
    for unit in UNITS:
        ids = pts["ca"].astype(str).tolist() if unit == "ca" else fp.h3_cells(pts["lat"], pts["lon"], unit)
        out[unit] = Assignment(pts, ids)
        print("assigned", unit, flush=True)
    return out


def span(pts: pd.DataFrame, cat: int, start: str, end: str) -> np.ndarray:
    return ((pts["cat"] == cat) & (pts["date"] >= start) & (pts["date"] <= end)).values


# --- resolution checks: Q1, B1, B2 ---------------------------------------------------------------------------------
def boundary_checks(pts, asg, index: Path) -> dict:
    out: dict = {}
    lat, lon = pts["lat"].values, pts["lon"].values
    for unit in UNITS:
        if unit == "ca":
            exposed = {c: {str(i) for i in range(1, 78)} for c in CATS}
        else:
            exposed = cf.exposed_cells(index, unit)
        squares = {} if unit == "ca" else {o: fp.square_cells(lat, lon, unit, o) for o in fp.GRID_OFFSETS}
        sq_asg = {o: Assignment(pts, ids) for o, ids in squares.items()}
        sq_exposed = {} if unit == "ca" else square_exposed(index, unit)
        for cat in CATS:
            start = max(WINDOW[0], HISTORY_START.get(cat, WINDOW[0]))
            mask = span(pts, cat, start, WINDOW[1])
            ex = sorted(exposed[cat])
            raw, foot = asg[unit].counts(mask, ex, "raw"), asg[unit].counts(mask, ex)
            n_days = cf.days(start, WINDOW[1])
            res = {"window": [start, WINDOW[1]], "units": len(ex), "incidents": int(mask.sum()),
                   "Q1": {k: round(float(np.mean(foot * days / n_days >= cf.Q1_COUNT)), 4)
                          for k, days in (("36mo" if cat != 4 else "5mo", n_days), ("91d", 91), ("28d", 28))},
                   "bands": {}}
            for name, q in d.BAND_SETS.items():
                cuts = fp.band_cutpoints(raw, q)
                b_raw, b_foot = [fp.band_of(v, cuts) for v in raw], [fp.band_of(v, cuts) for v in foot]
                entry = {"B1": round(fp.agreement(b_raw, b_foot), 4)}
                if unit != "ca":
                    # PRD reading: H3 base cell against the four square grids, read at the hexagon's centroid
                    cen = np.array([h3.cell_to_latlng(c) for c in ex])
                    var = []
                    for o in fp.GRID_OFFSETS:
                        at = fp.square_cells(cen[:, 0], cen[:, 1], unit, o)
                        var.append(np.array([fp.band_of(v, cuts) for v in sq_asg[o].counts(mask, at)]))
                    entry["B2_prd"] = _b2(np.array(b_foot), var)
                    # second reading: unshifted squares against the three shifted ones (same tiling, same cell shape)
                    base_ids = sorted(sq_exposed[cat])
                    side = fp.square_side_m(unit)
                    xs = np.array([(i + 0.5) * side for i, _ in base_ids])
                    ys = np.array([(j + 0.5) * side for _, j in base_ids])
                    clat, clon = fp.unproject_m(xs, ys)
                    base_raw = sq_asg[(0.0, 0.0)].counts(mask, base_ids, "raw")
                    scuts = fp.band_cutpoints(base_raw, q)
                    base = np.array([fp.band_of(v, scuts) for v in sq_asg[(0.0, 0.0)].counts(mask, base_ids)])
                    var = []
                    for o in fp.GRID_OFFSETS[1:]:
                        at = fp.square_cells(clat, clon, unit, o)
                        var.append(np.array([fp.band_of(v, scuts) for v in sq_asg[o].counts(mask, at)]))
                    entry["B2_squares"] = _b2(base, var)
                res["bands"][name] = entry
            out.setdefault(str(cat), {})[str(unit)] = res
        print("boundaries", unit, flush=True)
    return out


def _b2(base: np.ndarray, variants: list[np.ndarray]) -> dict:
    same = np.array([base == v for v in variants])
    return {"strict": round(float(same.all(axis=0).mean()), 4), "worst": round(float(same.mean(axis=1).min()), 4),
            "mean": round(float(same.mean()), 4)}


def square_exposed(index: Path, res: int) -> dict[int, set]:
    import sqlite3
    con = sqlite3.connect(f"file:{index}?mode=ro", uri=True)
    rows = con.execute("select lat, lon, coalesce(json_extract(attrs,'$.land_use_class'),'') from parcels where lat is not null").fetchall()
    cells = fp.square_cells(np.array([r[0] for r in rows]), np.array([r[1] for r in rows]), res)
    have: dict[str, set] = {}
    for c, r in zip(cells, rows, strict=True):
        have.setdefault(r[2], set()).add(c)
    allc = set().union(*have.values())
    return {k: (allc if h is None else set().union(*[have.get(x, set()) for x in h])) for k, h in cf.HOSTS.items()}


# --- exposure gates: X1 with footprint cells, X1-X3 for community areas --------------------------------------------
def exposure_checks(pts, asg) -> dict:
    inc = pts[pts["cat"] > 0].copy()
    inc["cat"] = inc["cat"].astype(str)
    inc["cca"] = inc["ca"].astype(str)
    for r in (7, 8, 9):
        inc[f"c{r}"] = fp.h3_cells(inc["lat"], inc["lon"], r)
    out: dict = {"x1_footprint": {}, "ca": {}}
    for unit in (7, 8, 9, "ca"):
        df = cells_table(unit, gates.X1_VINTAGE)
        peer = gates._peer(cells_table(unit, "current"), 8 if unit == "ca" else unit).reindex(df.index)
        groups = df["ca"].values
        for cat in ("1", "2", "3", "5"):
            floors = gates.floors_for(df, cat)
            mask = span(pts, int(cat), *WINDOW)
            y_foot = asg[unit].counts(mask, df["cell"].tolist())
            y_raw = asg[unit].counts(mask, df["cell"].tolist(), "raw")
            for col, _ in gates.CANDS[cat]:
                raw, foot = gates.x1(df, peer, y_raw, col, floors[col], groups), gates.x1(df, peer, y_foot, col, floors[col], groups)
                out["x1_footprint"].setdefault(cat, {}).setdefault(str(unit), {})[col] = {"raw": raw, "footprint": foot}
                if unit == "ca":
                    x2 = gates.x2(inc, cat, "ca", col, floors)
                    x3 = gates.x3(df, y_raw, col, 0, int(mask.sum()))
                    out["ca"].setdefault(cat, {})[col] = {"x1": raw, "x2": x2, "x3": x3,
                                                          "passes": bool(raw.get("pass") and x2["pass"] and x3["pass"])}
        print("exposure", unit, flush=True)
    return out


# --- descriptive, persistence, anomaly -----------------------------------------------------------------------------
def cell_set(unit, cat: int, quantity: str) -> tuple[pd.DataFrame, np.ndarray, np.ndarray, dict]:
    """(table rows that get a reading, exposure per cell, peer group per cell, what was left out)."""
    df = cells_table(unit, gates.X1_VINTAGE)
    peer = gates._peer(cells_table(unit, "current"), 8 if unit == "ca" else unit).reindex(df.index).values
    if quantity == "count":
        keep = (df["land_comm"] + df["c_bldg_area"] > 0).values if cat == 2 else (df["land_parcel_share"] > 0).values
        return df[keep], np.ones(int(keep.sum())), d.pool_small_groups(peer[keep]), {}
    col, floor = ("h_census", FLOORS["residential"]) if quantity == "homes" else ("c_licenses", FLOORS["commercial"])
    den = df[col].values
    keep = den >= floor
    reasons = Counter(below_floor=int(((den > 0) & ~keep).sum()))
    for i in np.nonzero(keep)[0]:
        s = suppress(denominator=float(den[i]), floor=floor, fallback_share=float(df[col + "_fallback"].iloc[i]),
                     band_dasymetric=None, band_plain=None,
                     source_gap_value=float(df["gap_h"].iloc[i]) if col == "h_census" else None, gap_resolved=False)
        if s.suppressed:
            keep[i] = False
            reasons.update(s.reasons)
    return df[keep], den[keep], d.pool_small_groups(peer[keep]), dict(reasons)


def allocation_band_filter(asg, unit, cat, df, den, groups, mask):
    """The §4a 'band depends on the allocation' rule with the primary bands (dasymetric against plain area)."""
    if "h_census_plain" not in df:
        return np.ones(len(df), bool)
    y = asg[unit].counts(mask, df["cell"].tolist())
    plain = np.maximum(df["h_census_plain"].values, 1e-9)
    q = d.BAND_SETS[d.PRIMARY_BANDS]
    a, b = d.gamma_prior(y, 3 * den)
    a2, b2 = d.gamma_prior(y, 3 * plain)
    return d.peer_bands((a + y) / (b + 3 * den), groups, q) == d.peer_bands((a2 + y) / (b2 + 3 * plain), groups, q)


def priors(y, e, groups):
    alpha, beta = np.zeros(len(y)), np.zeros(len(y))
    for g in np.unique(groups):
        m = groups == g
        alpha[m], beta[m] = d.gamma_prior(y[m], e[m])
    return alpha, beta


def descriptive_checks(Y: np.ndarray, years_w: list, e: np.ndarray, groups: np.ndarray, rng) -> dict:
    """D1-D3 on a cells x 3-years table. ``years_w`` = the incident x cell weights of each year (for D2)."""
    totals = Y.sum(axis=0)
    adj = Y * (totals.mean() / totals)  # citywide year effect removed
    alpha, beta = priors(Y.sum(axis=1), 3 * e, groups)
    phi = d.period_dispersion(Y)
    out: dict = {"cells": len(e), "peer_groups": len(set(groups.tolist())), "phi": round(phi, 4),
                 "mean_count_per_cell_year": round(float(Y.mean()), 2)}
    for label, ph in (("D1", phi), ("D1_poisson_only", 0.0)):
        _, size, p = d.predictive(Y.sum(axis=1), 3 * e, e, alpha, beta, ph)
        lo, hi = d.interval(size, p, 0.80)
        inside = (adj >= lo[:, None] - 0.5) & (adj <= hi[:, None] + 0.5)  # counts are fractional under footprints
        out[label] = round(float(inside.mean()), 4)
    out["D1_pass"] = bool(0.75 <= out["D1"] <= 0.85)
    # Added after the first run, a diagnostic and not the verdict: D1 above checks a new-year range on the very years it
    # was fitted to, which over-covers by construction. Here each year is checked against a range from the other two.
    held = []
    for t in range(3):
        _, size, p = d.predictive(Y.sum(axis=1) - Y[:, t], 2 * e, e, alpha, beta, phi)
        lo, hi = d.interval(size, p, 0.80)
        other = [i for i in range(3) if i != t]
        y_t = Y[:, t] * (totals[other].mean() / totals[t])
        held.append((y_t >= lo - 0.5) & (y_t <= hi + 0.5))
    out["D1_leave_one_year_out_posthoc"] = round(float(np.mean(held)), 4)
    rates = (alpha + Y.sum(axis=1)) / (beta + 3 * e)
    resampled = {name: [] for name in d.BAND_SETS}
    for _ in range(RESAMPLES):
        y = np.zeros(len(e))
        for W in years_w:  # within each year, so the seasons stay balanced
            n = W.shape[0]
            y += W.T @ rng.multinomial(n, np.full(n, 1 / n))
        a, b = priors(y, 3 * e, groups)
        r = (a + y) / (b + 3 * e)
        for name, q in d.BAND_SETS.items():
            resampled[name].append(d.peer_bands(r, groups, q))
    out["D2"] = {name: round(d.band_stability(d.peer_bands(rates, groups, q), np.array(resampled[name])), 4)
                 for name, q in d.BAND_SETS.items()}
    out["D2_pass"] = bool(out["D2"][d.PRIMARY_BANDS] >= 0.90)
    R = Y / e[:, None]
    r = float(np.mean([d.spearman(R[:, i], R[:, j]) for i, j in ((0, 1), (0, 2), (1, 2))]))
    out["D3"] = {"mean_pairwise_spearman": round(r, 4), "stepped_up": round(d.spearman_brown(r), 4)}
    out["D3_pass"] = bool(out["D3"]["stepped_up"] >= 0.7)
    return out


def persistence_checks(yearly: dict[int, np.ndarray], e: np.ndarray, ca: np.ndarray, rng) -> dict:
    pairs = {f"{a}-{a + 1}": round(d.spearman(yearly[a] / e, yearly[a + 1] / e), 4) for a in range(2019, 2024)}
    known = [pairs["2022-2023"], pairs["2023-2024"]]
    base = (yearly[2022] + yearly[2023]) / e
    lo, hi = d.cluster_bootstrap_ci(base, yearly[2024] / e, ca, rng)
    return {"S1_pairs": pairs, "S1": d.median_verdict(known, 3, 0.6),
            "S2": "waits (needs 2025, sealed)",
            "S2_interim_2022_23_vs_2024": {"retention": round(d.top_retention(base, yearly[2024] / e), 4),
                                           "ci": [round(lo, 4), round(hi, 4)]}}


def anomaly_checks(quarter: dict[tuple[int, int], np.ndarray], e: np.ndarray, groups: np.ndarray, rng) -> dict:
    """A1 (placebo) and A2 (injected increases) on the four 2024 quarters."""
    flags = {"A1": [], "A1_leave_year_out": [], "real_2024": []}
    det = {0.5: [], 1.0: [], 2.0: []}
    eligible_n, phis = [], []
    n = len(e)
    for q in range(4):
        keys = [((2021 + (q + k) // 4), (q + k) % 4) for k in range(12)]  # the 12 quarters before 2024 Q(q+1)
        H = np.stack([quarter[k] for k in keys], axis=1)
        Y = H.sum(axis=1)
        alpha, beta = priors(Y, 12 * e, groups)
        phi = d.period_dispersion(H)
        phis.append(phi)
        past = np.stack([quarter[(yr, q)] for yr in (2021, 2022, 2023)], axis=1)  # same season, earlier years
        year_tot = np.stack([sum(quarter[(yr, k)] for k in range(4)) for yr in (2021, 2022, 2023)], axis=1)

        def flag(obs, y_hist, periods, a=alpha, b=beta, p_phi=phi):
            trend = obs.sum() / (y_hist.sum() / periods)  # the city's level in the window against the baseline's
            _, size, p = d.predictive(y_hist, periods * e, trend * e, a, b, p_phi)
            return d.benjamini_hochberg(d.upper_p_value(np.round(obs), size, p))

        flags["real_2024"].append(flag(quarter[(2024, q)], Y, 12).mean())
        mu = (alpha + Y) / (beta + 12 * e) * e * (quarter[(2024, q)].sum() / (Y.sum() / 12))
        eligible = np.nonzero(mu >= 10)[0]
        eligible_n.append(len(eligible))
        for _ in range(PLACEBO_REPS):
            drawn = rng.integers(0, 3, n)
            obs = past[np.arange(n), drawn]
            flags["A1"].append(flag(obs, Y, 12).mean())
            flags["A1_leave_year_out"].append(flag(obs, Y - year_tot[np.arange(n), drawn], 8).mean())
            if len(eligible):
                pick = rng.choice(eligible, max(1, round(0.1 * len(eligible))), replace=False)
                for delta in det:
                    injected = obs.copy()
                    injected[pick] = obs[pick] + rng.poisson(delta * mu[pick])
                    det[delta].append(flag(injected, Y, 12)[pick].mean())
    out = {"phi_quarterly": round(float(np.mean(phis)), 4), "cells_expected_ge_10": eligible_n,
           "A1": round(float(np.mean(flags["A1"])), 4), "A1_leave_year_out": round(float(np.mean(flags["A1_leave_year_out"])), 4),
           "flag_rate_real_2024": round(float(np.mean(flags["real_2024"])), 4),
           "A2": {f"+{int(k * 100)}%": round(float(np.mean(v)), 4) if v else None for k, v in det.items()}}
    out["A1_pass"] = bool(out["A1"] <= 0.05)
    a50, a100 = out["A2"]["+50%"], out["A2"]["+100%"]
    out["A2_pass"] = None if a50 is None else bool(a50 >= 0.5 and a100 >= 0.8)
    return out


def readings(pts, asg) -> dict:
    rng = np.random.default_rng(SEED)
    out: dict = {}
    for cat, quantities in ((1, ("homes",)), (2, ("count", "licenses")), (3, ("count",)), (5, ("count",))):
        for quantity in quantities:
            for unit in DESC_UNITS:
                df, e, groups, left_out = cell_set(unit, cat, quantity)
                if quantity == "homes":
                    stable = allocation_band_filter(asg, unit, cat, df, e, groups, span(pts, cat, *WINDOW))
                    left_out["band_depends_on_allocation"] = int((~stable).sum())
                    df, e = df[stable], e[stable]
                    groups = d.pool_small_groups(groups[stable])
                units = df["cell"].tolist()
                yearly = {y: asg[unit].counts(span(pts, cat, f"{y}-01-01", f"{y}-12-31"), units) for y in range(2019, 2025)}
                quarter = {(y, q): asg[unit].counts(span(pts, cat, f"{y}-{a}", f"{y}-{b}"), units)
                           for y in range(2021, 2025) for q, (a, b) in enumerate(QUARTERS)}
                Y = np.stack([yearly[y] for y in YEARS], axis=1)
                years_w = [asg[unit].matrix(span(pts, cat, f"{y}-01-01", f"{y}-12-31"), units) for y in YEARS]
                entry = {"cells_left_out": left_out,
                         "incident_share_in_cells": round(float(Y.sum() / span(pts, cat, *WINDOW).sum()), 4),
                         "typical": descriptive_checks(Y, years_w, e, groups, rng),
                         "persistence": persistence_checks(yearly, e, df["ca"].values, rng),
                         "anomaly": anomaly_checks(quarter, e, groups, rng)}
                raw = np.stack([asg[unit].counts(span(pts, cat, f"{y}-01-01", f"{y}-12-31"), units, "raw") for y in YEARS], axis=1)
                raw_w = [asg[unit].matrix(span(pts, cat, f"{y}-01-01", f"{y}-12-31"), units, "raw") for y in YEARS]
                x = descriptive_checks(raw, raw_w, e, groups, np.random.default_rng(SEED))
                entry["typical_raw_points"] = {k: x[k] for k in ("D1", "D2", "D3")}
                out.setdefault(str(cat), {}).setdefault(quantity, {})[str(unit)] = entry
                t, p, a = entry["typical"], entry["persistence"], entry["anomaly"]
                print(cat, quantity, unit, "n", t["cells"], "D1", t["D1"], "D2", t["D2"][d.PRIMARY_BANDS], "D3", t["D3"]["stepped_up"],
                      "S1", p["S1"], "A1", a["A1"], "A2", a["A2"], flush=True)
    return out


def cmd_run(index: Path) -> None:
    rows = load_rows()
    pts = rows.dropna(subset=["lat", "lon"]).reset_index(drop=True)
    results: dict = {"data": {"from": FIRST_DAY, "to": "2024-12-31", "rows": len(rows), "with_points": len(pts),
                              "no_community_area": int((pts["ca"] == 0).sum()), "blocks": int(pts["block"].nunique())},
                     "primary_bands": d.PRIMARY_BANDS, "source_gap_max": SOURCE_GAP_MAX}
    asg = assignments(pts)
    results["boundaries"] = boundary_checks(pts, asg, index)
    results["exposure"] = exposure_checks(pts, asg)
    results["readings"] = readings(pts, asg)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(results, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    print("wrote", OUT / "results.json")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["fetch", "run"])
    ap.add_argument("--index", type=Path)
    a = ap.parse_args()
    cmd_fetch() if a.cmd == "fetch" else cmd_run(a.index)


if __name__ == "__main__":
    main()
