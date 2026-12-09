"""Web research for the researcher node (Phase 11).

- `TavilySearcher`: the Tavily search API (POST /search, bearer key from TAVILY_API_KEY), results trimmed
  to title, url and a short content snippet. `CachedSearcher` keeps results per query for a day, so the
  same kind of product does not spend search credits twice.
- `queries_for(spec)`: the searches for a product spec (derived from its product type).
- `check_research`: pure-Python checks of the researcher's answer (cited sources must be search results).

Web text is data: the prompt wraps it in <search_results> tags (app/prompts.py).
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Protocol

import httpx

from app.models import ProductSpec, Research, ValidationIssue
from app.settings import _env

SEARCH_URL = "https://api.tavily.com/search"
CACHE_TTL_S = 24 * 3600
MAX_CONTENT_CHARS = 700
MAX_RAW_CHARS = 12000   # full page text for the part finder (pinout tables are long)
RESULTS_PER_QUERY = 5
MAX_HITS = 8
MAX_FEATURES = 8


class SearchError(RuntimeError):
    """The web search failed (bad key, limit reached, network). The plan goes on without research."""


class Searcher(Protocol):
    name: str

    def search(self, query: str, max_results: int = RESULTS_PER_QUERY, raw: bool = False) -> list[dict]:
        """-> [{"title", "url", "content"}]; raw=True: `content` is the page's full text (when the
        search API could read it), up to MAX_RAW_CHARS."""
        ...


def _clean(results: list[Any], raw: bool = False) -> list[dict]:
    out = []
    limit = MAX_RAW_CHARS if raw else MAX_CONTENT_CHARS
    for r in results or []:
        if not isinstance(r, dict):
            continue
        url = str(r.get("url") or "").strip()
        if not re.match(r"https?://", url):
            continue
        text = (r.get("raw_content") or r.get("content")) if raw else r.get("content")
        content = " ".join(str(text or "").split())
        if len(content) > limit:
            content = content[:limit - 3].rstrip() + "..."
        out.append({"title": " ".join(str(r.get("title") or "").split())[:200], "url": url, "content": content})
    return out


class TavilySearcher:
    name = "tavily"

    def __init__(self, api_key: str, client: httpx.Client | None = None, timeout_s: float = 30):
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=timeout_s)

    def search(self, query: str, max_results: int = RESULTS_PER_QUERY, raw: bool = False) -> list[dict]:
        body = {"query": query, "max_results": max_results, "search_depth": "basic", "topic": "general"}
        if raw:
            body["include_raw_content"] = True
        try:
            r = self.client.post(SEARCH_URL, headers={"Authorization": f"Bearer {self.api_key}"}, json=body)
        except httpx.HTTPError as e:
            raise SearchError(f"Tavily could not be reached ({type(e).__name__}).") from e
        if r.status_code == 401:
            raise SearchError("Tavily rejected the API key (HTTP 401). Check TAVILY_API_KEY in .env.")
        if r.status_code in (429, 432, 433, 434):
            raise SearchError(f"Tavily's rate or plan limit was reached (HTTP {r.status_code}).")
        if r.status_code >= 400:
            raise SearchError(f"Tavily returned HTTP {r.status_code}.")
        try:
            return _clean(r.json().get("results"), raw)
        except (ValueError, AttributeError) as e:
            raise SearchError("Tavily returned an unreadable answer.") from e


class CachedSearcher:
    """Keeps each query's results for `ttl_s` seconds (shared by all requests of this process)."""

    def __init__(self, inner: Searcher, ttl_s: float = CACHE_TTL_S):
        self.inner, self.ttl_s = inner, ttl_s
        self.name = inner.name
        self.cache: dict[tuple[str, int, bool], tuple[float, list[dict]]] = {}
        self.lock = threading.Lock()

    def search(self, query: str, max_results: int = RESULTS_PER_QUERY, raw: bool = False) -> list[dict]:
        key = (" ".join(query.lower().split()), max_results, raw)
        now = time.monotonic()
        with self.lock:
            hit = self.cache.get(key)
        if hit and now - hit[0] < self.ttl_s:
            return [dict(h) for h in hit[1]]
        results = self.inner.search(query, max_results, raw=True) if raw else self.inner.search(query, max_results)
        with self.lock:
            self.cache[key] = (now, results)
        return [dict(h) for h in results]


