"""Format de predictions.csv (T22) : vérifié avant l'envoi au correcteur automatique."""

import pandas as pd
import pytest

from test_pipeline import nine_months
from transmobil.data import temporal_split
from transmobil.predict_test import (
    OUT_COLS,
    check_predictions,
    fit_final_calibration,
    lignes_derive,
    predict_test,
)
from transmobil.quantile import LinearQuantile


def test_predictions_format_and_unseen_line():
    train, calib, valid = temporal_split(nine_months())
    model = LinearQuantile(backend="numpy", max_iter=50).fit(train)
    mondrian = fit_final_calibration(model, calib)
    test = valid.drop(columns=["duration_min"]).copy()
    test.loc[test.index[:5], "line_id"] = "L16"  # nouvelle ligne BRT jamais vue
    out = predict_test(test, model, mondrian)
    assert list(out.columns) == OUT_COLS and len(out) == len(test)


def test_check_predictions_rejects_inverted_interval():
    bad = pd.DataFrame(
        {"trip_id": ["a"], "q05": [1.0], "q50": [2.0], "q95": [3.0], "lower": [5.0], "upper": [4.0]}
    )
    with pytest.raises(AssertionError):
        check_predictions(bad, 1)


LINES = pd.DataFrame(
    {
        "line_id": ["L01", "L04", "L05", "L09"],
        "mode": ["brt", "bus", "bus", "minibus"],
        "stop_sequence": ["S1 > S2 > S3", "S2 > S3 > S7", "S1 > S2 > S3 > S4", "S8 > S9"],
    }
)


def test_lignes_derive_repere_nouvelle_ligne_et_concurrentes():
    test = pd.DataFrame(
        {
            "line_id": ["L16", "L16", "L09"],
            "origin_stop": ["S1", "S2", "S8"],
            "dest_stop": ["S4", "S3", "S9"],
        }
    )
    # corridor {S1..S4} : L05 partage 4 arrêts, L04 2, L09 aucun ; L01 est un BRT, exclu
    assert lignes_derive(test, LINES) == ["L16", "L05", "L04"]
    assert lignes_derive(test[test["line_id"] == "L09"], LINES) == []


def test_niveau_derive_elargit_seulement_les_lignes_touchees():
    train, calib, valid = temporal_split(nine_months())
    model = LinearQuantile(backend="numpy", max_iter=50).fit(train)
    nominal = fit_final_calibration(model, calib)
    exigeant = fit_final_calibration(model, calib, alpha=0.02)
    test = valid.drop(columns=["duration_min"]).copy()
    touchee = test["line_id"].iloc[0]
    base = predict_test(test, model, nominal)
    out = predict_test(test, model, nominal, exigeant, [touchee])
    m = (test["line_id"] == touchee).to_numpy()
    largeur = lambda d: (d["upper"] - d["lower"]).to_numpy()  # noqa: E731
    assert (largeur(out)[m] >= largeur(base)[m] - 1e-9).all()
    assert largeur(out)[m].mean() > largeur(base)[m].mean()
    assert (largeur(out)[~m] == largeur(base)[~m]).all()
