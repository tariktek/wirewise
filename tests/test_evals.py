"""Eval scenarios and scoring (spec §12), mock mode only."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from app import pipeline
from app.catalog import get_catalog
from app.models import Bom, Constraints, Wiring
from app.wiring_validator import board_caps_reached

ROOT = Path(__file__).resolve().parent.parent
CAT = get_catalog()
CASES = json.loads((ROOT / "evals" / "cases.json").read_text(encoding="utf-8"))

_spec = importlib.util.spec_from_file_location("run_evals", ROOT / "evals" / "run_evals.py")
run_evals = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_evals)


# --- cases.json -------------------------------------------------------------------------------------

def test_cases_cover_the_spec():
    ids = [c["id"] for c in CASES]
    assert len(CASES) >= 15 and len(ids) == len(set(ids))
    assert sum(c["lang"] == "tr" for c in CASES) >= 5
    assert any(c["checks"].get("min_questions") for c in CASES)  # at least one ambiguous input


def test_case_part_ids_exist():
    for case in CASES:
        c = case["checks"]
        ids = set(c.get("board_one_of", [])) | set(c.get("must_not_include", []))
        ids |= {i for group in c.get("must_include_any", []) for i in group}
        assert all(i in CAT for i in ids), (case["id"], [i for i in ids if i not in CAT])
        for b in c.get("board_one_of", []):
            assert CAT.get(b).category == "board"


# --- check_case -------------------------------------------------------------------------------------

GREENHOUSE = next(c for c in CASES if c["id"] == "greenhouse_irrigation")


@pytest.fixture(scope="module")
def greenhouse_resp():
    return pipeline.recommend(GREENHOUSE["description"], Constraints(), generator=pipeline.MockGenerator(CAT),
                              catalog=CAT)


def test_check_case_passes(greenhouse_resp):
    assert run_evals.check_case(GREENHOUSE, greenhouse_resp, CAT) == []


@pytest.mark.parametrize("checks, expected", [
    ({"board_one_of": ["pico_w"]}, "board_one_of"),
    ({"must_include_any": [["ws2812b_strip"]]}, "must_include_any"),
    ({"must_not_include": ["soil_moisture_cap"]}, "must_not_include"),
    ({"wiring_must_have": [{"component": "soil_moisture_cap", "pin": "AOUT", "board_cap": "spi_mosi_default"}]},
     "wiring_must_have"),
    ({"min_questions": 1}, "min_questions"),
])
def test_check_case_failures(greenhouse_resp, checks, expected):
    case = {"id": "x", "lang": "en", "checks": checks}
    failed = run_evals.check_case(case, greenhouse_resp, CAT)
    assert len(failed) == 1 and failed[0].startswith(expected)


def test_check_case_language(greenhouse_resp):
    failed = run_evals.check_case({"id": "x", "lang": "tr", "checks": {}}, greenhouse_resp, CAT)
    assert failed == ["lang: summary is not in 'tr'"]


def test_check_case_counts_validation_errors(greenhouse_resp):
    broken = greenhouse_resp.model_copy(deep=True)
    broken.wiring.connections = [c for c in broken.wiring.connections if c.from_.pin != "GND"]
    broken.validation["wiring"] = pipeline.validate_wiring(broken.bom, broken.wiring, CAT)
    failed = run_evals.check_case(GREENHOUSE, broken, CAT)
    assert any(f.startswith("max_wiring_errors") and "MISSING_GROUND" in f for f in failed)


# --- board_caps_reached -----------------------------------------------------------------------------

def test_board_caps_reached_through_divider():
    bom = Bom.model_validate({"components": [{"instance_id": "board", "id": "esp32_devkitc"},
                                             {"instance_id": "u1", "id": "hc_sr04"},
                                             {"instance_id": "div1", "id": "voltage_divider"}]})
    wiring = Wiring.model_validate({"connections": [
        {"from": {"instance_id": "u1", "pin": "ECHO"}, "to": {"instance_id": "div1", "pin": "IN"}},
        {"from": {"instance_id": "div1", "pin": "OUT"}, "to": {"instance_id": "board", "pin": "GPIO34"}},
    ]})
    assert {"input_only", "adc1"} <= board_caps_reached(bom, wiring, "u1", "ECHO", CAT)
    assert board_caps_reached(bom, wiring, "u1", "TRIG", CAT) == set()


# --- runner -----------------------------------------------------------------------------------------

def test_mock_run_summary():
    run = run_evals.run_mode("mock", CASES, pipeline.Settings.from_env(), CAT, verbose=False)
    s = run["summary"]
    assert s["cases"] == len(CASES) and s["wiring_valid_rate"] == 1.0
    assert s["pass_rate"] >= 0.85  # baseline regression guard
    assert s["total_cost_usd"] == 0 and s["first_try_pass_rate"] == s["pass_rate"]
    assert all({"passed", "failed_checks", "repair_rounds", "latency_ms"} <= set(r) for r in run["results"])
    table = run_evals.summary_table([run])
    assert "| mock | detailed | mock | 0 |" in table
    assert run_evals.result_path(run, no_repair=True).name.endswith("_mock.json")
    assert all(r["review_verdicts"] == {"bom": "offline", "wiring": "offline"} for r in run["results"])


def test_mock_run_per_depth():
    fast = run_evals.run_mode("mock", CASES, pipeline.Settings.from_env(), CAT, verbose=False, depth="fast")
    assert fast["depth"] == "fast" and run_evals.result_path(fast, no_repair=False).name.endswith("_mock_fast.json")
    assert fast["summary"]["pass_rate"] >= 0.85 and fast["summary"]["avg_calls"] == 0  # mock makes no requests
    assert all(r["review_verdicts"] == {"bom": "fast_mode", "wiring": "fast_mode"} for r in fast["results"])
    assert "| mock | fast | mock |" in run_evals.summary_table([fast])


def test_exception_is_recorded_not_raised():
    class Broken:
        model = "broken"

        def start(self, *args, **kwargs):
            return []

        def call(self, messages, tool):
            raise RuntimeError("boom")

    rec = run_evals.run_case(CASES[0], pipeline.Generator(bom_llm=Broken()), CAT)
    assert rec["passed"] is False and rec["failed_checks"] == ["exception: RuntimeError: boom"]


def test_run_stops_asking_a_provider_that_refuses_the_key():
    from app.chat_models import LLMError

    class NoCredits:
        model = "broke"
        calls = 0

        def start(self, *args, **kwargs):
            return []

        def call(self, messages, tool):
            NoCredits.calls += 1
            raise LLMError("The LLM provider says the account has no credits (HTTP 402).")

    gen = pipeline.Generator(bom_llm=NoCredits())
    original = run_evals.make_generator
    run_evals.make_generator = lambda *a, **k: gen
    try:
        run = run_evals.run_mode("llm", CASES[:3], pipeline.Settings.from_env(), CAT, verbose=False)
    finally:
        run_evals.make_generator = original
    recs = run["results"]
    assert NoCredits.calls == 1 and "HTTP 402" in recs[0]["failed_checks"][0]
    assert [r.get("not_run", False) for r in recs] == [False, True, True] and run["summary"]["not_run"] == 2
    assert recs[1]["failed_checks"][0].startswith("not run: LLMError")


def test_case_checks_for_parts_outside_the_catalog(greenhouse_resp):
    like = {"id": "x", "lang": "en", "checks": {"must_include_like": [["soil"], ["rfid|rc522"]]}}
    assert run_evals.check_case(like, greenhouse_resp, CAT) == ["must_include_like: none of ['rfid|rc522']"]
    count = {"id": "x", "lang": "en", "checks": {"min_count": {"soil_moisture_cap": 2, "ws2812b_strip": 3}}}
    assert run_evals.check_case(count, greenhouse_resp, CAT) == ["min_count: soil_moisture_cap x1, want 2"]


@pytest.mark.parametrize("name", ["hobby_cases.json", "hobby_cases_2.json", "hobby_cases_3.json"])
def test_hobby_cases_are_well_formed(name):
    import re
    hobby = json.loads((ROOT / "evals" / name).read_text(encoding="utf-8"))
    levels = [c["difficulty"] for c in hobby]
    assert (levels.count("easy"), levels.count("medium"), levels.count("hard")) == (20, 20, 10)
    assert len({c["id"] for c in hobby}) == 50 and all(c["description"] and c["expect"] for c in hobby)
    for case in hobby:
        c = case["checks"]
        ids = set(c.get("board_one_of", [])) | {i for g in c.get("must_include_any", []) for i in g} | set(c.get("min_count", {}))
        assert all(i in CAT for i in ids), (case["id"], [i for i in ids if i not in CAT])
        for group in c.get("must_include_like", []):
            for pattern in group:
                re.compile(pattern)


def test_board_choice_cases_name_catalog_parts():
    cases = json.loads((ROOT / "evals" / "board_choice_cases.json").read_text(encoding="utf-8"))
    assert len({c["id"] for c in cases}) == len(cases)
    for case in cases:
        c = case["checks"]
        ids = set(c.get("board_one_of", [])) | {i for g in c.get("must_include_any", []) for i in g} | set(c.get("min_count", {}))
        assert all(i in CAT for i in ids), (case["id"], [i for i in ids if i not in CAT])


def test_multi_device_cases_pass_offline():
    """Separate devices (RF pair, remote + car, node + gateway) and the one-device controls."""
    cases = json.loads((ROOT / "evals" / "multi_device_cases.json").read_text(encoding="utf-8"))
    assert len({c["id"] for c in cases}) == len(cases)
    for case in cases:
        rec = run_evals.run_case(case, pipeline.Generator(), CAT)
        assert rec["passed"], (case["id"], rec["failed_checks"])


def test_main_skips_llm_without_key(monkeypatch, capsys):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: False)  # ignore a developer's .env
    assert run_evals.main(["--mode", "llm", "--no-save"]) == 1
    assert run_evals.main(["--mode", "all", "--no-save", "--only", "greenhouse_irrigation"]) == 0
    out = capsys.readouterr().out
    assert "skipped: no API key" in out and "| mock | detailed | mock |" in out
    assert run_evals.main(["--mode", "mock", "--depth", "both", "--no-save", "--only", "greenhouse_irrigation"]) == 0
    out = capsys.readouterr().out
    assert "| mock | fast | mock |" in out and "| mock | detailed | mock |" in out


def test_excel_export_has_one_row_per_case_and_marks_cases_not_run(tmp_path):
    pytest.importorskip("openpyxl")
    from openpyxl import load_workbook

    _x = importlib.util.spec_from_file_location("export_xlsx", ROOT / "evals" / "export_xlsx.py")
    export_xlsx = importlib.util.module_from_spec(_x)
    _x.loader.exec_module(export_xlsx)
    run = run_evals.run_mode("mock", CASES[:3], pipeline.Settings.from_env(), CAT, verbose=False)
    run["results"][2].update(passed=False, not_run=True, failed_checks=["not run: no credits (HTTP 402)"])
    review = {"cases": {CASES[0]["id"]: {"verdict": "correct", "notes": "ok"}},
              "issues": [{"id": "I1", "title": "t", "cases": ["x"], "cause": "c", "fix": "f", "status": "fixed"}]}
    path = tmp_path / "out.xlsx"
    export_xlsx.build(run, review, after=run).save(path)
    wb = load_workbook(path)
    assert wb.sheetnames == ["Summary", "Projects", "Wiring", "System issues"]
    rows = list(wb["Projects"].iter_rows(values_only=True))
    head = rows[0]
    assert len(rows) == 4 and "Verdict" in head and "After fixes: auto" in head
    auto = {r[0]: r[head.index("Auto checks")] for r in rows[1:]}
    assert auto[CASES[2]["id"]] == "NOT RUN" and auto[CASES[0]["id"]] in ("PASS", "FAIL")
    assert {r[0]: r[head.index("Verdict")] for r in rows[1:]}[CASES[0]["id"]] == "correct"
    assert wb["Wiring"].max_row > 1


def _run_with(llm, cases, monkeypatch):
    gen = pipeline.Generator(bom_llm=llm)
    monkeypatch.setattr(run_evals, "make_generator", lambda *a, **k: gen)
    monkeypatch.setattr(run_evals.time, "sleep", lambda s: None)
    return run_evals.run_mode("llm", cases, pipeline.Settings.from_env(), CAT, verbose=False)["results"]


def test_eval_run_waits_out_a_per_minute_rate_limit(monkeypatch):
    from app.chat_models import LLMError
    real, original = pipeline.MockGenerator(CAT), pipeline.recommend
    seen = []

    def recommend(text, constraints, generator, catalog, depth="detailed"):
        seen.append(text)
        if len(seen) <= 2:
            raise LLMError("The LLM provider's rate limit was reached (free tiers allow only a few requests per minute).")
        return original(text, constraints, generator=real, catalog=catalog, depth=depth)

    monkeypatch.setattr(run_evals.pipeline, "recommend", recommend)
    recs = _run_with(None, CASES[:2], monkeypatch)
    assert len(seen) == 4 and not any(r.get("not_run") for r in recs)
    assert all("rate limit" not in " ".join(r["failed_checks"]) for r in recs)


def test_eval_run_stops_when_the_rate_limit_does_not_pass(monkeypatch):
    from app.chat_models import LLMError

    def recommend(*a, **k):
        raise LLMError("The LLM provider's rate limit was reached (free tiers allow only a few requests per minute).")

    monkeypatch.setattr(run_evals.pipeline, "recommend", recommend)
    recs = _run_with(None, CASES[:3], monkeypatch)
    assert [r.get("not_run", False) for r in recs] == [True, True, True]
    assert recs[1]["failed_checks"][0].startswith("not run: rate limit")


def test_case_checks_read_as_plain_words():
    pytest.importorskip("openpyxl")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
    from cases_xlsx import checks_text

    text = checks_text({"must_include_any": [["relay_1ch", "tb6612fng"]], "must_include_like": [["pump|valve"]],
                        "min_count": {"hc_sr501": 2}, "safety_warning": True, "max_bom_errors": 0,
                        "max_wiring_errors": 0})
    assert text.splitlines() == ["Has: relay_1ch or tb6612fng", "Has a part named like: pump / valve",
                                 "At least 2 x hc_sr501", "Gives a safety warning", "No BOM or wiring errors"]
    assert checks_text({"max_bom_errors": 0, "max_wiring_errors": 2}).splitlines() == [
        "At most 0 BOM error(s)", "At most 2 wiring error(s)"]
    assert checks_text({"must_not_include": ["raspberry_pi_5"]}) == "Does not use: raspberry_pi_5"
