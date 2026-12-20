"""Baseline EF1.1 : moyenne historique par (ligne x heure) + intervalle naïf +/- 1,645 sigma.

1,645 est le quantile de la loi normale qui laisse 5 % de chaque côté : si les erreurs
étaient normales et de variance constante, cet intervalle couvrirait 90 %.
Ici ces deux hypothèses sont fausses, ce qui explique les mauvais résultats attendus.
"""

import numpy as np
import pandas as pd

Z_90 = 1.645


class Baseline:
    def fit(self, train: pd.DataFrame) -> "Baseline":
        df = train.assign(hour=train["departure_ts"].dt.hour)
        self.cell_mean_ = df.groupby(["line_id", "hour"])["duration_min"].mean()
        self.line_mean_ = df.groupby("line_id")["duration_min"].mean()
        self.global_mean_ = df["duration_min"].mean()
        # sigma GLOBAL : l'écart-type des erreurs sur tout l'entraînement
        resid = df["duration_min"] - self._predict_df(df)
        self.sigma_ = float(resid.std())
        return self

    def _predict_df(self, df: pd.DataFrame) -> np.ndarray:
        keys = pd.MultiIndex.from_arrays([df["line_id"], df["hour"]])
        pred = self.cell_mean_.reindex(keys).to_numpy()
        # cellule jamais vue : on se rabat sur la moyenne de la ligne, puis la moyenne globale
        fallback = df["line_id"].map(self.line_mean_).fillna(self.global_mean_).to_numpy()
        return np.where(np.isnan(pred), fallback, pred)

    def predict(self, trips: pd.DataFrame):
        """Renvoie (prédiction ponctuelle, borne basse, borne haute)."""
        df = trips.assign(hour=trips["departure_ts"].dt.hour)
        point = self._predict_df(df)
        return point, point - Z_90 * self.sigma_, point + Z_90 * self.sigma_
