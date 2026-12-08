"""Tests never call a real LLM or search API, even when a developer's .env holds a key (app.main loads it)."""

import pytest


@pytest.fixture(autouse=True)
def _no_real_api(monkeypatch):
    monkeypatch.setenv("MOCK_LLM", "1")
    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "LLM_API_KEY", "TAVILY_API_KEY"):
        monkeypatch.delenv(key, raising=False)
