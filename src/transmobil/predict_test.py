"""Prédictions sur le jeu de test caché (T22) : test_cache.csv -> predictions.csv.

    python -m transmobil.predict_test --input test_cache.csv --output predictions.csv

Format imposé : trip_id, q05, q50, q95, lower, upper.

Choix pour le test (octobre-décembre, avec dérive) :
  - modèle quantile principal (choisi sur août par `calibrate`), quantiles triés ;
  - CQR Mondrian RECALIBRÉE sur août + septembre. Septembre a servi à valider la méthode ; une fois
    la méthode figée, l'utiliser aussi en calibration donne 2x plus de points et des scores plus
    récents, donc plus proches du test. Le modèle n'a vu ni août ni septembre : la calibration
    reste sur des données non vues (condition de la garantie conforme).
  - aucune cible n'est disponible sur le test : l'ACI ne peut pas tourner ici (il tourne dans le
    rejeu et dans l'API, à partir des retours réels).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from transmobil.conformal import MondrianCalibration, calibrate_mondrian_cqr
from transmobil.data import TARGET, load_trips
from transmobil.data.segments import segment_labels
from transmobil.intervals import mondrian_bounds
from transmobil.pipeline import ALPHA, HI_Q, LO_Q, Paths, predict_sorted

OUT_COLS = ["trip_id", "q05", "q50", "q95", "lower", "upper"]
REQUIRED = [
    "trip_id",
    "line_id",
    "mode",
    "origin_stop",
    "dest_stop",
    "n_stops",
    "distance_km",
    "departure_ts",
    "weather",
    "event",
    "traffic_index",
    "driver_experience_y",
    "vehicle_age_y",
]


def read_test(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["departure_ts"])
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"Colonnes manquantes dans {path} : {missing}")
    # garde-fou anti-fuite : on retire tout ce qui pourrait contenir la cible
    return df.drop(columns=[c for c in (TARGET, "arrival_ts") if c in df.columns])


def fit_final_calibration(model, calib_df: pd.DataFrame) -> MondrianCalibration:
    P, _ = predict_sorted(model, calib_df)
    return calibrate_mondrian_cqr(
        calib_df[TARGET].tolist(),
        P[LO_Q].tolist(),
        P[HI_Q].tolist(),
        segment_labels(calib_df).tolist(),
        alpha=ALPHA,
        min_group_size=200,
    )


def predict_test(test: pd.DataFrame, model, mondrian: MondrianCalibration) -> pd.DataFrame:
    P, _ = predict_sorted(model, test)
    lo, hi = mondrian_bounds(mondrian, P[LO_Q], P[HI_Q], segment_labels(test))
    out = pd.DataFrame(
        {
            "trip_id": test["trip_id"].to_numpy(),
            "q05": P[0.05].to_numpy(),
            "q50": P[0.5].to_numpy(),
            "q95": P[0.95].to_numpy(),
            "lower": lo,
            "upper": hi,
        }
    )
    check_predictions(out, len(test))
    return out


def check_predictions(out: pd.DataFrame, n: int) -> None:
    """Vérifie le format avant envoi : correction automatique, pas de seconde chance."""
    assert list(out.columns) == OUT_COLS, out.columns
    assert len(out) == n and out["trip_id"].is_unique
    vals = out[OUT_COLS[1:]].to_numpy()
    assert np.isfinite(vals).all(), "valeurs manquantes ou infinies"
    assert (out["q05"] <= out["q50"]).all() and (out["q50"] <= out["q95"]).all()
    assert (out["lower"] <= out["upper"]).all() and (out["lower"] >= 0).all()


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Prédictions sur test_cache.csv")
    ap.add_argument("--input", default="data/raw/test_cache.csv", type=Path)
    ap.add_argument("--output", default="predictions.csv", type=Path)
    ap.add_argument(
        "--calib-months", default="8,9", help="mois de calibration finale (ex. 8 ou 8,9)"
    )
    args = ap.parse_args(argv)

    paths = Paths()
    bundle = joblib.load(paths.models_file)
    calib = joblib.load(paths.calib_file)
    model = bundle["models"][calib["primary"]]
    months = [int(m) for m in args.calib_months.split(",")]
    trips = load_trips(paths.data_dir)
    cal_df = trips[trips["departure_ts"].dt.month.isin(months)]
    mondrian = fit_final_calibration(model, cal_df)

    test = read_test(args.input)
    out = predict_test(test, model, mondrian)
    out.round(3).to_csv(args.output, index=False)
    print(
        f"{len(out)} prédictions -> {args.output} | modèle {calib['primary']} | "
        f"calibration mois {months} ({len(cal_df)} trajets) | "
        f"largeur moyenne {(out['upper'] - out['lower']).mean():.1f} min"
    )
    unseen = sorted(set(test["line_id"]) - set(trips["line_id"]))
    if unseen:
        print(f"ATTENTION : lignes jamais vues à l'entraînement : {unseen}")


if __name__ == "__main__":
    main()
