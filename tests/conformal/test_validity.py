"""EF2.6 (loi Beta de la couverture) et EF2.5 (MAPIE) sur données synthétiques."""

import numpy as np
import pytest

from transmobil.conformal.validity import (
    beta_reference,
    summarize_draws,
    validity_draws,
)


def synthetic(n=6000, seed=3):
    rng = np.random.default_rng(seed)
    x = rng.uniform(1, 3, n)
    y = 10 * x + rng.normal(0, 2 * x)
    q50 = 10 * x
    return y, q50 - 2.5 * x, q50 + 2.5 * x, q50


def test_beta_reference_matches_annex_e():
    ref = beta_reference(999, 0.10)  # l = floor(1000 * 0.1) = 100
    assert (ref["a"], ref["b"]) == (900.0, 100.0)
    assert ref["mean"] == pytest.approx(0.9)
    assert ref["sd"] == pytest.approx(np.sqrt(0.9 * 0.1 / 1001))


def test_beta_reference_rejects_too_small_calibration():
    with pytest.raises(ValueError):
        beta_reference(5, 0.10)


def test_validity_draws_follow_the_beta_law():
    y, lo, hi, _ = synthetic()
    cov = validity_draws(y, lo, hi, n_cal=500, n_draws=60, seed=1)
    s = summarize_draws(cov, 500, len(y) - 500, 0.10)
    assert len(cov) == 60 and np.all((cov > 0.8) & (cov < 1.0))
    assert s["observed_mean"] == pytest.approx(s["beta"]["mean"], abs=0.006)
    assert 0.5 < s["observed_sd"] / s["expected_sd_with_test_noise"] < 1.6


def test_validity_draws_are_reproducible_and_validated():
    y, lo, hi, _ = synthetic(800)
    a = validity_draws(y, lo, hi, n_cal=200, n_draws=5, seed=7)
    b = validity_draws(y, lo, hi, n_cal=200, n_draws=5, seed=7)
    assert np.array_equal(a, b)
    with pytest.raises(ValueError):
        validity_draws(y, lo, hi, n_cal=len(y))


def test_our_split_and_cqr_match_mapie():
    pytest.importorskip("mapie")
    from transmobil.conformal.validity import mapie_comparison

    y, lo, hi, q50 = synthetic()
    h = len(y) // 2
    res = mapie_comparison(y[:h], lo[:h], hi[:h], q50[:h], y[h:], lo[h:], hi[h:], q50[h:])
    for method in ("split", "cqr"):
        assert res[method]["gap_points"] < 0.5
