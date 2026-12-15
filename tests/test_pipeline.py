"""Test de bout en bout du pipeline train -> calibrate -> evaluate.

Sur de petites données factices (aucune donnée réelle nécessaire en CI)."""

import json

import numpy as np
import pandas as pd

from transmobil.data import temporal_split
from transmobil.pipeline import ModelConfig, Paths, calibrate, choose_gamma, evaluate, train

SCHEMA_INTERVALS = {"naive", "split", "cqr", "mondrian", "aci"}


def nine_months(n=3000):
    rng = np.random.default_rng(7)
    ts = pd.Timestamp("2025-01-01 05:00") + pd.to_timedelta(
        np.sort(rng.integers(0, 272 * 24 * 60, n)), unit="m"
    )
    lines = rng.choice(["L01", "L05", "L13"], n)
    mode = pd.Series(lines).map({"L01": "brt", "L05": "bus", "L13": "minibus"}).to_numpy()
    dist = rng.uniform(1, 10, n)
    return pd.DataFrame(
        {
            "trip_id": [f"T{i:06d}" for i in range(n)],
            "line_id": lines,
            "mode": mode,
            "departure_ts": ts,
            "origin_stop": rng.choice(["S001", "S002", "S003"], n),
            "dest_stop": rng.choice(["S004", "S005"], n),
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


def test_pipeline_end_to_end_writes_metrics_schema(tmp_path):
    paths = Paths(
        data_dir=tmp_path,
        models_dir=tmp_path / "models",
        metrics=tmp_path / "metrics.json",
        details=tmp_path / "details.json",
        lgbm_params=tmp_path / "absent.json",
        agent_eval=tmp_path / "absent2.json",
        sim_trips=tmp_path / "absent3.parquet",
    )
    split = temporal_split(nine_months())
    train(paths, ModelConfig.fast(), split=split)
    calib = calibrate(paths, split=split)
    assert calib["primary"] in {"quantreg", "lgbm", "qrf"}
    evaluate(paths, split=split, with_tests=False)

    m = json.loads(paths.metrics.read_text(encoding="utf-8"))
    assert m["alpha"] == 0.10 and len(m["team"]) == 2
    assert set(m["intervals"]) == SCHEMA_INTERVALS
    assert set(m["quantile_models"]) == {"quantreg", "lgbm", "third"}
    for name in ("quantreg", "lgbm"):
        assert m["quantile_models"][name]["crossing_rate_after"] == 0.0
    assert m["intervals"]["aci"]["gamma"] > 0
    assert 0.0 <= m["intervals"]["mondrian"]["worst_segment_coverage"] <= 1.0
    # le CQR doit rester proche de 0,90 même sur de petites données
    assert 0.75 <= m["intervals"]["cqr"]["coverage"] <= 1.0


def test_choose_gamma_prefers_smallest_winkler_among_valid():
    res = {
        0.01: {"rolling_7d_min_coverage": 0.90, "winkler": 30.0},
        0.02: {"rolling_7d_min_coverage": 0.89, "winkler": 25.0},
        0.05: {"rolling_7d_min_coverage": 0.80, "winkler": 10.0},
    }
    assert choose_gamma(res) == 0.02


def test_choose_gamma_falls_back_to_best_rolling_coverage():
    res = {
        0.01: {"rolling_7d_min_coverage": 0.80, "winkler": 30.0},
        0.02: {"rolling_7d_min_coverage": 0.85, "winkler": 40.0},
    }
    assert choose_gamma(res) == 0.02


def test_choose_gamma_prefers_rolling_coverage_when_winkler_is_tied():
    res = {
        0.001: {"rolling_7d_min_coverage": 0.893, "winkler": 46.21},
        0.01: {"rolling_7d_min_coverage": 0.899, "winkler": 46.40},
        0.05: {"rolling_7d_min_coverage": 0.900, "winkler": 47.70},  # > 1 % plus large
    }
    assert choose_gamma(res) == 0.01
