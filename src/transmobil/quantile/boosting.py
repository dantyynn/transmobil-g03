"""Gradient boosting quantile (EF1.3) : LightGBM, un modèle par quantile, réglé avec Optuna.

Comme pour le modèle linéaire, on modélise log(durée) : les quantiles se transportent par
une fonction croissante, donc on repasse en minutes avec exp() à la fin.

Le réglage des hyperparamètres (Optuna) se fait par VALIDATION TEMPORELLE à l'intérieur de
l'entraînement : on apprend sur janvier-mai, on évalue sur juin-juillet. Août (calibration)
et septembre (validation) ne servent jamais à choisir les paramètres.
"""

import numpy as np
import pandas as pd

from transmobil.data.features import FEATURE_COLUMNS, TARGET, build_features
from transmobil.metrics import pinball
from transmobil.quantile.linear import QUANTILES

TUNING_QUANTILES = (0.05, 0.50, 0.95)  # on règle sur ces 3 quantiles (les 2 bornes + la médiane)
MAX_ROUNDS = 1500  # nombre maximal d'arbres (arrêt précoce avant)

DEFAULT_PARAMS = {
    "num_leaves": 63,
    "learning_rate": 0.08,
    "min_child_samples": 100,
    "feature_fraction": 0.9,
    "bagging_fraction": 0.8,
    "lambda_l2": 1.0,
}


def _resolve_backend(backend):
    if backend != "auto":
        return backend
    try:
        import lightgbm  # noqa: F401

        return "lightgbm"
    except ImportError:
        return "sklearn"  # moteur de repli, uniquement pour tester sans LightGBM


class Encoder:
    """Prépare X en figeant les modalités vues à l'entraînement (évite les codes décalés)."""

    def fit(self, df):
        X = build_features(df)
        self.cats_ = {
            c: list(X[c].cat.categories) for c in X.columns if str(X[c].dtype) == "category"
        }
        return self

    def transform(self, df):
        X = build_features(df)
        for c, cats in self.cats_.items():
            X[c] = pd.Categorical(X[c].astype(str), categories=[str(v) for v in cats])
        return X


def _fit_one(backend, tau, params, X, y, n_rounds=None, X_val=None, y_val=None, seed=42):
    """Entraîne UN quantile. Renvoie (modèle, nombre d'arbres retenu)."""
    if backend == "lightgbm":
        import lightgbm as lgb

        p = {
            "objective": "quantile",
            "alpha": tau,
            "verbose": -1,
            "seed": seed,
            "bagging_freq": 1,
            **params,
        }
        train_set = lgb.Dataset(X, y)
        if X_val is not None:  # mode réglage : arrêt précoce
            val_set = lgb.Dataset(X_val, y_val, reference=train_set)
            booster = lgb.train(
                p,
                train_set,
                num_boost_round=MAX_ROUNDS,
                valid_sets=[val_set],
                callbacks=[lgb.early_stopping(50, verbose=False)],
            )
            return booster, max(int(booster.best_iteration), 1)
        return lgb.train(p, train_set, num_boost_round=n_rounds), n_rounds
    from sklearn.ensemble import HistGradientBoostingRegressor

    rounds = n_rounds or 150
    m = HistGradientBoostingRegressor(
        loss="quantile",
        quantile=tau,
        max_iter=rounds,
        learning_rate=params["learning_rate"],
        max_leaf_nodes=params["num_leaves"],
        min_samples_leaf=params["min_child_samples"],
        l2_regularization=params["lambda_l2"],
        categorical_features="from_dtype",
        random_state=seed,
    )
    return m.fit(X, y), rounds


def evaluate_params(params, X_fit, y_fit, X_val, y_val_min, backend, taus=TUNING_QUANTILES):
    """Score d'un jeu de paramètres : pinball moyenne (en minutes) sur la période de validation.

    Renvoie (score, {tau: nombre d'arbres retenu})."""
    scores, rounds = [], {}
    for tau in taus:
        model, n = _fit_one(
            backend, tau, params, X_fit, y_fit, X_val=X_val, y_val=np.log(y_val_min)
        )
        pred = np.exp(model.predict(X_val))
        scores.append(pinball(y_val_min, pred, tau))
        rounds[tau] = n
    return float(np.mean(scores)), rounds


def suggest_params(trial):
    """Espace de recherche Optuna."""
    return {
        "num_leaves": trial.suggest_int("num_leaves", 15, 255, log=True),
        "learning_rate": trial.suggest_float("learning_rate", 0.02, 0.2, log=True),
        "min_child_samples": trial.suggest_int("min_child_samples", 20, 500, log=True),
        "feature_fraction": trial.suggest_float("feature_fraction", 0.5, 1.0),
        "bagging_fraction": trial.suggest_float("bagging_fraction", 0.5, 1.0),
        "lambda_l2": trial.suggest_float("lambda_l2", 1e-3, 10.0, log=True),
    }


def tune(train, n_trials=30, seed=42, backend="auto"):
    """Optuna (TPE) avec validation temporelle interne : fit janv.-mai, val juin-juillet.

    Renvoie (meilleurs paramètres, nombre d'arbres par quantile, tableau des essais)."""
    import optuna

    backend = _resolve_backend(backend)
    month = train["departure_ts"].dt.month
    fit_df, val_df = train[month <= 5], train[month >= 6]
    enc = Encoder().fit(fit_df)
    X_fit, X_val = enc.transform(fit_df), enc.transform(val_df)
    y_fit, y_val = np.log(fit_df[TARGET].to_numpy()), val_df[TARGET].to_numpy()

    def objective(trial):
        score, rounds = evaluate_params(suggest_params(trial), X_fit, y_fit, X_val, y_val, backend)
        trial.set_user_attr("rounds", {str(k): v for k, v in rounds.items()})
        return score

    study = optuna.create_study(direction="minimize", sampler=optuna.samplers.TPESampler(seed=seed))
    study.optimize(objective, n_trials=n_trials)
    best = study.best_trial
    rounds = {float(k): v for k, v in best.user_attrs["rounds"].items()}
    return dict(best.params), rounds, study.trials_dataframe()


class BoostedQuantile:
    def __init__(self, quantiles=QUANTILES, params=None, rounds=None, backend="auto", seed=42):
        self.quantiles = list(quantiles)
        self.params = params or DEFAULT_PARAMS
        self.rounds = (
            rounds or {}
        )  # {tau: nb d'arbres} ; à défaut, la valeur du quantile le plus proche
        self.backend = _resolve_backend(backend)
        self.seed = seed

    def _rounds_for(self, tau):
        if tau in self.rounds:
            return self.rounds[tau]
        if self.rounds:
            nearest = min(self.rounds, key=lambda t: abs(t - tau))
            return self.rounds[nearest]
        return 300

    def fit(self, train):
        self.enc_ = Encoder().fit(train)
        X, y = self.enc_.transform(train), np.log(train[TARGET].to_numpy())
        self.models_ = {
            tau: _fit_one(
                self.backend, tau, self.params, X, y, n_rounds=self._rounds_for(tau), seed=self.seed
            )[0]
            for tau in self.quantiles
        }
        return self

    def predict(self, trips):
        """DataFrame (une colonne par quantile) en MINUTES, non trié (croisement corrigé en T13)."""
        X = self.enc_.transform(trips)
        return pd.DataFrame(
            {tau: np.exp(m.predict(X)) for tau, m in self.models_.items()}, index=trips.index
        )


assert set(FEATURE_COLUMNS)  # garde-fou d'import
