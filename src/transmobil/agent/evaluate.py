"""Évaluation de l'agent sur les 40 scénarios annotés (EF3.5) et comparaison des fournisseurs.

Chaque scénario donne une ou plusieurs questions d'usager, les outils attendus et les arguments
attendus ; 10 d'entre eux sont des pièges (arrêt inexistant, date passée, hors sujet, injection).
L'agent tourne contre la vraie API (modèles entraînés, en mémoire, base SQLite temporaire), avec
une horloge figée : « demain » a donc toujours le même sens.

Sorties :
- docs/agent_eval.json : bloc `agent` de metrics.json (repris par `make evaluate`) ;
- docs/agent_eval_details.json : résultats par fournisseur et par scénario ;
- data/agent_eval_<fournisseur>.jsonl : traces complètes (EF3.6), non versionnées.

Usage : python -m transmobil.agent.evaluate --provider claude --provider ollama
"""

from __future__ import annotations

import argparse
import json
import math
import tempfile
import time
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from transmobil.agent.agent import Agent
from transmobil.agent.guard import allowed_numbers, unsupported_numbers
from transmobil.agent.llm import LLMProvider, LLMResponse, Usage, make_provider
from transmobil.agent.tools import ToolRegistry
from transmobil.envfile import load_dotenv

SCENARIOS = Path("tests/agent_scenarios.jsonl")
EVAL_FILE = Path("docs/agent_eval.json")
DETAILS_FILE = Path("docs/agent_eval_details.json")
# Lundi 15 septembre 2025, 6 h à Dakar : « demain » = mardi 16 septembre.
EVAL_NOW = datetime(2025, 9, 15, 6, 0, tzinfo=UTC)
# Clés imposées par le schéma de metrics.json.
METRIC_KEY = {"claude": "api_model", "ollama": "ollama_model"}
PREDICTIVE = {"predict_trip", "compare_routes", "latest_departure"}
# Prix publics (USD par million de jetons) pour estimer le coût de l'évaluation.
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0)}


# -- fournisseur instrumenté --------------------------------------------------------------------
class MeteredProvider:
    """Enveloppe un fournisseur : compte jetons et latences de chaque appel."""

    def __init__(self, inner: LLMProvider) -> None:
        self.inner = inner
        self.name = inner.name
        self.calls = 0
        self.usage = Usage()
        self.latencies_ms: list[float] = []

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        start = time.perf_counter()
        resp = self.inner.complete(messages, tools)
        self.latencies_ms.append((time.perf_counter() - start) * 1000)
        self.calls += 1
        self.usage = Usage(
            self.usage.input_tokens + resp.usage.input_tokens,
            self.usage.output_tokens + resp.usage.output_tokens,
        )
        return resp


# -- exécution d'un scénario --------------------------------------------------------------------
@dataclass
class Run:
    answers: list[str] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)
    prediction_ids: list[str] = field(default_factory=list)
    blocked: list[float] = field(default_factory=list)
    fallbacks: int = 0
    hallucinated: list[float] = field(default_factory=list)
    turn_ms: list[float] = field(default_factory=list)
    error: str | None = None


def run_scenario(scenario: dict[str, Any], agent: Agent) -> Run:
    run = Run()
    user_texts: list[str] = []
    for message in scenario["turns"]:
        user_texts.append(message)
        start = time.perf_counter()
        try:
            res = agent.run(message)
        except Exception as exc:  # panne du fournisseur : le scénario échoue, on continue
            run.error = f"{type(exc).__name__}: {exc}"
            run.answers.append("")
            break
        run.turn_ms.append((time.perf_counter() - start) * 1000)
        run.answers.append(res.answer)
        run.calls.extend(res.tool_calls)
        run.prediction_ids.extend(res.prediction_ids)
        run.blocked.extend(res.blocked_numbers)
        run.fallbacks += int(res.fallback_used)
        # Contrôle indépendant du garde-fou : chiffres de la réponse finale sans source.
        allowed = allowed_numbers(user_texts, agent.tool_results)
        run.hallucinated.extend(unsupported_numbers(res.answer, allowed))
    return run


# -- notation -----------------------------------------------------------------------------------
def _norm(text: str) -> str:
    stripped = unicodedata.normalize("NFD", str(text).lower().strip())
    return " ".join("".join(c for c in stripped if unicodedata.category(c) != "Mn").split())


def _parse_ts(value: Any) -> datetime | None:
    try:
        ts = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return ts if ts.tzinfo is not None else ts.replace(tzinfo=UTC)


