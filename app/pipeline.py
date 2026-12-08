"""Orchestration (spec §5): runs the LangGraph workflow in `app/graph.py` and builds the API response.

A `Generator` says which designer nodes use a model and which work offline:
- mock:   keyword BOM + deterministic pin allocator, no API calls
- llm:    the model picks the parts and plans the wiring
- hybrid: the model picks the parts, the pin allocator wires them (eval experiment e)
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Iterator

from app.catalog import Catalog, get_catalog
from app.models import Bom, Constraints, Meta, RecommendResponse, StepMeta, Wiring
from app.settings import Settings, _env  # noqa: F401  (re-exported: pipeline.Settings is the public name)
from app.validator import validate_bom
from app.wiring_validator import validate_wiring

OFFLINE_MODELS = {"mock", "pin_allocator"}


@dataclass
class Generator:
    bom_llm: Any = None      # ChatTool or None (keyword BOM)
    wiring_llm: Any = None   # ChatTool or None (pin allocator)
    max_repair_rounds: int = 2


def MockGenerator(catalog: Catalog | None = None) -> Generator:  # noqa: N802  (kept as a factory name)
    return Generator()


def get_generator(mode: str | None = None, settings: Settings | None = None,
                  catalog: Catalog | None = None) -> Generator:
    """mode: 'mock', 'llm' or 'hybrid'; default follows MOCK_LLM / API key availability."""
    settings = settings or Settings.from_env()
    mode = mode or ("mock" if settings.effective_mock else "llm")
    if mode == "mock":
        return Generator(max_repair_rounds=settings.max_repair_rounds)
    from app.chat_models import make_chat  # imported lazily: mock mode never needs the SDKs

    chat = make_chat(settings)
    return Generator(bom_llm=chat, wiring_llm=None if mode == "hybrid" else chat,
                     max_repair_rounds=settings.max_repair_rounds)


def _graph(generator: Generator, catalog: Catalog):
    from app.graph import Deps, build_graph

    return build_graph(Deps(catalog=catalog, bom_llm=generator.bom_llm, wiring_llm=generator.wiring_llm,
                            max_repair_rounds=generator.max_repair_rounds))


def _ms(t0: float) -> int:
    return int((time.perf_counter() - t0) * 1000)


def enrich(bom: Bom, catalog: Catalog) -> Bom:
    """Copy catalog name/category onto each BOM line for display."""
    for c in bom.components:
        comp = catalog.get(c.id)
        if comp:
            c.name, c.category = comp.name, comp.category
    return bom


def _cost(steps: dict[str, StepMeta]) -> float:
    if all(s.model in OFFLINE_MODELS for s in steps.values()):
        return 0.0
    from app.chat_models import Usage, estimate_cost

    return round(sum(estimate_cost(s.model, Usage(s.input_tokens, s.output_tokens, s.cache_read_tokens,
                                                  s.cache_write_tokens)) for s in steps.values()), 6)


def build_response(bom: Bom, wiring: Wiring, steps: dict[str, StepMeta], constraints: Constraints,
                   catalog: Catalog, started: float) -> RecommendResponse:
    enrich(bom, catalog)
    return RecommendResponse(
        bom=bom,
        wiring=wiring,
        validation={
            "bom": validate_bom(bom, catalog, constraints),
            "wiring": validate_wiring(bom, wiring, catalog, constraints),
        },
        meta=Meta(steps=steps, total_latency_ms=_ms(started), est_cost_usd=_cost(steps)),
    )


def _initial(description: str, constraints: Constraints, bom: Bom | None = None) -> dict:
    state: dict = {"description": description, "constraints": constraints.model_dump(exclude_none=True)}
    if bom is not None:
        state["bom"] = bom.model_dump(mode="json")
    return state


def _response(state: dict, constraints: Constraints, catalog: Catalog, started: float,
              with_bom_step: bool = True) -> RecommendResponse:
    steps = {}
    if with_bom_step:
        steps["bom"] = StepMeta.model_validate(state.get("bom_meta") or {})
    steps["wiring"] = StepMeta.model_validate(state.get("wiring_meta") or {})
    return build_response(Bom.model_validate(state["bom"]), Wiring.model_validate(state.get("wiring") or {}),
                          steps, constraints, catalog, started)


def recommend(description: str, constraints: Constraints | None = None, generator: Generator | None = None,
              catalog: Catalog | None = None) -> RecommendResponse:
    catalog = catalog or get_catalog()
    constraints = constraints or Constraints()
    generator = generator or get_generator(catalog=catalog)
    started = time.perf_counter()
    final = _graph(generator, catalog).invoke(_initial(description, constraints))
    return _response(final, constraints, catalog, started)


def replan_wiring(bom: Bom, constraints: Constraints | None = None, generator: Generator | None = None,
                  catalog: Catalog | None = None) -> RecommendResponse:
    """Wiring only: used when the user edits the BOM in the UI (the graph starts at wiring_designer)."""
    catalog = catalog or get_catalog()
    constraints = constraints or Constraints()
    generator = generator or get_generator(catalog=catalog)
    started = time.perf_counter()
    final = _graph(generator, catalog).invoke(_initial("", constraints, bom))
    return _response(final, constraints, catalog, started, with_bom_step=False)


def progress_event(node: str, update: dict) -> dict:
    """A small, UI-friendly summary of one node's state update (no prompts, no user text)."""
    step = node.split("_")[0]
    ev: dict = {"type": "progress", "node": node, "step": step}
    meta = update.get(f"{step}_meta")
    if meta:
        ev.update(model=meta.get("model"), input_tokens=meta.get("input_tokens", 0),
                  output_tokens=meta.get("output_tokens", 0), latency_ms=meta.get("latency_ms", 0))
    if node.endswith("_checks"):
        ev["codes"] = update.get("last_codes") or []
        ev["retry"] = bool(update.get(f"{step}_feedback"))
        if f"{step}_round" in update:
            ev["round"] = update[f"{step}_round"]
    return ev


def recommend_events(description: str, constraints: Constraints | None = None, generator: Generator | None = None,
                     catalog: Catalog | None = None, bom: Bom | None = None) -> Iterator[dict]:
    """Run the graph and yield one progress event per node, then {"type": "result", "data": ...}."""
    catalog = catalog or get_catalog()
    constraints = constraints or Constraints()
    generator = generator or get_generator(catalog=catalog)
    started = time.perf_counter()
    state = _initial(description, constraints, bom)
    for chunk in _graph(generator, catalog).stream(state, stream_mode="updates"):
        for node, update in chunk.items():
            if update:
                state.update(update)
                yield progress_event(node, update)
    resp = _response(state, constraints, catalog, started, with_bom_step=bom is None)
    yield {"type": "result", "data": resp.model_dump(mode="json", by_alias=True)}
