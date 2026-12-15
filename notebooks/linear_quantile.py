"""Évalue la régression quantile linéaire (T10) : entraînement janv.-juil., test sur septembre.
Usage : PYTHONPATH=src python notebooks/linear_quantile.py [log|brut|les-deux]
"""

import time

import numpy as np

from transmobil.data import load_trips, temporal_split
from transmobil.metrics import coverage, coverage_by_segment, mean_width, pinball, winkler
from transmobil.quantile import QUANTILES, LinearQuantile
from transmobil.quantile.baseline import Baseline

train, calib, valid = temporal_split(load_trips())
y = valid["duration_min"].to_numpy()

results = {}
import sys

TARGETS = {"log": [True], "brut": [False], "les-deux": [False, True]}[
    sys.argv[1] if len(sys.argv) > 1 else "log"
]
for log_target in TARGETS:
    name = "log(durée)" if log_target else "durée brute"
    t0 = time.time()
    model = LinearQuantile(log_target=log_target).fit(train)
    P = model.predict(valid)
    results[name] = P
    print(f"\n=== Cible : {name}  (ajusté en {time.time() - t0:.0f} s) ===")
    print("Pinball par quantile :", {t: round(pinball(y, P[t], t), 3) for t in QUANTILES})
    print("Pinball moyenne      :", round(np.mean([pinball(y, P[t], t) for t in QUANTILES]), 3))
    # croisement : une ligne où un quantile plus haut est PLUS BAS que le précédent
    cross = (np.diff(P.to_numpy(), axis=1) < 0).any(axis=1).mean()
    print(f"Taux de croisement   : {cross:.2%}")
    lo, hi = P[0.05].to_numpy(), P[0.95].to_numpy()
    print(
        f"Intervalle [q05, q95] BRUT (non calibré) : couverture {coverage(y, lo, hi):.3f}"
        f" | largeur {mean_width(lo, hi):.1f} min | Winkler {winkler(y, lo, hi):.1f}"
    )

# Comparaison avec la baseline
_, blo, bhi = Baseline().fit(train).predict(valid)
print(
    f"\nRappel baseline : couverture {coverage(y, blo, bhi):.3f}"
    f" | largeur {mean_width(blo, bhi):.1f} | Winkler {winkler(y, blo, bhi):.1f}"
)

# Détail du meilleur modèle
if "log(durée)" not in results:
    raise SystemExit
P = results["log(durée)"]
lo, hi = P[0.05].to_numpy(), P[0.95].to_numpy()
pointe = (
    valid["departure_ts"].dt.hour.isin([7, 8, 17, 18, 19]).map({True: "pointe", False: "creuse"})
)
for nom, seg in [("mode", valid["mode"]), ("météo", valid["weather"]), ("heure", pointe)]:
    print(f"\nCouverture par {nom} (modèle log) :")
    print(coverage_by_segment(y, lo, hi, seg).round(3).to_string())
