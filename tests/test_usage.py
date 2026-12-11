"""The public site's limits, visitor address and run log (app/usage.py). Mock mode, no API key."""

import json

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app import main, pipeline
from app.usage import COOKIE, Limits, LimitReached, RunLog, Usage, client_ip

DESC = "A night light that turns on when it gets dark"


def fake_request(peer="10.0.0.5", headers=None, cookie=None) -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    if cookie:
        raw.append((b"cookie", f"{COOKIE}={cookie}".encode()))
    return Request({"type": "http", "method": "GET", "path": "/", "headers": raw, "client": (peer, 1234),
                    "query_string": b"", "scheme": "http", "server": ("test", 80)})


# --- visitor address --------------------------------------------------------------------------------

def test_client_ip_without_proxy_ignores_headers(monkeypatch):
    monkeypatch.delenv("TRUST_PROXY", raising=False)
    req = fake_request(headers={"X-Forwarded-For": "1.2.3.4", "CF-Connecting-IP": "5.6.7.8"})
    assert client_ip(req) == "10.0.0.5"


def test_client_ip_platform_takes_the_entry_the_proxy_added(monkeypatch):
    monkeypatch.setenv("TRUST_PROXY", "platform")
    # The visitor wrote "6.6.6.6" themselves; the platform appended the real address on the right.
    assert client_ip(fake_request(headers={"X-Forwarded-For": "6.6.6.6, 81.2.3.4"})) == "81.2.3.4"
    assert client_ip(fake_request()) == "10.0.0.5"


def test_client_ip_cloudflare_trusts_cf_header_only_from_cloudflare(monkeypatch):
    monkeypatch.setenv("TRUST_PROXY", "cloudflare")
    via_cf = fake_request(headers={"X-Forwarded-For": "6.6.6.6, 172.68.1.1", "CF-Connecting-IP": "81.2.3.4"})
    assert client_ip(via_cf) == "81.2.3.4"
    direct = fake_request(headers={"X-Forwarded-For": "81.9.9.9", "CF-Connecting-IP": "1.1.1.1"})
    assert client_ip(direct) == "81.9.9.9"  # did not come through Cloudflare: its header is forged


# --- visitor cookie ---------------------------------------------------------------------------------

def test_visitor_cookie_is_signed():
    u = Usage(Limits(), secret="s")
    first = u.visitor(fake_request())
    assert first.cookie
    again = u.visitor(fake_request(cookie=first.cookie))
    assert again.id == first.id and again.cookie is None
    forged = u.visitor(fake_request(cookie=f"someone.{first.cookie.split('.')[1]}"))
    assert forged.id != "someone" and forged.cookie


# --- limits (unit) ----------------------------------------------------------------------------------

def test_limits_off_by_default():
    u = Usage(Limits(), secret="s")
    v = u.visitor(fake_request())
    for _ in range(20):
        u.finish(u.start(v), 0.5)
    assert u.plans_left(v) is None


def test_visitor_limit_and_failed_plans_are_given_back():
    u = Usage(Limits(per_visitor=3, per_ip=12), secret="s")
    v = u.visitor(fake_request())
    u.finish(u.start(v), failed=True)
    assert u.plans_left(v) == 3
    for _ in range(3):
        u.finish(u.start(v))
    assert u.plans_left(v) == 0
    with pytest.raises(LimitReached) as e:
        u.start(v)
    assert e.value.code == "visitor_limit"
    u.finish(u.start(v, count=False))  # a resume is not counted


def test_ip_limit_survives_clearing_cookies():
    u = Usage(Limits(per_visitor=3, per_ip=4), secret="s")
    for _ in range(4):
        u.finish(u.start(u.visitor(fake_request())))  # a new cookie every time
    with pytest.raises(LimitReached):
        u.start(u.visitor(fake_request()))
    assert u.visitor(fake_request(peer="10.0.0.6")) and u.start(u.visitor(fake_request(peer="10.0.0.6")))


def test_daily_budget():
    u = Usage(Limits(daily_budget_usd=0.05), secret="s")
    v = u.visitor(fake_request())
    u.finish(u.start(v), 0.03)
    u.finish(u.start(v), 0.03)
    with pytest.raises(LimitReached) as e:
        u.start(v)
    assert e.value.code == "daily_budget"


def test_concurrent_plans():
    u = Usage(Limits(max_concurrent=1), secret="s")
    v = u.visitor(fake_request())
    ticket = u.start(v)
    with pytest.raises(LimitReached) as e:
        u.start(v)
    assert e.value.code == "busy"
    u.finish(ticket)
    u.finish(ticket)  # finishing twice frees one slot only
    assert u.running == 0
    u.start(v)


def test_new_day_resets_and_counters_persist(tmp_path, monkeypatch):
    path = tmp_path / "usage.json"
    u = Usage(Limits(per_visitor=1), path=path, secret="s")
    v = u.visitor(fake_request())
    u.finish(u.start(v), 0.02)
    reloaded = Usage(Limits(per_visitor=1), path=path, secret="s")
    assert reloaded.plans_left(v) == 0 and reloaded.cost_today == pytest.approx(0.02)
    monkeypatch.setattr(Usage, "today", staticmethod(lambda: "2999-01-01"))
    assert reloaded.plans_left(v) == 1 and reloaded.cost_today == 0


