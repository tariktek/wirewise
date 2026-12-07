"""LLM steps (spec §5.1, §5.5): one tool call per step, checked by the validators, repaired in a loop.

Two providers share one session interface:
- AnthropicProvider: Claude through the official `anthropic` SDK (the default; prompt caching on the
  catalog system block, strict tools, errors returned as tool_result is_error=true).
- OpenAICompatProvider: any OpenAI-compatible /chat/completions endpoint (Gemini via AI Studio, Groq,
  OpenRouter, a local server). Used for free development keys; no SDK, plain httpx.

Run `python -m app.llm models` to list the models the configured key can use.
"""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass
from typing import Any, Callable, Protocol

import httpx
from pydantic import ValidationError

from app import prompts
from app.catalog import Catalog, get_catalog
from app.models import Bom, Constraints, StepMeta, ValidationIssue, Wiring
from app.pipeline import Settings
from app.validator import validate_bom
from app.wiring_validator import validate_wiring

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
MAX_TOKENS = 16000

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


class LLMError(RuntimeError):
    """The model could not produce a usable answer (refusal, truncation, no tool call, HTTP error)."""


@dataclass
class Reply:
    args: dict | None = None  # the tool input, or None when the model did not call the tool
    error: str = ""           # why the tool input could not be read (bad JSON)
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


class ToolSession(Protocol):
    def ask(self) -> Reply: ...
    def answer(self, feedback: str) -> Reply: ...  # an error tool_result, or a nudge when no call was made


class Provider(Protocol):
    model: str

    def session(self, system: str, user: str, tool: dict, cache_system: bool = False) -> ToolSession: ...


# ---------------------------------------------------------------------------------------------
# Anthropic
# ---------------------------------------------------------------------------------------------

class AnthropicProvider:
    def __init__(self, model: str, effort: str = "", client: Any = None):
        if client is None:
            import anthropic  # resolves ANTHROPIC_API_KEY or an `ant auth login` profile

            client = anthropic.Anthropic()
        self.model, self.effort, self.client = model, effort, client

    def session(self, system: str, user: str, tool: dict, cache_system: bool = False) -> ToolSession:
        return _AnthropicSession(self, system, user, tool, cache_system)

    def create(self, **kwargs: Any) -> Any:
        kwargs.update(model=self.model, max_tokens=MAX_TOKENS)
        if self.effort:
            kwargs["output_config"] = {"effort": self.effort}
        if self.model in FALLBACK_MODELS:
            return self.client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
        return self.client.messages.create(**kwargs)


class _AnthropicSession:
    def __init__(self, provider: AnthropicProvider, system: str, user: str, tool: dict, cache_system: bool):
        self.p = provider
        block: dict[str, Any] = {"type": "text", "text": system}
        if cache_system:
            block["cache_control"] = {"type": "ephemeral"}
        self.system = [block]
        # Forced tool_choice is rejected by Sonnet/Opus 5.5, so every model gets `auto` + a strict schema
        # + an explicit instruction, and a missing call is re-asked.
        self.tools = [{"name": tool["name"], "description": tool["description"],
                       "input_schema": tool["schema"], "strict": True}]
        self.name = tool["name"]
        self.messages: list[dict[str, Any]] = [{"role": "user", "content": user}]
        self.pending: list[str] = []

    def _call(self) -> Reply:
        resp = self.p.create(system=self.system, tools=self.tools, tool_choice={"type": "auto"},
                             messages=self.messages)
        if resp.stop_reason == "refusal":
            raise LLMError("The model declined this request.")
        if resp.stop_reason == "max_tokens":
            raise LLMError("The model ran out of output tokens before finishing the tool call.")
        # Append the content unchanged: thinking blocks must be passed back as they came.
        self.messages.append({"role": "assistant", "content": resp.content})
        uses = [b for b in resp.content if b.type == "tool_use"]
        self.pending = [b.id for b in uses]
        u = resp.usage
        reply = Reply(input_tokens=u.input_tokens or 0, output_tokens=u.output_tokens or 0,
                      cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
                      cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0)
        use = next((b for b in uses if b.name == self.name), None)
        if use is not None:
            reply.args = use.input if isinstance(use.input, dict) else json.loads(json.dumps(use.input))
        return reply

    def ask(self) -> Reply:
        return self._call()

    def answer(self, feedback: str) -> Reply:
        if self.pending:
            content: Any = [{"type": "tool_result", "tool_use_id": i, "content": feedback, "is_error": True}
                            for i in self.pending]
        else:
            content = feedback
        self.messages.append({"role": "user", "content": content})
        return self._call()


