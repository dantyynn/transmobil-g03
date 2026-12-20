"""Boucle d'agent à function calling : multi-tours, erreurs d'outil, auto-correction (EF3)."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from transmobil.agent.backend import ToolError
from transmobil.agent.guard import allowed_numbers, unsupported_numbers
from transmobil.agent.llm import LLMProvider, LLMResponse, ToolCall
from transmobil.agent.prompts import ABORT, CORRECTION, EMPTY_ANSWER, FALLBACK, SYSTEM_PROMPT
from transmobil.agent.tools import ToolRegistry


@dataclass
class AgentResult:
    answer: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    prediction_ids: list[str] = field(default_factory=list)
    blocked_numbers: list[float] = field(default_factory=list)
    fallback_used: bool = False


def _find_prediction_ids(obj: Any, out: list[str]) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == "prediction_id" and isinstance(value, str):
                out.append(value)
            else:
                _find_prediction_ids(value, out)
    elif isinstance(obj, list):
        for value in obj:
            _find_prediction_ids(value, out)


def _explicit_stop_lookup(message: str) -> str | None:
    match = re.match(
        r"^\s*(?:trouve|cherche|recherche|localise)\s+"
        r"(?:(?:moi|nous)\s+)?(.+?)\s*[.!?\u2026]*\s*$",
        message,
        flags=re.IGNORECASE,
    )
    if match is None:
        return None

    query = match.group(1).strip().rstrip(" \t.,!?;:")
    # « Cherche un trajet de Parcelles à Plateau demain » n'est pas une recherche d'arrêt :
    # on laisse alors le LLM décider (chiffres, mots de trajet ou plusieurs lieux).
    if re.search(
        r"\d|\b(?:trajet|itin[ée]raire|bus|ligne|heure|dur[ée]e|depuis|vers|pour|entre)\b"
        r"|\b(?:de|du|des|d['\u2019])\s.+\s(?:[àa]|au|aux|jusqu['\u2019][àa])\s",
        query,
        flags=re.IGNORECASE,
    ):
        return None
    query = re.sub(
        r"^(?:l['\u2019]arr[e\u00ea]t|arr[e\u00ea]t)\s+",
        "",
        query,
        flags=re.IGNORECASE,
    )
    return query or None


_ORIGIN_RE = re.compile(
    r"\b(?:depuis\s+|(?:en\s+partant|au\s+d[ée]part|d[ée]part|je\s+pars|on\s+part)\s+"
    r"(?:de\s+|du\s+|des\s+|d['\u2019]\s*))"
    r"(?:(?:l['\u2019]arr[eê]t|arr[eê]t)\s+)?(?:(?:la|le|les)\s+|l['\u2019])?"
    r"(?P<stop>[^,;:?!.\n]+?)"
    r"(?=\s*(?:[,;:?!.\n]|$|\s(?:[àa]|au|aux|vers|pour|jusqu|demain|aujourd|ce\s|cet\s|cette\s"
    r"|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|le\s+\d|\d)))",
    flags=re.IGNORECASE,
)


def _origin_from_message(message: str) -> str | None:
    """Arrêt de départ cité mot pour mot par l'usager (« en partant de X », « depuis X »,
    « je pars de X »). Sert à compléter latest_departure quand le LLM oublie origin_stop :
    l'argument vient du texte de l'usager, rien n'est inventé."""
    match = _ORIGIN_RE.search(message)
    if match is None:
        return None
    stop = match.group("stop").strip()
    return stop if stop and not re.search(r"\d", stop) else None


def _norm_stop(text: str) -> str:
    return " ".join(text.lower().split())


_WEEKDAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


