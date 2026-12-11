"""FastAPI app (spec §10)."""

from __future__ import annotations

import json
import logging
import os
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

load_dotenv()

from app import pipeline  # noqa: E402  (after load_dotenv so settings see .env)
from app.catalog import get_catalog  # noqa: E402
from app.exporters import to_json, to_markdown, to_wokwi  # noqa: E402
from app.models import (  # noqa: E402
    Bom, Component, Constraints, Depth, PlanRequest, RecommendRequest, RecommendResponse, ResumeRequest, ValidationResult,
    Wiring,
)
from app.usage import COOKIE, COOKIE_MAX_AGE, LimitReached, RunLog, Ticket, Usage, client_ip  # noqa: E402
from app.validator import validate_bom  # noqa: E402
from app.wiring_validator import validate_wiring  # noqa: E402

log = logging.getLogger("wirewise")
if not logging.getLogger().handlers:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def _log_result(kind: str, resp: RecommendResponse, chars: int = 0) -> None:
    """One line per plan: sizes, rounds, tokens, cost. Never the user's text."""
    steps = " ".join(f"{name}[{m.model} rounds={m.repair_rounds} in={m.input_tokens} out={m.output_tokens} "
                     f"cache={m.cache_read_tokens} {m.latency_ms}ms]" for name, m in resp.meta.steps.items())
    errors = sum(len(r.errors) for r in resp.validation.values())
    log.info("%s chars=%d parts=%d wires=%d errors=%d cost=$%.4f %s", kind, chars, len(resp.bom.components),
             len(resp.wiring.connections), errors, resp.meta.est_cost_usd, steps)
STATIC = Path(__file__).resolve().parent.parent / "static"
FRONTEND = STATIC.parent / "frontend" / "dist"

app = FastAPI(title="Wirewise", version="0.1.0",
              description="Describe an embedded project, get a validated BOM and wiring plan.")

# What a failed generation tells the page. The exception itself goes to the server log only: it can
# carry provider details (model names, request ids, quota text) that are no business of a visitor.
GENERATION_FAILED = "Generation failed. Try again in a moment."


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Frame-Options", "DENY")
    return response

if STATIC.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.mount("/assets", StaticFiles(directory=FRONTEND / "assets", check_dir=False), name="frontend-assets")


@app.get("/desk-fallback.jpg", include_in_schema=False)
def desk_fallback():
    return FileResponse(FRONTEND.parent / "public" / "desk-fallback.jpg")


@app.get("/desk-fallback.tr.jpg", include_in_schema=False)
def desk_fallback_tr():
    return FileResponse(FRONTEND.parent / "public" / "desk-fallback.tr.jpg")


@app.get("/demo-events.json", include_in_schema=False)
def desk_demo():
    return FileResponse(FRONTEND.parent / "public" / "demo-events.json")


@app.get("/demo-events.en.json", include_in_schema=False)
def desk_demo_en():
    return FileResponse(FRONTEND.parent / "public" / "demo-events.en.json")


@app.get("/og.png", include_in_schema=False)
def share_image():
    return FileResponse(FRONTEND.parent / "public" / "og.png")


@app.get("/favicon.svg", include_in_schema=False)
def favicon():
    return FileResponse(FRONTEND.parent / "public" / "favicon.svg")


@app.get("/privacy", include_in_schema=False)
def privacy():
    return FileResponse(STATIC / "privacy.html")


# --- rate limit (simple in-memory, per client IP) ------------------------------------------------

class RateLimiter:
    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.per_minute:
            raise HTTPException(429, "Too many requests: try again in a minute.")
        q.append(now)

    def reset(self) -> None:
        self.hits.clear()


limiter = RateLimiter(int(os.getenv("RATE_LIMIT_PER_MIN", "10")))


def _client(request: Request) -> str:
    """The visitor's address for the per-minute limit (TRUST_PROXY decides, see app/usage.py)."""
    return client_ip(request)


# --- the public site's daily limits and run log (app/usage.py) ----------------------------------------

usage = Usage.from_env()
runs = RunLog.from_env()
# A plan paused for the user keeps its run record until it finishes: thread id -> run context.
PAUSED: dict[str, dict] = {}
MAX_PAUSED = 2000


def _cookie(request: Request, value: str) -> str:
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "") == "https"
    return f"{COOKIE}={value}; Max-Age={COOKIE_MAX_AGE}; Path=/; HttpOnly; SameSite=Lax" + ("; Secure" if secure else "")


