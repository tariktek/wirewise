"""Orchestration (spec §5): runs the LangGraph workflow in `app/graph.py` and builds the API response.

A `Generator` says which designer nodes use a model and which work offline:
- mock:   keyword spec + keyword BOM + deterministic pin allocator, no API calls
- llm:    the model writes the spec, researches features (web search when TAVILY_API_KEY is set), picks the
          parts and plans the wiring
- hybrid: like llm, but the pin allocator wires the parts (eval experiment e)
LLM modes also run the reviewers (`review_llm`) after the validators of the BOM and the wiring.

Step-by-step plans (`plan_events` / `resume_events`) pause after the spec and/or the reviewed BOM for
the user's approval.
Their graph state lives in an in-memory checkpointer under a random thread_id for `THREAD_TTL_S`.
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Iterator

from app.catalog import Catalog, get_catalog
from app.models import (
    Bom, Constraints, Depth, Meta, PartLookup, ProductSpec, RecommendResponse, Research, Review, StepMeta, TopologyHit,
    ValidationResult, WebSource, Wiring, spec_constraints,
)
from app.settings import Settings, _env  # noqa: F401  (re-exported: pipeline.Settings is the public name)
from app.validator import validate_bom
from app.wiring_validator import main_board, validate_wiring

OFFLINE_MODELS = {"mock", "pin_allocator"}


@dataclass
class Generator:
    bom_llm: Any = None      # ChatTool or None (keyword BOM)
    spec_llm: Any = None     # ChatTool or None (keyword spec)
    research_llm: Any = None # ChatTool or None (features read off the spec)
    searcher: Any = None     # research.Searcher or None (no web search: the researcher is skipped)
    wiring_llm: Any = None   # ChatTool or None (pin allocator)
    review_llm: Any = None   # ChatTool or None (no reviews)
    strong_llm: Any = None   # ChatTool or None (no model routing)
    max_repair_rounds: int = 2
    max_review_rounds: int = 2


def MockGenerator(catalog: Catalog | None = None) -> Generator:  # noqa: N802  (kept as a factory name)
    return Generator()


def get_generator(mode: str | None = None, settings: Settings | None = None,
                  catalog: Catalog | None = None) -> Generator:
    """mode: 'mock', 'llm' or 'hybrid'; default follows MOCK_LLM / API key availability."""
    settings = settings or Settings.from_env()
    mode = mode or ("mock" if settings.effective_mock else "llm")
    if mode == "mock":
        return Generator(max_repair_rounds=settings.max_repair_rounds)
    from app.chat_models import make_chat, make_strong_chat  # imported lazily: mock mode never needs the SDKs

    from app.research import make_searcher

    chat = make_chat(settings)
    strong = make_strong_chat(settings) if settings.strong_model else None
    return Generator(spec_llm=chat, research_llm=chat, searcher=make_searcher(), bom_llm=chat, review_llm=chat,
                     max_review_rounds=settings.max_review_rounds, wiring_llm=None if mode == "hybrid" else chat,
                     strong_llm=strong, max_repair_rounds=settings.max_repair_rounds)


def _graph(generator: Generator, catalog: Catalog, checkpointer: Any = None):
    from app.graph import Deps, build_graph

    return build_graph(Deps(catalog=catalog, spec_llm=generator.spec_llm, research_llm=generator.research_llm,
                            searcher=generator.searcher, bom_llm=generator.bom_llm,
                            wiring_llm=generator.wiring_llm, review_llm=generator.review_llm,
                            strong_llm=generator.strong_llm,
                            max_repair_rounds=generator.max_repair_rounds,
                            max_review_rounds=generator.max_review_rounds),
                       checkpointer=checkpointer)


def _ms(t0: float) -> int:
    return int((time.perf_counter() - t0) * 1000)


def enrich(bom: Bom, catalog: Catalog) -> Bom:
    """Copy catalog name/category onto each BOM line for display."""
    for c in bom.components:
        comp = catalog.get(c.id)
        if comp:
            c.name, c.category = comp.name, comp.category
            if comp.value_unit and c.value:  # a generic resistor or capacitor: show this unit's value
                c.name = f"{re.sub(r'\s*\(.*\)', '', comp.name)} {c.value}"
            if comp.source is not None:
                c.learned, c.source_url = True, (comp.source.urls or [None])[0]
                c.verified = comp.source.verified
    return bom


def _cost(steps: dict[str, StepMeta]) -> float:
    if all(s.model in OFFLINE_MODELS for s in steps.values()):
        return 0.0
    from app.chat_models import Usage, estimate_cost

    def step_cost(s: StepMeta) -> float:
        usual = Usage(s.input_tokens - s.strong_input_tokens, s.output_tokens - s.strong_output_tokens,
                      s.cache_read_tokens - s.strong_cache_read_tokens, s.cache_write_tokens - s.strong_cache_write_tokens)
        strong = Usage(s.strong_input_tokens, s.strong_output_tokens, s.strong_cache_read_tokens,
                       s.strong_cache_write_tokens)
        return estimate_cost(s.model, usual) + (estimate_cost(s.strong_model, strong) if s.strong_model else 0.0)

    return round(sum(step_cost(s) for s in steps.values()), 6)


def layout_hub(bom: Bom, catalog: Catalog) -> str | None:
    """The instance a diagram draws in the middle: the board; without one, the part with the most pins
    (the main IC), the supply winning a tie."""
    best, key = None, None
    for c in bom.components:
        comp = catalog.get(c.id)
        if comp is None:
            continue
        if comp.category == "board":
            return main_board(bom, catalog)  # with a companion computer, the main board stays in the middle
        if not comp.pins:
            continue
        k = (len(comp.pins), comp.category == "ic", comp.category == "power")
        if key is None or k > key:
            best, key = c.instance_id, k
    return best


def build_response(bom: Bom, wiring: Wiring, steps: dict[str, StepMeta], constraints: Constraints,
                   catalog: Catalog, started: float, spec: ProductSpec | None = None,
                   elapsed_ms: int = 0, research: Research | None = None,
                   reviews: dict[str, Review] | None = None) -> RecommendResponse:
    enrich(bom, catalog)
    constraints = spec_constraints(constraints, spec)  # the same constraints the graph's checks used
    has_board = any((comp := catalog.get(c.id)) and comp.category == "board" for c in bom.components)
    arch = spec.architecture if spec is not None else ("mcu" if has_board else "mcu_less")
    return RecommendResponse(
        layout_hub=layout_hub(bom, catalog),
        spec=spec,
        research=research,
        reviews=reviews or {},
        bom=bom,
        wiring=wiring,
        validation={
            "bom": validate_bom(bom, catalog, constraints, arch),
            "wiring": validate_wiring(bom, wiring, catalog, constraints),
        },
        meta=Meta(steps=steps, total_latency_ms=elapsed_ms + _ms(started), est_cost_usd=_cost(steps)),
    )


def _initial(description: str, constraints: Constraints, bom: Bom | None = None,
             approve: list[str] | None = None, depth: Depth = "detailed") -> dict:
    state: dict = {"description": description, "constraints": constraints.model_dump(exclude_none=True),
                   "approve": list(approve or []), "depth": depth}
    if bom is not None:
        state["bom"] = bom.model_dump(mode="json")
    return state


def _response(state: dict, catalog: Catalog, started: float, elapsed_ms: int = 0) -> RecommendResponse:
    steps = {name: StepMeta.model_validate(state[f"{name}_meta"])
             for name in ("spec", "research", "bom", "parts", "bom_review", "wiring", "wiring_review")
             if state.get(f"{name}_meta")}
    steps.setdefault("wiring", StepMeta())
    spec = ProductSpec.model_validate(state["spec"]) if state.get("spec") else None
    research = Research.model_validate(state["research"]) if state.get("research") else None
    if research is not None:
        research.sources = [WebSource(title=h["title"], url=h["url"]) for h in state.get("research_hits") or []]
    reviews = {k: Review.model_validate(state[f"{k}_review"]) for k in ("bom", "wiring") if state.get(f"{k}_review")}
    bom = Bom.model_validate(state["bom"])
    sourcing = [PartLookup.model_validate(x) for x in state.get("parts_lookups") or []]
    # Requests nobody looked up (offline, no search key, or asked again after the finder ran) are
    # shown as missing parts, like before Phase 16.
    asked = {x.request: x for x in sourcing}
    for req in bom.part_requests:
        if req.what in asked and asked[req.what].status in ("found", "known"):
            continue  # in the catalog now (asked again by mistake): not a missing part
        if req.what not in asked:
            why = "the part finder needs a web search key (TAVILY_API_KEY)" if not state.get("parts_done") \
                else "asked for after the part finder ran"
            sourcing.append(PartLookup(request=req.what, status="skipped", reason=why))
        if req.what not in bom.missing_from_catalog:
            bom.missing_from_catalog.append(req.what)
    bom.part_requests = []
    resp = build_response(bom, Wiring.model_validate(state.get("wiring") or {}),
                          steps, Constraints(**state.get("constraints", {})), catalog, started, spec, elapsed_ms,
                          research, reviews)
    resp.sourcing = sourcing
    resp.topologies = [TopologyHit.model_validate(h) for h in state.get("topology_hits") or []]
    resp.meta.depth = state.get("depth") or "detailed"
    return resp


def recommend(description: str, constraints: Constraints | None = None, generator: Generator | None = None,
              catalog: Catalog | None = None, depth: Depth = "detailed") -> RecommendResponse:
    catalog = catalog or get_catalog()
    constraints = constraints or Constraints()
    generator = generator or get_generator(catalog=catalog)
    started = time.perf_counter()
    final = _graph(generator, catalog).invoke(_initial(description, constraints, depth=depth))
    return _response(final, catalog, started)


def replan_wiring(bom: Bom, constraints: Constraints | None = None, generator: Generator | None = None,
                  catalog: Catalog | None = None, depth: Depth = "detailed") -> RecommendResponse:
    """Wiring only: used when the user edits the BOM in the UI (the graph starts at wiring_designer)."""
    catalog = catalog or get_catalog()
    constraints = constraints or Constraints()
    generator = generator or get_generator(catalog=catalog)
    started = time.perf_counter()
    final = _graph(generator, catalog).invoke(_initial("", constraints, bom, depth=depth))
    return _response(final, catalog, started)


def progress_event(node: str, update: dict) -> dict:
    """A small, UI-friendly summary of one node's state update (no prompts, no user text)."""
    step = node.split("_")[0]
    ev: dict = {"type": "progress", "node": node, "step": step}
    meta = update.get(f"{step}_review_meta" if node.endswith("_reviewer") else f"{step}_meta")
    if meta:
        if meta.get("strong_model") and meta.get("last_model") == meta.get("strong_model"):
            ev["strong"] = meta.get("strong_reason", "")  # this answer came from the strong model
        if meta.get("strong_error") and node.endswith("_designer"):
            ev["strong_error"] = meta["strong_error"]
        ev.update(model=meta.get("last_model") or meta.get("model"), input_tokens=meta.get("input_tokens", 0),
                  output_tokens=meta.get("output_tokens", 0), latency_ms=meta.get("latency_ms", 0))
    if node == "topology_search":
        ev["topologies"] = [h["id"] for h in update.get("topology_hits") or []]
        ev["requested"] = update.get("arch_requested", "")
    if node == "spec_checks" and update.get("spec") and not update.get("spec_feedback"):
        ev["architecture"] = update["spec"].get("architecture", "mcu")
        ev["topology"] = update["spec"].get("topology", "")
    if node == "research_search":
        ev["hits"] = len(update.get("research_hits") or [])
        ev["skipped"] = update.get("research_skipped", "")
    if node.endswith("_approval"):
        ev["edited"] = bool(update.get(f"{step}_edited"))
    if node == "parts_finder":
        looks = update.get("parts_lookups") or []
        ev["found"] = [x["id"] for x in looks if x.get("status") in ("found", "known")]
        ev["failed"] = [x["request"] for x in looks if x.get("status") in ("failed", "skipped")]
    if node.endswith("_reviewer"):
        review = update.get(f"{step}_review") or {}
        ev.update(verdict=review.get("verdict"), skipped=review.get("skipped", ""),
                  major=sum(1 for i in review.get("issues", []) if i.get("severity") == "major"),
                  minor=sum(1 for i in review.get("issues", []) if i.get("severity") == "minor"),
                  retry=bool(update.get(f"{step}_feedback")))
    if node == "bom_checks":  # parts the catalog lacks: the part finder runs next
        ev["requests"] = len((update.get("bom") or {}).get("part_requests") or [])
    if node.endswith("_checks"):
        ev["codes"] = update.get("last_codes") or []
        ev["retry"] = bool(update.get(f"{step}_feedback"))
        if update.get(f"{step}_escalated") and update.get(f"{step}_strong") == "failed":
            ev["escalate"] = True
        if f"{step}_round" in update:
            ev["round"] = update[f"{step}_round"]
    return ev


