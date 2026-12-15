"""Test anti-fuite exigé par le cahier des charges (T07)."""

import pandas as pd
import pytest

from transmobil.data import FEATURE_COLUMNS, assert_no_leak, build_features


def fake_trips(n=50):
    ts = pd.date_range("2025-01-01 05:00", periods=n, freq="7min")
    return pd.DataFrame(
        {
            "trip_id": [f"T{i}" for i in range(n)],
            "line_id": "L01",
            "mode": "brt",
            "origin_stop": "S001",
            "dest_stop": "S002",
            "n_stops": 3,
            "distance_km": 2.5,
            "departure_ts": ts,
            "weather": "sec",
            "event": "aucun",
            "traffic_index": [0.4 if i % 10 else None for i in range(n)],
            "driver_experience_y": 5.0,
            "vehicle_age_y": 8.0,
            "duration_min": 20.0,
            "arrival_ts": ts + pd.Timedelta(minutes=20),
        }
    )


def test_arrival_ts_not_in_features():
    X = build_features(fake_trips())
    assert "arrival_ts" not in X.columns
    assert "duration_min" not in X.columns
    assert "arrival_ts" not in FEATURE_COLUMNS


def test_guard_fails_if_arrival_ts_is_used():
    # Ce test prouve que le garde-fou ÉCHOUE bien si quelqu'un utilise arrival_ts
    with pytest.raises(ValueError):
        assert_no_leak(FEATURE_COLUMNS + ["arrival_ts"])
