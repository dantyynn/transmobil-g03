"""Tests du simulateur (T05).

Reproductibilité, propriétés imposées, dérive et scénarios de stress."""

import numpy as np
import pandas as pd
import pytest

from transmobil.data import build_features
from transmobil.data.simulator import COLUMNS, Simulator, apply_scenarios, load_config

LINES = pd.DataFrame(
    {
        "line_id": ["L01", "L04", "L05", "L13"],
        "mode": ["brt", "bus", "bus", "minibus"],
        "n_stops": [6, 6, 6, 6],
        "length_km": [8.0, 9.0, 10.0, 7.0],
        "stop_sequence": [
            "S001 > S002 > S003 > S004 > S005 > S006",
            "S010 > S002 > S003 > S004 > S011 > S012",
            "S001 > S002 > S003 > S004 > S005 > S007",
            "S020 > S021 > S022 > S004 > S023 > S024",
        ],
    }
)


def make(scenarios=(), seed=1):
    cfg = apply_scenarios(load_config(), list(scenarios))
    cfg["seed"] = seed
    cfg["drift"] = {**cfg["drift"], "n_competitors": 2}
    return Simulator(cfg, LINES)


@pytest.fixture(scope="module")
def autumn():
    return make().simulate("2025-09-20", "2025-10-20")


def test_columns_and_volume(autumn):
    assert list(autumn.columns) == COLUMNS
    assert 700 * 31 < len(autumn) < 900 * 31
    assert autumn["trip_id"].is_unique and (autumn["duration_min"] > 0).all()


def test_same_seed_same_data():
    a = make(seed=5).simulate("2025-03-01", "2025-03-02")
    b = make(seed=5).simulate("2025-03-01", "2025-03-02")
    pd.testing.assert_frame_equal(a, b)


def test_arrival_is_departure_plus_duration_and_is_excluded(autumn):
    gap = (autumn["arrival_ts"] - autumn["departure_ts"]).dt.total_seconds() / 60
    assert np.allclose(gap, autumn["duration_min"], atol=1e-6)
    assert "arrival_ts" not in build_features(autumn).columns


def test_minibus_more_variable_than_brt(autumn):
    lpk = np.log(autumn["duration_min"] / autumn["distance_km"])
    sd = lpk.groupby(autumn["mode"]).std()
    assert sd["minibus"] > 1.5 * sd["brt"]


def test_heavy_right_tail(autumn):
    r = np.log(autumn["duration_min"])
    assert r.skew() > 0 or (
        autumn["duration_min"].quantile(0.99) / autumn["duration_min"].median() > 3
    )


def test_new_line_appears_only_after_drift_start(autumn):
    before = autumn[autumn["departure_ts"] < "2025-10-01"]
    after = autumn[autumn["departure_ts"] >= "2025-10-01"]
    assert "L16" not in set(before["line_id"]) and "L16" in set(after["line_id"])


def test_drift_makes_competitors_faster():
    sim = make()
    comp = sim.competitors
    with_drift = sim.simulate("2025-10-01", "2025-10-20")
    no_drift = make(["sans_derive"]).simulate("2025-10-01", "2025-10-20")

    def speed(df):
        d = df[df["line_id"].isin(comp)]
        return np.exp(np.log(d["duration_min"] / d["distance_km"]).median())

    assert 0.72 < speed(with_drift) / speed(no_drift) < 0.88


def test_rain_scenario_increases_missing_traffic():
    df = make(["pluie_extreme"]).simulate("2025-10-06", "2025-10-08")
    assert (df["weather"] == "forte_pluie").all()
    assert df["traffic_index"].isna().mean() > 0.25


def test_strike_reduces_volume():
    normal = make().simulate("2025-11-12", "2025-11-13")
    strike = make(["greve"]).simulate("2025-11-12", "2025-11-13")
    assert len(strike) < 0.75 * len(normal)