def _stream(graph: Any, graph_input: Any, config: dict | None, state: dict,
            snapshots: bool = False, snapshot_catalog: Catalog | None = None) -> Iterator[dict]:
    """Yield one progress event per node and keep `state` up to date. Stops at an interrupt and yields
    {"type": "interrupt", "value": ...}."""
    modes = ["updates", "tasks"] if snapshots else "updates"
    # A plan with a thread is read back (`get_state`) the moment it pauses. LangGraph saves checkpoints in the
    # background by default, so on a slow machine that read could come before the save: wait for each one.
    durable = {"durability": "sync"} if config else {}
    for streamed in graph.stream(graph_input, config, stream_mode=modes, **durable):
        if snapshots:
            mode, chunk = streamed
            if mode == "tasks":
                if "input" in chunk:
                    # Task inputs contain private graph state: forward the node name only.
                    yield {"type": "agent", "node": chunk["name"], "status": "start"}
                continue
        else:
            chunk = streamed
        for node, update in chunk.items():
            if node == "__interrupt__":
                yield {"type": "interrupt", "value": update[0].value}
                return
            if update:
                state.update(update)
                event = progress_event(node, update)
                if snapshots and node.endswith(("_checks", "_designer")):
                    # Only public plan data; never include messages, prompts or tool replies.
                    if node.startswith("bom_") and state.get("bom"):
                        event["bom"] = enrich(Bom.model_validate(state["bom"]), snapshot_catalog or get_catalog()).model_dump(mode="json")
                    if node.startswith("wiring_") and state.get("wiring"):
                        event["wiring"] = Wiring.model_validate(state["wiring"]).model_dump(mode="json", by_alias=True)
                yield event


