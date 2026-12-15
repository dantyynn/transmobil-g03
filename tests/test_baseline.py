import numpy as np
import pandas as pd

from transmobil.quantile.baseline import Z_90, Baseline


def small_train():
    ts = pd.to_datetime(
        ["2025-01-01 07:00", "2025-01-02 07:00", "2025-01-01 12:00", "2025-01-02 12:00"]
    )
    return pd.DataFrame(
        {"line_id": "L01", "departure_ts": ts, "duration_min": [30.0, 40.0, 10.0, 20.0]}
    )


def test_cell_mean_prediction():
    b = Baseline().fit(small_train())
    point, _, _ = b.predict(small_train().iloc[[0]])
    assert point[0] == 35.0  # moyenne de L01 à 7h : (30 + 40) / 2


def test_interval_is_symmetric_with_global_sigma():
    b = Baseline().fit(small_train())
    point, lo, hi = b.predict(small_train())
    assert np.allclose(hi - point, Z_90 * b.sigma_)
    assert np.allclose(point - lo, Z_90 * b.sigma_)


def test_unseen_cell_falls_back_to_line_mean():
    b = Baseline().fit(small_train())
    new = pd.DataFrame({"line_id": ["L01"], "departure_ts": pd.to_datetime(["2025-03-01 18:00"])})
    point, _, _ = b.predict(new)
    assert point[0] == 25.0  # moyenne de la ligne
