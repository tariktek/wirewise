import json
from collections import Counter
from pathlib import Path

import pytest

from app.catalog import CATALOG_DIR, get_catalog
from app.models import PIN_TYPES

ROOT = Path(__file__).resolve().parent.parent
MULTI_PIN_CAPS = {"power", "ground", "control", "nc"}  # names that may repeat on a header

# Every part the spec (§4.3) requires in the starter catalog.
REQUIRED_IDS = {
    "esp32_devkitc", "esp32_s3_devkitc", "esp32_cam", "pico_w", "arduino_uno_r4_wifi", "arduino_nano",
    "raspberry_pi_5", "nucleo_f401re",
    "dht22", "bme280", "sht31", "ds18b20_waterproof", "bh1750", "hc_sr04", "vl53l0x", "mpu6050", "adxl345",
    "hc_sr501", "mq2", "soil_moisture_cap", "ina219", "neo6m_gps", "inmp441", "max30102", "ov2640",
    "pi_camera_v3",
    "relay_1ch", "sg90_servo", "tb6612fng", "water_pump_5v", "ws2812b_strip", "max98357a", "speaker_4ohm_3w",
    "ssd1306_oled", "epaper_29", "rfm95w_lora", "sim7600_lte",
    "tp4056_charger", "battery_18650", "ams1117_33", "mp1584_buck", "adapter_5v_2a", "solar_panel_6v",
    "level_shifter_bss138", "tca9548a", "resistor_10k_pullup", "resistor_4k7_pullup", "voltage_divider",
    "resistor_330r", "diode_1n4007", "capacitor_1000uf", "breadboard_kit",
}


@pytest.fixture(scope="module")
def catalog():
    return get_catalog()


def test_component_ids_unique():
    raw = json.loads((CATALOG_DIR / "components.json").read_text(encoding="utf-8"))
    dupes = [i for i, n in Counter(c["id"] for c in raw).items() if n > 1]
    assert not dupes


def test_required_parts_present(catalog):
    assert REQUIRED_IDS - set(catalog.components) == set()


def test_component_pins(catalog):
    for c in catalog.components.values():
        names = [p.name for p in c.pins]
        assert len(names) == len(set(names)), f"{c.id}: duplicate pin names"
        for p in c.pins:
            assert p.type in PIN_TYPES
            if p.type in ("power_in", "power_out"):
                assert p.voltage, f"{c.id}.{p.name}: power pin without voltage"
            if p.voltage and len(p.voltage) == 2:
                assert p.voltage[0] <= p.voltage[1], f"{c.id}.{p.name}: bad voltage range"
        if c.category != "board" and any(p.type == "power_in" for p in c.pins):
            assert any(p.type == "ground" for p in c.pins), f"{c.id}: powered part without GND pin"


def test_non_board_parts_have_pins(catalog):
    pinless = {c.id for c in catalog.components.values() if c.category != "board" and not c.pins}
    assert pinless == {"breadboard_kit"}


def test_i2c_parts_have_bus_pins_and_addresses(catalog):
    for c in catalog.components.values():
        if c.category == "board" or "i2c" not in c.interfaces:
            continue
        types = {p.type for p in c.pins}
        assert {"i2c_sda", "i2c_scl"} <= types, c.id
        assert c.i2c_addresses, c.id
        for a in c.i2c_addresses:
            assert 0x03 <= int(a, 16) <= 0x77, f"{c.id}: invalid address {a}"


def test_every_board_has_pinout_and_vice_versa(catalog):
    boards = {c.id for c in catalog.boards()}
    assert boards == set(catalog.pinouts)
    for f in (CATALOG_DIR / "pinouts").glob("*.json"):
        assert json.loads(f.read_text(encoding="utf-8"))["board_id"] == f.stem


@pytest.mark.parametrize("board_id", sorted(p.stem for p in (CATALOG_DIR / "pinouts").glob("*.json")))
def test_pinout_layout(catalog, board_id):
    po = catalog.pinout(board_id)
    positions = Counter((p.side, p.index) for p in po.pins)
    assert not [k for k, n in positions.items() if n > 1], "duplicate header positions"

    for p in po.pins:
        assert p.side in po.layout.rows, f"{p.name}: unknown side {p.side}"
        assert 1 <= p.index <= po.layout.pins_per_row[p.side], f"{p.name}: index out of range"

    # Every header row is fully described (no missing pins).
    per_row = Counter(p.side for p in po.pins)
    assert dict(per_row) == po.layout.pins_per_row

    # Signal pin names are unique; only power/ground/control/nc pins may repeat.
    names = Counter(p.name for p in po.pins)
    for name, n in names.items():
        if n > 1:
            for p in po.pins_named(name):
                assert set(p.caps) <= MULTI_PIN_CAPS, f"{name} repeats but is a signal pin"


