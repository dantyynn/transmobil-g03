import json
from unittest.mock import MagicMock, patch

import pytest

from transmobil.agent.llm import OllamaProvider, ToolCall


def test_convert_tool_message_uses_tool_name():
    messages = [{"role": "tool", "name": "resolve_stop", "content": '{"status":"resolved"}'}]

    result = OllamaProvider._convert_messages(messages)

    assert result == [
        {
            "role": "tool",
            "content": '{"status":"resolved"}',
            "tool_name": "resolve_stop",
        }
    ]


def test_convert_assistant_tool_calls():
    messages = [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call-1",
                    "name": "resolve_stop",
                    "arguments": '{"query":"Parcelles"}',
                }
            ],
        }
    ]

    result = OllamaProvider._convert_messages(messages)

    assert result[0]["tool_calls"] == [
        {
            "type": "function",
            "function": {
                "name": "resolve_stop",
                "arguments": {"query": "Parcelles"},
            },
        }
    ]


def test_convert_tool_message_without_name_raises():
    with pytest.raises(ValueError, match="nom de l'outil"):
        OllamaProvider._convert_messages([{"role": "tool", "content": "résultat"}])


def test_convert_tools_uses_ollama_function_format():
    tools = [
        {
            "name": "resolve_stop",
            "description": "Résoudre un arrêt",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        }
    ]

    result = OllamaProvider._convert_tools(tools)

    assert result[0]["type"] == "function"
    assert result[0]["function"]["name"] == "resolve_stop"
    assert result[0]["function"]["parameters"] == tools[0]["parameters"]


def test_complete_sends_request_and_parses_tool_call_and_usage():
    response_data = {
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call-1",
                    "function": {
                        "name": "resolve_stop",
                        "arguments": {"query": "Parcelles"},
                    },
                }
            ],
        },
        "prompt_eval_count": 120,
        "eval_count": 35,
    }

    mocked_response = MagicMock()
    mocked_response.read.return_value = json.dumps(response_data).encode("utf-8")

    provider = OllamaProvider(model="qwen2.5:1.5b")

    with patch(
        "transmobil.agent.llm.urlopen",
        return_value=mocked_response,
    ) as mocked_urlopen:
        mocked_urlopen.return_value.__enter__.return_value = mocked_response
        result = provider.complete(
            messages=[{"role": "user", "content": "Trouve Parcelles"}],
            tools=[
                {
                    "name": "resolve_stop",
                    "description": "Résoudre un arrêt",
                    "parameters": {"type": "object"},
                }
            ],
        )

    request = mocked_urlopen.call_args.args[0]
    payload = json.loads(request.data.decode("utf-8"))

    assert request.full_url == "http://localhost:11434/api/chat"
    assert payload["model"] == "qwen2.5:1.5b"
    assert payload["stream"] is False
    assert payload["keep_alive"] == "1h"
    assert len(payload["tools"]) == 1

    assert isinstance(result.tool_calls[0], ToolCall)
    assert result.tool_calls[0].name == "resolve_stop"
    assert result.tool_calls[0].arguments == {"query": "Parcelles"}
    assert result.usage.input_tokens == 120
    assert result.usage.output_tokens == 35


def test_complete_rejects_invalid_json():
    mocked_response = MagicMock()
    mocked_response.read.return_value = b"{invalid json"

    with patch(
        "transmobil.agent.llm.urlopen",
        return_value=mocked_response,
    ) as mocked_urlopen:
        mocked_urlopen.return_value.__enter__.return_value = mocked_response

        with pytest.raises(RuntimeError, match="JSON invalide"):
            OllamaProvider().complete([{"role": "user", "content": "Bonjour"}], [])


def test_complete_rejects_missing_message():
    mocked_response = MagicMock()
    mocked_response.read.return_value = b'{"done": true}'

    with patch(
        "transmobil.agent.llm.urlopen",
        return_value=mocked_response,
    ) as mocked_urlopen:
        mocked_urlopen.return_value.__enter__.return_value = mocked_response

        with pytest.raises(RuntimeError, match="message absent"):
            OllamaProvider().complete([{"role": "user", "content": "Bonjour"}], [])


def test_complete_rejects_invalid_tool_arguments():
    response_data = {
        "message": {
            "content": "",
            "tool_calls": [
                {
                    "function": {
                        "name": "resolve_stop",
                        "arguments": ["Parcelles"],
                    }
                }
            ],
        }
    }

    mocked_response = MagicMock()
    mocked_response.read.return_value = json.dumps(response_data).encode("utf-8")

    with patch(
        "transmobil.agent.llm.urlopen",
        return_value=mocked_response,
    ) as mocked_urlopen:
        mocked_urlopen.return_value.__enter__.return_value = mocked_response

        with pytest.raises(RuntimeError, match="Arguments de fonction invalides"):
            OllamaProvider().complete([{"role": "user", "content": "Trouve Parcelles"}], [])


def test_complete_converts_connection_error():
    from urllib.error import URLError

    with patch(
        "transmobil.agent.llm.urlopen",
        side_effect=URLError("serveur indisponible"),
    ):
        with pytest.raises(RuntimeError, match="Impossible de joindre Ollama"):
            OllamaProvider().complete([{"role": "user", "content": "Bonjour"}], [])


def test_tool_call_written_as_text_is_recovered():
    from transmobil.agent.llm import _calls_written_as_text

    text = (
        "Une fois arrivé à Keur Massar\n"
        '{"name": "resolve_stop", "arguments": {"query":"Keur Massar"}}\nRésolu.'
    )
    rest, found = _calls_written_as_text(text, {"resolve_stop"})
    assert rest == ""
    assert found[0].name == "resolve_stop"
    assert found[0].arguments == {"query": "Keur Massar"}


def test_plain_text_and_unknown_json_are_left_alone():
    from transmobil.agent.llm import _calls_written_as_text

    for text in ["Prenez la ligne L01.", 'Voir {"name": "autre", "arguments": {}}', "{pas du json"]:
        rest, found = _calls_written_as_text(text, {"resolve_stop"})
        assert rest == text and found == []
