"""Crime patterns step 0.6 (PRD C5.10, decision Item 185): forecast harness, sealed test, K, S2, A1.

    PYTHONPATH=. python -m eval.crime_forecast validate    # data through 2024 only: chooses, writes frozen.json
    PYTHONPATH=. python -m eval.crime_forecast rehearse    # the sealed code path on 2024 (no 2025 row)
    git commit ...                                          # the freeze
    PYTHONPATH=. python -m eval.crime_forecast fetch-sealed
    PYTHONPATH=. python -m eval.crime_forecast sealed       # once; refuses to run a second time

Needs step 0.3's cell tables, step 0.5's row cache and ``eval/crime_exposure/requirements.txt`` plus scikit-learn.
Rows and predictions stay in the local cache; only aggregates are committed.

Fixed before any sealed row is read (Item 185):

* Unit: the 77 community areas, incidents spread by the §4b block footprints built from 2019-2024 points only.
* Cases: vehicle theft at 28 days; categories 1, 3, 5 at 91 days. Nothing else passed Q1; census tracts were not
  tested; the 7-day horizon is not scored.
* Origins: weekly from the 1st of January (28 d), monthly on the 1st (91 d). Data cutoff = origin - 8 days.
* Sealed windows end by 2026-10-28: the pull is made 2026-12-12 and a window counts only if it ended 45 days before.
* Models: B0-B4, C1 (NB regression), C2 (Hawkes), C3 (boosting). Every challenger's citywide total is B4's: the
  first 2024 run showed their own totals extrapolating 2022-23's trend and season (``validation_first_design.json``).
  Hyperparameters and the one candidate per case
  are chosen on 2024 and written to ``frozen.json``; only the candidate is judged, the rest are reported.
* O1: skill over the best baseline (lowest sealed deviance) >= 5% with the bootstrap lower bound > 0; hit rate at
  10% of area (homes for category 1) >= the best baseline hit rate + 3 points; calibration slope 0.8-1.2.
* O2: with the newest 30 days degraded (10% of reports missing, 5% re-labelled out and 5% of the neighbouring
  category in, last 2 days absent), skill over the best baseline still has a lower bound > 0.
* O4: at most 15% of areas change band (below <= 0.8 x own usual, above >= 1.25 x) between weekly origins.
* K1/K2 on step 0.5's flag, 2024 Q1 - 2026 Q2, origin = quarter end + 8 days. Fewer than 30 flagged area-quarters:
  not testable.
* S2 at Item 184's typical units; A1 on the seven quarters 2025 Q1 - 2026 Q3.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import subprocess
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from backend.crime_patterns import descriptive as d
from backend.crime_patterns import footprints as fp
from backend.crime_patterns import forecast as f
from backend.crime_patterns.categories import classify
from eval import crime_descriptive as cd
from eval import crime_footprints as cf
from eval.crime_exposure import geo

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path(os.environ.get("CRIME_FORECAST_CACHE", "~/urbanlayer-local-data/crime-forecast")).expanduser()
OUT = Path("eval/results/2026-12-12-crime-forecast")
DAY0 = date(2019, 1, 1)
SEALED_ROWS_UNTIL = "2026-10-31"  # nothing later is requested
PULL_DATE = date(2026, 12, 12)
MATURE_DAYS = 45
CASES = ((3, 28), (1, 91), (3, 91), (5, 91))
NEIGHBOUR_CATEGORY = {1: 2, 3: 4, 5: None}
BANDWIDTHS = (0.0, 1.0, 2.0, 4.0)
WEIGHTS = (0.25, 0.5, 0.75)
BOOSTING = [{"max_depth": depth, "learning_rate": rate, "max_iter": it}
            for depth in (2, 3) for rate, it in ((0.03, 200), (0.1, 100))]
BLOCK = {28: 4, 91: 3}  # origins per time block (4 weekly origins; 3 monthly ones, about 13 weeks)
TYPICAL_UNIT = {1: 7, 2: 7, 3: 8, 5: 7}  # Item 184
MIN_FLAGGED = 30
SEED = 185
N_CA = 77


def idx(day: str | date) -> int:
    return ((date.fromisoformat(day) if isinstance(day, str) else day) - DAY0).days


def day(i: int) -> date:
    return DAY0 + timedelta(days=int(i))


def weekly_origins(start: str, last_end: str, horizon: int) -> list[int]:
    return list(range(idx(start), idx(last_end) - horizon + 1, 7))


def monthly_origins(start: str, last_end: str, horizon: int) -> list[int]:
    out, y, m = [], int(start[:4]), int(start[5:7])
    while (t := idx(date(y, m, 1))) + horizon <= idx(last_end):
        out.append(t)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def scored_origins(start: str, last_end: str, horizon: int) -> list[int]:
    return (weekly_origins if horizon == 28 else monthly_origins)(start, last_end, horizon)


# --- data ---------------------------------------------------------------------------------------------------------
def cmd_fetch_sealed() -> None:
    import httpx
    require_frozen()
    CACHE.mkdir(parents=True, exist_ok=True)
    headers = {"X-App-Token": os.environ["SOCRATA_APP_TOKEN"]} if os.environ.get("SOCRATA_APP_TOKEN") else {}
    where = (f"date >= '{cd.SEALED_FROM}' and date <= '{SEALED_ROWS_UNTIL}T23:59:59' and "
             "(primary_type in ('BURGLARY','MOTOR VEHICLE THEFT','ROBBERY') or iucr in ('0710','0760'))")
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
    with gzip.open(CACHE / "sealed_rows.json.gz", "wt") as out:
        json.dump(rows, out)


def read_rows(path: Path) -> list[tuple]:
    with gzip.open(path, "rt") as handle:
        raw = json.load(handle)
    out = []
    for r in raw:
        c = classify(r.get("iucr"), r.get("primary_type"), r.get("location_description"))
        cat = c.category
        if cat is None or (cat == 3 and c.subseries != "completed"):
            continue
        lat = float(r["latitude"]) if r.get("latitude") else np.nan
        lon = float(r["longitude"]) if r.get("longitude") else np.nan
        out.append((r["date"][:10], cat, r.get("block") or "", lat, lon, int(r.get("community_area") or 0)))
    return out


class Data:
    """Daily counts per category and community area, plus the fixed geography."""

    def __init__(self, sealed: bool) -> None:
        rows = read_rows(cd.CACHE / "rows.json.gz")
        assert max(r[0] for r in rows) < cd.SEALED_FROM
        every = cd.load_rows().dropna(subset=["lat", "lon"])  # all five families' published points, 2019-2024
        every = every[every["ca"] > 0]
        foot = fp.build_footprints(every["block"], every["ca"])
        weights = {b: fp.block_weights(c) for b, c in foot.items()}
        if sealed:
            extra = read_rows(CACHE / "sealed_rows.json.gz")
            assert min(r[0] for r in extra) >= cd.SEALED_FROM and max(r[0] for r in extra) <= SEALED_ROWS_UNTIL
            rows += extra
        self.end = max(idx(r[0]) for r in rows)
        n_days = self.end + 1
        rng = np.random.default_rng(SEED)
        self.x = {c: np.zeros((n_days, N_CA)) for c in (1, 2, 3, 4, 5)}
        self.kept = {c: np.zeros((n_days, N_CA)) for c in (1, 3, 5)}  # the degraded copy for O2
        for when, cat, block, _, _, ca in rows:
            w = weights.get(block) or ({ca: 1.0} if ca else {})
            i = idx(when)
            u = rng.random(2)
            for area, share in w.items():
                if not 1 <= area <= N_CA:
                    continue
                self.x[cat][i, area - 1] += share
                if cat in self.kept and u[0] >= 0.10 and u[1] >= 0.05:
                    self.kept[cat][i, area - 1] += share
                for target, source in NEIGHBOUR_CATEGORY.items():
                    if source == cat and u[0] >= 0.10 and u[1] < 0.05:  # 5% of the neighbouring category arrives
                        self.kept[target][i, area - 1] += share
        self.cum = {c: f.cumulate(x) for c, x in self.x.items()}
        self.month = np.array([day(i).month for i in range(n_days + 130)])

        areas, _ = geo.load_city()
        geoms = [areas[i] for i in range(1, N_CA + 1)]
        centre = np.array([(g.centroid.y, g.centroid.x) for g in geoms])
        px, py = fp.project_m(centre[:, 0], centre[:, 1])
        self.dist = np.hypot(px[:, None] - px[None, :], py[:, None] - py[None, :]) / 1000
        touching = np.array([[a is not b and a.buffer(1e-4).intersects(b) for b in geoms] for a in geoms])
        self.neighbours = f.row_normalised(touching)

        table = cd.cells_table("ca", cd.gates.X1_VINTAGE).sort_values("ca")
        assert list(table["ca"]) == list(range(1, N_CA + 1))
        current = cd.cells_table("ca", "current")
        self.groups = d.pool_small_groups(cd.gates._peer(current, 8).reindex(table.index).values)
        homes, area = table["h_census"].values.astype(float), table["area_km2"].values.astype(float)
        land = np.column_stack([table["land_comm"] / (table["land_res"] + table["land_comm"]).clip(lower=1), np.log(homes + 1), np.log(area)])
        self.land = np.nan_to_num(land)
        # exposure for shrinkage and ranking: homes for residential burglary, none validated otherwise (Item 183)
        self.exposure = {1: homes, 3: np.ones(N_CA), 5: np.ones(N_CA)}
        self.weight = {1: homes, 3: area, 5: area}

    def degraded(self, cat: int, t: int) -> np.ndarray:
        """Cumulated counts as a live system would have seen them at origin ``t``."""
        c = t - f.LAG_DAYS
        x = self.x[cat][: c + 1].copy()
        x[c - 29:] = self.kept[cat][c - 29 : c + 1]
        x[c - 1:] = 0
        return f.cumulate(np.vstack([x, np.zeros((t - c, N_CA))]))


# --- models at one origin -----------------------------------------------------------------------------------------
class Models:
    def __init__(self, data: Data, cat: int, horizon: int) -> None:
        self.data, self.cat, self.horizon = data, cat, horizon
        self._rows: dict[tuple[int, str], tuple[np.ndarray, np.ndarray]] = {}

    def _month(self, t: int) -> int:
        return int(self.data.month[t + self.horizon // 2])

    def design(self, cum: np.ndarray, t: int, bands: str) -> np.ndarray:
        data = self.data
        return f.features(cum, t, self.horizon, data.exposure[self.cat], data.groups, data.neighbours, self._month(t), bands)

    def training(self, t: int, bands: str, cum: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
        """Every weekly origin from 2022-01-02 whose window had ended by this origin's cutoff."""
        data, cut = self.data, t - f.LAG_DAYS
        xs, ys = [], []
        for s in range(idx("2022-01-02"), cut - self.horizon + 1, 7):
            if cum is not None and s + self.horizon > cut - 30:  # its target or inputs reach the degraded days
                x, y = self.design(cum, s, bands), f.window_counts(cum, s, self.horizon)
            else:
                if (s, bands) not in self._rows:
                    self._rows[(s, bands)] = (self.design(data.cum[self.cat], s, bands),
                                              f.window_counts(data.cum[self.cat], s, self.horizon))
                x, y = self._rows[(s, bands)]
            xs.append(x)
            ys.append(y)
        return np.vstack(xs), np.concatenate(ys)

    def baselines(self, cum, t: int, pick: dict) -> dict[str, np.ndarray]:
        share = self.data.weight[self.cat] / self.data.weight[self.cat].sum()
        return f.baselines(cum, t, self.horizon, share, f.gaussian_kernel(self.data.dist, pick["bandwidth2"]),
                           f.gaussian_kernel(self.data.dist, pick["bandwidth3"]), pick["weight4"])

    def c1(self, cum, t: int, bands: str, degraded: bool = False) -> np.ndarray:
        x, y = self.training(t, bands, cum if degraded else None)
        beta, _ = f.nb_fit(x, y)
        return f.nb_predict(self.design(cum, t, bands), beta)

    def c2(self, cum, t: int) -> np.ndarray:
        data, cut = self.data, t - f.LAG_DAYS
        first = max(0, cut - f.LT_DAYS + 1)
        y = np.diff(cum[first : cut + 2], axis=0)
        months = data.month[first : cut + 1]
        level = np.array([y[months == m].sum(axis=1).mean() for m in range(1, 13)])
        factor = level / level.mean()
        season = factor[months - 1]
        fit = max((f.hawkes_fit(y, season, data.neighbours, b) for b in f.HAWKES_BETAS), key=lambda r: r["loglik"])
        ahead = factor[data.month[cut + 1 : t + self.horizon + 1] - 1]
        return f.hawkes_forecast(fit, ahead, data.neighbours, self.horizon)

    def c3(self, cum, t: int, params: dict, degraded: bool = False) -> np.ndarray:
        x, y = self.training(t, "three", cum if degraded else None)
        land = np.tile(self.data.land, (len(y) // N_CA, 1))
        model = HistGradientBoostingRegressor(loss="poisson", min_samples_leaf=50, random_state=SEED, **params)
        model.fit(np.hstack([x[:, 1:], land]), y)
        ahead = self.design(cum, t, "three")
        return np.maximum(model.predict(np.hstack([ahead[:, 1:], self.data.land])), f.MU_FLOOR)

    def anchored(self, mu: np.ndarray, cum, t: int, pick: dict) -> np.ndarray:
        """The challenger's split across areas, with the citywide total of the simple blend (B4)."""
        total = self.baselines(cum, t, pick)["B4"].sum()
        return np.maximum(mu * total / mu.sum(), f.MU_FLOOR)

    def candidate(self, name: str, cum, t: int, pick: dict, degraded: bool = False) -> np.ndarray:
        if name == "C1":
            mu = self.c1(cum, t, pick["bands"], degraded)
        else:
            mu = self.c2(cum, t) if name == "C2" else self.c3(cum, t, pick["boosting"], degraded)
        return self.anchored(mu, cum, t, pick)

    def usual(self, t: int) -> np.ndarray:
        """The area's own usual count for this window: its 36-month level times the city's month factor."""
        data, cut = self.data, t - f.LAG_DAYS
        first = max(0, cut - f.LT_DAYS + 1)
        city = np.diff(self.data.cum[self.cat][first : cut + 2].sum(axis=1))
        months = data.month[first : cut + 1]
        factor = city[months == self._month(t)].mean() / city.mean()
        return f.long_term(data.cum[self.cat], t, self.horizon) * factor


def actuals(data: Data, cat: int, horizon: int, origins: list[int]) -> np.ndarray:
    assert max(origins) + horizon <= data.end
    return np.stack([f.window_counts(data.cum[cat], t, horizon) for t in origins])


def total_dev(y: np.ndarray, mu: np.ndarray) -> float:
    return float(f.poisson_deviance(y, mu).sum())


# --- validation: choose, then freeze ------------------------------------------------------------------------------
def choose(data: Data, cat: int, horizon: int) -> tuple[dict, dict]:
    m = Models(data, cat, horizon)
    origins = scored_origins("2024-01-01", "2024-12-31", horizon)
    y = actuals(data, cat, horizon, origins)
    share = data.weight[cat] / data.weight[cat].sum()

    def base_stack(b2: float, b3: float, w: float) -> dict[str, np.ndarray]:
        k2, k3 = f.gaussian_kernel(data.dist, b2), f.gaussian_kernel(data.dist, b3)
        rows = [f.baselines(data.cum[cat], t, horizon, share, k2, k3, w) for t in origins]
        return {k: np.stack([r[k] for r in rows]) for k in rows[0]}

    pick: dict = {}
    pick["bandwidth2"] = min(BANDWIDTHS, key=lambda b: total_dev(y, base_stack(b, 0, 0.5)["B2"]))
    pick["bandwidth3"] = min(BANDWIDTHS, key=lambda b: total_dev(y, base_stack(0, b, 0.5)["B3"]))
    pick["weight4"] = min(WEIGHTS, key=lambda w: total_dev(y, base_stack(pick["bandwidth2"], 0, w)["B4"]))
    stacks = base_stack(pick["bandwidth2"], pick["bandwidth3"], pick["weight4"])
    def run(name: str, **extra) -> np.ndarray:
        return np.stack([m.candidate(name, data.cum[cat], t, {**pick, **extra}) for t in origins])

    c1 = {b: run("C1", bands=b) for b in f.RECENT_BANDS}
    pick["bands"] = min(c1, key=lambda b: total_dev(y, c1[b]))
    stacks["C1"] = c1[pick["bands"]]
    stacks["C2"] = run("C2")
    c3 = [run("C3", boosting=p) for p in BOOSTING]
    best = min(range(len(BOOSTING)), key=lambda i: total_dev(y, c3[i]))
    pick["boosting"], stacks["C3"] = BOOSTING[best], c3[best]
    dev = {k: total_dev(y, v) for k, v in stacks.items()}
    pick["candidate"] = f.chosen_challenger(dev)
    mu = stacks[pick["candidate"]]
    pick["alpha"] = f.moment_alpha(y, mu)
    base = f.best_baseline(dev)
    report = {"origins": len(origins), "incidents": round(float(y.sum()), 1),
              "deviance": {k: round(v, 1) for k, v in dev.items()}, "best_baseline": base,
              "candidate_skill": round(1 - dev[pick["candidate"]] / dev[base], 4)}
    return pick, report


# --- scoring one case ---------------------------------------------------------------------------------------------
def score(data: Data, cat: int, horizon: int, pick: dict, start: str, last_end: str) -> tuple[dict, dict]:
    m = Models(data, cat, horizon)
    cum = data.cum[cat]
    origins = scored_origins(start, last_end, horizon)
    y = actuals(data, cat, horizon, origins)
    weight = data.weight[cat]

    def stack(rows: list[dict]) -> dict[str, np.ndarray]:
        return {k: np.stack([r[k] for r in rows]) for k in rows[0]}

    def at(t: int, source: np.ndarray, degraded: bool) -> dict[str, np.ndarray]:
        out = m.baselines(source, t, pick)
        names = ("C1", "C2", "C3") if not degraded else (pick["candidate"],)
        for name in names:
            out[name] = m.candidate(name, source, t, pick, degraded)
        return out

    clean = stack([at(t, cum, False) for t in origins])
    noisy = stack([at(t, data.degraded(cat, t), True) for t in origins])
    cand = pick["candidate"]
    rng = np.random.default_rng(SEED)

    def versus(pred: dict[str, np.ndarray], name: str) -> dict:
        dev = {k: f.poisson_deviance(y, v) for k, v in pred.items()}
        total = {k: float(v.sum()) for k, v in dev.items()}
        base = f.best_baseline(total)
        lo, hi = f.block_bootstrap_skill(dev[name], dev[base], BLOCK[horizon], rng)
        return {"skill": round(1 - total[name] / total[base], 4), "ci": [round(lo, 4), round(hi, 4)], "baseline": base,
                **f.diebold_mariano(dev[base].sum(axis=1), dev[name].sum(axis=1), BLOCK[horizon] - 1),
                "deviance": {k: round(v, 1) for k, v in total.items()}}

    main, shaken = versus(clean, cand), versus(noisy, cand)
    hits = {}
    for share in (0.05, 0.10, 0.20):
        hits[str(share)] = {k: round(sum(f.hits_at_area(y[i], v[i], weight, share) for i in range(len(y))) / float(y.sum()), 4)
                            for k, v in clean.items()}
    best_hit = max(hits["0.1"][k] for k in ("B0", "B1", "B2", "B3", "B4"))
    slope = f.calibration_slope(y, clean[cand])
    weekly = weekly_origins(start, last_end, horizon)
    mus = np.stack([m.candidate(cand, cum, t, pick) for t in weekly])
    usual = np.stack([m.usual(t) for t in weekly])
    bands = f.outlook_bands(mus, usual)
    change = f.band_change_share(bands)
    cover = {}
    for level in (0.8, 0.9):
        size = np.full_like(clean[cand], 1 / max(pick["alpha"], 1e-6))
        lo, hi = d.interval(size, size / (size + clean[cand]), level)
        cover[str(level)] = round(float(np.mean((np.round(y) >= lo) & (np.round(y) <= hi))), 4)
    gates = {
        "O1": bool(main["skill"] >= 0.05 and main["ci"][0] > 0 and hits["0.1"][cand] >= best_hit + 0.03 - 1e-9
                   and 0.8 <= slope <= 1.2),
        "O1_parts": {"skill": bool(main["skill"] >= 0.05 and main["ci"][0] > 0),
                     "hit_rate": bool(hits["0.1"][cand] >= best_hit + 0.03 - 1e-9), "slope": bool(0.8 <= slope <= 1.2)},
        "O2": bool(shaken["ci"][0] > 0),
        "O4": bool(change <= 0.15),
    }
    report = {"origins": len(origins), "first": str(day(origins[0])), "last": str(day(origins[-1])),
              "nominal_non_overlapping": int((idx(last_end) - idx(start) + 1) // horizon), "spatial_blocks": N_CA,
              "incidents": round(float(y.sum()), 1), "candidate": cand, "clean": main, "perturbed": shaken,
              "hit_rate": hits, "best_baseline_hit_10": best_hit, "calibration_slope": round(slope, 3),
              "observed_over_expected": round(float(y.sum() / clean[cand].sum()), 3),
              "decile_calibration": f.decile_calibration(y, clean[cand], weight), "interval_coverage": cover,
              "band_change_share": round(change, 4), "bands_share": [round(float(np.mean(bands == b)), 3) for b in range(3)],
              "cells_expected_ge_3": round(float(np.mean(clean[cand] >= 3)), 3), "gates": gates}
    keep = {"origins": np.array(origins), "y": y, "mu": clean[cand], "best": clean[main["baseline"]]}
    return report, keep


# --- K1/K2 --------------------------------------------------------------------------------------------------------
def quarter_bounds(i: int) -> tuple[date, date]:
    """Quarter ``i`` counted from 2019 Q1."""
    y, q = 2019 + i // 4, i % 4
    first = date(y, 3 * q + 1, 1)
    return first, date(y + (q == 3), (3 * q + 3) % 12 + 1, 1) - timedelta(days=1)


def quarter_counts(data: Data, cat: int, i: int) -> np.ndarray:
    a, b = quarter_bounds(i)
    return f.between(data.cum[cat], idx(a), idx(b))


def q_index(year: int, quarter: int) -> int:
    return 4 * (year - 2019) + quarter - 1


def elevated_checks(data: Data, cat: int, horizon: int, pick: dict, first_q: int, last_q: int) -> dict:
    m = Models(data, cat, horizon)
    cells = []  # (quarter, area, y, model, reversion, continuation)
    for q in range(first_q, last_q + 1):
        history = np.stack([quarter_counts(data, cat, i) for i in range(q - 12, q)], axis=1)
        seen = quarter_counts(data, cat, q)
        flagged = np.nonzero(f.quarter_flags(history, seen, data.exposure[cat], data.groups))[0]
        if not len(flagged):
            continue
        a, b = quarter_bounds(q)
        t = idx(b) + f.LAG_DAYS
        if t + horizon > data.end:
            continue
        mu = m.candidate(pick["candidate"], data.cum[cat], t, pick)
        y = f.window_counts(data.cum[cat], t, horizon)
        back, on = m.usual(t), seen * horizon / ((b - a).days + 1)
        cells += [(q, c, y[c], mu[c], max(back[c], f.MU_FLOOR), max(on[c], f.MU_FLOOR)) for c in flagged]
    out: dict = {"flagged_area_quarters": len(cells), "quarters": [str(quarter_bounds(first_q)[0]), str(quarter_bounds(last_q)[1])]}
    if len(cells) < MIN_FLAGGED:
        out["verdict"] = "not testable"
        return out
    qs = sorted({c[0] for c in cells})
    grid = {k: np.zeros((len(qs), N_CA)) for k in ("model", "reversion", "continuation")}
    for q, c, y, mu, back, on in cells:
        for k, pred in (("model", mu), ("reversion", back), ("continuation", on)):
            grid[k][qs.index(q), c] = f.poisson_deviance(y, pred)
    rng = np.random.default_rng(SEED)
    for k in ("reversion", "continuation"):
        lo, hi = f.block_bootstrap_skill(grid["model"], grid[k], 1, rng)
        out[f"skill_vs_{k}"] = {"skill": round(float(1 - grid["model"].sum() / grid[k].sum()), 4), "ci": [round(lo, 4), round(hi, 4)]}
    ratio = sum(c[2] for c in cells) / sum(c[3] for c in cells)
    out["observed_over_expected"] = round(float(ratio), 3)
    out["K1"] = bool(out["skill_vs_reversion"]["ci"][0] > 0 and out["skill_vs_continuation"]["ci"][0] > 0)
    out["K2"] = bool(0.8 <= ratio <= 1.25)
    out["verdict"] = "pass" if out["K1"] and out["K2"] else "fail"
    return out


# --- S1/S2 and A1 at step 0.5's units -----------------------------------------------------------------------------
def description_checks(rows, later: tuple[int, int], a1_quarters: list[tuple[int, int]]) -> dict:
    """``rows``: step 0.5's frame. S2 = top fifth of 2022-23 still top fifth in ``later``; A1 on ``a1_quarters``."""
    pts = rows.dropna(subset=["lat", "lon"]).reset_index(drop=True)
    last_year = max(max(later), max(y for y, _ in a1_quarters))
    asg = {u: cd.Assignment(pts, pts["ca"].astype(str).tolist() if u == "ca" else fp.h3_cells(pts["lat"], pts["lon"], u))
           for u in (7, 8, "ca")}
    out: dict = {}
    for cat, typical in TYPICAL_UNIT.items():
        for unit in (typical, "ca"):
            quantity = "homes" if cat == 1 else "count"
            df, e, groups, _ = cd.cell_set(unit, cat, quantity)
            if quantity == "homes":
                # the allocation rule as step 0.5 applied it, on the validation window
                stable = cd.allocation_band_filter(asg[unit], unit, cat, df, e, groups, cd.span(pts, cat, *cd.WINDOW))
                df, e, groups = df[stable], e[stable], d.pool_small_groups(groups[stable])
            units = df["cell"].tolist()
            yearly = {y: asg[unit].counts(cd.span(pts, cat, f"{y}-01-01", f"{y}-12-31"), units) for y in range(2019, last_year + 1)}
            quarter = {(y, q): asg[unit].counts(cd.span(pts, cat, f"{y}-{a}", f"{y}-{b}"), units)
                       for y in range(2021, last_year + 1) for q, (a, b) in enumerate(cd.QUARTERS)}
            pairs = {f"{a}-{a + 1}": round(d.spearman(yearly[a] / e, yearly[a + 1] / e), 4) for a in range(2019, last_year)}
            early = (yearly[2022] + yearly[2023]) / e
            recent = sum(yearly[y] for y in later) / e
            rng = np.random.default_rng(SEED)
            lo, hi = d.cluster_bootstrap_ci(early, recent, df["ca"].values, rng)
            keep = d.top_retention(early, recent)
            gated = [pairs[k] for k in ("2022-2023", "2023-2024", "2024-2025") if k in pairs]
            entry = {"cells": len(e), "S1_pairs": pairs, "S1_median": round(float(np.median(gated)), 4),
                     "S1": d.median_verdict(gated, 3, 0.6),
                     "S2": {"retention": round(keep, 4), "ci": [round(lo, 4), round(hi, 4)], "pass": bool(keep >= 0.5 and lo >= 0.4)}}
            rates = []
            for y, q in a1_quarters:
                keys = [(y - 3 + (q + k) // 4, (q + k) % 4) for k in range(12)]
                history = np.stack([quarter[k] for k in keys], axis=1)
                past = np.stack([quarter[(yr, q)] for yr in (y - 3, y - 2, y - 1)], axis=1)
                draws = [f.quarter_flags(history, past[np.arange(len(e)), rng.integers(0, 3, len(e))], e, groups).mean()
                         for _ in range(cd.PLACEBO_REPS)]
                rates.append(float(np.mean(draws)))
            entry["A1"] = {"rate": round(float(np.mean(rates)), 4), "by_quarter": [round(r, 4) for r in rates],
                           "pass": bool(np.mean(rates) <= 0.05)}
            out.setdefault(str(cat), {})[str(unit)] = entry
            print("description", cat, unit, entry["S2"], entry["A1"]["rate"], flush=True)
    return out


def description_rows(sealed: bool):
    import pandas as pd
    rows = cd.load_rows()
    if sealed:
        extra = pd.DataFrame([(a, b, c, lat, lon, ca) for a, b, c, lat, lon, ca in read_rows(CACHE / "sealed_rows.json.gz")],
                             columns=rows.columns)
        rows = pd.concat([rows, extra], ignore_index=True)
    return rows


# --- commands -----------------------------------------------------------------------------------------------------
def write(name: str, obj) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(obj, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)) + "\n")
    print("wrote", OUT / name)


def require_frozen() -> None:
    """The definitions and the choices must be committed before any sealed row is requested or scored."""
    paths = ["eval/crime_forecast.py", "backend/crime_patterns/forecast.py", str(OUT / "frozen.json")]
    state = subprocess.run(["git", "status", "--porcelain", "--", *paths], cwd=ROOT, capture_output=True, text=True, check=True)
    tracked = subprocess.run(["git", "ls-files", "--", *paths], cwd=ROOT, capture_output=True, text=True, check=True)
    if state.stdout.strip() or len(tracked.stdout.split()) != len(paths):
        raise SystemExit("commit the harness and frozen.json before touching the sealed data")


def cmd_validate() -> None:
    data = Data(sealed=False)
    frozen, report = {}, {}
    for cat, horizon in CASES:
        pick, rep = choose(data, cat, horizon)
        key = f"cat{cat}_{horizon}d"
        frozen[key], report[key] = pick, rep
        print(key, pick, rep, flush=True)
    write("frozen.json", frozen)
    write("validation.json", report)


def evaluate(data: Data, frozen: dict, start: str, last_end: str, k_range: tuple[int, int]) -> tuple[dict, dict]:
    report, keep = {}, {}
    for cat, horizon in CASES:
        key = f"cat{cat}_{horizon}d"
        report[key], arrays = score(data, cat, horizon, frozen[key], start, last_end)
        report[key]["elevated"] = elevated_checks(data, cat, horizon, frozen[key], *k_range)
        keep.update({f"{key}_{n}": v for n, v in arrays.items()})
        print(key, report[key]["gates"], report[key]["clean"]["skill"], report[key]["clean"]["ci"],
              report[key]["elevated"], flush=True)
    return report, keep


def cmd_rehearse() -> None:
    frozen = json.loads((OUT / "frozen.json").read_text())
    data = Data(sealed=False)
    evaluate(data, frozen, "2024-01-01", "2024-12-31", (q_index(2024, 1), q_index(2024, 3)))
    description_checks(description_rows(False), (2024,), [(2024, q) for q in range(4)])
    print("rehearsal complete")


def cmd_sealed() -> None:
    require_frozen()
    if (OUT / "sealed.json").exists():
        raise SystemExit("the sealed test has already been scored")
    frozen = json.loads((OUT / "frozen.json").read_text())
    data = Data(sealed=True)
    last_end = str(min(date.fromisoformat(SEALED_ROWS_UNTIL), PULL_DATE - timedelta(days=MATURE_DAYS)))
    report, keep = evaluate(data, frozen, "2025-01-01", last_end, (q_index(2024, 1), q_index(2026, 2)))
    a1 = [(2025, q) for q in range(4)] + [(2026, q) for q in range(3)]
    np.savez_compressed(CACHE / "sealed_predictions.npz", **keep)
    write("sealed.json", {"window": ["2025-01-01", last_end], "pull_date": str(PULL_DATE),
                          "rows_2025_on": len(read_rows(CACHE / "sealed_rows.json.gz")),
                          "cases": report, "description": description_checks(description_rows(True), (2024, 2025), a1)})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["validate", "rehearse", "fetch-sealed", "sealed"])
    {"validate": cmd_validate, "rehearse": cmd_rehearse, "fetch-sealed": cmd_fetch_sealed, "sealed": cmd_sealed}[ap.parse_args().cmd]()


if __name__ == "__main__":
    main()
