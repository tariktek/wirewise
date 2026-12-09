"""Real LangChain chat models over a fake HTTP transport: request shapes and error handling, no network."""

import json

import httpx
import httpx2  # the anthropic SDK ships its own httpx fork
import pytest

from app import pipeline, prompts
from app.chat_models import LLMError, Usage, estimate_cost, make_chat
from app.models import Constraints, StepMeta
from tests.test_graph import BAD_BOM, CAT, GOOD_BOM

ANTHROPIC = pipeline.Settings(mock=False, model="claude-sonnet-5-5", max_repair_rounds=2, has_api_key=True)
GEMINI = pipeline.Settings(mock=False, model="gemini-test", max_repair_rounds=2, has_api_key=True,
                           provider="openai", base_url="https://example.test/v1beta/openai/")


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def run(chat, text="Weather station"):
    gen = pipeline.Generator(bom_llm=chat, max_repair_rounds=2)
    return pipeline.recommend(text, Constraints(), generator=gen, catalog=CAT)


# --- Claude (ChatAnthropic) ---------------------------------------------------------------------

def claude_reply(args, tool_id="tu1", stop="tool_use"):
    return {"id": "msg_" + tool_id, "type": "message", "role": "assistant", "model": "claude-sonnet-5-5",
            "content": [{"type": "tool_use", "id": tool_id, "name": "submit_bom", "input": args}],
            "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 50, "output_tokens": 10, "cache_read_input_tokens": 4000,
                      "cache_creation_input_tokens": 0}}


def anthropic_chat(handler, settings=ANTHROPIC):
    def h2(request):  # adapt the httpx2 request/response to the plain handlers above
        r = handler(request)
        return httpx2.Response(r.status_code, content=r.content, headers=dict(r.headers))
    return make_chat(settings, api_key="test-key", max_retries=0,
                     http_client=httpx2.Client(transport=httpx2.MockTransport(h2)))


def test_anthropic_request_shape_and_tool_result_repair():
    bodies, answers = [], [claude_reply(BAD_BOM), claude_reply(GOOD_BOM, "tu2")]

    def handler(request):
        bodies.append(json.loads(request.content))
        assert request.url.path.endswith("/v1/messages")
        return httpx.Response(200, json=answers.pop(0))

    resp = run(anthropic_chat(handler))
    first, second = bodies
    assert first["model"] == "claude-sonnet-5-5" and "tool_choice" not in first  # never forced (400 on 5.5)
    assert first["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert first["tools"][0]["name"] == "submit_bom" and first["tools"][0]["strict"] is True
    assert first["fallbacks"] == "default"
    result = second["messages"][2]["content"][0]
    assert result["type"] == "tool_result" and result["tool_use_id"] == "tu1" and result["is_error"] is True
    assert "UNKNOWN_COMPONENT" in json.dumps(result["content"])
    meta = resp.meta.steps["bom"]
    assert (meta.repair_rounds, meta.input_tokens, meta.cache_read_tokens) == (1, 100, 8000)


def test_anthropic_haiku_has_no_fallback_and_sends_effort():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=claude_reply(GOOD_BOM))

    settings = pipeline.Settings(mock=False, model="claude-haiku-5-5", max_repair_rounds=2, has_api_key=True,
                                 effort="low")
    run(anthropic_chat(handler, settings))
    assert "fallbacks" not in bodies[0] and bodies[0]["output_config"] == {"effort": "low"}


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_anthropic_refusal_or_truncation_every_time_raises(stop):
    with pytest.raises(LLMError):
        run(anthropic_chat(lambda r: httpx.Response(200, json=claude_reply(GOOD_BOM, stop=stop))))


def test_truncated_answer_gets_a_repair_round():
    # Seen with Haiku 5.5: one answer hit the 16k output limit and the whole plan failed.
    bodies, answers = [], [claude_reply(GOOD_BOM, stop="max_tokens"), claude_reply(GOOD_BOM, "tu2")]

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=answers.pop(0))

    resp = run(anthropic_chat(handler))
    step = resp.meta.steps["bom"]
    assert step.repair_rounds == 1 and step.initial_error_codes == ["TRUNCATED"]
    replayed = bodies[1]["messages"][1]  # the cut-off tool call is not sent back
    assert replayed["role"] == "assistant" and "tool_use" not in json.dumps(replayed)
    assert "cut off" in json.dumps(bodies[1]["messages"][2])


