import json

import pytest

from app.catalog import get_catalog
from app.exporters import WOKWI_BOARDS, WOKWI_PARTS, to_markdown, to_wokwi
from app.models import Bom, BomComponent, Connection, Constraints, PinRef, Via, Wiring
from app.pipeline import build_response, recommend

GREENHOUSE = ("A system that measures soil moisture in my greenhouse, runs a pump when the soil is dry "
              "and sends notifications to my phone over WiFi")
DOOR = "Door alarm: a PIR motion sensor, an LED and a buzzer button, OLED display, ESP32"


def _resp(components: list[tuple[str, str]], connections: list[Connection]):
    bom = Bom(project_summary="test", components=[BomComponent(instance_id=i, id=c) for i, c in components])
    return build_response(bom, Wiring(connections=connections), {}, Constraints(), get_catalog(), 0.0)


def _conn(a: str, b: str, signal: str = "", via: list[str] = (), color: str | None = None) -> Connection:
    (ai, ap), (bi, bp) = a.split("."), b.split(".")
    return Connection(from_=PinRef(instance_id=ai, pin=ap), to=PinRef(instance_id=bi, pin=bp), signal=signal,
                      via=[Via(instance_id=v) for v in via], wire_color=color)


# --- Markdown -------------------------------------------------------------------------------------

def test_markdown_lists_every_connection_and_part():
    resp = recommend(GREENHOUSE)
    md = to_markdown(resp)
    for c in resp.bom.components:
        assert f"`{c.instance_id}`" in md
    for c in resp.wiring.connections:
        assert f"`{c.from_}`" in md and f"`{c.to}`" in md
    assert "planning aid" in md


def test_markdown_escapes_table_pipes():
    resp = _resp([("board", "esp32_devkitc")], [])
    resp.bom.components[0].why = "a | b"
    assert "a \\| b" in to_markdown(resp)


# --- Wokwi: the static maps only use real catalog pins ----------------------------------------------

@pytest.mark.parametrize("board_id", sorted(WOKWI_BOARDS))
def test_wokwi_board_map_uses_catalog_pins(board_id):
    names = {p.name for p in get_catalog().pinouts[board_id].pins}
    assert set(WOKWI_BOARDS[board_id][1]) <= names


@pytest.mark.parametrize("part_id", sorted(WOKWI_PARTS))
def test_wokwi_part_map_covers_catalog_pins(part_id):
    pins = {p.name for p in get_catalog().components[part_id].pins}
    assert set(WOKWI_PARTS[part_id][1]) == pins


# --- Wokwi: export --------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [GREENHOUSE, DOOR])
def test_wokwi_is_valid_and_consistent(text):
    out = to_wokwi(recommend(text))
    d = json.loads(json.dumps(out.diagram))
    assert d["version"] == 1 and d["editor"] == "wokwi"
    ids = {p["id"] for p in d["parts"]}
    assert len(ids) == len(d["parts"])
    for p in d["parts"]:
        assert all(isinstance(v, str) for v in p["attrs"].values())
    for a, b, color, route in d["connections"]:
        assert a.split(":")[0] in ids and b.split(":")[0] in ids
        assert color and route == []


def test_wokwi_maps_pins_and_colors():
    resp = _resp([("board", "esp32_devkitc"), ("oled", "ssd1306_oled"), ("pir", "hc_sr501")], [
        _conn("oled.SDA", "board.GPIO21", "I2C SDA", color="blue"),
        _conn("oled.GND", "board.GND", "ground"),
        _conn("pir.GND", "board.GND", "ground"),
        _conn("pir.VCC", "board.5V", "power"),
        _conn("pir.OUT", "board.GPIO34", "motion"),
    ])
    d = to_wokwi(resp).diagram
    types = {p["id"]: p["type"] for p in d["parts"]}
    assert types == {"board": "board-esp32-devkit-c-v4", "oled": "board-ssd1306", "pir": "wokwi-pir-motion-sensor"}
    conns = {(a, b): c for a, b, c, _ in d["connections"]}
    assert conns[("oled:SDA", "board:21")] == "blue"
    assert conns[("oled:GND", "board:GND.1")] == "black"
    assert conns[("pir:GND", "board:GND.2")] == "black"      # grounds are spread over the GND pins
    assert conns[("pir:VCC", "board:5V")] == "red"
    assert conns[("pir:OUT", "board:34")] == "green"


