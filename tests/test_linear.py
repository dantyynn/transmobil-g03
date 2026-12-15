"""Tests de la régression quantile linéaire (T10)."""

import numpy as np
import pandas as pd

from transmobil.quantile import LinearQuantile
from transmobil.quantile.linear import irls_quantreg


def test_irls_recovers_known_line():
    rng = np.random.default_rng(0)
    x = rng.uniform(0, 10, 5000)
    y = 3 + 2 * x + rng.normal(0, 1, 5000)  # bruit symétrique : médiane = la droite
    X = np.column_stack([np.ones_like(x), x])
    beta = irls_quantreg(X, y, 0.5)
    assert abs(beta[0] - 3) < 0.15 and abs(beta[1] - 2) < 0.03


def test_irls_higher_quantile_is_higher():
    rng = np.random.default_rng(1)
    x = rng.uniform(0, 10, 3000)
    y = 3 + 2 * x + rng.normal(0, 1, 3000)
    X = np.column_stack([np.ones_like(x), x])
    assert irls_quantreg(X, y, 0.9)[0] > irls_quantreg(X, y, 0.1)[0]


def fake_trips(n=600):
    rng = np.random.default_rng(2)
    ts = pd.Timestamp("2025-01-01 05:00") + pd.to_timedelta(
        rng.integers(0, 150 * 24 * 60, n), unit="m"
    )
    lines = rng.choice(["L01", "L05", "L13"], n)
    mode = pd.Series(lines).map({"L01": "brt", "L05": "bus", "L13": "minibus"}).to_numpy()
    dist = rng.uniform(1, 10, n)
    return pd.DataFrame(
        {
            "line_id": lines,
            "mode": mode,
            "departure_ts": ts,
            "weather": rng.choice(["sec", "pluie_legere", "forte_pluie"], n, p=[0.8, 0.1, 0.1]),
            "event": rng.choice(
                ["aucun", "marche", "match", "fete_religieuse"], n, p=[0.8, 0.1, 0.08, 0.02]
            ),
            "traffic_index": np.where(rng.random(n) < 0.06, np.nan, rng.random(n)),
            "distance_km": dist,
            "n_stops": (dist * 1.2).astype(int) + 1,
            "driver_experience_y": rng.uniform(0, 20, n),
            "vehicle_age_y": rng.uniform(0, 18, n),
            "duration_min": dist * rng.lognormal(1.7, 0.4, n),
        }
    )


def test_predict_shape_and_positive():
    df = fake_trips()
    model = LinearQuantile(quantiles=[0.1, 0.9], backend="numpy").fit(df)
    P = model.predict(df)
    assert P.shape == (len(df), 2)
    assert (P.to_numpy() > 0).all()  # exp() de la sortie : toujours positif


def test_upper_quantile_above_lower_on_average():
    df = fake_trips()
    P = LinearQuantile(quantiles=[0.1, 0.9], backend="numpy").fit(df).predict(df)
    assert (P[0.9] > P[0.1]).mean() > 0.95
