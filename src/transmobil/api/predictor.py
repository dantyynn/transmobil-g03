"""Service de prédiction en ligne : modèle quantile principal + CQR + ACI (code conforme de B).

- Niveau 90 % (celui de la calibration) : intervalle CQR dont la correction suit alpha_t de
  l'ACI ; chaque retour réel (/feedback) met à jour l'état ACI (`update_aci`).
- Autre niveau de confiance c : correction CQR recalculée au niveau alpha = 1 - c à partir des
  scores d'août. La garantie de couverture de la CQR vaut pour tout alpha.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from transmobil.conformal import initialize_aci, update_aci
from transmobil.data.segments import segment_labels
from transmobil.intervals import correction_at
from transmobil.quantile import sort_quantiles

from .network import Network, Route

DEFAULT_GAMMA = 0.005


class Predictor:
    def __init__(self, models_dir: Path, network: Network, alpha_t: float | None = None):
        bundle = joblib.load(Path(models_dir) / "quantile_models.joblib")
        calib = joblib.load(Path(models_dir) / "calibration.joblib")
        self.alpha = float(calib["alpha"])
        self.primary = calib["primary"]
        self.models = bundle["models"]
        self.model = self.models[self.primary]
        self.cqr = calib["per_model"][self.primary]["cqr"]
        self.sorted_scores = np.sort(np.asarray(self.cqr.scores))
        self.gamma = float(calib.get("gamma") or DEFAULT_GAMMA)
        self.aci = initialize_aci(target_alpha=self.alpha, learning_rate=self.gamma)
        if alpha_t is not None:  # état ACI restauré depuis la base
            self.aci = replace(self.aci, current_alpha=alpha_t)
        self.network = network

    @property
    def alpha_t(self) -> float:
        return self.aci.current_alpha

    # ---------- construction de la ligne de variables ----------
    def build_row(
        self,
        origin: str,
        dest: str,
        departure: pd.Timestamp,
        route: Route,
        weather: str | None,
        event: str | None,
        traffic_index: float | None,
    ) -> pd.DataFrame:
        cond = self.network.conditions(departure)
        return pd.DataFrame(
            [
                {
                    "line_id": route.line_id,
                    "mode": route.mode,
                    "origin_stop": origin,
                    "dest_stop": dest,
                    "n_stops": route.n_stops,
                    "distance_km": route.distance_km,
                    "departure_ts": pd.Timestamp(departure),
                    "weather": weather or cond["weather"],
                    "event": event or cond["event"],
                    "traffic_index": np.nan if traffic_index is None else float(traffic_index),
                    **self.network.medians,
                }
            ]
        )

    # ---------- prédiction ----------
    def predict_rows(self, rows: pd.DataFrame, confidence: float = 0.90) -> pd.DataFrame:
        P = self.model.predict(rows)
        P = sort_quantiles(P[sorted(P.columns)])
        lo_q, hi_q = P[self.alpha / 2].to_numpy(), P[1 - self.alpha / 2].to_numpy()
        if abs(confidence - (1 - self.alpha)) < 1e-9:
            q, method = correction_at(self.sorted_scores, self.alpha_t), "cqr+aci"
        else:
            q, method = correction_at(self.sorted_scores, 1 - confidence), "cqr"
        lower, upper = np.maximum(lo_q - q, 0.0), hi_q + q
        mid = (lo_q + hi_q) / 2
        empty = lower > upper  # correction négative trop forte : intervalle réduit au milieu
        lower, upper = np.where(empty, mid, lower), np.where(empty, mid, upper)
        return pd.DataFrame(
            {
                "q05": P[0.05].to_numpy(),
                "q50": P[0.5].to_numpy(),
                "q95": P[0.95].to_numpy(),
                "lower": lower,
                "upper": upper,
                "method": method,
                "alpha_t": self.alpha_t,
                "confidence": confidence,
                "segment": segment_labels(rows),
            },
            index=rows.index,
        )

    def feedback(self, actual: float, lower: float, upper: float) -> tuple[int, float]:
        """Met à jour l'ACI avec un trajet réel. Renvoie (erreur 0/1, nouvel alpha_t)."""
        misses = self.aci.n_misses
        self.aci = update_aci(self.aci, (lower, upper), actual)
        return self.aci.n_misses - misses, self.alpha_t