def _begin(request: Request, kind: str, description: str = "", constraints: Constraints | None = None,
           depth: str = "", approve: list | None = None, ctx: dict | None = None) -> tuple[Ticket, dict, dict]:
    """Start a plan under the site's limits. A resume passes the paused plan's `ctx` and is not counted.
    Returns the ticket, the run context and the response headers (run id, plans left, new cookie)."""
    v = usage.visitor(request)
    headers = {"Set-Cookie": _cookie(request, v.cookie)} if v.cookie else {}
    try:
        ticket = usage.start(v, count=ctx is None)
    except LimitReached as e:
        raise HTTPException(503 if e.code == "demo_only" else 429, detail={"code": e.code, "message": str(e)},
                            headers=headers or None) from None
    if ctx is None:
        ctx = {"run_id": ticket.run_id, "visitor": v.key, "kind": kind, "started": time.monotonic(),
               "description": description, "constraints": constraints.model_dump(exclude_none=True) if constraints else None,
               "depth": depth, "approve": list(approve or [])}
    ctx["run_id"] = ctx.get("run_id") or ticket.run_id
    ticket.run_id = ctx["run_id"]
    headers["X-Run-Id"] = ctx["run_id"]
    left = usage.plans_left(v)
    if left is not None:
        headers["X-Plans-Left"] = str(left)
    return ticket, ctx, headers


def _pause(thread_id: str, ctx: dict) -> None:
    if len(PAUSED) >= MAX_PAUSED:
        PAUSED.pop(next(iter(PAUSED)))
    PAUSED[thread_id] = ctx


# --- request bodies --------------------------------------------------------------------------------

class WiringRequest(BaseModel):
    bom: Bom
    constraints: Constraints = Constraints()
    depth: Depth = "detailed"


class ValidateRequest(BaseModel):
    bom: Bom | None = None
    wiring: Wiring | None = None
    constraints: Constraints = Constraints()


# --- endpoints -------------------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def index():
    if (FRONTEND / "index.html").exists():
        # Share cards (LinkedIn, X) need absolute URLs: PUBLIC_URL is the site's address, e.g.
        # https://wirewise.app; without it the tags stay relative.
        html = (FRONTEND / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(html.replace("__PUBLIC_URL__", os.getenv("PUBLIC_URL", "").rstrip("/")))
    page = STATIC / "index.html"
    if page.exists():
        return FileResponse(page)
    return JSONResponse({"name": "Wirewise", "docs": "/docs", "note": "Frontend arrives in Phase 5."})


@app.get("/api/health")
def health():
    s = pipeline.Settings.from_env()
    out = {"status": "ok", "mock": s.effective_mock, "model": "mock" if s.effective_mock else s.model}
    if usage.demo_only:
        out["demo_only"] = True
    return out


@app.get("/api/catalog", response_model=list[Component])
def catalog(category: str | None = None):
    cat = get_catalog()
    items = cat.by_category(category) if category else list(cat.components.values())
    if category and not items:
        raise HTTPException(404, f"No parts in category '{category}'.")
    return items


# --- learned parts (Phase 16): a person checks or removes what the part finder learned -------------

class VerifyRequest(BaseModel):
    verified: bool = True


_LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}
# A request that passed a reverse proxy (nginx, a hosting platform, a tunnel) reaches the app from the
# proxy, often from 127.0.0.1: it is not "this machine" even when the address says so.
_PROXY_HEADERS = ("x-forwarded-for", "forwarded", "x-real-ip", "x-forwarded-host", "cf-connecting-ip")


def _is_local(request: Request) -> bool:
    return _client(request) in _LOCAL_HOSTS and not any(h in request.headers for h in _PROXY_HEADERS)


def _check_catalog_edit(request: Request) -> None:
    """Catalog edits change every later plan. With CATALOG_EDIT_TOKEN set, the X-Catalog-Token header
    must match it; without it, only a browser on this machine (no proxy in between) may edit."""
    token = os.getenv("CATALOG_EDIT_TOKEN", "")
    if token:
        if not secrets.compare_digest(request.headers.get("X-Catalog-Token", ""), token):
            raise HTTPException(403, "Editing the catalog needs the catalog edit token.")
    elif not _is_local(request):
        raise HTTPException(403, "The catalog can be edited only from this machine (or set CATALOG_EDIT_TOKEN).")


def _learned_or_404(component_id: str) -> Component:
    comp = get_catalog().get(component_id)
    if comp is None or comp.source is None:
        raise HTTPException(404, f"No learned part '{component_id}'.")
    return comp


@app.get("/api/learned", response_model=list[Component])
def learned():
    return get_catalog().learned()


@app.post("/api/learned/{component_id}/verify", response_model=Component)
def learned_verify(component_id: str, req: VerifyRequest, request: Request):
    _check_catalog_edit(request)
    limiter.check(_client(request))
    _learned_or_404(component_id)
    comp = get_catalog().set_verified(component_id, req.verified)
    log.info("learned part %s verified=%s", component_id, req.verified)
    return comp


