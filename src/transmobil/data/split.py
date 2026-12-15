"""Découpage TEMPOREL imposé (jamais aléatoire).

janvier-juillet : entraînement (le modèle apprend)
août            : calibration conforme (on mesure son erreur)
septembre       : validation (on vérifie que la couverture tient)
"""

import pandas as pd


def temporal_split(trips: pd.DataFrame):
    """Renvoie (train, calib, valid) selon le mois de départ."""
    month = trips["departure_ts"].dt.month
    train = trips[month <= 7]
    calib = trips[month == 8]
    valid = trips[month == 9]

    # Garde-fou : chaque période doit finir avant que la suivante commence.
    assert train["departure_ts"].max() < calib["departure_ts"].min()
    assert calib["departure_ts"].max() < valid["departure_ts"].min()
    return train, calib, valid
