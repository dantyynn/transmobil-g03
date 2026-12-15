"""Régression quantile linéaire (EF1.2) : un modèle par quantile, perte pinball.

Variables : splines sur l'heure, interactions heure x mode, météo, événement, ligne, etc.
Choix important : on modélise le LOGARITHME de la durée. Les quantiles se transportent
tels quels par une fonction croissante : q_tau(log y) = log q_tau(y). On ajuste donc en log
puis on repasse en minutes avec exp(). Intérêt : les effets deviennent multiplicatifs
(+20 % sous la pluie plutôt que +5 min), ce qui colle à la nature des durées.
"""

import numpy as np
import pandas as pd
from sklearn.preprocessing import SplineTransformer

QUANTILES = [0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95]
MODES = ["brt", "bus", "minibus"]


def irls_quantreg(X, y, tau, max_iter=2000, tol=1e-6):
    """Régression quantile par moindres carrés repondérés itérés (IRLS).

    C'est l'algorithme de statsmodels.QuantReg : à chaque tour, les points proches de la
    droite (petit résidu) reçoivent un grand poids, et on résout un moindres carrés pondéré.
    """
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    for _ in range(max_iter):
        r = y - X @ beta
        r = np.where(r < 0, tau * r, (1 - tau) * r)  # résidu pondéré par la perte pinball
        w = 1.0 / np.maximum(np.abs(r), 1e-6)
        Xw = X * w[:, None]
        new = np.linalg.pinv(Xw.T @ X) @ (Xw.T @ y)
        if np.max(np.abs(new - beta)) < tol:
            return new
        beta = new
    return beta


class LinearQuantile:
    def __init__(self, quantiles=QUANTILES, log_target=True, backend="auto", max_iter=500):
        self.quantiles = list(quantiles)
        self.log_target = log_target
        self.backend = backend
        self.max_iter = max_iter

    # ---------- matrice de variables ----------
    def _design(self, df: pd.DataFrame, fit: bool = False) -> np.ndarray:
        ts = df["departure_ts"]
        hour = (ts.dt.hour + ts.dt.minute / 60).to_numpy().reshape(-1, 1)
        if fit:
            self.spline_ = SplineTransformer(
                n_knots=6,
                degree=3,
                knots="uniform",
                extrapolation="constant",
                include_bias=False,
            ).fit(hour)
            self.levels_ = {
                "line_id": sorted(df["line_id"].unique())[1:],  # on retire la 1re modalité
                "weather": ["pluie_legere", "forte_pluie"],
                "event": ["marche", "match", "fete_religieuse"],
            }
            self.traffic_fill_ = float(df["traffic_index"].median())
        S = self.spline_.transform(hour)  # splines sur l'heure
        cols = [S]
        for mode in MODES[1:]:  # interactions heure x mode
            cols.append(S * (df["mode"] == mode).to_numpy().reshape(-1, 1))
        for col, levels in self.levels_.items():  # variables catégorielles
            for lev in levels:
                cols.append((df[col] == lev).to_numpy().reshape(-1, 1).astype(float))
        traffic = df["traffic_index"].fillna(self.traffic_fill_).to_numpy().reshape(-1, 1)
        cols += [
            traffic,
            df["traffic_index"].isna().to_numpy().reshape(-1, 1).astype(float),
            np.log(df["distance_km"]).to_numpy().reshape(-1, 1),
            df["n_stops"].to_numpy().reshape(-1, 1).astype(float),
            df["driver_experience_y"].to_numpy().reshape(-1, 1),
            df["vehicle_age_y"].to_numpy().reshape(-1, 1),
            (ts.dt.dayofweek >= 5).to_numpy().reshape(-1, 1).astype(float),
        ]
        X = np.hstack(cols).astype(float)
        return np.hstack([np.ones((len(X), 1)), X])  # colonne de constante

    # ---------- ajustement ----------
    def _fit_one(self, X, y, tau):
        backend = self.backend
        if backend == "auto":
            try:
                import statsmodels.api  # noqa: F401

                backend = "statsmodels"
            except ImportError:
                backend = "numpy"
        if backend == "statsmodels":
            import statsmodels.api as sm

            return np.asarray(sm.QuantReg(y, X).fit(q=tau, max_iter=self.max_iter).params)
        return irls_quantreg(
            X, y, tau, max_iter=self.max_iter, tol=1e-5
        )  # même algorithme que statsmodels, en numpy pur

    def fit(self, train: pd.DataFrame) -> "LinearQuantile":
        X = self._design(train, fit=True)
        y = train["duration_min"].to_numpy()
        y = np.log(y) if self.log_target else y
        self.coefs_ = {tau: self._fit_one(X, y, tau) for tau in self.quantiles}
        return self

    def predict(self, trips: pd.DataFrame) -> pd.DataFrame:
        """DataFrame (une colonne par quantile), en MINUTES. Non trié : le croisement
        éventuel est mesuré puis corrigé à part (T13)."""
        X = self._design(trips)
        out = {}
        for tau, beta in self.coefs_.items():
            pred = X @ beta
            out[tau] = np.exp(pred) if self.log_target else pred
        return pd.DataFrame(out, index=trips.index)
