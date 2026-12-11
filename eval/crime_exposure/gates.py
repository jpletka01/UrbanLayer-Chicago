"""Gates X1-X4 and the suppression rule, per category x candidate denominator x H3 resolution (PRD §4a, C5.5).

Validation data only: the incidents file holds nothing on or after 2025-01-01 (the pull is capped, ``fetch.SEALED_FROM``).
Writes ``eval/results/2026-12-11-crime-exposure/gates.json`` (aggregates, no incident rows).
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats as sps

from backend.crime_patterns.exposure import FLOORS, SOURCE_GAP_MAX, rate_bands, source_gap, suppress

from .build import RES
from .fetch import CACHE

OUT = Path("eval/results/2026-12-11-crime-exposure")
X1_WINDOW = ("2022-01-01", "2024-12-31")  # 36 months: the PRD's train + validation years (§6)
X1_VINTAGE = "fold2"
FOLDS = [{"name": "fold1", "fit": ("2020-12-01", "2022-11-30"), "score": ("2022-12-29", "2023-12-28"), "vintage": "fold1"},
         {"name": "fold2", "fit": ("2021-12-01", "2023-11-30"), "score": ("2023-12-29", "2024-12-28"), "vintage": "fold2"}]
CAT4_WINDOW = ("2024-08-01", "2024-12-31")  # the only validation months category 4 has (Item 181)
CAT_NAMES = {"1": "Residential burglary", "2": "Commercial burglary", "3": "Vehicle stolen (completed)", "4": "Break-ins to vehicles", "5": "Robbery of a person"}
# candidate -> (column, PRD floor kind or None). The first of each list is the PRD's floor-unit reference for the category.
CANDS = {
    "1": [("h_census", "residential"), ("h_assessor", None), ("h_plan", None)],
    "2": [("c_licenses", "commercial"), ("c_bldg_area", None), ("c_jobs", None)],
    "3": [("v_acs", "vehicles"), ("v_commuter", None), ("v_parking", None)],
    "4": [("v_acs", "vehicles"), ("v_commuter", None), ("v_parking", None)],
    "5": [("p_resjobs", None), ("p_transit", None), ("pop_res", None)],
}
X1_BAND = (0.7, 1.3)
X2_MIN_GAIN = 0.05
X3_MIN, X3_MIN_CA = 0.98, 0.90
X4_MIN = 0.90


def _cells(res: int, vintage: str) -> pd.DataFrame:
    df = pd.read_csv(CACHE / f"cells_r{res}_{vintage}.csv")
    # the Census-vs-Assessor "plan": the Census count unless the two differ by > 30% AND the Assessor's excess is new construction
    # like for like: the Assessor counts every unit, vacant or not, so it is compared with ALL Census housing units (H1_001N)
    gap = [source_gap(c, a) for c, a in zip(df["h_total"], df["h_assessor"], strict=True)]
    df["gap_h"] = gap
    resolved = (df["h_assessor"] > df["h_total"]) & ((df["h_assessor"] - df["h_total"]) <= 1.2 * df["h_assessor_new"])
    df["gap_h_resolved"] = resolved
    use_assessor = (df["gap_h"] > SOURCE_GAP_MAX) & resolved
    df["h_plan"] = np.where(use_assessor, df["h_assessor"], df["h_census"])
    df["h_plan_plain"] = np.where(use_assessor, df["h_assessor_plain"], df["h_census_plain"])
    df["h_plan_fallback"] = np.where(use_assessor, df["h_assessor_fallback"], df["h_census_fallback"])
    return df


def _peer(df: pd.DataFrame, res: int) -> pd.Series:
    share = df["land_res"] / (df["land_res"] + df["land_comm"]).replace(0, np.nan)
    lu = np.where(df["land_parcel_share"] < 0.35, "open", np.where(share >= 0.7, "residential", np.where(share <= 0.3, "commercial_industrial", "mixed")))
    lu = pd.Series(lu, index=df.index)
    if res == 7:
        return lu
    dens = (df["h_census"] / df["area_km2"].replace(0, np.nan)).fillna(0)
    q = pd.qcut(dens.rank(method="first"), 3, labels=["low", "mid", "high"])
    return lu + "-" + q.astype(str)


def _counts(inc: pd.DataFrame, cat: str, res: int, window: tuple[str, str]) -> pd.Series:
    d = inc[(inc["cat"] == str(cat)) & (inc["date"] >= window[0]) & (inc["date"] <= window[1])]
    return d.groupby(f"c{res}").size()


def _design(df: pd.DataFrame, peer: pd.Series, extra: dict[str, np.ndarray]) -> pd.DataFrame:
    X = pd.get_dummies(peer, drop_first=True, dtype=float)
    X.insert(0, "const", 1.0)
    for k, v in extra.items():
        X[k] = v
    return X


def _nb_fit(y: np.ndarray, X: pd.DataFrame, groups: np.ndarray | None):
    """Negative binomial (NB2) MLE; cluster-robust covariance by community area when ``groups`` is given."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model = sm.NegativeBinomial(y, X.values)
        for kw in ({"method": "newton"}, {"method": "bfgs"}, {"method": "nm"}):
            try:
                res = model.fit(disp=0, maxiter=500, **kw)
                if np.all(np.isfinite(res.params)):
                    if groups is not None:
                        res = model.fit(disp=0, maxiter=500, start_params=res.params, cov_type="cluster", cov_kwds={"groups": groups}, **kw)
                    return res
            except Exception:  # noqa: BLE001
                continue
    return None


