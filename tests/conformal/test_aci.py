from math import inf, nan

import pytest

from transmobil.conformal..aci import initialize_aci, update_aci


def test_initialize_aci_defaults() -> None:
    state = initialize_aci()

    assert state.target_alpha == 0.10
    assert state.current_alpha == 0.10
    assert state.learning_rate == 0.01
    assert state.n_updates == 0
    assert state.n_misses == 0


def test_covered_observation_increases_alpha() -> None:
    state = initialize_aci()
    updated = update_aci(state, (10.0, 20.0), 15.0)

    assert updated.current_alpha == pytest.approx(0.101)
    assert updated.n_updates == 1
    assert updated.n_misses == 0


def test_missed_observation_decreases_alpha() -> None:
    state = initialize_aci()
    updated = update_aci(state, (10.0, 20.0), 25.0)

    assert updated.current_alpha == pytest.approx(0.091)
    assert updated.n_updates == 1
    assert updated.n_misses == 1


def test_empty_interval_counts_as_miss() -> None:
    state = initialize_aci()
    updated = update_aci(state, None, 15.0)

    assert updated.current_alpha == pytest.approx(0.091)
    assert updated.n_misses == 1


def test_infinite_interval_covers_finite_observation() -> None:
    state = initialize_aci()
    updated = update_aci(state, (-inf, inf), 150.0)

    assert updated.n_misses == 0
    assert updated.current_alpha == pytest.approx(0.101)


@pytest.mark.parametrize(
    ("interval", "actual_value"),
    [
        ((-inf, 20.0), 10.0),
        ((10.0, inf), 100.0),
    ],
)
def test_one_sided_infinite_interval(
    interval: tuple[float, float],
    actual_value: float,
) -> None:
    state = initialize_aci()
    updated = update_aci(state, interval, actual_value)

    assert updated.n_misses == 0


def test_alpha_respects_minimum_bound() -> None:
    state = initialize_aci(
        target_alpha=0.10,
        learning_rate=0.5,
        min_alpha=0.05,
        max_alpha=0.95,
    )

    updated = update_aci(state, None, 15.0)

    assert updated.current_alpha == 0.05


def test_alpha_respects_maximum_bound() -> None:
    state = initialize_aci(
        target_alpha=0.90,
        learning_rate=0.5,
        min_alpha=0.05,
        max_alpha=0.95,
    )

    updated = update_aci(state, (10.0, 20.0), 15.0)

    assert updated.current_alpha == 0.95


def test_inverted_interval_is_rejected() -> None:
    state = initialize_aci()

    with pytest.raises(ValueError, match="inferieure"):
        update_aci(state, (20.0, 10.0), 15.0)


def test_nan_interval_bound_is_rejected() -> None:
    state = initialize_aci()

    with pytest.raises(ValueError, match="NaN"):
        update_aci(state, (nan, 20.0), 15.0)


def test_non_finite_actual_value_is_rejected() -> None:
    state = initialize_aci()

    with pytest.raises(ValueError, match="finie"):
        update_aci(state, (10.0, 20.0), inf)


@pytest.mark.parametrize(
    "parameters",
    [
        {"target_alpha": 0.0},
        {"target_alpha": 1.0},
        {"learning_rate": 0.0},
        {"learning_rate": -0.1},
        {"min_alpha": 0.5, "max_alpha": 0.4},
        {"target_alpha": 0.05, "min_alpha": 0.1},
        {"target_alpha": nan},
    ],
)
def test_invalid_initialization_parameters_are_rejected(
    parameters: dict[str, float],
) -> None:
    with pytest.raises(ValueError):
        initialize_aci(**parameters)
