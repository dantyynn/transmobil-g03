"""Pont entre l'agent LLM (étudiant B) et l'API (étudiant A).

`ApiBackend` implémente l'interface `transmobil.agent.backend.Backend` de B en appelant les
routes de l'API : l'agent n'obtient ainsi aucun chiffre qui ne vienne du service. Les formats de
sortie reprennent ceux de `FakeBackend` (tests de B). Une erreur HTTP (arrêt inconnu, date mal
formée, prédiction inconnue...) devient une `ToolError`, renvoyée au LLM pour qu'il se corrige
ou interroge l'usager.

`client` est tout objet qui expose `get(url, params=...)` et `post(url, json=...)` et renvoie
des réponses avec `status_code` et `json()` : `httpx.Client(base_url=...)` en production,
`fastapi.testclient.TestClient` en test ou dans le même processus que l'API (route /chat).
"""

from __future__ import annotations

import difflib
import math
import unicodedata
from datetime import UTC, datetime
from typing import Any

try:  # erreur métier définie par B ; repli tant que l'agent n'est pas fusionné
    from transmobil.agent.backend import ToolError
except ImportError:  # pragma: no cover

    class ToolError(Exception):  # type: ignore[no-redef]
        """Erreur métier renvoyée au LLM comme résultat d'outil."""


SIMILARITY_CUTOFF = 0.75  # fautes de frappe : « Petrsen » -> « Gare Petersen »


def _norm(text: str) -> str:
    stripped = unicodedata.normalize("NFD", text.lower().strip())
    return "".join(c for c in stripped if unicodedata.category(c) != "Mn")


def _local_iso(ts: datetime) -> str:
    """Heure de Dakar (UTC+0, sans heure d'été) sans fuseau, format attendu par l'API."""
    if ts.tzinfo is not None:
        ts = ts.astimezone(UTC).replace(tzinfo=None)
    return ts.isoformat()


def _minutes(lower: float, q50: float, upper: float) -> dict[str, int]:
    """Durées en minutes entières pour l'agent : un petit modèle lit « 2,52 min » comme
    « 2 min 52 s ». Borne basse vers le bas, borne haute vers le haut : l'intervalle annoncé
    contient l'intervalle calculé, la couverture garantie est conservée."""
    return {
        "q50_min": round(q50),
        "lower_bound_min": math.floor(lower),
        "upper_bound_min": math.ceil(upper),
    }