# --- OpenAI-compatible (ChatOpenAI, Gemini by default) -------------------------------------------

def openai_reply(args, call_id="call_1"):
    return {"id": "c1", "object": "chat.completion", "created": 0, "model": "gemini-test",
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": call_id, "type": "function",
                                "function": {"name": "submit_bom", "arguments": json.dumps(args)}}]}}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 30, "total_tokens": 1030,
                      "prompt_tokens_details": {"cached_tokens": 600}}}


def openai_chat(handler, monkeypatch, settings=GEMINI):
    monkeypatch.setenv("LLM_API_KEY", "key")
    return make_chat(settings, http_client=client(handler), max_retries=0)


def test_openai_compat_falls_back_to_auto_and_repairs(monkeypatch):
    seen, answers = [], [openai_reply(BAD_BOM), openai_reply(GOOD_BOM, "call_2")]

    def handler(request):
        body = json.loads(request.content)
        seen.append(body)
        assert request.headers["authorization"] == "Bearer key"
        assert str(request.url) == "https://example.test/v1beta/openai/chat/completions"
        if body["tool_choice"] == "required":
            return httpx.Response(400, json={"error": {"message": "tool_choice required not supported"}})
        return httpx.Response(200, json=answers.pop(0))

    resp = run(openai_chat(handler, monkeypatch))
    assert resp.bom.components[1].id == "bme280" and resp.meta.steps["bom"].repair_rounds == 1
    assert [b["tool_choice"] for b in seen] == ["required", "auto", "auto"]
    last = seen[-1]["messages"]
    # The repair turn sends the earlier call back as text: Gemini answers HTTP 400 to a replayed function call
    # without its thought signature, which LangChain does not keep.
    assert [m["role"] for m in last] == ["system", "user", "assistant", "user"]
    assert "tool_calls" not in last[2] and "esp8266_nodemcu" in last[2]["content"]
    assert "UNKNOWN_COMPONENT" in last[3]["content"]
    assert "additionalProperties" not in json.dumps(seen[0]["tools"])
    meta = resp.meta.steps["bom"]
    assert (meta.input_tokens, meta.cache_read_tokens, meta.output_tokens) == (800, 1200, 60)


def test_openai_compat_sends_reasoning_effort_only_when_set(monkeypatch):
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=openai_reply(GOOD_BOM))

    low = pipeline.Settings(**{**GEMINI.__dict__, "effort": "low"})
    run(openai_chat(handler, monkeypatch, low))
    run(openai_chat(handler, monkeypatch))
    assert bodies[0]["reasoning_effort"] == "low" and "reasoning_effort" not in bodies[-1]


def test_strong_chat_has_a_bigger_budget_and_bounded_thinking_on_gemini(monkeypatch):
    from app.chat_models import MAX_TOKENS, MAX_TOKENS_STRONG, make_strong_chat

    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=openai_reply(GOOD_BOM))

    monkeypatch.setenv("LLM_API_KEY", "key")
    gemini = pipeline.Settings(**{**GEMINI.__dict__, "base_url": "", "strong_model": "gemini-pro-test"})
    strong = make_strong_chat(gemini, http_client=client(handler), max_retries=0)
    assert strong.model == "gemini-pro-test" and MAX_TOKENS_STRONG > MAX_TOKENS
    run(strong)
    assert bodies[0]["model"] == "gemini-pro-test" and bodies[0]["reasoning_effort"] == "medium"
    assert bodies[0]["max_completion_tokens"] == MAX_TOKENS_STRONG
    # Another OpenAI-compatible server: no reasoning_effort it may not know; LLM_EFFORT always wins.
    other = pipeline.Settings(**{**GEMINI.__dict__, "strong_model": "big"})
    run(make_strong_chat(other, http_client=client(handler), max_retries=0))
    assert "reasoning_effort" not in bodies[-1]
    high = pipeline.Settings(**{**gemini.__dict__, "effort": "high"})
    run(make_strong_chat(high, http_client=client(handler), max_retries=0))
    assert bodies[-1]["reasoning_effort"] == "high"


@pytest.mark.parametrize("status, text", [(429, "rate limit"), (401, "API key"), (402, "no credits"),
                                          (500, "HTTP 500")])
def test_openai_compat_explains_http_errors(status, text, monkeypatch):
    chat = openai_chat(lambda r: httpx.Response(status, json={"error": {"message": "x"}}), monkeypatch)
    with pytest.raises(LLMError, match=text):
        chat.call(chat.start("s", "u"), prompts.SUBMIT_BOM)


