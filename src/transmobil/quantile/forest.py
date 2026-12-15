"""Quantile Regression Forest (EF1.4 / T12), idée de Meinshausen (2006).

Une forêt aléatoire classique renvoie la MOYENNE des feuilles où tombe un trajet. Une QRF garde
au contraire toutes les durées d'entraînement de ces feuilles : ce sont des « voisins » du trajet.
On pèse chaque voisin (poids 1 / taille de sa feuille, moyenné sur les arbres), puis on lit les
quantiles de cette distribution pondérée. Un seul ajustement donne TOUS les quantiles, et comme ils
viennent de la même distribution, ils ne se croisent jamais.

Moteur : la bibliothèque `quantile-forest` si elle est installée (rapide), sinon notre
implémentation de l'algorithme au-dessus de scikit-learn (même principe, plus lente).
"""

import numpy as np
import pandas as pd

from transmobil.data.features import FEATURE_COLUMNS, TARGET
from transmobil.quantile.boosting import Encoder
from transmobil.quantile.linear import QUANTILES


class ForestQuantile:
    def __init__(
        self,
        quantiles=QUANTILES,
        n_estimators=100,
        min_samples_leaf=40,
        max_features=0.5,
        backend="auto",
        seed=42,
        n_jobs=-1,
    ):
        self.quantiles = sorted(quantiles)
        self.n_estimators = n_estimators
        self.min_samples_leaf = min_samples_leaf
        self.max_features = max_features
        self.seed = seed
        self.n_jobs = n_jobs
        if backend == "auto":
            try:
                import quantile_forest  # noqa: F401

                backend = "quantile_forest"
            except ImportError:
                backend = "sklearn"
        self.backend = backend

    # ---------- variables numériques (les arbres n'aiment pas les catégories texte) ----------
    def _matrix(self, df, fit=False):
        if fit:
            self.enc_ = Encoder().fit(df)
            self.traffic_fill_ = float(df["traffic_index"].median())
        X = self.enc_.transform(df)
        for c in X.columns:
            if str(X[c].dtype) == "category":
                X[c] = X[c].cat.codes.astype(float)  # -1 si modalité jamais vue
        X["traffic_index"] = X["traffic_index"].fillna(self.traffic_fill_)
        return X[FEATURE_COLUMNS].to_numpy(dtype=float)

    def fit(self, train):
        X = self._matrix(train, fit=True)
        y = np.log(train[TARGET].to_numpy())  # on découpe sur le log (effets multiplicatifs)
        if self.backend == "quantile_forest":
            from quantile_forest import RandomForestQuantileRegressor

            self.model_ = RandomForestQuantileRegressor(
                n_estimators=self.n_estimators,
                min_samples_leaf=self.min_samples_leaf,
                max_features=self.max_features,
                n_jobs=self.n_jobs,
                random_state=self.seed,
            )
            self.model_.fit(X, y)
        else:
            from sklearn.ensemble import RandomForestRegressor

            self.model_ = RandomForestRegressor(
                n_estimators=self.n_estimators,
                min_samples_leaf=self.min_samples_leaf,
                max_features=self.max_features,
                n_jobs=self.n_jobs,
                random_state=self.seed,
            )
            self.model_.fit(X, y)
            self._index_leaves(X, y)
        return self

    # ---------- implémentation maison de Meinshausen ----------
    def _index_leaves(self, X, y):
        """Pour chaque arbre, range les trajets d'entraînement par feuille."""
        leaves = self.model_.apply(X)  # (n, nb_arbres) : numéro de feuille
        self.sorted_leaf_, self.sorted_y_ = [], []
        for t in range(leaves.shape[1]):
            order = np.argsort(leaves[:, t], kind="stable")
            self.sorted_leaf_.append(leaves[order, t])
            self.sorted_y_.append(y[order])

    def _predict_own(self, X):
        leaves = self.model_.apply(X)
        n, T = leaves.shape
        lo = np.empty((n, T), dtype=np.int64)
        hi = np.empty((n, T), dtype=np.int64)
        for t in range(T):  # bornes de la feuille de chaque trajet
            lo[:, t] = np.searchsorted(self.sorted_leaf_[t], leaves[:, t], side="left")
            hi[:, t] = np.searchsorted(self.sorted_leaf_[t], leaves[:, t], side="right")
        taus = np.array(self.quantiles)
        out = np.empty((n, len(taus)))
        for i in range(n):
            ys = np.concatenate([self.sorted_y_[t][lo[i, t] : hi[i, t]] for t in range(T)])
            w = np.concatenate(
                [np.full(hi[i, t] - lo[i, t], 1.0 / (hi[i, t] - lo[i, t])) for t in range(T)]
            )
            order = np.argsort(ys)
            cum = np.cumsum(w[order]) / w.sum()
            idx = np.minimum(np.searchsorted(cum, taus, side="left"), len(ys) - 1)
            out[i] = ys[order][idx]
        return out

    def predict(self, trips):
        """DataFrame (une colonne par quantile) en MINUTES."""
        X = self._matrix(trips)
        if self.backend == "quantile_forest":
            raw = np.asarray(self.model_.predict(X, quantiles=self.quantiles))
        else:
            raw = self._predict_own(X)
        return pd.DataFrame(np.exp(raw), index=trips.index, columns=self.quantiles)
