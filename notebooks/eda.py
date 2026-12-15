"""Analyse exploratoire (T06) sur la période d'ENTRAÎNEMENT uniquement.

On n'utilise ni la calibration ni la validation : les regarder pour faire des choix
reviendrait à tricher (on « verrait » le futur).
Usage (depuis la racine du dépôt) :  PYTHONPATH=src python notebooks/eda.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from transmobil.data import load_trips, temporal_split

OUT = Path("docs/figures")
OUT.mkdir(parents=True, exist_ok=True)
train, _, _ = temporal_split(load_trips())
tr = train.copy()
tr["hour"] = tr.departure_ts.dt.hour
tr["month"] = tr.departure_ts.dt.month
tr["min_km"] = (
    tr.duration_min / tr.distance_km
)  # durée par km : compare des trajets de longueurs différentes
MODES = ["brt", "bus", "minibus"]
WEATHER = ["sec", "pluie_legere", "forte_pluie"]

fig, ax = plt.subplots(2, 3, figsize=(16, 9))

# 1. Distribution de la cible : asymétrique, queue à droite
a = ax[0, 0]
a.hist(tr.duration_min, bins=np.logspace(0, np.log10(300), 80), color="#4c78a8")
a.set_xscale("log")
a.axvline(
    tr.duration_min.mean(), color="red", ls="--", label=f"moyenne {tr.duration_min.mean():.0f}"
)
a.axvline(
    tr.duration_min.median(),
    color="green",
    ls="--",
    label=f"médiane {tr.duration_min.median():.0f}",
)
a.set_title("1. Durée des trajets (échelle log)")
a.set_xlabel("minutes")
a.legend()

# 2. Largeur de l'intervalle q05-q95 par heure : plus large aux heures de pointe
a = ax[0, 1]
g = tr.groupby("hour").duration_min
a.fill_between(
    g.median().index,
    g.quantile(0.05),
    g.quantile(0.95),
    alpha=0.3,
    color="#f58518",
    label="q05 – q95",
)
a.plot(g.median(), color="#f58518", label="médiane")
a.set_title("2. Durée par heure de départ")
a.set_xlabel("heure")
a.set_ylabel("minutes")
a.legend()

# 3. Min/km par mode : le BRT est plus rapide ET plus régulier
a = ax[0, 2]
a.boxplot([tr[tr["mode"] == m].min_km.clip(upper=30) for m in MODES], showfliers=False)
a.set_xticks([1, 2, 3])
a.set_xticklabels(MODES)
a.set_title("3. Minutes par km selon le mode")
a.set_ylabel("min/km")

# 4. Dispersion par météo
a = ax[1, 0]
a.boxplot([tr[tr.weather == w].min_km.clip(upper=40) for w in WEATHER], showfliers=False)
a.set_xticks([1, 2, 3])
a.set_xticklabels(WEATHER)
a.set_title("4. Minutes par km selon la météo")
a.set_ylabel("min/km")

# 5. Valeurs manquantes de traffic_index selon la météo : NON aléatoires
a = ax[1, 1]
miss = [tr[tr.weather == w].traffic_index.isna().mean() * 100 for w in WEATHER]
a.bar(WEATHER, miss, color="#e45756")
a.set_title("5. % de traffic_index manquant par météo")
a.set_ylabel("%")
for i, v in enumerate(miss):
    a.text(i, v + 0.5, f"{v:.1f}%", ha="center")

# 6. Médiane min/km par mois : repérer une éventuelle dérive
a = ax[1, 2]
m = tr.groupby("month").min_km.median()
a.plot(m.index, m.values, marker="o", color="#54a24b")
a.set_title("6. Médiane min/km par mois")
a.set_xlabel("mois")
a.set_ylabel("min/km")

plt.tight_layout()
plt.savefig(OUT / "eda_6_graphiques.png", dpi=110)
print("Figure enregistrée :", OUT / "eda_6_graphiques.png")