def _nb_deviance(y: np.ndarray, mu: np.ndarray, alpha: float) -> float:
    mu = np.maximum(mu, 1e-9)
    alpha = max(alpha, 1e-6)  # alpha -> 0 is the Poisson limit
    ylogy = np.where(y > 0, y * np.log(np.where(y > 0, y, 1) / mu), 0.0)
    return float(2 * np.sum(ylogy - (y + 1 / alpha) * np.log((1 + alpha * y) / (1 + alpha * mu))))


def floors_for(df: pd.DataFrame, cat: str) -> dict[str, float]:
    """The PRD floor in the reference candidate's own unit; other candidates get the median of their value over the cells
    where the reference sits at 1-2x its floor (so one floor means the same degree of 'thin' for each unit)."""
    ref_col, kind = CANDS[cat][0]
    if cat == "5":  # residents + workers: 50 homes' worth of residents
        ref_floor = FLOORS["residential"] * df["pop_res"].sum() / max(1.0, df["h_census"].sum())
    elif kind == "vehicles":
        ref_floor = FLOORS["vehicles"] * df["v_acs"].sum() / max(1.0, df["h_census"].sum())  # 50 households' vehicles
    else:
        ref_floor = FLOORS[kind]
    out = {ref_col: float(ref_floor)}
    band = df[(df[ref_col] >= ref_floor) & (df[ref_col] < 2 * ref_floor)]
    for col, _ in CANDS[cat][1:]:
        med = float(band[col].median()) if len(band) >= 5 else 0.0
        out[col] = med if med > 0 else float(ref_floor)
    return out


def x1(df, peer, y, col, floor, groups):
    keep = (df[col] >= floor).values
    if keep.sum() < 15 or y[keep].sum() < 30:
        return {"n_cells": int(keep.sum()), "note": "too few cells or incidents"}
    X = _design(df[keep], peer[keep], {"log_den": np.log(df.loc[keep, col].values)})
    r = _nb_fit(y[keep], X, groups[keep])
    if r is None:
        return {"n_cells": int(keep.sum()), "note": "model did not converge"}
    i = list(X.columns).index("log_den")
    b, se = float(r.params[i]), float(r.bse[i])
    lo, hi = b - 1.96 * se, b + 1.96 * se
    return {"n_cells": int(keep.sum()), "incidents": int(y[keep].sum()), "coef": round(b, 3), "ci": [round(lo, 3), round(hi, 3)],
            "alpha": round(float(r.params[-1]), 3), "pass": bool(lo >= X1_BAND[0] and hi <= X1_BAND[1])}


