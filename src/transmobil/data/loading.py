"""Chargement des trajets. Parquet si possible (recommandé), sinon CSV."""

from pathlib import Path

import pandas as pd

DEFAULT_DIR = Path("data/raw")
BASENAME = "transmobil_trips_2025_01_09"


def load_trips(data_dir: Path = DEFAULT_DIR) -> pd.DataFrame:
    """Lit le fichier des trajets et renvoie un DataFrame trié par date de départ."""
    parquet = Path(data_dir) / f"{BASENAME}.parquet"
    csv = Path(data_dir) / f"{BASENAME}.csv"
    try:
        trips = pd.read_parquet(parquet)
    except (ImportError, FileNotFoundError):
        # pyarrow absent ou fichier parquet absent : on se rabat sur le CSV
        trips = pd.read_csv(csv, parse_dates=["departure_ts", "arrival_ts"])
    return trips.sort_values("departure_ts").reset_index(drop=True)
