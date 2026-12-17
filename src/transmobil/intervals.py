"""Pont entre les modèles quantiles (tableaux numpy, côté A) et la calibration conforme
de `transmobil.conformal` (séquences Python, côté B).

- split conformal (EF2.1) = CQR appliquée à l'intervalle dégénéré [q50, q50] : le score
  max(q50 - y, y - q50) vaut exactement |y - q50| ;
- les bornes basses sont ramenées à 0 (une durée n'est jamais négative : la couverture ne
  change pas) ;
- ACI : `transmobil.conformal.update_aci` fait évoluer alpha_t ; la largeur correspondante est
  le score de calibration de rang ceil((n + 1)(1 - alpha_t)) (même règle que `calibrate_cqr`).

Conventions conformes conservées (relecture de B) :
- rang > n : correction +inf (intervalle [0, +inf), qui couvre toujours). Avec min_alpha = 0,01
  et n = 25 040 scores, ce cas exige alpha_t < 1/(n + 1) et n'arrive pas ; la contrainte
  opérationnelle (pas d'intervalle infini affiché à un usager) est traitée par l'API, à part ;
- intervalle vide : bornes NaN dans les tableaux, `None` pour `update_aci`, toujours compté
  comme un échec (jamais remplacé par un point qui pourrait « couvrir » par hasard).
"""

from __future__ import annotations

from math import ceil, inf

import numpy as np
import pandas as pd

from transmobil.conformal import (
    CQRCalibration,
    MondrianCalibration,
    apply_cqr,
    apply_mondrian_cqr,
    initialize_aci,
    update_aci,
)


def _check_lengths(**arrays) -> None:
    n = {k: len(v) for k, v in arrays.items()}
    if len(set(n.values())) > 1:
        raise ValueError(f"Longueurs différentes : {n}")


def _to_arrays(intervals) -> tuple[np.ndarray, np.ndarray]:
    """Liste de (borne basse, borne haute) ou None -> deux tableaux, bornes basses >= 0.

    None = intervalle vide (correction négative plus grande que la demi-largeur) : bornes NaN,
    comptées comme un échec par `transmobil.metrics`."""
    out_lo = np.full(len(intervals), np.nan)
    out_hi = np.full(len(intervals), np.nan)
    for i, iv in enumerate(intervals):
        if iv is not None:
            out_lo[i], out_hi[i] = iv
    return np.maximum(out_lo, 0.0), out_hi  # np.maximum garde les NaN


def cqr_bounds(cal: CQRCalibration, lo, hi) -> tuple[np.ndarray, np.ndarray]:
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    _check_lengths(lo=lo, hi=hi)
    return _to_arrays(apply_cqr(lo.tolist(), hi.tolist(), cal))


def split_bounds(cal: CQRCalibration, q50) -> tuple[np.ndarray, np.ndarray]:
    return cqr_bounds(cal, q50, q50)


def mondrian_bounds(cal: MondrianCalibration, lo, hi, groups) -> tuple[np.ndarray, np.ndarray]:
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    _check_lengths(lo=lo, hi=hi, groups=groups)
    return _to_arrays(apply_mondrian_cqr(lo.tolist(), hi.tolist(), list(groups), cal))


def correction_at(sorted_scores: np.ndarray, alpha: float) -> float:
    """Correction CQR au niveau alpha : score de rang ceil((n + 1)(1 - alpha)), ou +inf si ce
    rang dépasse n (convention en échantillon fini, comme `calibrate_cqr`)."""
    n = len(sorted_scores)
    rank = ceil((n + 1) * (1 - alpha))
    return float(sorted_scores[max(rank, 1) - 1]) if rank <= n else inf


def aci_stream(
    y, lo, hi, cal: CQRCalibration, alpha: float = 0.10, gamma: float = 0.01, timestamps=None
):
    """Rejoue un flux ordonné dans le temps : intervalle au niveau alpha_t, observation,
    mise à jour ACI. Renvoie (bornes basses, bornes hautes, alpha_t avant chaque trajet).

    Chaque intervalle est émis AVANT de lire la durée réelle du trajet. Si `timestamps` est
    fourni, le flux doit être dans l'ordre chronologique (sinon l'ACI s'adapterait avec des
    retours venus du futur). Intervalle vide : bornes NaN, échec pour l'ACI."""
    y, lo, hi = (np.asarray(a, dtype=float) for a in (y, lo, hi))
    _check_lengths(y=y, lo=lo, hi=hi)
    if timestamps is not None:
        ts = pd.to_datetime(np.asarray(timestamps))
        _check_lengths(y=y, timestamps=ts)
        if not ts.is_monotonic_increasing:
            raise ValueError("Flux ACI hors de l'ordre chronologique : trier par départ.")
    scores = np.sort(np.asarray(cal.scores))
    state = initialize_aci(target_alpha=alpha, learning_rate=gamma)
    n = len(y)
    out_lo, out_hi, alphas = np.empty(n), np.empty(n), np.empty(n)
    for t in range(n):
        alphas[t] = state.current_alpha
        q = correction_at(scores, state.current_alpha)
        low, up = lo[t] - q, hi[t] + q
        if low > up:  # intervalle vide
            out_lo[t] = out_hi[t] = np.nan
            state = update_aci(state, None, float(y[t]))
        else:
            out_lo[t], out_hi[t] = max(low, 0.0), up
            state = update_aci(state, (out_lo[t], out_hi[t]), float(y[t]))
    return out_lo, out_hi, alphas
