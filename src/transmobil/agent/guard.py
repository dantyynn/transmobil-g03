"""Garde-fou anti-chiffres inventés : tout nombre de la réponse doit venir d'un outil
ou de la question de l'usager (exigence : « aucun chiffre qui ne provienne pas d'un outil »)."""

from __future__ import annotations

import math
import re
from typing import Any

_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_LIST_MARKER = re.compile(r"(?m)^\s*\d+[.)]\s+")


def numbers_in(text: str) -> list[float]:
    """Nombres d'un texte (marqueurs de liste « 1. » ignorés)."""
    cleaned = _LIST_MARKER.sub("", text)
    return [float(tok.replace(",", ".")) for tok in _NUMBER.findall(cleaned)]


def _collect(obj: Any, out: list[float]) -> None:
    if isinstance(obj, bool):
        return
    if isinstance(obj, int | float):
        out.append(float(obj))
    elif isinstance(obj, str):
        out.extend(numbers_in(obj))
    elif isinstance(obj, dict):
        for value in obj.values():
            _collect(value, out)
    elif isinstance(obj, list | tuple):
        for value in obj:
            _collect(value, out)


def allowed_numbers(user_texts: list[str], tool_results: list[Any]) -> set[float]:
    """Nombres autorisés : ceux de l'usager et ceux des outils (et leurs arrondis/pourcentages)."""
    raw: list[float] = []
    for text in user_texts:
        raw.extend(numbers_in(text))
    for result in tool_results:
        _collect(result, raw)
    allowed: set[float] = set()
    for v in raw:
        # arrondi, troncature (31,61 -> « 31 min ») et entier supérieur restent sourcés
        allowed.update(
            {round(v, 2), float(round(v)), round(v, 1), float(math.floor(v)), float(math.ceil(v))}
        )
        if 0.0 < v <= 1.0:  # 0,9 peut s'annoncer « 90 % »
            allowed.add(round(v * 100, 2))
    return allowed


def unsupported_numbers(answer: str, allowed: set[float]) -> list[float]:
    return [n for n in numbers_in(answer) if round(n, 2) not in allowed]
