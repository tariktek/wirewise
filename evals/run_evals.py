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
import threading
import time
import traceback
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
from app.wiring_validator import board_caps_reached, main_board  # noqa: E402

CASES = ROOT / "evals" / "cases.json"
RESULTS = ROOT / "evals" / "results"
MODES = ("mock", "llm", "hybrid")
# Provider answers that no later case can get past: the run stops asking and marks the rest "not run".
FATAL_HTTP = ("(HTTP 401)", "(HTTP 402)", "(HTTP 403)")
RATE_LIMITED = "rate limit was reached"  # chat_models' message for HTTP 429
RATE_LIMIT_WAITS_S = (65, 130, 260)      # then the run stops: a daily quota does not pass in minutes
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
    main = main_board(resp.bom, catalog)  # with a companion computer, the main board is the flight controller
    board = next((x for x in comps if x.instance_id == main), None)
    arch = plan_architecture(resp, catalog)
    plain = arch == "mcu_less" and "mcu_less" in c.get("architecture_one_of", [])  # an accepted plan without a board

    if "architecture_one_of" in c and arch not in c["architecture_one_of"]:
        failed.append(f"architecture_one_of: got {arch}")
    topo = resp.spec.topology if resp.spec else ""
    if "topology_one_of" in c and arch == "mcu_less" and topo not in c["topology_one_of"]:
        failed.append(f"topology_one_of: got {topo or 'none'}")
    if "board_one_of" in c and not plain and (board is None or board.id not in c["board_one_of"]):
        failed.append(f"board_one_of: got {board.id if board else 'no board'}")
    for group in c.get("must_include_any", []):
        if not ids & set(group):
            failed.append(f"must_include_any: none of {group}")
    # Parts the catalog may not have (the part finder learns them under its own ids): match a regex
    # against each part's id and name; a group passes when any of its patterns matches any part.
    labels = [f"{x.id} {x.name or ((comp := catalog.get(x.id)) and comp.name) or ''}".lower() for x in comps]
    for group in c.get("must_include_like", []):
        if not any(re.search(p, label) for p in group for label in labels):
            failed.append(f"must_include_like: none of {group}")
    for part_id, n in c.get("min_count", {}).items():
        got = sum(x.quantity for x in comps if x.id == part_id)
        if got and got < n:  # absent parts are must_include_any's job
            failed.append(f"min_count: {part_id} x{got}, want {n}")
    n_dev = len(resp.bom.devices)  # separate units (RF transmitter + receiver, remote + car)
    if n_dev < c.get("min_devices", 0):
        failed.append(f"min_devices: got {n_dev}")
    if "max_devices" in c and n_dev > c["max_devices"]:
        failed.append(f"max_devices: got {n_dev}")
    banned = sorted(ids & set(c.get("must_not_include", [])))
    if banned:
        failed.append(f"must_not_include: {banned}")
    for step, key in (("bom", "max_bom_errors"), ("wiring", "max_wiring_errors")):
        n = len(resp.validation[step].errors)
        if key in c and n > c[key]:
            failed.append(f"{key}: {n} ({', '.join(sorted({i.code for i in resp.validation[step].errors}))})")
    for w in [] if plain else c.get("wiring_must_have", []):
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

def plan_architecture(resp: RecommendResponse, catalog: Catalog) -> str:
    """The spec's architecture; without a spec, whether the BOM has a board."""
    if resp.spec is not None:
        return resp.spec.architecture
    return "mcu" if any((comp := catalog.get(x.id)) and comp.category == "board" for x in resp.bom.components) \
        else "mcu_less"


