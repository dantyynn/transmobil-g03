"""Tests httpx des routes de l'API (T20), sur un petit réseau et de petits modèles factices."""

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from test_pipeline import nine_months
from transmobil.api.app import create_app
from transmobil.data import temporal_split
from transmobil.pipeline import ModelConfig, Paths, calibrate, train

LINES = pd.DataFrame(
    {
        "line_id": ["L01", "L05", "L13"],
        "mode": ["brt", "bus", "minibus"],
        "n_stops": [5, 5, 5],
        "length_km": [8.0, 9.0, 10.0],
        "stop_sequence": [
            "S001 > S002 > S003 > S004 > S005",
            "S005 > S003 > S001 > S004 > S002",
            "S002 > S004 > S001 > S005 > S003",
        ],
    }
)
STOPS = pd.DataFrame(
    {
        "stop_id": [f"S00{i}" for i in range(1, 6)],
        "stop_name": ["Plateau", "Petersen", "Medina", "Parcelles", "Pikine"],
        "commune": ["Plateau"] * 5,
        "lat": [14.6] * 5,
        "lon": [-17.4] * 5,
    }
)


@pytest.fixture(scope="module")
def api_dir(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("api")
    LINES.to_csv(tmp / "lines.csv", index=False)
    STOPS.to_csv(tmp / "stops.csv", index=False)
    trips = nine_months()
    paths = Paths(
        data_dir=tmp,
        models_dir=tmp / "models",
        lgbm_params=tmp / "absent.json",
        sim_trips=tmp / "absent.parquet",
    )
    split = temporal_split(trips)
    train(paths, ModelConfig.fast(), split=split)
    calibrate(paths, split=split)
    return tmp, trips


@pytest.fixture(scope="module")
def client(api_dir):
    tmp, trips = api_dir
    app = create_app(models_dir=tmp / "models", data_dir=tmp, db_path=tmp / "t.db", trips=trips)
    return TestClient(app)


BODY = {"origin_stop": "S001", "dest_stop": "S004", "departure_ts": "2025-09-15T07:30:00"}


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_predict_returns_ordered_interval(client):
    r = client.post("/predict", json=BODY)
    assert r.status_code == 200, r.text
    p = r.json()
    assert 0 <= p["lower"] <= p["q50"] <= p["upper"]
    assert p["q05"] <= p["q50"] <= p["q95"]
    assert p["method"] == "cqr+aci" and len(p["prediction_id"]) == 12


def test_higher_confidence_gives_wider_interval(client):
    w = {}
    for c in (0.80, 0.95):
        p = client.post("/predict", json={**BODY, "confidence": c, "line_id": "L01"}).json()
        w[c] = p["upper"] - p["lower"]
    assert w[0.95] > w[0.80]


def test_predict_unknown_stop_is_404(client):
    assert client.post("/predict", json={**BODY, "origin_stop": "S999"}).status_code == 404


def test_predict_invalid_input_is_422(client):
    assert client.post("/predict", json={**BODY, "confidence": 1.5}).status_code == 422
    assert client.post("/predict", json={**BODY, "weather": "neige"}).status_code == 422
    assert client.post("/predict", json={**BODY, "line_id": "L13x"}).status_code == 422


def test_routes_sorted_by_upper_bound(client):
    r = client.post("/routes", json=BODY)
    assert r.status_code == 200
    uppers = [p["upper"] for p in r.json()]
    assert 1 <= len(uppers) <= 3 and uppers == sorted(uppers)


def test_feedback_updates_aci_and_rejects_duplicates(client):
    p = client.post("/predict", json=BODY).json()
    a0 = client.get("/health").json()["alpha_t"]
    r = client.post(
        "/feedback",
        json={"prediction_id": p["prediction_id"], "actual_duration_min": p["upper"] + 50},
    )
    assert r.status_code == 200 and r.json()["covered"] is False
    assert r.json()["alpha_t"] < a0  # raté -> alpha_t baisse -> on élargit
    dup = client.post(
        "/feedback", json={"prediction_id": p["prediction_id"], "actual_duration_min": 10}
    )
    assert dup.status_code == 409
    assert (
        client.post(
            "/feedback", json={"prediction_id": "inconnu123", "actual_duration_min": 10}
        ).status_code
        == 404
    )


def test_coverage_reports_feedback(client):
    for _ in range(3):
        p = client.post("/predict", json=BODY).json()
        client.post(
            "/feedback", json={"prediction_id": p["prediction_id"], "actual_duration_min": p["q50"]}
        )
    c = client.get("/coverage", params={"min_count": 1}).json()
    assert c["n"] >= 4 and 0 <= c["coverage"] <= 1
    assert isinstance(c["alerts"], list)


def test_chat_without_llm_provider_is_503(client):
    r = client.post("/chat", json={"message": "Bonjour"})
    assert r.status_code == 503 and "fournisseur" in r.json()["detail"].lower()


def test_explain_returns_five_factors(client):
    p = client.post("/predict", json={**BODY, "weather": "forte_pluie"}).json()
    r = client.get(f"/explain/{p['prediction_id']}")
    assert r.status_code == 200, r.text
    factors = r.json()["factors"]
    assert len(factors) == 5 and all({"facteur", "effet_pct", "sens"} <= set(f) for f in factors)
    assert client.get("/explain/inconnu123").status_code == 404


def test_stops_and_coverage_series_by_group(client):
    assert len(client.get("/stops").json()) == 5
    for by in ("mode", "peak", "weather", "segment"):
        c = client.get("/coverage", params={"by": by, "min_count": 1, "window_days": 1}).json()
        assert c["by"] == by and isinstance(c["series"], dict)
    assert client.get("/coverage", params={"by": "ligne"}).status_code == 422


def test_network_geography(client):
    net = client.get("/network").json()
    assert len(net["stops"]) == 5 and net["stops"][0]["lat"] == 14.6
    assert all(line["stops"] and line["mode"] for line in net["lines"])


def test_journeys_direct_and_with_transfer(client):
    r = client.post("/journeys", json=BODY)
    assert r.status_code == 200, r.text
    js = r.json()
    assert [j["upper"] for j in js] == sorted(j["upper"] for j in js)
    kinds = {j["kind"] for j in js}
    assert "direct" in kinds
    for j in js:
        assert j["lower"] <= j["q50"] <= j["upper"]
        if j["kind"] == "correspondance":
            l1, l2 = j["legs"]
            assert j["leg_confidence"] == 0.95 and l1["confidence"] == 0.95
            assert l1["dest_stop"] == j["transfer_stop"] == l2["origin_stop"]
            assert j["upper"] == round(l1["upper"] + l2["upper"] + j["transfer_wait_min"], 2)
    assert client.post("/journeys", json={**BODY, "dest_stop": "S001"}).status_code == 422
    assert client.post("/journeys", json={**BODY, "dest_stop": "S999"}).status_code == 404


def test_journey_with_transfer_when_no_direct_line(api_dir, tmp_path):
    tmp, _ = api_dir
    STOPS.to_csv(tmp_path / "stops.csv", index=False)
    LINES.assign(stop_sequence=["S001 > S002 > S003", "S003 > S004 > S005", "S002 > S005"]).to_csv(
        tmp_path / "lines.csv", index=False
    )
    app = create_app(models_dir=tmp / "models", data_dir=tmp_path, db_path=tmp_path / "t.db")
    c = TestClient(app)
    js = c.post("/journeys", json={**BODY, "dest_stop": "S004"}).json()
    assert js and all(j["kind"] == "correspondance" for j in js)
    j = js[0]
    l1, l2 = j["legs"]
    assert (l1["line_id"], j["transfer_stop"], l2["line_id"]) == ("L01", "S003", "L05")
    assert l2["departure_ts"] > l1["departure_ts"]
    assert j["upper"] == round(l1["upper"] + l2["upper"] + j["transfer_wait_min"], 2)
    assert c.post("/predict", json={**BODY, "dest_stop": "S004"}).status_code == 422


def test_profile_and_aci_history(client):
    prof = client.post("/profile", json=BODY).json()
    pts = prof["points"]
    assert len(pts) == 35 and pts[0]["departure_ts"].endswith("05:00:00")
    assert all(p["lower"] <= p["q50"] <= p["upper"] for p in pts)
    hist = client.get("/aci_history").json()
    assert isinstance(hist, list)


def test_replay_feeds_api_and_tracks_static_interval(client):
    from transmobil.replay import replay

    stream = nine_months()
    stream = stream[stream["departure_ts"].dt.month == 9].head(60)
    res, daily, skipped = replay(stream, client, qhat_static=0.0, per_day=5)
    assert len(res) > 0 and skipped == 0
    assert {"aci_lower", "aci_upper", "static_lower", "static_upper", "alpha_t"} <= set(res.columns)
    assert len(daily) == stream["departure_ts"].dt.normalize().nunique()


def test_infinite_correction_is_422_not_silently_capped(client, monkeypatch):
    # 5 scores, alpha 0,10 : rang ceil(6 x 0,9) = 6 > 5 -> correction +inf
    monkeypatch.setattr(client.app.state.predictor, "sorted_scores", np.arange(5.0))
    r = client.post("/predict", json={**BODY, "confidence": 0.95})
    assert r.status_code == 422 and "infini" in r.json()["detail"]


def test_empty_interval_is_flagged_and_always_a_miss_for_aci(client, monkeypatch):
    monkeypatch.setattr(client.app.state.predictor, "sorted_scores", np.full(1000, -1000.0))
    p = client.post("/predict", json={**BODY, "confidence": 0.95}).json()
    assert p["empty_interval"] is True and p["lower"] == p["upper"]
    fb = client.post(
        "/feedback",
        json={"prediction_id": p["prediction_id"], "actual_duration_min": p["lower"]},
    ).json()
    assert fb["covered"] is False  # la durée tombe sur le point affiché, mais l'intervalle est vide


def test_old_database_gets_empty_interval_column(tmp_path):
    import sqlite3

    from transmobil.api.db import Database

    path = tmp_path / "ancienne.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE predictions (prediction_id TEXT PRIMARY KEY, lower REAL)")
    Database(path)
    with sqlite3.connect(path) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(predictions)")}
    assert "empty_interval" in cols
