"""Interface commune des fournisseurs de LLM (EF3.4) et faux fournisseur pour les tests.

Format interne des messages (neutre) :
  {"role": "system" | "user" | "assistant" | "tool", "content": str,
   "tool_calls": [...]   # assistant seulement
   "tool_call_id": str}  # tool seulement
Chaque fournisseur réel (Claude, Ollama...) traduit ce format vers son API.
"""

from __future__ import annotations

import copy
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: Any  # dict (Claude) ou chaîne JSON (certains fournisseurs)


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class LLMResponse:
    text: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    usage: Usage = field(default_factory=Usage)


class LLMProvider(Protocol):
    name: str

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse: ...


class ScriptedProvider:
    """Renvoie des réponses préparées à l'avance : tests sans clé d'API ni réseau."""

    name = "scripted"

    def __init__(self, responses: Sequence[LLMResponse]) -> None:
        self._responses = list(responses)
        self.calls: list[list[dict[str, Any]]] = []

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        self.calls.append(copy.deepcopy(messages))
        if not self._responses:
            raise RuntimeError("ScriptedProvider : plus de réponse préparée.")
        return self._responses.pop(0)