@app.delete("/api/learned/{component_id}", response_model=Component)
def learned_forget(component_id: str, request: Request):
    _check_catalog_edit(request)
    limiter.check(_client(request))
    _learned_or_404(component_id)
    comp = get_catalog().forget(component_id)
    log.info("learned part %s removed", component_id)
    return comp


@app.get("/api/pinout/{board_id}")
def pinout(board_id: str):
    """A board's pinout, or for a plan without a board the drawing-only pinout of its middle part
    (`layout_hub` in the plan: the main IC or the supply)."""
    catalog = get_catalog()
    po = catalog.pinout(board_id) or catalog.hub_pinout(board_id)
    if not po:
        raise HTTPException(404, f"No pinout for board '{board_id}'.")
    return po


def _check_board(req: RecommendRequest) -> None:
    board = req.constraints.board
    # "none": the user wants a circuit without a microcontroller.
    if board and board not in ("auto", "none") and board not in get_catalog().pinouts:
        raise HTTPException(422, f"Unknown board '{board}'.")
    if board == "auto":
        req.constraints.board = None


@app.post("/api/recommend", response_model=RecommendResponse)
def recommend(req: RecommendRequest, request: Request, response: Response):
    limiter.check(_client(request))
    _check_board(req)
    ticket, ctx, headers = _begin(request, "recommend", req.description, req.constraints, req.depth)
    try:
        resp = pipeline.recommend(req.description, req.constraints, depth=req.depth)
    except Exception as e:  # keep the UI informative instead of a bare 500
        log.exception("recommend failed")
        usage.finish(ticket, failed=True)
        runs.run(ctx, "failed")
        raise HTTPException(502, GENERATION_FAILED) from e
    usage.finish(ticket, resp.meta.est_cost_usd)
    runs.run(ctx, "done", resp.model_dump(mode="json", by_alias=True))
    _log_result("recommend", resp, len(req.description))
    response.headers.update(headers)
    return resp


def _sse(event: dict) -> str:
    return "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"


def _event_stream(events, kind: str, ticket: Ticket, ctx: dict, headers: dict, chars: int = 0,
                  named: bool = False) -> StreamingResponse:
    """Server-Sent Events: `progress` per graph node, then `result`, `interrupt` (paused for the user)
    or `error`. Headers are sent before the graph runs, so failures arrive as an `error` event. When the
    stream ends (or the visitor leaves), the plan's slot is freed; a failed plan is given back."""
    def gen():
        cost, failed = 0.0, False
        try:
            for ev in events:
                if ev["type"] in ("result", "done"):
                    resp = RecommendResponse.model_validate(ev["data"])
                    _log_result(kind, resp, chars)
                    cost = resp.meta.est_cost_usd
                    runs.run(ctx, "done", ev["data"])
                elif ev["type"] == "interrupt":
                    log.info("%s paused for approval: stage=%s", kind, ev.get("stage"))
                    if ev.get("thread_id"):
                        _pause(ev["thread_id"], ctx)
                yield (f"event: {ev['type']}\n" if named else "") + _sse(ev)
        except Exception:
            log.exception("%s stream failed", kind)
            failed = True
            runs.run(ctx, "failed")
            yield ("event: error\n" if named else "") + _sse({"type": "error", "code": "generation_failed",
                                                              "message": GENERATION_FAILED})
        finally:
            usage.finish(ticket, cost, failed)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", **headers})


@app.post("/api/recommend/stream")
def recommend_stream(req: RecommendRequest, request: Request, format: Literal["nodes", "desk"] = "nodes"):
    """Same as /api/recommend, streamed. The page shows the progress live in its log panel."""
    limiter.check(_client(request))
    _check_board(req)
    ticket, ctx, headers = _begin(request, "recommend", req.description, req.constraints, req.depth)
    events = pipeline.recommend_events(req.description, req.constraints, depth=req.depth, snapshots=format == "desk")
    if format == "desk":
        from app.desk_stream import desk_events
        events = desk_events(events)
    return _event_stream(events, "recommend", ticket, ctx, headers, len(req.description), named=format == "desk")


@app.post("/api/plan")
def plan(req: PlanRequest, request: Request, format: Literal["nodes", "desk"] = "nodes"):
    """Step by step: streams like /api/recommend/stream, but pauses at each step in `approve` with an
    `interrupt` event that carries a `thread_id`. Continue with POST /api/plan/{thread_id}/resume."""
    limiter.check(_client(request))
    _check_board(req)
    ticket, ctx, headers = _begin(request, "plan", req.description, req.constraints, req.depth, req.approve)
    desk = format == "desk"
    events = pipeline.plan_events(req.description, req.constraints, req.approve, depth=req.depth, snapshots=desk)
    if desk:
        from app.desk_stream import desk_events
        events = desk_events(events)
    return _event_stream(events, "plan", ticket, ctx, headers, len(req.description), named=desk)


