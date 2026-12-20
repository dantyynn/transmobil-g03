"""Fournisseur Claude (EF3.4) testé avec un faux client : ni réseau ni clé d'API."""

from types import SimpleNamespace

import pytest

from transmobil.agent import Agent, FakeBackend, ToolRegistry
from transmobil.agent.llm import ClaudeProvider, make_provider


class Block(SimpleNamespace):
    def model_dump(self, exclude_none: bool = False) -> dict:
        return {k: v for k, v in vars(self).items() if not (exclude_none and v is None)}


def text(t: str) -> Block:
    return Block(type="text", text=t)


def tool_use(id_: str, name: str, args: dict) -> Block:
    return Block(type="tool_use", id=id_, name=name, input=args)


class FakeMessages:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests: list[dict] = []

    def create(self, **kwargs):
        self.requests.append(kwargs)
        content, stop = self.responses.pop(0)
        return SimpleNamespace(
            content=content,
            stop_reason=stop,
            usage=SimpleNamespace(input_tokens=100, output_tokens=20),
        )


def provider_with(*responses):
    messages = FakeMessages(responses)
    return ClaudeProvider(client=SimpleNamespace(messages=messages)), messages


def test_convert_groups_parallel_tool_results_in_one_user_message():
    system, out = ClaudeProvider._convert_messages(
        [
            {"role": "system", "content": "règles"},
            {"role": "user", "content": "question"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"id": "a", "name": "get_conditions", "arguments": {"departure_ts": "x"}},
                    {"id": "b", "name": "resolve_stop", "arguments": '{"query": "Ngor"}'},
                ],
            },
            {"role": "tool", "tool_call_id": "a", "name": "get_conditions", "content": "{}"},
            {
                "role": "tool",
                "tool_call_id": "b",
                "name": "resolve_stop",
                "content": '{"error": "x"}',
            },
        ]
    )
    assert system == "règles"
    assert [m["role"] for m in out] == ["user", "assistant", "user"]
    assert out[1]["content"][1] == {
        "type": "tool_use",
        "id": "b",
        "name": "resolve_stop",
        "input": {"query": "Ngor"},
    }
    results = out[2]["content"]
    assert [r["tool_use_id"] for r in results] == ["a", "b"]
    assert results[1]["is_error"] is True and "is_error" not in results[0]


def test_convert_replays_raw_blocks_unchanged():
    raw = [{"type": "thinking", "thinking": "", "signature": "sig"}, {"type": "text", "text": "ok"}]
    _, out = ClaudeProvider._convert_messages(
        [{"role": "user", "content": "q"}, {"role": "assistant", "content": "ok", "raw": raw}]
    )
    assert out[1] == {"role": "assistant", "content": raw}


def test_complete_parses_tool_calls_usage_and_request_shape():
    provider, messages = provider_with(
        ([text("Je cherche."), tool_use("t1", "resolve_stop", {"query": "Ngor"})], "tool_use")
    )
    tools = [{"name": "resolve_stop", "description": "d", "parameters": {"type": "object"}}]
    resp = provider.complete(
        [{"role": "system", "content": "S"}, {"role": "user", "content": "q"}], tools
    )

    assert resp.text == "Je cherche."
    assert resp.tool_calls[0].name == "resolve_stop"
    assert resp.tool_calls[0].arguments == {"query": "Ngor"}
    assert resp.usage.input_tokens == 100 and resp.usage.output_tokens == 20
    assert resp.raw[1]["type"] == "tool_use"
    req = messages.requests[0]
    assert req["model"] == "claude-opus-5-5"
    assert req["system"] == "S"
    assert req["output_config"] == {"effort": "low"}
    assert req["tools"] == [
        {"name": "resolve_stop", "description": "d", "input_schema": {"type": "object"}}
    ]
    assert "temperature" not in req


def test_refusal_becomes_plain_answer_without_numbers():
    provider, _ = provider_with(([], "refusal"))
    resp = provider.complete([{"role": "user", "content": "q"}], [])
    assert resp.tool_calls == ()
    assert "ne peux pas" in resp.text


def test_api_errors_are_wrapped():
    class Broken:
        def create(self, **kwargs):
            raise ConnectionError("réseau coupé")

    provider = ClaudeProvider(client=SimpleNamespace(messages=Broken()))
    with pytest.raises(RuntimeError, match="API Claude"):
        provider.complete([{"role": "user", "content": "q"}], [])


def test_invalid_settings_are_rejected():
    with pytest.raises(ValueError):
        ClaudeProvider(model=" ", client=object())
    with pytest.raises(ValueError):
        ClaudeProvider(effort="turbo", client=object())


def test_agent_loop_with_claude_provider_replays_raw_blocks():
    """Boucle complète : appel d'outil puis réponse, blocs bruts rejoués au 2e appel."""
    provider, messages = provider_with(
        ([tool_use("t1", "resolve_stop", {"query": "Sandaga"})], "tool_use"),
        ([text("L'arrêt Sandaga existe bien.")], "end_turn"),
    )
    agent = Agent(provider, ToolRegistry(FakeBackend()))
    result = agent.run("Sandaga est-il un arrêt ?")

    assert result.answer == "L'arrêt Sandaga existe bien."
    assert result.tool_calls[0]["name"] == "resolve_stop"
    second = messages.requests[1]["messages"]
    assert second[1] == {
        "role": "assistant",
        "content": [
            {"type": "tool_use", "id": "t1", "name": "resolve_stop", "input": {"query": "Sandaga"}}
        ],
    }
    assert second[2]["content"][0]["type"] == "tool_result"
    assert "Date et heure actuelles" in messages.requests[0]["system"]


@pytest.mark.parametrize("name", ["claude", "Anthropic", "api"])
def test_make_provider_builds_claude_from_env(monkeypatch, name):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-sans-valeur")
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
    provider = make_provider(name)
    assert isinstance(provider, ClaudeProvider)
    assert provider.model == "claude-sonnet-5-5"


def test_make_provider_reads_ollama_settings_from_env(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    monkeypatch.setenv("OLLAMA_HOST", "http://ollama:11434/")
    monkeypatch.setenv("OLLAMA_KEEP_ALIVE", "30m")
    provider = make_provider("ollama")
    assert provider.model == "llama3.2:3b"
    assert provider.base_url == "http://ollama:11434"
    assert provider.keep_alive == "30m"


def test_ollama_timeout_defaults_to_180_and_reads_env(monkeypatch):
    monkeypatch.delenv("OLLAMA_TIMEOUT", raising=False)
    assert make_provider("ollama").timeout == 180
    monkeypatch.setenv("OLLAMA_TIMEOUT", "90")
    assert make_provider("ollama").timeout == 90
