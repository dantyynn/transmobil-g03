"""Tests des métriques sur des cas calculés à la main (T09)."""

import numpy as np
import pytest

from transmobil.metrics import coverage, coverage_by_segment, mean_width, pinball, winkler


def test_coverage_basic():
    # 3 des 4 valeurs sont dans [10, 20]
    assert coverage([12, 15, 20, 25], [10] * 4, [20] * 4) == 0.75


def test_coverage_bounds_are_inclusive():
    assert coverage([10, 20], [10, 10], [20, 20]) == 1.0


def test_mean_width():
    assert mean_width([10, 20], [20, 50]) == 20.0  # largeurs 10 et 30


def test_winkler_inside_is_just_width():
    assert winkler([15], [10], [20], alpha=0.10) == 10.0


def test_winkler_above():
    # largeur 10 + (2/0.1) * (25-20) = 10 + 100
    assert winkler([25], [10], [20], alpha=0.10) == 110.0


def test_winkler_below():
    # largeur 10 + (2/0.1) * (10-7) = 10 + 60
    assert winkler([7], [10], [20], alpha=0.10) == 70.0


def test_pinball_underestimate_q95():
    # y=40, prédit 30, tau=0.95 : 0,95 * 10 = 9,5
    assert pinball([40], [30], 0.95) == pytest.approx(9.5)


def test_pinball_overestimate_q95():
    # y=40, prédit 50, tau=0.95 : 0,05 * 10 = 0,5
    assert pinball([40], [50], 0.95) == pytest.approx(0.5)


def test_pinball_median_is_half_absolute_error():
    assert pinball([10, 20], [12, 17], 0.5) == pytest.approx(0.5 * (2 + 3) / 2)


def test_coverage_by_segment():
    res = coverage_by_segment([5, 5, 50, 5], [0] * 4, [10] * 4, ["a", "a", "b", "b"])
    assert res["a"] == 1.0 and res["b"] == 0.5


def test_empty_interval_never_covers_has_zero_width_and_needs_a_centre():
    from transmobil.metrics import coverage, mean_width, winkler

    y, lo, hi = [5.0, 5.0], [np.nan, 4.0], [np.nan, 6.0]
    assert coverage(y, lo, hi) == 0.5
    assert mean_width(lo, hi) == 1.0  # (0 + 2) / 2
    with pytest.raises(ValueError, match="vide"):
        winkler(y, lo, hi, 0.10)
    # vide -> point 5 : largeur 0, y = 5 : pénalité nulle ; second : largeur 2
    assert winkler(y, lo, hi, 0.10, centre=[5.0, 5.0]) == 1.0


def test_metrics_reject_arrays_of_different_lengths():
    from transmobil.metrics import coverage

    with pytest.raises(ValueError):
        coverage([1.0, 2.0], [0.0], [3.0, 3.0])