# ---------------------------------------------------------------------------------------------
# OpenAI-compatible (Gemini, Groq, OpenRouter, ...)
# ---------------------------------------------------------------------------------------------

def _loose(schema: Any) -> Any:
    """Drop `additionalProperties`: several OpenAI-compatible servers reject it. Pydantic checks shape."""
    if isinstance(schema, dict):
        return {k: _loose(v) for k, v in schema.items() if k != "additionalProperties"}
    if isinstance(schema, list):
        return [_loose(v) for v in schema]
    return schema


class OpenAICompatProvider:
    RETRY_STATUS = {429, 500, 502, 503, 504}

    def __init__(self, model: str, base_url: str, api_key: str, client: httpx.Client | None = None,
                 timeout: float = 180.0, sleep: Callable[[float], None] = time.sleep, effort: str = ""):
        self.effort = effort  # sent as `reasoning_effort` (e.g. low) to cut thinking time; empty = default
        if not model:
            raise LLMError("LLM_MODEL is not set. Run `python -m app.llm models` to list the models your key can use.")
        if not api_key:
            raise LLMError("LLM_API_KEY is not set.")
        self.model = model
        self.base = base_url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {api_key}"}
        self.client = client or httpx.Client(timeout=timeout)
        self.sleep = sleep
        self.tool_choice: str = "required"  # falls back to "auto" if the server rejects it

    def session(self, system: str, user: str, tool: dict, cache_system: bool = False) -> ToolSession:
        return _OpenAISession(self, system, user, tool)

    def _post(self, path: str, payload: dict) -> httpx.Response:
        r = self.client.post(self.base + path, json=payload, headers=self.headers)
        for attempt in range(2):
            if r.status_code not in self.RETRY_STATUS:
                break
            wait = r.headers.get("retry-after")
            self.sleep(min(float(wait) if wait and wait.replace(".", "", 1).isdigit() else 3.0 * (attempt + 1), 30.0))
            r = self.client.post(self.base + path, json=payload, headers=self.headers)
        return r

    def chat(self, payload: dict) -> dict:
        payload = {"model": self.model, **payload, "tool_choice": self.tool_choice}
        if self.effort:
            payload["reasoning_effort"] = self.effort
        r = self._post("/chat/completions", payload)
        if r.status_code == 400 and self.tool_choice == "required":
            self.tool_choice = "auto"
            r = self._post("/chat/completions", {**payload, "tool_choice": "auto"})
        if r.status_code == 429:
            raise LLMError("The LLM provider's rate limit was reached (free tiers allow only a few requests "
                           "per minute). Wait a minute and try again.")
        if r.status_code in (401, 403):
            raise LLMError(f"The LLM provider rejected the API key (HTTP {r.status_code}). Check LLM_API_KEY.")
        if r.status_code == 402:
            raise LLMError("The LLM provider says the account has no credits (HTTP 402). For a free Gemini key, "
                           "create the key in a project without billing at https://aistudio.google.com/apikey.")
        if r.status_code >= 400:
            raise LLMError(f"LLM provider returned HTTP {r.status_code}: {r.text[:400]}")
        return r.json()

    def list_models(self) -> list[str]:
        r = self.client.get(self.base + "/models", headers=self.headers)
        r.raise_for_status()
        return sorted(m["id"] for m in r.json().get("data", []))


