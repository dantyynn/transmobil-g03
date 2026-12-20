"""Expérience : intervalles du test caché SANS ACI (aucune durée réelle disponible sur le test).

Question (relecture de B, 15/12) : la CQR statique tombe à 0,84 de couverture sous la dérive ;
quelle calibration donne ~0,90 sur le flux simulé octobre-décembre, sans casser le cas
« pas de dérive » (le barème exige une couverture du test dans [0,88 ; 0,93]) ?

Stratégies comparées, toutes en CQR Mondrian (mode x pointe x météo) :
  - calibration sur août, puis sur août + septembre, au niveau nominal alpha = 0,10 ;
  - niveau global abaissé : alpha' < 0,10 pour tous les trajets ;
  - niveau ciblé : alpha = 0,10 partout, sauf alpha_d pour les lignes touchées par la dérive
    (ligne inconnue + ses concurrentes, repérées sans cible, voir `lignes_derive`).

Deux flux simulés : AVEC dérive (data/sim/trips_2025.parquet, mois 10-12) et SANS dérive
(data/sim/trips_q4_sans_derive.parquet, scénario `sans_derive`). Le second sert de garde-fou :
une stratégie qui sur-couvre quand la dérive n'a pas lieu (> 0,93) est rejetée.

    PYTHONPATH=src python notebooks/derive_test_cache.py
Sortie : docs/derive_test_cache.csv
"""

from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from transmobil.data import TARGET, load_trips
from transmobil.metrics import coverage, mean_width, rolling_coverage, winkler
from transmobil.pipeline import ALPHA, Paths, predict_sorted
from transmobil.predict_test import fit_final_calibration, interval_bounds, lignes_derive

paths = Paths()
bundle = joblib.load(paths.models_file)
calib = joblib.load(paths.calib_file)
model = bundle["models"][calib["primary"]]
trips = load_trips(paths.data_dir)
lines = pd.read_csv(paths.data_dir / "lines.csv")

flux = {}
for nom, fichier in [
    ("derive", paths.sim_trips),
    ("sans_derive", Path("data/sim/trips_q4_sans_derive.parquet")),
]:
    df = pd.read_parquet(fichier)
    df = df[df["departure_ts"].dt.month >= 10].sort_values("departure_ts").reset_index(drop=True)
    P, _ = predict_sorted(model, df)
    flux[nom] = (df, P)
    print(f"flux {nom} : {len(df)} trajets, lignes touchées repérées : {lignes_derive(df, lines)}")

alphas = [0.10, 0.09, 0.08, 0.07, 0.06]
alphas_cibles = [0.10, 0.05, 0.03, 0.02, 0.01]
cals = {}
for mois in ([8], [8, 9]):
    cal_df = trips[trips["departure_ts"].dt.month.isin(mois)]
    for a in sorted(set(alphas) | set(alphas_cibles)):
        cals[(tuple(mois), a)] = fit_final_calibration(model, cal_df, alpha=a)


def mesure(nom, df, lo, hi, touchees) -> dict:
    y = df[TARGET].to_numpy()
    m = df["line_id"].isin(touchees).to_numpy()
    roll = rolling_coverage(y, lo, hi, df["departure_ts"])
    return {
        "flux": nom,
        "couverture": coverage(y, lo, hi),
        "min_glissant_7j": float(roll.min()),
        "largeur": mean_width(lo, hi),
        "winkler": winkler(y, lo, hi, ALPHA),
        "couv_lignes_touchees": coverage(y[m], lo[m], hi[m]) if m.any() else np.nan,
        "couv_autres_lignes": coverage(y[~m], lo[~m], hi[~m]),
    }


rows = []
for mois in ([8], [8, 9]):
    for nom, (df, P) in flux.items():
        touchees = lignes_derive(df, lines)
        for a in alphas:  # niveau global
            lo, hi = interval_bounds(P, df, cals[(tuple(mois), a)])
            rows.append(
                {"calibration": mois, "strategie": "globale", "alpha": a, "alpha_derive": a}
                | mesure(nom, df, lo, hi, touchees)
            )
        for ad in alphas_cibles[1:]:  # niveau ciblé
            lo, hi = interval_bounds(
                P, df, cals[(tuple(mois), ALPHA)], cals[(tuple(mois), ad)], touchees
            )
            rows.append(
                {"calibration": mois, "strategie": "ciblee", "alpha": ALPHA, "alpha_derive": ad}
                | mesure(nom, df, lo, hi, touchees)
            )

res = pd.DataFrame(rows)
res["calibration"] = res["calibration"].map(lambda m: "+".join(map(str, m)))
res.round(4).to_csv("docs/derive_test_cache.csv", index=False)
large = res.pivot_table(
    index=["calibration", "strategie", "alpha", "alpha_derive"],
    columns="flux",
    values=["couverture", "min_glissant_7j", "largeur", "couv_lignes_touchees"],
)
pd.set_option("display.width", 200)
print(large.round(3).to_string())
