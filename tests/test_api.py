import json
import re

import pytest
from fastapi.testclient import TestClient

from app import main
from app.catalog import get_catalog

GREENHOUSE_EN = ("A system that measures soil moisture in my greenhouse, runs a pump when the soil is dry "
                 "and sends notifications to my phone over WiFi")
GREENHOUSE_TR = "Seramdaki toprak nemini ölçen, toprak kuruyunca pompayı çalıştıran ve telefonuma bildirim gönderen sistem"


@pytest.fixture(autouse=True)
def mock_mode(monkeypatch):
    monkeypatch.setenv("MOCK_LLM", "1")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    main.limiter.reset()
    main.limiter.per_minute = 1000
    yield
    main.limiter.per_minute = 10


@pytest.fixture
def client():
    return TestClient(main.app)


def recommend(client, description=GREENHOUSE_EN, **constraints):
    return client.post("/api/recommend", json={"description": description, "constraints": constraints})


# --- read-only endpoints ------------------------------------------------------------------------

def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok", "mock": True, "model": "mock"}


def test_index_without_frontend(client):
    r = client.get("/")
    assert r.status_code == 200


def test_frontend_files_served(client):
    html = client.get("/").text
    paths = re.findall(r'(?:src|href)="((?:/assets/|/static/)[^"]+)"', html)
    assert paths
    for path in ["/static/diagram.js", *paths]:
        assert client.get(path).status_code == 200


def test_desk_stream_uses_real_plan_data_without_changing_default_protocol(client):
    r = client.post("/api/recommend/stream?format=desk", json={"description": GREENHOUSE_TR})
    assert r.status_code == 200
    events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    assert "event: bom\n" in r.text and "event: done\n" in r.text
    assert events[0] == {"type": "step", "step": "parts", "status": "start"}
    assert events[-1]["type"] == "done"
    result = events[-1]["data"]
    boms = [e["data"] for e in events if e["type"] == "bom"]
    wirings = [e["data"] for e in events if e["type"] == "wiring"]
    assert boms and all(part["name"] for part in boms[0]["components"])
    assert boms[-1] == result["bom"] and wirings[-1] == result["wiring"]
    assert next(e["data"] for e in events if e["type"] == "validation") == result["validation"]
    agents = [e for e in events if e["type"] == "agent"]
    assert agents[0] == {"type": "agent", "node": "topology_search", "status": "start"}
    assert agents[1] == {"type": "agent", "node": "topology_search", "status": "done"}
    assert agents[2] == {"type": "agent", "node": "spec_designer", "status": "start"}
    # No UI text from the server: the page words every log line from its en/tr i18n object.
    logs = [e for e in events if e["type"] == "log"]
    assert logs and all("key" in e and "text" not in e for e in logs)
    assert logs[-1] == {"type": "log", "level": "ok", "key": "summary", "errors": 0, "warnings": 0}
    assert any(e["node"] == "wiring_designer" and e["status"] == "start" for e in agents)
    assert sum(e["status"] == "start" for e in agents) == sum(e["status"] == "done" for e in agents)
    assert '"input"' not in r.text and '"triggers"' not in r.text
    assert '"messages"' not in r.text and '"reply"' not in r.text


def test_desk_logs_real_repair_feedback():
    from app.desk_stream import desk_events

    events = list(desk_events(iter([
        {"type": "progress", "node": "wiring_checks", "step": "wiring", "retry": True,
         "codes": ["PIN_CONFLICT"], "round": 1},
        {"type": "error", "message": "Model unavailable"},
    ])))
    assert {"type": "log", "level": "fix", "key": "retry", "step": "wiring", "node": "wiring_checks",
            "codes": ["PIN_CONFLICT"]} in events
    assert events[-1] == {"type": "error", "message": "Model unavailable"}


def test_desk_announces_agent_before_its_work_runs():
    from app import pipeline

    events = pipeline.recommend_events(GREENHOUSE_EN, generator=pipeline.MockGenerator(), snapshots=True)
    # The first real graph event is the start, before the designer produces any plan data.
    assert next(events) == {"type": "agent", "node": "topology_search", "status": "start"}
    assert next(events)["node"] == "topology_search"  # its (pure Python) result
    assert next(events) == {"type": "agent", "node": "spec_designer", "status": "start"}
    following = next(events)
    assert following["type"] == "progress" and following["node"] == "spec_designer"
    events.close()


def _desk(text: str) -> list[dict]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


