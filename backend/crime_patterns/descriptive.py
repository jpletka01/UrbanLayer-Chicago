"""Descriptive, persistence and anomaly rules for crime patterns (PRD §6, §6a, §6c; decision Item 184).

Pure functions, no I/O: ``eval/crime_descriptive.py`` feeds them, the tests pin them.

**Bands.** The primary set is three bands cut at the 20th and 80th percentile of the shrunk rate inside the peer group
("lower than most / about typical / higher than most"), matching the persistence line's "top fifth". Terciles and
quintiles are reported beside it. All were fixed before any gate was run.

**Typical model.** Gamma-Poisson (empirical Bayes) per peer group, plus a year-to-year (or quarter-to-quarter) noise
term ``phi`` estimated from the cells' own periods once the citywide effect is removed.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from scipy import stats

BAND_SETS: dict[str, tuple[float, ...]] = {"q20_80": (0.2, 0.8), "terciles": (1 / 3, 2 / 3), "quintiles": (0.2, 0.4, 0.6, 0.8)}
PRIMARY_BANDS = "q20_80"
MIN_PEER_GROUP = 10  # smaller peer groups are pooled into one


def pool_small_groups(groups: Sequence, minimum: int = MIN_PEER_GROUP) -> np.ndarray:
    g = np.asarray(groups, dtype=object).astype(str)
    names, counts = np.unique(g, return_counts=True)
    small = set(names[counts < minimum])
    return np.array(["other" if x in small else x for x in g])


def peer_bands(values: np.ndarray, groups: np.ndarray, quantiles: Sequence[float]) -> np.ndarray:
    """Band 0..len(quantiles) of each value among its peer group. A value on a cut-point stays in the lower band."""
    values = np.asarray(values, float)
    out = np.zeros(len(values), int)
    for g in np.unique(groups):
        m = groups == g
        cuts = np.quantile(values[m], list(quantiles))
        out[m] = np.searchsorted(cuts, values[m], side="left")
    return out


def gamma_prior(y: np.ndarray, exposure: np.ndarray) -> tuple[float, float]:
    """Method-of-moments Gamma(alpha, beta) of the true rate from counts and exposures (Marshall 1991).

    When the cells vary no more than Poisson noise explains, the prior is made very tight (full shrinkage)."""
    y, e = np.asarray(y, float), np.asarray(exposure, float)
    m = y.sum() / e.sum()
    if m <= 0:
        return 1e-6, 1.0
    s2 = float(np.sum(e * (y / e - m) ** 2) / e.sum())
    tau2 = max(s2 - m / float(e.mean()), (0.01 * m) ** 2)
    return float(m * m / tau2), float(m / tau2)


def period_dispersion(y: np.ndarray) -> float:
    """``phi`` of the multiplicative period-to-period noise from a cells x periods table of counts.

    Expected count = cell share x period total, so both the cell level and the citywide period effect are removed.
    Moments: E[(y - mu)^2] = mu + phi mu^2, with the n/(n-1) correction for the fitted cell level."""
    y = np.asarray(y, float)
    n = y.shape[1]
    total = y.sum()
    if n < 2 or total <= 0:
        return 0.0
    mu = np.outer(y.sum(axis=1), y.sum(axis=0)) / total
    excess = float(np.sum((y - mu) ** 2 * (n / (n - 1)) - mu))
    denom = float(np.sum(mu**2))
    return max(0.0, excess / denom) if denom > 0 else 0.0


def predictive(y_hist: np.ndarray, e_hist: np.ndarray, e_new: np.ndarray, alpha, beta, phi: float):
    """Moment-matched negative binomial for a new period's count: (mean, size n, prob p) for ``scipy.stats.nbinom``."""
    a_post = alpha + np.asarray(y_hist, float)
    b_post = beta + np.asarray(e_hist, float)
    mean = np.maximum(np.asarray(e_new, float) * a_post / b_post, 1e-9)
    disp = (1 + phi) * (1 + 1 / a_post) - 1  # Var = mean + disp * mean^2
    size = 1 / np.maximum(disp, 1e-9)
    return mean, size, size / (size + mean)


def interval(size: np.ndarray, p: np.ndarray, level: float = 0.80) -> tuple[np.ndarray, np.ndarray]:
    """Equal-tailed inclusive count range of the stated level."""
    tail = (1 - level) / 2
    return stats.nbinom.ppf(tail, size, p), stats.nbinom.ppf(1 - tail, size, p)


def upper_p_value(observed: np.ndarray, size: np.ndarray, p: np.ndarray) -> np.ndarray:
    """P(Y >= observed) under the predictive distribution (1 for an observed 0)."""
    return stats.nbinom.sf(np.asarray(observed, float) - 1, size, p)


def benjamini_hochberg(p_values: np.ndarray, q: float = 0.05) -> np.ndarray:
    """Flags with the false-discovery rate across the tests held at ``q``."""
    p = np.asarray(p_values, float)
    n = len(p)
    out = np.zeros(n, bool)
    if not n:
        return out
    order = np.argsort(p, kind="stable")
    ok = p[order] <= q * (np.arange(1, n + 1) / n)
    if ok.any():
        out[order[: int(np.max(np.nonzero(ok)[0])) + 1]] = True
    return out


def spearman(a: np.ndarray, b: np.ndarray) -> float:
    return float(stats.spearmanr(a, b).statistic)


def spearman_brown(r: float, k: int = 3) -> float:
    """Reliability of the k-period average from the mean correlation of single periods."""
    return float(k * r / (1 + (k - 1) * r))


def median_verdict(known: Sequence[float], total: int, threshold: float) -> str:
    """Verdict on ``median(total values) >= threshold`` when only ``known`` of them can be read: pass / fail / waits.

    Each unread value is set to -inf and then +inf; the gate is decided only if both give the same answer."""
    missing = total - len(known)
    lo = float(np.median(list(known) + [-np.inf] * missing))
    hi = float(np.median(list(known) + [np.inf] * missing))
    if lo >= threshold:
        return "pass"
    return "fail" if hi < threshold else "waits"


def top_retention(first: np.ndarray, later: np.ndarray, share: float = 0.2) -> float:
    """Share of the top ``share`` of cells by ``first`` that are also in the top ``share`` by ``later``."""
    k = max(1, round(share * len(first)))
    a = set(np.argsort(-np.asarray(first, float), kind="stable")[:k].tolist())
    b = set(np.argsort(-np.asarray(later, float), kind="stable")[:k].tolist())
    return len(a & b) / k


def cluster_bootstrap_ci(first: np.ndarray, later: np.ndarray, clusters: np.ndarray, rng: np.random.Generator,
                         share: float = 0.2, reps: int = 2000) -> tuple[float, float]:
    """95% interval of :func:`top_retention`, resampling whole clusters (community areas) of cells."""
    names = np.unique(clusters)
    members = [np.nonzero(clusters == c)[0] for c in names]
    vals = []
    for _ in range(reps):
        idx = np.concatenate([members[i] for i in rng.integers(0, len(names), len(names))])
        vals.append(top_retention(first[idx], later[idx], share))
    lo, hi = np.quantile(vals, [0.025, 0.975])
    return float(lo), float(hi)


def band_stability(base: np.ndarray, resampled: np.ndarray, keep_in: float = 0.85) -> float:
    """D2: share of cells that keep their band in at least ``keep_in`` of the resamples (rows of ``resampled``)."""
    return float(np.mean((resampled == base[None, :]).mean(axis=0) >= keep_in))
