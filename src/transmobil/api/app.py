"""API FastAPI (EF4.1) : /predict, /routes, /latest_departure, /conditions, /explain, /feedback,
/coverage, /chat, /health, /stops, /network.

Lancement :  uvicorn transmobil.api.app:create_app --factory --port 8000
Variables d'environnement : TRANSMOBIL_MODELS_DIR (models), TRANSMOBIL_DATA_DIR (data/raw),
TRANSMOBIL_DB (data/transmobil.db), TRANSMOBIL_LLM_PROVIDER (fournisseur de l'agent, lu par
`transmobil.agent.make_provider`), TRANSMOBIL_AGENT_TRACE (journal JSONL de l'agent).

L'agent LLM n'accède aux modèles qu'à travers cette API.
"""

from __future__ import annotations

import os
import threading
import uuid
from collections import OrderedDict
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Literal

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from transmobil.agent import Agent, LLMProvider, ToolRegistry
from transmobil.data import load_trips
from transmobil.metrics import rolling_rate
from transmobil.quantile.explain import Explainer

from .agent_backend import ApiBackend
from .db import Database
from .network import Network
from .predictor import CorrectionInfinie, Predictor

Weather = Literal["sec", "pluie_legere", "forte_pluie"]
Event = Literal["aucun", "marche", "match", "fete_religieuse"]
ALERT_THRESHOLD = 0.85
MAX_CHAT_SESSIONS = 100  # conversations gardées en mémoire ; la plus ancienne est oubliée


# ---------------------------------------------------------------------------------------------
# Schémas d'entrée / sortie (validés par Pydantic)
# ---------------------------------------------------------------------------------------------
class TripQuery(BaseModel):
    origin_stop: str = Field(..., pattern=r"^S\d{3}$", examples=["S080"])
    dest_stop: str = Field(..., pattern=r"^S\d{3}$", examples=["S001"])
    departure_ts: datetime = Field(..., examples=["2025-09-15T07:30:00"])
    confidence: float = Field(0.90, ge=0.50, le=0.99)
    weather: Weather | None = None
    event: Event | None = None
    traffic_index: float | None = Field(None, ge=0.0, le=1.0)


class LatestDepartureRequest(BaseModel):
    origin_stop: str = Field(..., pattern=r"^S\d{3}$", examples=["S080"])
    dest_stop: str = Field(..., pattern=r"^S\d{3}$", examples=["S001"])
    desired_arrival_ts: datetime = Field(..., examples=["2025-09-15T08:30:00"])
    accepted_risk: float = Field(0.05, ge=0.005, le=0.25)
    weather: Weather | None = None
    event: Event | None = None
    traffic_index: float | None = Field(None, ge=0.0, le=1.0)


class PredictRequest(TripQuery):
    line_id: str | None = Field(None, pattern=r"^L\d{2}$")


class Prediction(BaseModel):
    prediction_id: str
    origin_stop: str
    origin_name: str
    dest_stop: str
    dest_name: str
    line_id: str
    mode: str
    n_stops: int
    distance_km: float
    departure_ts: datetime
    weather: str
    event: str
    confidence: float
    q05: float
    q50: float
    q95: float
    lower: float
    upper: float
    empty_interval: bool = False
    method: str


class FeedbackRequest(BaseModel):
    prediction_id: str = Field(..., min_length=8, max_length=64)
    actual_duration_min: float = Field(..., gt=0, le=600)


class FeedbackResponse(BaseModel):
    prediction_id: str
    covered: bool
    alpha_t: float
    message: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str | None = None


class ChatResponse(BaseModel):
    session_id: str
    answer: str
    prediction_ids: list[str]  # traçabilité : prédictions faites pendant ce tour
    tool_calls: list[dict]  # outils appelés : nom, arguments, succès
    blocked_numbers: list[float]  # chiffres retirés par le garde-fou de B
    fallback_used: bool


def _provider_from_env() -> Callable[[], LLMProvider] | None:
    """Fournisseur de l'agent : `make_provider(nom)`, nom lu dans TRANSMOBIL_LLM_PROVIDER
    (claude ou ollama), après lecture du fichier .env local s'il existe."""
    from transmobil.agent import make_provider
    from transmobil.envfile import load_dotenv

    load_dotenv()
    name = os.getenv("TRANSMOBIL_LLM_PROVIDER")
    return lambda: make_provider(name)