def test_wokwi_skips_unsupported_parts_and_their_wires():
    resp = _resp([("board", "esp32_devkitc"), ("bme", "bme280"), ("led", "led_5mm")], [
        _conn("bme.SDA", "board.GPIO21", "I2C SDA"),
        _conn("led.K", "board.GND", "ground"),
    ])
    out = to_wokwi(resp)
    assert out.skipped_parts == ["bme"]
    assert out.skipped_connections == 1
    assert [c[:2] for c in out.diagram["connections"]] == [["led:C", "board:GND.1"]]


def test_wokwi_puts_via_resistor_in_series():
    resp = _resp([("board", "esp32_devkitc"), ("led", "led_5mm"), ("r1", "resistor_330r")], [
        _conn("board.GPIO2", "led.A", "LED", via=["r1"]),
    ])
    d = to_wokwi(resp).diagram
    assert [c[:2] for c in d["connections"]] == [["board:2", "r1:1"], ["r1:2", "led:A"]]
    assert next(p for p in d["parts"] if p["id"] == "r1")["attrs"] == {"value": "330"}


def test_wokwi_keeps_wired_via_part_out_of_series():
    resp = _resp([("board", "esp32_devkitc"), ("ds", "ds18b20_waterproof"), ("pu", "resistor_4k7_pullup")], [
        _conn("ds.DATA", "board.GPIO4", "1-Wire", via=["pu"]),
        _conn("pu.1", "board.GPIO4", "pull-up"),
        _conn("pu.2", "board.3V3", "power"),
    ])
    d = to_wokwi(resp).diagram
    assert ["ds:DQ", "board:4"] in [c[:2] for c in d["connections"]]


def test_wokwi_skips_flash_pins_and_unknown_boards():
    resp = _resp([("board", "esp32_devkitc"), ("led", "led_5mm")], [_conn("led.A", "board.GPIO6")])
    assert to_wokwi(resp).skipped_connections == 1
    out = to_wokwi(_resp([("board", "raspberry_pi_5"), ("led", "led_5mm")], [_conn("led.A", "board.GPIO17")]))
    assert out.skipped_parts == ["board"] and out.notes
    assert [p["id"] for p in out.diagram["parts"]] == ["led"]


@pytest.mark.parametrize("board_id,pin,expected", [
    ("pico_w", "GP15", "board:GP15"), ("arduino_nano", "D13", "board:13"), ("arduino_nano", "3V3", "board:3.3V"),
    ("esp32_s3_devkitc", "GPIO43", "board:TX"), ("esp32_s3_devkitc", "3V3", "board:3V3.1"),
])
def test_wokwi_board_pin_names(board_id, pin, expected):
    d = to_wokwi(_resp([("board", board_id), ("led", "led_5mm")], [_conn("led.A", f"board.{pin}")])).diagram
    assert d["connections"][0][1] == expected


def test_wokwi_uno_r4_is_drawn_as_uno_with_note():
    out = to_wokwi(_resp([("board", "arduino_uno_r4_wifi")], []))
    assert out.diagram["parts"][0]["type"] == "wokwi-arduino-uno" and out.notes


def test_wokwi_joystick():
    resp = _resp([("board", "arduino_nano"), ("joy", "joystick_ky023")], [
        _conn("joy.VRx", "board.A0"), _conn("joy.VRy", "board.A1"), _conn("joy.SW", "board.D2"),
    ])
    d = to_wokwi(resp).diagram
    assert d["parts"][1]["type"] == "wokwi-analog-joystick"
    assert [c[:2] for c in d["connections"]] == [["joy:HORZ", "board:A0"], ["joy:VERT", "board:A1"],
                                                 ["joy:SEL", "board:2"]]
