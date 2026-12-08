"""Wirewise evals (spec §12): run every scenario in cases.json through the pipeline and score it.

    python evals/run_evals.py --mode mock                      # baseline, no API calls
    python evals/run_evals.py --mode llm                       # model from .env
    python evals/run_evals.py --mode llm --model claude-haiku-5-5 --no-repair
    python evals/run_evals.py --mode all --delay 5             # mock + llm + hybrid; delay for free tiers
    python evals/run_evals.py --mode llm --depth both          # fast and detailed, side by side

Results go to evals/results/<date>_<mode>[_<model>][_norepair][_fast].json.
"""

from __future__ import annotations

import argparse
import os
import dataclasses
import datetime as dt
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import pipeline  # noqa: E402
from app.catalog import Catalog, get_catalog  # noqa: E402
from app.mock_llm import detect_lang  # noqa: E402
from app.models import Constraints, RecommendResponse  # noqa: E402
from app.wiring_validator import board_caps_reached  # noqa: E402

CASES = ROOT / "evals" / "cases.json"
RESULTS = ROOT / "evals" / "results"
MODES = ("mock", "llm", "hybrid")
DEPTHS = ("fast", "detailed")


# ---------------------------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------------------------

def check_case(case: dict, resp: RecommendResponse, catalog: Catalog) -> list[str]:
    """Return the failed checks of one scenario (empty list = pass)."""
    c = case.get("checks", {})
    failed: list[str] = []
    comps = resp.bom.components
    ids = {x.id for x in comps}
    board = next((x for x in comps if (comp := catalog.get(x.id)) and comp.category == "board"), None)

    if "board_one_of" in c and (board is None or board.id not in c["board_one_of"]):
        failed.append(f"board_one_of: got {board.id if board else 'no board'}")
    for group in c.get("must_include_any", []):
        if not ids & set(group):
            failed.append(f"must_include_any: none of {group}")
    banned = sorted(ids & set(c.get("must_not_include", [])))
    if banned:
        failed.append(f"must_not_include: {banned}")
    for step, key in (("bom", "max_bom_errors"), ("wiring", "max_wiring_errors")):
        n = len(resp.validation[step].errors)
        if key in c and n > c[key]:
            failed.append(f"{key}: {n} ({', '.join(sorted({i.code for i in resp.validation[step].errors}))})")
    for w in c.get("wiring_must_have", []):
        instances = [x.instance_id for x in comps if x.id == w["component"]]
        if not instances:
            continue  # whether the part is there is must_include_any's job
        want = {w["board_cap"]} if isinstance(w["board_cap"], str) else set(w["board_cap"])
        pins = [w["pin"]] if isinstance(w["pin"], str) else w["pin"]  # a list = any of these pins
        if not any(want & board_caps_reached(resp.bom, resp.wiring, iid, pin, catalog)
                   for iid in instances for pin in pins):
            failed.append(f"wiring_must_have: {w['component']}.{'/'.join(pins)} not on a board pin with {sorted(want)}")
    if len(resp.bom.clarifying_questions) < c.get("min_questions", 0):
        failed.append(f"min_questions: got {len(resp.bom.clarifying_questions)}")
    if c.get("safety_warning") and not resp.wiring.safety_warnings:
        failed.append("safety_warning: none given")
    lang = case.get("lang")
    if lang and resp.bom.project_summary and detect_lang(resp.bom.project_summary) != lang:
        failed.append(f"lang: summary is not in '{lang}'")
    return failed


# ---------------------------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------------------------

