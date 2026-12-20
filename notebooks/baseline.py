"""Évalue la baseline (T08) : entraînement sur janv.-juil., évaluation sur septembre.
Usage : PYTHONPATH=src python notebooks/baseline.py
"""

from transmobil.data import load_trips, temporal_split
from transmobil.metrics import coverage, coverage_by_segment, mean_width, winkler
from transmobil.quantile.baseline import Baseline

train, calib, valid = temporal_split(load_trips())
model = Baseline().fit(train)
point, lo, hi = model.predict(valid)
y = valid["duration_min"].to_numpy()

print(f"sigma global estimé sur l'entraînement : {model.sigma_:.1f} min")
print("\nVALIDATION (septembre), cible de couverture = 0.90")
print(f"  couverture   : {coverage(y, lo, hi):.3f}")
print(f"  largeur moy. : {mean_width(lo, hi):.1f} min")
print(f"  Winkler      : {winkler(y, lo, hi):.1f}")
print(f"  part des bornes basses négatives : {(lo < 0).mean():.1%}")

hour = valid["departure_ts"].dt.hour
pointe = hour.isin([7, 8, 17, 18, 19]).map({True: "pointe", False: "creuse"})
for name, seg in [("mode", valid["mode"]), ("météo", valid["weather"]), ("heure", pointe)]:
    print(f"\nCouverture par {name} :")
    print(coverage_by_segment(y, lo, hi, seg).round(3).to_string())
