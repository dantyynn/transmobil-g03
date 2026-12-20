"""Interface commune des fournisseurs LLM et adaptateur Ollama."""

from __future__ import annotations

import copy
import json
import os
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
    # Contenu brut renvoyé par le fournisseur (blocs Claude), rejoué tel quel au tour suivant.
    raw: Any = field(default=None, compare=False, repr=False)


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


def _calls_written_as_text(text: str, tool_names: set[str]) -> tuple[str, list[ToolCall]]:
    """Les petits modèles écrivent parfois l'appel d'outil dans le texte
    (`{"name": "resolve_stop", "arguments": {...}}`) au lieu de l'émettre : on le récupère
    comme un vrai appel. Le texte autour, qui n'est qu'un brouillon, est alors ignoré."""
    decoder = json.JSONDecoder()
    calls: list[ToolCall] = []
    pos = 0
    while (start := text.find("{", pos)) != -1:
        try:
            obj, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            pos = start + 1
            continue
        pos = end
        if (
            isinstance(obj, dict)
            and obj.get("name") in tool_names
            and isinstance(obj.get("arguments", {}), dict)
        ):
            calls.append(
                ToolCall(
                    id=f"ollama-text-call-{len(calls)}",
                    name=obj["name"],
                    arguments=obj.get("arguments", {}),
                )
            )
    return ("", calls) if calls else (text, calls)


class OllamaProvider:
    """Fournisseur local utilisant l'API /api/chat d'Ollama."""

    name = "ollama"

    def __init__(
        self,
        model: str = "qwen2.5:1.5b",
        base_url: str = "http://localhost:11434",
        timeout: float = 60.0,
        temperature: float = 0.0,
        keep_alive: str = "1h",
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
        # Durée pendant laquelle Ollama garde le modèle chargé après une requête (défaut
        # d'Ollama : 5 min). Évite de recharger le modèle (~40 s sur CPU) entre deux questions.
        self.keep_alive = keep_alive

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
            "keep_alive": self.keep_alive,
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

        if not calls and tools:
            text, calls = _calls_written_as_text(text, {t["name"] for t in tools})

        usage = Usage(
            input_tokens=int(data.get("prompt_eval_count") or 0),
            output_tokens=int(data.get("eval_count") or 0),
        )
        return LLMResponse(
            text=text,
            tool_calls=tuple(calls),
            usage=usage,
        )


class ClaudeProvider:
    """Modèle API (EF3.4) : Claude via le SDK officiel `anthropic`.

    La clé n'est jamais dans le code : le SDK la lit dans ANTHROPIC_API_KEY (fichier .env ignoré
    par Git) ou dans la session ouverte par `ant auth login`.
    """

    name = "claude"

    def __init__(
        self,
        model: str = "claude-opus-5-5",
        effort: str = "low",
        max_tokens: int = 4096,
        timeout: float = 60.0,
        client: Any = None,
    ) -> None:
        if not model.strip():
            raise ValueError("Le nom du modèle Claude ne peut pas être vide.")
        if effort not in {"low", "medium", "high", "xhigh", "max"}:
            raise ValueError(f"Niveau d'effort inconnu : {effort!r}.")
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        if client is None:
            import anthropic  # import tardif : les tests et Ollama n'en ont pas besoin

            client = anthropic.Anthropic(timeout=timeout, max_retries=2)
        self._client = client

    @staticmethod
    def _convert_messages(
        messages: list[dict[str, Any]],
    ) -> tuple[str, list[dict[str, Any]]]:
        """Format neutre -> (system, messages Claude).

        Les résultats d'outils consécutifs sont regroupés dans un seul message `user` : c'est
        ce qu'attend l'API pour des appels parallèles (EF3.3). Un message `assistant` produit par
        Claude est rejoué avec ses blocs bruts (`raw`), réflexion comprise.
        """
        system_parts: list[str] = []
        out: list[dict[str, Any]] = []
        for message in messages:
            role = message.get("role")
            content = message.get("content") or ""
            if role == "system":
                if content:
                    system_parts.append(content)
                continue
            if role == "tool":
                block = {
                    "type": "tool_result",
                    "tool_use_id": message["tool_call_id"],
                    "content": content,
                }
                if '"error"' in content[:12]:
                    block["is_error"] = True
                if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                    if all(b.get("type") == "tool_result" for b in out[-1]["content"]):
                        out[-1]["content"].append(block)
                        continue
                out.append({"role": "user", "content": [block]})
                continue
            if role == "assistant":
                if message.get("raw") is not None:
                    out.append({"role": "assistant", "content": message["raw"]})
                    continue
                blocks: list[dict[str, Any]] = []
                if content:
                    blocks.append({"type": "text", "text": content})
                for call in message.get("tool_calls") or []:
                    args = call.get("arguments", {})
                    if isinstance(args, str):
                        args = json.loads(args)
                    blocks.append(
                        {"type": "tool_use", "id": call["id"], "name": call["name"], "input": args}
                    )
                if blocks:
                    out.append({"role": "assistant", "content": blocks})
                continue
            if role == "user":
                out.append({"role": "user", "content": content})
                continue
            raise ValueError(f"Rôle de message non pris en charge : {role!r}")
        return "\n\n".join(system_parts), out

    @staticmethod
    def _convert_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
            for t in tools
        ]

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        system, converted = self._convert_messages(messages)
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system,
            "messages": converted,
            "output_config": {"effort": self.effort},
            "cache_control": {"type": "ephemeral"},
        }
        if tools:
            kwargs["tools"] = self._convert_tools(tools)
        try:
            response = self._client.messages.create(**kwargs)
        except Exception as exc:  # erreurs réseau, quota, clé absente...
            raise RuntimeError(f"Erreur de l'API Claude : {exc}") from exc

        if getattr(response, "stop_reason", None) == "refusal":
            return LLMResponse(text="Je ne peux pas répondre à cette demande.", usage=Usage())

        texts: list[str] = []
        calls: list[ToolCall] = []
        for block in response.content:
            if block.type == "text":
                texts.append(block.text)
            elif block.type == "tool_use":
                calls.append(ToolCall(id=block.id, name=block.name, arguments=dict(block.input)))
        usage = Usage(
            input_tokens=int(getattr(response.usage, "input_tokens", 0) or 0),
            output_tokens=int(getattr(response.usage, "output_tokens", 0) or 0),
        )
        raw = [block.model_dump(exclude_none=True) for block in response.content]
        return LLMResponse(text="".join(texts), tool_calls=tuple(calls), usage=usage, raw=raw)


