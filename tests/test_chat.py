"""Route /chat : la boucle d'agent de B branchée sur l'API, avec un LLM scripté (sans réseau)."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from test_api import LINES, STOPS
from test_pipeline import nine_months
from transmobil.agent import LLMResponse, ScriptedProvider, ToolCall, Usage
from transmobil.api.app import create_app
from transmobil.data import temporal_split
from transmobil.pipeline import ModelConfig, Paths, calibrate, train

NOW = datetime(2025, 9, 15, 6, 0, tzinfo=UTC)
WHEN = "2025-09-15T07:30:00+00:00"


def call(cid, name, **args):
    return ToolCall(id=cid, name=name, arguments=args)


def calls(*tool_calls):
    return LLMResponse(tool_calls=tool_calls, usage=Usage(10, 5))


def say(text):
    return LLMResponse(text=text, usage=Usage(10, 5))


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("chat")
    LINES.to_csv(tmp / "lines.csv", index=False)
    STOPS.to_csv(tmp / "stops.csv", index=False)
    trips = nine_months()
    paths = Paths(
        data_dir=tmp,
        models_dir=tmp / "models",
        lgbm_params=tmp / "absent.json",
        sim_trips=tmp / "absent.parquet",
    )
    split = temporal_split(trips)
    train(paths, ModelConfig.fast(), split=split)
    calibrate(paths, split=split)
    return tmp, trips


def make_client(setup, monkeypatch, *scripts, factory=None):
    """API dont chaque nouvelle conversation reçoit le script suivant de `scripts`."""
    tmp, trips = setup
    monkeypatch.setenv("TRANSMOBIL_AGENT_TRACE", str(tmp / "trace.jsonl"))
    providers = [ScriptedProvider(s) for s in scripts]
    app = create_app(
        models_dir=tmp / "models",
        data_dir=tmp,
        db_path=tmp / "chat.db",
        trips=trips,
        llm_provider=factory or (lambda: providers.pop(0)),
        agent_clock=lambda: NOW,
    )
    return TestClient(app)


def test_chat_runs_tools_through_the_api_and_traces_predictions(setup, monkeypatch):
    client = make_client(
        setup,
        monkeypatch,
        [
            calls(
                call("1", "resolve_stop", query="Plateau"),
                call("2", "resolve_stop", query="Parcelles"),
            ),
            calls(
                call(
                    "3",
                    "predict_trip",
                    origin_stop="S001",
                    dest_stop="S004",
                    departure_ts=WHEN,
                    confidence_level=0.9,
                )
            ),
            say("Voici votre intervalle, avec son identifiant de prédiction."),
        ],
    )
    r = client.post("/chat", json={"message": "Plateau vers Parcelles demain matin ?"})
    assert r.status_code == 200, r.text
    body = r.json()
    names = [c["name"] for c in body["tool_calls"]]
    assert names == ["resolve_stop", "resolve_stop", "predict_trip"]
    assert all(c["ok"] for c in body["tool_calls"])
    assert body["session_id"] and not body["fallback_used"]
    (pid,) = body["prediction_ids"]
    # La prédiction de l'agent est en base, comme toute autre : on peut l'expliquer.
    assert client.get(f"/explain/{pid}").status_code == 200


def test_chat_keeps_the_conversation_per_session(setup, monkeypatch):
    script = [say("Bonjour, où allez-vous ?"), say("Très bien, je note.")]
    provider = ScriptedProvider(script)
    client = make_client(setup, monkeypatch, factory=lambda: provider)
    first = client.post("/chat", json={"message": "Bonjour"}).json()
    second = client.post(
        "/chat", json={"message": "Je vais à Pikine", "session_id": first["session_id"]}
    ).json()
    assert second["session_id"] == first["session_id"]
    users = [m["content"] for m in provider.calls[-1] if m["role"] == "user"]
    assert users == ["Bonjour", "Je vais à Pikine"]


def test_chat_guard_blocks_invented_numbers(setup, monkeypatch):
    client = make_client(
        setup, monkeypatch, [say("Comptez 42 minutes."), say("Toujours 42 minutes.")]
    )
    body = client.post("/chat", json={"message": "Combien de temps ?"}).json()
    assert body["fallback_used"] and 42.0 in body["blocked_numbers"]
    assert "42" not in body["answer"]


def test_chat_tool_errors_go_back_to_the_llm(setup, monkeypatch):
    client = make_client(
        setup,
        monkeypatch,
        [
            calls(call("1", "explain_prediction", trip_id="inconnu12345")),
            say("Je ne trouve pas cette prédiction."),
        ],
    )
    body = client.post("/chat", json={"message": "Explique inconnu12345"}).json()
    assert body["tool_calls"] == [
        {"name": "explain_prediction", "arguments": {"trip_id": "inconnu12345"}, "ok": False}
    ]
    assert not body["fallback_used"]


def test_chat_provider_failures(setup, monkeypatch):
    def broken():
        raise RuntimeError("clé d'API absente")

    assert (
        make_client(setup, monkeypatch, factory=broken)
        .post("/chat", json={"message": "Bonjour"})
        .status_code
        == 503
    )
    # Fournisseur qui tombe en cours de route (réseau, quota) : 502, pas une erreur 500.
    r = make_client(setup, monkeypatch, []).post("/chat", json={"message": "Bonjour"})
    assert r.status_code == 502 and "fournisseur" in r.json()["detail"].lower()
