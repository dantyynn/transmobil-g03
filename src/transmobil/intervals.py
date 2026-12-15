"""Pont entre les modèles quantiles (tableaux numpy, côté A) et la calibration conforme
de `transmobil.conformal` (séquences Python, côté B).

- split conformal (EF2.1) = CQR appliquée à l'intervalle dégénéré [q50, q50] : le score
  max(q50 - y, y - q50) vaut exactement |y - q50| ;
- les bornes basses sont ramenées à 0 (une durée n'est jamais négative : la couverture ne
  change pas) ;
- ACI : `transmobil.conformal.update_aci` fait évoluer alpha_t ; la largeur correspondante est
  le score de calibration de rang ceil((n + 1)(1 - alpha_t)) (même règle que `calibrate_cqr`).
"""

from __future__ import annotations

from math import ceil

import numpy as np

from transmobil.conformal import (
    CQRCalibration,
    MondrianCalibration,
    apply_cqr,
    apply_mondrian_cqr,
    initialize_aci,
    update_aci,
)


def _to_arrays(intervals, lo, hi) -> tuple[np.ndarray, np.ndarray]:
    """Liste de (borne basse, borne haute) ou None -> deux tableaux, bornes >= 0.

    None = intervalle vide (correction négative plus grande que la demi-largeur) : on renvoie
    alors le milieu de l'intervalle du modèle, qui sera compté comme un raté s'il ne tombe pas pile.
    """
    out_lo = np.empty(len(intervals))
    out_hi = np.empty(len(intervals))
    for i, iv in enumerate(intervals):
        if iv is None:
            out_lo[i] = out_hi[i] = (lo[i] + hi[i]) / 2
        else:
            out_lo[i], out_hi[i] = iv
    return np.maximum(out_lo, 0.0), out_hi


def cqr_bounds(cal: CQRCalibration, lo, hi) -> tuple[np.ndarray, np.ndarray]:
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    return _to_arrays(apply_cqr(lo.tolist(), hi.tolist(), cal), lo, hi)


def split_bounds(cal: CQRCalibration, q50) -> tuple[np.ndarray, np.ndarray]:
    return cqr_bounds(cal, q50, q50)


def mondrian_bounds(cal: MondrianCalibration, lo, hi, groups) -> tuple[np.ndarray, np.ndarray]:
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    ivs = apply_mondrian_cqr(lo.tolist(), hi.tolist(), list(groups), cal)
    return _to_arrays(ivs, lo, hi)


def correction_at(sorted_scores: np.ndarray, alpha: float) -> float:
    """Correction CQR au niveau alpha : score de rang ceil((n + 1)(1 - alpha)).

    Si ce rang dépasse n, l'intervalle théorique est infini ; on le plafonne au plus grand score
    (un intervalle infini est inutilisable pour un usager)."""
    n = len(sorted_scores)
    rank = ceil((n + 1) * (1 - alpha))
    return float(sorted_scores[min(max(rank, 1), n) - 1])


def aci_stream(y, lo, hi, cal: CQRCalibration, alpha: float = 0.10, gamma: float = 0.01):
    """Rejoue un flux ordonné dans le temps : intervalle au niveau alpha_t, observation,
    mise à jour ACI. Renvoie (bornes basses, bornes hautes, alpha_t avant chaque trajet)."""
    scores = np.sort(np.asarray(cal.scores))
    state = initialize_aci(target_alpha=alpha, learning_rate=gamma)
    n = len(y)
    out_lo, out_hi, alphas = np.empty(n), np.empty(n), np.empty(n)
    for t in range(n):
        alphas[t] = state.current_alpha
        q = correction_at(scores, state.current_alpha)
        out_lo[t], out_hi[t] = max(lo[t] - q, 0.0), hi[t] + q
        if out_lo[t] > out_hi[t]:  # correction négative trop forte : intervalle réduit au milieu
            out_lo[t] = out_hi[t] = (lo[t] + hi[t]) / 2
        state = update_aci(state, (out_lo[t], out_hi[t]), float(y[t]))
    return out_lo, out_hi, alphas
