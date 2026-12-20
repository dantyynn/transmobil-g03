"""Registre des 7 outils : spécifications JSON, validation Pydantic, exécution (EF3.1)."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ValidationError

from transmobil.agent.backend import Backend, ToolError
from transmobil.agent.schemas import (
    CompareRoutesInput,
    ExplainPredictionInput,
    GetConditionsInput,
    LatestDepartureInput,
    PredictTripInput,
    ReportFeedbackInput,
    ResolveStopInput,
)

TOOLS: dict[str, tuple[type[BaseModel], str]] = {
    "resolve_stop": (
        ResolveStopInput,
        "Trouve les arrêts correspondant à un texte libre. Statut : resolved, ambiguous "
        "ou not_found. Si ambiguous, il faut poser une question à l'usager.",
    ),
    "get_conditions": (
        GetConditionsInput,
        "Météo, événement et indice de trafic (simulés) pour une date et heure avec fuseau.",
    ),
    "predict_trip": (
        PredictTripInput,
        "Prédit la durée d'un trajet : médiane et intervalle conforme au niveau de confiance "
        "demandé, avec un identifiant de prédiction. Outil par défaut pour « combien de temps », "
        "« j'arrive quand », « durée ».",
    ),
    "compare_routes": (
        CompareRoutesInput,
        "Compare 2 à 3 itinéraires entre deux arrêts déjà résolus, seulement quand l'usager "
        "demande quelle ligne ou quel itinéraire choisir. "
        "Exige departure_ts : date et heure futures au format ISO 8601 avec fuseau horaire. "
        "Si cette information manque, demande-la à l'usager ; ne l'invente jamais. "
        "Classe les itinéraires par borne haute de l'intervalle.",
    ),
    "latest_departure": (
        LatestDepartureInput,
        "Heure de départ maximale pour arriver à destination à l'heure souhaitée, avec un "
        "risque de retard accepté (0,05 = 5 %). Renseigne toujours origin_stop avec l'arrêt de "
        'départ cité par l\'usager (ex. « en partant de Pikine » -> origin_stop="Pikine").',
    ),
    "explain_prediction": (
        ExplainPredictionInput,
        "Les cinq facteurs principaux d'une prédiction déjà faite (identifiant de prédiction).",
    ),
    "report_feedback": (
        ReportFeedbackInput,
        "Enregistre la durée réelle d'un trajet prédit ; met à jour l'ACI.",
    ),
}

# Outil -> champ de date qui ne doit pas être dans le passé.
_FUTURE_FIELDS = {
    "get_conditions": "departure_ts",
    "predict_trip": "departure_ts",
    "compare_routes": "departure_ts",
    "latest_departure": "desired_arrival_ts",
}


def _utcnow() -> datetime:
    return datetime.now(UTC)


class ToolRegistry:
    def __init__(self, backend: Backend, clock: Callable[[], datetime] = _utcnow) -> None:
        self._backend = backend
        self._clock = clock

    def now(self) -> datetime:
        """Heure courante vue par l'agent (horloge fixe dans les tests et l'évaluation)."""
        return self._clock()

    def specs(self) -> list[dict[str, Any]]:
        return [
            {"name": name, "description": desc, "parameters": model.model_json_schema()}
            for name, (model, desc) in TOOLS.items()
        ]

    def validate(self, name: str, arguments: Any) -> tuple[BaseModel | None, str | None]:
        """Retourne (arguments validés, None) ou (None, message d'erreur pour le LLM)."""
        if name not in TOOLS:
            return None, f"Outil inconnu « {name} ». Outils valides : {', '.join(TOOLS)}."
        model = TOOLS[name][0]
        # Les schémas sont en mode strict : un datetime ne s'accepte qu'en JSON. On passe
        # donc toujours par model_validate_json, que le LLM envoie un dict ou une chaîne.
        raw = arguments if isinstance(arguments, str) else json.dumps(arguments, default=str)
        try:
            return model.model_validate_json(raw), None
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(str(p) for p in e['loc']) or 'arguments'} : {e['msg']}"
                for e in exc.errors()
            )
            return None, f"Arguments invalides pour « {name} » : {problems}. Corrige et réessaie."

    def execute(self, name: str, args: BaseModel) -> dict[str, Any]:
        """Exécute l'outil. Lève ToolError pour une erreur métier (renvoyée au LLM)."""
        field = _FUTURE_FIELDS.get(name)
        if field is not None:
            when = getattr(args, field)
            if when < self._clock():
                raise ToolError(f"La date demandée ({when.isoformat()}) est dans le passé.")
        handler = getattr(self._backend, name)
        result: dict[str, Any] = handler(**args.model_dump())
        return result
