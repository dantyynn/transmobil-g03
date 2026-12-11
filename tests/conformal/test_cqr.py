import math

import pytest

from transmobil.conformal..cqr import apply_cqr, calibrate_cqr


def test_cqr_scores_and_finite_sample_correction():
    y_true = [12.0, 20.0, 30.0, 40.0, 50.0]
    q_lower = [10.0, 18.0, 28.0, 38.0, 48.0]
    q_upper = [14.0, 22.0, 32.0, 42.0, 52.0]

    result = calibrate_cqr(y_true, q_lower, q_upper, alpha=0.20)

    assert result.scores == (-2.0, -2.0, -2.0, -2.0, -2.0)
    assert result.rank == 5
    assert result.correction == -2.0
    assert result.n_samples == 5


def test_cqr_correction_at_90_percent():
    y_true = [10.0 * i for i in range(1, 20)]
    q_lower = [value - 2.0 for value in y_true]
    q_upper = [value + 2.0 for value in y_true]

    result = calibrate_cqr(y_true, q_lower, q_upper, alpha=0.10)

    assert result.rank == 18
    assert result.correction == -2.0


def test_cqr_small_sample_returns_infinite_correction():
    result = calibrate_cqr(
        y_true=[10.0, 20.0],
        q_lower=[8.0, 18.0],
        q_upper=[12.0, 22.0],
        alpha=0.10,
    )

    assert result.rank == 3
    assert math.isinf(result.correction)


def test_apply_cqr_expands_interval():
    calibration = calibrate_cqr(
        y_true=[10.0, 20.0, 30.0, 40.0, 50.0],
        q_lower=[8.0, 18.0, 28.0, 38.0, 48.0],
        q_upper=[12.0, 22.0, 32.0, 42.0, 52.0],
        alpha=0.20,
    )

    intervals = apply_cqr([100.0], [120.0], calibration)

    assert intervals == [(102.0, 118.0)]


def test_negative_correction_is_not_clamped_to_zero():
    calibration = calibrate_cqr(
        y_true=[10.0, 20.0, 30.0, 40.0, 50.0],
        q_lower=[8.0, 18.0, 28.0, 38.0, 48.0],
        q_upper=[12.0, 22.0, 32.0, 42.0, 52.0],
        alpha=0.20,
    )

    assert calibration.correction == -2.0
    assert apply_cqr([100.0], [120.0], calibration) == [(102.0, 118.0)]


@pytest.mark.parametrize("alpha", [0.0, 1.0, -0.1, 1.1, float("nan")])
def test_invalid_alpha_is_rejected(alpha):
    with pytest.raises(ValueError):
        calibrate_cqr([10.0], [8.0], [12.0], alpha=alpha)


def test_different_sequence_lengths_are_rejected():
    with pytest.raises(ValueError):
        calibrate_cqr([10.0, 20.0], [8.0], [12.0, 22.0])


def test_invalid_interval_is_rejected():
    with pytest.raises(ValueError):
        calibrate_cqr([10.0], [15.0], [12.0])


def test_non_finite_values_are_rejected():
    with pytest.raises(ValueError):
        calibrate_cqr([float("nan")], [8.0], [12.0])


def test_empty_calibration_data_is_rejected():
    with pytest.raises(ValueError):
        calibrate_cqr([], [], [])



def test_negative_correction_returns_none_for_empty_interval():
    y_true = [10.0, 12.0, 14.0, 16.0, 18.0]
    q_lower = [9.0, 11.0, 13.0, 15.0, 17.0]
    q_upper = [11.0, 13.0, 15.0, 17.0, 19.0]

    calibration = calibrate_cqr(
        y_true, q_lower, q_upper, alpha=0.2
    )

    assert calibration.correction == -1.0
    assert apply_cqr([100.0], [100.5], calibration) == [None]
