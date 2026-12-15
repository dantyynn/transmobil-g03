"""Estime les paramètres de config/simulator.yaml sur les trajets réels janvier-septembre.
Usage : PYTHONPATH=src python notebooks/fit_simulator.py
Régression quantile médiane de log(durée) (robuste aux pannes), puis écart-type robuste
(1,4826 x MAD) des résidus par mode x pointe x météo.
"""

import numpy as np
import statsmodels.formula.api as smf

from transmobil.data import load_trips

t = load_trips()
t["h"] = t["departure_ts"].dt.hour
t["peak"] = t["h"].isin([7, 8, 17, 18, 19])
t["ly"], t["ld"] = np.log(t["duration_min"]), np.log(t["distance_km"])
d = t.dropna(subset=["traffic_index"])
f = (
    "ly ~ C(line_id) + ld + n_stops + traffic_index + C(weather, Treatment('sec'))"
    " + C(event, Treatment('aucun')) + driver_experience_y + vehicle_age_y"
)
fit = smf.quantreg(f, d.sample(100_000, random_state=0)).fit(q=0.5, max_iter=2000)
p = fit.params
print("intercept (L01, sec, aucun) :", round(p["Intercept"], 4))
print("line :", {k.split("T.")[1][:-1]: round(v, 4) for k, v in p.filter(like="line_id").items()})
for name in ("ld", "n_stops", "traffic_index", "driver_experience_y", "vehicle_age_y"):
    print(name, round(p[name], 4))
print({k: round(v, 4) for k, v in p.filter(like="weather").items()})
print({k: round(v, 4) for k, v in p.filter(like="event").items()})
d = d.assign(r=d["ly"] - fit.predict(d))


def mad(s):
    return 1.4826 * np.median(np.abs(s - s.median()))


print(d.groupby(["mode", "peak", "weather"])["r"].apply(mad).unstack().round(3))
for k in (np.log(2),):
    print("part des résidus > log 2 :", round(float((d["r"] > k).mean()), 4))
