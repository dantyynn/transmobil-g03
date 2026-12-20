import pytest

from transmobil.agent import OllamaProvider, make_provider


def test_make_provider_returns_ollama():
    provider = make_provider("ollama")

    assert isinstance(provider, OllamaProvider)
    assert provider.name == "ollama"


def test_make_provider_accepts_case_and_surrounding_spaces():
    provider = make_provider(" Ollama ")

    assert isinstance(provider, OllamaProvider)


@pytest.mark.parametrize("name", [None, "", "   "])
def test_make_provider_rejects_missing_name(name):
    with pytest.raises(ValueError, match="Aucun fournisseur"):
        make_provider(name)


def test_make_provider_rejects_unknown_name():
    with pytest.raises(ValueError, match="Fournisseur LLM inconnu"):
        make_provider("openai")
