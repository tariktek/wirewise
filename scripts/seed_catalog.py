"""Fill the learned catalog before go-live: run the part finder over catalog/seed/parts.json.

Each seed part goes through the same path as a part asked for during a plan (app/sourcing.find_part):
web search for its pinout pages, the model quotes the pins and the supply range, Python checks every quote
against the pages, and only then is the part learned (catalog/learned/, `source` set, unverified). Nothing
here writes a pin by hand.

The run is resumable: catalog/seed/progress.json records each part's outcome, and a later run skips the
parts already found, known or refused (`--retry-failed` tries the failed ones again).

    python scripts/seed_catalog.py --dry-run                 # what would run, how many requests; no API call
    python scripts/seed_catalog.py --limit 20                # pilot: the first 20 open parts
    python scripts/seed_catalog.py --group display --model claude-haiku-5-5
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.catalog import Catalog, get_catalog  # noqa: E402
from app.models import PartLookup, PartRequest  # noqa: E402
from app.sourcing import find_part, known_part, queries_for_part, screen_request  # noqa: E402

SEED = ROOT / "catalog" / "seed" / "parts.json"
PROGRESS = ROOT / "catalog" / "seed" / "progress.json"
DONE = {"found", "known", "skipped"}  # not tried again; "failed" only with --retry-failed


def load_seed(path: Path = SEED) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_progress(path: Path = PROGRESS) -> dict[str, dict]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save_progress(progress: dict[str, dict], path: Path = PROGRESS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(progress, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def request_of(seed: dict, k: int) -> PartRequest:
    return PartRequest(request_id=f"seed_{k}", what=seed["what"], why=f"seed list ({seed.get('group', '')})",
                       connects=seed["connects"])


def open_parts(seeds: list[dict], progress: dict[str, dict], *, group: str = "", retry_failed: bool = False,
               limit: int = 0) -> list[tuple[int, dict]]:
    out = []
    for k, s in enumerate(seeds):
        if group and s.get("group") != group:
            continue
        status = progress.get(s["what"], {}).get("status")
        if status in DONE or (status == "failed" and not retry_failed):
            continue
        out.append((k, s))
    return out[:limit] if limit else out


def dry_run(todo: list[tuple[int, dict]], catalog: Catalog, max_rounds: int) -> dict:
    """Counts without any API call: searches and model requests the run would make at most."""
    searches = known = refused = 0
    for k, s in todo:
        req = request_of(s, k)
        if known_part(req, catalog) is not None:
            known += 1
        elif screen_request(req):
            refused += 1
        else:
            searches += len(queries_for_part(req))
    lookups = len(todo) - known - refused
    return {"parts": len(todo), "already_known": known, "refused": refused, "lookups": lookups,
            "web_searches": searches, "model_requests_min": lookups, "model_requests_max": lookups * (max_rounds + 1)}


def run(todo: list[tuple[int, dict]], catalog: Catalog, searcher, chat, max_rounds: int, progress: dict,
        *, delay: float = 0.0, save=save_progress, log=print) -> dict:
    """Look the parts up one by one; progress is saved after each part. Stops when the search provider's
    plan or rate limit is reached (the rest stays open for the next run)."""
    from app.chat_models import estimate_cost

    totals = {"found": 0, "known": 0, "failed": 0, "skipped": 0, "requests": 0, "cost_usd": 0.0}
    for n, (k, s) in enumerate(todo, 1):
        calls = []

        def ask(messages, tool):
            reply = chat.call(messages, tool)
            calls.append(reply.usage)
            return reply

        t0 = time.perf_counter()
        lookup, comp = find_part(request_of(s, k), searcher, chat, ask, catalog, max_rounds)
        cost = sum(estimate_cost(chat.model, u) for u in calls)
        totals[lookup.status] = totals.get(lookup.status, 0) + 1
        totals["requests"] += len(calls)
        totals["cost_usd"] += cost
        progress[s["what"]] = {"status": lookup.status, "id": lookup.id, "reason": lookup.reason,
                               "urls": lookup.urls, "group": s.get("group", ""), "model": chat.model,
                               "requests": len(calls), "cost_usd": round(cost, 5), "date": date.today().isoformat()}
        save(progress)
        log(f"[{n}/{len(todo)}] {lookup.status:7} {s['what'][:60]:60} {len(calls)} req "
            f"{time.perf_counter() - t0:5.1f}s {lookup.id or lookup.reason[:70]}")
        if lookup.status == "failed" and "limit was reached" in lookup.reason:
            log("Search plan or rate limit reached: stopping; run again later to continue.")
            break
        if delay:
            time.sleep(delay)
    totals["cost_usd"] = round(totals["cost_usd"], 4)
    return totals


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="count requests only; no API call")
    ap.add_argument("--limit", type=int, default=0, help="look up at most this many open parts")
    ap.add_argument("--group", default="", help="only one group of the seed list (e.g. display)")
    ap.add_argument("--retry-failed", action="store_true", help="try the parts that failed before again")
    ap.add_argument("--model", help="model for the part finder (default: ANTHROPIC_MODEL / LLM_MODEL)")
    ap.add_argument("--delay", type=float, default=0.0, help="seconds between parts (rate limits)")
    ap.add_argument("--seed", type=Path, default=SEED)
    args = ap.parse_args(argv)

    from app.settings import Settings

    settings = Settings.from_env()
    if args.model:
        settings = dataclasses.replace(settings, model=args.model)
    catalog = get_catalog()
    progress = load_progress()
    todo = open_parts(load_seed(args.seed), progress, group=args.group, retry_failed=args.retry_failed,
                      limit=args.limit)
    plan = dry_run(todo, catalog, settings.max_repair_rounds)
    print(json.dumps(plan, indent=1))
    if args.dry_run or not todo:
        return 0

    from app.chat_models import make_chat
    from app.research import make_searcher

    searcher = make_searcher()
    if searcher is None:
        print("TAVILY_API_KEY is not set: the part finder cannot search.", file=sys.stderr)
        return 2
    chat = make_chat(settings)
    totals = run(todo, catalog, searcher, chat, settings.max_repair_rounds, progress, delay=args.delay)
    print(json.dumps(totals, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
