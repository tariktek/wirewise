"""Eval scenarios and scoring (spec §12), mock mode only."""

import importlib.util
import json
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
