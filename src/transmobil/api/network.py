"""Le réseau TransMobil : arrêts, lignes, itinéraires directs et conditions du jour.

Sert à reconstruire, à partir de deux arrêts et d'une heure, les variables qu'attend le modèle
(ligne, mode, nombre d'arrêts, distance...). Les lignes circulent dans les deux sens et
n_stops = écart de position entre les deux arrêts dans `stop_sequence` (vérifié sur les données).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd


@dataclass
class Route:
    line_id: str
    mode: str
    n_stops: int
    distance_km: float


class Network:
    def __init__(self, data_dir: Path, trips: pd.DataFrame | None = None):
        data_dir = Path(data_dir)
        self.stops = pd.read_csv(data_dir / "stops.csv").set_index("stop_id")
        lines = pd.read_csv(data_dir / "lines.csv")
        self.lines = lines.set_index("line_id")
        self.sequences = {r.line_id: r.stop_sequence.split(" > ") for r in lines.itertuples()}
        cal = data_dir / "calendar_2025_01_09.csv"
        self.calendar = (
            pd.read_csv(cal, parse_dates=["date"]).set_index("date")
            if cal.exists()
            else pd.DataFrame(columns=["weather", "event"])
        )
        # Distance exacte d'un trajet (ligne, origine, destination) déjà observé.
        self.distances: dict = {}
        self.medians = {"driver_experience_y": 5.6, "vehicle_age_y": 9.0}
        # Indice de trafic médian observé par heure x météo (outil get_conditions).
        self.traffic: dict = {}
        if trips is not None:
            t = trips.dropna(subset=["traffic_index"])
            self.traffic = (
                t.groupby([t["departure_ts"].dt.hour, "weather"])["traffic_index"]
                .median()
                .round(3)
                .to_dict()
            )
            self.distances = (
                trips.groupby(["line_id", "origin_stop", "dest_stop"])["distance_km"]
                .first()
                .to_dict()
            )
            self.medians = {c: float(trips[c].median()) for c in self.medians}

    def has_stop(self, stop_id: str) -> bool:
        return stop_id in self.stops.index

    def stop_name(self, stop_id: str) -> str:
        return str(self.stops.loc[stop_id, "stop_name"])

    def routes(self, origin: str, dest: str) -> list[Route]:
        """Toutes les lignes directes qui relient origin et dest (dans un sens ou dans l'autre)."""
        out = []
        for line_id, seq in self.sequences.items():
            if origin in seq and dest in seq and origin != dest:
                gap = abs(seq.index(origin) - seq.index(dest))
                info = self.lines.loc[line_id]
                # trajet jamais observé : longueur moyenne d'un inter-arrêt de la ligne x écart
                fallback = gap * float(info["length_km"]) / (int(info["n_stops"]) - 1)
                dist = self.distances.get((line_id, origin, dest), fallback)
                out.append(Route(line_id, str(info["mode"]), gap, round(float(dist), 3)))
        return sorted(out, key=lambda r: r.n_stops)

    def conditions(self, ts: pd.Timestamp) -> dict:
        """Météo et événement connus du calendrier ; à défaut (date future) : sec / aucun.
        Indice de trafic : médiane observée à cette heure sous cette météo (None si inconnue)."""
        ts = pd.Timestamp(ts)
        day = ts.normalize()
        if day in self.calendar.index:
            row = self.calendar.loc[day]
            out = {
                "weather": str(row["weather"]),
                "event": str(row["event"]),
                "source": "calendrier",
            }
        else:
            out = {"weather": "sec", "event": "aucun", "source": "defaut"}
        traffic = self.traffic.get((ts.hour, out["weather"]))
        return {**out, "traffic_index": None if traffic is None else float(traffic)}