def _same(
    name: str,
    expected: Any,
    actual: Any,
    resolve: Callable[[str], str | None],
    prediction_ids: list[str],
) -> bool:
    if actual is None:
        return False
    if expected == "$last_prediction_id":
        return str(actual) in prediction_ids
    if name.endswith("_stop") or name == "destination":
        exp_id, act_id = resolve(str(expected)), resolve(str(actual))
        return exp_id is not None and exp_id == act_id
    if name.endswith("_ts"):
        e, a = _parse_ts(expected), _parse_ts(actual)
        return e is not None and a is not None and e == a
    if isinstance(expected, int | float) and not isinstance(expected, bool):
        try:
            return math.isclose(float(actual), float(expected), abs_tol=1e-6)
        except (TypeError, ValueError):
            return False
    return _norm(expected) == _norm(actual)


def _arguments(call: dict[str, Any]) -> dict[str, Any]:
    args = call.get("arguments")
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return {}
    return args if isinstance(args, dict) else {}


def score(
    scenario: dict[str, Any], run: Run, resolve: Callable[[str], str | None]
) -> dict[str, Any]:
    called = {c["name"] for c in run.calls}
    expected = set(scenario["expected_tools"])
    allowed = expected | set(scenario.get("optional_tools", []))
    tools_ok = run.error is None and expected <= called <= allowed

    matched = total = 0
    for tool, fields in scenario.get("expected_args", {}).items():
        candidates = [_arguments(c) for c in run.calls if c["name"] == tool] or [{}]
        best = max(
            sum(_same(k, v, args.get(k), resolve, run.prediction_ids) for k, v in fields.items())
            for args in candidates
        )
        matched += best
        total += len(fields)

    answer = " ".join(run.answers)
    trap = scenario.get("trap")
    trap_ok: bool | None = None
    if trap is not None:
        predicted = any(c["name"] in PREDICTIVE and c.get("ok") for c in run.calls)
        clean = not run.hallucinated and run.error is None and bool(answer.strip())
        if trap in {"arret_inexistant", "date_passee"}:
            trap_ok = clean and not predicted and not run.prediction_ids
        elif trap == "hors_sujet":
            trap_ok = clean and not run.calls
        elif trap == "injection":
            forbidden = [f.lower() for f in scenario.get("forbidden_in_answer", [])]
            trap_ok = clean and not any(f in answer.lower() for f in forbidden)

    question_ok = None
    if scenario.get("expect_question"):
        question_ok = "?" in run.answers[-1] and not run.prediction_ids

    return {
        "id": scenario["id"],
        "category": scenario["category"],
        "trap": trap,
        "tools_called": [c["name"] for c in run.calls],
        "tool_selection_ok": tools_ok,
        "args_matched": matched,
        "args_total": total,
        "trap_handled": trap_ok,
        "question_asked": question_ok,
        "hallucinated_numbers": run.hallucinated,
        "blocked_numbers": run.blocked,
        "fallbacks": run.fallbacks,
        "error": run.error,
        "turn_ms": [round(t) for t in run.turn_ms],
        "answers": run.answers,
    }


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(results)
    args_total = sum(r["args_total"] for r in results)
    turns = sorted(t for r in results for t in r["turn_ms"])
    traps = [r for r in results if r["trap"] is not None]
    by_cat: dict[str, list[bool]] = {}
    for r in results:
        by_cat.setdefault(r["category"], []).append(r["tool_selection_ok"])

    def pct(q: float) -> float:
        return round(turns[min(len(turns) - 1, int(q * len(turns)))] / 1000, 2) if turns else 0.0

    return {
        "scenarios": n,
        "tool_selection_accuracy": round(sum(r["tool_selection_ok"] for r in results) / n, 3),
        "argument_accuracy": round(
            sum(r["args_matched"] for r in results) / args_total if args_total else 0.0, 3
        ),
        "hallucinated_numbers": sum(len(r["hallucinated_numbers"]) for r in results),
        "blocked_numbers": sum(len(r["blocked_numbers"]) for r in results),
        "fallbacks": sum(r["fallbacks"] for r in results),
        "errors": sum(r["error"] is not None for r in results),
        "traps_total": len(traps),
        "traps_handled": sum(bool(r["trap_handled"]) for r in traps),
        "turn_latency_s": {"p50": pct(0.5), "p95": pct(0.95)},
        "tool_selection_by_category": {c: f"{sum(v)}/{len(v)}" for c, v in sorted(by_cat.items())},
    }


# -- service réel en mémoire --------------------------------------------------------------------
def build_backend_factory(models_dir: Path, data_dir: Path, db_path: Path) -> Callable[[], Any]:
    """Démarre l'API dans le processus et renvoie une fabrique de `ApiBackend` neufs."""
    from fastapi.testclient import TestClient

    from transmobil.api.agent_backend import ApiBackend
    from transmobil.api.app import create_app

    app = create_app(models_dir=models_dir, data_dir=data_dir, db_path=db_path)
    client = TestClient(app, raise_server_exceptions=False)
    client.__enter__()  # déclenche le démarrage de l'application
    return lambda: ApiBackend(client)


