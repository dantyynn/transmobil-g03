import pytest

from transmobil.conformal..mondrian import (
    apply_mondrian_cqr,
    calibrate_mondrian_cqr,
)


def test_group_specific_calibrations_are_created() -> None:
    y_true = [10.0, 12.0, 14.0, 20.0, 25.0, 30.0]
    q_lower = [9.0, 11.0, 13.0, 18.0, 23.0, 28.0]
    q_upper = [11.0, 13.0, 15.0, 22.0, 27.0, 32.0]
    groups = ["bus", "bus", "bus", "brt", "brt", "brt"]

    calibration = calibrate_mondrian_cqr(
        y_true, q_lower, q_upper, groups, alpha=0.2, min_group_size=3
    )

    assert set(calibration.group_calibrations) == {"bus", "brt"}
    assert calibration.group_counts == {"bus": 3, "brt": 3}
    assert calibration.fallback_groups == ()


def test_small_group_uses_global_fallback() -> None:
    y_true = [10.0, 12.0, 14.0, 20.0, 25.0]
    q_lower = [9.0, 11.0, 13.0, 18.0, 23.0]
    q_upper = [11.0, 13.0, 15.0, 22.0, 27.0]
    groups = ["bus", "bus", "bus", "brt", "brt"]

    calibration = calibrate_mondrian_cqr(
        y_true, q_lower, q_upper, groups, alpha=0.2, min_group_size=3
    )

    assert "bus" in calibration.group_calibrations
    assert "brt" not in calibration.group_calibrations
    assert calibration.fallback_groups == ("brt",)
    assert calibration.group_counts["brt"] == 2


def test_unknown_group_uses_global_fallback() -> None:
    y_true = [10.0, 12.0, 14.0]
    q_lower = [9.0, 11.0, 13.0]
    q_upper = [11.0, 13.0, 15.0]
    groups = ["bus", "bus", "bus"]

    calibration = calibrate_mondrian_cqr(
        y_true, q_lower, q_upper, groups, alpha=0.2, min_group_size=2
    )

    intervals = apply_mondrian_cqr(
        [100.0], [110.0], ["unknown"], calibration
    )

    expected = (
        100.0 - calibration.global_calibration.correction,
        110.0 + calibration.global_calibration.correction,
    )
    assert intervals == [expected]


def test_group_specific_correction_is_applied() -> None:
    y_true = [10.0, 12.0, 14.0, 20.0, 25.0, 30.0]
    q_lower = [9.0, 11.0, 13.0, 18.0, 23.0, 28.0]
    q_upper = [11.0, 13.0, 15.0, 22.0, 27.0, 32.0]
    groups = ["bus", "bus", "bus", "brt", "brt", "brt"]

    calibration = calibrate_mondrian_cqr(
        y_true, q_lower, q_upper, groups, alpha=0.2, min_group_size=3
    )

    intervals = apply_mondrian_cqr(
        [100.0, 100.0],
        [110.0, 110.0],
        ["bus", "brt"],
        calibration,
    )

    for interval, group in zip(intervals, ["bus", "brt"], strict=True):
        correction = calibration.group_calibrations[group].correction
        assert interval == (100.0 - correction, 110.0 + correction)


def test_empty_groups_are_rejected() -> None:
    with pytest.raises(ValueError, match="vide"):
        calibrate_mondrian_cqr([], [], [], [], min_group_size=1)

    calibration = calibrate_mondrian_cqr(
        [10.0], [9.0], [11.0], ["bus"], min_group_size=1
    )

    with pytest.raises(ValueError, match="vide"):
        apply_mondrian_cqr([], [], [], calibration)


def test_inconsistent_lengths_are_rejected() -> None:
    with pytest.raises(ValueError, match="longueur"):
        calibrate_mondrian_cqr(
            [10.0, 12.0], [9.0], [11.0, 13.0], ["bus", "bus"]
        )

    calibration = calibrate_mondrian_cqr(
        [10.0], [9.0], [11.0], ["bus"], min_group_size=1
    )

    with pytest.raises(ValueError, match="longueur"):
        apply_mondrian_cqr([9.0, 10.0], [11.0], ["bus"], calibration)


@pytest.mark.parametrize("min_group_size", [0, -1, 1.5, True])
def test_invalid_min_group_size_is_rejected(min_group_size: object) -> None:
    with pytest.raises(ValueError):
        calibrate_mondrian_cqr(
            [10.0], [9.0], [11.0], ["bus"], min_group_size=min_group_size
        )


def test_unhashable_group_is_rejected_during_calibration() -> None:
    with pytest.raises(ValueError, match="hashable"):
        calibrate_mondrian_cqr(
            [10.0], [9.0], [11.0], [["bus"]], min_group_size=1
        )


def test_unhashable_group_is_rejected_during_application() -> None:
    calibration = calibrate_mondrian_cqr(
        [10.0], [9.0], [11.0], ["bus"], min_group_size=1
    )

    with pytest.raises(ValueError, match="hashable"):
        apply_mondrian_cqr([9.0], [11.0], [["bus"]], calibration)



def test_negative_group_correction_returns_none_for_empty_interval() -> None:
    y_true = [10.0, 12.0, 14.0, 16.0, 18.0]
    q_lower = [9.0, 11.0, 13.0, 15.0, 17.0]
    q_upper = [11.0, 13.0, 15.0, 17.0, 19.0]
    groups = ["bus"] * 5

    calibration = calibrate_mondrian_cqr(
        y_true,
        q_lower,
        q_upper,
        groups,
        alpha=0.2,
        min_group_size=5,
    )

    assert calibration.group_calibrations["bus"].correction == -1.0

    intervals = apply_mondrian_cqr(
        [100.0], [100.5], ["bus"], calibration
    )

    assert intervals == [None]
