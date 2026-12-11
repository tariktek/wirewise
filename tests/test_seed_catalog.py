"""The seed list (catalog/seed/parts.json) and the resumable seeding script, without any API call."""

import importlib.util
import json
from pathlib import Path

from app.catalog import load_catalog
from app.models import Component, PartLookup, PartRequest
from app.sourcing import known_part, screen_request

ROOT = Path(__file__).resolve().parent.parent
SEEDS = json.loads((ROOT / "catalog" / "seed" / "parts.json").read_text(encoding="utf-8"))
spec = importlib.util.spec_from_file_location("seed_catalog", ROOT / "scripts" / "seed_catalog.py")
seed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seed)


def test_seed_list_is_well_formed():
    assert len(SEEDS) >= 300
    assert len({s["what"] for s in SEEDS}) == len(SEEDS)
    for s in SEEDS:
        assert s["group"] and len(set(s["connects"])) >= 2, s


def test_every_seed_would_be_looked_up_and_none_shadows_another():
    """Each seed passes the request screen, is not a curated part already, and once learned does not make a
    later seed look 'known' (shared model number)."""
    catalog = load_catalog(learn=False)
    for k, s in enumerate(SEEDS):
        req = PartRequest(request_id=f"s{k}", what=s["what"], connects=s["connects"])
        assert screen_request(req) == "", s["what"]
        hit = known_part(req, catalog)
        assert hit is None, f"{s['what']} -> {hit.id}"
        catalog.components[f"seed_{k}"] = Component(id=f"seed_{k}", name=s["what"], category="sensor", price_tier="low")


def test_open_parts_skips_done_and_failed_unless_asked():
    seeds = [{"what": w, "connects": ["A", "B"], "group": g} for w, g in
             (("P1 x1", "a"), ("P2 x2", "a"), ("P3 x3", "b"), ("P4 x4", "b"))]
    progress = {"P1 x1": {"status": "found"}, "P2 x2": {"status": "failed"}}
    assert [s["what"] for _, s in seed.open_parts(seeds, progress)] == ["P3 x3", "P4 x4"]
    assert [s["what"] for _, s in seed.open_parts(seeds, progress, retry_failed=True)] == ["P2 x2", "P3 x3", "P4 x4"]
    assert [s["what"] for _, s in seed.open_parts(seeds, progress, group="b", limit=1)] == ["P3 x3"]


class _Chat:
    model = "fake-model"


def test_run_saves_after_each_part_and_stops_at_the_search_limit(monkeypatch):
    outcomes = iter([PartLookup(request="a", status="found", id="a1"),
                     PartLookup(request="b", status="failed", reason="search failed: Tavily's rate or plan limit "
                                                                    "was reached (HTTP 432)."),
                     PartLookup(request="c", status="found", id="c1")])
    monkeypatch.setattr(seed, "find_part", lambda *a, **k: (next(outcomes), None))
    saved = []
    todo = [(k, {"what": w, "connects": ["A", "B"], "group": "g"}) for k, w in enumerate(("A a1", "B b1", "C c1"))]
    progress: dict = {}
    totals = seed.run(todo, load_catalog(learn=False), None, _Chat(), 1, progress,
                      save=lambda p: saved.append(dict(p)), log=lambda *_: None)
    assert totals["found"] == 1 and totals["failed"] == 1
    assert list(progress) == ["A a1", "B b1"] and len(saved) == 2  # stopped before C
    assert progress["A a1"]["status"] == "found" and progress["A a1"]["model"] == "fake-model"


def test_dry_run_counts_without_calling_anything():
    todo = [(0, SEEDS[0]), (1, SEEDS[1])]
    plan = seed.dry_run(todo, load_catalog(learn=False), max_rounds=2)
    assert plan["lookups"] == 2 and plan["web_searches"] == 4 and plan["model_requests_max"] == 6
