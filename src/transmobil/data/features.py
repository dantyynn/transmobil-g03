"""Construction des variables explicatives, avec protection anti-fuite."""

import pandas as pd

TARGET = "duration_min"

# Colonnes interdites comme variables explicatives :
#  - arrival_ts est calculée À PARTIR de la cible (fuite de données)
#  - duration_min est la cible elle-même
LEAKY_COLUMNS = {"arrival_ts", "duration_min"}

CATEGORICAL = ["line_id", "mode", "origin_stop", "dest_stop", "weather", "event"]
NUMERIC = [
    "n_stops",
    "distance_km",
    "traffic_index",
    "driver_experience_y",
    "vehicle_age_y",
]
# Variables créées à partir de departure_ts (connu AVANT le trajet)
TIME_FEATURES = ["hour", "minute_of_day", "day_of_week", "is_weekend"]
# Les valeurs manquantes de traffic_index ne sont pas aléatoires (capteurs en
# panne sous la pluie) : on garde l'information avec un indicateur.
MISSING_FLAGS = ["traffic_missing"]

FEATURE_COLUMNS = CATEGORICAL + NUMERIC + TIME_FEATURES + MISSING_FLAGS


def assert_no_leak(columns) -> None:
    """Lève une erreur si une colonne interdite se retrouve dans les features."""
    leaked = LEAKY_COLUMNS & set(columns)
    if leaked:
        raise ValueError(f"Fuite de données : colonnes interdites {sorted(leaked)}")


def build_features(trips: pd.DataFrame) -> pd.DataFrame:
    """Renvoie uniquement les variables explicatives (sans cible, sans arrival_ts)."""
    X = trips.copy()
    ts = X["departure_ts"]
    X["hour"] = ts.dt.hour
    X["minute_of_day"] = ts.dt.hour * 60 + ts.dt.minute
    X["day_of_week"] = ts.dt.dayofweek
    X["is_weekend"] = (ts.dt.dayofweek >= 5).astype(int)
    X["traffic_missing"] = X["traffic_index"].isna().astype(int)
    for col in CATEGORICAL:
        X[col] = X[col].astype("category")
    X = X[FEATURE_COLUMNS]
    assert_no_leak(X.columns)
    return X
