"""Croisement des quantiles avant / après correction (T13), sur septembre.
Usage : PYTHONPATH=src python notebooks/crossing.py
Utilise les meilleurs paramètres LightGBM si docs/best_params_lgbm.json existe (sorti de T11).
"""

import json
from pathlib import Path

import numpy as np

from transmobil.data import load_trips, temporal_split
from transmobil.metrics import coverage, mean_width, pinball, winkler
from transmobil.quantile import QUANTILES, BoostedQuantile, crossing_rate, sort_quantiles

train, calib, valid = temporal_split(load_trips())
y = valid["duration_min"].to_numpy()

kwargs = {}
cfg = Path("docs/best_params_lgbm.json")
if cfg.exists():
    saved = json.loads(cfg.read_text())
    kwargs = {
        "params": saved["params"],
        "rounds": {float(k): v for k, v in saved["rounds"].items()},
    }
P = BoostedQuantile(**kwargs).fit(train).predict(valid)
S = sort_quantiles(P)


def report(name, Q):
    mean_pin = np.mean([pinball(y, Q[t], t) for t in QUANTILES])
    lo, hi = Q[0.05].to_numpy(), Q[0.95].to_numpy()
    print(
        f"{name:7s} | croisement {crossing_rate(Q):6.2%} | pinball moy. {mean_pin:.4f}"
        f" | couverture {coverage(y, lo, hi):.3f} | largeur {mean_width(lo, hi):.1f}"
        f" | Winkler {winkler(y, lo, hi):.1f}"
    )


report("avant", P)
report("après", S)