def recommend_events(description: str, constraints: Constraints | None = None, generator: Generator | None = None,
                     catalog: Catalog | None = None, bom: Bom | None = None,
                     depth: Depth = "detailed", snapshots: bool = False) -> Iterator[dict]:
    """Run the graph and yield one progress event per node, then {"type": "result", "data": ...}."""
    catalog = catalog or get_catalog()
    constraints = constraints or Constraints()
    generator = generator or get_generator(catalog=catalog)
    started = time.perf_counter()
    state = _initial(description, constraints, bom, depth=depth)
    yield from _stream(_graph(generator, catalog), state, None, state, snapshots=snapshots, snapshot_catalog=catalog)
    yield {"type": "result", "data": _response(state, catalog, started).model_dump(mode="json", by_alias=True)}


# ---------------------------------------------------------------------------------------------
# Step-by-step plans: pause for approval, resume by thread_id
# ---------------------------------------------------------------------------------------------

THREAD_TTL_S = 3600


class Threads:
    """Paused plans: one in-memory checkpointer plus when each thread started and how long it ran."""

    def __init__(self) -> None:
        from langgraph.checkpoint.memory import InMemorySaver

        self.saver = InMemorySaver()
        self.started: dict[str, float] = {}    # thread_id -> time.monotonic() at start
        self.elapsed_ms: dict[str, int] = {}   # compute time so far (waiting for the user not counted)
        self.running: set[str] = set()         # threads a resume is working on right now
        self.lock = threading.Lock()

    def new(self) -> str:
        self.prune()
        tid = uuid.uuid4().hex
        with self.lock:
            self.started[tid], self.elapsed_ms[tid] = time.monotonic(), 0
        return tid

    def __contains__(self, tid: str) -> bool:
        return tid in self.started

    def claim(self, tid: str) -> bool:
        """Mark a paused thread as resumed; False if a resume already runs it (a double click)."""
        with self.lock:
            if tid in self.running:
                return False
            self.running.add(tid)
            return True

    def release(self, tid: str) -> None:
        with self.lock:
            self.running.discard(tid)

    def drop(self, tid: str) -> None:
        with self.lock:
            self.started.pop(tid, None)
            self.elapsed_ms.pop(tid, None)
            self.running.discard(tid)
        self.saver.delete_thread(tid)

    def prune(self, ttl_s: float = THREAD_TTL_S) -> None:
        now = time.monotonic()
        for tid in [t for t, t0 in list(self.started.items()) if now - t0 > ttl_s]:
            self.drop(tid)


