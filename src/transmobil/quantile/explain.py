"""Explications de la médiane q50 (T21, outil `explain_prediction`) : valeurs SHAP.

Les modèles prédisent log(durée). Une contribution phi en log se lit comme un effet multiplicatif :
exp(phi) = x1,15 signifie « ce facteur allonge la durée de 15 % par rapport à un trajet moyen ».

- Régression quantile linéaire : pour un modèle linéaire (variables supposées indépendantes),
  la valeur SHAP EXACTE d'une colonne j est beta_j * (x_j - moyenne de x_j). On additionne les
  colonnes qui viennent de la même variable (ex. les 7 splines de l'heure -> « heure de départ »).
- LightGBM : TreeSHAP exact intégré à LightGBM (predict(..., pred_contrib=True)).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from transmobil.data.features import FEATURE_COLUMNS

from .boosting import BoostedQuantile
from .linear import MODES, LinearQuantile

LABELS = {
    "line_id": "ligne",
    "mode": "mode",
    "origin_stop": "arrêt de départ",
    "dest_stop": "arrêt d'arrivée",
    "weather": "météo",
    "event": "événement",
    "n_stops": "nombre d'arrêts",
    "distance_km": "distance",
    "traffic_index": "trafic",
    "traffic_missing": "trafic",
    "driver_experience_y": "expérience du chauffeur",
    "vehicle_age_y": "âge du véhicule",
    "hour": "heure de départ",
    "minute_of_day": "heure de départ",
    "day_of_week": "jour de la semaine",
    "is_weekend": "week-end",
}


def linear_groups(model: LinearQuantile) -> list[str]:
    """Nom de la variable d'origine de chaque colonne de la matrice de LinearQuantile._design."""
    k = model.spline_.n_features_out_
    names = ["constante"] + ["heure de départ"] * k
    names += ["heure de départ"] * (k * (len(MODES) - 1))  # effet de l'heure propre au mode
    for col, levels in model.levels_.items():
        names += [LABELS[col]] * len(levels)
    names += [
        "trafic",
        "trafic",
        "distance",
        "nombre d'arrêts",
        "expérience du chauffeur",
        "âge du véhicule",
        "week-end",
    ]
    return names


class Explainer:
    def __init__(self, model, background: pd.DataFrame):
        self.model = model
        if isinstance(model, LinearQuantile):
            self.kind = "linear"
            self.groups = np.array(linear_groups(model))
            self.mean_ = model._design(background).mean(axis=0)
            assert len(self.groups) == len(self.mean_)
        elif isinstance(model, BoostedQuantile):
            self.kind = "lgbm"
        else:
            raise TypeError(f"Pas d'explication pour {type(model).__name__}")

    def contributions(self, rows: pd.DataFrame) -> pd.DataFrame:
        """Contributions SHAP (en log) par variable : une ligne par trajet."""
        if self.kind == "linear":
            X = self.model._design(rows)
            phi = (X - self.mean_) * self.model.coefs_[0.5]
            df = pd.DataFrame(phi, columns=self.groups, index=rows.index)
            df = df.drop(columns="constante")
        else:
            X = self.model.enc_.transform(rows)
            raw = self.model.models_[0.5].predict(X, pred_contrib=True)[:, :-1]  # dernière = biais
            df = pd.DataFrame(raw, columns=[LABELS[c] for c in FEATURE_COLUMNS], index=rows.index)
        return df.T.groupby(level=0).sum().T

    def top_factors(self, row: pd.DataFrame, k: int = 5) -> list[dict]:
        phi = self.contributions(row).iloc[0]
        top = phi.reindex(phi.abs().sort_values(ascending=False).index)[:k]
        return [
            {
                "facteur": name,
                "effet_pct": round(float(np.expm1(v) * 100), 1),
                "sens": "allonge" if v > 0 else "raccourcit",
            }
            for name, v in top.items()
        ]
