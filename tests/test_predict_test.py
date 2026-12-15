"""Format de predictions.csv (T22) : vérifié avant l'envoi au correcteur automatique."""

import pandas as pd
import pytest

from test_pipeline import nine_months
from transmobil.data import temporal_split
from transmobil.predict_test import OUT_COLS, check_predictions, fit_final_calibration, predict_test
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
