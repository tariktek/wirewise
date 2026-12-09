"""The planning workflow as a LangGraph state graph.

    START ─► spec_designer ─► spec_checks ─┬─► [spec_approval] ─► research_search ─► ...
                   ▲                       │     (pause)
                   └──── errors, rounds left┘

    ... ─► research_designer ─► research_checks ─┬─► bom_designer ─► bom_checks ─► bom_reviewer ─┬─► ...
                     ▲                          │          ▲  ▲                 │               │
                     └──── errors, rounds left ─┘          │  └─ errors ────────┘               │
                                                           └──────── "revise", rounds left ─────┘

    ... ─► [bom_approval] ─► wiring_designer ─► wiring_checks ─► wiring_reviewer ─► END
             (pause)              ▲  ▲                 │               │
                                  │  └─ errors ────────┘               │
                                  └──────── "revise", rounds left ─────┘

- A *designer* node asks the model for one tool call (or, offline, runs the keyword BOM / pin allocator).
- A *checks* node parses the answer and runs the pure-Python validators. Errors go back to the
  designer as a tool error in the same conversation, up to `max_repair_rounds` times.
- `research_search` runs the web searches for the spec (Tavily); without a search key or results the
  researcher is skipped and the BOM is planned from the spec alone.
- `state["depth"]`: "fast" skips the researcher and both reviewers (skip reason "fast_mode"): spec, BOM
  and wiring with their checks only. "detailed" (the default) runs every node.
- A *reviewer* node (LLM) reads the passed answer like a senior engineer and may send it back once more
  (`max_review_rounds`). The validators stay hard gates: a reviewer runs only when its checks passed.
- `spec_approval` runs only when "spec" is in `state["approve"]`: it pauses the graph with
  `interrupt()` and goes on with the spec the user sends back (needs a checkpointer and a thread_id).
- Everything in the state is plain data (dicts, LangChain messages), so a checkpointer can store it.

`bom_approval` works the same way for "bom" (approval 2): the user edits the parts before the wiring.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import ValidationError

from app import prompts
from app.catalog import Catalog
from app.chat_models import TRUNCATED, ChatTool, LLMError, Reply
from app.mock_llm import mock_bom_for_spec, mock_research, mock_spec
from app.models import (
    Bom, Constraints, PartLookup, PartRequest, ProductSpec, Research, Review, StepMeta, ValidationIssue, Wiring, spec_constraints,
)
from app.research import Searcher, SearchError, check_research, drop_unknown_sources, gather
from app.sourcing import MAX_PART_REQUESTS, find_part
from app.pin_allocator import allocate_wiring
from app.validator import unrequested_parts, validate_bom
from app.wiring_validator import validate_wiring


class PlanState(TypedDict, total=False):
    description: str
    constraints: dict
    approve: list[str]            # steps that pause for the user ("spec", "bom")
    depth: str                    # "fast" or "detailed" (models.Depth)
    # one block per step; `<step>` is "spec", "bom" or "wiring"
    spec: dict | None
    spec_reply: dict
    spec_messages: list[BaseMessage]
    spec_feedback: str
    spec_round: int
    spec_meta: dict
    spec_edited: bool             # the user changed the spec in the approval step
    research_hits: list[dict]     # web search results: {title, url, content}
    research_skipped: str         # why the researcher did not run ("" = it ran)
    research: dict | None
    research_reply: dict
    research_messages: list[BaseMessage]
    research_feedback: str
    research_round: int
    research_meta: dict
    bom_ok: bool                  # the last BOM passed the validators (reviewer gate)
    bom_review: dict              # Review
    bom_review_round: int
    bom_review_meta: dict
    bom_edited: bool              # the user changed the BOM in approval 2
    wiring_ok: bool
    wiring_review: dict
    wiring_review_round: int
    wiring_review_meta: dict
    bom: dict | None              # best parsed answer so far (model_dump)
    bom_reply: dict               # last raw answer: {"args": dict | None, "error": str}
    bom_messages: list[BaseMessage]
    bom_feedback: str             # what the designer must fix next; "" = done
    bom_round: int
    bom_meta: dict                # StepMeta
    wiring: dict | None
    wiring_reply: dict
    wiring_messages: list[BaseMessage]
    wiring_feedback: str
    wiring_round: int
    wiring_meta: dict
    bom_strong: str               # why the strong model answers this step ("" = the usual model)
    wiring_strong: str
    bom_escalated: bool           # the step already had its one strong-model round after failing
    wiring_escalated: bool
    parts_done: bool              # the part finder ran for this plan (before it, parts must be requested)
    parts_passes: int             # times it ran (MAX_PART_PASSES; a later pass looks up only new requests)
    parts_lookups: list[dict]     # PartLookup per requested part
    parts_meta: dict              # StepMeta of the part finder
    last_codes: list[str]         # error codes found by the latest checks node (for progress events)


@dataclass
class Deps:
    """What the nodes need. A designer with `llm=None` works offline (keyword BOM / pin allocator)."""
    catalog: Catalog
    spec_llm: ChatTool | None = None
    research_llm: ChatTool | None = None
    searcher: Searcher | None = None
    bom_llm: ChatTool | None = None
    wiring_llm: ChatTool | None = None
    review_llm: ChatTool | None = None
    strong_llm: ChatTool | None = None   # complex wiring, and one last try when a step still fails
    max_repair_rounds: int = 2
    max_review_rounds: int = 2


# ---------------------------------------------------------------------------------------------
# Parsing tool input into the Pydantic models
# ---------------------------------------------------------------------------------------------

def parse_spec(args: dict) -> ProductSpec:
    data = dict(args)
    data["clarifying_questions"] = list(data.get("clarifying_questions") or [])[:3]
    data.pop("answers", None)  # only the user writes answers
    return ProductSpec.model_validate(data)


def parse_research(args: dict) -> Research:
    data = {k: list(args.get(k) or []) for k in ("must_have", "nice_to_have")}
    return Research.model_validate(data)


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
    return "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:8])


# ---------------------------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------------------------

def _spec(state: PlanState) -> ProductSpec | None:
    return ProductSpec.model_validate(state["spec"]) if state.get("spec") else None


def _form(state: PlanState) -> Constraints:
    """The constraints exactly as chosen in the form (what the prompts show)."""
    return Constraints(**(state.get("constraints") or {}))


def _constraints(state: PlanState) -> Constraints:
    """Form constraints with gaps filled from the spec (battery, single wireless link)."""
    return spec_constraints(_form(state), _spec(state))


def _research(state: PlanState) -> Research | None:
    return Research.model_validate(state["research"]) if state.get("research") else None


def _bom(state: PlanState) -> Bom:
    return Bom.model_validate(state["bom"])


def _board_id(bom: Bom, catalog: Catalog) -> str | None:
    return next((c.id for c in bom.components if (comp := catalog.get(c.id)) and comp.category == "board"), None)


@dataclass
class Step:
    name: str                                                   # "spec", "research", "bom" or "wiring"
    tool: dict
    llm: Callable[[Deps], ChatTool | None]
    offline_model: str
    offline: Callable[[PlanState, Deps], Any]                   # -> the step's model
    conversation: Callable[[PlanState, Deps], tuple[str, str]]  # -> (system, user)
    parse: Callable[[dict], Any]
    errors: Callable[[PlanState, Deps, Any], list[ValidationIssue]]
    skip: Callable[[PlanState, Deps], bool] = lambda s, d: False
    skipped: Callable[[PlanState], Any] = lambda s: None            # the result when `skip` is true
    hard: Callable[[PlanState, Deps], str] = lambda s, d: ""         # "complex" = start with the strong model
    escalate: bool = False                                          # one strong-model round when repairs run out
    tidy: Callable[[PlanState, Any], None] = lambda s, x: None       # code clean-up of a parsed answer, before checks


log = logging.getLogger("wirewise")

# A wiring job counts as complex from this many parts (board excluded, quantities counted) or required
# pins to wire. Measured on the eval cases with the keyword BOM: the easy ones (greenhouse, aquarium,
# alarm, gamepad) need 4-17 required pins; robot car, LoRa field sensor and a sim-racing wheel need 24+.
HARD_PARTS = 7
HARD_PINS = 24


def wiring_complexity(bom: Bom, catalog: Catalog) -> tuple[int, int]:
    """(parts, required pins) of a BOM, board excluded."""
    parts = pins = 0
    for c in bom.components:
        comp = catalog.get(c.id)
        if c.instance_id == "board" or comp is None:
            continue
        parts += c.quantity
        pins += c.quantity * sum(1 for p in comp.pins if p.required)
    return parts, pins


def wiring_is_hard(bom: Bom, catalog: Catalog) -> bool:
    parts, pins = wiring_complexity(bom, catalog)
    return parts >= HARD_PARTS or pins >= HARD_PINS


def _wiring_conversation(state: PlanState, deps: Deps) -> tuple[str, str]:
    bom = _bom(state)
    bom_json = _compact_bom(bom)
    context = deps.catalog.wiring_context(_board_id(bom, deps.catalog), [c.id for c in bom.components])
    return prompts.wiring_system(), prompts.wiring_user(bom_json, context, _form(state), state.get("description", ""))


SPEC_STEP = Step(
    name="spec", tool=prompts.SUBMIT_SPEC, llm=lambda d: d.spec_llm, offline_model="mock",
    offline=lambda s, d: mock_spec(s["description"], _form(s), d.catalog),
    conversation=lambda s, d: (prompts.spec_system(), prompts.spec_user(s["description"], _form(s))),
    parse=parse_spec,
    errors=lambda s, d, spec: [],  # nothing to check beyond the schema yet (reviewers come in Phase 12)
)

RESEARCH_STEP = Step(
    name="research", tool=prompts.SUBMIT_RESEARCH, llm=lambda d: d.research_llm, offline_model="mock",
    offline=lambda s, d: mock_research(_spec(s)),
    conversation=lambda s, d: (prompts.research_system(),
                               prompts.research_user(_spec(s) or ProductSpec(), s.get("research_hits") or [],
                                                     s.get("description", ""))),
    parse=parse_research,
    errors=lambda s, d, r: [i for i in check_research(r, s.get("research_hits") or []) if i.level == "error"],
    skip=lambda s, d: bool(s.get("research_skipped")),
    skipped=lambda s: Research(skipped=s.get("research_skipped", "")),
    tidy=lambda s, r: drop_unknown_sources(r, s.get("research_hits") or []),
)

BOM_STEP = Step(
    name="bom", tool=prompts.SUBMIT_BOM, llm=lambda d: d.bom_llm, offline_model="mock",
    offline=lambda s, d: mock_bom_for_spec(s["description"], _spec(s), _form(s), d.catalog),
    conversation=lambda s, d: (prompts.bom_system(d.catalog.prompt_summary()),
                               prompts.bom_user(s["description"], _form(s), _spec(s), _research(s))),
    parse=parse_bom,
    # Before the part finder has run (and when it can), an electrical part may not be parked in
    # missing_from_catalog: it has to be requested so the finder looks it up.
    errors=lambda s, d, bom: validate_bom(bom, d.catalog, _constraints(s)).errors
    + (unrequested_parts(bom) if d.searcher is not None and not s.get("parts_done") else []),
    escalate=True,
)

WIRING_STEP = Step(
    name="wiring", tool=prompts.SUBMIT_WIRING, llm=lambda d: d.wiring_llm, offline_model="pin_allocator",
    offline=lambda s, d: allocate_wiring(_bom(s), d.catalog, _constraints(s)),
    conversation=_wiring_conversation,
    parse=parse_wiring,
    errors=lambda s, d, w: validate_wiring(_bom(s), w, d.catalog, _constraints(s)).errors,
    # Only clarifying questions so far: nothing to wire, no model call.
    skip=lambda s, d: _board_id(_bom(s), d.catalog) is None,
    skipped=lambda s: Wiring(),
    hard=lambda s, d: "complex" if wiring_is_hard(_bom(s), d.catalog) else "",
    escalate=True,
)


def _ask(deps: Deps, chat: ChatTool, messages: list, tool: dict, meta: StepMeta, why: str,
         where: str) -> tuple[Reply, str]:
    """One model request. `why` non-empty: the strong model answers (when there is one and the key can
    use it); otherwise, or when it fails, `chat`. Counts tokens into `meta`. Returns (reply, why), with
    why cleared when the strong model could not be used."""
    strong = deps.strong_llm
    if why and strong is not None and strong.unavailable:
        meta.strong_error, why = strong.unavailable, ""
    use = strong if why and strong is not None else chat
    try:
        reply = use.call(messages, tool)
    except LLMError as e:
        if use is chat:
            raise
        # The key may not reach the strong model (unknown model, no access, quota): the usual model
        # answers, and the step does not try the strong model again. A missing model or a refused
        # key will not change, so the server stops trying it for every later plan too.
        meta.strong_error, why, use = str(e)[:300], "", chat
        status = re.search(r"HTTP (\d{3})", str(e))
        if status and status.group(1) in ("401", "403", "404"):
            strong.unavailable = meta.strong_error
        log.warning("strong model %s failed in %s, using %s: %s", strong.model, where, chat.model, meta.strong_error)
        reply = chat.call(messages, tool)
    u = reply.usage
    meta.calls += 1
    meta.input_tokens += u.input_tokens
    meta.output_tokens += u.output_tokens
    meta.cache_read_tokens += u.cache_read_tokens
    meta.cache_write_tokens += u.cache_write_tokens
    meta.last_model = use.model
    if use is not chat:
        meta.strong_model, meta.strong_reason = use.model, why
        meta.strong_calls += 1
        meta.strong_input_tokens += u.input_tokens
        meta.strong_output_tokens += u.output_tokens
        meta.strong_cache_read_tokens += u.cache_read_tokens
        meta.strong_cache_write_tokens += u.cache_write_tokens
    return reply, why


def designer(step: Step, deps: Deps) -> Callable[[PlanState], dict]:
    n = step.name

    def node(state: PlanState) -> dict:
        t0 = time.perf_counter()
        chat = step.llm(deps)
        meta = StepMeta.model_validate(state.get(f"{n}_meta") or {"model": chat.model if chat else step.offline_model})
        if chat is None or step.skip(state, deps):
            result = step.skipped(state) if step.skip(state, deps) else step.offline(state, deps)
            meta.latency_ms += int((time.perf_counter() - t0) * 1000)
            return {n: result.model_dump(mode="json", by_alias=True), f"{n}_reply": {}, f"{n}_meta": meta.model_dump()}
        messages = list(state.get(f"{n}_messages") or [])
        why = state.get(f"{n}_strong", "")
        if not messages:
            messages = chat.start(*step.conversation(state, deps), cache_system=True)
            why = step.hard(state, deps) if deps.strong_llm else ""
        else:
            messages = chat.feedback(messages, state.get(f"{n}_feedback", ""))
        reply, why = _ask(deps, chat, messages, step.tool, meta, why, n)
        meta.latency_ms += int((time.perf_counter() - t0) * 1000)
        out = {f"{n}_messages": messages + [reply.message], f"{n}_reply": {"args": reply.args, "error": reply.error},
               f"{n}_meta": meta.model_dump()}
        if step.escalate:
            out[f"{n}_strong"] = why
        return out

    node.__name__ = f"{n}_designer"
    return node


def checks(step: Step, deps: Deps) -> Callable[[PlanState], dict]:
    n, tool = step.name, step.tool["name"]

    def node(state: PlanState) -> dict:
        reply = state.get(f"{n}_reply") or {}
        meta = StepMeta.model_validate(state.get(f"{n}_meta") or {})
        rnd = state.get(f"{n}_round", 0)
        if not reply:  # offline designer or skipped step: nothing to repair
            return {f"{n}_feedback": "", f"{n}_ok": True}
        best = state.get(n)
        args, error = reply.get("args"), reply.get("error", "")
        feedback, codes = "", []
        if args is None:
            codes = ["TRUNCATED" if error == TRUNCATED else "SCHEMA" if error else "NO_TOOL_CALL"]
            feedback = prompts.schema_error_message(error, tool) if error else prompts.missing_tool_message(tool)
        else:
            try:
                parsed = step.parse(args)
            except ValidationError as e:
                codes, feedback = ["SCHEMA"], prompts.schema_error_message(_schema_error(e), tool)
            except (TypeError, AttributeError, ValueError) as e:  # wrong shapes, e.g. a string for an object
                codes, feedback = ["SCHEMA"], prompts.schema_error_message(str(e), tool)
            else:
                step.tidy(state, parsed)
                best = parsed.model_dump(mode="json", by_alias=True)
                errors = step.errors(state, deps, parsed)
                codes = [i.code for i in errors]
                feedback = prompts.repair_message(errors, tool) if errors else ""
        if meta.calls == 1:  # the model's very first answer
            meta.initial_error_codes = codes
        if feedback and rnd < deps.max_repair_rounds:
            meta.repair_rounds += 1
            return {n: best, f"{n}_feedback": feedback, f"{n}_round": rnd + 1, f"{n}_meta": meta.model_dump(),
                    "last_codes": codes}
        if (feedback and step.escalate and deps.strong_llm and not state.get(f"{n}_strong")
                and not state.get(f"{n}_escalated")):
            # The usual model ran out of repair rounds: the strong model gets the same errors, once.
            meta.repair_rounds += 1
            return {n: best, f"{n}_feedback": feedback, f"{n}_round": rnd + 1, f"{n}_meta": meta.model_dump(),
                    "last_codes": codes, f"{n}_strong": "failed", f"{n}_escalated": True}
        if best is None:
            raise LLMError(f"The model did not return a usable {tool} call.")
        return {n: best, f"{n}_feedback": "", f"{n}_meta": meta.model_dump(), "last_codes": codes,
                f"{n}_ok": not feedback}

    node.__name__ = f"{n}_checks"
    return node


def _compact_bom(bom: Bom) -> str:
    return json.dumps(bom.model_dump(mode="json", exclude={"components": {"__all__": {"name", "category"}}}),
                      ensure_ascii=False)


def _bom_review_conversation(state: PlanState, deps: Deps) -> tuple[str, str]:
    bom = _bom(state)
    names = ", ".join(f"{c.id} ({c.name})" for c in deps.catalog.components.values())
    warnings = validate_bom(bom, deps.catalog, _constraints(state)).warnings
    return (prompts.bom_review_system(names),
            prompts.bom_review_user(state.get("description", ""), _spec(state), _research(state), _compact_bom(bom),
                                    warnings))


def _wiring_review_conversation(state: PlanState, deps: Deps) -> tuple[str, str]:
    bom, wiring = _bom(state), Wiring.model_validate(state.get("wiring") or {})
    warnings = validate_wiring(bom, wiring, deps.catalog, _constraints(state)).warnings
    return (prompts.wiring_review_system(),
            prompts.wiring_review_user(_compact_bom(bom), json.dumps(wiring.model_dump(mode="json", by_alias=True),
                                                                     ensure_ascii=False), warnings))


def _fast(state: PlanState) -> bool:
    return state.get("depth") == "fast"


def _review_skip(stage: str, state: PlanState, deps: Deps) -> str:
    if _fast(state):
        return "fast_mode"
    if deps.review_llm is None or (stage == "bom" and deps.bom_llm is None):
        return "offline"
    if stage == "wiring" and deps.wiring_llm is None:
        return "allocator"  # deterministic wiring: nothing for a model to argue with
    if stage == "wiring" and _board_id(_bom(state), deps.catalog) is None:
        return "no_board"
    if not state.get(f"{stage}_ok"):
        return "checks_failed"  # validators are the hard gate in front of every reviewer
    return ""


def reviewer(stage: str, deps: Deps) -> Callable[[PlanState], dict]:
    """One LLM review of the step's passed answer. A `revise` verdict with a major issue goes back to the
    designer as feedback, at most `max_review_rounds` times."""
    tool = (prompts.SUBMIT_BOM if stage == "bom" else prompts.SUBMIT_WIRING)["name"]
    conversation = _bom_review_conversation if stage == "bom" else _wiring_review_conversation

    def node(state: PlanState) -> dict:
        rnd = state.get(f"{stage}_review_round", 0)
        skip = _review_skip(stage, state, deps)
        if skip:
            return {f"{stage}_review": Review(skipped=skip, rounds=rnd).model_dump(), f"{stage}_feedback": ""}
        chat = deps.review_llm
        t0 = time.perf_counter()
        meta = StepMeta.model_validate(state.get(f"{stage}_review_meta") or {"model": chat.model})
        reply = chat.call(chat.start(*conversation(state, deps), cache_system=True), prompts.SUBMIT_REVIEW)
        meta.calls += 1
        meta.input_tokens += reply.usage.input_tokens
        meta.output_tokens += reply.usage.output_tokens
        meta.cache_read_tokens += reply.usage.cache_read_tokens
        meta.cache_write_tokens += reply.usage.cache_write_tokens
        meta.latency_ms += int((time.perf_counter() - t0) * 1000)
        try:
            args = {k: v for k, v in (reply.args or {}).items() if k not in ("rounds", "skipped")}
            review = Review.model_validate(args) if reply.args is not None else Review(skipped="unusable")
        except ValidationError:
            review = Review(skipped="unusable")
        if stage == "wiring":
            review.coverage = []
        out = {f"{stage}_review_meta": meta.model_dump(), f"{stage}_feedback": ""}
        if review.wants_changes and rnd < deps.max_review_rounds:
            review.rounds = rnd + 1
            out.update({f"{stage}_feedback": prompts.review_message(review.issues, tool),
                        f"{stage}_review_round": rnd + 1})
        else:
            review.rounds = rnd
        out[f"{stage}_review"] = review.model_dump()
        return out

    node.__name__ = f"{stage}_reviewer"
    return node


MAX_PART_PASSES = 2  # a part asked for after the first lookups (seen with Haiku: an RGB strip) gets one more


def _new_requests(state: PlanState) -> list[PartRequest]:
    asked = {x["request"] for x in state.get("parts_lookups") or []}
    return [r for r in _bom(state).part_requests if r.what not in asked]


def _wants_parts(state: PlanState, deps: Deps) -> bool:
    """The parts designer asked for parts the catalog lacks that were not looked up yet, and the finder
    can look them up (at most MAX_PART_PASSES times per plan)."""
    return (state.get("parts_passes", 1 if state.get("parts_done") else 0) < MAX_PART_PASSES
            and deps.searcher is not None and deps.bom_llm is not None
            and bool((state.get("bom") or {}).get("part_requests")) and bool(_new_requests(state)))


def parts_finder(deps: Deps) -> Callable[[PlanState], dict]:
    """Look up the requested parts on the web and learn them (app/sourcing.py). Found parts go back to the
    parts designer as a note; parts not found are moved to missing_from_catalog."""
    def node(state: PlanState) -> dict:
        t0 = time.perf_counter()
        chat = deps.bom_llm
        meta = StepMeta.model_validate(state.get("parts_meta") or {"model": chat.model})  # adds up over passes
        bom = _bom(state)
        earlier = [PartLookup.model_validate(x) for x in state.get("parts_lookups") or []]
        before = {x.request: x for x in earlier}
        lookups, found, failed = [], [], []
        for req in bom.part_requests:  # looked up in an earlier pass: not again
            old = before.get(req.what)
            if old is not None and old.status not in ("found", "known"):
                failed.append((req.what, old.reason))
        new = _new_requests(state)
        ask = lambda messages, tool: _ask(deps, chat, messages, tool, meta, "parts", "parts_finder")[0]  # noqa: E731
        for req in new[:MAX_PART_REQUESTS]:
            lookup, comp = find_part(req, deps.searcher, chat, ask, deps.catalog, deps.max_repair_rounds)
            lookups.append(lookup)
            if comp is not None:
                found.append(comp)
            else:
                failed.append((req.what, lookup.reason))
        for req in new[MAX_PART_REQUESTS:]:
            lookups.append(PartLookup(request=req.what, status="skipped", reason="too many requests in one plan"))
            failed.append((req.what, "too many requests in one plan"))
        meta.latency_ms += int((time.perf_counter() - t0) * 1000)
        out: dict = {"parts_done": True, "parts_passes": state.get("parts_passes", 1 if state.get("parts_done") else 0) + 1,
                     "parts_lookups": [x.model_dump() for x in earlier + lookups],
                     "parts_meta": meta.model_dump()}
        if found:
            out.update(bom_feedback=prompts.parts_message(found, failed), bom_round=0)
        else:
            bom.missing_from_catalog += [f"{what} ({why})" for what, why in failed]
            bom.part_requests = []
            out["bom"] = bom.model_dump(mode="json", by_alias=True)
        return out

    node.__name__ = "parts_finder"
    return node


def bom_approval(state: PlanState) -> dict:
    """Approval 2: pause until the user approves the parts. Resume value {"bom": dict | None}; None keeps it."""
    answer = interrupt({"stage": "bom"}) or {}
    edited = answer.get("bom") if isinstance(answer, dict) else None
    if edited is None:
        return {"bom_edited": False}
    return {"bom": Bom.model_validate(edited).model_dump(mode="json", by_alias=True), "bom_edited": True}


def research_search(deps: Deps) -> Callable[[PlanState], dict]:
    def node(state: PlanState) -> dict:
        if _fast(state):
            return {"research_hits": [], "research_skipped": "fast_mode"}
        if deps.research_llm is None:  # offline researcher: reads the spec, needs no search
            return {"research_hits": [], "research_skipped": ""}
        if deps.searcher is None:
            return {"research_hits": [], "research_skipped": "no_search_key"}
        try:
            hits = gather(deps.searcher, _spec(state) or ProductSpec())
        except SearchError as e:
            return {"research_hits": [], "research_skipped": f"search_failed: {e}"}
        return {"research_hits": hits, "research_skipped": "" if hits else "no_results"}

    node.__name__ = "research_search"
    return node


def spec_approval(state: PlanState) -> dict:
    """Pause until the user approves the spec. The resume value is {"spec": dict | None}; None keeps it.
    Everything before `interrupt()` runs again on resume, so nothing else happens here."""
    answer = interrupt({"stage": "spec", "spec": state.get("spec")}) or {}
    edited = answer.get("spec") if isinstance(answer, dict) else None
    spec = edited if edited is not None else state.get("spec")
    # Always an update, so the progress stream shows the approval.
    return {"spec": ProductSpec.model_validate(spec or {}).model_dump(mode="json"), "spec_edited": edited is not None}


def _again(step: Step, nxt: str | Callable[[PlanState], str]) -> Callable[[PlanState], str]:
    def route(s: PlanState) -> str:
        if s.get(f"{step.name}_feedback"):
            return f"{step.name}_designer"
        return nxt(s) if callable(nxt) else nxt
    return route


def build_graph(deps: Deps, checkpointer: Any = None):
    g = StateGraph(PlanState)
    for step in (SPEC_STEP, RESEARCH_STEP, BOM_STEP, WIRING_STEP):
        g.add_node(f"{step.name}_designer", designer(step, deps))
        g.add_node(f"{step.name}_checks", checks(step, deps))
        g.add_edge(f"{step.name}_designer", f"{step.name}_checks")
    g.add_node("spec_approval", spec_approval)
    g.add_node("research_search", research_search(deps))
    g.add_node("bom_reviewer", reviewer("bom", deps))
    g.add_node("wiring_reviewer", reviewer("wiring", deps))
    g.add_node("bom_approval", bom_approval)
    g.add_node("parts_finder", parts_finder(deps))
    # A request that already carries a BOM (the user edited it) only needs the wiring.
    g.add_conditional_edges(START, lambda s: "wiring_designer" if s.get("bom") else "spec_designer",
                            ["spec_designer", "wiring_designer"])
    after_spec = lambda s: "spec_approval" if "spec" in (s.get("approve") or []) else "research_search"  # noqa: E731
    g.add_conditional_edges("spec_checks", _again(SPEC_STEP, after_spec),
                            ["spec_designer", "spec_approval", "research_search"])
    g.add_edge("spec_approval", "research_search")
    g.add_edge("research_search", "research_designer")
    g.add_conditional_edges("research_checks", _again(RESEARCH_STEP, "bom_designer"),
                            ["research_designer", "bom_designer"])
    after_checks = lambda s: "parts_finder" if _wants_parts(s, deps) else "bom_reviewer"  # noqa: E731
    g.add_conditional_edges("bom_checks", _again(BOM_STEP, after_checks), ["bom_designer", "parts_finder", "bom_reviewer"])
    g.add_conditional_edges("parts_finder", lambda s: "bom_designer" if s.get("bom_feedback") else "bom_reviewer",
                            ["bom_designer", "bom_reviewer"])
    after_bom = lambda s: "bom_approval" if "bom" in (s.get("approve") or []) else "wiring_designer"  # noqa: E731
    g.add_conditional_edges("bom_reviewer", _again(BOM_STEP, after_bom),
                            ["bom_designer", "bom_approval", "wiring_designer"])
    g.add_edge("bom_approval", "wiring_designer")
    g.add_conditional_edges("wiring_checks", _again(WIRING_STEP, "wiring_reviewer"), ["wiring_designer", "wiring_reviewer"])
    g.add_conditional_edges("wiring_reviewer", _again(WIRING_STEP, END), ["wiring_designer", END])
    return g.compile(checkpointer=checkpointer)