class ApiBackend:
    def __init__(self, client: Any):
        self.client = client
        self._stops: list[dict] | None = None
        self.last_origin: str | None = None  # pour latest_departure (voir plus bas)

    # -- appels HTTP -----------------------------------------------------------------------
    def _call(self, method: str, url: str, **kwargs) -> Any:
        r = getattr(self.client, method)(url, **kwargs)
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail", r.text)
            except ValueError:
                detail = r.text
            if isinstance(detail, list):  # erreurs de validation Pydantic
                detail = "; ".join(str(d.get("msg", d)) for d in detail)
            raise ToolError(f"Erreur du service ({r.status_code}) : {detail}")
        return r.json()

    # -- arrêts ----------------------------------------------------------------------------
    def stops(self) -> list[dict]:
        if self._stops is None:
            self._stops = self._call("get", "/stops")
        return self._stops

    def resolve_stop(self, query: str) -> dict[str, Any]:
        q = _norm(query)
        stops = self.stops()
        found = [s for s in stops if _norm(s["stop_name"]) == q or s["stop_id"].lower() == q]
        if not found:
            found = [s for s in stops if q and q in _norm(s["stop_name"])]
        if not found:
            names = {_norm(s["stop_name"]): s for s in stops}
            close = difflib.get_close_matches(q, names, n=3, cutoff=SIMILARITY_CUTOFF)
            found = [names[c] for c in close]
        candidates = [
            {
                "stop_id": s["stop_id"],
                "stop_name": s["stop_name"],
                "similarity": round(
                    difflib.SequenceMatcher(None, q, _norm(s["stop_name"])).ratio(), 2
                ),
            }
            for s in found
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

    # -- outils ----------------------------------------------------------------------------
    def get_conditions(self, departure_ts: datetime) -> dict[str, Any]:
        c = self._call("get", "/conditions", params={"departure_ts": _local_iso(departure_ts)})
        return {k: c[k] for k in ("weather", "event", "traffic_index", "source")}

    def predict_trip(
        self, origin_stop: str, dest_stop: str, departure_ts: datetime, confidence_level: float
    ) -> dict[str, Any]:
        if not 0.5 <= confidence_level <= 0.99:
            raise ToolError("confidence_level doit être compris entre 0,50 et 0,99.")
        o, d = self._stop_id(origin_stop), self._stop_id(dest_stop)
        p = self._call(
            "post",
            "/predict",
            json={
                "origin_stop": o,
                "dest_stop": d,
                "departure_ts": _local_iso(departure_ts),
                "confidence": confidence_level,
            },
        )
        self.last_origin = o
        return {
            "prediction_id": p["prediction_id"],
            **_minutes(p["lower"], p["q50"], p["upper"]),
            "confidence_level": p["confidence"],
            "method": p["method"],
            "line_id": p["line_id"],
            "empty_interval": p.get("empty_interval", False),
        }

    def compare_routes(
        self, origin_stop: str, dest_stop: str, departure_ts: datetime
    ) -> dict[str, Any]:
        o, d = self._stop_id(origin_stop), self._stop_id(dest_stop)
        preds = self._call(
            "post",
            "/routes",
            json={"origin_stop": o, "dest_stop": d, "departure_ts": _local_iso(departure_ts)},
        )
        self.last_origin = o
        return {
            "routes": [
                {
                    "route_id": p["line_id"],
                    "mode": p["mode"],
                    "prediction_id": p["prediction_id"],
                    **_minutes(p["lower"], p["q50"], p["upper"]),
                    "rank": i,
                }
                for i, p in enumerate(preds, start=1)
            ]
        }

    def latest_departure(
        self,
        destination: str,
        desired_arrival_ts: datetime,
        accepted_risk: float,
        origin_stop: str | None = None,
    ) -> dict[str, Any]:
        """Le contrat de l'outil ne prévoit pas d'arrêt de départ : on prend `origin_stop` s'il
        est fourni, sinon le dernier arrêt de départ de la conversation."""
        origin = self._stop_id(origin_stop) if origin_stop else self.last_origin
        if origin is None:
            raise ToolError(
                "origin_stop manquant. Si l'usager a déjà donné son arrêt de départ dans la "
                "conversation, rappelle latest_departure avec origin_stop égal à cet arrêt. "
                "Sinon seulement, demande-lui d'où il part."
            )
        if not 0.005 <= accepted_risk <= 0.25:
            raise ToolError("accepted_risk doit être compris entre 0,005 et 0,25.")
        r = self._call(
            "post",
            "/latest_departure",
            json={
                "origin_stop": origin,
                "dest_stop": self._stop_id(destination),
                "desired_arrival_ts": _local_iso(desired_arrival_ts),
                "accepted_risk": accepted_risk,
            },
        )
        return {
            "latest_departure_ts": r["latest_departure_ts"],
            "predicted_duration_min": math.ceil(r["predicted_duration_min"]),
            "selected_quantile": r["selected_quantile"],
            "accepted_risk": r["accepted_risk"],
            "line_id": r["line_id"],
            "prediction_id": r["prediction_id"],
        }

    def explain_prediction(self, trip_id: str) -> dict[str, Any]:
        e = self._call("get", f"/explain/{trip_id}")
        return {
            "prediction_id": e["prediction_id"],
            "q50_min": round(e["q50"]),
            "main_factors": [
                {
                    "feature": f["facteur"],
                    "contribution": f["effet_pct"],
                    "direction": "hausse" if f["sens"] == "allonge" else "baisse",
                }
                for f in e["factors"]
            ],
            "unit": "effet en % sur la durée médiane, par rapport à un trajet moyen",
        }

    def report_feedback(self, trip_id: str, actual_duration_min: float) -> dict[str, Any]:
        f = self._call(
            "post",
            "/feedback",
            json={"prediction_id": trip_id, "actual_duration_min": actual_duration_min},
        )
        return {
            "status": "recorded",
            "trip_id": trip_id,
            "aci_updated": True,
            "covered": f["covered"],
            "alpha_t": f["alpha_t"],
            "message": f["message"],
        }
