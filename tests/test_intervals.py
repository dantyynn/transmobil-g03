"""Tests du pont modèles quantiles <-> calibration conforme (transmobil.intervals)."""

import numpy as np
import pandas as pd
import pytest

from transmobil.conformal import calibrate_cqr, calibrate_mondrian_cqr
from transmobil.data.segments import make_segments, segment_labels
from transmobil.intervals import (
    aci_stream,
    correction_at,
    cqr_bounds,
    mondrian_bounds,
    split_bounds,
)
from transmobil.metrics import coverage, rolling_coverage


def test_split_is_cqr_on_median_with_absolute_residuals():
    y = [10.0, 12.0, 8.0, 15.0, 11.0]
    q50 = [11.0, 11.0, 11.0, 11.0, 11.0]
    cal = calibrate_cqr(y, q50, q50, alpha=0.2)
    assert sorted(cal.scores) == sorted(abs(a - b) for a, b in zip(y, q50, strict=True))
    lo, hi = split_bounds(cal, np.array([20.0]))
    assert hi[0] - 20.0 == 20.0 - lo[0] == cal.correction  # largeur constante autour de q50


def test_lower_bound_never_negative():
    cal = calibrate_cqr([1.0, 30.0, 2.0], [5.0, 5.0, 5.0], [6.0, 6.0, 6.0], alpha=0.5)
    lo, hi = cqr_bounds(cal, [1.0], [2.0])
    assert lo[0] == 0.0 and hi[0] > 2.0


def test_correction_at_matches_finite_sample_rank():
    scores = np.arange(1.0, 11.0)  # 1..10
    assert correction_at(scores, 0.10) == 10.0  # rang ceil(11 x 0,9) = 10
    assert correction_at(scores, 0.30) == 8.0  # rang ceil(11 x 0,7) = 8
    assert correction_at(scores, 0.001) == np.inf  # rang 11 > n : +inf, comme calibrate_cqr


def test_aci_widens_after_a_drift():
    rng = np.random.default_rng(0)
    n_cal, n = 500, 2000
    y_cal = rng.normal(0, 1, n_cal) + 50
    cal = calibrate_cqr(y_cal.tolist(), [48.4] * n_cal, [51.6] * n_cal, alpha=0.1)
    y = np.concatenate([rng.normal(0, 1, n // 2), rng.normal(0, 2, n // 2)]) + 50  # dérive
    lo, hi = np.full(n, 48.4), np.full(n, 51.6)
    a_lo, a_hi, alphas = aci_stream(y, lo, hi, cal, alpha=0.1, gamma=0.02)
    assert alphas[-1] < 0.1  # trop de ratés -> alpha_t baisse
    assert (a_hi - a_lo)[-100:].mean() > (a_hi - a_lo)[:100].mean()  # l'intervalle s'élargit
    # Variance x4 : l'ACI ne peut pas élargir au-delà des scores d'août (alpha_t >= min_alpha),
    # mais il fait nettement mieux que la CQR statique.
    s_lo, s_hi = cqr_bounds(cal, lo, hi)
    h = n // 2
    assert coverage(y[h:], a_lo[h:], a_hi[h:]) > coverage(y[h:], s_lo[h:], s_hi[h:]) + 0.2


def test_mondrian_bounds_use_group_correction():
    y = [10.0] * 300 + [30.0] * 300
    lo, hi = [9.0] * 600, [11.0] * 600
    groups = ["a"] * 300 + ["b"] * 300
    cal = calibrate_mondrian_cqr(y, lo, hi, groups, alpha=0.1, min_group_size=200)
    m_lo, m_hi = mondrian_bounds(cal, [9.0, 9.0], [11.0, 11.0], ["a", "b"])
    assert m_hi[1] > m_hi[0]  # le groupe b (gros écarts) est élargi davantage


def test_segments_labels():
    df = pd.DataFrame(
        {
            "mode": ["bus", "brt"],
            "weather": ["sec", "forte_pluie"],
            "departure_ts": pd.to_datetime(["2025-01-02 08:10", "2025-01-02 13:00"]),
        }
    )
    assert list(segment_labels(df)) == ["bus|pointe|sec", "brt|creuse|forte_pluie"]
    assert list(make_segments(df)["peak"]) == ["pointe", "creuse"]


def test_rolling_coverage_window():
    ts = pd.date_range("2025-01-01", periods=10, freq="D")
    y = np.ones(10)
    lo = np.where(np.arange(10) < 5, 0.0, 2.0)  # couvert les 5 premiers jours seulement
    r = rolling_coverage(y, lo, np.full(10, 3.0), ts, window_days=5)
    assert r.iloc[0] == 1.0 and r.iloc[-1] == 0.0


def _cal_tres_large():
    """Calibration dont tous les scores valent -50 : la correction réduit l'intervalle de 50 min
    de chaque côté, donc tout intervalle de moins de 100 min devient vide."""
    return calibrate_cqr([50.0] * 20, [0.0] * 20, [100.0] * 20, alpha=0.1)


def test_empty_interval_is_nan_never_the_midpoint():
    lo, hi = cqr_bounds(_cal_tres_large(), [49.0], [51.0])
    assert np.isnan(lo[0]) and np.isnan(hi[0])
    assert coverage([50.0], lo, hi) == 0.0  # 50 = milieu exact : toujours un échec


def test_aci_counts_empty_interval_as_a_miss():
    n = 5
    y = np.full(n, 50.0)  # chaque durée tombe pile sur le milieu de [49, 51]
    a_lo, a_hi, alphas = aci_stream(y, np.full(n, 49.0), np.full(n, 51.0), _cal_tres_large())
    assert np.isnan(a_lo).all() and np.isnan(a_hi).all()
    assert (np.diff(alphas) < 0).all()  # chaque échec fait baisser alpha_t


def test_aci_stream_rejects_unsorted_stream_and_bad_lengths():
    cal = calibrate_cqr([1.0, 2.0, 3.0], [0.0] * 3, [4.0] * 3, alpha=0.5)
    ts = pd.to_datetime(["2025-10-02", "2025-10-01"])
    with pytest.raises(ValueError, match="chronologique"):
        aci_stream([1.0, 2.0], [0.0, 0.0], [4.0, 4.0], cal, timestamps=ts)
    with pytest.raises(ValueError, match="Longueurs"):
        aci_stream([1.0, 2.0], [0.0], [4.0, 4.0], cal)
