import json
from datetime import UTC, datetime

import pytest

from transmobil.agent import (
    Agent,
    FakeBackend,
    LLMResponse,
    ScriptedProvider,
    ToolCall,
    ToolRegistry,
    Usage,
)

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
WHEN = "2026-12-16T07:30:00+00:00"


def call(cid: str, name: str, **args) -> ToolCall:
    return ToolCall(id=cid, name=name, arguments=args)


def calls(*tool_calls: ToolCall) -> LLMResponse:
    return LLMResponse(tool_calls=tool_calls, usage=Usage(10, 5))


def say(text: str) -> LLMResponse:
    return LLMResponse(text=text, usage=Usage(10, 5))


def make_agent(responses, trace_path=None, backend=None):
    provider = ScriptedProvider(responses)
    registry = ToolRegistry(backend or FakeBackend(), clock=lambda: NOW)
    return Agent(provider, registry, trace_path=trace_path), provider


def last_tool_messages(provider, n=1):
    return [m for m in provider.calls[-1] if m["role"] == "tool"][-n:]


def test_end_to_end_with_parallel_calls_and_traceability():
    agent, provider = make_agent(
        [
            calls(
                call("1", "resolve_stop", query="Parcelles"),
                call("2", "resolve_stop", query="Sandaga"),
            ),
            calls(
                call(
                    "3",
                    "predict_trip",
                    origin_stop="Parcelles",
                    dest_stop="Sandaga",
                    departure_ts=WHEN,
                    confidence_level=0.9,
                )
            ),
            say("Comptez entre 28 et 52 minutes, avec 90 % de confiance (réf. pred-0001)."),
        ]
    )
    res = agent.run("Je pars de Parcelles à 7h30, j'arrive à Sandaga quand ?")
    assert "52" in res.answer and not res.fallback_used and res.blocked_numbers == []
    assert [c["name"] for c in res.tool_calls] == ["resolve_stop", "resolve_stop", "predict_trip"]
    assert res.prediction_ids == ["pred-0001"]
    # les deux résultats parallèles ont bien été renvoyés au LLM
    assert len([m for m in provider.calls[1] if m["role"] == "tool"]) == 2


def test_ambiguous_stop_leads_to_a_question_not_a_guess():
    agent, provider = make_agent(
        [
            calls(call("1", "resolve_stop", query="Marché")),
            say("Plusieurs arrêts correspondent : Marché Kermel ou Marché Tilène ?"),
        ]
    )
    res = agent.run("Je vais au Marché")
    assert [c["name"] for c in res.tool_calls] == ["resolve_stop"]
    assert "?" in res.answer
    content = json.loads(last_tool_messages(provider)[0]["content"])
    assert content["status"] == "ambiguous" and len(content["candidates"]) == 2


def test_invalid_call_is_sent_back_to_the_llm_and_corrected():
    agent, provider = make_agent(
        [
            calls(
                call(
                    "1",
                    "predict_trip",
                    origin_stop="Parcelles",
                    dest_stop="Sandaga",
                    departure_ts=WHEN,
                    confidence_level=1.5,
                )
            ),
            calls(
                call(
                    "2",
                    "predict_trip",
                    origin_stop="Parcelles",
                    dest_stop="Sandaga",
                    departure_ts=WHEN,
                    confidence_level=0.9,
                )
            ),
            say("Entre 28 et 52 minutes."),
        ]
    )
    res = agent.run("Parcelles vers Sandaga demain 7h30")
    first_error = [m for m in provider.calls[1] if m["role"] == "tool"][0]
    err = json.loads(first_error["content"])["error"]
    assert "confidence_level" in err and "réessaie" in err
    assert [c["ok"] for c in res.tool_calls] == [False, True]
    assert res.answer == "Entre 28 et 52 minutes."


def test_gives_up_after_two_failed_corrections():
    bad = call(
        "x", "predict_trip", origin_stop="A", dest_stop="B", departure_ts=WHEN, confidence_level=2.0
    )
    agent, provider = make_agent([calls(bad), calls(bad), calls(bad), say("jamais appelé")])
    res = agent.run("Prédis")
    assert res.fallback_used and len(provider.calls) == 3  # initial + 2 corrections, puis stop
    assert "reformuler" in res.answer


def test_invented_number_triggers_one_correction():
    agent, _ = make_agent(
        [
            calls(
                call(
                    "1",
                    "predict_trip",
                    origin_stop="Parcelles",
                    dest_stop="Sandaga",
                    departure_ts=WHEN,
                    confidence_level=0.9,
                )
            ),
            say("Comptez environ 45 minutes."),  # 45 ne vient d'aucun outil
            say("Entre 28 et 52 minutes."),
        ]
    )
    res = agent.run("Parcelles vers Sandaga demain 7h30")
    assert res.blocked_numbers == [45.0] and not res.fallback_used
    assert res.answer == "Entre 28 et 52 minutes."