def test_openai_compat_needs_model_and_key(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(LLMError, match="LLM_API_KEY"):
        make_chat(GEMINI)
    with pytest.raises(LLMError, match="LLM_MODEL"):
        make_chat(pipeline.Settings(**{**GEMINI.__dict__, "model": ""}))


# --- Cost and settings --------------------------------------------------------------------------

def test_estimate_cost():
    assert estimate_cost("claude-sonnet-5-5", Usage(input_tokens=1_000_000)) == pytest.approx(2.0)
    assert estimate_cost("claude-sonnet-5-5", Usage(output_tokens=1_000_000,
                                                    cache_read_tokens=1_000_000)) == pytest.approx(10.1)
    assert estimate_cost("gemini-free", Usage(input_tokens=10**6)) == 0.0


def test_settings_for_openai_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "gemini-test   # free tier")
    monkeypatch.setenv("MOCK_LLM", "0")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert pipeline.Settings.from_env().effective_mock  # no key -> mock
    monkeypatch.setenv("LLM_API_KEY", "k")
    s = pipeline.Settings.from_env()
    assert (s.provider, s.model, s.effective_mock) == ("openai", "gemini-test", False)
    g = pipeline.get_generator("llm", settings=s, catalog=CAT)
    assert g.bom_llm.kind == "openai" and g.wiring_llm is g.bom_llm
    assert pipeline.get_generator("hybrid", settings=s, catalog=CAT).wiring_llm is None


def test_strong_model_settings(monkeypatch):
    for k in ("LLM_BASE_URL", "LLM_MODEL_STRONG", "ANTHROPIC_MODEL_STRONG", "ANTHROPIC_MODEL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "gemini-2.5-flash")
    monkeypatch.setenv("LLM_API_KEY", "k")
    s = pipeline.Settings.from_env()
    assert s.strong_model == "gemini-pro-latest"  # Gemini: the current Pro unless told otherwise
    g = pipeline.get_generator("llm", settings=s, catalog=CAT)
    assert g.strong_llm.model == "gemini-pro-latest" and g.bom_llm.model == "gemini-2.5-flash"
    monkeypatch.setenv("LLM_MODEL_STRONG", "off")
    assert pipeline.Settings.from_env().strong_model == ""
    monkeypatch.setenv("LLM_MODEL_STRONG", "gemini-2.5-flash")  # the same model is no routing
    assert pipeline.Settings.from_env().strong_model == ""
    monkeypatch.delenv("LLM_MODEL_STRONG")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.test/v1")  # another server: off unless set
    assert pipeline.Settings.from_env().strong_model == ""
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    assert pipeline.Settings.from_env().strong_model == ""  # Claude: off unless set
    monkeypatch.setenv("ANTHROPIC_MODEL_STRONG", "claude-opus-5-5")
    assert pipeline.Settings.from_env().strong_model == "claude-opus-5-5"


def test_cost_prices_strong_model_tokens_at_their_own_rate():
    meta = StepMeta(model="claude-sonnet-5-5", input_tokens=2_000_000, strong_model="claude-opus-5-5",
                    strong_input_tokens=1_000_000)
    assert pipeline._cost({"wiring": meta}) == pytest.approx(2.0 + 4.0)


def test_settings_anthropic_default(monkeypatch):
    for k in ("LLM_PROVIDER", "ANTHROPIC_MODEL", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    s = pipeline.Settings.from_env()
    assert (s.provider, s.model, s.has_api_key) == ("anthropic", "claude-sonnet-5-5", False)


def test_usage_counts_hidden_thinking_tokens_as_output():
    """Gemini leaves thinking out of completion_tokens but counts it in total_tokens (and bills it)."""
    from langchain_core.messages import AIMessage

    from app.chat_models import usage_of
    msg = AIMessage(content="", usage_metadata={"input_tokens": 100, "output_tokens": 10, "total_tokens": 410})
    assert usage_of(msg).output_tokens == 310


def test_usage_keeps_output_when_total_adds_nothing():
    from langchain_core.messages import AIMessage

    from app.chat_models import usage_of
    msg = AIMessage(content="", usage_metadata={"input_tokens": 100, "output_tokens": 10, "total_tokens": 110,
                                                "input_token_details": {"cache_read": 40}})
    u = usage_of(msg)
    assert (u.input_tokens, u.output_tokens, u.cache_read_tokens) == (60, 10, 40)
