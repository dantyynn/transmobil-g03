"""Expérience de validité (EF2.6) et comparaison avec MAPIE (EF2.5).

EF2.6 — Sous échangeabilité, la couverture d'un intervalle conforme, conditionnellement à
l'ensemble de calibration (taille n), suit la loi Beta(n + 1 - l, l) avec l = ⌊(n + 1) α⌋
(Vovk 2012 ; Angelopoulos & Bates 2023, section 3.2). On la vérifie en tirant 100 partitions
aléatoires calibration / test d'un même mois : ici le tirage aléatoire est voulu, puisqu'on
teste la garantie elle-même et non la performance future (qui reste mesurée sur le découpage
temporel).

EF2.5 — MAPIE (comparaison uniquement, comme l'autorise le cahier des charges) reçoit les mêmes
quantiles que notre implémentation, à travers des estimateurs qui lisent une colonne : seule
l'étape de calibration diffère, c'est donc elle qu'on compare.
"""

from __future__ import annotations

from math import floor, sqrt
from typing import Any

import numpy as np

from transmobil.conformal.cqr import apply_cqr, calibrate_cqr


def beta_reference(n_cal: int, alpha: float) -> dict[str, float]:
    """Loi théorique de la couverture conditionnelle : Beta(n + 1 - l, l)."""
    l_ = floor((n_cal + 1) * alpha)
    if l_ < 1:
        raise ValueError("n_cal trop petit : (n + 1) α < 1, l'intervalle serait infini.")
    a, b = n_cal + 1 - l_, l_
    mean = a / (a + b)
    sd = sqrt(a * b / ((a + b) ** 2 * (a + b + 1)))
    return {"a": float(a), "b": float(b), "mean": mean, "sd": sd}


def cqr_coverage(
    y_cal: np.ndarray,
    lo_cal: np.ndarray,
    hi_cal: np.ndarray,
    y_test: np.ndarray,
    lo_test: np.ndarray,
    hi_test: np.ndarray,
    alpha: float,
) -> float:
    """Couverture sur le test d'une CQR calibrée sur (y_cal, lo_cal, hi_cal)."""
    calib = calibrate_cqr(y_cal.tolist(), lo_cal.tolist(), hi_cal.tolist(), alpha)
    intervals = apply_cqr(lo_test.tolist(), hi_test.tolist(), calib)
    covered = [
        iv is not None and iv[0] <= y <= iv[1] for iv, y in zip(intervals, y_test, strict=True)
    ]
    return float(np.mean(covered))


def validity_draws(
    y: np.ndarray,
    lo: np.ndarray,
    hi: np.ndarray,
    *,
    n_cal: int,
    alpha: float = 0.10,
    n_draws: int = 100,
    seed: int = 0,
) -> np.ndarray:
    """Couvertures empiriques sur `n_draws` partitions aléatoires (n_cal points de calibration,
    le reste en test)."""
    y, lo, hi = (np.asarray(v, dtype=float) for v in (y, lo, hi))
    if not 0 < n_cal < len(y):
        raise ValueError("n_cal doit être compris entre 1 et len(y) - 1.")
    rng = np.random.default_rng(seed)
    out = np.empty(n_draws)
    for i in range(n_draws):
        perm = rng.permutation(len(y))
        c, t = perm[:n_cal], perm[n_cal:]
        out[i] = cqr_coverage(y[c], lo[c], hi[c], y[t], lo[t], hi[t], alpha)
    return out


def summarize_draws(coverages: np.ndarray, n_cal: int, n_test: int, alpha: float) -> dict:
    """Moments observés contre ceux attendus. L'écart-type attendu ajoute au Beta le bruit
    binomial du test fini : Var = Var_Beta + E[c(1 - c)] / n_test."""
    from scipy import stats

    ref = beta_reference(n_cal, alpha)
    expected_sd = sqrt(ref["sd"] ** 2 + ref["mean"] * (1 - ref["mean"]) / n_test)
    ks = stats.kstest(coverages, stats.beta(ref["a"], ref["b"]).cdf)
    return {
        "n_cal": n_cal,
        "n_test": n_test,
        "n_draws": int(len(coverages)),
        "beta": ref,
        "observed_mean": float(np.mean(coverages)),
        "observed_sd": float(np.std(coverages, ddof=1)),
        "expected_sd_with_test_noise": expected_sd,
        "share_below_1_minus_alpha": float(np.mean(coverages < 1 - alpha)),
        "ks_statistic": float(ks.statistic),
        "ks_pvalue": float(ks.pvalue),
    }


