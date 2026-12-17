"""Script de rejeu (EF4.4) : injecte le flux octobre-décembre jour par jour dans l'API.

    python -m transmobil.replay                       # API en mémoire, base data/replay.db neuve
    python -m transmobil.replay --url http://localhost:8000 --per-day 100

Pour chaque jour : on tire `per_day` trajets simulés (avec leur vraie durée), on demande
/predict, puis on renvoie la durée réelle à /feedback (ce qui met à jour l'ACI). En fin de
journée on interroge /coverage. Pour montrer l'effet de l'ACI, on calcule aussi, pour les mêmes
trajets, l'intervalle CQR STATIQUE (calibré sur août, jamais mis à jour).

Sorties : docs/replay_coverage.csv et docs/figures/replay_aci.png.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from transmobil.metrics import rolling_coverage


def make_client(url: str | None, db_path: Path):
    if url:
        import httpx

        return httpx.Client(base_url=url, timeout=30)
    from fastapi.testclient import TestClient

    from transmobil.api.app import create_app

    if db_path.exists():
        db_path.unlink()  # rejeu reproductible : base neuve
    client = TestClient(create_app(db_path=db_path))
    client.__enter__()  # une seule boucle d'événements pour tout le rejeu (beaucoup plus rapide)
    return client


def replay(stream: pd.DataFrame, client, qhat_static: float, per_day: int, seed: int = 0):
    rng = np.random.default_rng(seed)
    rows, daily, skipped = [], [], 0
    for day, grp in stream.groupby(stream["departure_ts"].dt.normalize()):
        grp = grp.iloc[np.sort(rng.choice(len(grp), min(per_day, len(grp)), replace=False))]
        for t in grp.itertuples():
            body = {
                "origin_stop": t.origin_stop,
                "dest_stop": t.dest_stop,
                "line_id": t.line_id,
                "departure_ts": t.departure_ts.isoformat(),
                "weather": t.weather,
                "event": t.event,
            }
            if not pd.isna(t.traffic_index):
                body["traffic_index"] = float(t.traffic_index)
            r = client.post("/predict", json=body)
            if r.status_code != 200:  # ex. nouvelle ligne L16 inconnue du réseau de l'API
                skipped += 1
                continue
            p = r.json()
            fb = client.post(
                "/feedback",
                json={
                    "prediction_id": p["prediction_id"],
                    "actual_duration_min": float(t.duration_min),
                },
            ).json()
            st_lo, st_hi = max(p["q05"] - qhat_static, 0.0), p["q95"] + qhat_static
            rows.append(
                {
                    "departure_ts": t.departure_ts,
                    "line_id": t.line_id,
                    "y": t.duration_min,
                    # intervalle vide : NaN, compté comme un échec (jamais le point milieu)
                    "aci_lower": float("nan") if p.get("empty_interval") else p["lower"],
                    "aci_upper": float("nan") if p.get("empty_interval") else p["upper"],
                    "static_lower": st_lo,
                    "static_upper": st_hi,
                    "covered_aci": fb["covered"],
                    "alpha_t": fb["alpha_t"],
                }
            )
        cov = client.get("/coverage", params={"window_days": 7}).json()
        daily.append(
            {
                "day": day.date(),
                "api_window_coverage": cov.get("window_coverage"),
                "alpha_t": cov.get("alpha_t"),
                "alerts": len(cov.get("alerts", [])),
            }
        )
    return pd.DataFrame(rows), pd.DataFrame(daily), skipped


def plot(res: pd.DataFrame, out: Path, threshold: float = 0.85) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ts = res["departure_ts"]
    window = min(7, ts.dt.normalize().nunique())  # rejeu court : fenêtre réduite
    r_aci = rolling_coverage(res["y"], res["aci_lower"], res["aci_upper"], ts, window)
    r_st = rolling_coverage(res["y"], res["static_lower"], res["static_upper"], ts, window)
    alpha = res.groupby(ts.dt.normalize())["alpha_t"].last()
    fig, (a1, a2) = plt.subplots(
        2, 1, figsize=(10, 6.5), sharex=True, gridspec_kw={"height_ratios": [2, 1]}
    )
    a1.plot(r_st.index, r_st.values, color="#9a9a9a", label="CQR statique (calibrée sur août)")
    a1.plot(r_aci.index, r_aci.values, color="#1f6fb2", lw=2, label="CQR + ACI (API)")
    a1.axhline(0.90, color="black", lw=0.8, ls="--")
    a1.axhline(threshold, color="#c0392b", lw=0.8, ls=":")
    a1.text(r_aci.index[0], 0.902, "cible 0,90", fontsize=8)
    a1.text(r_aci.index[0], threshold + 0.002, "seuil d'alerte 0,85", fontsize=8, color="#c0392b")
    a1.set_ylabel("couverture glissante 7 j")
    a1.set_title("Rejeu octobre-décembre (dérive : nouvelle ligne BRT) — effet de l'ACI")
    a1.legend(loc="lower left", frameon=False)
    a2.plot(alpha.index, alpha.values, color="#1f6fb2")
    a2.axhline(0.10, color="black", lw=0.8, ls="--")
    a2.set_ylabel("alpha_t (ACI)")
    fig.tight_layout()
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=130)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Rejeu du flux octobre-décembre dans l'API")
    ap.add_argument("--sim", type=Path, default=Path("data/sim/trips_2025.parquet"))
    ap.add_argument("--url", help="API distante (sinon API en mémoire)")
    ap.add_argument("--db", type=Path, default=Path("data/replay.db"))
    ap.add_argument("--per-day", type=int, default=100)
    ap.add_argument("--start", default="2025-10-01")
    ap.add_argument("--end", default="2025-12-31")
    ap.add_argument("--models-dir", type=Path, default=Path("models"))
    args = ap.parse_args(argv)

    sim = pd.read_parquet(args.sim)
    stream = sim[
        (sim["departure_ts"] >= args.start)
        & (sim["departure_ts"] < pd.Timestamp(args.end) + pd.Timedelta(days=1))
    ]
    calib = joblib.load(args.models_dir / "calibration.joblib")
    qhat = float(calib["per_model"][calib["primary"]]["cqr"].correction)
    client = make_client(args.url, args.db)
    t0 = time.time()
    res, daily, skipped = replay(stream.sort_values("departure_ts"), client, qhat, args.per_day)
    res.to_csv("docs/replay_trips.csv", index=False)
    daily.to_csv("docs/replay_coverage.csv", index=False)
    plot(res, Path("docs/figures/replay_aci.png"))
    cov_aci = float(np.mean(res["covered_aci"]))
    cov_st = float(np.mean((res["y"] >= res["static_lower"]) & (res["y"] <= res["static_upper"])))
    r_aci = rolling_coverage(res["y"], res["aci_lower"], res["aci_upper"], res["departure_ts"])
    r_st = rolling_coverage(res["y"], res["static_lower"], res["static_upper"], res["departure_ts"])
    print(
        f"{len(res)} trajets rejoués en {time.time() - t0:.0f} s "
        f"({skipped} ignorés : ligne inconnue)"
    )
    print(f"CQR statique : couverture {cov_st:.3f} | minimum glissant 7 j {r_st.min():.3f}")
    print(
        f"CQR + ACI    : couverture {cov_aci:.3f} | minimum glissant 7 j {r_aci.min():.3f} "
        f"| alpha_t final {res['alpha_t'].iloc[-1]:.4f}"
    )
    print("-> docs/replay_coverage.csv, docs/replay_trips.csv, docs/figures/replay_aci.png")


if __name__ == "__main__":
    main()