@app.post("/api/plan/{thread_id}/resume")
def plan_resume(thread_id: str, req: ResumeRequest, request: Request, format: Literal["nodes", "desk"] = "nodes"):
    limiter.check(_client(request))
    if thread_id not in pipeline.THREADS:
        raise HTTPException(404, "This plan has expired or does not exist: start it again.")
    if thread_id in pipeline.THREADS.running:
        raise HTTPException(409, "This plan is already running: wait for its result.")
    # A resume goes on with a plan already counted; it only needs a free slot.
    paused = PAUSED.pop(thread_id, None) or {"visitor": usage.visitor(request).key, "kind": "plan",
                                             "started": time.monotonic()}
    ticket, ctx, headers = _begin(request, "plan", ctx=paused)
    desk = format == "desk"
    events = pipeline.resume_events(thread_id, req.spec, bom=req.bom, snapshots=desk)
    if desk:
        from app.desk_stream import desk_events
        events = desk_events(events, resumed=True)
    return _event_stream(events, "plan", ticket, ctx, headers, named=desk)


@app.post("/api/wiring", response_model=RecommendResponse)
def wiring(req: WiringRequest, request: Request, response: Response):
    limiter.check(_client(request))
    ticket, ctx, headers = _begin(request, "wiring", constraints=req.constraints, depth=req.depth)
    try:
        resp = pipeline.replan_wiring(req.bom, req.constraints, depth=req.depth)
    except Exception as e:
        log.exception("wiring failed")
        usage.finish(ticket, failed=True)
        runs.run(ctx, "failed")
        raise HTTPException(502, GENERATION_FAILED) from e
    usage.finish(ticket, resp.meta.est_cost_usd)
    runs.run(ctx, "done", resp.model_dump(mode="json", by_alias=True))
    _log_result("wiring", resp)
    response.headers.update(headers)
    return resp


@app.get("/api/usage")
def usage_info(request: Request, response: Response):
    """What the page shows by the send button: plans left today (null = no limit), demo-only mode, and
    whether plans are kept (the privacy line)."""
    v = usage.visitor(request)
    if v.cookie:
        response.headers["Set-Cookie"] = _cookie(request, v.cookie)
    return {"plans_left": usage.plans_left(v), "limit": usage.limits.per_visitor or None,
            "demo_only": usage.demo_only, "collect": runs.enabled}


class FeedbackRequest(BaseModel):
    run_id: str = Field(min_length=1, max_length=40)
    vote: Literal["up", "down"]
    comment: str = Field("", max_length=1000)


@app.post("/api/feedback", status_code=204)
def feedback(req: FeedbackRequest, request: Request):
    """👍/👎 and an optional comment on a finished plan; only the visitor who ran it may rate it."""
    limiter.check(_client(request))
    if not runs.enabled:
        raise HTTPException(404, "Feedback is not collected on this site.")
    if not runs.feedback(req.run_id, usage.visitor(request).key, req.vote, req.comment.strip()):
        raise HTTPException(404, "No such plan for this visitor.")
    return Response(status_code=204)


@app.post("/api/validate", response_model=dict[str, ValidationResult])
def validate(req: ValidateRequest):
    if not req.bom and not req.wiring:
        raise HTTPException(422, "Send a bom, a wiring, or both.")
    out = {}
    if req.bom:
        out["bom"] = validate_bom(req.bom, constraints=req.constraints)
    if req.wiring:
        if not req.bom:
            raise HTTPException(422, "Wiring validation needs the BOM it refers to.")
        out["wiring"] = validate_wiring(req.bom, req.wiring, constraints=req.constraints)
    return out


@app.post("/api/export/{fmt}")
def export(fmt: Literal["markdown", "json", "wokwi"], resp: RecommendResponse, device: str | None = None):
    if fmt == "markdown":
        return PlainTextResponse(to_markdown(resp), media_type="text/markdown; charset=utf-8",
                                 headers={"Content-Disposition": 'attachment; filename="wirewise.md"'})
    if fmt == "json":
        return PlainTextResponse(to_json(resp), media_type="application/json",
                                 headers={"Content-Disposition": 'attachment; filename="wirewise.json"'})
    out = to_wokwi(resp, device)
    return PlainTextResponse(json.dumps(out.diagram, indent=2), media_type="application/json", headers={
        "Content-Disposition": 'attachment; filename="diagram.json"',
        "X-Wokwi-Skipped": ",".join(out.skipped_parts),
        "X-Wokwi-Dropped": str(out.skipped_connections),
    })
