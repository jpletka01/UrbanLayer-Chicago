"""Forecast harness numerics for crime patterns step 0.6 (Item 185). Hermetic: synthetic counts only."""

import numpy as np
import pytest

from backend.crime_patterns import forecast as f


def test_between_and_window_counts_are_inclusive():
    cum = f.cumulate(np.arange(10.0)[:, None])
    assert f.between(cum, 2, 4)[0] == 9  # 2 + 3 + 4
    assert f.between(cum, -5, 1)[0] == 1
    assert f.window_counts(cum, 2, 3)[0] == 12  # days 3, 4, 5: the origin day is not in the window


def test_baselines_never_read_past_the_cutoff():
    x = np.ones((1500, 3))
    t = 1400
    spiked = x.copy()
    spiked[t - f.LAG_DAYS + 1 :] = 1000
    share = np.full(3, 1 / 3)
    k = np.eye(3)
    a = f.baselines(f.cumulate(x), t, 28, share, k, k, 0.5)
    b = f.baselines(f.cumulate(spiked), t, 28, share, k, k, 0.5)
    for name in a:
        np.testing.assert_allclose(a[name], b[name])
    np.testing.assert_allclose(a["B1"], 28)


def test_features_never_read_past_the_cutoff():
    x = np.random.default_rng(1).poisson(2, (1500, 4)).astype(float)
    t = 1400
    spiked = x.copy()
    spiked[t - f.LAG_DAYS + 1 :] = 1000
    args = (t, 28, np.ones(4), np.array(["a"] * 4), f.row_normalised(np.ones((4, 4))), 5, "three")
    np.testing.assert_allclose(f.features(f.cumulate(x), *args), f.features(f.cumulate(spiked), *args))


def test_kernel_keeps_the_city_total():
    dist = np.array([[0.0, 1.0, 5.0], [1.0, 0.0, 4.0], [5.0, 4.0, 0.0]])
    counts = np.array([10.0, 0.0, 3.0])
    assert (f.gaussian_kernel(dist, 2.0) @ counts).sum() == pytest.approx(13)


def test_nb_fit_recovers_a_log_linear_rate():
    rng = np.random.default_rng(2)
    z = rng.uniform(-1, 1, 4000)
    x = np.column_stack([np.ones(4000), z])
    y = rng.poisson(np.exp(1.5 + 0.7 * z)).astype(float)
    beta, alpha = f.nb_fit(x, y)
    np.testing.assert_allclose(beta, [1.5, 0.7], atol=0.05)
    assert alpha < 0.02


def test_hawkes_forecast_of_a_steady_series_stays_near_its_rate():
    rng = np.random.default_rng(3)
    y = rng.poisson(3.0, (800, 2)).astype(float)
    w = f.row_normalised(np.ones((2, 2)))
    fit = f.hawkes_fit(y, np.ones(800), w, 1 / 14)
    out = f.hawkes_forecast(fit, np.ones(8 + 28), w, 28)
    np.testing.assert_allclose(out, 84, rtol=0.1)


def test_deviance_skill_and_bootstrap():
    y = np.full((20, 10), 5.0)
    good = f.poisson_deviance(y, np.full_like(y, 5.0))
    bad = f.poisson_deviance(y, np.full_like(y, 8.0))
    assert good.sum() == pytest.approx(0)
    lo, hi = f.block_bootstrap_skill(good, bad, 4, np.random.default_rng(0), reps=200)
    assert lo == pytest.approx(1) and hi == pytest.approx(1)
    assert f.poisson_deviance(np.array([0.0]), np.array([2.0]))[0] == pytest.approx(4)


def test_calibration_slope_of_the_true_rates_is_one():
    rng = np.random.default_rng(4)
    mu = rng.uniform(1, 40, (30, 20))
    assert f.calibration_slope(rng.poisson(mu), mu) == pytest.approx(1, abs=0.05)


def test_hits_count_the_last_cell_in_part():
    y = np.array([10.0, 6.0, 4.0])
    weight = np.array([1.0, 1.0, 2.0])
    assert f.hits_at_area(y, y, weight, 0.25) == 10
    assert f.hits_at_area(y, y, weight, 0.375) == 13  # half of the second cell


def test_outlook_bands_and_changes():
    bands = f.outlook_bands(np.array([[1.0, 8, 13], [10.0, 10, 10]]), np.full((2, 3), 10.0))
    assert bands.tolist() == [[0, 0, 2], [1, 1, 1]]
    assert f.band_change_share(bands) == 1.0


def test_quarter_flags_only_a_clear_jump():
    history = np.full((20, 12), 30.0)
    observed = np.full(20, 30.0)
    observed[3] = 90
    flags = f.quarter_flags(history, observed, np.ones(20), np.array(["a"] * 20))
    assert flags.tolist() == [i == 3 for i in range(20)]


def test_simplest_challenger_unless_clearly_beaten():
    assert f.chosen_challenger({"C1": 100, "C2": 99, "C3": 101}) == "C1"
    assert f.chosen_challenger({"C1": 100, "C2": 99, "C3": 97}) == "C3"
    assert f.best_baseline({"B0": 5, "B1": 3, "B2": 2, "B3": 4, "B4": 6, "C1": 1}) == "B2"