# ---------------------------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------------------------
def create_app(
    models_dir: Path | None = None,
    data_dir: Path | None = None,
    db_path: Path | str | None = None,
    trips: pd.DataFrame | None = None,
    llm_provider: Callable[[], LLMProvider] | None = None,
    agent_clock: Callable[[], datetime] | None = None,
) -> FastAPI:
    models_dir = Path(models_dir or os.getenv("TRANSMOBIL_MODELS_DIR", "models"))
    data_dir = Path(data_dir or os.getenv("TRANSMOBIL_DATA_DIR", "data/raw"))
    db_path = db_path or os.getenv("TRANSMOBIL_DB", "data/transmobil.db")

    if trips is None:
        try:
            trips = load_trips(data_dir)
        except (FileNotFoundError, OSError):
            trips = None  # distances : repli sur la longueur moyenne des inter-arrêts
    network = Network(data_dir, trips)
    db = Database(db_path)
    state = db.aci_state()
    predictor = Predictor(models_dir, network, alpha_t=state["alpha_t"] if state else None)

    app = FastAPI(title="TransMobil SA — durées de trajet à 90 %", version="1.0")
    app.state.db, app.state.predictor, app.state.network = db, predictor, network

    # Explications SHAP (T21) : modèle principal s'il est explicable, sinon LightGBM.
    explainer = None
    if trips is not None:
        train_part = trips[trips["departure_ts"].dt.month <= 7]
        background = train_part.sample(min(20000, len(train_part)), random_state=0)
        for name in (predictor.primary, "lgbm"):
            try:
                explainer = Explainer(predictor.models[name], background)
                break
            except (TypeError, KeyError):
                continue

    def check_stops(q: TripQuery):
        for s in (q.origin_stop, q.dest_stop):
            if not network.has_stop(s):
                raise HTTPException(404, f"Arrêt inconnu : {s}")
        routes = network.routes(q.origin_stop, q.dest_stop)
        if not routes:
            raise HTTPException(422, f"Aucune ligne directe entre {q.origin_stop} et {q.dest_stop}")
        return routes

    def predict_and_store(q: TripQuery, routes) -> list[Prediction]:
        dep = pd.Timestamp(q.departure_ts).tz_localize(None)
        rows = pd.concat(
            [
                predictor.build_row(
                    q.origin_stop, q.dest_stop, dep, r, q.weather, q.event, q.traffic_index
                )
                for r in routes
            ],
            ignore_index=True,
        )
        try:
            res = predictor.predict_rows(rows, q.confidence)
        except CorrectionInfinie as exc:
            raise HTTPException(422, str(exc)) from exc
        out = []
        for (_, row), (_, r), route in zip(rows.iterrows(), res.iterrows(), routes, strict=True):
            rec = {
                "prediction_id": uuid.uuid4().hex[:12],
                "origin_stop": q.origin_stop,
                "dest_stop": q.dest_stop,
                "line_id": route.line_id,
                "mode": route.mode,
                "departure_ts": dep.isoformat(),
                "weather": row["weather"],
                "event": row["event"],
                "traffic_index": q.traffic_index,
                "confidence": q.confidence,
                "method": r["method"],
                "alpha_t": float(r["alpha_t"]),
                "segment": r["segment"],
                "empty_interval": bool(r["empty_interval"]),
                **{k: round(float(r[k]), 2) for k in ("q05", "q50", "q95", "lower", "upper")},
            }
            db.insert_prediction(rec)
            out.append(
                Prediction(
                    **rec,
                    origin_name=network.stop_name(q.origin_stop),
                    dest_name=network.stop_name(q.dest_stop),
                    n_stops=route.n_stops,
                    distance_km=route.distance_km,
                )
            )
        return out

    @app.get("/health")
    def health():
        st = db.aci_state()
        return {
            "status": "ok",
            "primary_model": predictor.primary,
            "alpha": predictor.alpha,
            "gamma": predictor.gamma,
            "alpha_t": predictor.alpha_t,
            "n_feedback": st["n_updates"] if st else 0,
        }

    @app.get("/stops")
    def stops():
        """Arrêts du réseau (formulaires du tableau de bord, outil resolve_stop)."""
        return [
            {"stop_id": sid, "stop_name": r["stop_name"], "commune": r["commune"]}
            for sid, r in network.stops.iterrows()
        ]

    @app.get("/network")
    def network_map():
        """Géographie du réseau (carte du tableau de bord) : arrêts géolocalisés et tracés."""
        has_xy = {"lat", "lon"} <= set(network.stops.columns)
        return {
            "stops": [
                {
                    "stop_id": sid,
                    "stop_name": r["stop_name"],
                    "commune": r["commune"],
                    "lat": float(r["lat"]) if has_xy else None,
                    "lon": float(r["lon"]) if has_xy else None,
                }
                for sid, r in network.stops.iterrows()
            ],
            "lines": [
                {
                    "line_id": lid,
                    "mode": str(network.lines.loc[lid, "mode"]),
                    "stops": seq,
                }
                for lid, seq in network.sequences.items()
            ],
        }

    @app.post("/predict", response_model=Prediction)
    def predict(q: PredictRequest):
        routes = check_stops(q)
        if q.line_id:
            routes = [r for r in routes if r.line_id == q.line_id]
            if not routes:
                raise HTTPException(422, f"La ligne {q.line_id} ne relie pas ces deux arrêts")
        return predict_and_store(q, routes[:1])[0]

    @app.get("/conditions")
    def conditions(departure_ts: datetime):
        """Météo, événement (calendrier) et indice de trafic médian (outil get_conditions)."""
        dep = pd.Timestamp(departure_ts)
        if dep.tzinfo is not None:  # Dakar = UTC+0
            dep = dep.tz_convert("UTC").tz_localize(None)
        return {"departure_ts": dep.isoformat(), **network.conditions(dep)}

    @app.post("/latest_departure")
    def latest_departure(q: LatestDepartureRequest):
        """Départ au plus tard pour arriver à l'heure avec un risque de retard `accepted_risk`
        (outil latest_departure).

        La durée retenue est la borne haute de l'intervalle conforme au niveau 1 - 2 x risque :
        le risque de la dépasser est d'environ `accepted_risk` (au plus 2 x `accepted_risk`,
        garantie de l'intervalle bilatéral). La durée dépend de l'heure de départ, inconnue :
        point fixe départ = arrivée - borne haute(départ), sur chaque ligne directe ; on garde
        le départ le plus tardif."""
        probe = TripQuery(
            origin_stop=q.origin_stop,
            dest_stop=q.dest_stop,
            departure_ts=q.desired_arrival_ts,
            weather=q.weather,
            event=q.event,
            traffic_index=q.traffic_index,
        )
        arrival = pd.Timestamp(q.desired_arrival_ts)
        if arrival.tzinfo is not None:
            arrival = arrival.tz_convert("UTC").tz_localize(None)
        confidence = round(1 - 2 * q.accepted_risk, 4)
        best = None
        for route in check_stops(probe):
            dep = arrival - pd.Timedelta(minutes=30)
            for _ in range(6):
                row = predictor.build_row(
                    q.origin_stop, q.dest_stop, dep, route, q.weather, q.event, q.traffic_index
                )
                try:
                    res = predictor.predict_rows(row, confidence).iloc[0]
                except CorrectionInfinie as exc:
                    raise HTTPException(422, str(exc)) from exc
                if res["empty_interval"]:
                    break
                new = (arrival - pd.Timedelta(minutes=float(res["upper"]))).floor("s")
                done = abs((new - dep).total_seconds()) < 30
                dep = new
                if done:
                    break
            if res["empty_interval"]:
                continue
            if best is None or dep > best[0]:
                best = (dep, route)
        if best is None:
            raise HTTPException(422, "Aucun intervalle exploitable pour ce trajet")
        dep, route = best
        trip = probe.model_copy(
            update={"departure_ts": dep.to_pydatetime(), "confidence": confidence}
        )
        pred = predict_and_store(trip, [route])[0]
        latest = min(dep, arrival - pd.Timedelta(minutes=pred.upper))
        return {
            "latest_departure_ts": latest.floor("min").isoformat(),
            "line_id": route.line_id,
            "mode": route.mode,
            "predicted_duration_min": pred.upper,
            "q50": pred.q50,
            "selected_quantile": round(1 - q.accepted_risk, 4),
            "confidence_used": confidence,
            "accepted_risk": q.accepted_risk,
            "prediction_id": pred.prediction_id,
        }

    @app.post("/routes", response_model=list[Prediction])
    def routes(q: TripQuery):
        """Lignes directes classées par borne haute (la promesse la plus sûre d'abord)."""
        preds = predict_and_store(q, check_stops(q))
        return sorted(preds, key=lambda p: p.upper)[:3]

    @app.get("/explain/{prediction_id}")
    def explain(prediction_id: str):
        """Les 5 facteurs qui pèsent le plus sur la médiane q50 de cette prédiction (SHAP)."""
        if explainer is None:
            raise HTTPException(503, "Explications indisponibles (données d'entraînement absentes)")
        pred = db.get_prediction(prediction_id)
        if pred is None:
            raise HTTPException(404, f"Prédiction inconnue : {prediction_id}")
        route = next(
            r
            for r in network.routes(pred["origin_stop"], pred["dest_stop"])
            if r.line_id == pred["line_id"]
        )
        row = predictor.build_row(
            pred["origin_stop"],
            pred["dest_stop"],
            pd.Timestamp(pred["departure_ts"]),
            route,
            pred["weather"],
            pred["event"],
            pred["traffic_index"],
        )
        return {
            "prediction_id": prediction_id,
            "q50": pred["q50"],
            "model": type(explainer.model).__name__,
            "reference": "effet en % par rapport à un trajet moyen de l'entraînement",
            "factors": explainer.top_factors(row, 5),
        }

    @app.post("/feedback", response_model=FeedbackResponse)
    def feedback(f: FeedbackRequest):
        pred = db.get_prediction(f.prediction_id)
        if pred is None:
            raise HTTPException(404, f"Prédiction inconnue : {f.prediction_id}")
        if db.has_feedback(f.prediction_id):
            raise HTTPException(409, "Un retour a déjà été enregistré pour cette prédiction")
        err, alpha_t = predictor.feedback(
            f.actual_duration_min, pred["lower"], pred["upper"], bool(pred["empty_interval"])
        )
        db.insert_feedback(f.prediction_id, f.actual_duration_min, 1 - err, alpha_t)
        return FeedbackResponse(
            prediction_id=f.prediction_id,
            covered=not err,
            alpha_t=alpha_t,
            message="Merci, retour enregistré : "
            + ("durée dans l'intervalle annoncé." if not err else "durée hors de l'intervalle."),
        )

    @app.get("/coverage")
    def coverage(
        window_days: int = Query(7, ge=1, le=90),
        min_count: int = Query(30, ge=1),
        by: Literal["mode", "peak", "weather", "segment"] = "mode",
    ):
        """Couverture observée (retours réels). La fenêtre se termine au dernier départ connu
        (temps simulé lors du rejeu), pas à l'horloge du serveur."""
        df = db.feedback_frame()
        if df.empty:
            return {
                "n": 0,
                "coverage": None,
                "window_days": window_days,
                "segments": {},
                "alerts": [],
                "daily": [],
                "by": by,
                "series": {},
            }
        end = df["departure_ts"].max()
        win = df[df["departure_ts"] > end - pd.Timedelta(days=window_days)]
        seg = win.groupby("segment")["covered"].agg(["mean", "count"])
        seg = seg[seg["count"] >= min_count]
        alerts = [
            {"segment": s, "coverage": round(float(r["mean"]), 4), "n": int(r["count"])}
            for s, r in seg.iterrows()
            if r["mean"] < ALERT_THRESHOLD
        ]
        overall_win = float(win["covered"].mean())
        if overall_win < ALERT_THRESHOLD:
            alerts.insert(
                0, {"segment": "global", "coverage": round(overall_win, 4), "n": len(win)}
            )
        # couverture = colonne `covered` fixée au retour (un intervalle vide n'y couvre jamais)
        roll = rolling_rate(df["covered"], df["departure_ts"], window_days)
        # couverture glissante par groupe (segment = mode|pointe|météo) pour le tableau de bord
        parts = df["segment"].str.split("|", expand=True)
        group = {"mode": parts[0], "peak": parts[1], "weather": parts[2], "segment": df["segment"]}[
            by
        ]
        series = {}
        for g, sub_df in df.groupby(group):
            if len(sub_df) < min_count:
                continue
            r = rolling_rate(sub_df["covered"], sub_df["departure_ts"], window_days)
            series[str(g)] = [
                {"day": d.date().isoformat(), "coverage": round(float(v), 4)} for d, v in r.items()
            ]
        return {
            "n": len(df),
            "coverage": round(float(df["covered"].mean()), 4),
            "window_days": window_days,
            "window_coverage": round(overall_win, 4),
            "window_end": end.isoformat(),
            "alpha_t": predictor.alpha_t,
            "segments": {
                s: {"coverage": round(float(r["mean"]), 4), "n": int(r["count"])}
                for s, r in seg.iterrows()
            },
            "alerts": alerts,
            "daily": [
                {"day": d.date().isoformat(), "coverage": round(float(v), 4)}
                for d, v in roll.items()
            ],
            "by": by,
            "series": series,
        }

    # -- /chat : boucle d'agent de B, outils servis par cette même API -------------------------
    provider_factory = llm_provider or _provider_from_env()
    trace = os.getenv("TRANSMOBIL_AGENT_TRACE", "data/agent_trace.jsonl")
    sessions: OrderedDict[str, tuple[Agent, threading.Lock]] = OrderedDict()
    sessions_lock = threading.Lock()
    inner: dict[str, TestClient] = {}

    def new_agent() -> Agent:
        if provider_factory is None:
            raise HTTPException(
                503, "Aucun fournisseur LLM configuré (transmobil.agent.make_provider absent)"
            )
        try:
            provider = provider_factory()
        except Exception as exc:  # clé d'API absente, Ollama arrêté...
            raise HTTPException(503, f"Fournisseur LLM indisponible : {exc}") from exc
        if "client" not in inner:
            # Appels en mémoire, sans réseau : l'agent passe par les mêmes routes que tout client.
            inner["client"] = TestClient(app, raise_server_exceptions=False)
        backend = ApiBackend(inner["client"])
        registry = ToolRegistry(backend, **({"clock": agent_clock} if agent_clock else {}))
        return Agent(provider, registry, trace_path=Path(trace) if trace else None)

    def session(session_id: str | None) -> tuple[str, Agent, threading.Lock]:
        with sessions_lock:
            if session_id is not None and session_id in sessions:
                sessions.move_to_end(session_id)
                agent, lock = sessions[session_id]
                return session_id, agent, lock
        agent, lock = new_agent(), threading.Lock()  # hors verrou : peut être lent
        sid = session_id or uuid.uuid4().hex[:12]
        with sessions_lock:
            sessions[sid] = (agent, lock)
            while len(sessions) > MAX_CHAT_SESSIONS:
                sessions.popitem(last=False)
        return sid, agent, lock

    @app.post("/chat", response_model=ChatResponse)
    def chat(req: ChatRequest):
        """Un tour de conversation avec l'agent de B. Garder `session_id` pour continuer."""
        sid, agent, lock = session(req.session_id)
        with lock:  # deux messages simultanés d'une même conversation : l'un après l'autre
            try:
                res = agent.run(req.message)
            except HTTPException:
                raise
            except Exception as exc:  # panne du fournisseur LLM (réseau, quota...)
                raise HTTPException(502, f"Erreur du fournisseur LLM : {exc}") from exc
        return ChatResponse(
            session_id=sid,
            answer=res.answer,
            prediction_ids=res.prediction_ids,
            tool_calls=res.tool_calls,
            blocked_numbers=res.blocked_numbers,
            fallback_used=res.fallback_used,
        )

    return app
