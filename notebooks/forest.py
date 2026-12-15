"""Quantile Regression Forest (T12) : évaluation sur septembre.
Usage : PYTHONPATH=src python notebooks/forest.py
"""

import time

import numpy as np

from transmobil.data import load_trips, temporal_split
from transmobil.metrics import coverage, coverage_by_segment, mean_width, pinball, winkler
from transmobil.quantile import QUANTILES, ForestQuantile, crossing_rate

train, calib, valid = temporal_split(load_trips())
y = valid["duration_min"].to_numpy()

t0 = time.time()
model = ForestQuantile(n_estimators=100, min_samples_leaf=40).fit(train)
print(f"Ajustement ({model.backend}) : {time.time() - t0:.0f} s")
t0 = time.time()
P = model.predict(valid)
print(f"Prédiction sur {len(valid)} trajets : {time.time() - t0:.0f} s")

print("Pinball par quantile :", {t: round(pinball(y, P[t], t), 3) for t in QUANTILES})
print("Pinball moyenne      :", round(np.mean([pinball(y, P[t], t) for t in QUANTILES]), 3))
print(f"Taux de croisement   : {crossing_rate(P):.2%}")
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