def plan_details(resp: RecommendResponse) -> dict:
    """What a person needs to judge a plan without opening it: parts, wires, warnings, reviews."""
    w = resp.wiring
    return {
        "product_type": resp.spec.product_type if resp.spec else "",
        "architecture": resp.spec.architecture if resp.spec else "",
        "topology": resp.spec.topology if resp.spec else "",
        "topology_candidates": [h.id for h in resp.topologies],
        "summary": resp.bom.project_summary,
        "parts": [{"instance_id": x.instance_id, "id": x.id, "name": x.name or "", "quantity": x.quantity,
                   "learned": x.learned} for x in resp.bom.components],
        "missing_from_catalog": list(resp.bom.missing_from_catalog),
        "sourcing": [{"request": s.request, "status": s.status, "id": s.id, "reason": s.reason}
                     for s in resp.sourcing],
        "power_plan": resp.bom.power_plan,
        "assumptions": list(resp.bom.assumptions),
        "questions": list(resp.bom.clarifying_questions),
        "signal_wires": len(w.connections),
        "power_wires": len(w.power_connections),
        "wires": [f"{c.from_.instance_id}.{c.from_.pin} -> {c.to.instance_id}.{c.to.pin}"
                  + (f" via {','.join(v.instance_id for v in c.via)}" if c.via else "") for c in w.connections]
                 + [f"{c.from_.instance_id}.{c.from_.pin} -> {c.to.instance_id}.{c.to.pin} (power)"
                    for c in w.power_connections],
        "safety_warnings": list(w.safety_warnings),
        "bom_issues": [f"{i.level}:{i.code}: {i.message}" for step in ("bom",)
                       for i in resp.validation[step].errors + resp.validation[step].warnings],
        "wiring_issues": [f"{i.level}:{i.code}: {i.message}" for step in ("wiring",)
                          for i in resp.validation[step].errors + resp.validation[step].warnings],
        "reviews": {k: {"verdict": r.skipped or r.verdict, "summary": r.summary,
                        "issues": [f"{i.severity}: {i.message}" for i in r.issues]}
                    for k, r in resp.reviews.items()},
        "strong_model_steps": sorted(k for k, s in resp.meta.steps.items() if s.strong_calls),
    }


def run_case(case: dict, generator: Any, catalog: Catalog, depth: str = "detailed",
             responses: Path | None = None, reuse: bool = False) -> dict:
    rec: dict[str, Any] = {"id": case["id"], "lang": case.get("lang", "")}
    for key in ("difficulty", "group", "description", "expect"):
        if key in case:
            rec[key] = case[key]
    rec["arch_expected"] = case.get("checks", {}).get("architecture_one_of", [])
    t0 = time.perf_counter()
    saved = responses / f"{case['id']}.json" if responses is not None else None
    try:
        if reuse and saved is not None and saved.exists():  # scored as it was saved (its own validation)
            resp = RecommendResponse.model_validate_json(saved.read_text(encoding="utf-8"))
            saved = None
        else:
            resp = pipeline.recommend(case["description"], Constraints(**case.get("constraints", {})),
                                      generator=generator, catalog=catalog, depth=depth)
    except Exception as e:  # an eval run keeps going and reports the failure
        rec["traceback"] = traceback.format_exc()[-3000:]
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
        architecture=plan_architecture(resp, catalog),
        topology=resp.spec.topology if resp.spec else "",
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
        model=next((s.model for s in steps.values() if s.model), ""),  # a reused response keeps its own
    )
    if saved is not None:  # first, so a bug in the record below never loses a paid run
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_text(json.dumps(resp.model_dump(mode="json", by_alias=True), ensure_ascii=False, indent=1),
                         encoding="utf-8")
    try:
        rec["details"] = plan_details(resp)
    except Exception as e:  # noqa: BLE001 - the details are for reading only
        rec["details"] = {"error": f"{type(e).__name__}: {e}"}
    return rec


