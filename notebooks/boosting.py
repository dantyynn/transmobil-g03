"""Boosting quantile (T11) : réglage Optuna (30 essais) puis évaluation sur septembre.
Usage : PYTHONPATH=src python notebooks/boosting.py [nb_essais]     (30 par défaut, 5 pour tester)
Écrit : docs/optuna_trials.csv et docs/best_params_lgbm.json
"""

import json
import sys
import time
from pathlib import Path

import numpy as np

from transmobil.data import load_trips, temporal_split
from transmobil.metrics import coverage, coverage_by_segment, mean_width, pinball, winkler
from transmobil.quantile import QUANTILES, BoostedQuantile
from transmobil.quantile.boosting import tune

n_trials = int(sys.argv[1]) if len(sys.argv) > 1 else 30
train, calib, valid = temporal_split(load_trips())
y = valid["duration_min"].to_numpy()

t0 = time.time()
params, rounds, trials = tune(train, n_trials=n_trials)
print(f"Réglage terminé : {n_trials} essais en {time.time() - t0:.0f} s")
print(
    "Meilleurs paramètres :",
    {k: round(v, 4) if isinstance(v, float) else v for k, v in params.items()},
)
print("Nombre d'arbres par quantile :", rounds)
Path("docs").mkdir(exist_ok=True)
trials.to_csv("docs/optuna_trials.csv", index=False)
Path("docs/best_params_lgbm.json").write_text(
    json.dumps({"params": params, "rounds": {str(k): v for k, v in rounds.items()}}, indent=2)
)

t0 = time.time()
model = BoostedQuantile(params=params, rounds=rounds).fit(train)
P = model.predict(valid)
print(f"\nModèle final ajusté en {time.time() - t0:.0f} s")
print("Pinball par quantile :", {t: round(pinball(y, P[t], t), 3) for t in QUANTILES})
print("Pinball moyenne      :", round(np.mean([pinball(y, P[t], t) for t in QUANTILES]), 3))
print(f"Taux de croisement   : {(np.diff(P.to_numpy(), axis=1) < 0).any(axis=1).mean():.2%}")
lo, hi = P[0.05].to_numpy(), P[0.95].to_numpy()
print(
    f"Intervalle [q05, q95] BRUT : couverture {coverage(y, lo, hi):.3f}"
    f" | largeur {mean_width(lo, hi):.1f} min | Winkler {winkler(y, lo, hi):.1f}"
)
pointe = (
    valid["departure_ts"].dt.hour.isin([7, 8, 17, 18, 19]).map({True: "pointe", False: "creuse"})
)
for nom, seg in [("mode", valid["mode"]), ("météo", valid["weather"]), ("heure", pointe)]:
    print(f"\nCouverture par {nom} :")
    print(coverage_by_segment(y, lo, hi, seg).round(3).to_string())