@pytest.mark.parametrize("board_id", sorted(p.stem for p in (CATALOG_DIR / "pinouts").glob("*.json")))
def test_pinout_rails_and_forbidden(catalog, board_id):
    po = catalog.pinout(board_id)
    assert po.rail("GND") is not None
    for rail in po.power_rails:
        pins = po.pins_named(rail.pin)
        assert pins, f"rail {rail.pin} has no header pin"
        assert all({"power", "ground"} & set(p.caps) for p in pins)
    for name in po.forbidden_pins:
        assert po.pin(name) is not None, f"forbidden pin {name} not on header"
    # Every board offers at least one GPIO and a default I2C pair (a flight controller has one per socket).
    assert po.pins_with("gpio")
    sda, scl = po.pins_with("i2c_sda_default"), po.pins_with("i2c_scl_default")
    assert len(sda) == len(scl) >= 1
    if po.layout.type != "connectors":
        assert len(sda) == 1


def test_known_pinout_facts(catalog):
    esp = catalog.pinout("esp32_devkitc")
    assert "input_only" in esp.pin("GPIO34").caps
    assert "adc1" in esp.pin("GPIO32").caps and "adc2" in esp.pin("GPIO25").caps
    assert esp.pin("GPIO21").caps.count("i2c_sda_default") == 1
    assert catalog.board_facts("raspberry_pi_5")["adc_channels"] == 0
    assert catalog.board_facts("pico_w")["adc_channels"] == 3
    assert catalog.board_facts("esp32_cam")["adc_channels_with_wifi"] == 0
    assert catalog.board_facts("arduino_nano")["adc_channels"] == 8

    # Facts checked against official pinouts (see PLAN.md "Pinout verification").
    uno = catalog.pinout("arduino_uno_r4_wifi")
    assert next(p.name for p in uno.pins if p.side == "bottom" and p.index == 1) == "BOOT"
    assert {p.name for p in uno.pins_with("pwm")} == {"D3", "D5", "D6", "D9", "D10", "D11"}
    nucleo = catalog.pinout("nucleo_f401re")
    assert nucleo.pin("D13").alias == "PA5" and nucleo.pin("A4").alias == "PC1"
    assert "D0" in nucleo.forbidden_pins and "D1" in nucleo.forbidden_pins
    s3 = catalog.pinout("esp32_s3_devkitc")
    assert {"GPIO35", "GPIO36", "GPIO37"} <= set(s3.forbidden_pins)
    cam = catalog.pinout("esp32_cam")
    assert [p.name for p in cam.pins if p.side == "right"] == [
        "3V3", "GPIO16", "GPIO0", "GND", "VCC", "GPIO3", "GPIO1", "GND"]


def test_prompt_summary(catalog):
    data = json.loads(catalog.prompt_summary())
    assert {d["id"] for d in data} == set(catalog.components)
    assert all("pins" not in d for d in data)
    board = next(d for d in data if d["id"] == "esp32_devkitc")
    assert board["board"]["adc_channels_with_wifi"] == 6


def test_wiring_context_only_has_chosen_parts(catalog):
    data = json.loads(catalog.wiring_context("esp32_devkitc", ["bme280", "relay_1ch", "bme280"]))
    assert data["board"]["board_id"] == "esp32_devkitc"
    assert [c["id"] for c in data["components"]] == ["bme280", "relay_1ch"]


def test_eval_wiring_checks_reference_real_pins(catalog):
    cases_file = ROOT / "evals" / "cases.json"
    if not cases_file.exists():
        pytest.skip("evals/cases.json not written yet (Phase 7)")
    for case in json.loads(cases_file.read_text(encoding="utf-8")):
        for check in case["checks"].get("wiring_must_have", []):
            comp = catalog.get(check["component"])
            assert comp is not None, f"{case['id']}: unknown component {check['component']}"
            pins = [check["pin"]] if isinstance(check["pin"], str) else check["pin"]
            for pin in pins:
                assert comp.pin(pin) is not None, f"{case['id']}: {comp.id} has no pin {pin}"