THREADS = Threads()


class PlanBusy(RuntimeError):
    """A second resume of a plan that is already running."""


def _run_thread(tid: str, graph_input: Any, generator: Generator | None, catalog: Catalog | None,
                snapshots: bool = False) -> Iterator[dict]:
    catalog = catalog or get_catalog()
    generator = generator or get_generator(catalog=catalog)
    graph = _graph(generator, catalog, THREADS.saver)
    config = {"configurable": {"thread_id": tid}}
    started = time.perf_counter()
    state: dict = {}
    for ev in _stream(graph, graph_input, config, state, snapshots=snapshots, snapshot_catalog=catalog):
        if ev["type"] == "interrupt":
            THREADS.elapsed_ms[tid] = THREADS.elapsed_ms.get(tid, 0) + _ms(started)
            out = {"type": "interrupt", "thread_id": tid, **(ev["value"] or {})}
            if out.get("stage") == "bom":  # the page shows the parts as a (wire-less) plan to edit
                out["data"] = _partial(graph.get_state(config).values, catalog).model_dump(mode="json", by_alias=True)
            yield out
            return
        yield ev
    final = graph.get_state(config).values
    resp = _response(final, catalog, started, THREADS.elapsed_ms.get(tid, 0))
    THREADS.drop(tid)
    yield {"type": "result", "data": resp.model_dump(mode="json", by_alias=True)}


