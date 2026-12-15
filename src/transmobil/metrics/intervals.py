"""Métriques d'évaluation des intervalles [lower, upper] (T09).

Toutes les fonctions prennent des tableaux numpy/pandas de même longueur.
"""

import numpy as np
import pandas as pd


def coverage(y, lower, upper) -> float:
    """Part des vraies valeurs qui tombent DANS l'intervalle (cible : 0,90)."""
    y, lower, upper = map(np.asarray, (y, lower, upper))
    return float(np.mean((y >= lower) & (y <= upper)))


def mean_width(lower, upper) -> float:
    """Largeur moyenne de l'intervalle, en minutes. Plus petit = plus utile."""
    return float(np.mean(np.asarray(upper) - np.asarray(lower)))


def winkler(y, lower, upper, alpha: float = 0.10) -> float:
    """Interval score de Winkler (Annexe C) : largeur + pénalité si on sort de l'intervalle.

    La pénalité vaut (2/alpha) x la distance de dépassement. Plus petit = meilleur.
    """
    y, lower, upper = map(np.asarray, (y, lower, upper))
    width = upper - lower
    below = np.where(
        y < lower, (2 / alpha) * (lower - y), 0.0
    )  # np.where : pas de nan si une borne est infinie
    above = np.where(y > upper, (2 / alpha) * (y - upper), 0.0)
    return float(np.mean(width + below + above))


def pinball(y, q_pred, tau: float) -> float:
    """Perte pinball moyenne (Annexe A) pour le quantile de niveau tau."""
    d = np.asarray(y) - np.asarray(q_pred)
    return float(np.mean(np.maximum(tau * d, (tau - 1) * d)))


def coverage_by_segment(y, lower, upper, segments) -> pd.Series:
    """Couverture calculée séparément dans chaque segment (ex. mode, météo)."""
    df = pd.DataFrame(
        {
            "hit": (np.asarray(y) >= np.asarray(lower)) & (np.asarray(y) <= np.asarray(upper)),
            "seg": np.asarray(segments),
        }
    )
    return df.groupby("seg")["hit"].mean()


def rolling_coverage(y, lower, upper, timestamps, window_days: int = 7) -> pd.Series:
    """Couverture sur une fenêtre glissante de `window_days` jours, une valeur par jour.

    On ne garde que les jours où la fenêtre est complète (au moins `window_days` jours écoulés)."""
    df = pd.DataFrame(
        {
            "hit": (np.asarray(y) >= np.asarray(lower)) & (np.asarray(y) <= np.asarray(upper)),
            "day": pd.to_datetime(np.asarray(timestamps)).normalize(),
        }
    )
    daily = df.groupby("day")["hit"].agg(["sum", "count"])
    roll = daily.rolling(window_days).sum().dropna()
    return roll["sum"] / roll["count"]
