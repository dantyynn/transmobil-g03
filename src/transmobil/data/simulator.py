"""Simulateur de trajets TransMobil SA (rôle A), piloté par config/simulator.yaml.

    python -m transmobil.data.simulator --start 2025-10-01 --end 2025-12-31 \
        --out data/sim/trips_2025_10_12.parquet [--scenario greve --scenario pluie_extreme]

Processus générateur (paramètres estimés sur les trajets réels janvier-septembre) :
  1. un nombre de trajets par jour (semaine / week-end), une heure selon le profil de la journée ;
  2. une ligne, puis un tronçon de n inter-arrêts dans un sens au hasard ;
  3. météo et événement du jour (calendrier fourni si connu, sinon tirage) ;
  4. indice de trafic = f(heure, météo, événement, week-end) + bruit ; manquant plus souvent
     sous la pluie (manquants NON aléatoires) ;
  5. log(durée) = effets additifs + bruit gaussien dont l'écart-type dépend du mode, de la pointe
     et de la météo (hétéroscédasticité) ; 1,5 % de pannes multiplient la durée par 2 à 4
     (queue droite épaisse) ;
  6. dérive à partir d'octobre : nouvelle ligne BRT, 3 lignes concurrentes 20 % plus rapides et
     plus variables.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

DEFAULT_CONFIG = Path("config/simulator.yaml")
COLUMNS = [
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
    "duration_min",
    "arrival_ts",
]


def load_config(path: Path = DEFAULT_CONFIG) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def apply_scenarios(cfg: dict, names: list[str]) -> dict:
    cfg = {**cfg, "active_scenarios": [cfg["scenarios"][n] | {"name": n} for n in names]}
    if any(s.get("disable_drift") for s in cfg["active_scenarios"]):
        cfg["drift"] = {**cfg["drift"], "enabled": False}
    return cfg


class Simulator:
    def __init__(
        self,
        cfg: dict,
        lines: pd.DataFrame,
        calendar: pd.DataFrame | None = None,
        distances: dict | None = None,
    ):
        self.cfg = cfg
        self.distances = distances or {}  # distances réelles connues (ligne, origine, destination)
        self.rng = np.random.default_rng(cfg["seed"])
        self.calendar = calendar
        self.lines = self._add_new_line(lines.copy())
        self.seq = {r.line_id: r.stop_sequence.split(" > ") for r in self.lines.itertuples()}
        self.segments = self._segment_lengths()
        self.competitors = self._competitors()

    # ---------- réseau ----------
    def _add_new_line(self, lines: pd.DataFrame) -> pd.DataFrame:
        d = self.cfg["drift"]
        if not d["enabled"]:
            return lines
        src = lines.set_index("line_id").loc[d["new_line"]["copy_route_of"]]
        new = {
            "line_id": d["new_line"]["line_id"],
            "mode": d["new_line"]["mode"],
            "n_stops": src["n_stops"],
            "length_km": src["length_km"],
            "stop_sequence": src["stop_sequence"],
        }
        return pd.concat([lines, pd.DataFrame([new])], ignore_index=True)

    def _segment_lengths(self) -> dict:
        """Longueur de chaque inter-arrêt (fixe par ligne) : distance d'un tronçon = somme."""
        sd = self.cfg["segment_length_sd"]
        out = {}
        for r in self.lines.itertuples():
            raw = self.rng.lognormal(0.0, sd, len(self.seq[r.line_id]) - 1)
            out[r.line_id] = np.concatenate([[0.0], np.cumsum(raw / raw.sum() * r.length_km)])
        return out

    def _competitors(self) -> list[str]:
        d = self.cfg["drift"]
        if not d["enabled"]:
            return []
        corridor = set(self.seq[d["new_line"]["line_id"]])
        shared = {
            lid: len(corridor & set(s))
            for lid, s in self.seq.items()
            if lid != d["new_line"]["line_id"]
            and self.lines.set_index("line_id").loc[lid, "mode"] != "brt"
        }
        return sorted(shared, key=lambda k: (-shared[k], k))[: d["n_competitors"]]

    # ---------- conditions du jour ----------
    def _day_conditions(self, day: pd.Timestamp) -> tuple[str, str]:
        if (
            self.cfg.get("use_calendar")
            and self.calendar is not None
            and day in self.calendar.index
        ):
            row = self.calendar.loc[day]
            weather, event = str(row["weather"]), str(row["event"])
        else:
            wb = self.cfg["weather_by_month"]
            probs = wb.get(day.month, wb["default"])
            weather = str(
                self.rng.choice(list(probs), p=np.array(list(probs.values())) / sum(probs.values()))
            )
            ev = self.cfg["events"]
            if day.strftime("%Y-%m-%d") in ev["religious_dates"]:
                event = "fete_religieuse"
            elif day.dayofweek == ev["market_weekday"]:
                event = "marche"
            elif self.rng.random() < ev["matches_per_month"] / day.days_in_month:
                event = "match"
            else:
                event = "aucun"
        for s in self.cfg.get("active_scenarios", []):
            if day.strftime("%Y-%m-%d") in s.get("days", []) and "weather" in s:
                weather = s["weather"]
        return weather, event

    def _scenario_for(self, day: pd.Timestamp) -> dict:
        eff = {"volume_mult": 1.0, "traffic_add": 0.0, "duration_mult": 1.0, "noise_mult": 1.0}
        for s in self.cfg.get("active_scenarios", []):
            if day.strftime("%Y-%m-%d") in s.get("days", []):
                eff["volume_mult"] *= s.get("volume_mult", 1.0)
                eff["traffic_add"] += s.get("traffic_add", 0.0)
                eff["duration_mult"] *= s.get("duration_mult", 1.0)
                eff["noise_mult"] *= s.get("noise_mult", 1.0)
        return eff

    # ---------- un jour de trajets ----------
    def simulate_day(self, day: pd.Timestamp) -> pd.DataFrame:
        cfg, rng = self.cfg, self.rng
        weekend = day.dayofweek >= 5
        sc = self._scenario_for(day)
        mean_n = cfg["volume"]["weekend" if weekend else "weekday"] * sc["volume_mult"]
        n = int(rng.poisson(mean_n))
        weather, event = self._day_conditions(day)

        hours = np.array(list(cfg["hour_weights"]))
        hw = np.array(list(cfg["hour_weights"].values()), dtype=float)
        hour = rng.choice(hours, n, p=hw / hw.sum())
        ts = day + pd.to_timedelta(hour * 60 + rng.integers(0, 60, n), unit="m")

        drift_on = cfg["drift"]["enabled"] and day >= pd.Timestamp(cfg["drift"]["start"])
        lines = (
            self.lines
            if drift_on
            else self.lines[self.lines["line_id"] != cfg["drift"]["new_line"]["line_id"]]
        )
        lw = lines["mode"].map(cfg["line_weights"]).to_numpy(dtype=float)
        line_idx = rng.choice(len(lines), n, p=lw / lw.sum())
        line_ids = lines["line_id"].to_numpy()[line_idx]
        modes = lines["mode"].to_numpy()[line_idx]

        gaps_all = np.array(list(cfg["gap_weights"]))
        gw_all = np.array(list(cfg["gap_weights"].values()), dtype=float)
        origin, dest, gap, dist = [], [], np.empty(n, int), np.empty(n)
        for i, lid in enumerate(line_ids):
            seq, cum = self.seq[lid], self.segments[lid]
            ok = gaps_all <= len(seq) - 1
            g = int(rng.choice(gaps_all[ok], p=gw_all[ok] / gw_all[ok].sum()))
            a = int(rng.integers(0, len(seq) - g))
            b = a + g
            if rng.random() < 0.5:  # sens retour
                a, b = b, a
            origin.append(seq[a])
            dest.append(seq[b])
            gap[i] = g
            dist[i] = self.distances.get((lid, seq[a], seq[b]), abs(cum[b] - cum[a]))

        # indice de trafic
        tc = cfg["traffic"]
        traffic = (
            tc["base"]
            + np.vectorize(tc["hour"].get)(hour)
            + tc["weather"][weather]
            + tc["event"][event]
            + (tc["weekend"] if weekend else 0.0)
            + sc["traffic_add"]
            + rng.normal(0, tc["noise_sd"], n)
        )
        traffic = np.clip(traffic, 0.0, 1.0)
        observed = np.where(rng.random(n) < tc["missing_prob"][weather], np.nan, traffic)

        drv = np.minimum(
            rng.gamma(cfg["drivers"]["gamma_shape"], cfg["drivers"]["gamma_scale"], n),
            cfg["drivers"]["max"],
        )
        veh = rng.uniform(0, cfg["vehicles"]["max_age"], n)

        # durée : log-linéaire + bruit hétéroscédastique + pannes
        dc = cfg["duration"]
        line_eff = np.array(
            [dc["line"].get(lid, dc["mode"][m]) for lid, m in zip(line_ids, modes, strict=True)]
        )
        mu = (
            dc["intercept"]
            + line_eff
            + dc["log_distance"] * np.log(dist)
            + dc["n_stops"] * gap
            + dc["traffic"] * traffic
            + dc["weather"][weather]
            + dc["event"][event]
            + dc["driver_experience"] * drv
            + dc["vehicle_age"] * veh
        )
        sd = (
            pd.Series(modes).map(dc["noise_sd"]).to_numpy()
            * np.where(np.isin(hour, dc["peak_hours"]), dc["peak_factor"], 1.0)
            * dc["weather_factor"][weather]
            * sc["noise_mult"]
        )
        if drift_on:
            comp = np.isin(line_ids, self.competitors)
            mu = mu + np.where(comp, np.log(cfg["drift"]["duration_mult"]), 0.0)
            sd = sd * np.where(comp, cfg["drift"]["noise_mult"], 1.0)
        duration = np.exp(mu + rng.normal(0, 1, n) * sd) * sc["duration_mult"]
        lo, hi = dc["breakdown_mult"]
        breakdown = rng.random(n) < dc["breakdown_prob"]
        duration = np.where(breakdown, duration * rng.uniform(lo, hi, n), duration)
        duration = np.round(duration, 1)

        df = pd.DataFrame(
            {
                "line_id": line_ids,
                "mode": modes,
                "origin_stop": origin,
                "dest_stop": dest,
                "n_stops": gap,
                "distance_km": np.round(dist, 2),
                "departure_ts": ts,
                "weather": weather,
                "event": event,
                "traffic_index": np.round(observed, 3),
                "driver_experience_y": np.round(drv, 1),
                "vehicle_age_y": np.round(veh, 1),
                "duration_min": duration,
            }
        )
        df["arrival_ts"] = df["departure_ts"] + pd.to_timedelta(df["duration_min"], unit="m")
        return df.sort_values("departure_ts")

    def simulate(self, start: str, end: str) -> pd.DataFrame:
        days = pd.date_range(start, end, freq="D")
        df = pd.concat([self.simulate_day(d) for d in days], ignore_index=True)
        df.insert(0, "trip_id", [f"SIM{i:07d}" for i in range(1, len(df) + 1)])
        return df[COLUMNS]