def test_demo_only():
    u = Usage(Limits(), secret="s", demo_only=True)
    with pytest.raises(LimitReached) as e:
        u.start(u.visitor(fake_request()))
    assert e.value.code == "demo_only"


# --- API --------------------------------------------------------------------------------------------

@pytest.fixture
def site(monkeypatch, tmp_path):
    """The site as deployed: 3 plans a visitor, run collection on."""
    main.limiter.reset()
    monkeypatch.setattr(main.limiter, "per_minute", 1000)
    monkeypatch.setattr(main, "usage", Usage(Limits(per_visitor=3, per_ip=12), secret="s"))
    monkeypatch.setattr(main, "runs", RunLog(tmp_path / "runs.jsonl"))
    return TestClient(main.app)


def stream(client, description=DESC):
    return client.post("/api/recommend/stream?format=desk", json={"description": description, "constraints": {}})


def test_fourth_plan_is_refused(site):
    assert site.get("/api/usage").json() == {"plans_left": 3, "limit": 3, "demo_only": False, "collect": True}
    lefts = [stream(site).headers["X-Plans-Left"] for _ in range(3)]
    assert lefts == ["2", "1", "0"]
    r = stream(site)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "visitor_limit"
    assert site.post("/api/recommend", json={"description": DESC}).status_code == 429
    assert site.get("/api/usage").json()["plans_left"] == 0


def test_failed_plan_does_not_count(site, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("model down")
        yield  # pragma: no cover
    monkeypatch.setattr(pipeline, "recommend_events", broken)
    r = stream(site)
    assert "generation_failed" in r.text
    assert site.get("/api/usage").json()["plans_left"] == 3
    assert main.usage.running == 0


def test_resume_is_not_counted(site):
    r = site.post("/api/plan?format=desk", json={"description": "I want to build something smart", "approve": ["spec"]})
    pause = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")][-1]
    assert pause["type"] == "interrupt"
    run_id = r.headers["X-Run-Id"]
    r = site.post(f"/api/plan/{pause['thread_id']}/resume?format=desk", json={"spec": None})
    assert r.status_code == 200 and r.headers["X-Run-Id"] == run_id
    assert site.get("/api/usage").json()["plans_left"] == 2


def test_demo_only_site(monkeypatch, site):
    monkeypatch.setattr(main, "usage", Usage(Limits(), secret="s", demo_only=True))
    r = stream(site)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "demo_only"
    assert site.get("/api/health").json()["demo_only"] is True


def test_runs_and_feedback_are_kept(site, tmp_path):
    r = stream(site)
    run_id = r.headers["X-Run-Id"]
    lines = [json.loads(x) for x in (tmp_path / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
    run = lines[-1]
    assert run["type"] == "run" and run["status"] == "done" and run["run_id"] == run_id
    assert run["description"] == DESC and run["bom"]["components"] and "validation" in run
    assert "10.0" not in json.dumps(run) and "testclient" not in json.dumps(run)  # no raw address

    assert site.post("/api/feedback", json={"run_id": run_id, "vote": "up", "comment": " nice "}).status_code == 204
    stranger = TestClient(main.app)  # another visitor: no cookie
    assert stranger.post("/api/feedback", json={"run_id": run_id, "vote": "down"}).status_code == 404
    last = json.loads((tmp_path / "runs.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert last == {**last, "type": "feedback", "run_id": run_id, "vote": "up", "comment": "nice"}


def test_feedback_off_when_not_collecting(site, monkeypatch):
    monkeypatch.setattr(main, "runs", RunLog(None))
    r = stream(site)
    assert site.post("/api/feedback", json={"run_id": r.headers["X-Run-Id"], "vote": "up"}).status_code == 404
    assert site.get("/api/usage").json()["collect"] is False


def test_share_tags_use_public_url(monkeypatch, tmp_path):
    page = tmp_path / "index.html"
    page.write_text('<meta property="og:image" content="__PUBLIC_URL__/og.png">', encoding="utf-8")
    monkeypatch.setattr(main, "FRONTEND", tmp_path)
    monkeypatch.setenv("PUBLIC_URL", "https://example.org/")
    assert 'content="https://example.org/og.png"' in TestClient(main.app).get("/").text


def test_runs_export_to_excel(site, tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))
    from export_runs import main as export

    run_id = stream(site).headers["X-Run-Id"]
    site.post("/api/feedback", json={"run_id": run_id, "vote": "down", "comment": "wrong LED"})
    out = tmp_path / "runs.xlsx"
    assert export([str(tmp_path / "runs.jsonl"), "-o", str(out)]) == 0
    from openpyxl import load_workbook
    wb = load_workbook(out)
    assert wb.sheetnames == ["Summary", "Runs", "Feedback"]
    row = [c.value for c in wb["Runs"][2]]
    assert DESC in row and "-" in row and "wrong LED" in row
