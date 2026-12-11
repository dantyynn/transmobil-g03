"""Adaptive Conformal Inference (ACI).

Sequentially adapts the target miscoverage level using observed feedback.
Only already-issued prediction intervals may be evaluated.
"""

from dataclasses import dataclass
from math import isfinite, isnan


@dataclass(frozen=True)
class ACIState:
    """State of the adaptive conformal inference procedure."""

    target_alpha: float
    current_alpha: float
    learning_rate: float
    min_alpha: float
    max_alpha: float
    n_updates: int = 0
    n_misses: int = 0


def initialize_aci(
    target_alpha: float = 0.10,
    learning_rate: float = 0.01,
    min_alpha: float = 0.01,
    max_alpha: float = 0.99,
) -> ACIState:
    """Initialize an ACI state."""
    values = {
        "target_alpha": target_alpha,
        "learning_rate": learning_rate,
        "min_alpha": min_alpha,
        "max_alpha": max_alpha,
    }

    for name, value in values.items():
        if not isfinite(value):
            raise ValueError(f"{name} doit etre une valeur finie.")

    if not 0.0 < target_alpha < 1.0:
        raise ValueError("target_alpha doit etre strictement entre 0 et 1.")

    if learning_rate <= 0.0:
        raise ValueError("learning_rate doit etre strictement positif.")

    if not 0.0 < min_alpha < max_alpha < 1.0:
        raise ValueError("Les bornes alpha doivent respecter 0 < min < max < 1.")

    if not min_alpha <= target_alpha <= max_alpha:
        raise ValueError("target_alpha doit etre compris entre min_alpha et max_alpha.")

    return ACIState(
        target_alpha=target_alpha,
        current_alpha=target_alpha,
        learning_rate=learning_rate,
        min_alpha=min_alpha,
        max_alpha=max_alpha,
    )


def update_aci(
    state: ACIState,
    interval: tuple[float, float] | None,
    actual_value: float,
) -> ACIState:
    """Update ACI after observing the actual value for an issued interval.

    An empty interval (None) is considered a miss.
    """
    if not isfinite(actual_value):
        raise ValueError("actual_value doit etre une valeur finie.")

    if interval is None:
        missed = True
    else:
        lower, upper = interval

        if isnan(lower) or isnan(upper):
            raise ValueError("Les bornes de l'intervalle ne doivent pas etre NaN.")

        if lower > upper:
            raise ValueError("La borne inferieure doit etre <= a la borne superieure.")

        missed = actual_value < lower or actual_value > upper

    error = 1.0 if missed else 0.0

    updated_alpha = (
        state.current_alpha
        + state.learning_rate * (state.target_alpha - error)
    )

    updated_alpha = min(
        state.max_alpha,
        max(state.min_alpha, updated_alpha),
    )

    return ACIState(
        target_alpha=state.target_alpha,
        current_alpha=updated_alpha,
        learning_rate=state.learning_rate,
        min_alpha=state.min_alpha,
        max_alpha=state.max_alpha,
        n_updates=state.n_updates + 1,
        n_misses=state.n_misses + int(missed),
    )