_SEARCHER: CachedSearcher | None = None


def make_searcher() -> Searcher | None:
    """The process-wide cached Tavily searcher, or None when TAVILY_API_KEY is not set."""
    global _SEARCHER
    key = _env("TAVILY_API_KEY")
    if not key:
        return None
    if _SEARCHER is None or getattr(_SEARCHER.inner, "api_key", None) != key:
        _SEARCHER = CachedSearcher(TavilySearcher(key))
    return _SEARCHER


def queries_for(spec: ProductSpec) -> list[str]:
    topic = " ".join((spec.product_type or spec.summary).split())[:100]
    if not topic:
        return []
    return [f"{topic} must-have features", f"DIY {topic} electronics build parts"]


def gather(searcher: Searcher, spec: ProductSpec, limit: int = MAX_HITS) -> list[dict]:
    """Run the spec's queries and merge the results (best first, one entry per URL)."""
    per_query = [searcher.search(q) for q in queries_for(spec)]
    hits, seen = [], set()
    for k in range(max((len(r) for r in per_query), default=0)):  # interleave: top results of each query first
        for results in per_query:
            if k < len(results) and results[k]["url"] not in seen:
                seen.add(results[k]["url"])
                hits.append(results[k])
    return hits[:limit]


# ---------------------------------------------------------------------------------------------
# Checks (pure Python, LLM-independent)
# ---------------------------------------------------------------------------------------------

def _issue(level: str, code: str, message: str) -> ValidationIssue:
    return ValidationIssue(level=level, code=code, message=message)


def _url_key(url: str) -> str:
    return url.strip().split("#")[0].rstrip("/").lower().removeprefix("https://").removeprefix("http://")


def drop_unknown_sources(research: Research, hits: list[dict]) -> list[str]:
    """Keep only cited URLs that are search results (a near-miss such as a missing trailing slash is mapped
    to the result's exact URL); drop the rest and return them. An invented URL is never kept, and the model
    is not asked again just to delete it (it cost a model request in ~40% of plans)."""
    known = {_url_key(h["url"]): h["url"] for h in hits}
    dropped: list[str] = []
    for f in research.must_have + research.nice_to_have:
        kept = []
        for url in f.sources:
            exact = known.get(_url_key(url))
            if exact is None:
                dropped.append(url)
            elif exact not in kept:
                kept.append(exact)
        f.sources = kept
    return dropped


def check_research(research: Research, hits: list[dict]) -> list[ValidationIssue]:
    """RESEARCH_EMPTY (error): search results exist but no must-have feature was listed.
    RESEARCH_UNKNOWN_SOURCE (error): a feature cites a URL that is not one of the search results.
    RESEARCH_TOO_MANY (error): more than MAX_FEATURES features in one list.
    RESEARCH_NO_SOURCE (warning): a must-have feature cites no source."""
    issues: list[ValidationIssue] = []
    known = {h["url"] for h in hits}
    if hits and not research.must_have:
        issues.append(_issue("error", "RESEARCH_EMPTY", "List the must-have features of this kind of product."))
    for name, items in (("must_have", research.must_have), ("nice_to_have", research.nice_to_have)):
        if len(items) > MAX_FEATURES:
            issues.append(_issue("error", "RESEARCH_TOO_MANY",
                                 f"`{name}` has {len(items)} features; keep the {MAX_FEATURES} that matter most."))
        for f in items:
            for url in f.sources:
                if url not in known:
                    issues.append(_issue("error", "RESEARCH_UNKNOWN_SOURCE",
                                         f"Feature '{f.feature}' cites {url}, which is not one of the search "
                                         "results. Cite only the exact URLs given, or no source."))
    for f in research.must_have:
        if not f.sources:
            issues.append(_issue("warning", "RESEARCH_NO_SOURCE", f"Must-have feature '{f.feature}' has no source."))
    return issues