def build(cfg: dict, data_dir: Path = Path("data/raw")) -> Simulator:
    lines = pd.read_csv(Path(data_dir) / "lines.csv")
    cal_path = Path(data_dir) / "calendar_2025_01_09.csv"
    cal = (
        pd.read_csv(cal_path, parse_dates=["date"]).set_index("date") if cal_path.exists() else None
    )
    distances = None
    try:  # mêmes distances que le réseau réel (et que l'API)
        from transmobil.data import load_trips

        trips = load_trips(data_dir)
        distances = (
            trips.groupby(["line_id", "origin_stop", "dest_stop"])["distance_km"].first().to_dict()
        )
    except (FileNotFoundError, OSError):
        pass
    return Simulator(cfg, lines, cal, distances)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Simulateur de trajets TransMobil SA")
    ap.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    ap.add_argument("--data-dir", type=Path, default=Path("data/raw"))
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument(
        "--scenario", action="append", default=[], help="pluie_extreme, greve, sans_derive"
    )
    ap.add_argument("--seed", type=int)
    ap.add_argument("--out", type=Path, default=Path("data/sim/trips_2025.parquet"))
    args = ap.parse_args(argv)
    cfg = apply_scenarios(load_config(args.config), args.scenario)
    if args.seed is not None:
        cfg["seed"] = args.seed
    sim = build(cfg, args.data_dir)
    df = sim.simulate(args.start or cfg["start"], args.end or cfg["end"])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.out.suffix == ".csv":
        df.to_csv(args.out, index=False)
    else:
        df.to_parquet(args.out, index=False)
    sim.lines.to_csv(args.out.parent / "lines_simulated.csv", index=False)
    print(
        f"{len(df)} trajets -> {args.out} | scénarios {args.scenario or 'aucun'} | "
        f"lignes concurrentes de la nouvelle ligne : {sim.competitors}"
    )


if __name__ == "__main__":
    main()
