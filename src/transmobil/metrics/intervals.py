"""Métriques d'évaluation des intervalles [lower, upper] (T09).

Toutes les fonctions prennent des tableaux numpy/pandas de même longueur.

Convention : un intervalle VIDE (correction CQR négative plus grande que la demi-largeur) est
représenté par des bornes NaN. Il ne couvre jamais, sa largeur est nulle. Une borne infinie
(correction conforme +inf) couvre toujours et a une largeur infinie.
"""

import numpy as np
import pandas as pd


def _check_lengths(*arrays) -> None:
    if len({len(a) for a in arrays}) > 1:
        raise ValueError(f"Tableaux de longueurs différentes : {[len(a) for a in arrays]}")


def _empty(lower, upper) -> np.ndarray:
    return np.isnan(lower) | np.isnan(upper)


def hits(y, lower, upper) -> np.ndarray:
    """1 si la vraie valeur tombe dans l'intervalle ; un intervalle vide (NaN) ne couvre jamais."""
    y, lower, upper = (np.asarray(a, dtype=float) for a in (y, lower, upper))
    _check_lengths(y, lower, upper)
    return ~_empty(lower, upper) & (y >= lower) & (y <= upper)


def coverage(y, lower, upper) -> float:
    """Part des vraies valeurs qui tombent DANS l'intervalle (cible : 0,90)."""
    return float(np.mean(hits(y, lower, upper)))


def mean_width(lower, upper) -> float:
    """Largeur moyenne de l'intervalle, en minutes. Plus petit = plus utile.
    Un intervalle vide compte pour une largeur nulle."""
    lower, upper = np.asarray(lower, dtype=float), np.asarray(upper, dtype=float)
    _check_lengths(lower, upper)
    return float(np.mean(np.where(_empty(lower, upper), 0.0, upper - lower)))


def winkler(y, lower, upper, alpha: float = 0.10, centre=None) -> float:
    """Interval score de Winkler (Annexe C) : largeur + pénalité si on sort de l'intervalle.

    La pénalité vaut (2/alpha) x la distance de dépassement. Plus petit = meilleur.
    Le score n'est pas défini pour un intervalle vide : on le compte alors comme l'intervalle
    réduit au point `centre` (largeur nulle, pénalité 2/alpha x |y - centre|), qu'il faut fournir.
    """
    y, lower, upper = (np.asarray(a, dtype=float) for a in (y, lower, upper))
    _check_lengths(y, lower, upper)
    empty = _empty(lower, upper)
    if empty.any():
        if centre is None:
            raise ValueError(f"{int(empty.sum())} intervalle(s) vide(s) : fournir `centre`.")
        c = np.asarray(centre, dtype=float)
        _check_lengths(y, c)
        lower, upper = np.where(empty, c, lower), np.where(empty, c, upper)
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
            "hit": hits(y, lower, upper),
            "seg": np.asarray(segments),
        }
    )
    return df.groupby("seg")["hit"].mean()


def rolling_coverage(y, lower, upper, timestamps, window_days: int = 7) -> pd.Series:
    """Couverture sur une fenêtre glissante de `window_days` jours, une valeur par jour.

    On ne garde que les jours où la fenêtre est complète (au moins `window_days` jours écoulés)."""
    return rolling_rate(hits(y, lower, upper), timestamps, window_days)


def rolling_rate(hit, timestamps, window_days: int = 7) -> pd.Series:
    """Même calcul à partir d'indicateurs de couverture déjà connus (0/1)."""
    hit = np.asarray(hit, dtype=float)
    _check_lengths(hit, np.asarray(timestamps))
    df = pd.DataFrame({"hit": hit, "day": pd.to_datetime(np.asarray(timestamps)).normalize()})
    daily = df.groupby("day")["hit"].agg(["sum", "count"])
    roll = daily.rolling(window_days).sum().dropna()
    return roll["sum"] / roll["count"]
