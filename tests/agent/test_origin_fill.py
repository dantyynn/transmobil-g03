"""Arrêt de départ repris du message de l'usager quand le LLM oublie origin_stop."""

import pytest
from test_agent_loop import WHEN, call, calls, make_agent, say

from transmobil.agent.agent import _origin_from_message


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        (
            "Je dois être à la Place de l'Indépendance demain à 9h en partant de "
            "Guédiawaye Marché : je pars quand ?",
            "Guédiawaye Marché",
        ),
        ("Je pars de Parcelles, je veux arriver à Sandaga à 8h", "Parcelles"),
        ("Depuis la Gare Petersen vers Sandaga demain", "Gare Petersen"),
        ("Au départ de l'arrêt Sandaga pour 9h", "Sandaga"),
        ("En partant d'Almadies demain à 7h", "Almadies"),
        ("Je dois être à Sandaga à 9h, je pars quand ?", None),
        ("Quelle météo demain ?", None),
    ],
)
def test_origin_from_message(message, expected):
    assert _origin_from_message(message) == expected


def test_latest_departure_gets_origin_from_user_text():
    agent, _ = make_agent(
        [
            calls(
                call(
                    "1",
                    "latest_departure",
                    destination="Sandaga",
                    desired_arrival_ts=WHEN,
                    accepted_risk=0.1,
                )
            ),
            say("Partez au plus tard à l'heure indiquée par le service."),
        ]
    )
    res = agent.run(
        "Je dois être à Sandaga demain à 7h30 en partant de Parcelles : je pars quand ?"
    )
    assert res.tool_calls[0]["ok"] is True
    assert res.tool_calls[0]["arguments"]["origin_stop"] == "Parcelles"


def test_explicit_origin_from_llm_is_kept():
    agent, _ = make_agent(
        [
            calls(
                call(
                    "1",
                    "latest_departure",
                    destination="Sandaga",
                    desired_arrival_ts=WHEN,
                    accepted_risk=0.1,
                    origin_stop="Gare Petersen",
                )
            ),
            say("D'accord."),
        ]
    )
    res = agent.run("Je pars de Parcelles pour Sandaga demain à 7h30")
    assert res.tool_calls[0]["arguments"]["origin_stop"] == "Gare Petersen"


def test_origin_taken_from_other_stop_resolved_in_same_turn():
    agent, _ = make_agent(
        [
            calls(
                call("1", "resolve_stop", query="Parcelles"),
                call("2", "resolve_stop", query="Sandaga"),
            ),
            calls(
                call(
                    "3",
                    "latest_departure",
                    destination="Sandaga",
                    desired_arrival_ts=WHEN,
                    accepted_risk=0.1,
                )
            ),
            say("Partez à l'heure indiquée."),
        ]
    )
    res = agent.run("De Parcelles à Sandaga, arrivée demain 7h30")
    assert res.tool_calls[2]["arguments"]["origin_stop"] == "Parcelles"
    assert res.tool_calls[2]["ok"] is True


def test_empty_answer_gets_one_retry_then_fallback():
    agent, _ = make_agent([say(""), say("Bonjour, que puis-je faire pour vous ?")])
    assert agent.run("Bonjour").answer == "Bonjour, que puis-je faire pour vous ?"
    agent, _ = make_agent([say(""), say("")])
    res = agent.run("Bonjour")
    assert res.fallback_used is True
