"""Mondrian (group-conditional) CQR calibration.

Groups with too few calibration observations, and unseen prediction groups,
use the global CQR correction as an explicit fallback.
"""

from collections.abc import Hashable, Sequence
from dataclasses import dataclass

from transmobil.conformal..cqr import CQRCalibration, apply_cqr, calibrate_cqr


@dataclass(frozen=True)
class MondrianCalibration:
    """Global and sufficiently populated group-specific calibrations."""

    alpha: float
    min_group_size: int
    global_calibration: CQRCalibration
    group_calibrations: dict[Hashable, CQRCalibration]
    group_counts: dict[Hashable, int]
    fallback_groups: tuple[Hashable, ...]


def calibrate_mondrian_cqr(
    y_true: Sequence[float],
    q_lower: Sequence[float],
    q_upper: Sequence[float],
    groups: Sequence[Hashable],
    *,
    alpha: float = 0.10,
    min_group_size: int = 100,
) -> MondrianCalibration:
    """Fit global CQR and group-specific corrections where sample size permits."""
    if isinstance(min_group_size, bool) or not isinstance(min_group_size, int):
        raise ValueError("min_group_size doit être un entier.")
    if min_group_size < 1:
        raise ValueError("min_group_size doit être supérieur ou égal à 1.")

    if len(groups) == 0:
        raise ValueError("groups ne doit pas être vide.")
    if not (len(y_true) == len(q_lower) == len(q_upper) == len(groups)):
        raise ValueError("Toutes les séquences doivent avoir la même longueur.")

    global_calibration = calibrate_cqr(y_true, q_lower, q_upper, alpha)

    indices_by_group: dict[Hashable, list[int]] = {}
    for index, group in enumerate(groups):
        try:
            indices_by_group.setdefault(group, []).append(index)
        except TypeError as exc:
            raise ValueError("Chaque étiquette de groupe doit être hashable.") from exc

    group_calibrations: dict[Hashable, CQRCalibration] = {}
    group_counts = {
        group: len(indices) for group, indices in indices_by_group.items()
    }
    fallback_groups: list[Hashable] = []

    for group, indices in indices_by_group.items():
        if len(indices) < min_group_size:
            fallback_groups.append(group)
            continue

        group_calibrations[group] = calibrate_cqr(
            [y_true[index] for index in indices],
            [q_lower[index] for index in indices],
            [q_upper[index] for index in indices],
            alpha,
        )

    return MondrianCalibration(
        alpha=alpha,
        min_group_size=min_group_size,
        global_calibration=global_calibration,
        group_calibrations=group_calibrations,
        group_counts=group_counts,
        fallback_groups=tuple(fallback_groups),
    )


def apply_mondrian_cqr(
    q_lower: Sequence[float],
    q_upper: Sequence[float],
    groups: Sequence[Hashable],
    calibration: MondrianCalibration,
) -> list[tuple[float, float] | None]:
    """Apply group-specific corrections, falling back to global CQR if needed."""
    if len(groups) == 0:
        raise ValueError("groups ne doit pas être vide.")
    if not (len(q_lower) == len(q_upper) == len(groups)):
        raise ValueError("Toutes les séquences doivent avoir la même longueur.")

    intervals: list[tuple[float, float] | None] = []
    for lower, upper, group in zip(q_lower, q_upper, groups, strict=True):
        try:
            selected_calibration = calibration.group_calibrations.get(
                group, calibration.global_calibration
            )
        except TypeError as exc:
            raise ValueError(
                "Chaque etiquette de groupe doit etre hashable."
            ) from exc
        interval = apply_cqr([lower], [upper], selected_calibration)[0]
        intervals.append(interval)

    return intervals
