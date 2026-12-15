"""Détection et correction du croisement des quantiles (EF1.5 / T13).

Chaque quantile est appris par un modèle séparé : rien n'oblige q90 à rester au-dessus de q75.
Quand ça arrive (q90 < q75), on parle de croisement. C'est absurde pour un usager, et ça fausse
les intervalles.

Correction : on TRIE les quantiles prédits de chaque trajet par ordre croissant. Ce tri est
exactement le « réarrangement monotone » de Chernozhukov, Fernandez-Val et Galichon (2010),
qui a une propriété rassurante : il ne peut jamais augmenter la perte pinball.
"""

import numpy as np
import pandas as pd


def crossing_rate(P: pd.DataFrame) -> float:
    """Part des trajets où AU MOINS UNE paire de quantiles voisins est à l'envers.

    P : une colonne par quantile, colonnes rangées par niveau croissant (0.05, 0.10, ...)."""
    values = P.to_numpy()
    return float((np.diff(values, axis=1) < 0).any(axis=1).mean())


def sort_quantiles(P: pd.DataFrame) -> pd.DataFrame:
    """Réarrangement monotone : trie chaque ligne par ordre croissant, colonnes inchangées."""
    cols = sorted(P.columns)  # niveaux de quantile croissants
    sorted_values = np.sort(P[cols].to_numpy(), axis=1)
    return pd.DataFrame(sorted_values, index=P.index, columns=cols)