def x2(inc, cat, res, col, floors):
    """Out-of-sample deviance gain of (log area + log denominator) over log area alone, in both folds.

    The gate is the PRD's literal reading: the null is the area-only model (d), no peer groups on either side.
    ``with_peer`` repeats it with the land-use peer groups in both models (a stricter null), reported beside it."""
    out = {}
    for variant, use_peer in (("", False), ("_with_peer", True)):
        for f in FOLDS:
            df = _cells(res, f["vintage"])
            peer = _peer(_cells(res, "current"), res).reindex(df.index)
            if not use_peer:
                peer = pd.Series("all", index=df.index)
            fit_y = _counts(inc, cat, res, f["fit"]).reindex(df["cell"]).fillna(0).values
            sc_y = _counts(inc, cat, res, f["score"]).reindex(df["cell"]).fillna(0).values
            keep = (df[col] >= floors[col]).values
            key = f["name"] + variant
            if keep.sum() < 15 or fit_y[keep].sum() < 30:
                out[key] = {"note": "too few cells or incidents"}
                continue
            area = np.log(df["area_km2"].clip(lower=1e-3).values)
            XA = _design(df[keep], peer[keep], {"log_area": area[keep]})
            XB = _design(df[keep], peer[keep], {"log_area": area[keep], "log_den": np.log(df.loc[keep, col].values)})
            rA, rB = _nb_fit(fit_y[keep], XA, None), _nb_fit(fit_y[keep], XB, None)
            if rA is None or rB is None:
                out[key] = {"note": "model did not converge"}
                continue
            scale = 12 / 24  # fit window is 24 months, scored window 12
            muA = np.exp(XA.values @ rA.params[:-1]) * scale
            muB = np.exp(XB.values @ rB.params[:-1]) * scale
            dA, dB = _nb_deviance(sc_y[keep], muA, float(rA.params[-1])), _nb_deviance(sc_y[keep], muB, float(rB.params[-1]))
            out[key] = {"n_cells": int(keep.sum()), "scored_incidents": int(sc_y[keep].sum()), "gain": round(1 - dB / dA, 4)}
    for variant in ("", "_with_peer"):
        gains = [out.get(f["name"] + variant, {}).get("gain") for f in FOLDS]
        out["pass" + variant] = bool(all(g is not None and g >= X2_MIN_GAIN for g in gains))
    out["fold1"], out["fold2"] = out.pop("fold1"), out.pop("fold2")
    return out


def x3(df, y, col, inc_cells_missing: int, total_inc: int):
    has = y > 0
    ok = (df[col] > 0).values
    cov_cells = float((ok & has).sum() / max(1, has.sum()))
    # incidents whose cell is not in the table at all count as missing too
    covered_cells = (ok & has).sum()
    cells_with_incidents = has.sum() + inc_cells_missing
    cov = float(covered_cells / max(1, cells_with_incidents))
    per_ca = {}
    for ca, g in df[has].groupby("ca"):
        per_ca[int(ca)] = float((g[col] > 0).mean())
    worst = min(per_ca.values()) if per_ca else 1.0
    bad = sorted((c for c, v in per_ca.items() if v < X3_MIN_CA))
    return {"coverage": round(cov, 4), "coverage_in_table": round(cov_cells, 4), "cells_with_incidents": int(cells_with_incidents),
            "cells_off_table": int(inc_cells_missing), "worst_ca": round(worst, 4), "cas_below_90": bad,
            "pass": bool(cov >= X3_MIN and worst >= X3_MIN_CA)}