def summarize(records: list[dict]) -> dict:
    n = len(records) or 1
    with_board = [r for r in records if r.get("has_board")]
    initial = Counter(c for r in records for codes in r.get("initial_error_codes", {}).values() for c in codes)
    final = Counter(c for r in records for c in r.get("bom_error_codes", []) + r.get("wiring_error_codes", []))
    # Architecture (PDF A/B metrics): a microcontroller where only a plain circuit was expected, and the
    # other way round, among the cases that say what they expect.
    plain_only = [r for r in records if r.get("arch_expected") == ["mcu_less"] and r.get("architecture")]
    mcu_only = [r for r in records if r.get("arch_expected") == ["mcu"] and r.get("architecture")]
    return {
        "cases": len(records),
        "unneeded_mcu_rate": round(sum(r["architecture"] == "mcu" for r in plain_only) / (len(plain_only) or 1), 3),
        "missing_mcu_rate": round(sum(r["architecture"] == "mcu_less" for r in mcu_only) / (len(mcu_only) or 1), 3),
        "wrong_topology": sum(any(f.startswith("topology_one_of") for f in r.get("failed_checks", [])) for r in records),
        "not_run": sum(bool(r.get("not_run")) for r in records),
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
             delay: float = 0.0, verbose: bool = True, review: bool = True, depth: str = "detailed",
             workers: int = 1, responses: Path | None = None, reuse: bool = False) -> dict:
    generator = make_generator(mode, settings, catalog, review)
    stop = threading.Event()  # set when the provider refuses the key (no credits, bad key): stop asking it

    def one(k: int, case: dict) -> dict:
        if stop.is_set() and not (reuse and responses is not None and (responses / f"{case['id']}.json").exists()):
            return {"id": case["id"], "lang": case.get("lang", ""), **{key: case[key] for key in
                    ("difficulty", "description", "expect") if key in case}, "passed": False, "first_try": False,
                    "not_run": True, "failed_checks": [f"not run: {stop.reason}"], "latency_ms": 0, "cost_usd": 0.0,
                    "has_board": False, "calls": 0}
        if k and delay and mode != "mock" and workers == 1:
            time.sleep(delay)
        for wait in (*RATE_LIMIT_WAITS_S, None):  # free tiers: a per-minute limit passes, a daily one does not
            rec = run_case(case, generator, catalog, depth, responses, reuse)
            if RATE_LIMITED not in " ".join(rec["failed_checks"]) or stop.is_set():
                break
            if wait is None:
                stop.reason, rec["not_run"] = "rate limit still reached after waiting (daily quota?)", True
                stop.set()
                break
            if verbose:
                print(f"  rate limit on {case['id']}: waiting {wait} s", flush=True)
            time.sleep(wait)
        if mode != "mock":
            rec.setdefault("model", settings.model)
        why = " ".join(rec["failed_checks"])
        if any(code in why for code in FATAL_HTTP):
            stop.reason = why.split("exception: ", 1)[-1][:160]
            stop.set()
        if verbose:
            rounds = "+".join(str(v) for v in rec.get("repair_rounds", {}).values()) or "-"
            why = "; ".join(rec["failed_checks"])[:110]
            print(f"  {'PASS' if rec['passed'] else 'FAIL'}  {case['id']:<26} rounds {rounds:<4} "
                  f"calls {rec.get('calls', 0):<2} {rec['latency_ms']:>6} ms  {why}", flush=True)
        return rec

    if workers > 1 and mode != "mock":
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=workers) as pool:
            records = list(pool.map(one, range(len(cases)), cases))
    else:
        records = [one(k, case) for k, case in enumerate(cases)]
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
    ap.add_argument("--workers", type=int, default=1, help="cases run in parallel (LLM modes only)")
    ap.add_argument("--responses", type=Path, help="also save each case's full response JSON in this folder")
    ap.add_argument("--reuse", action="store_true",
                    help="with --responses: score a case from its saved response instead of running it again")
    ap.add_argument("--tag", default="", help="suffix for the result file name, e.g. 'hobby'")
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
        run = run_mode(mode, cases, settings, catalog, delay=args.delay, review=not args.no_review, depth=depth,
                       workers=args.workers, responses=args.responses, reuse=args.reuse)
        runs.append(run)
        s = run["summary"]
        print(f"  initial error codes: {s['top_initial_error_codes']}")
        print(f"  final error codes:   {s['top_final_error_codes']}")
        if not args.no_save:
            path = result_path(run, args.no_repair)
            if args.tag:
                path = path.with_name(f"{path.stem}_{re.sub(r'[^A-Za-z0-9.-]+', '-', args.tag)}{path.suffix}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"  saved {path.relative_to(ROOT)}")
    if runs:
        print()
        print(summary_table(runs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