class _OpenAISession:
    def __init__(self, provider: OpenAICompatProvider, system: str, user: str, tool: dict):
        self.p = provider
        self.name = tool["name"]
        self.tools = [{"type": "function", "function": {
            "name": tool["name"], "description": tool["description"], "parameters": _loose(tool["schema"])}}]
        self.messages: list[dict[str, Any]] = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        self.pending: list[str] = []

    def _call(self) -> Reply:
        data = self.p.chat({"messages": self.messages, "tools": self.tools})
        try:
            choice = data["choices"][0]
            msg = choice["message"]
        except (KeyError, IndexError, TypeError) as e:
            raise LLMError(f"Unexpected response from the LLM provider: {str(data)[:300]}") from e
        if choice.get("finish_reason") == "length":
            raise LLMError("The model ran out of output tokens before finishing the tool call.")
        # Keep the assistant message as returned: providers hide state in it (e.g. Gemini thought signatures).
        self.messages.append(msg)
        calls = msg.get("tool_calls") or []
        self.pending = [c.get("id", "") for c in calls]
        usage = data.get("usage") or {}
        cached = ((usage.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0
        reply = Reply(input_tokens=max(0, (usage.get("prompt_tokens") or 0) - cached),
                      output_tokens=usage.get("completion_tokens") or 0, cache_read_tokens=cached)
        call = next((c for c in calls if (c.get("function") or {}).get("name") == self.name), None)
        if call is not None:
            raw = call["function"].get("arguments") or "{}"
            try:
                reply.args = json.loads(raw) if isinstance(raw, str) else raw
            except json.JSONDecodeError as e:
                reply.error = f"arguments are not valid JSON ({e})"
        return reply

    def ask(self) -> Reply:
        return self._call()

    def answer(self, feedback: str) -> Reply:
        if self.pending:
            self.messages += [{"role": "tool", "tool_call_id": i, "content": "ERROR: " + feedback} for i in self.pending]
        else:
            self.messages.append({"role": "user", "content": feedback})
        return self._call()


def make_provider(settings: Settings) -> Provider:
    if settings.provider == "anthropic":
        return AnthropicProvider(settings.model, settings.effort)
    if settings.provider == "openai":
        return OpenAICompatProvider(settings.model, settings.base_url or GEMINI_BASE_URL,
                                    os.getenv("LLM_API_KEY", "").strip(), effort=settings.effort)
    raise LLMError(f"Unknown LLM_PROVIDER '{settings.provider}' (use 'anthropic' or 'openai').")


# ---------------------------------------------------------------------------------------------
# Parsing tool input into the Pydantic models
# ---------------------------------------------------------------------------------------------

def parse_bom(args: dict) -> Bom:
    data = dict(args)
    data["clarifying_questions"] = list(data.get("clarifying_questions") or [])[:3]
    return Bom.model_validate(data)


_BUS_FIELDS = {"sda", "scl", "mosi", "miso", "sck"}


def parse_wiring(args: dict) -> Wiring:
    data = dict(args)
    pin_map = data.get("firmware_pin_map") or {}
    if isinstance(pin_map, list):  # the tool sends [{name, pin}] (strict schemas cannot hold free-form maps)
        pin_map = {str(e.get("name", "")).strip(): str(e.get("pin", "")).strip()
                   for e in pin_map if isinstance(e, dict) and e.get("name")}
    data["firmware_pin_map"] = pin_map
    buses = []
    for b in data.get("buses") or []:
        b = dict(b)
        for p in b.pop("pins", None) or []:
            role = str(p.get("role", "")).lower()
            if role in _BUS_FIELDS:
                b[role] = p.get("pin")
        b["pullups"] = b.get("pullups") or None
        buses.append(b)
    data["buses"] = buses
    for c in data.get("connections") or []:
        if isinstance(c, dict) and c.get("wire_color") == "":
            c["wire_color"] = None
    return Wiring.model_validate(data)


def _schema_error(e: ValidationError) -> str:
    parts = [f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:8]]
    return "; ".join(parts)


# ---------------------------------------------------------------------------------------------
# Generator
# ---------------------------------------------------------------------------------------------

class LLMGenerator:
    """Step 1 and Step 2 with validator-driven repair loops (spec §5.5)."""

    def __init__(self, settings: Settings | None = None, catalog: Catalog | None = None,
                 provider: Provider | None = None):
        self.settings = settings or Settings.from_env()
        self.catalog = catalog or get_catalog()
        self.provider = provider or make_provider(self.settings)

    def bom(self, description: str, constraints: Constraints) -> tuple[Bom, StepMeta]:
        session = self.provider.session(prompts.bom_system(self.catalog.prompt_summary()),
                                        prompts.bom_user(description, constraints),
                                        prompts.SUBMIT_BOM, cache_system=True)
        return self._run(session, "submit_bom", parse_bom,
                         lambda b: validate_bom(b, self.catalog, constraints).errors)

    def wiring(self, bom: Bom, constraints: Constraints) -> tuple[Wiring, StepMeta]:
        board = next((c for c in bom.components
                      if (comp := self.catalog.get(c.id)) and comp.category == "board"), None)
        if board is None:  # only clarifying questions so far: nothing to wire
            return Wiring(), StepMeta(model=self.provider.model)
        bom_json = json.dumps(bom.model_dump(mode="json", exclude={"components": {"__all__": {"name", "category"}}}),
                              ensure_ascii=False)
        context = self.catalog.wiring_context(board.id, [c.id for c in bom.components])
        session = self.provider.session(prompts.wiring_system(), prompts.wiring_user(bom_json, context, constraints),
                                        prompts.SUBMIT_WIRING, cache_system=True)
        return self._run(session, "submit_wiring", parse_wiring,
                         lambda w: validate_wiring(bom, w, self.catalog, constraints).errors)

    def _run(self, session: ToolSession, tool: str, parse: Callable[[dict], Any],
             errors_of: Callable[[Any], list[ValidationIssue]]) -> tuple[Any, StepMeta]:
        t0 = time.perf_counter()
        meta = StepMeta(model=self.provider.model)
        best = None
        max_rounds = self.settings.max_repair_rounds
        reply = session.ask()
        for round_no in range(max_rounds + 1):
            meta.input_tokens += reply.input_tokens
            meta.output_tokens += reply.output_tokens
            meta.cache_read_tokens += reply.cache_read_tokens
            meta.cache_write_tokens += reply.cache_write_tokens
            codes: list[str] = []
            if reply.args is None:
                codes = ["SCHEMA" if reply.error else "NO_TOOL_CALL"]
                feedback = (prompts.schema_error_message(reply.error, tool) if reply.error
                            else prompts.missing_tool_message(tool))
            else:
                try:
                    best = parse(reply.args)
                except ValidationError as e:
                    codes = ["SCHEMA"]
                    feedback = prompts.schema_error_message(_schema_error(e), tool)
                except (TypeError, AttributeError, ValueError) as e:  # wrong shapes, e.g. a string for an object
                    codes = ["SCHEMA"]
                    feedback = prompts.schema_error_message(str(e), tool)
                else:
                    errors = errors_of(best)
                    codes = [i.code for i in errors]
                    if not errors:
                        break
                    feedback = prompts.repair_message(errors, tool)
            if round_no == 0:
                meta.initial_error_codes = codes
            if round_no == max_rounds:
                break
            meta.repair_rounds += 1
            reply = session.answer(feedback)
        meta.latency_ms = int((time.perf_counter() - t0) * 1000)
        if best is None:
            raise LLMError(f"The model did not return a usable {tool} call.")
        return best, meta


ClaudeGenerator = LLMGenerator  # name used in the spec


def estimate_cost(step: StepMeta) -> float:
    price = PRICES.get(step.model)
    if not price:
        return 0.0
    p_in, p_out, p_read, p_write = price
    return (step.input_tokens * p_in + step.output_tokens * p_out
            + step.cache_read_tokens * p_read + step.cache_write_tokens * p_write) / 1_000_000


def _main(argv: list[str]) -> int:
    from dotenv import load_dotenv

    load_dotenv()
    settings = Settings.from_env()
    if argv[:1] != ["models"]:
        print("usage: python -m app.llm models")
        return 2
    if settings.provider == "openai":
        provider = OpenAICompatProvider(settings.model or "-", settings.base_url or GEMINI_BASE_URL,
                                        os.getenv("LLM_API_KEY", "").strip())
        print("\n".join(provider.list_models()))
    else:
        import anthropic

        print("\n".join(m.id for m in anthropic.Anthropic().models.list()))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
