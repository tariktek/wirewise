"""Orchestration (spec §5): BOM -> validate -> wiring -> validate, with mock, LLM and hybrid generators."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Protocol

from app.catalog import Catalog, get_catalog
from app.mock_llm import mock_bom
from app.models import Bom, Constraints, Meta, RecommendResponse, StepMeta, Wiring
from app.pin_allocator import allocate_wiring
from app.validator import validate_bom
from app.wiring_validator import validate_wiring


@dataclass(frozen=True)
class Settings:
    mock: bool
    model: str
    max_repair_rounds: int
    has_api_key: bool

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            mock=os.getenv("MOCK_LLM", "0").strip() == "1",
            model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5").split("#")[0].strip(),
            max_repair_rounds=int(os.getenv("MAX_REPAIR_ROUNDS", "2")),
            has_api_key=bool(os.getenv("ANTHROPIC_API_KEY", "").strip()),
        )

    @property
    def effective_mock(self) -> bool:
        """Mock mode is used when asked for, or when there is no API key to call Claude with."""
        return self.mock or not self.has_api_key


class Generator(Protocol):
    def bom(self, description: str, constraints: Constraints) -> tuple[Bom, StepMeta]: ...
    def wiring(self, bom: Bom, constraints: Constraints) -> tuple[Wiring, StepMeta]: ...


class MockGenerator:
    """No API calls: keyword BOM + deterministic pin allocator."""

    def __init__(self, catalog: Catalog):
        self.catalog = catalog

    def bom(self, description: str, constraints: Constraints) -> tuple[Bom, StepMeta]:
        t0 = time.perf_counter()
        bom = mock_bom(description, constraints, self.catalog)
        return bom, StepMeta(model="mock", latency_ms=_ms(t0))

    def wiring(self, bom: Bom, constraints: Constraints) -> tuple[Wiring, StepMeta]:
        t0 = time.perf_counter()
        wiring = allocate_wiring(bom, self.catalog, constraints)
        return wiring, StepMeta(model="pin_allocator", latency_ms=_ms(t0))


class HybridGenerator:
    """LLM picks the parts, the deterministic allocator does the wiring (eval experiment e)."""

    def __init__(self, llm: Generator, catalog: Catalog):
        self.llm = llm
        self.allocator = MockGenerator(catalog)

    def bom(self, description, constraints):
        return self.llm.bom(description, constraints)

    def wiring(self, bom, constraints):
        return self.allocator.wiring(bom, constraints)


def _ms(t0: float) -> int:
    return int((time.perf_counter() - t0) * 1000)


def get_generator(mode: str | None = None, settings: Settings | None = None,
                  catalog: Catalog | None = None) -> Generator:
    """mode: 'mock', 'llm' or 'hybrid'; default follows MOCK_LLM / API key availability."""
    settings = settings or Settings.from_env()
    catalog = catalog or get_catalog()
    mode = mode or ("mock" if settings.effective_mock else "llm")
    if mode == "mock":
        return MockGenerator(catalog)
    from app.llm import ClaudeGenerator  # imported lazily: mock mode never needs the SDK

    llm = ClaudeGenerator(settings=settings, catalog=catalog)
    return HybridGenerator(llm, catalog) if mode == "hybrid" else llm


def enrich(bom: Bom, catalog: Catalog) -> Bom:
    """Copy catalog name/category onto each BOM line for display."""
    for c in bom.components:
        comp = catalog.get(c.id)
        if comp:
            c.name, c.category = comp.name, comp.category
    return bom


OFFLINE_MODELS = {"mock", "pin_allocator"}


def _cost(steps: dict[str, StepMeta]) -> float:
    if all(s.model in OFFLINE_MODELS for s in steps.values()):
        return 0.0
    from app.llm import estimate_cost  # pricing lives with the LLM code (Phase 6)

    return round(sum(estimate_cost(s) for s in steps.values()), 6)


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


def recommend(description: str, constraints: Constraints | None = None, generator: Generator | None = None,
              catalog: Catalog | None = None) -> RecommendResponse:
    catalog = catalog or get_catalog()
    constraints = constraints or Constraints()
    generator = generator or get_generator(catalog=catalog)
    started = time.perf_counter()
    bom, bom_meta = generator.bom(description, constraints)
    wiring, wiring_meta = generator.wiring(bom, constraints)
    return build_response(bom, wiring, {"bom": bom_meta, "wiring": wiring_meta}, constraints, catalog, started)


def replan_wiring(bom: Bom, constraints: Constraints | None = None, generator: Generator | None = None,
                  catalog: Catalog | None = None) -> RecommendResponse:
    """Step 2 only: used when the user edits the BOM in the UI."""
    catalog = catalog or get_catalog()
    constraints = constraints or Constraints()
    generator = generator or get_generator(catalog=catalog)
    started = time.perf_counter()
    wiring, wiring_meta = generator.wiring(bom, constraints)
    return build_response(bom, wiring, {"wiring": wiring_meta}, constraints, catalog, started)
