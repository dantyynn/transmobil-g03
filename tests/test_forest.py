"""Tests de la forêt de quantiles (T12)."""

import numpy as np

from test_boosting import trips
from transmobil.quantile import ForestQuantile, crossing_rate


def small_forest():
    return ForestQuantile(n_estimators=10, min_samples_leaf=10, backend="sklearn", n_jobs=1)


def test_shape_and_positive():
    df = trips()
    P = small_forest().fit(df).predict(df)
    assert P.shape == (len(df), 7) and (P.to_numpy() > 0).all()


def test_quantiles_never_cross():
    df = trips()
    assert crossing_rate(small_forest().fit(df).predict(df)) == 0.0


def test_constant_target_gives_constant_quantiles():
    df = trips()
    df["duration_min"] = 20.0
    P = small_forest().fit(df).predict(df.head(20))
    assert np.allclose(P.to_numpy(), 20.0)


def test_unseen_category_does_not_crash():
    df = trips()
    m = small_forest().fit(df)
    new = df.head(5).copy()
    new["origin_stop"] = "S999"
    assert len(m.predict(new)) == 5
