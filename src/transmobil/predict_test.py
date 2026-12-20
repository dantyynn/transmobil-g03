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
    rejeu et dans l'API, à partir des retours réels). Pour compenser la dérive, le niveau est
    ajusté sans cible (notebooks/derive_test_cache.py, docs/derive_test_cache.csv) :
      * nouvelle ligne repérée (absente de lines.csv) : alpha = ALPHA_DERIVE pour elle et ses 3
        concurrentes (arrêts partagés), alpha = 0,10 ailleurs. Flux simulé : 0,905 avec dérive,
        0,890 sans dérive ;
      * aucune ligne nouvelle : alpha = ALPHA_SANS_REPERE pour tous (0,882 avec dérive, 0,921
        sans), pour rester dans [0,88 ; 0,93] que la dérive ait lieu ou non.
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

ALPHA_DERIVE = 0.02  # lignes touchées par la dérive (nouvelle ligne + concurrentes)
ALPHA_SANS_REPERE = 0.07  # repli si aucune ligne nouvelle n'est repérée dans le test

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


def fit_final_calibration(
    model, calib_df: pd.DataFrame, alpha: float = ALPHA
) -> MondrianCalibration:
    P, _ = predict_sorted(model, calib_df)
    return calibrate_mondrian_cqr(
        calib_df[TARGET].tolist(),
        P[LO_Q].tolist(),
        P[HI_Q].tolist(),
        segment_labels(calib_df).tolist(),
        alpha=alpha,
        min_group_size=200,
    )


def lignes_derive(df: pd.DataFrame, lines: pd.DataFrame, n_concurrentes: int = 3) -> list[str]:
    """Lignes touchées par la dérive, repérées SANS la cible : les lignes absentes du référentiel
    (nouvelle ligne) et les `n_concurrentes` lignes non BRT qui partagent le plus d'arrêts avec
    elles (arrêts vus comme origine ou destination de leurs trajets). Liste vide si aucune
    ligne nouvelle."""
    connues = set(lines["line_id"])
    nouvelles = sorted(set(df["line_id"]) - connues)
    if not nouvelles:
        return []
    sel = df["line_id"].isin(nouvelles)
    corridor = set(df.loc[sel, "origin_stop"]) | set(df.loc[sel, "dest_stop"])
    partages = {
        r.line_id: len(corridor & set(r.stop_sequence.split(" > ")))
        for r in lines.itertuples()
        if r.mode != "brt"
    }
    concurrentes = sorted(
        (lid for lid, k in partages.items() if k > 0), key=lambda lid: (-partages[lid], lid)
    )[:n_concurrentes]
    return nouvelles + concurrentes


def interval_bounds(
    P: pd.DataFrame,
    df: pd.DataFrame,
    mondrian: MondrianCalibration,
    mondrian_derive: MondrianCalibration | None = None,
    touchees=(),
) -> tuple[np.ndarray, np.ndarray]:
    """Bornes CQR Mondrian ; les trajets des lignes `touchees` reçoivent la calibration
    `mondrian_derive` (niveau plus exigeant), les autres la calibration nominale."""
    groups = segment_labels(df)
    lo, hi = mondrian_bounds(mondrian, P[LO_Q], P[HI_Q], groups)
    if mondrian_derive is not None and len(touchees):
        m = df["line_id"].isin(list(touchees)).to_numpy()
        if m.any():
            lo_d, hi_d = mondrian_bounds(mondrian_derive, P[LO_Q][m], P[HI_Q][m], groups[m])
            lo[m], hi[m] = lo_d, hi_d
    return lo, hi


def predict_test(
    test: pd.DataFrame,
    model,
    mondrian: MondrianCalibration,
    mondrian_derive: MondrianCalibration | None = None,
    touchees=(),
) -> pd.DataFrame:
    P, _ = predict_sorted(model, test)
    lo, hi = interval_bounds(P, test, mondrian, mondrian_derive, touchees)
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
    test = read_test(args.input)
    touchees = lignes_derive(test, pd.read_csv(paths.data_dir / "lines.csv"))
    if touchees:
        mondrian = fit_final_calibration(model, cal_df)
        out = predict_test(
            test, model, mondrian, fit_final_calibration(model, cal_df, ALPHA_DERIVE), touchees
        )
        regle = f"alpha {ALPHA_DERIVE} sur {touchees}, {ALPHA} ailleurs"
    else:
        out = predict_test(test, model, fit_final_calibration(model, cal_df, ALPHA_SANS_REPERE))
        regle = f"aucune ligne nouvelle : alpha {ALPHA_SANS_REPERE} partout"
    out.round(3).to_csv(args.output, index=False)
    print(
        f"{len(out)} prédictions -> {args.output} | modèle {calib['primary']} | "
        f"calibration mois {months} ({len(cal_df)} trajets) | {regle} | "
        f"largeur moyenne {(out['upper'] - out['lower']).mean():.1f} min"
    )


if __name__ == "__main__":
    main()
