"""Tests du boosting quantile (T11).

Utilisent le moteur de repli scikit-learn si LightGBM est absent."""

import numpy as np

from test_linear import fake_trips
from transmobil.quantile import BoostedQuantile
from transmobil.quantile.boosting import Encoder, _resolve_backend, evaluate_params, suggest_params


def trips():
    df = fake_trips(800)
    rng = np.random.default_rng(3)
    df["origin_stop"] = rng.choice(["S1", "S2", "S3"], len(df))
    df["dest_stop"] = rng.choice(["S4", "S5"], len(df))
    return df


def test_predict_shape_and_positive():
    df = trips()
    m = BoostedQuantile(quantiles=[0.1, 0.9], rounds={0.1: 30, 0.9: 30}).fit(df)
    P = m.predict(df)
    assert P.shape == (len(df), 2) and (P.to_numpy() > 0).all()


def test_unseen_category_at_predict_does_not_crash():
    df = trips()
    m = BoostedQuantile(quantiles=[0.5], rounds={0.5: 20}).fit(df)
    new = df.head(10).copy()
    new["origin_stop"] = "S999"  # arrêt jamais vu à l'entraînement
    assert len(m.predict(new)) == 10


def test_encoder_keeps_training_categories():
    df = trips()
    enc = Encoder().fit(df)
    X = enc.transform(df.head(5))  # sous-échantillon : peu de modalités présentes
    assert list(X["mode"].cat.categories) == [str(c) for c in enc.cats_["mode"]]


class FakeTrial:
    """Imite un essai Optuna en renvoyant le milieu de chaque intervalle."""

    def suggest_int(self, name, lo, hi, log=False):
        return int(np.sqrt(lo * hi)) if log else (lo + hi) // 2

    def suggest_float(self, name, lo, hi, log=False):
        return float(np.sqrt(lo * hi)) if log else (lo + hi) / 2


def test_objective_returns_finite_score():
    df = trips()
    enc = Encoder().fit(df)
    X, y = enc.transform(df), df["duration_min"].to_numpy()
    score, rounds = evaluate_params(
        suggest_params(FakeTrial()), X, np.log(y), X, y, _resolve_backend("auto"), taus=(0.5,)
    )
    assert np.isfinite(score) and score > 0 and 0.5 in rounds
