"""Forecast baselines, challengers' numerics and scoring for crime patterns step 0.6 (PRD §5, §6, §6c; Item 185).

Pure functions, numpy and scipy only, no I/O: ``eval/crime_forecast.py`` feeds them, the tests pin them.

Time is an integer day index. A forecast with **origin** ``t`` may only use days ``<= t - LAG_DAYS`` (the measured
publishing lag) and predicts the count in the window ``(t, t + H]``. Count arrays are ``days x cells``.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from scipy.signal import lfilter

from backend.crime_patterns import descriptive as d

LAG_DAYS = 8  # data cutoff = origin - 8 days
LT_DAYS = 1096  # the 36-month typical window
MU_FLOOR = 0.05  # no model may predict less than this many incidents for a cell-window
ABOVE, BELOW = 1.25, 0.8  # outlook band against the area's own usual level
HAWKES_BETAS = (1 / 7, 1 / 14, 1 / 30, 1 / 60)


# --- counts -------------------------------------------------------------------------------------------------------
def cumulate(x: np.ndarray) -> np.ndarray:
    return np.vstack([np.zeros((1, x.shape[1])), np.cumsum(x, axis=0)])


def between(cum: np.ndarray, first: int, last: int) -> np.ndarray:
    """Counts per cell on days ``first..last`` inclusive; days before the series start contribute nothing."""
    first, last = max(first, 0), max(last, -1)
    return cum[last + 1] - cum[min(first, last + 1)]


def window_counts(cum: np.ndarray, t: int, horizon: int) -> np.ndarray:
    return between(cum, t + 1, t + horizon)


def long_term(cum: np.ndarray, t: int, horizon: int) -> np.ndarray:
    """B1: the 36 months up to the cutoff, scaled to the horizon (no trend, no season, no smoothing)."""
    c = t - LAG_DAYS
    days = min(LT_DAYS, c + 1)
    return between(cum, c - days + 1, c) * horizon / days


# --- geography ----------------------------------------------------------------------------------------------------
def gaussian_kernel(dist_km: np.ndarray, bandwidth_km: float) -> np.ndarray:
    """Column-normalised smoother (each cell's count is spread over its neighbours, so the city total is kept)."""
    if bandwidth_km <= 0:
        return np.eye(len(dist_km))
    k = np.exp(-0.5 * (dist_km / bandwidth_km) ** 2)
    return k / k.sum(axis=0, keepdims=True)


def row_normalised(adjacency: np.ndarray) -> np.ndarray:
    a = np.asarray(adjacency, float).copy()
    np.fill_diagonal(a, 0)
    s = a.sum(axis=1, keepdims=True)
    return np.divide(a, s, out=np.zeros_like(a), where=s > 0)


# --- baselines ----------------------------------------------------------------------------------------------------
def baselines(cum: np.ndarray, t: int, horizon: int, share: np.ndarray, kernel2: np.ndarray, kernel3: np.ndarray,
              weight4: float) -> dict[str, np.ndarray]:
    """B0 exposure only, B1 long-term, B2 recent 90 days smoothed, B3 same weeks a year earlier, B4 = B1/B2 blend."""
    c = t - LAG_DAYS
    b1 = long_term(cum, t, horizon)
    b2 = kernel2 @ (between(cum, c - 89, c) * horizon / 90)
    last_year = window_counts(cum, t - 364, horizon)
    out = {"B0": share * b1.sum(), "B1": b1, "B2": b2, "B3": kernel3 @ last_year,
           "B4": weight4 * b2 + (1 - weight4) * b1}
    return {k: np.maximum(v, MU_FLOOR) for k, v in out.items()}


# --- features for the regression and boosting challengers ---------------------------------------------------------
RECENT_BANDS = {"two": ((0, 14), (14, 49)), "three": ((0, 14), (14, 49), (49, 175))}  # days before the cutoff


def features(cum: np.ndarray, t: int, horizon: int, exposure: np.ndarray, groups: np.ndarray, neighbours: np.ndarray,
             month: int, bands: str) -> np.ndarray:
    """cells x features: shrunk long-term level, recent departures (own and neighbours), city trend, month dummies."""
    c = t - LAG_DAYS
    days = min(LT_DAYS, c + 1)
    total = between(cum, c - days + 1, c)
    shrunk = np.zeros(len(total))
    for g in np.unique(groups):
        m = groups == g
        a, b = d.gamma_prior(total[m], exposure[m])
        shrunk[m] = (a + total[m]) / (b + exposure[m]) * exposure[m]
    cols = [np.ones(len(total)), np.log(shrunk * horizon / days + 0.1)]
    for lo, hi in RECENT_BANDS[bands]:
        seen = between(cum, c - hi + 1, c - lo)
        usual = shrunk * (hi - lo) / days
        departure = np.log((seen + 0.5) / (usual + 0.5))
        cols += [departure, neighbours @ departure]
    city_recent = between(cum, c - 89, c).sum() / 90
    cols.append(np.full(len(total), np.log((city_recent + 1e-9) / (total.sum() / days + 1e-9))))
    cols += [np.full(len(total), float(month == m)) for m in range(2, 13)]
    return np.column_stack(cols)


# --- negative binomial GLM (C1), fitted by IRLS -------------------------------------------------------------------
def _irls(x: np.ndarray, y: np.ndarray, alpha: float, iters: int = 50) -> np.ndarray:
    beta = np.linalg.lstsq(x, np.log(y + 0.5), rcond=None)[0]  # a start close enough that IRLS can't overshoot
    ridge = 1e-6 * np.eye(x.shape[1])  # keeps a column that is constant in the training rows harmless
    for _ in range(iters):
        eta = np.clip(x @ beta, -20, 20)
        mu = np.exp(eta)
        w = mu / (1 + alpha * mu)
        z = eta + (y - mu) / mu
        new = np.linalg.solve((x * w[:, None]).T @ x + ridge, (x * w[:, None]).T @ z)
        done = np.max(np.abs(new - beta)) < 1e-8
        beta = new
        if done:
            break
    return beta


def moment_alpha(y: np.ndarray, mu: np.ndarray) -> float:
    """NB2 dispersion by moments: Var = mu + alpha mu^2."""
    return float(max(0.0, np.sum((y - mu) ** 2 - mu) / np.sum(mu**2)))


def nb_fit(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, float]:
    beta = _irls(x, y, 0.0)
    alpha = moment_alpha(y, np.exp(np.clip(x @ beta, -20, 20)))
    return _irls(x, y, alpha), alpha


def nb_predict(x: np.ndarray, beta: np.ndarray) -> np.ndarray:
    return np.maximum(np.exp(np.clip(x @ beta, -20, 20)), MU_FLOOR)


# --- discrete-time Hawkes (C2) ------------------------------------------------------------------------------------
def _excitation(y: np.ndarray, beta: float) -> np.ndarray:
    """E[t] = (1 - beta) E[t-1] + beta y[t-1]: geometric-kernel sum of earlier days, E[0] = 0."""
    return lfilter([0.0, beta], [1.0, -(1 - beta)], y, axis=0)


def hawkes_fit(y: np.ndarray, season: np.ndarray, neighbours: np.ndarray, beta: float, iters: int = 30) -> dict:
    """EM for lambda = mu_cell * season_day + a * own excitation + b * neighbours' excitation."""
    own = _excitation(y, beta)
    near = own @ neighbours.T
    mu = y.sum(axis=0) / season.sum() * 0.7 + 1e-9
    a = b = 0.15
    for _ in range(iters):
        lam = season[:, None] * mu + a * own + b * near + 1e-12
        ratio = y / lam
        mu = mu * (ratio * season[:, None]).sum(axis=0) / season.sum() + 1e-12
        a, b = a * float((ratio * own).sum() / max(own.sum(), 1e-12)), b * float((ratio * near).sum() / max(near.sum(), 1e-12))
    lam = season[:, None] * mu + a * own + b * near + 1e-12
    return {"mu": mu, "a": a, "b": b, "beta": beta, "loglik": float((y * np.log(lam) - lam).sum()),
            "state": (1 - beta) * own[-1] + beta * y[-1]}  # the excitation on the day after the training data


def hawkes_forecast(fit: dict, season_ahead: np.ndarray, neighbours: np.ndarray, window_days: int) -> np.ndarray:
    """Expected counts over the last ``window_days`` of ``season_ahead`` (which starts the day after the training data)."""
    state = fit["state"].copy()
    out = np.zeros(len(state))
    for i, s in enumerate(season_ahead):
        lam = s * fit["mu"] + fit["a"] * state + fit["b"] * (neighbours @ state)
        if i >= len(season_ahead) - window_days:
            out += lam
        state = (1 - fit["beta"]) * state + fit["beta"] * lam
    return np.maximum(out, MU_FLOOR)


# --- scoring ------------------------------------------------------------------------------------------------------
def poisson_deviance(y: np.ndarray, mu: np.ndarray) -> np.ndarray:
    y, mu = np.asarray(y, float), np.asarray(mu, float)
    term = np.where(y > 0, y * np.log(np.maximum(y, 1e-12) / mu), 0.0)
    return 2 * (term - (y - mu))


def calibration_slope(y: np.ndarray, mu: np.ndarray) -> float:
    x = np.column_stack([np.ones(y.size), np.log(mu.ravel())])
    return float(_irls(x, y.ravel().astype(float), 0.0)[1])


def decile_calibration(y: np.ndarray, mu: np.ndarray, weight: np.ndarray) -> list[float]:
    """Observed / expected in each decile of predicted rate (predicted count per unit of ``weight``)."""
    rate = (mu / weight[None, :]).ravel()
    parts = np.array_split(np.argsort(rate, kind="stable"), 10)
    return [round(float(y.ravel()[p].sum() / mu.ravel()[p].sum()), 3) for p in parts]


def hits_at_area(y: np.ndarray, mu: np.ndarray, weight: np.ndarray, share: float) -> float:
    """Incidents caught in the cells ranked highest by predicted rate until they cover ``share`` of ``weight``."""
    order = np.argsort(-(mu / weight), kind="stable")
    before = np.cumsum(weight[order]) - weight[order]
    take = np.clip((share * weight.sum() - before) / weight[order], 0, 1)  # the last cell counts in part
    return float(np.sum(take * y[order]))


def block_bootstrap_skill(dev_model: np.ndarray, dev_base: np.ndarray, block: int, rng: np.random.Generator,
                          reps: int = 2000) -> tuple[float, float]:
    """95% interval of 1 - sum(model)/sum(base) over origins x cells: moving time blocks and whole cells together."""
    n_t, n_c = dev_model.shape
    block = min(block, n_t)
    starts = np.arange(n_t - block + 1)
    vals = np.empty(reps)
    for r in range(reps):
        drawn = rng.choice(starts, int(np.ceil(n_t / block)))
        times = (drawn[:, None] + np.arange(block)).ravel()[:n_t]
        wt = np.bincount(times, minlength=n_t)
        wc = np.bincount(rng.integers(0, n_c, n_c), minlength=n_c)
        vals[r] = 1 - (wt @ dev_model @ wc) / (wt @ dev_base @ wc)
    lo, hi = np.quantile(vals, [0.025, 0.975])
    return float(lo), float(hi)


def diebold_mariano(loss_base: np.ndarray, loss_model: np.ndarray, lag: int) -> dict:
    """DM statistic on the per-origin citywide loss difference with a Newey-West variance, and n_eff in time."""
    diff = np.asarray(loss_base, float) - np.asarray(loss_model, float)
    n = len(diff)
    e = diff - diff.mean()
    gamma = [float(e[k:] @ e[: n - k]) / n for k in range(min(lag, n - 1) + 1)]
    var = gamma[0] + 2 * sum((1 - k / (lag + 1)) * g for k, g in enumerate(gamma) if k > 0)
    rho = [g / gamma[0] for g in gamma[1:]] if gamma[0] > 0 else []
    n_eff = n / max(1.0, 1 + 2 * sum(rho))
    stat = float(diff.mean() / np.sqrt(var / n)) if var > 0 else float("nan")
    return {"dm": round(stat, 2), "n_origins": n, "n_eff_time": round(n_eff, 1)}


def outlook_bands(mu: np.ndarray, usual: np.ndarray) -> np.ndarray:
    """0 below, 1 near, 2 above the area's own usual count for the window."""
    ratio = mu / np.maximum(usual, MU_FLOOR)
    return np.where(ratio >= ABOVE, 2, np.where(ratio <= BELOW, 0, 1))


def band_change_share(bands: np.ndarray) -> float:
    """Mean share of cells whose band differs between consecutive origins (rows)."""
    return float(np.mean(bands[1:] != bands[:-1]))


# --- the step 0.5 flag (Item 184), used for K and A1 --------------------------------------------------------------
def quarter_flags(history: np.ndarray, observed: np.ndarray, exposure: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """``history``: cells x 12 quarters before the flagged one. False discoveries held at 5% across cells."""
    total = history.sum(axis=1)
    alpha, beta = np.zeros(len(total)), np.zeros(len(total))
    for g in np.unique(groups):
        m = groups == g
        alpha[m], beta[m] = d.gamma_prior(total[m], 12 * exposure[m])
    phi = d.period_dispersion(history)
    trend = observed.sum() / (total.sum() / 12)
    _, size, p = d.predictive(total, 12 * exposure, trend * exposure, alpha, beta, phi)
    return d.benjamini_hochberg(d.upper_p_value(np.round(observed), size, p))


def quantile_passes(value: float | None, lo: float | None = None, hi: float | None = None) -> bool | None:
    if value is None or np.isnan(value):
        return None
    return bool((lo is None or value >= lo) and (hi is None or value <= hi))


def chosen_challenger(deviance: dict[str, float], margin: float = 0.02) -> str:
    """C1 unless another challenger's validation deviance is at least ``margin`` lower (simplest model first)."""
    best = min(("C2", "C3"), key=lambda k: deviance[k])
    return best if deviance[best] <= (1 - margin) * deviance["C1"] else "C1"


def best_baseline(deviance: dict[str, float], names: Sequence[str] = ("B0", "B1", "B2", "B3", "B4")) -> str:
    return min(names, key=lambda k: deviance[k])
