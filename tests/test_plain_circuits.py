"""Circuits without a microcontroller: units, topology search, architecture choice, the BOM and wiring rules
for plain circuits, reference circuits and the hub diagram. One positive and one negative test per rule."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main, topology
from app.catalog import get_catalog
from app.graph import spec_errors, tidy_spec
from app.mock_llm import mock_architecture
from app.models import Bom, BomComponent, Connection, Constraints, PinRef, ProductSpec, Wiring
from app.pipeline import layout_hub
from app.units import fmt, parse_value
from app.validator import validate_bom
from app.wiring_validator import validate_wiring

ROOT = Path(__file__).resolve().parent.parent


def codes(result, level=None):
    groups = {"error": result.errors, "warning": result.warnings, "info": result.info}
    return [i.code for i in (groups[level] if level else result.errors + result.warnings + result.info)]


def issue(result, code):
    return next(i for i in result.errors + result.warnings + result.info if i.code == code)


def parts(**spec: str) -> Bom:
    """parts(bat="battery_9v", r1="resistor:680") -> Bom; ':value' sets a parametric value."""
    comps = []
    for iid, s in spec.items():
        cid, _, value = s.partition(":")
        comps.append(BomComponent(instance_id=iid, id=cid, value=value))
    return Bom(components=comps)


def wires(*lines: str) -> Wiring:
    conns = []
    for line in lines:
        a, b = (x.strip() for x in line.split(">"))
        (ia, pa), (ib, pb) = a.split(".", 1), b.split(".", 1)
        conns.append(Connection.model_validate({"from": PinRef(instance_id=ia, pin=pa),
                                                "to": PinRef(instance_id=ib, pin=pb)}))
    return Wiring(connections=conns)


def wcheck(bom: Bom, *lines: str):
    return validate_wiring(bom, wires(*lines))


# --- units ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("text,unit,value", [
    ("680", "ohm", 680), ("47k", "ohm", 47e3), ("4k7", "ohm", 4.7e3), ("470R", "ohm", 470), ("4R7", "ohm", 4.7),
    ("2M2", "ohm", 2.2e6), ("10 kΩ", "ohm", 10e3), ("10uF", "F", 10e-6), ("100nF", "F", 100e-9),
    ("4.7µF", "F", 4.7e-6), ("22pF", "F", 22e-12),
])
def test_parse_value(text, unit, value):
    assert parse_value(text, unit) == pytest.approx(value)


@pytest.mark.parametrize("text,unit", [("10uF", "ohm"), ("47k", "F"), ("10", "F"), ("", "ohm"), ("big", "ohm")])
def test_parse_value_rejects(text, unit):
    assert parse_value(text, unit) is None


def test_fmt_round_trips():
    assert parse_value(fmt(4700, "ohm"), "ohm") == pytest.approx(4700)
    assert parse_value(fmt(1e-5, "F"), "F") == pytest.approx(1e-5)


# --- topology search and the architecture hint ---------------------------------------------------

def test_fold_handles_turkish_letters():
    assert topology.fold("Gece LAMBASI ışık") == "gece lambasi isik"


@pytest.mark.parametrize("query,best", [
    ("gece lambası karanlık olunca yansın", "dark_sensor_led"),
    ("LED blinks on and off once a second", "led_blink_555"),
    ("röle ile lamba kontrolü", "relay_driver"),
])
def test_search_finds_the_topology(query, best):
    assert topology.get_index().search(query)[0].id == best


def test_search_ignores_unrelated_text():
    assert topology.get_index().search("quarterly tax report spreadsheet") == []


@pytest.mark.parametrize("text,arch", [
    ("ESP32 ile LED yak", "mcu"), ("WiFi ile telefona bildirim", "mcu"), ("OLED ekranda sıcaklık", "mcu"),
    ("Arduino olmadan LED yanıp sönsün", "mcu_less"), ("555 ile buzzer", "mcu_less"),
    ("LED yanıp sönsün", ""),
])
def test_architecture_hint(text, arch):
    assert topology.architecture_hint(text)[0] == arch


def test_topology_records_are_well_formed():
    catalog = get_catalog()
    records = json.loads((ROOT / "catalog" / "topologies.json").read_text(encoding="utf-8"))
    ids = [r["id"] for r in records]
    assert len(ids) == len(set(ids))
    for r in records:
        assert r["architecture"] == "mcu_less" and r["review_status"] in ("draft", "reviewed", "rejected")
        assert r["source"]["url"].startswith("http")
        for cid in r["parts"]:
            assert catalog.get(cid) is not None, (r["id"], cid)
        for b in (r.get("template") or {}).get("bom", []):
            assert catalog.get(b["id"]) is not None, (r["id"], b["id"])


@pytest.mark.parametrize("tid", [r["id"] for r in json.loads(
    (ROOT / "catalog" / "topologies.json").read_text(encoding="utf-8")) if r.get("template")])
def test_reference_circuits_pass_the_validators(tid):
    bom = topology.template_bom(tid, "en")
    assert codes(validate_bom(bom, get_catalog(), Constraints(board="none"), "mcu_less"), "error") == []
    w = validate_wiring(bom, topology.template_wiring(tid, bom, "en"))
    assert codes(w, "error") == [] and codes(w, "warning") == []


def test_architecture_cases_are_well_formed():
    cases = json.loads((ROOT / "evals" / "architecture_cases.json").read_text(encoding="utf-8"))
    known = {r["id"] for r in json.loads((ROOT / "catalog" / "topologies.json").read_text(encoding="utf-8"))}
    assert len({c["id"] for c in cases}) == len(cases)
    catalog = get_catalog()
    for c in cases:
        checks = c["checks"]
        assert c["group"] in ("analog", "logic", "embedded") and c["lang"] in ("en", "tr")
        assert set(checks["architecture_one_of"]) <= {"mcu", "mcu_less"}
        assert set(checks.get("topology_one_of", [])) <= known, c["id"]
        for group in checks.get("must_include_any", []):
            assert any(catalog.get(cid) is not None for cid in group), (c["id"], group)


# --- spec: architect choice, lock against a conflicting link -------------------------------------

def test_tidy_spec_explicit_request_wins():
    spec = ProductSpec(architecture="mcu", topology="led_blink_555")
    tidy_spec({"arch_requested": "mcu_less"}, spec)
    assert spec.architecture == "mcu_less"
    spec = ProductSpec(architecture="mcu_less", topology="led_blink_555")
    tidy_spec({"arch_requested": "mcu"}, spec)
    assert spec.architecture == "mcu" and spec.topology == ""


def test_spec_errors():
    good = ProductSpec(architecture="mcu_less", topology="led_blink_555", power="battery")
    assert spec_errors({}, good) == []
    assert spec_errors({}, ProductSpec(architecture="mcu")) == []
    assert [i.code for i in spec_errors({}, ProductSpec(architecture="mcu_less", topology="made_up"))] == \
        ["UNKNOWN_TOPOLOGY"]
    wifi = ProductSpec(architecture="mcu_less", topology="led_blink_555", link=["wifi"])
    assert [i.code for i in spec_errors({}, wifi)] == ["ARCHITECTURE_CONFLICT"]


def test_mock_architecture():
    assert mock_architecture("LED yanıp sönsün", Constraints()) == ("mcu_less", "led_blink_555")
    assert mock_architecture("LED yanıp sönsün", Constraints(board="esp32_devkitc")) == ("mcu", "")
    assert mock_architecture("ESP32 ile LED yanıp sönsün", Constraints())[0] == "mcu"
    # A doorbell names a buzzer: the button + LED reference circuit does not cover it.
    assert mock_architecture("button doorbell with a buzzer", Constraints()) != ("mcu_less", "button_led")


# --- BOM rules -------------------------------------------------------------------------------------

BLINK = parts(bat="battery_9v", u1="ne555", r1="resistor:1k", r2="resistor:68k", c1="capacitor_electrolytic:10uF",
              c2="capacitor_ceramic:10nF", r_led="resistor:680", led="led_5mm")


def bom_codes(bom, arch="mcu_less", board="none"):
    return codes(validate_bom(bom, get_catalog(), Constraints(board=board), arch), "error")


def test_mcu_less_bom_passes():
    assert bom_codes(BLINK) == []


def test_architecture_lock():
    bom = Bom(components=[BomComponent(instance_id="board", id="arduino_nano")] + BLINK.components)
    assert bom_codes(bom) == ["ARCHITECTURE_LOCK"]
    assert "NO_BOARD" in bom_codes(BLINK, arch="mcu", board=None)


def test_no_supply():
    no_bat = Bom(components=[c for c in BLINK.components if c.instance_id != "bat"])
    assert bom_codes(no_bat) == ["NO_SUPPLY"]


def test_values():
    missing = parts(bat="battery_9v", r_led="resistor", led="led_5mm")
    assert bom_codes(missing) == ["VALUE_MISSING"]
    wrong = parts(bat="battery_9v", r_led="resistor:10uF", led="led_5mm")
    assert bom_codes(wrong) == ["VALUE_INVALID"]


def test_architecture_inferred_from_board_none():
    assert codes(validate_bom(BLINK, get_catalog(), Constraints(board="none")), "error") == []


# --- wiring rules ----------------------------------------------------------------------------------

LED_BOM = parts(bat="battery_9v", r="resistor:680", led="led_5mm")
LED_OK = ("bat.BAT+ > r.1", "r.2 > led.A", "led.K > bat.BAT-")


def test_led_with_resistor_passes():
    assert codes(wcheck(LED_BOM, *LED_OK)) == []


def test_led_no_resistor():
    bom = parts(bat="battery_9v", led="led_5mm")
    r = wcheck(bom, "bat.BAT+ > led.A", "led.K > bat.BAT-")
    assert codes(r, "error") == ["LED_NO_RESISTOR"]


def test_leds_in_series_share_one_resistor():
    bom = parts(bat="battery_9v", r="resistor:330", l1="led_5mm", l2="led_5mm")
    r = wcheck(bom, "bat.BAT+ > r.1", "r.2 > l1.A", "l1.K > l2.A", "l2.K > bat.BAT-")
    assert "LED_NO_RESISTOR" not in codes(r)


def test_led_overcurrent():
    bom = parts(bat="battery_9v", r="resistor:220", led="led_5mm")
    r = wcheck(bom, "bat.BAT+ > r.1", "r.2 > led.A", "led.K > bat.BAT-")
    assert codes(r, "error") == ["LED_OVERCURRENT"]
    assert "35 mA" in issue(r, "LED_OVERCURRENT").message


BUZZ = parts(bat="battery_9v", u1="ne555", bz="buzzer_active_5v", m="dc_motor_tt")
BUZZ_POWER = ("bat.BAT+ > u1.VCC", "u1.GND > bat.BAT-", "u1.RESET > bat.BAT+", "u1.TRIG > u1.THRES",
              "u1.DISCH > u1.THRES")


def test_output_drives_small_load():
    r = wcheck(BUZZ, *BUZZ_POWER, "u1.OUT > bz.+", "bz.- > bat.BAT-")
    assert "OUTPUT_OVERLOAD" not in codes(r)


def test_output_overload():
    r = wcheck(BUZZ, *BUZZ_POWER, "u1.OUT > m.M+", "m.M- > bat.BAT-")
    assert "OUTPUT_OVERLOAD" in codes(r, "error")


CMP = parts(bat="battery_9v", u1="lm393", r_up="resistor:10k", bz="buzzer_active_5v")
CMP_POWER = ("bat.BAT+ > u1.VCC", "u1.GND > bat.BAT-", "u1.IN1+ > bat.BAT+", "u1.IN1- > bat.BAT-")


def test_open_collector_with_pullup():
    r = wcheck(CMP, *CMP_POWER, "u1.OUT1 > r_up.1", "r_up.2 > bat.BAT+")
    assert "OPEN_COLLECTOR_NO_PULLUP" not in codes(r)
    r = wcheck(CMP, *CMP_POWER, "bat.BAT+ > bz.+", "bz.- > u1.OUT1")  # the load pulls it up
    assert "OPEN_COLLECTOR_NO_PULLUP" not in codes(r)


def test_open_collector_no_pullup():
    bom = parts(bat="battery_9v", u1="lm393", u2="sn74hc14")
    r = wcheck(bom, *CMP_POWER, "u1.OUT1 > u2.1A", "u2.VCC > bat.BAT+", "u2.GND > bat.BAT-")
    assert "OPEN_COLLECTOR_NO_PULLUP" in codes(r, "warning")


HC14 = parts(bat="battery_9v", u1="sn74hc14")
HC14_POWER = ("bat.BAT+ > u1.VCC", "u1.GND > bat.BAT-", "u1.1A > bat.BAT-")


def test_unused_cmos_inputs_tied():
    tied = [f"u1.{n}A > bat.BAT-" for n in range(2, 7)]
    assert "UNUSED_CMOS_INPUT" not in codes(wcheck(HC14, *HC14_POWER, *tied))


def test_unused_cmos_input_floating():
    r = wcheck(HC14, *HC14_POWER)
    assert codes(r, "warning") == ["UNUSED_CMOS_INPUT"]
    assert set(issue(r, "UNUSED_CMOS_INPUT").message.split("inputs ")[1].split(" are")[0].split(", ")) == \
        {"2A", "3A", "4A", "5A", "6A"}


def test_ground_returns_to_supply():
    r = wcheck(HC14, *HC14_POWER, *(f"u1.{n}A > bat.BAT-" for n in range(2, 7)))
    assert "FLOATING_GROUND" not in codes(r)


def test_floating_ground_without_board():
    bom = parts(bat="battery_9v", u1="ne555")
    r = wcheck(bom, "bat.BAT+ > u1.VCC", "u1.RESET > bat.BAT+", "u1.GND > u1.TRIG")
    assert "FLOATING_GROUND" in codes(r, "error")


MOTOR = parts(bat="battery_9v", q1="bc547", rb="resistor:1k", m="dc_motor_tt", d1="diode_1n4007")
MOTOR_WIRES = ("bat.BAT+ > m.M+", "m.M- > q1.C", "q1.E > bat.BAT-", "rb.1 > q1.B", "rb.2 > bat.BAT+")


def test_flyback_diode_present():
    r = wcheck(MOTOR, *MOTOR_WIRES, "d1.K > m.M+", "d1.A > m.M-")
    assert "FLYBACK_MISSING" not in codes(r)


def test_flyback_missing():
    bom = Bom(components=[c for c in MOTOR.components if c.instance_id != "d1"])
    assert "FLYBACK_MISSING" in codes(wcheck(bom, *MOTOR_WIRES), "warning")


def _astable(r1: str):
    bom = parts(bat="battery_9v", u1="ne555", r1=f"resistor:{r1}", r2="resistor:68k",
                c1="capacitor_electrolytic:10uF", c2="capacitor_ceramic:10nF")
    return wcheck(bom, "bat.BAT+ > u1.VCC", "u1.GND > bat.BAT-", "u1.RESET > bat.BAT+",
                  "bat.BAT+ > r1.1", "r1.2 > u1.DISCH", "u1.DISCH > r2.1", "r2.2 > u1.THRES", "u1.THRES > u1.TRIG",
                  "u1.THRES > c1.+", "c1.- > bat.BAT-", "u1.CONT > c2.1", "c2.2 > bat.BAT-")


def test_timing_555_astable():
    r = _astable("1k")
    assert codes(r, "info") == ["TIMING_555"] and "1.05 Hz" in issue(r, "TIMING_555").message
    assert "TIMING_555_R1" not in codes(r)


def test_timing_555_small_r1():
    assert "TIMING_555_R1" in codes(_astable("470"), "warning")


def test_board_designs_skip_plain_circuit_warnings():
    """With a board the firmware enables pull-ups: the open-collector rule stays quiet."""
    bom = Bom(components=[BomComponent(instance_id="board", id="esp32_devkitc"),
                          BomComponent(instance_id="u1", id="lm393")])
    r = wcheck(bom, "u1.VCC > board.3V3", "u1.GND > board.GND", "u1.OUT1 > board.GPIO25",
               "u1.IN1+ > board.3V3", "u1.IN1- > board.GND")
    assert "OPEN_COLLECTOR_NO_PULLUP" not in codes(r)


# --- diagram hub and API ------------------------------------------------------------------------

def test_layout_hub():
    assert layout_hub(BLINK, get_catalog()) == "u1"
    with_board = Bom(components=[BomComponent(instance_id="board", id="esp32_devkitc")] + BLINK.components)
    assert layout_hub(with_board, get_catalog()) == "board"


def test_hub_pinout_keeps_dip_order():
    po = get_catalog().hub_pinout("ne555")
    left = [p.name for p in sorted((p for p in po.pins if p.side == "left"), key=lambda p: p.index)]
    right = [p.name for p in sorted((p for p in po.pins if p.side == "right"), key=lambda p: p.index)]
    assert left == ["GND", "TRIG", "OUT", "RESET"] and right == ["VCC", "DISCH", "THRES", "CONT"]
    assert get_catalog().hub_pinout("esp32_devkitc") is None


@pytest.fixture
def client(monkeypatch):
    main.limiter.reset()
    monkeypatch.setattr(main.limiter, "per_minute", 1000)
    return TestClient(main.app)


def test_pinout_endpoint_falls_back_to_hub(client):
    assert client.get("/api/pinout/ne555").json()["pins"]
    assert client.get("/api/pinout/no_such_part").status_code == 404


def test_recommend_without_board(client):
    r = client.post("/api/recommend", json={"description": "LED yanıp sönsün", "constraints": {"board": "none"}})
    assert r.status_code == 200
    data = r.json()
    assert data["spec"]["architecture"] == "mcu_less" and data["spec"]["topology"] == "led_blink_555"
    assert data["layout_hub"] == "u1" and data["topologies"]
    assert not any(c["category"] == "board" for c in data["bom"]["components"])
    assert data["validation"]["bom"]["errors"] == [] and data["validation"]["wiring"]["errors"] == []


def test_recommend_named_board_stays_mcu(client):
    r = client.post("/api/recommend", json={"description": "LED yanıp sönsün", "constraints": {"board": "pico_w"}})
    assert r.json()["spec"]["architecture"] == "mcu"
    assert r.json()["layout_hub"] == "board"


def test_desk_stream_logs_topologies_and_architecture(client):
    r = client.post("/api/recommend/stream?format=desk",
                    json={"description": "LED yanıp sönsün", "constraints": {"board": "none"}})
    events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    logs = {e["key"]: e for e in events if e["type"] == "log"}
    assert logs["topologies"]["topologies"][0] == "led_blink_555"
    assert logs["architecture"]["architecture"] == "mcu_less"
    assert logs["architecture"]["topology"] == "led_blink_555"


def test_wireless_from_the_form_means_a_board(client):
    assert mock_architecture("LED yanıp sönsün", Constraints(wireless="wifi")) == ("mcu", "")
    r = client.post("/api/recommend", json={"description": "A night light that turns on when it gets dark",
                                            "constraints": {"wireless": "wifi"}})
    assert r.json()["spec"]["architecture"] == "mcu"
    r = client.post("/api/recommend", json={"description": "A night light that turns on when it gets dark"})
    assert r.json()["spec"]["architecture"] == "mcu_less"