def suppression(df, y, col, floor, cat) -> dict:
    """The §4a rule over every cell with a denominator: counts by reason, band changes, and the incidents in suppressed cells."""
    den, pl = df[col].values, df[col + "_plain"].values if col + "_plain" in df else df[col].values
    fb = df[col + "_fallback"].values if col + "_fallback" in df else np.zeros(len(df))
    rate = np.where(den >= floor, y / np.where(den > 0, den, np.nan), np.nan)
    rate_pl = np.where(pl >= floor, y / np.where(pl > 0, pl, np.nan), np.nan)
    b_d = rate_bands([None if np.isnan(v) else v for v in rate])
    b_p = rate_bands([None if np.isnan(v) else v for v in rate_pl])
    gap = df["gap_h"].values if col in ("h_census", "h_assessor", "h_plan") else [None] * len(df)
    res_ = df["gap_h_resolved"].values if col in ("h_census", "h_assessor", "h_plan") else [False] * len(df)
    if col == "h_plan":  # the plan already substituted the Assessor where it was shown right
        gap = np.where(res_, 0.0, gap)
    reasons: dict[str, int] = {}
    sup = np.zeros(len(df), bool)
    changed = []
    for i in range(len(df)):
        if den[i] <= 0:
            continue
        s = suppress(denominator=float(den[i]), floor=floor, fallback_share=float(fb[i]), band_dasymetric=b_d[i], band_plain=b_p[i],
                     source_gap_value=None if gap[i] is None else float(gap[i]), gap_resolved=bool(res_[i]) and col == "h_assessor")
        if b_d[i] is not None and b_p[i] is not None and b_d[i] != b_p[i]:
            changed.append(df["cell"].iloc[i])
        if s.suppressed:
            sup[i] = True
            for r in s.reasons:
                reasons[r] = reasons.get(r, 0) + 1
    exposed = den > 0
    return {"cells_with_denominator": int(exposed.sum()), "suppressed": int(sup.sum()),
            "suppressed_share": round(float(sup.sum() / max(1, exposed.sum())), 4),
            "incident_share_suppressed": round(float(y[sup].sum() / max(1, y.sum())), 4),
            "by_reason": reasons, "band_changed_cells": len(changed),
            "band_changed_share_of_banded": round(len(changed) / max(1, sum(1 for b in b_d if b is not None)), 4),
            "fallback_share_ge_25": int(((fb >= 0.25) & exposed).sum()),
            "fallback_share_mean_incident_weighted": round(float(np.average(fb, weights=np.maximum(y, 0)) if y.sum() > 0 else 0), 4)}


def x4(res: int) -> dict:
    df = _cells(res, "current")
    both = df[(df["h_total"] > 0) | (df["h_assessor"] > 0)]
    pear = float(np.corrcoef(both["h_total"], both["h_assessor"])[0, 1])
    sp = float(sps.spearmanr(both["h_total"], both["h_assessor"]).statistic)
    pear_occ = float(np.corrcoef(both["h_census"], both["h_assessor"])[0, 1])
    big = df[(df[["h_total", "h_assessor"]].max(axis=1) >= FLOORS["residential"])]
    dis = big[big["gap_h"] > SOURCE_GAP_MAX]
    return {"cells": int(len(both)), "pearson": round(pear, 4), "pearson_vs_occupied": round(pear_occ, 4), "spearman": round(sp, 4), "pass": bool(pear >= X4_MIN),
            "totals": {"census_total": int(df["h_total"].sum()), "census_occupied": int(df["h_census"].sum()), "assessor_units": int(df["h_assessor"].sum())},
            "cells_above_floor": int(len(big)), "cells_gap_gt_30": int(len(dis)),
            "gap_resolved_new_construction": int(dis["gap_h_resolved"].sum()),
            "gap_assessor_higher": int((dis["h_assessor"] > dis["h_total"]).sum()),
            "gap_census_higher": int((dis["h_total"] > dis["h_assessor"]).sum()),
            "largest_gaps": [{"cell": r.cell, "ca": int(r.ca), "census_total": round(r.h_total), "assessor": round(r.h_assessor)}
                             for r in dis.assign(d=(dis.h_total - dis.h_assessor).abs()).nlargest(8, "d").itertuples()]}