def test_desk_plan_pauses_for_spec_questions_and_resumes_with_answers(client):
    keyboard = "Bilgisayarım için 4 tuşlu bir makro klavye yapmak istiyorum, tuşlara basınca kısayol göndersin."
    r = client.post("/api/plan?format=desk", json={"description": keyboard, "approve": ["spec"]})
    assert r.status_code == 200 and "event: interrupt\n" in r.text
    events = _desk(r.text)
    pause = events[-1]
    assert pause["type"] == "interrupt" and pause["stage"] == "spec" and pause["thread_id"]
    questions = pause["spec"]["clarifying_questions"]
    assert questions and not any(e["type"] in ("bom", "wiring", "done") for e in events)
    assert {"type": "log", "level": "warn", "key": "paused", "stage": "spec", "questions": len(questions)} in events
    assert '"messages"' not in r.text

    spec = {**pause["spec"], "answers": [{"question": q, "answer": "USB kablo"} for q in questions]}
    r = client.post(f"/api/plan/{pause['thread_id']}/resume?format=desk", json={"spec": spec})
    assert r.status_code == 200
    events = _desk(r.text)
    assert events[0] == {"type": "step", "step": "parts", "status": "start"}
    assert {"type": "log", "level": "info", "key": "start", "resumed": True} in events
    assert {"type": "log", "level": "ok", "key": "approved", "step": "spec", "node": "spec_approval", "edited": True} in events
    assert any(e["type"] == "agent" and e["node"] == "spec_approval" for e in events)
    done = events[-1]
    assert done["type"] == "done" and done["data"]["spec"]["answers"][0]["answer"] == "USB kablo"
    assert any(e["type"] == "bom" for e in events[:-1])


def test_desk_resume_of_unknown_plan_is_404(client):
    r = client.post("/api/plan/nope/resume?format=desk", json={"spec": None})
    assert r.status_code == 404


def test_desk_plan_pauses_for_parts_approval_and_resumes_with_edited_bom(client):
    r = client.post("/api/plan?format=desk", json={"description": GREENHOUSE_TR, "approve": ["bom"]})
    pause = _desk(r.text)[-1]
    assert pause["type"] == "interrupt" and pause["stage"] == "bom"
    bom = pause["data"]["bom"]
    assert bom["components"] and not pause["data"]["wiring"]["connections"]
    dropped = next(c for c in bom["components"] if c["instance_id"] != "board")
    bom["components"] = [c for c in bom["components"] if c is not dropped]
    events = _desk(client.post(f"/api/plan/{pause['thread_id']}/resume?format=desk", json={"bom": bom}).text)
    assert {"type": "log", "level": "ok", "key": "approved", "step": "bom", "node": "bom_approval", "edited": True} in events
    done = events[-1]
    assert done["type"] == "done"
    assert dropped["instance_id"] not in {c["instance_id"] for c in done["data"]["bom"]["components"]}


def test_desk_logs_part_finder_and_reviewer_results():
    from app.desk_stream import desk_events

    events = list(desk_events(iter([
        {"type": "progress", "node": "parts_finder", "step": "parts", "found": ["bts7960"], "failed": ["x"]},
        {"type": "progress", "node": "bom_reviewer", "step": "bom", "verdict": "approve", "major": 0, "minor": 2,
         "retry": False, "skipped": ""},
    ])))
    assert {"type": "log", "level": "warn", "key": "finder", "node": "parts_finder", "found": ["bts7960"],
            "failed": ["x"]} in events
    assert {"type": "log", "level": "ok", "key": "reviewed", "step": "bom", "node": "bom_reviewer", "major": 0,
            "minor": 2} in events


def test_desk_plan_without_approval_runs_through(client):
    r = client.post("/api/plan?format=desk", json={"description": GREENHOUSE_TR, "approve": []})
    events = _desk(r.text)
    assert events[-1]["type"] == "done" and not any(e["type"] == "interrupt" for e in events)


def test_catalog(client):
    items = client.get("/api/catalog").json()
    assert len(items) == len(get_catalog().components)
    sensors = client.get("/api/catalog", params={"category": "sensor"}).json()
    assert sensors and all(c["category"] == "sensor" for c in sensors)
    assert client.get("/api/catalog", params={"category": "spaceship"}).status_code == 404


def test_pinout(client):
    po = client.get("/api/pinout/esp32_devkitc").json()
    assert po["board_id"] == "esp32_devkitc" and len(po["pins"]) == 38
    assert client.get("/api/pinout/esp8266").status_code == 404


# --- recommend ----------------------------------------------------------------------------------

