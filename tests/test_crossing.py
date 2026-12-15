"""Tests du croisement des quantiles (T13), sur des cas calculés à la main."""

import numpy as np
import pandas as pd
import pytest

from transmobil.metrics import pinball
from transmobil.quantile import crossing_rate, sort_quantiles

TAUS = [0.1, 0.5, 0.9]


def frame(rows):
    return pd.DataFrame(rows, columns=TAUS)


def test_crossing_rate_counts_rows_with_a_violation():
    P = frame([[1, 2, 3], [1, 3, 2], [5, 4, 6], [1, 1, 1]])
    assert crossing_rate(P) == 0.5  # lignes 2 et 3 à l'envers ; 4 (égalité) est correcte


def test_sort_removes_all_crossings():
    P = frame([[3, 2, 1], [1, 3, 2], [2, 1, 3]])
    assert crossing_rate(P) == 1.0
    assert crossing_rate(sort_quantiles(P)) == 0.0


def test_sort_leaves_correct_rows_unchanged():
    P = frame([[1, 2, 3], [4, 5, 6]])
    assert np.array_equal(sort_quantiles(P).to_numpy(), P.to_numpy())


def test_sort_keeps_same_values_per_row():
    P = frame([[9, 2, 5], [1, 8, 3]])
    assert np.array_equal(sort_quantiles(P).sum(axis=1), P.sum(axis=1))


def test_sort_never_increases_pinball():
    # y = 15 ; modèle q10 = 20 et q90 = 10 (croisés).
    # Avant : 4,5 + 4,5 = 9 ; après tri : 0,5 + 0,5 = 1
    P = pd.DataFrame({0.1: [20.0], 0.9: [10.0]})
    S = sort_quantiles(P)
    before = sum(pinball([15], P[t], t) for t in P.columns)
    after = sum(pinball([15], S[t], t) for t in S.columns)
    assert before == pytest.approx(9.0)
    assert after == pytest.approx(1.0)
    assert after <= before
