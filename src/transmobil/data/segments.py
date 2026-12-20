"""Segments pour la CQR Mondrian et le suivi de couverture : mode x heure de pointe x météo."""

import numpy as np
import pandas as pd

PEAK_HOURS = {7, 8, 17, 18, 19}


def make_segments(df: pd.DataFrame) -> pd.DataFrame:
    """Renvoie un DataFrame (colonnes mode, peak, weather), même index que df."""
    peak = df["departure_ts"].dt.hour.isin(PEAK_HOURS)
    return pd.DataFrame(
        {
            "mode": df["mode"].to_numpy(),
            "peak": np.where(peak, "pointe", "creuse"),
            "weather": df["weather"].to_numpy(),
        },
        index=df.index,
    )


def segment_labels(df: pd.DataFrame) -> np.ndarray:
    """Étiquette « mode|pointe|météo » de chaque trajet (groupes de la CQR Mondrian)."""
    seg = make_segments(df)
    return (seg["mode"] + "|" + seg["peak"] + "|" + seg["weather"]).to_numpy()