@pytest.mark.parametrize("description", [GREENHOUSE_EN, GREENHOUSE_TR])
def test_recommend_greenhouse(client, description):
    r = recommend(client, description)
    assert r.status_code == 200
    data = r.json()
    ids = {c["id"] for c in data["bom"]["components"]}
    assert {"esp32_devkitc", "soil_moisture_cap", "relay_1ch", "water_pump_5v"} <= ids
    assert data["validation"]["bom"]["errors"] == []
    assert data["validation"]["wiring"]["errors"] == []
    assert all(c["name"] and c["category"] for c in data["bom"]["components"])
    assert set(data["meta"]["steps"]) == {"spec", "research", "bom", "wiring"} and data["meta"]["est_cost_usd"] == 0
    conn = data["wiring"]["connections"][0]
    assert {"from", "to", "signal", "wire_color"} <= set(conn)


def test_recommend_turkish_roles(client):
    roles = [c["role"] for c in recommend(client, GREENHOUSE_TR).json()["bom"]["components"]]
    assert "Toprak nemini ölçer" in roles


def test_board_constraint(client):
    data = recommend(client, board="pico_w").json()
    assert data["bom"]["components"][0]["id"] == "pico_w"
    assert recommend(client, board="auto").status_code == 200
    assert recommend(client, board="esp8266").status_code == 422


def test_ambiguous_input_asks_questions(client):
    data = recommend(client, "I want to build something smart").json()
    assert len(data["bom"]["clarifying_questions"]) >= 1


@pytest.mark.parametrize("description", ["too short", "x" * 3001])
def test_input_limits(client, description):
    assert recommend(client, description).status_code == 422