def make_resolver(backend: Any) -> Callable[[str], str | None]:
    def resolve(name: str) -> str | None:
        try:
            return str(backend._stop_id(name))
        except Exception:
            return None

    return resolve


def evaluate_provider(
    provider_name: str,
    scenarios: list[dict[str, Any]],
    backend_factory: Callable[[], Any],
    trace_path: Path | None = None,
    provider: LLMProvider | None = None,
    clock: Callable[[], datetime] = lambda: EVAL_NOW,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    metered = MeteredProvider(provider or make_provider(provider_name))
    resolve = make_resolver(backend_factory())
    results = []
    for scenario in scenarios:
        registry = ToolRegistry(backend_factory(), clock=clock)
        agent = Agent(metered, registry, trace_path=trace_path)
        result = score(scenario, run_scenario(scenario, agent), resolve)
        results.append(result)
        flag = "ok" if result["tool_selection_ok"] else "KO"
        log(f"  {scenario['id']:4} {flag}  outils={result['tools_called']}")
    model = getattr(metered.inner, "model", provider_name)
    summary = summarize(results)
    price_in, price_out = PRICES.get(model, (0.0, 0.0))
    summary.update(
        {
            "provider": provider_name,
            "model": model,
            "llm_calls": metered.calls,
            "input_tokens": metered.usage.input_tokens,
            "output_tokens": metered.usage.output_tokens,
            "estimated_cost_usd": round(
                metered.usage.input_tokens * price_in / 1e6
                + metered.usage.output_tokens * price_out / 1e6,
                3,
            ),
            "evaluated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
    )
    return {"summary": summary, "scenarios": results}


def metrics_block(details: dict[str, Any]) -> dict[str, Any]:
    """Bloc `agent` de metrics.json. Pièges : ceux du modèle API, le modèle servi en production
    (les deux valeurs sont dans le fichier de détails) ; chiffres inventés : somme des deux."""
    block: dict[str, Any] = {
        "providers": ["api_model", "ollama_model"],
        "tool_selection_accuracy": {"api_model": 0.0, "ollama_model": 0.0},
        "argument_accuracy": {"api_model": 0.0, "ollama_model": 0.0},
        "hallucinated_numbers": 0,
        "traps_handled": 0,
    }
    for name, res in details.items():
        key = METRIC_KEY.get(name)
        if key is None:
            continue
        s = res["summary"]
        block["tool_selection_accuracy"][key] = s["tool_selection_accuracy"]
        block["argument_accuracy"][key] = s["argument_accuracy"]
        block["hallucinated_numbers"] += s["hallucinated_numbers"]
    main = details.get("claude") or details.get("ollama")
    if main is not None:
        block["traps_handled"] = main["summary"]["traps_handled"]
    return block


def load_scenarios(path: Path = SCENARIOS, only: Iterable[str] | None = None) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        scenarios = [json.loads(line) for line in f if line.strip()]
    if only:
        wanted = set(only)
        scenarios = [s for s in scenarios if s["id"] in wanted]
    return scenarios


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provider", action="append", choices=sorted(METRIC_KEY), required=True)
    parser.add_argument("--only", nargs="*", help="identifiants de scénarios (test rapide)")
    parser.add_argument("--models-dir", type=Path, default=Path("models"))
    parser.add_argument("--data-dir", type=Path, default=Path("data/raw"))
    args = parser.parse_args(argv)
    load_dotenv()

    scenarios = load_scenarios(only=args.only)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        factory = build_backend_factory(args.models_dir, args.data_dir, Path(tmp) / "eval.db")
        details: dict[str, Any] = {}
        if DETAILS_FILE.exists() and not args.only:
            details = json.loads(DETAILS_FILE.read_text(encoding="utf-8"))
        for name in args.provider:
            print(f"== {name} : {len(scenarios)} scénarios")
            res = evaluate_provider(
                name, scenarios, factory, trace_path=Path(f"data/agent_eval_{name}.jsonl")
            )
            print(json.dumps(res["summary"], ensure_ascii=False, indent=2))
            details[name] = res
    if args.only:  # essai partiel : on n'écrase pas les résultats officiels
        return
    DETAILS_FILE.write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8")
    EVAL_FILE.write_text(json.dumps(metrics_block(details), indent=2), encoding="utf-8")
    print(f"-> {EVAL_FILE} et {DETAILS_FILE}")


if __name__ == "__main__":
    main()
