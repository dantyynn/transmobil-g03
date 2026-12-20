"""Ce que l'agent appelle réellement : l'API de la partie A (plus tard), ou un faux (tests)."""

from __future__ import annotations

import difflib
import unicodedata
from datetime import datetime, timedelta
from typing import Any, Protocol


class ToolError(Exception):
    """Erreur métier renvoyée au LLM comme résultat d'outil (arrêt inconnu, date passée...)."""


class Backend(Protocol):
    def resolve_stop(self, query: str) -> dict[str, Any]: ...

    def get_conditions(self, departure_ts: datetime) -> dict[str, Any]: ...

    def predict_trip(
        self, origin_stop: str, dest_stop: str, departure_ts: datetime, confidence_level: float
    ) -> dict[str, Any]: ...

    def compare_routes(
        self, origin_stop: str, dest_stop: str, departure_ts: datetime
    ) -> dict[str, Any]: ...

    def latest_departure(
        self,
        destination: str,
        desired_arrival_ts: datetime,
        accepted_risk: float,
        origin_stop: str | None = None,
    ) -> dict[str, Any]: ...

    def explain_prediction(self, trip_id: str) -> dict[str, Any]: ...

    def report_feedback(self, trip_id: str, actual_duration_min: float) -> dict[str, Any]: ...


def _norm(text: str) -> str:
    stripped = unicodedata.normalize("NFD", text.lower().strip())
    return "".join(c for c in stripped if unicodedata.category(c) != "Mn")


class FakeBackend:
    """Données fixes et déterministes. Les vrais chiffres viendront de l'API (partie A)."""

    STOPS = {
        "S001": "Place de l'Indépendance",
        "S002": "Gare Petersen",
        "S003": "Sandaga",
        "S010": "Parcelles",
        "S020": "Marché Kermel",
        "S021": "Marché Tilène",
    }

    def __init__(self) -> None:
        self.predictions: dict[str, dict[str, Any]] = {}
        self.feedback: list[tuple[str, float]] = []

    # -- arrêts ----------------------------------------------------------------------------
    def resolve_stop(self, query: str) -> dict[str, Any]:
        q = _norm(query)
        exact = [sid for sid, name in self.STOPS.items() if _norm(name) == q or sid.lower() == q]
        found = exact or [sid for sid, name in self.STOPS.items() if q in _norm(name)]
        candidates = [
            {
                "stop_id": sid,
                "stop_name": self.STOPS[sid],
                "similarity": round(
                    difflib.SequenceMatcher(None, q, _norm(self.STOPS[sid])).ratio(), 2
                ),
            }
            for sid in found
        ]
        status = (
            "not_found" if not candidates else "resolved" if len(candidates) == 1 else "ambiguous"
        )
        return {"status": status, "candidates": candidates}

    def _stop_id(self, name_or_id: str) -> str:
        res = self.resolve_stop(name_or_id)
        if res["status"] == "not_found":
            raise ToolError(f"Arrêt introuvable : « {name_or_id} ». Utilise resolve_stop.")
        if res["status"] == "ambiguous":
            names = ", ".join(c["stop_name"] for c in res["candidates"])
            raise ToolError(f"Arrêt ambigu : « {name_or_id} » ({names}). Demande à l'usager.")
        return str(res["candidates"][0]["stop_id"])

    # -- autres outils ---------------------------------------------------------------------
    def get_conditions(self, departure_ts: datetime) -> dict[str, Any]:
        return {"weather": "sec", "event": "aucun", "traffic_index": 0.4}

    def predict_trip(
        self, origin_stop: str, dest_stop: str, departure_ts: datetime, confidence_level: float
    ) -> dict[str, Any]:
        o, d = self._stop_id(origin_stop), self._stop_id(dest_stop)
        pid = f"pred-{len(self.predictions) + 1:04d}"
        result = {
            "prediction_id": pid,
            "q50_min": 35.0,
            "lower_bound_min": 28.0,
            "upper_bound_min": 52.0,
            "confidence_level": confidence_level,
            "method": "fake_cqr",
        }
        self.predictions[pid] = {**result, "origin": o, "dest": d}
        return result

    def compare_routes(
        self, origin_stop: str, dest_stop: str, departure_ts: datetime
    ) -> dict[str, Any]:
        self._stop_id(origin_stop)
        self._stop_id(dest_stop)
        return {
            "routes": [
                {
                    "route_id": "L01",
                    "q50_min": 35.0,
                    "lower_bound_min": 28.0,
                    "upper_bound_min": 52.0,
                    "rank": 1,
                },
                {
                    "route_id": "L07",
                    "q50_min": 33.0,
                    "lower_bound_min": 24.0,
                    "upper_bound_min": 61.0,
                    "rank": 2,
                },
            ]
        }

    def latest_departure(
        self,
        destination: str,
        desired_arrival_ts: datetime,
        accepted_risk: float,
        origin_stop: str | None = None,
    ) -> dict[str, Any]:
        if origin_stop is not None:
            self._stop_id(origin_stop)
        self._stop_id(destination)
        upper = 52.0
        return {
            "latest_departure_ts": (desired_arrival_ts - timedelta(minutes=upper)).isoformat(),
            "predicted_duration_min": upper,
            "selected_quantile": round(1 - accepted_risk, 2),
            "accepted_risk": accepted_risk,
        }

    def explain_prediction(self, trip_id: str) -> dict[str, Any]:
        if trip_id not in self.predictions:
            raise ToolError(f"Prédiction inconnue : {trip_id}.")
        factors = [
            {"feature": f"facteur_{i}", "contribution": round(5.0 - i, 1), "direction": "hausse"}
            for i in range(1, 6)
        ]
        return {"prediction_id": trip_id, "main_factors": factors}

    def report_feedback(self, trip_id: str, actual_duration_min: float) -> dict[str, Any]:
        if trip_id not in self.predictions:
            raise ToolError(f"Prédiction inconnue : {trip_id}.")
        self.feedback.append((trip_id, actual_duration_min))
        return {
            "status": "recorded",
            "trip_id": trip_id,
            "aci_updated": True,
            "message": "Retour enregistré.",
        }
