"""LangChain chat models for the graph's LLM nodes.

`make_chat(settings)` returns a `ChatTool`: a LangChain chat model plus what Wirewise needs around it.
- anthropic: `ChatAnthropic` (Claude). Strict tools, prompt caching on the system block, `auto` tool
  choice: Claude Sonnet/Opus 5.5 reject a forced tool_choice with a 400.
- openai: `ChatOpenAI` against any OpenAI-compatible endpoint (Gemini by default, Groq, OpenRouter).
  `tool_choice="required"`, falling back to `auto` if the server rejects it.

Conversations live in the graph state as LangChain messages, so a node can be re-run (repair round)
or resumed after a human-in-the-loop pause. `ChatTool.call` is stateless.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field, replace
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from app.settings import Settings

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
MAX_TOKENS = 16000
MAX_TOKENS_STRONG = 32000  # the strong model thinks longer (Gemini Pro always thinks)
TIMEOUT_S = 180

# USD per million tokens: input, output, cache read, cache write (5-minute TTL = 1.25x input).
# Haiku 5.5 cache read assumed at the usual 0.1x of input. Models not listed (free-tier keys) cost 0.
PRICES: dict[str, tuple[float, float, float, float]] = {
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
}

# Models that take the server-side refusal fallback (beta). Electronics prompts should never be
# declined, but if a safety classifier misfires the request is re-run instead of failing.
FALLBACK_MODELS = {"claude-sonnet-5-5", "claude-opus-5-5"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"


TRUNCATED = ("the answer was cut off at the output token limit before the tool call was complete. Keep it "
             "shorter: brief notes, no repeated text, nothing the schema does not ask for")


class LLMError(RuntimeError):
    """The model could not produce a usable answer (refusal, truncation, no tool call, HTTP error)."""


@dataclass
class Usage:
    input_tokens: int = 0       # uncached input
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass
class Reply:
    message: AIMessage
    args: dict | None = None  # the tool input, or None when the model did not call the tool
    error: str = ""           # why the tool input could not be read
    usage: Usage = field(default_factory=Usage)


def _loose(schema: Any) -> Any:
    """Drop `additionalProperties`: several OpenAI-compatible servers reject it. Pydantic checks shape."""
    if isinstance(schema, dict):
        return {k: _loose(v) for k, v in schema.items() if k != "additionalProperties"}
    if isinstance(schema, list):
        return [_loose(v) for v in schema]
    return schema


def usage_of(msg: AIMessage) -> Usage:
    """LangChain reports total input (cache included) plus cache details; split them for pricing.

    Gemini's OpenAI-compatible endpoint leaves thinking tokens out of `completion_tokens` but counts
    them in `total_tokens` (and bills them as output), so output is total minus input when that is more."""
    u = msg.usage_metadata or {}
    details = u.get("input_token_details") or {}
    read, write = details.get("cache_read") or 0, details.get("cache_creation") or 0
    total_in, out = u.get("input_tokens") or 0, u.get("output_tokens") or 0
    out = max(out, (u.get("total_tokens") or 0) - total_in)
    return Usage(input_tokens=max(0, total_in - read - write),
                 output_tokens=out, cache_read_tokens=read, cache_write_tokens=write)


def _http_error(e: Exception) -> LLMError | None:
    """Turn SDK HTTP errors (openai / anthropic) into messages a user can act on."""
    status = getattr(e, "status_code", None)
    if status is None:
        resp = getattr(e, "response", None)
        status = getattr(resp, "status_code", None)
    if status is None:
        return None
    if status == 429:
        return LLMError("The LLM provider's rate limit was reached (free tiers allow only a few requests per "
                        "minute). Wait a minute and try again.")
    if status in (401, 403):
        return LLMError(f"The LLM provider rejected the API key (HTTP {status}). Check the key in .env.")
    if status == 402:
        return LLMError("The LLM provider says the account has no credits (HTTP 402). For a free Gemini key, "
                        "create the key in a project without billing at https://aistudio.google.com/apikey.")
    return LLMError(f"LLM provider returned HTTP {status}: {str(e)[:400]}")


class ChatTool:
    """A chat model that answers through one tool. `kind` is 'anthropic' or 'openai'."""

    def __init__(self, chat: BaseChatModel, model: str, kind: str):
        self.chat, self.model, self.kind = chat, model, kind
        self.tool_choice = "required" if kind == "openai" else None  # None = provider default (auto)
        # Why this model cannot be used with this key (HTTP 401/403/404), once a call has found out.
        # Set by the graph for the strong model, so later plans do not try it again.
        self.unavailable = ""

    # --- message building ------------------------------------------------------------------------
    def system(self, text: str, cache: bool = False) -> SystemMessage:
        if self.kind == "anthropic" and cache:
            return SystemMessage(content=[{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}])
        return SystemMessage(content=text)

    def start(self, system: str, user: str, cache_system: bool = False) -> list[BaseMessage]:
        return [self.system(system, cache_system), HumanMessage(content=user)]

    def feedback(self, messages: list[BaseMessage], text: str) -> list[BaseMessage]:
        """The conversation for the next try: the model's last answer and what to fix.

        Anthropic: an error result for each pending tool call, or a nudge if there was none.
        OpenAI-compatible servers: the last answer stays as plain text (the call's JSON arguments) and the
        errors come as a user message. Replaying the function call itself fails on Gemini with HTTP 400:
        Gemini signs each function call (`extra_content.google.thought_signature`), checks the signature
        when the call is sent back, and LangChain drops it when it parses the answer."""
        last = messages[-1] if messages else None
        calls = last.tool_calls if isinstance(last, AIMessage) else []
        bad = (last.invalid_tool_calls or []) if isinstance(last, AIMessage) else []
        note = text.startswith("NOTE: ")  # news for the model (prompts.NOTE_PREFIX), not an error
        body = text if note else "ERROR: " + text
        if self.kind == "openai" and (calls or bad):
            answer = "\n".join([f"{c['name']}({json.dumps(c['args'], ensure_ascii=False)})" for c in calls] +
                               [f"{c.get('name')}({c.get('args') or ''})" for c in bad])
            return messages[:-1] + [AIMessage(content="My previous answer:\n" + answer), HumanMessage(content=body)]
        if calls:
            return messages + [ToolMessage(content=body, tool_call_id=c["id"], status="success" if note else "error")
                               for c in calls]
        return messages + [HumanMessage(content=text)]

    # --- calling ---------------------------------------------------------------------------------
    def _bound(self, tool: dict):
        if self.kind == "anthropic":
            # `strict` sits on the tool itself: bind_tools(strict=True) is dropped for Anthropic-format dicts.
            spec = {"name": tool["name"], "description": tool["description"], "input_schema": tool["schema"],
                    "strict": True}
            return self.chat.bind_tools([spec])
        spec = {"type": "function", "function": {"name": tool["name"], "description": tool["description"],
                                                 "parameters": _loose(tool["schema"])}}
        return self.chat.bind_tools([spec], tool_choice=self.tool_choice)

    def call(self, messages: list[BaseMessage], tool: dict) -> Reply:
        try:
            msg = self._bound(tool).invoke(messages)
        except LLMError:
            raise
        except Exception as e:  # noqa: BLE001 - SDK errors differ per provider
            if self.kind == "openai" and self.tool_choice == "required" and getattr(e, "status_code", None) == 400:
                self.tool_choice = "auto"  # some servers reject "required"
                return self.call(messages, tool)
            err = _http_error(e)
            if err:
                raise err from e
            raise
        meta = msg.response_metadata or {}
        stop = meta.get("stop_reason") or meta.get("finish_reason")
        if stop == "refusal":
            raise LLMError("The model declined this request.")
        if stop in ("max_tokens", "length"):
            # Not fatal: the step gets a repair round asking for a shorter answer. The cut-off message is
            # replaced by a plain note, since a half-written tool call cannot be replayed to the provider.
            note = AIMessage(content="(My previous answer was cut off at the output limit.)")
            return Reply(message=note, error=TRUNCATED, usage=usage_of(msg))
        reply = Reply(message=msg, usage=usage_of(msg))
        call = next((c for c in msg.tool_calls if c["name"] == tool["name"]), None)
        bad = next((c for c in getattr(msg, "invalid_tool_calls", []) or [] if c.get("name") == tool["name"]), None)
        if call is not None:
            reply.args = call["args"]
        elif bad is not None:
            reply.error = f"arguments are not valid JSON ({bad.get('error') or 'parse error'})"
        return reply


def make_chat(settings: Settings, **overrides: Any) -> ChatTool:
    """`overrides` go to the LangChain model (tests pass `http_client` and `max_retries`)."""
    if settings.provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        kw: dict[str, Any] = {"model": settings.model, "max_tokens": MAX_TOKENS, "max_retries": 2,
                              "default_request_timeout": TIMEOUT_S}
        if settings.effort:
            kw["output_config"] = {"effort": settings.effort}
        if settings.model in FALLBACK_MODELS:
            kw["betas"] = [FALLBACK_BETA]
            kw["model_kwargs"] = {"fallbacks": "default"}
        return ChatTool(ChatAnthropic(**{**kw, **overrides}), settings.model, "anthropic")
    if settings.provider == "openai":
        if not settings.model:
            raise LLMError("LLM_MODEL is not set. Run `python -m app.chat_models models` to list the models "
                           "your key can use.")
        key = os.getenv("LLM_API_KEY", "").strip()
        if not key:
            raise LLMError("LLM_API_KEY is not set.")
        from langchain_openai import ChatOpenAI

        kw = {"model": settings.model, "api_key": key, "base_url": settings.base_url or GEMINI_BASE_URL,
              "max_retries": 2, "timeout": TIMEOUT_S, "max_tokens": MAX_TOKENS, "use_responses_api": False}
        if settings.effort:
            kw["reasoning_effort"] = settings.effort
        return ChatTool(ChatOpenAI(**{**kw, **overrides}), settings.model, "openai")
    raise LLMError(f"Unknown LLM_PROVIDER '{settings.provider}' (use 'anthropic' or 'openai').")


def make_strong_chat(settings: Settings, **overrides: Any) -> ChatTool:
    """The strong model (model routing). It gets twice the output budget: Gemini Pro thinks before every
    answer, and with 16k tokens its thinking alone could use the whole budget, so the tool call was cut
    off ("ran out of output tokens"). On Gemini it also thinks at medium effort unless LLM_EFFORT says
    otherwise, which bounds the thinking budget."""
    effort = settings.effort or ("medium" if settings.provider == "openai" and not settings.base_url else "")
    return make_chat(replace(settings, model=settings.strong_model, effort=effort),
                     **{"max_tokens": MAX_TOKENS_STRONG, **overrides})


def estimate_cost(model: str, usage: Usage) -> float:
    price = PRICES.get(model)
    if not price:
        return 0.0
    p_in, p_out, p_read, p_write = price
    return (usage.input_tokens * p_in + usage.output_tokens * p_out
            + usage.cache_read_tokens * p_read + usage.cache_write_tokens * p_write) / 1_000_000


def _main(argv: list[str]) -> int:
    """`python -m app.chat_models models`: list the models the configured key can use (no generation)."""
    from dotenv import load_dotenv

    load_dotenv()
    settings = Settings.from_env()
    if argv[:1] != ["models"]:
        print("usage: python -m app.chat_models models")
        return 2
    if settings.provider == "openai":
        import httpx

        r = httpx.get((settings.base_url or GEMINI_BASE_URL).rstrip("/") + "/models", timeout=30,
                      headers={"Authorization": f"Bearer {os.getenv('LLM_API_KEY', '').strip()}"})
        r.raise_for_status()
        print("\n".join(sorted(m["id"] for m in r.json().get("data", []))))
    else:
        import anthropic

        print("\n".join(m.id for m in anthropic.Anthropic().models.list()))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
