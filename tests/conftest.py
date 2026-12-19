"""Réglages communs : les tests n'appellent jamais un vrai LLM, même si un .env local existe."""

import pytest


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch):
    # Variables définies (même vides) : load_dotenv() ne les remplace pas par celles du .env.
    monkeypatch.setenv("TRANSMOBIL_LLM_PROVIDER", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
