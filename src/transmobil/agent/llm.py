"""Interface commune des fournisseurs LLM et adaptateur Ollama."""

from __future__ import annotations

import copy
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: Any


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
    """Interface commune des fournisseurs de LLM."""

    name: str

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse: ...


class ScriptedProvider:
    """Fournisseur simulé pour les tests, sans réseau ni clé API."""

    name = "scripted"

    def __init__(self, responses: Sequence[LLMResponse]) -> None:
        self._responses = list(responses)
        self.calls: list[list[dict[str, Any]]] = []

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        self.calls.append(copy.deepcopy(messages))
        if not self._responses:
            raise RuntimeError("ScriptedProvider : plus de réponse préparée.")
        return self._responses.pop(0)


class OllamaProvider:
    """Fournisseur local utilisant l'API /api/chat d'Ollama."""

    name = "ollama"

    def __init__(
        self,
        model: str = "qwen2.5:1.5b",
        base_url: str = "http://localhost:11434",
        timeout: float = 60.0,
        temperature: float = 0.0,
    ) -> None:
        if not model.strip():
            raise ValueError("Le nom du modèle Ollama ne peut pas être vide.")
        if timeout <= 0:
            raise ValueError("Le timeout doit être strictement positif.")
        if not 0 <= temperature <= 2:
            raise ValueError("La température doit être comprise entre 0 et 2.")

        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.temperature = temperature

    @staticmethod
    def _convert_messages(
        messages: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        converted: list[dict[str, Any]] = []
        system_parts: list[str] = []

        for message in messages:
            role = message.get("role")
            content = message.get("content") or ""

            if role not in {"system", "user", "assistant", "tool"}:
                raise ValueError(f"R\u00f4le de message non pris en charge : {role!r}")

            if role == "system":
                if content:
                    system_parts.append(content)
                continue

            if role == "user" and system_parts:
                content = "\n\n".join(system_parts) + "\n\n" + content
                system_parts.clear()

            item: dict[str, Any] = {"role": role, "content": content}

            if role == "tool":
                tool_name = message.get("name")
                if not isinstance(tool_name, str) or not tool_name:
                    raise ValueError("Le nom de l'outil est absent du message.")
                item["tool_name"] = tool_name

            if role == "assistant" and message.get("tool_calls"):
                calls = []
                for call in message["tool_calls"]:
                    arguments = call.get("arguments", {})

                    if isinstance(arguments, str):
                        try:
                            arguments = json.loads(arguments)
                        except json.JSONDecodeError as exc:
                            raise ValueError("Arguments JSON invalides dans l'historique.") from exc

                    if not isinstance(arguments, dict):
                        raise ValueError("Les arguments d'un outil doivent \u00eatre un objet.")

                    calls.append(
                        {
                            "type": "function",
                            "function": {
                                "name": call["name"],
                                "arguments": arguments,
                            },
                        }
                    )

                item["tool_calls"] = calls

            converted.append(item)

        if system_parts:
            raise ValueError(
                "Un message systeme existe, mais aucun message utilisateur ne permet de l'integrer."
            )

        return converted

    @staticmethod
    def _convert_tools(
        tools: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        converted: list[dict[str, Any]] = []

        for tool in tools:
            name = tool.get("name")
            description = tool.get("description", "")
            parameters = tool.get("parameters")

            if not isinstance(name, str) or not name:
                raise ValueError("Nom d'outil absent ou invalide.")

            if not isinstance(description, str):
                raise ValueError(f"Description invalide pour l'outil {name!r}.")

            if not isinstance(parameters, dict):
                raise ValueError(f"Sch\u00e9ma invalide pour l'outil {name!r}.")

            converted.append(
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": description,
                        "parameters": parameters,
                    },
                }
            )

        return converted

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "stream": False,
            "messages": self._convert_messages(messages),
            "options": {"temperature": self.temperature},
        }
        if tools:
            payload["tools"] = self._convert_tools(tools)

        request = Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Erreur HTTP Ollama ({exc.code}) : {detail}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"Impossible de joindre Ollama : {exc}") from exc

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError("Ollama a renvoyé une réponse JSON invalide.") from exc

        message = data.get("message")
        if not isinstance(message, dict):
            raise RuntimeError("Réponse Ollama invalide : champ message absent.")

        text = message.get("content") or ""
        raw_calls = message.get("tool_calls") or []
        if not isinstance(raw_calls, list):
            raise RuntimeError("Réponse Ollama invalide : tool_calls doit être une liste.")

        calls: list[ToolCall] = []
        for index, call in enumerate(raw_calls):
            function = call.get("function", {})
            if not isinstance(function, dict):
                raise RuntimeError("Appel d'outil Ollama mal formé.")

            name = function.get("name")
            arguments = function.get("arguments", {})
            if not isinstance(name, str) or not name:
                raise RuntimeError("Nom de fonction absent dans la réponse Ollama.")
            if not isinstance(arguments, dict):
                raise RuntimeError("Arguments de fonction invalides dans la réponse Ollama.")

            calls.append(
                ToolCall(
                    id=str(call.get("id") or f"ollama-call-{index}"),
                    name=name,
                    arguments=arguments,
                )
            )

        usage = Usage(
            input_tokens=int(data.get("prompt_eval_count") or 0),
            output_tokens=int(data.get("eval_count") or 0),
        )
        return LLMResponse(
            text=text,
            tool_calls=tuple(calls),
            usage=usage,
        )


def make_provider(name: str | None) -> LLMProvider:
    """Create the configured LLM provider."""
    if name is None or not name.strip():
        raise ValueError(
            "Aucun fournisseur LLM configure. "
            "Definissez TRANSMOBIL_LLM_PROVIDER (exemple : ollama)."
        )

    provider_name = name.strip().lower()

    if provider_name == "ollama":
        return OllamaProvider()

    raise ValueError(f"Fournisseur LLM inconnu : {name!r}. Fournisseur disponible : ollama.")