# -- MAPIE --------------------------------------------------------------------------------------
class _Column:
    """Estimateur « préentraîné » qui renvoie une colonne de X (des prédictions déjà faites)."""

    def __init__(self, col: int = 0) -> None:
        self.col = col
        self.fitted_ = True  # pour check_is_fitted de scikit-learn

    def fit(self, X: Any, y: Any = None) -> _Column:
        return self

    def predict(self, X: Any) -> np.ndarray:
        return np.asarray(X, dtype=float)[:, self.col]

    def get_params(self, deep: bool = True) -> dict:
        return {"col": self.col}

    def set_params(self, **params: Any) -> _Column:
        self.col = params.get("col", self.col)
        return self

    def __sklearn_is_fitted__(self) -> bool:
        return True


def mapie_comparison(
    y_cal: np.ndarray,
    lo_cal: np.ndarray,
    hi_cal: np.ndarray,
    q50_cal: np.ndarray,
    y_test: np.ndarray,
    lo_test: np.ndarray,
    hi_test: np.ndarray,
    q50_test: np.ndarray,
    alpha: float = 0.10,
) -> dict[str, dict[str, float]]:
    """Split conformal et CQR : notre implémentation contre MAPIE, mêmes prédictions."""
    from mapie.regression import ConformalizedQuantileRegressor, SplitConformalRegressor

    def cov(lo_b: np.ndarray, hi_b: np.ndarray) -> float:
        return float(np.mean((y_test >= lo_b) & (y_test <= hi_b)))

    out: dict[str, dict[str, float]] = {}
    # Split conformal : score |y - q50|, intervalle q50 ± Q.
    ours = calibrate_cqr(y_cal.tolist(), q50_cal.tolist(), q50_cal.tolist(), alpha)
    X_cal: np.ndarray = q50_cal.reshape(-1, 1)
    X_test: np.ndarray = q50_test.reshape(-1, 1)
    scr = SplitConformalRegressor(_Column(0), confidence_level=1 - alpha, prefit=True)
    scr.conformalize(X_cal, y_cal)
    _, bounds = scr.predict_interval(X_test)
    out["split"] = {
        "ours_coverage": cov(q50_test - ours.correction, q50_test + ours.correction),
        "mapie_coverage": cov(bounds[:, 0, 0], bounds[:, 1, 0]),
        "ours_qhat": ours.correction,
        "mapie_mean_width": float(np.mean(bounds[:, 1, 0] - bounds[:, 0, 0])),
    }
    # CQR : estimateurs [bas, haut, médiane] dans l'ordre attendu par MAPIE.
    ours_cqr = calibrate_cqr(y_cal.tolist(), lo_cal.tolist(), hi_cal.tolist(), alpha)
    X_cal = np.column_stack([lo_cal, hi_cal, q50_cal])
    X_test = np.column_stack([lo_test, hi_test, q50_test])
    cqr = ConformalizedQuantileRegressor(
        [_Column(0), _Column(1), _Column(2)], confidence_level=1 - alpha, prefit=True
    )
    cqr.conformalize(X_cal, y_cal)
    _, bounds = cqr.predict_interval(X_test, symmetric_correction=True)
    out["cqr"] = {
        "ours_coverage": cov(lo_test - ours_cqr.correction, hi_test + ours_cqr.correction),
        "mapie_coverage": cov(bounds[:, 0, 0], bounds[:, 1, 0]),
        "ours_qhat": ours_cqr.correction,
        "mapie_mean_width": float(np.mean(bounds[:, 1, 0] - bounds[:, 0, 0])),
    }
    for res in out.values():
        res["gap_points"] = abs(res["ours_coverage"] - res["mapie_coverage"]) * 100
    return out
