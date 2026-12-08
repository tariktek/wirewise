"""The planning workflow as a LangGraph state graph.

    START ─► bom_designer ─► bom_checks ─┬─► wiring_designer ─► wiring_checks ─┬─► END
                  ▲                       │          ▲                          │
                  └──── errors, rounds left┘          └──── errors, rounds left ─┘

- A *designer* node asks the model for one tool call (or, offline, runs the keyword BOM / pin allocator).
- A *checks* node parses the answer and runs the pure-Python validators. Errors go back to the
  designer as a tool error in the same conversation, up to `max_repair_rounds` times.
- Everything in the state is plain data (dicts, LangChain messages), so a checkpointer can store it.

Later phases add nodes in front (spec writer, researcher) and reviewers after the checks.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Callable, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from app import prompts
from app.catalog import Catalog
from app.chat_models import ChatTool, LLMError
from app.mock_llm import mock_bom
from app.models import Bom, Constraints, StepMeta, ValidationIssue, Wiring
from app.pin_allocator import allocate_wiring
from app.validator import validate_bom
from app.wiring_validator import validate_wiring


class PlanState(TypedDict, total=False):
    description: str
    constraints: dict
    # one block per step; `<step>` is "bom" or "wiring"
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
    last_codes: list[str]         # error codes found by the latest checks node (for progress events)


@dataclass
class Deps:
    """What the nodes need. A designer with `llm=None` works offline (keyword BOM / pin allocator)."""
    catalog: Catalog
    bom_llm: ChatTool | None = None
    wiring_llm: ChatTool | None = None
    max_repair_rounds: int = 2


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
    return "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:8])


# ---------------------------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------------------------

def _constraints(state: PlanState) -> Constraints:
    return Constraints(**(state.get("constraints") or {}))


def _bom(state: PlanState) -> Bom:
    return Bom.model_validate(state["bom"])


def _board_id(bom: Bom, catalog: Catalog) -> str | None:
    return next((c.id for c in bom.components if (comp := catalog.get(c.id)) and comp.category == "board"), None)


@dataclass
class Step:
    name: str                                                   # "bom" or "wiring"
    tool: dict
    llm: Callable[[Deps], ChatTool | None]
    offline_model: str
    offline: Callable[[PlanState, Deps], Any]                   # -> Bom | Wiring
    conversation: Callable[[PlanState, Deps], tuple[str, str]]  # -> (system, user)
    parse: Callable[[dict], Any]
    errors: Callable[[PlanState, Deps, Any], list[ValidationIssue]]
    skip: Callable[[PlanState, Deps], bool] = lambda s, d: False


def _wiring_conversation(state: PlanState, deps: Deps) -> tuple[str, str]:
    bom = _bom(state)
    bom_json = json.dumps(bom.model_dump(mode="json", exclude={"components": {"__all__": {"name", "category"}}}),
                          ensure_ascii=False)
    context = deps.catalog.wiring_context(_board_id(bom, deps.catalog), [c.id for c in bom.components])
    return prompts.wiring_system(), prompts.wiring_user(bom_json, context, _constraints(state))


BOM_STEP = Step(
    name="bom", tool=prompts.SUBMIT_BOM, llm=lambda d: d.bom_llm, offline_model="mock",
    offline=lambda s, d: mock_bom(s["description"], _constraints(s), d.catalog),
    conversation=lambda s, d: (prompts.bom_system(d.catalog.prompt_summary()),
                               prompts.bom_user(s["description"], _constraints(s))),
    parse=parse_bom,
    errors=lambda s, d, bom: validate_bom(bom, d.catalog, _constraints(s)).errors,
)

WIRING_STEP = Step(
    name="wiring", tool=prompts.SUBMIT_WIRING, llm=lambda d: d.wiring_llm, offline_model="pin_allocator",
    offline=lambda s, d: allocate_wiring(_bom(s), d.catalog, _constraints(s)),
    conversation=_wiring_conversation,
    parse=parse_wiring,
    errors=lambda s, d, w: validate_wiring(_bom(s), w, d.catalog, _constraints(s)).errors,
    # Only clarifying questions so far: nothing to wire, no model call.
    skip=lambda s, d: _board_id(_bom(s), d.catalog) is None,
)


def designer(step: Step, deps: Deps) -> Callable[[PlanState], dict]:
    n = step.name

    def node(state: PlanState) -> dict:
        t0 = time.perf_counter()
        chat = step.llm(deps)
        meta = StepMeta.model_validate(state.get(f"{n}_meta") or {"model": chat.model if chat else step.offline_model})
        if chat is None or step.skip(state, deps):
            result = Wiring() if step.skip(state, deps) else step.offline(state, deps)
            meta.latency_ms += int((time.perf_counter() - t0) * 1000)
            return {n: result.model_dump(mode="json", by_alias=True), f"{n}_reply": {}, f"{n}_meta": meta.model_dump()}
        messages = list(state.get(f"{n}_messages") or [])
        if not messages:
            messages = chat.start(*step.conversation(state, deps), cache_system=True)
        else:
            messages += chat.feedback(messages, state.get(f"{n}_feedback", ""))
        reply = chat.call(messages, step.tool)
        meta.input_tokens += reply.usage.input_tokens
        meta.output_tokens += reply.usage.output_tokens
        meta.cache_read_tokens += reply.usage.cache_read_tokens
        meta.cache_write_tokens += reply.usage.cache_write_tokens
        meta.latency_ms += int((time.perf_counter() - t0) * 1000)
        return {f"{n}_messages": messages + [reply.message], f"{n}_reply": {"args": reply.args, "error": reply.error},
                f"{n}_meta": meta.model_dump()}

    node.__name__ = f"{n}_designer"
    return node


def checks(step: Step, deps: Deps) -> Callable[[PlanState], dict]:
    n, tool = step.name, step.tool["name"]

    def node(state: PlanState) -> dict:
        reply = state.get(f"{n}_reply") or {}
        meta = StepMeta.model_validate(state.get(f"{n}_meta") or {})
        rnd = state.get(f"{n}_round", 0)
        if not reply:  # offline designer or skipped step: nothing to repair
            return {f"{n}_feedback": ""}
        best = state.get(n)
        args, error = reply.get("args"), reply.get("error", "")
        feedback, codes = "", []
        if args is None:
            codes = ["SCHEMA" if error else "NO_TOOL_CALL"]
            feedback = prompts.schema_error_message(error, tool) if error else prompts.missing_tool_message(tool)
        else:
            try:
                parsed = step.parse(args)
            except ValidationError as e:
                codes, feedback = ["SCHEMA"], prompts.schema_error_message(_schema_error(e), tool)
            except (TypeError, AttributeError, ValueError) as e:  # wrong shapes, e.g. a string for an object
                codes, feedback = ["SCHEMA"], prompts.schema_error_message(str(e), tool)
            else:
                best = parsed.model_dump(mode="json", by_alias=True)
                errors = step.errors(state, deps, parsed)
                codes = [i.code for i in errors]
                feedback = prompts.repair_message(errors, tool) if errors else ""
        if rnd == 0:
            meta.initial_error_codes = codes
        if feedback and rnd < deps.max_repair_rounds:
            meta.repair_rounds += 1
            return {n: best, f"{n}_feedback": feedback, f"{n}_round": rnd + 1, f"{n}_meta": meta.model_dump(),
                    "last_codes": codes}
        if best is None:
            raise LLMError(f"The model did not return a usable {tool} call.")
        return {n: best, f"{n}_feedback": "", f"{n}_meta": meta.model_dump(), "last_codes": codes}

    node.__name__ = f"{n}_checks"
    return node


def _again(step: Step, nxt: str) -> Callable[[PlanState], str]:
    return lambda s: f"{step.name}_designer" if s.get(f"{step.name}_feedback") else nxt


def build_graph(deps: Deps, checkpointer: Any = None):
    g = StateGraph(PlanState)
    for step in (BOM_STEP, WIRING_STEP):
        g.add_node(f"{step.name}_designer", designer(step, deps))
        g.add_node(f"{step.name}_checks", checks(step, deps))
        g.add_edge(f"{step.name}_designer", f"{step.name}_checks")
    # A request that already carries a BOM (the user edited it) only needs the wiring.
    g.add_conditional_edges(START, lambda s: "wiring_designer" if s.get("bom") else "bom_designer",
                            ["bom_designer", "wiring_designer"])
    g.add_conditional_edges("bom_checks", _again(BOM_STEP, "wiring_designer"), ["bom_designer", "wiring_designer"])
    g.add_conditional_edges("wiring_checks", _again(WIRING_STEP, END), ["wiring_designer", END])
    return g.compile(checkpointer=checkpointer)
