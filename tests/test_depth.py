"""Fast vs detailed mode (Phase 14): fast skips the researcher and both reviewers. Fakes only, no network."""

from fastapi.testclient import TestClient

from app import pipeline
from app.catalog import get_catalog
from app.main import app
from app.models import Bom, Constraints
from tests.test_graph import GOOD_BOM, SPEC, call, tool
from tests.test_research import FakeSearcher
from tests.test_review import APPROVE

CAT = get_catalog()
client = TestClient(app)


def generator(**over):
    gen = dict(spec_llm=tool(call(SPEC, "submit_spec")), research_llm=tool(), searcher=FakeSearcher(),
               bom_llm=tool(call(GOOD_BOM)), review_llm=tool(call(APPROVE, "submit_review")))
    gen.update(over)
    return pipeline.Generator(**gen)


def test_fast_mode_skips_research_and_reviews():
    gen = generator()
    events = list(pipeline.recommend_events("Weather station", Constraints(), generator=gen, catalog=CAT, depth="fast"))
    search = next(e for e in events if e.get("node") == "research_search")
    assert search["skipped"] == "fast_mode" and search["hits"] == 0
    assert [e["skipped"] for e in events if e.get("node", "").endswith("_reviewer")] == ["fast_mode", "fast_mode"]
    result = events[-1]["data"]
    assert result["meta"]["depth"] == "fast" and result["research"]["skipped"] == "fast_mode"
    assert {k: r["skipped"] for k, r in result["reviews"].items()} == {"bom": "fast_mode", "wiring": "fast_mode"}
    assert gen.searcher.queries == [] and gen.research_llm.chat.seen == [] and gen.review_llm.chat.seen == []
    assert gen.spec_llm.chat.seen and gen.bom_llm.chat.seen and result["bom"]["components"]
    steps = result["meta"]["steps"]
    assert "bom_review" not in steps and "wiring_review" not in steps
    assert steps.get("research", {}).get("input_tokens", 0) == 0  # a skipped step costs nothing


def test_detailed_is_the_default_and_runs_the_reviewer():
    gen = generator(searcher=None)
    resp = pipeline.recommend("Weather station", Constraints(), generator=gen, catalog=CAT)
    assert resp.meta.depth == "detailed" and resp.reviews["bom"].verdict == "approve" and gen.review_llm.chat.seen


def test_fast_mode_keeps_repairs_and_the_checks():
    from tests.test_graph import BAD_BOM
    resp = pipeline.recommend("Weather station", Constraints(), catalog=CAT, depth="fast",
                              generator=generator(bom_llm=tool(call(BAD_BOM), call(GOOD_BOM))))
    assert resp.meta.steps["bom"].repair_rounds == 1 and resp.validation["bom"].errors == []


def test_fast_mode_survives_an_approval_pause():
    gen = pipeline.Generator()
    pause = list(pipeline.plan_events("Weather station with a BME280", Constraints(), ["spec"], generator=gen,
                                      catalog=CAT, depth="fast"))[-1]
    events = list(pipeline.resume_events(pause["thread_id"], None, generator=gen, catalog=CAT))
    assert next(e for e in events if e.get("node") == "research_search")["skipped"] == "fast_mode"
    assert events[-1]["data"]["meta"]["depth"] == "fast"


def test_api_depth_field():
    body = {"description": "Weather station with a BME280 sensor", "depth": "fast"}
    r = client.post("/api/recommend", json=body)
    assert r.status_code == 200 and r.json()["meta"]["depth"] == "fast"
    assert r.json()["reviews"]["bom"]["skipped"] == "fast_mode"
    assert client.post("/api/recommend", json={**body, "depth": "deep"}).status_code == 422
    bom = Bom.model_validate(r.json()["bom"]).model_dump(mode="json", by_alias=True)
    w = client.post("/api/wiring", json={"bom": bom, "depth": "fast"})
    assert w.status_code == 200 and w.json()["meta"]["depth"] == "fast"
    assert client.post("/api/recommend", json={k: v for k, v in body.items() if k != "depth"}).json()["meta"]["depth"] == "detailed"
