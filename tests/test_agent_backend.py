"""Pont agent -> API (`ApiBackend`) et routes des outils get_conditions / latest_departure."""

from datetime import UTC, datetime

import pandas as pd
import pytest

from test_api import api_dir, client  # noqa: F401  (fixtures : API sur un petit réseau factice)
from transmobil.api.agent_backend import ApiBackend, ToolError

DEP = datetime(2025, 9, 15, 7, 30, tzinfo=UTC)
ARR = datetime(2025, 9, 15, 8, 30, tzinfo=UTC)


@pytest.fixture
def backend(client):  # noqa: F811
    return ApiBackend(client)


def test_resolve_stop_statuses(backend):
    assert backend.resolve_stop("petersen")["status"] == "resolved"
    assert backend.resolve_stop("Médina")["candidates"][0]["stop_id"] == "S003"  # accents
    assert backend.resolve_stop("Pikinne")["status"] == "resolved"  # faute de frappe
    assert backend.resolve_stop("P")["status"] == "ambiguous"  # Plateau, Petersen, Pikine...
    assert backend.resolve_stop("Tombouctou")["status"] == "not_found"


def test_get_conditions_comes_from_the_service(backend):
    c = backend.get_conditions(DEP)
    assert set(c) == {"weather", "event", "traffic_index", "source"}
    assert c["weather"] in {"sec", "pluie_legere", "forte_pluie"}


def test_predict_explain_feedback_chain(backend):
    p = backend.predict_trip("Plateau", "Parcelles", DEP, 0.9)
    assert p["lower_bound_min"] <= p["q50_min"] <= p["upper_bound_min"]
    e = backend.explain_prediction(p["prediction_id"])
    assert len(e["main_factors"]) == 5
    f = backend.report_feedback(p["prediction_id"], p["q50_min"])
    assert f["status"] == "recorded" and f["covered"] is True


def test_compare_routes_ranked_by_upper_bound(backend):
    routes = backend.compare_routes("S001", "S004", DEP)["routes"]
    uppers = [r["upper_bound_min"] for r in routes]
    assert uppers == sorted(uppers) and [r["rank"] for r in routes] == list(
        range(1, len(routes) + 1)
    )


def test_latest_departure_needs_an_origin(client):  # noqa: F811
    with pytest.raises(ToolError, match="origin_stop manquant"):
        ApiBackend(client).latest_departure("Parcelles", ARR, 0.05)


def test_latest_departure_arrives_in_time_and_lower_risk_leaves_earlier(backend):
    backend.predict_trip("Plateau", "Parcelles", DEP, 0.9)  # fixe l'arrêt de départ
    r05 = backend.latest_departure("Parcelles", ARR, 0.05)
    r01 = backend.latest_departure("Parcelles", ARR, 0.01)
    for r in (r05, r01):
        dep = pd.Timestamp(r["latest_departure_ts"])
        assert dep + pd.Timedelta(minutes=r["predicted_duration_min"]) <= pd.Timestamp(
            "2025-09-15 08:30"
        )
    assert pd.Timestamp(r01["latest_departure_ts"]) <= pd.Timestamp(r05["latest_departure_ts"])
    assert r05["selected_quantile"] == 0.95


def test_service_errors_become_tool_errors(backend):
    with pytest.raises(ToolError, match="404"):
        backend.explain_prediction("inconnu12345")
    with pytest.raises(ToolError, match="introuvable"):
        backend.predict_trip("Tombouctou", "Parcelles", DEP, 0.9)
    with pytest.raises(ToolError, match="confidence_level"):
        backend.predict_trip("Plateau", "Parcelles", DEP, 0.999)


def test_durations_are_whole_minutes_and_interval_is_not_narrowed():
    from transmobil.api.agent_backend import _minutes

    m = _minutes(1.21, 2.52, 4.37)
    assert m == {"q50_min": 3, "lower_bound_min": 1, "upper_bound_min": 5}
    assert all(isinstance(v, int) for v in m.values())