PROVIDER_NAMES = ("claude", "ollama")


def make_provider(name: str | None) -> LLMProvider:
    """Fournisseur choisi par son nom (variable TRANSMOBIL_LLM_PROVIDER pour l'API).

    - « claude » (alias « anthropic », « api ») : modèle API, ANTHROPIC_MODEL pour en changer ;
    - « ollama » : modèle local, OLLAMA_MODEL et OLLAMA_HOST pour le configurer.
    """
    if name is None or not name.strip():
        raise ValueError(
            "Aucun fournisseur LLM configuré. "
            "Définissez TRANSMOBIL_LLM_PROVIDER (claude ou ollama)."
        )

    provider_name = name.strip().lower()

    if provider_name in {"claude", "anthropic", "api"}:
        return ClaudeProvider(model=os.environ.get("ANTHROPIC_MODEL") or "claude-opus-5-5")
    if provider_name == "ollama":
        return OllamaProvider(
            model=os.environ.get("OLLAMA_MODEL") or "qwen2.5:3b",
            base_url=os.environ.get("OLLAMA_HOST") or "http://localhost:11434",
            keep_alive=os.environ.get("OLLAMA_KEEP_ALIVE") or "1h",
            # Sur processeur, un appel peut dépasser 60 s si la machine est chargée.
            timeout=float(os.environ.get("OLLAMA_TIMEOUT") or 180),
        )

    raise ValueError(
        f"Fournisseur LLM inconnu : {name!r}. Fournisseurs disponibles : "
        + ", ".join(PROVIDER_NAMES)
        + "."
    )
