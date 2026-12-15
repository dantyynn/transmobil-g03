"""Le découpage doit être temporel et sans chevauchement."""

import pandas as pd

from transmobil.data import temporal_split


def trips_9_months():
    ts = pd.date_range("2025-01-01", "2025-09-30", freq="6h")
    return pd.DataFrame({"departure_ts": ts, "x": range(len(ts))})


def test_split_months():
    train, calib, valid = temporal_split(trips_9_months())
    assert train["departure_ts"].dt.month.max() == 7
    assert set(calib["departure_ts"].dt.month) == {8}
    assert set(valid["departure_ts"].dt.month) == {9}


def test_split_is_chronological_and_disjoint():
    train, calib, valid = temporal_split(trips_9_months())
    assert train["departure_ts"].max() < calib["departure_ts"].min()
    assert calib["departure_ts"].max() < valid["departure_ts"].min()
    assert not (set(train.index) & set(calib.index))
    assert not (set(calib.index) & set(valid.index))
