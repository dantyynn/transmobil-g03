"""Conformalized Quantile Regression (CQR).

The module is independent of the model provider and accepts predictions
as ordinary Python sequences.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from math import ceil, inf, isfinite


@dataclass(frozen=True)
class CQRCalibration:
    """Calibration parameters computed from a held-out calibration set."""

    alpha: float
    correction: float
    rank: int
    n_samples: int
    scores: tuple[float, ...]


def _validate_alpha(alpha: float) -> None:
    if not isfinite(alpha) or not 0.0 < alpha < 1.0:
        raise ValueError("alpha doit être strictement compris entre 0 et 1.")


def _validate_values(values: Sequence[float], name: str) -> None:
    if not values:
        raise ValueError(f"{name} ne doit pas être vide.")
    if any(not isfinite(float(value)) for value in values):
        raise ValueError(f"{name} contient une valeur non finie.")


def calibrate_cqr(
    y_true: Sequence[float],
    q_lower: Sequence[float],
    q_upper: Sequence[float],
    alpha: float = 0.10,
) -> CQRCalibration:
    """Compute the finite-sample CQR correction.

    For each calibration observation:
        score = max(q_lower - y_true, y_true - q_upper)

    The correction is the score at rank ceil((n + 1) * (1 - alpha)),
    using one-based indexing. If the rank is n + 1, the correction
    is positive infinity, as required by the finite-sample convention.
    """
    _validate_alpha(alpha)
    _validate_values(y_true, "y_true")
    _validate_values(q_lower, "q_lower")
    _validate_values(q_upper, "q_upper")

    if not (len(y_true) == len(q_lower) == len(q_upper)):
        raise ValueError("Les trois séquences doivent avoir la même longueur.")

    if any(float(lower) > float(upper) for lower, upper in zip(q_lower, q_upper, strict=True)):
        raise ValueError("Chaque prédiction q_lower doit être <= q_upper.")

    scores = tuple(
        max(float(lower) - float(actual), float(actual) - float(upper))
        for actual, lower, upper in zip(y_true, q_lower, q_upper, strict=True)
    )

    ordered_scores = sorted(scores)
    n_samples = len(ordered_scores)
    rank = ceil((n_samples + 1) * (1.0 - alpha))

    correction = (
        ordered_scores[rank - 1]
        if rank <= n_samples
        else inf
    )

    return CQRCalibration(
        alpha=alpha,
        correction=correction,
        rank=rank,
        n_samples=n_samples,
        scores=scores,
    )


def apply_cqr(
    q_lower: Sequence[float],
    q_upper: Sequence[float],
    calibration: CQRCalibration,
) -> list[tuple[float, float] | None]:
    """Apply a fitted CQR correction to new lower/upper predictions."""
    _validate_values(q_lower, "q_lower")
    _validate_values(q_upper, "q_upper")

    if len(q_lower) != len(q_upper):
        raise ValueError("q_lower et q_upper doivent avoir la même longueur.")

    if any(float(lower) > float(upper) for lower, upper in zip(q_lower, q_upper, strict=True)):
        raise ValueError("Chaque prédiction q_lower doit être <= q_upper.")

    intervals: list[tuple[float, float] | None] = []

    for lower, upper in zip(q_lower, q_upper, strict=True):
        corrected_lower = float(lower) - calibration.correction
        corrected_upper = float(upper) + calibration.correction

        if corrected_lower > corrected_upper:
            intervals.append(None)
        else:
            intervals.append((corrected_lower, corrected_upper))

    return intervals