def _partial(state: dict, catalog: Catalog) -> RecommendResponse:
    """The plan so far, before any wiring: only the BOM is validated."""
    resp = _response(state, catalog, time.perf_counter())
    resp.validation = {"bom": resp.validation.get("bom", ValidationResult())}
    resp.meta.steps.pop("wiring", None)
    return resp


def plan_events(description: str, constraints: Constraints | None = None, approve: list[str] | None = None,
                generator: Generator | None = None, catalog: Catalog | None = None,
                depth: Depth = "detailed", snapshots: bool = False) -> Iterator[dict]:
    """Like `recommend_events`, but pauses at each step in `approve` with
    {"type": "interrupt", "thread_id": ..., "stage": "spec", "spec": {...}}."""
    tid = THREADS.new()
    state = _initial(description, constraints or Constraints(), approve=approve, depth=depth)
    try:
        yield from _run_thread(tid, state, generator, catalog, snapshots=snapshots)
    except Exception:
        THREADS.drop(tid)
        raise


def resume_events(thread_id: str, spec: ProductSpec | None = None, generator: Generator | None = None,
                  catalog: Catalog | None = None, bom: Bom | None = None, snapshots: bool = False) -> Iterator[dict]:
    """Go on with a paused plan. `spec` / `bom` are the user's edits for the stage it paused at
    (None keeps the model's answer)."""
    from langgraph.types import Command

    if thread_id not in THREADS:
        raise KeyError(thread_id)
    if not THREADS.claim(thread_id):
        raise PlanBusy("This plan is already running: wait for its result.")
    value = {"spec": spec.model_dump(mode="json") if spec else None,
             "bom": bom.model_dump(mode="json", by_alias=True) if bom else None}
    try:
        yield from _run_thread(thread_id, Command(resume=value), generator, catalog, snapshots=snapshots)
    except Exception:
        THREADS.drop(thread_id)
        raise
    finally:
        THREADS.release(thread_id)