def test_rate_limit(client):
    main.limiter.per_minute = 3
    codes = [recommend(client).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


# --- wiring / validate ----------------------------------------------------------------------------

def test_recommend_stream_sends_progress_then_result(client):
    r = client.post("/api/recommend/stream", json={"description": GREENHOUSE_EN, "constraints": {}})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    assert [e["node"] for e in events[:-1]] == ["topology_search", "spec_designer", "spec_checks", "research_search", "research_designer",
                                                "research_checks", "bom_designer", "bom_checks", "bom_reviewer", "wiring_designer",
                                                "wiring_checks", "wiring_reviewer"]
    assert events[-1]["type"] == "result" and events[-1]["data"]["wiring"]["connections"]
    assert events[-1]["data"]["spec"]["inputs"]


def sse(r) -> list[dict]:
    return [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]


def test_plan_pauses_for_spec_and_resumes_with_edits(client):
    events = sse(client.post("/api/plan", json={"description": GREENHOUSE_EN, "constraints": {}}))
    pause = events[-1]
    assert [e["node"] for e in events[:-1]] == ["topology_search", "spec_designer", "spec_checks"]
    assert pause["type"] == "interrupt" and pause["stage"] == "spec" and pause["thread_id"]
    assert main.pipeline.THREADS.elapsed_ms[pause["thread_id"]] >= 0
    spec = dict(pause["spec"], power="battery")  # the user switches to battery power
    events = sse(client.post(f"/api/plan/{pause['thread_id']}/resume", json={"spec": spec}))
    assert [e["node"] for e in events[:-1]] == ["spec_approval", "research_search", "research_designer",
                                                "research_checks", "bom_designer", "bom_checks", "bom_reviewer", "wiring_designer",
                                                "wiring_checks", "wiring_reviewer"]
    assert events[0]["edited"] is True
    result = events[-1]["data"]
    assert result["spec"]["power"] == "battery"
    assert "battery_18650" in [c["id"] for c in result["bom"]["components"]]
    assert set(result["meta"]["steps"]) == {"spec", "research", "bom", "wiring"}
    assert result["research"]["must_have"] and result["research"]["skipped"] == ""
    # a finished plan cannot be resumed again
    assert client.post(f"/api/plan/{pause['thread_id']}/resume", json={"spec": None}).status_code == 404


def test_plan_without_approval_runs_through(client):
    events = sse(client.post("/api/plan", json={"description": GREENHOUSE_EN, "constraints": {}, "approve": []}))
    assert events[-1]["type"] == "result" and not main.pipeline.THREADS.started


def test_resume_rejects_unknown_threads_and_huge_specs(client):
    assert client.post("/api/plan/nope/resume", json={"spec": None}).status_code == 404
    pause = sse(client.post("/api/plan", json={"description": GREENHOUSE_EN, "constraints": {}}))[-1]
    huge = dict(pause["spec"], assumptions=["x" * 9000])
    assert client.post(f"/api/plan/{pause['thread_id']}/resume", json={"spec": huge}).status_code == 422
    assert client.post("/api/plan", json={"description": GREENHOUSE_EN, "approve": ["wiring"]}).status_code == 422


def test_recommend_stream_reports_errors_as_events(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("provider down")
        yield  # pragma: no cover

    monkeypatch.setattr(main.pipeline, "recommend_events", boom)
    r = client.post("/api/recommend/stream", json={"description": GREENHOUSE_EN, "constraints": {}})
    last = json.loads(r.text.strip().splitlines()[-1][6:])
    assert last == {"type": "error", "code": "generation_failed", "message": main.GENERATION_FAILED}
    assert "provider down" not in r.text  # provider details stay in the server log
    assert client.post("/api/recommend/stream", json={"description": GREENHOUSE_EN,
                                                      "constraints": {"board": "esp8266"}}).status_code == 422


def test_replan_wiring_after_bom_edit(client):
    data = recommend(client).json()
    bom = data["bom"]
    bom["components"] = [c for c in bom["components"] if c["id"] != "soil_moisture_cap"]
    r = client.post("/api/wiring", json={"bom": bom})
    assert r.status_code == 200
    out = r.json()
    assert set(out["meta"]["steps"]) == {"wiring"}
    assert out["validation"]["wiring"]["errors"] == []
    assert not any(c["from"]["instance_id"].startswith("soil") for c in out["wiring"]["connections"])


def test_validate_bom_only(client):
    bom = {"components": [{"instance_id": "board", "id": "esp32_devkitc"}, {"instance_id": "u1", "id": "hc_sr04"}]}
    out = client.post("/api/validate", json={"bom": bom}).json()
    assert [w["code"] for w in out["bom"]["warnings"]] == ["LOGIC_LEVEL_MISMATCH"]
    assert "wiring" not in out


def test_validate_catches_unsafe_wiring(client):
    bom = {"components": [{"instance_id": "board", "id": "esp32_devkitc"}, {"instance_id": "u1", "id": "hc_sr04"}]}
    wiring = {"connections": [
        {"from": {"instance_id": "u1", "pin": "VCC"}, "to": {"instance_id": "board", "pin": "5V"}},
        {"from": {"instance_id": "u1", "pin": "GND"}, "to": {"instance_id": "board", "pin": "GND"}},
        {"from": {"instance_id": "u1", "pin": "TRIG"}, "to": {"instance_id": "board", "pin": "GPIO26"}},
        {"from": {"instance_id": "u1", "pin": "ECHO"}, "to": {"instance_id": "board", "pin": "GPIO27"}},
    ]}
    out = client.post("/api/validate", json={"bom": bom, "wiring": wiring}).json()
    assert [e["code"] for e in out["wiring"]["errors"]] == ["UNSAFE_LOGIC_LEVEL"]


def test_validate_needs_input(client):
    assert client.post("/api/validate", json={}).status_code == 422
    assert client.post("/api/validate", json={"wiring": {"connections": []}}).status_code == 422


# --- export ---------------------------------------------------------------------------------------

def test_export_markdown_has_every_connection(client):
    data = recommend(client).json()
    md = client.post("/api/export/markdown", json=data)
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown")
    text = md.text
    for c in data["wiring"]["connections"]:
        assert f"`{c['from']['instance_id']}.{c['from']['pin']}`" in text
    assert "planning aid" in text


def test_export_json_roundtrip(client):
    data = recommend(client).json()
    out = client.post("/api/export/json", json=data)
    assert json.loads(out.text)["bom"] == data["bom"]


def test_export_wokwi(client):
    data = recommend(client).json()
    out = client.post("/api/export/wokwi", json=data)
    assert out.status_code == 200 and out.headers["content-type"].startswith("application/json")
    assert json.loads(out.text)["parts"][0]["id"] == "board"
    assert "X-Wokwi-Skipped" in out.headers
    assert client.post("/api/export/pdf", json=data).status_code == 422


def test_plan_pauses_for_bom_approval_and_resumes_with_the_edited_bom(client):
    pause = sse(client.post("/api/plan", json={"description": GREENHOUSE_EN, "approve": ["bom"]}))[-1]
    assert pause["stage"] == "bom" and pause["data"]["bom"]["components"] and not pause["data"]["wiring"]["connections"]
    bom = pause["data"]["bom"]
    bom["components"] = [c for c in bom["components"] if c["id"] != "water_pump_5v"]
    result = sse(client.post(f"/api/plan/{pause['thread_id']}/resume", json={"bom": bom}))[-1]["data"]
    assert "water_pump_5v" not in [c["id"] for c in result["bom"]["components"]]
    assert result["wiring"]["connections"] and set(result["reviews"]) == {"bom", "wiring"}


def test_second_resume_of_a_running_plan_is_refused(client):
    # A double click on "approve" must not run the same paused plan twice.
    pause = sse(client.post("/api/plan", json={"description": GREENHOUSE_EN, "approve": ["bom"]}))[-1]
    tid = pause["thread_id"]
    assert main.pipeline.THREADS.claim(tid)  # as if the first resume were still running
    try:
        assert client.post(f"/api/plan/{tid}/resume", json={"bom": None}).status_code == 409
    finally:
        main.pipeline.THREADS.release(tid)
    result = sse(client.post(f"/api/plan/{tid}/resume", json={"bom": None}))[-1]
    assert result["type"] == "result" and tid not in main.pipeline.THREADS.running


def test_resume_rejects_huge_boms(client):
    pause = sse(client.post("/api/plan", json={"description": GREENHOUSE_EN, "approve": ["bom"]}))[-1]
    bom = dict(pause["data"]["bom"], components=pause["data"]["bom"]["components"][:1] * 61)
    assert client.post(f"/api/plan/{pause['thread_id']}/resume", json={"bom": bom}).status_code == 422


# --- learned parts: check or remove (Phase 16) -------------------------------------------------

@pytest.fixture
def learned_part():
    """One learned part in the process catalog (memory only under tests), removed afterwards."""
    from app.sourcing import to_component
    from tests.test_sourcing import PAGES, REQ, part_args
    cat = get_catalog()
    comp = cat.learn(to_component(part_args(), REQ, PAGES, cat, "fake-model"))
    yield comp
    if cat.get(comp.id) is not None:
        cat.forget(comp.id)


def test_learned_list(client, learned_part):
    ids = [c["id"] for c in client.get("/api/learned").json()]
    assert ids == [learned_part.id]


def test_learned_verify_and_delete_with_token(client, learned_part, monkeypatch):
    monkeypatch.setenv("CATALOG_EDIT_TOKEN", "s3cret")
    hdr = {"X-Catalog-Token": "s3cret"}
    r = client.post(f"/api/learned/{learned_part.id}/verify", json={"verified": True}, headers=hdr)
    assert r.status_code == 200 and r.json()["source"]["verified"] is True
    assert get_catalog().get(learned_part.id).source.verified is True
    assert client.delete(f"/api/learned/{learned_part.id}", headers=hdr).status_code == 200
    assert get_catalog().get(learned_part.id) is None


def test_learned_edit_refused_without_token_or_from_another_machine(client, learned_part, monkeypatch):
    monkeypatch.setenv("CATALOG_EDIT_TOKEN", "s3cret")
    r = client.post(f"/api/learned/{learned_part.id}/verify", json={"verified": True}, headers={"X-Catalog-Token": "x"})
    assert r.status_code == 403
    monkeypatch.delenv("CATALOG_EDIT_TOKEN")
    assert client.delete(f"/api/learned/{learned_part.id}").status_code == 403  # TestClient is not localhost
    assert get_catalog().get(learned_part.id).source.verified is False


def test_learned_edit_allowed_from_this_machine(learned_part):
    local = TestClient(main.app, client=("127.0.0.1", 50000))
    assert local.post(f"/api/learned/{learned_part.id}/verify", json={}).json()["source"]["verified"] is True


@pytest.mark.parametrize("header", ["X-Forwarded-For", "Forwarded", "X-Real-IP"])
def test_learned_edit_refused_through_a_proxy_on_this_machine(learned_part, header):
    """A reverse proxy on the same machine connects from 127.0.0.1: its visitors are not local."""
    local = TestClient(main.app, client=("127.0.0.1", 50000))
    r = local.post(f"/api/learned/{learned_part.id}/verify", json={}, headers={header: "203.0.113.7"})
    assert r.status_code == 403
    assert get_catalog().get(learned_part.id).source.verified is False


def test_failed_generation_hides_provider_details(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("quota exceeded for key sk-123")

    monkeypatch.setattr(main.pipeline, "recommend", boom)
    r = recommend(client)
    assert r.status_code == 502 and r.json() == {"detail": main.GENERATION_FAILED}


def test_security_headers(client):
    r = client.get("/api/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"


def test_curated_and_unknown_parts_are_not_learned(client, monkeypatch):
    monkeypatch.setenv("CATALOG_EDIT_TOKEN", "s3cret")
    hdr = {"X-Catalog-Token": "s3cret"}
    assert client.delete("/api/learned/bme280", headers=hdr).status_code == 404
    assert client.post("/api/learned/nope/verify", json={}, headers=hdr).status_code == 404
    assert get_catalog().get("bme280") is not None