def floor_sensitivity(df, peer, inc, cat, res, groups) -> list[dict]:
    col = CANDS[cat][0][0]
    base = floors_for(df, cat)[col]
    y = _counts(inc, cat, res, X1_WINDOW).reindex(df["cell"]).fillna(0).values
    rows = []
    for m in (0.0, 0.5, 1.0, 2.0, 4.0):
        fl = base * m
        keep = (df[col] > max(fl, 0)).values if m else (df[col] > 0).values
        r = x1(df, peer, y, col, fl if m else 1e-9, groups)
        rows.append({"floor_x": m, "floor": round(fl, 2), "cells_kept": int(keep.sum()), "cells_dropped_with_incidents": int(((~keep) & (y > 0)).sum()),
                     "incident_share_kept": round(float(y[keep].sum() / max(1, y.sum())), 4), "x1_coef": r.get("coef"), "x1_ci": r.get("ci")})
    return rows


def main(*_args) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    inc = pd.read_csv(CACHE / "incidents.csv", dtype={"cat": str})
    assert inc["date"].max() < "2025-01-01", "sealed data in the incidents file"
    results: dict = {"windows": {"x1": X1_WINDOW, "folds": FOLDS, "cat4": CAT4_WINDOW}, "alloc": json.loads((CACHE / "alloc_stats.json").read_text()),
                     "incidents": json.loads((CACHE / "incident_stats.json").read_text()), "x4": {}, "res": {}}
    for res in RES:
        results["x4"][res] = x4(res)
        df = _cells(res, X1_VINTAGE)
        peer = _peer(_cells(res, "current"), res).reindex(df.index)
        groups = df["ca"].values
        table = set(df["cell"])
        results["res"][res] = {}
        for cat, cands in CANDS.items():
            window = CAT4_WINDOW if cat == "4" else X1_WINDOW
            cnt = _counts(inc, cat, res, window)
            off = int((~cnt.index.isin(table)).sum())
            y = cnt.reindex(df["cell"]).fillna(0).values
            fl = floors_for(df, cat)
            entry = {"window": window, "incidents": int(cnt.sum()), "incidents_off_table": int(cnt[~cnt.index.isin(table)].sum()),
                     "area_only_cells_with_incidents": int((y > 0).sum()), "floors": {k: round(v, 2) for k, v in fl.items()}, "cands": {}}
            for col, _ in cands:
                c = {"x1": x1(df, peer, y, col, fl[col], groups), "x3": x3(df, y, col, off, int(cnt.sum())), "suppression": suppression(df, y, col, fl[col], cat)}
                if cat == "4":
                    c["x1"]["note_window"] = "5 months only: exploratory, not a gate (Item 181)"
                    c["x2"] = {"note": "not testable on validation data: category 4 has 5 months (needs 36)", "pass": None}
                    c["x1"]["pass"] = None
                else:
                    c["x2"] = x2(inc, cat, res, col, fl)
                c["passes"] = None if cat == "4" else bool(c["x1"].get("pass") and c["x2"].get("pass") and c["x3"]["pass"] and (res_x4(results, res) if col.startswith("h_") else True))
                entry["cands"][col] = c
            if cat in ("1", "3", "5"):
                entry["floor_sensitivity"] = floor_sensitivity(df, peer, inc, cat, res, groups)
            results["res"][res][cat] = entry
            print(res, cat, {k: (v["x1"].get("coef"), v["x1"].get("pass"), v["x2"].get("pass"), v["x3"]["pass"]) for k, v in entry["cands"].items()}, flush=True)
    (OUT / "gates.json").write_text(json.dumps(results, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    print("wrote", OUT / "gates.json")


def res_x4(results, res) -> bool:
    return bool(results["x4"][res]["pass"])
