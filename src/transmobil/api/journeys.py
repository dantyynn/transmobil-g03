"""Trajets avec une correspondance (bonus « intervalles multi-segments »).

Un trajet origine -> correspondance -> destination enchaîne deux tronçons sur deux lignes.
Chaque tronçon a son intervalle conforme. Pour garantir le niveau 1 - α sur la durée totale,
on donne à chaque tronçon le niveau 1 - α/2 (correction de Bonferroni) :

    P(D1 + D2 ∉ [l1 + l2, u1 + u2]) ≤ P(D1 ∉ [l1, u1]) + P(D2 ∉ [l2, u2]) ≤ α/2 + α/2 = α.

L'inégalité de la réunion ne suppose pas l'indépendance des deux tronçons (une même pluie
ralentit les deux) : la garantie tient quelle que soit leur dépendance, au prix d'un intervalle
un peu plus large que nécessaire. Le temps d'attente à la correspondance n'est pas observé
dans les données (pas d'horaires) : on ajoute une marge fixe TRANSFER_WAIT_MIN, affichée.
"""

from __future__ import annotations

from dataclasses import dataclass

from .network import Network, Route

TRANSFER_WAIT_MIN = 5.0  # marge de correspondance (hypothèse, pas un quantile)
MAX_CANDIDATES = 6  # correspondances évaluées par le modèle (les plus courtes en arrêts)


@dataclass(frozen=True)
class TransferCandidate:
    first: Route  # origine -> correspondance
    transfer_stop: str
    second: Route  # correspondance -> destination

    @property
    def n_stops(self) -> int:
        return self.first.n_stops + self.second.n_stops


def leg_confidence(confidence: float) -> float:
    """Niveau de chaque tronçon pour garantir `confidence` sur la somme (Bonferroni)."""
    return round(1 - (1 - confidence) / 2, 6)


def combine(lo1: float, hi1: float, lo2: float, hi2: float, wait: float = TRANSFER_WAIT_MIN):
    """Bornes de la durée totale : somme des bornes des tronçons + marge de correspondance."""
    return lo1 + lo2 + wait, hi1 + hi2 + wait


def transfer_candidates(
    network: Network, origin: str, dest: str, limit: int = MAX_CANDIDATES
) -> list[TransferCandidate]:
    """Correspondances possibles : une ligne A passe par l'origine, une ligne B par la
    destination, et elles partagent un arrêt. Pour chaque couple (A, B), l'arrêt commun qui
    minimise le nombre total d'arrêts. Un couple dont une ligne est déjà directe est ignoré."""
    seqs = network.sequences
    out: list[TransferCandidate] = []
    for la, sa in seqs.items():
        if origin not in sa or dest in sa:
            continue
        for lb, sb in seqs.items():
            if lb == la or dest not in sb or origin in sb:
                continue
            common = (set(sa) & set(sb)) - {origin, dest}
            if not common:
                continue
            t = min(
                common,
                key=lambda s: (
                    abs(sa.index(origin) - sa.index(s)) + abs(sb.index(s) - sb.index(dest)),
                    s,
                ),
            )
            first = next(r for r in network.routes(origin, t) if r.line_id == la)
            second = next(r for r in network.routes(t, dest) if r.line_id == lb)
            out.append(TransferCandidate(first, t, second))
    return sorted(out, key=lambda c: (c.n_stops, c.first.line_id, c.second.line_id))[:limit]