def run_case(case: dict, generator: Any, catalog: Catalog, depth: str = "detailed") -> dict:
    rec: dict[str, Any] = {"id": case["id"], "lang": case.get("lang", "")}
    t0 = time.perf_counter()
    try:
        resp = pipeline.recommend(case["description"], Constraints(**case.get("constraints", {})),
                                  generator=generator, catalog=catalog, depth=depth)
    except Exception as e:  # an eval run keeps going and reports the failure
        rec.update(passed=False, first_try=False, failed_checks=[f"exception: {type(e).__name__}: {e}"],
                   latency_ms=int((time.perf_counter() - t0) * 1000), cost_usd=0.0, has_board=False,
                   repair_rounds={}, initial_error_codes={}, bom_error_codes=[], wiring_error_codes=[],
                   wiring_warning_codes=[], tokens={}, calls=0)
        return rec
    failed = check_case(case, resp, catalog)
    steps = resp.meta.steps
    board = next((x.id for x in resp.bom.components if x.category == "board"), None)
    rec.update(
        passed=not failed,
        first_try=not failed and all(not s.initial_error_codes for s in steps.values()),
        failed_checks=failed,
        board=board,
        has_board=board is not None,
        bom_ids=[x.id for x in resp.bom.components],
        repair_rounds={k: s.repair_rounds for k, s in steps.items()},
        calls=sum(s.calls for s in steps.values()),
        review_verdicts={k: r.skipped or r.verdict for k, r in resp.reviews.items()},
        initial_error_codes={k: s.initial_error_codes for k, s in steps.items()},
        bom_error_codes=[i.code for i in resp.validation["bom"].errors],
        wiring_error_codes=[i.code for i in resp.validation["wiring"].errors],
        wiring_warning_codes=[i.code for i in resp.validation["wiring"].warnings],
        tokens={f: sum(getattr(s, f) for s in steps.values())
                for f in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")},
        latency_ms=resp.meta.total_latency_ms,
        cost_usd=resp.meta.est_cost_usd,
    )
    return rec


def summarize(records: list[dict]) -> dict:
    n = len(records) or 1
    with_board = [r for r in records if r.get("has_board")]
    initial = Counter(c for r in records for codes in r.get("initial_error_codes", {}).values() for c in codes)
    final = Counter(c for r in records for c in r.get("bom_error_codes", []) + r.get("wiring_error_codes", []))
    return {
        "cases": len(records),
        "passed": sum(r["passed"] for r in records),
        "pass_rate": round(sum(r["passed"] for r in records) / n, 3),
        "first_try_pass_rate": round(sum(r["first_try"] for r in records) / n, 3),
        "wiring_valid_rate": round(sum(not r["wiring_error_codes"] for r in with_board) / (len(with_board) or 1), 3),
        "avg_repair_rounds": round(sum(sum(r.get("repair_rounds", {}).values()) for r in records) / n, 2),
        "avg_calls": round(sum(r.get("calls", 0) for r in records) / n, 2),
        "top_initial_error_codes": initial.most_common(8),
        "top_final_error_codes": final.most_common(8),
        "total_cost_usd": round(sum(r["cost_usd"] for r in records), 4),
        "avg_cost_usd": round(sum(r["cost_usd"] for r in records) / n, 5),
        "avg_latency_ms": int(sum(r["latency_ms"] for r in records) / n),
        "tokens": {f: sum(r.get("tokens", {}).get(f, 0) for r in records)
                   for f in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")},
    }


def make_generator(mode: str, settings: pipeline.Settings, catalog: Catalog, review: bool = True) -> Any:
    if mode == "mock":
        return pipeline.MockGenerator(catalog)
    generator = pipeline.get_generator(mode, settings=settings, catalog=catalog)
    if not review:
        generator.review_llm = None
    return generator


def run_mode(mode: str, cases: list[dict], settings: pipeline.Settings, catalog: Catalog,
             delay: float = 0.0, verbose: bool = True, review: bool = True, depth: str = "detailed") -> dict:
    generator = make_generator(mode, settings, catalog, review)
    records = []
    for k, case in enumerate(cases):
        if k and delay and mode != "mock":
            time.sleep(delay)
        rec = run_case(case, generator, catalog, depth)
        records.append(rec)
        if verbose:
            rounds = "+".join(str(v) for v in rec.get("repair_rounds", {}).values()) or "-"
            why = "; ".join(rec["failed_checks"])[:110]
            print(f"  {'PASS' if rec['passed'] else 'FAIL'}  {case['id']:<26} rounds {rounds:<4} "
                  f"calls {rec.get('calls', 0):<2} {rec['latency_ms']:>6} ms  {why}", flush=True)
    model = "mock" if mode == "mock" else settings.model
    return {
        "mode": mode,
        "depth": depth,
        "provider": "mock" if mode == "mock" else settings.provider,
        "model": model,
        "max_repair_rounds": 0 if mode == "mock" else settings.max_repair_rounds,
        "date": dt.datetime.now().isoformat(timespec="seconds"),
        "summary": summarize(records),
        "results": records,
    }


def result_path(run: dict, no_repair: bool) -> Path:
    parts = [dt.date.today().isoformat(), run["mode"]]
    if run["mode"] != "mock":
        parts.append(re.sub(r"[^A-Za-z0-9.-]+", "-", run["model"]))
        if no_repair:
            parts.append("norepair")
    if run.get("depth") == "fast":
        parts.append("fast")
    return RESULTS / ("_".join(parts) + ".json")


def summary_table(runs: list[dict]) -> str:
    head = ("| Mode | Depth | Model | Repair | Pass | First try | Wiring valid | Avg rounds | Avg calls | Avg cost "
            "| Avg latency |\n|---|---|---|---|---|---|---|---|---|---|---|")
    rows = []
    for r in runs:
        s = r["summary"]
        rows.append(f"| {r['mode']} | {r.get('depth', 'detailed')} | {r['model']} | {r['max_repair_rounds']} | "
                    f"{s['passed']}/{s['cases']} ({s['pass_rate']:.0%}) | {s['first_try_pass_rate']:.0%} | "
                    f"{s['wiring_valid_rate']:.0%} | {s['avg_repair_rounds']} | {s.get('avg_calls', 0)} | "
                    f"${s['avg_cost_usd']:.4f} | {s['avg_latency_ms'] / 1000:.1f} s |")
    return "\n".join([head, *rows])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=[*MODES, "all"], default="mock")
    ap.add_argument("--model", help="override the model from .env (same provider)")
    ap.add_argument("--cases", type=Path, default=CASES)
    ap.add_argument("--only", help="comma-separated case ids")
    ap.add_argument("--no-repair", action="store_true", help="MAX_REPAIR_ROUNDS=0")
    ap.add_argument("--depth", choices=[*DEPTHS, "both"], default="detailed",
                    help="fast: no research and no reviewers; detailed: every node; both: one run each")
    ap.add_argument("--no-review", action="store_true", help="skip the LLM reviewers (fewer requests per case)")
    ap.add_argument("--no-research", action="store_true",
                    help="skip the web search (no Tavily credits: 2 searches per case otherwise)")
    ap.add_argument("--delay", type=float, default=0.0, help="seconds between LLM cases (free-tier rate limits)")
    ap.add_argument("--no-save", action="store_true")
    args = ap.parse_args(argv)

    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    if args.no_research:
        os.environ.pop("TAVILY_API_KEY", None)
    settings = pipeline.Settings.from_env()
    if args.model:
        settings = dataclasses.replace(settings, model=args.model)
    if args.no_repair:
        settings = dataclasses.replace(settings, max_repair_rounds=0)

    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in wanted]
    catalog = get_catalog()

    modes = list(MODES) if args.mode == "all" else [args.mode]
    depths = list(DEPTHS) if args.depth == "both" else [args.depth]
    runs = []
    for mode, depth in [(m, d) for m in modes for d in depths]:
        if mode != "mock" and not settings.has_api_key:
            print(f"[{mode}] skipped: no API key for provider '{settings.provider}' (see .env.example)")
            if args.mode != "all":
                return 1
            continue
        print(f"[{mode}/{depth}] {len(cases)} cases, model {'mock' if mode == 'mock' else settings.model}")
        run = run_mode(mode, cases, settings, catalog, delay=args.delay, review=not args.no_review, depth=depth)
        runs.append(run)
        s = run["summary"]
        print(f"  initial error codes: {s['top_initial_error_codes']}")
        print(f"  final error codes:   {s['top_final_error_codes']}")
        if not args.no_save:
            path = result_path(run, args.no_repair)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"  saved {path.relative_to(ROOT)}")
    if runs:
        print()
        print(summary_table(runs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
