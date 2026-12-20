"""Correspondances (bonus multi-segments) : recherche des arrêts communs et Bonferroni."""

import numpy as np
import pandas as pd
import pytest

from transmobil.api.journeys import (
    TRANSFER_WAIT_MIN,
    combine,
    leg_confidence,
    transfer_candidates,
)
from transmobil.api.network import Network


@pytest.fixture
def net(tmp_path):
    pd.DataFrame(
        {
            "stop_id": [f"S00{i}" for i in range(1, 8)],
            "stop_name": list("ABCDEFG"),
            "commune": ["X"] * 7,
            "lat": [14.6] * 7,
            "lon": [-17.4] * 7,
        }
    ).to_csv(tmp_path / "stops.csv", index=False)
    pd.DataFrame(
        {
            "line_id": ["L01", "L02", "L03"],
            "mode": ["brt", "bus", "minibus"],
            "n_stops": [4, 4, 3],
            "length_km": [6.0, 6.0, 4.0],
            "stop_sequence": [
                "S001 > S002 > S003 > S004",  # A -> D
                "S007 > S004 > S005 > S006",  # G -> F, croise L01 en S004
                "S002 > S005 > S006",  # croise L01 en S002 et L02 en S005
            ],
        }
    ).to_csv(tmp_path / "lines.csv", index=False)
    return Network(tmp_path)


def test_leg_confidence_is_bonferroni():
    assert leg_confidence(0.90) == pytest.approx(0.95)
    assert leg_confidence(0.80) == pytest.approx(0.90)


def test_combine_adds_bounds_and_wait():
    lo, hi = combine(10, 20, 5, 15)
    assert (lo, hi) == (15 + TRANSFER_WAIT_MIN, 35 + TRANSFER_WAIT_MIN)


def test_candidates_pick_shortest_common_stop(net):
    cands = transfer_candidates(net, "S001", "S006")
    assert {(c.first.line_id, c.transfer_stop, c.second.line_id) for c in cands} == {
        ("L01", "S004", "L02"),  # 3 + 2 arrêts
        ("L01", "S002", "L03"),  # 1 + 2 arrêts
    }
    assert cands[0].transfer_stop == "S002" and cands[0].n_stops == 3


def test_no_transfer_when_a_line_is_direct(net):
    # L01 relie S001 et S003 directement : aucune correspondance proposée sur L01
    assert transfer_candidates(net, "S001", "S003") == []


def test_bonferroni_covers_sum_even_when_legs_are_dependent():
    """Deux tronçons fortement corrélés, intervalles exacts au niveau 1 - α/2 chacun :
    la somme est couverte au moins à 1 - α."""
    rng = np.random.default_rng(0)
    alpha, n = 0.10, 200_000
    common = rng.normal(size=n)
    d1 = 20 + 4 * (0.8 * common + 0.6 * rng.normal(size=n))
    d2 = 15 + 3 * (0.8 * common + 0.6 * rng.normal(size=n))
    lo1, hi1 = np.quantile(d1, [alpha / 4, 1 - alpha / 4])
    lo2, hi2 = np.quantile(d2, [alpha / 4, 1 - alpha / 4])
    lo, hi = combine(lo1, hi1, lo2, hi2, wait=0.0)
    coverage = np.mean((d1 + d2 >= lo) & (d1 + d2 <= hi))
    assert coverage >= 1 - alpha
