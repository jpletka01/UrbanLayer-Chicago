import numpy as np

from backend.crime_patterns import descriptive as d


def test_bands_are_cut_within_each_peer_group():
    values = np.array([1, 2, 3, 4, 5, 100, 200, 300, 400, 500], float)
    groups = np.array(["a"] * 5 + ["b"] * 5)
    bands = d.peer_bands(values, groups, d.BAND_SETS[d.PRIMARY_BANDS])
    assert bands.tolist() == [0, 1, 1, 1, 2, 0, 1, 1, 1, 2]


def test_small_peer_groups_are_pooled():
    out = d.pool_small_groups(["a"] * 10 + ["b"] * 3 + ["c"] * 2)
    assert out.tolist() == ["a"] * 10 + ["other"] * 5


def test_prior_recovers_between_cell_spread_and_shrinks_fully_without_it():
    rng = np.random.default_rng(0)
    e = np.full(4000, 100.0)
    rates = rng.gamma(4.0, 1 / 40.0, size=len(e))  # mean 0.1, alpha 4
    a, b = d.gamma_prior(rng.poisson(rates * e), e)
    assert abs(a / b - 0.1) < 0.005 and 3 < a < 5.5
    a2, b2 = d.gamma_prior(rng.poisson(0.1 * e), e)
    assert a2 > 50 and abs(a2 / b2 - 0.1) < 0.005


def test_period_dispersion_is_zero_for_poisson_and_found_when_present():
    rng = np.random.default_rng(1)
    level = rng.uniform(20, 80, size=(2000, 1))
    season = np.array([1.0, 1.3, 0.8])
    assert d.period_dispersion(rng.poisson(level * season)) < 0.004
    noisy = level * season * rng.gamma(20.0, 1 / 20.0, size=(2000, 3))  # phi = 0.05
    assert 0.035 < d.period_dispersion(rng.poisson(noisy)) < 0.065


def test_predictive_interval_covers_about_its_level():
    rng = np.random.default_rng(2)
    n, e = 5000, 200.0
    rates = rng.gamma(5.0, 1 / 50.0, size=n)
    hist = rng.poisson(rates * e * 3)
    new = rng.poisson(rates * e)
    _, size, p = d.predictive(hist, np.full(n, e * 3), np.full(n, e), 5.0, 50.0, 0.0)
    lo, hi = d.interval(size, p, 0.80)
    cover = np.mean((new >= lo) & (new <= hi))
    assert 0.79 < cover < 0.87  # inclusive count ranges over-cover a little


def test_upper_p_value_is_one_at_zero_and_falls_with_the_count():
    p = d.upper_p_value(np.array([0, 5, 20]), np.full(3, 10.0), np.full(3, 0.6))
    assert p[0] == 1.0 and p[0] > p[1] > p[2]


def test_benjamini_hochberg_steps_up():
    assert d.benjamini_hochberg(np.array([0.04, 0.02, 0.9]), 0.05).tolist() == [False, False, False]
    assert d.benjamini_hochberg(np.array([0.03, 0.01, 0.04, 0.9]), 0.06).tolist() == [True, True, True, False]
    assert d.benjamini_hochberg(np.array([])).tolist() == []


def test_spearman_brown():
    assert abs(d.spearman_brown(0.5) - 0.75) < 1e-12


def test_median_verdict_decides_only_when_the_unread_value_cannot_matter():
    assert d.median_verdict([0.7, 0.8], 3, 0.6) == "pass"
    assert d.median_verdict([0.3, 0.5], 3, 0.6) == "fail"
    assert d.median_verdict([0.5, 0.7], 3, 0.6) == "waits"


def test_top_retention_and_its_cluster_interval():
    first = np.arange(20.0)
    assert d.top_retention(first, first) == 1.0
    assert d.top_retention(first, -first) == 0.0
    lo, hi = d.cluster_bootstrap_ci(first, first, np.arange(20) % 5, np.random.default_rng(0), reps=50)
    assert lo == 1.0 == hi


def test_band_stability_counts_cells_that_hold_their_band():
    base = np.array([0, 1, 2])
    resampled = np.array([[0, 1, 2]] * 9 + [[1, 1, 0]])
    resampled[:2, 2] = 1  # cell 2 keeps its band in 7 of 10
    assert abs(d.band_stability(base, resampled) - 2 / 3) < 1e-12