def test_persistent_hallucination_falls_back_to_safe_answer():
    agent, _ = make_agent([say("Environ 45 minutes."), say("Environ 46 minutes.")])
    res = agent.run("Combien de temps jusqu'à Sandaga ?")
    assert res.fallback_used and "46" not in res.answer and res.blocked_numbers == [45.0, 46.0]


def test_past_date_error_reaches_the_llm():
    agent, provider = make_agent(
        [
            calls(
                call(
                    "1",
                    "predict_trip",
                    origin_stop="Parcelles",
                    dest_stop="Sandaga",
                    departure_ts="2026-12-01T07:30:00+00:00",
                    confidence_level=0.9,
                )
            ),
            say("Cette date est passée : pouvez-vous en donner une à venir ?"),
        ]
    )
    res = agent.run("Prédis pour le 1er décembre")
    assert "passé" in json.loads(last_tool_messages(provider)[0]["content"])["error"]
    assert res.tool_calls[0]["ok"] is False and res.prediction_ids == []


def test_unknown_tool_name_is_reported():
    agent, provider = make_agent([calls(call("1", "drop_table")), say("Je ne peux pas.")])
    agent.run("Supprime la base")
    assert "inconnu" in json.loads(last_tool_messages(provider)[0]["content"])["error"]


def test_conversation_memory_across_turns():
    agent, provider = make_agent(
        [
            calls(call("1", "resolve_stop", query="Marché")),
            say("Marché Kermel ou Marché Tilène ?"),
            calls(call("2", "resolve_stop", query="Marché Kermel")),
            say("Merci, c'est noté : Marché Kermel."),
        ]
    )
    agent.run("Je vais au Marché")
    res = agent.run("Marché Kermel")
    assert res.tool_calls[0]["ok"]
    roles = [m["role"] for m in provider.calls[-1]]
    assert roles.count("user") == 2  # le premier tour est toujours dans le contexte


def test_trace_jsonl_records_llm_and_tool_events(tmp_path):
    trace = tmp_path / "logs" / "trace.jsonl"
    agent, _ = make_agent(
        [calls(call("1", "resolve_stop", query="Parcelles")), say("Arrêt trouvé.")],
        trace_path=trace,
    )
    agent.run("Où est Parcelles ?")
    events = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
    assert [e["event"] for e in events] == ["llm", "tool", "llm"]
    assert events[0]["input_tokens"] == 10 and "latency_ms" in events[1]
    assert events[1]["name"] == "resolve_stop" and events[1]["ok"] is True


@pytest.mark.parametrize("max_steps", [1])
def test_step_limit_returns_fallback(max_steps):
    provider = ScriptedProvider([calls(call("1", "resolve_stop", query="Parcelles"))])
    agent = Agent(provider, ToolRegistry(FakeBackend(), clock=lambda: NOW), max_steps=max_steps)
    assert agent.run("Où est Parcelles ?").fallback_used


@pytest.mark.parametrize(
    ("message", "expected_query", "expected_fragments"),
    [
        (
            "Trouve Gare Petersen.",
            "Gare Petersen",
            ["Gare Petersen"],
        ),
        (
            "Trouve l'arr\u00eat March\u00e9.",
            "March\u00e9",
            ["March\u00e9 Kermel", "March\u00e9 Til\u00e8ne", "?"],
        ),
        (
            "Recherche l'arr\u00eat A\u00e9roport Blaise Diagne.",
            "A\u00e9roport Blaise Diagne",
            ["aucun arr\u00eat"],
        ),
    ],
)
def test_explicit_stop_lookup_preflight(message, expected_query, expected_fragments):
    agent, provider = make_agent([])

    result = agent.run(message)

    assert len(result.tool_calls) == 1
    assert result.tool_calls[0]["name"] == "resolve_stop"
    assert result.tool_calls[0]["arguments"]["query"] == expected_query
    assert all(fragment in result.answer for fragment in expected_fragments)
    assert provider.calls == []
    assert result.fallback_used is False


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Trouve Gare Petersen.", "Gare Petersen"),
        ("Trouve l'arr\u00eat March\u00e9.", "March\u00e9"),
        (
            "Recherche l'arr\u00eat A\u00e9roport Blaise Diagne.",
            "A\u00e9roport Blaise Diagne",
        ),
        ("Cherche Parcelles", "Parcelles"),
        ("Je vais au March\u00e9", None),
        ("Bonjour, comment vas-tu ?", None),
    ],
)
def test_explicit_stop_lookup_extraction(message, expected):
    from transmobil.agent.agent import _explicit_stop_lookup

    assert _explicit_stop_lookup(message) == expected