class Agent:
    """Conversation à état : les messages et les résultats d'outils persistent entre les tours."""

    def __init__(
        self,
        provider: LLMProvider,
        registry: ToolRegistry,
        *,
        system_prompt: str = SYSTEM_PROMPT,
        max_steps: int = 8,
        max_retries: int = 2,
        trace_path: Path | None = None,
    ) -> None:
        self.provider = provider
        self.registry = registry
        self.max_steps = max_steps
        self.max_retries = max_retries
        self.trace_path = trace_path
        self._system_prompt = system_prompt
        self.reset()

    def _system_with_date(self) -> str:
        now = self.registry.now()
        return (
            f"{self._system_prompt}\n"
            f"Date et heure actuelles à Dakar (UTC+0) : {now.isoformat(timespec='minutes')} "
            f"({_WEEKDAYS[now.weekday()]}). Sers-t'en pour convertir « demain », « ce soir »... "
            "en date ISO 8601 avec fuseau (+00:00)."
        )

    def reset(self) -> None:
        self._messages: list[dict[str, Any]] = [
            {"role": "system", "content": self._system_with_date()}
        ]
        self._user_texts: list[str] = []
        self._tool_results: list[Any] = []

    @property
    def tool_results(self) -> list[Any]:
        """Résultats d'outils de la conversation (lecture seule, pour l'évaluation)."""
        return list(self._tool_results)

    # -- journalisation JSONL (EF3.6) ---------------------------------------------------------
    def _trace(self, event: dict[str, Any]) -> None:
        if self.trace_path is None:
            return
        self.trace_path.parent.mkdir(parents=True, exist_ok=True)
        record = {"ts": datetime.now(UTC).isoformat(), **event}
        with self.trace_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    def _ask(self) -> LLMResponse:
        start = time.perf_counter()
        resp = self.provider.complete(self._messages, self.registry.specs())
        self._trace(
            {
                "event": "llm",
                "provider": self.provider.name,
                "latency_ms": round((time.perf_counter() - start) * 1000, 1),
                "input_tokens": resp.usage.input_tokens,
                "output_tokens": resp.usage.output_tokens,
                "tool_calls": [c.name for c in resp.tool_calls],
            }
        )
        return resp

    def _allowed(self) -> set[float]:
        return allowed_numbers(self._user_texts, self._tool_results)

    # -- exécution d'un appel d'outil ---------------------------------------------------------
    def _handle_call(
        self,
        call: ToolCall,
        failures: dict[str, int],
        log: list[dict[str, Any]],
        prediction_ids: list[str],
    ) -> bool:
        """Exécute un appel, ajoute le résultat aux messages. Retourne True pour abandonner."""
        start = time.perf_counter()
        args = call.arguments
        if (
            call.name == "latest_departure"
            and isinstance(args, dict)
            and not args.get("origin_stop")
        ):
            # Le LLM oublie parfois origin_stop alors que l'usager l'a donné : on le reprend
            # tel quel dans le dernier message de l'usager qui cite un départ.
            origin = next(filter(None, map(_origin_from_message, reversed(self._user_texts))), None)
            if origin is None:
                # « de Keur Massar à Diamniadio » : l'autre arrêt résolu dans ce tour est le départ.
                dest = _norm_stop(str(args.get("destination", "")))
                others = {
                    str(e["arguments"].get("query"))
                    for e in log
                    if e["name"] == "resolve_stop"
                    and e["ok"]
                    and _norm_stop(str(e["arguments"].get("query", ""))) not in ("", dest)
                }
                origin = others.pop() if len(others) == 1 else None
            if origin:
                call = ToolCall(call.id, call.name, {**args, "origin_stop": origin})
        model: BaseModel | None
        model, error = self.registry.validate(call.name, call.arguments)
        result: dict[str, Any]
        abort = False
        if error is not None:
            failures[call.name] = failures.get(call.name, 0) + 1
            result = {"error": error}
            abort = failures[call.name] > self.max_retries
        else:
            assert model is not None
            try:
                result = self.registry.execute(call.name, model)
                _find_prediction_ids(result, prediction_ids)
            except ToolError as exc:
                result = {"error": str(exc)}
        self._tool_results.append(result)
        ok = "error" not in result
        log.append({"name": call.name, "arguments": call.arguments, "ok": ok})
        self._messages.append(
            {
                "role": "tool",
                "tool_call_id": call.id,
                "name": call.name,
                "content": json.dumps(result, ensure_ascii=False, default=str),
            }
        )
        self._trace(
            {
                "event": "tool",
                "name": call.name,
                "ok": ok,
                "error": result.get("error"),
                "latency_ms": round((time.perf_counter() - start) * 1000, 1),
            }
        )
        return abort

    # -- un tour de conversation --------------------------------------------------------------
    def run(self, user_message: str) -> AgentResult:
        self._messages.append({"role": "user", "content": user_message})
        self._user_texts.append(user_message)
        log: list[dict[str, Any]] = []
        prediction_ids: list[str] = []
        blocked: list[float] = []
        failures: dict[str, int] = {}
        corrected = False
        nudged = False

        def finish(text: str, *, fallback: bool = False, raw: Any = None) -> AgentResult:
            message: dict[str, Any] = {"role": "assistant", "content": text}
            if raw is not None and not fallback:
                message["raw"] = raw
            self._messages.append(message)
            return AgentResult(text, log, prediction_ids, blocked, fallback)

        # Une recherche explicite est executee cote Python.
        # La recherche ne depend pas de la decision du LLM.
        lookup_query = _explicit_stop_lookup(user_message)
        if lookup_query is not None:
            lookup_call = ToolCall(
                id=f"required-resolve-stop-{len(self._messages)}",
                name="resolve_stop",
                arguments={"query": lookup_query},
            )
            self._messages.append(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": lookup_call.id,
                            "name": lookup_call.name,
                            "arguments": lookup_call.arguments,
                        }
                    ],
                }
            )

            if self._handle_call(lookup_call, failures, log, prediction_ids):
                return finish(ABORT, fallback=True)

            result = self._tool_results[-1]
            status = result.get("status") if isinstance(result, dict) else None
            candidates = result.get("candidates", []) if isinstance(result, dict) else []
            names = [
                candidate["stop_name"]
                for candidate in candidates
                if isinstance(candidate, dict) and isinstance(candidate.get("stop_name"), str)
            ]

            if status == "resolved" and names:
                return finish(f"J\u2019ai trouv\u00e9 l\u2019arr\u00eat {names[0]}.")
            if status == "ambiguous" and names:
                choices = " ou ".join(names)
                return finish(
                    f"Plusieurs arr\u00eats correspondent \u00e0 votre recherche : "
                    f"{choices}. Lequel souhaitez-vous ?"
                )
            if status == "not_found":
                return finish(
                    "Je n\u2019ai trouv\u00e9 aucun arr\u00eat "
                    "correspondant \u00e0 votre recherche."
                )

            return finish(
                "Je n\u2019ai pas pu confirmer le r\u00e9sultat de cette recherche.",
                fallback=True,
            )

        for _ in range(self.max_steps):
            resp = self._ask()
            if resp.tool_calls:
                self._messages.append(
                    {
                        "role": "assistant",
                        "content": resp.text or "",
                        "raw": resp.raw,
                        "tool_calls": [
                            {"id": c.id, "name": c.name, "arguments": c.arguments}
                            for c in resp.tool_calls
                        ],
                    }
                )
                # Tous les appels d'une même réponse sont traités (appels parallèles, EF3.3).
                aborts = [
                    self._handle_call(c, failures, log, prediction_ids) for c in resp.tool_calls
                ]
                if any(aborts):
                    return finish(ABORT, fallback=True)
                continue

            text = (resp.text or "").strip()
            if not text:
                # Un petit modèle rend parfois un message vide après un outil : une relance.
                if nudged:
                    return finish(FALLBACK, fallback=True)
                nudged = True
                self._messages.append({"role": "user", "content": EMPTY_ANSWER})
                continue
            bad = unsupported_numbers(text, self._allowed())
            if not bad:
                return finish(text, raw=resp.raw)
            blocked.extend(bad)
            if corrected:
                return finish(FALLBACK, fallback=True)
            corrected = True
            self._messages.append({"role": "assistant", "content": text, "raw": resp.raw})
            numbers = ", ".join(f"{n:g}" for n in bad)
            self._messages.append({"role": "user", "content": CORRECTION.format(numbers=numbers)})
        return finish(FALLBACK, fallback=True)
