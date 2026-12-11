"""The public site's limits and its data collection (PLAN.md "Go live").

- Visitor: a random id in a signed cookie, plus a salted hash of the IP address (no raw address is
  stored). Both are counted, so clearing cookies does not reset the day and people behind one router
  still get their own plans (the per-IP cap is larger).
- Limits, all off unless set: PLANS_PER_VISITOR_PER_DAY, PLANS_PER_IP_PER_DAY, DAILY_BUDGET_USD,
  MAX_CONCURRENT_PLANS. A plan counts when it starts; a resume does not; a failed plan is given back.
  The day ends at midnight in Istanbul. Counters live in USAGE_FILE so a restart keeps them.
- Runs: with COLLECT_RUNS=1 each plan (description, settings, spec answers, parts, wiring, checks,
  rounds, time, cost, hashed visitor) and each 👍/👎 is appended to RUNS_FILE as one JSON line.
- Visitor address: TRUST_PROXY decides which address is the visitor's (see `client_ip`).
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import os
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Request

log = logging.getLogger("wirewise.usage")

# Turkey keeps UTC+3 all year (no daylight saving since 2016): no tz database needed.
ISTANBUL = timezone(timedelta(hours=3))
COOKIE = "ww_vid"
COOKIE_MAX_AGE = 400 * 24 * 3600


def _env_int(name: str, default: int = 0) -> int:
    try:
        return int(os.getenv(name, "") or default)
    except ValueError:
        return default


def _env_float(name: str, default: float = 0.0) -> float:
    try:
        return float(os.getenv(name, "") or default)
    except ValueError:
        return default


def data_dir() -> Path:
    """Where the site keeps its files: DATA_DIR, else /data in the container, else ./data."""
    if os.getenv("DATA_DIR"):
        return Path(os.environ["DATA_DIR"])
    return Path("/data") if Path("/data").is_dir() else Path("data")


# --- visitor address --------------------------------------------------------------------------------

# Cloudflare's published edge ranges (https://www.cloudflare.com/ips/). Only a request that reached the
# platform from one of these may name the visitor in CF-Connecting-IP; anyone else could forge it.
CLOUDFLARE_RANGES = [ipaddress.ip_network(n) for n in (
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22", "141.101.64.0/18",
    "108.162.192.0/18", "190.93.240.0/20", "188.114.96.0/20", "197.234.240.0/22", "198.41.128.0/17",
    "162.158.0.0/15", "104.16.0.0/13", "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22",
    "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32", "2405:b500::/32", "2405:8100::/32",
    "2a06:98c0::/29", "2c0f:f248::/32",
)]


def _ip(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(text.strip().strip("[]"))
    except ValueError:
        return None


def is_cloudflare(address: str) -> bool:
    ip = _ip(address)
    return ip is not None and any(ip in net for net in CLOUDFLARE_RANGES)


def client_ip(request: Request) -> str:
    """The visitor's address. TRUST_PROXY:
    - empty: the socket's peer (no proxy in front, or local development);
    - `platform`: the hosting platform's proxy appends the address that reached it to X-Forwarded-For;
      the entry TRUSTED_PROXY_HOPS (default 1) from the right is taken, never the client-written left side;
    - `cloudflare`: as `platform`, and when that address is a Cloudflare edge, CF-Connecting-IP.
    """
    peer = request.client.host if request.client else "unknown"
    mode = os.getenv("TRUST_PROXY", "").strip().lower()
    if mode not in ("platform", "cloudflare"):
        return peer
    hops = max(1, _env_int("TRUSTED_PROXY_HOPS", 1))
    chain = [x.strip() for x in request.headers.get("x-forwarded-for", "").split(",") if x.strip()]
    if len(chain) < hops:
        return peer
    edge = chain[-hops]
    if _ip(edge) is None:
        return peer
    if mode == "cloudflare" and is_cloudflare(edge):
        cf = request.headers.get("cf-connecting-ip", "")
        if _ip(cf) is not None:
            return cf.strip()
    return edge


# --- limits -----------------------------------------------------------------------------------------

@dataclass
class Limits:
    per_visitor: int = 0  # plans a day per visitor (cookie); 0 = no limit
    per_ip: int = 0  # plans a day per address; 0 = no limit
    daily_budget_usd: float = 0.0  # model cost a day for the whole site; 0 = no limit
    max_concurrent: int = 0  # plans running at once; 0 = no limit

    @classmethod
    def from_env(cls) -> Limits:
        per_visitor = _env_int("PLANS_PER_VISITOR_PER_DAY")
        return cls(per_visitor=per_visitor,
                   per_ip=_env_int("PLANS_PER_IP_PER_DAY", per_visitor * 4),
                   daily_budget_usd=_env_float("DAILY_BUDGET_USD"),
                   max_concurrent=_env_int("MAX_CONCURRENT_PLANS"))


class LimitReached(Exception):
    """A plan may not start. `code`: visitor_limit, daily_budget, busy or demo_only."""

    MESSAGES = {
        "visitor_limit": "You have used today's plans. Come back tomorrow, or watch the demo.",
        "daily_budget": "The site has used today's model budget. Come back tomorrow, or watch the demo.",
        "busy": "Too many plans are running right now: try again in a minute.",
        "demo_only": "This site now plays the recorded demo only.",
    }

    def __init__(self, code: str):
        super().__init__(self.MESSAGES[code])
        self.code = code


@dataclass
class Visitor:
    id: str  # random id from the signed cookie
    ip_hash: str  # salted hash of the address, rotating daily
    cookie: str | None = None  # a new signed cookie to set, when the visitor had none (or a forged one)

    @property
    def key(self) -> str:
        """What a run is stored under: the cookie id, hashed again so the log does not hold the cookie."""
        return hashlib.sha256(self.id.encode()).hexdigest()[:16]


@dataclass
class Ticket:
    """One started plan: given back on failure, its slot freed when its stream ends or pauses."""
    visitor: Visitor
    counted: bool
    run_id: str
    running: bool = True


@dataclass
class _Day:
    day: str
    visitors: dict[str, int] = field(default_factory=dict)
    ips: dict[str, int] = field(default_factory=dict)
    cost_usd: float = 0.0


class Usage:
    def __init__(self, limits: Limits | None = None, path: Path | None = None, secret: str | None = None,
                 demo_only: bool | None = None):
        self.limits = limits or Limits.from_env()
        self.path = path
        self.demo_only = demo_only if demo_only is not None else os.getenv("DEMO_ONLY", "") == "1"
        secret = secret or os.getenv("VISITOR_SECRET", "")
        if not secret:
            secret = secrets.token_hex(32)
            if self.limits.per_visitor:
                log.warning("VISITOR_SECRET is not set: visitor cookies change on every restart")
        self._secret = secret.encode()
        self._lock = threading.Lock()
        self.running = 0
        self._state = self._load()

    @classmethod
    def from_env(cls) -> Usage:
        limits = Limits.from_env()
        # Counters are kept on disk only when a limit uses them (a local run writes nothing).
        active = limits.per_visitor or limits.per_ip or limits.daily_budget_usd
        path = Path(os.getenv("USAGE_FILE", "") or data_dir() / "usage.json") if active else None
        return cls(limits=limits, path=path)

    # --- persistence ---------------------------------------------------------------------------
    @staticmethod
    def today() -> str:
        return datetime.now(ISTANBUL).date().isoformat()

    def _load(self) -> _Day:
        if self.path and self.path.is_file():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if data.get("day") == self.today():
                    return _Day(day=data["day"], visitors=dict(data.get("visitors", {})),
                                ips=dict(data.get("ips", {})), cost_usd=float(data.get("cost_usd", 0.0)))
            except (OSError, ValueError, TypeError):
                log.warning("usage file unreadable, starting the day from zero")
        return _Day(day=self.today())

    def _save(self) -> None:
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._state.__dict__), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            log.exception("could not save usage counters")

    def _roll(self) -> None:
        if self._state.day != self.today():
            self._state = _Day(day=self.today())

    # --- visitors ------------------------------------------------------------------------------
    def _sign(self, vid: str) -> str:
        return hmac.new(self._secret, vid.encode(), hashlib.sha256).hexdigest()[:24]

    def visitor(self, request: Request) -> Visitor:
        raw = request.cookies.get(COOKIE, "")
        vid, _, sig = raw.partition(".")
        cookie = None
        if not (vid and sig and hmac.compare_digest(sig, self._sign(vid))):
            vid = secrets.token_urlsafe(12)
            cookie = f"{vid}.{self._sign(vid)}"
        salt = self._secret + self.today().encode()
        ip_hash = hmac.new(salt, client_ip(request).encode(), hashlib.sha256).hexdigest()[:16]
        return Visitor(id=vid, ip_hash=ip_hash, cookie=cookie)

    def plans_left(self, v: Visitor) -> int | None:
        if not self.limits.per_visitor:
            return None
        with self._lock:
            self._roll()
            left = self.limits.per_visitor - self._state.visitors.get(v.id, 0)
            if self.limits.per_ip:
                left = min(left, self.limits.per_ip - self._state.ips.get(v.ip_hash, 0))
            return max(0, left)

    # --- plans ---------------------------------------------------------------------------------
    def start(self, v: Visitor, count: bool = True) -> Ticket:
        """A plan wants to start (count=True) or a paused one goes on (count=False: a slot only)."""
        if self.demo_only:
            raise LimitReached("demo_only")
        with self._lock:
            self._roll()
            s, lim = self._state, self.limits
            if lim.max_concurrent and self.running >= lim.max_concurrent:
                raise LimitReached("busy")
            if count:
                if lim.daily_budget_usd and s.cost_usd >= lim.daily_budget_usd:
                    raise LimitReached("daily_budget")
                if (lim.per_visitor and s.visitors.get(v.id, 0) >= lim.per_visitor) or \
                        (lim.per_ip and s.ips.get(v.ip_hash, 0) >= lim.per_ip):
                    raise LimitReached("visitor_limit")
                s.visitors[v.id] = s.visitors.get(v.id, 0) + 1
                s.ips[v.ip_hash] = s.ips.get(v.ip_hash, 0) + 1
                self._save()
            self.running += 1
        return Ticket(visitor=v, counted=count, run_id=secrets.token_hex(8))

    def finish(self, ticket: Ticket, cost_usd: float = 0.0, failed: bool = False) -> None:
        """The stream ended (done, error, or paused for the user). A failed plan is given back."""
        with self._lock:
            if ticket.running:
                ticket.running = False
                self.running = max(0, self.running - 1)
            self._roll()
            s = self._state
            s.cost_usd += max(0.0, cost_usd)
            if failed and ticket.counted:
                ticket.counted = False
                v = ticket.visitor
                s.visitors[v.id] = max(0, s.visitors.get(v.id, 0) - 1)
                s.ips[v.ip_hash] = max(0, s.ips.get(v.ip_hash, 0) - 1)
            self._save()

    @property
    def cost_today(self) -> float:
        with self._lock:
            self._roll()
            return self._state.cost_usd


# --- run collection -----------------------------------------------------------------------------

class RunLog:
    """Append-only JSON lines: one `run` per finished or failed plan, one `feedback` per vote."""

    def __init__(self, path: Path | None):
        self.path = path
        self._lock = threading.Lock()
        # run id -> visitor key: only the visitor who ran a plan may rate it (kept for the process's life).
        self._owners: dict[str, str] = {}

    @classmethod
    def from_env(cls) -> RunLog:
        if os.getenv("COLLECT_RUNS", "") != "1":
            return cls(None)
        return cls(Path(os.getenv("RUNS_FILE", "") or data_dir() / "runs.jsonl"))

    @property
    def enabled(self) -> bool:
        return self.path is not None

    def _append(self, record: dict) -> None:
        if not self.path:
            return
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
            except OSError:
                log.exception("could not write the run log")

    def run(self, ctx: dict, status: str, result: dict | None = None) -> None:
        """ctx: run_id, visitor, kind, description, constraints, depth, approve, started (monotonic)."""
        self._owners[ctx["run_id"]] = ctx["visitor"]
        if not self.path:
            return
        record = {
            "type": "run", "run_id": ctx["run_id"], "time": datetime.now(ISTANBUL).isoformat(timespec="seconds"),
            "visitor": ctx["visitor"], "kind": ctx["kind"], "status": status,
            "description": ctx.get("description", ""), "constraints": ctx.get("constraints"),
            "depth": ctx.get("depth"), "approve": ctx.get("approve", []),
            "seconds": round(time.monotonic() - ctx.get("started", time.monotonic()), 1),
        }
        if result:
            meta = result.get("meta") or {}
            record.update({
                "spec": result.get("spec"), "bom": result.get("bom"), "wiring": result.get("wiring"),
                "validation": {k: {lvl: [i.get("code") for i in v.get(lvl, [])] for lvl in ("errors", "warnings", "info")}
                               for k, v in (result.get("validation") or {}).items()},
                "repair_rounds": {k: s.get("repair_rounds", 0) for k, s in (meta.get("steps") or {}).items()},
                "models": sorted({s.get("model", "") for s in (meta.get("steps") or {}).values()} - {""}),
                "cost_usd": meta.get("est_cost_usd", 0.0),
            })
        self._append(record)

    def feedback(self, run_id: str, visitor: str, vote: str, comment: str) -> bool:
        if self._owners.get(run_id) != visitor:
            return False
        self._append({"type": "feedback", "run_id": run_id, "time": datetime.now(ISTANBUL).isoformat(timespec="seconds"),
                      "visitor": visitor, "vote": vote, "comment": comment})
        return True
