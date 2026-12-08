"""Runtime settings read from the environment (.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _env(name: str, default: str = "") -> str:
    """Read an env var, dropping an inline `# comment` (python-dotenv keeps them for unquoted values)."""
    return os.getenv(name, default).split(" #")[0].split("\t#")[0].strip()


@dataclass(frozen=True)
class Settings:
    mock: bool
    model: str
    max_repair_rounds: int
    has_api_key: bool
    provider: str = "anthropic"  # "anthropic" (Claude) or "openai" (any OpenAI-compatible endpoint)
    base_url: str = ""           # OpenAI-compatible base URL; empty = Gemini (AI Studio)
    effort: str = ""             # Claude output_config.effort; empty = model default
    max_review_rounds: int = 2   # how often each LLM reviewer may send its step back
    strong_model: str = ""       # for complex wiring and for one last try when a step still fails; "" = off

    @classmethod
    def from_env(cls) -> Settings:
        provider = _env("LLM_PROVIDER", "anthropic").lower() or "anthropic"
        if provider == "anthropic":
            model, key = _env("ANTHROPIC_MODEL", "claude-sonnet-5-5"), _env("ANTHROPIC_API_KEY")
            strong = _env("ANTHROPIC_MODEL_STRONG")
        else:
            model, key = _env("LLM_MODEL"), _env("LLM_API_KEY")
            # Gemini (no LLM_BASE_URL): Pro by default. Other servers: only when set.
            strong = _env("LLM_MODEL_STRONG", "" if _env("LLM_BASE_URL") else "gemini-pro-latest")
        return cls(
            mock=_env("MOCK_LLM", "0") == "1",
            model=model,
            max_repair_rounds=int(_env("MAX_REPAIR_ROUNDS", "2") or 2),
            has_api_key=bool(key),
            provider=provider,
            base_url=_env("LLM_BASE_URL"),
            effort=_env("LLM_EFFORT"),
            max_review_rounds=int(_env("MAX_REVIEW_ROUNDS", "2") or 2),
            strong_model="" if strong in ("", "off", "none", model) else strong,
        )

    @property
    def effective_mock(self) -> bool:
        """Mock mode is used when asked for, or when there is no API key for the chosen provider."""
        return self.mock or not self.has_api_key
