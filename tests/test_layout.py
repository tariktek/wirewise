"""Diagram layout checks (Phase 13): static/diagram.js run in Node over plans from the mock pipeline and over
hand-made layouts, one positive and one negative test per rule. Skipped when Node is not installed."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app import pipeline
from app.catalog import get_catalog
from app.models import Constraints

ROOT = Path(__file__).resolve().parent.parent
CAT = get_catalog()
CASES = json.loads((ROOT / "evals" / "cases.json").read_text(encoding="utf-8"))
CATALOG = {i: c.model_dump(mode="json") for i, c in CAT.components.items()}
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(not NODE, reason="Node.js is not installed")


def run(jobs: list[dict]) -> list[list[dict]]:
    proc = subprocess.run([NODE, str(ROOT / "tests" / "js" / "check_layout.js")], input=json.dumps(jobs),
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def plan_job(description: str, board: str | None = None, edit=None, style: str = "schematic") -> dict:
    resp = pipeline.recommend(description, Constraints(board=board), generator=pipeline.Generator(), catalog=CAT)
    data = resp.model_dump(mode="json", by_alias=True)
    if edit:
        edit(data)
    boards = [c for c in data["bom"]["components"] if CAT.get(c["id"]) and CAT.get(c["id"]).category == "board"]
    board_id = next((c["id"] for c in boards if c["instance_id"] == data.get("layout_hub")), boards[0]["id"])
    others = {c["id"]: CAT.pinout(c["id"]).model_dump(mode="json") for c in boards if c["id"] != board_id}
    return {"resp": data, "pinout": CAT.pinout(board_id).model_dump(mode="json"), "catalog": CATALOG, "style": style,
            "boards": others}


def codes(issues) -> list[str]:
    return sorted(i["code"] for i in (issues["issues"] if isinstance(issues, dict) else issues))


# --- Every eval case and every board draws without a layout issue -------------------------------

BIG = ("Weather station with BME280, OLED display, servo, relay, buttons, LED, buzzer, soil moisture sensor, "
       "DS18B20, GPS, microSD card logging, battery")


@pytest.mark.parametrize("style", ["schematic", "wiring"])
def test_eval_cases_and_every_board_draw_cleanly(style):
    names = [c["id"] for c in CASES] + [f"board:{b}" for b in CAT.pinouts]
    jobs = [plan_job(c["description"], style=style) for c in CASES] + [plan_job(BIG, b, style=style) for b in CAT.pinouts]
    out = run(jobs)
    found = {n: [f'{i["code"]}: {i["message"]}' for i in o["issues"]] for n, o in zip(names, out) if o["issues"]}
    assert found == {}
    for job, o in zip(jobs, out):  # every connection is drawn as one wire (a power port counts as one)
        w = job["resp"]["wiring"]
        assert o["wires"] == len(w["connections"]) + len(w["power_connections"])


def test_issue_shape():
    def ghost(d):
        d["wiring"]["connections"].append({"from": {"instance_id": "ghost", "pin": "X"},
                                           "to": {"instance_id": "board", "pin": "GND"}, "signal": "ground"})
    [issues] = [o["issues"] for o in run([plan_job("Weather station with a BME280", edit=ghost)])]
    assert set(issues[0]) == {"level", "code", "message", "instance_ids"}
    assert issues[0]["level"] == "error" and issues[0]["instance_ids"] == ["ghost", "board"]


# --- Rules on whole plans -----------------------------------------------------------------------

def connect(a: str, pa: str, b: str, pb: str):
    def edit(d):
        d["wiring"]["connections"].append({"from": {"instance_id": a, "pin": pa}, "to": {"instance_id": b, "pin": pb},
                                           "signal": "digital"})
    return edit


def test_wire_not_drawn():
    bad = run([plan_job("Weather station with a BME280", edit=connect("ghost", "X", "board", "GPIO4")),
               plan_job("Weather station with a BME280", edit=connect("bme2801", "SDA", "board", "GPIO99"))])
    assert [codes(i) for i in bad] == [["LAYOUT_WIRE_NOT_DRAWN"], ["LAYOUT_WIRE_NOT_DRAWN"]]
    assert "not in the BOM" in bad[0]["issues"][0]["message"] and "not on the board" in bad[1]["issues"][0]["message"]
    # A wire between two board pins (a jumper) is drawn too.
    [ok] = run([plan_job("Weather station with a BME280", edit=connect("board", "GPIO4", "board", "GND"))])
    assert "LAYOUT_WIRE_NOT_DRAWN" not in codes(ok)


def test_pin_not_shown():
    [bad] = run([plan_job("Weather station with a BME280", edit=connect("bme2801", "NOPE", "board", "GPIO4"))])
    assert codes(bad) == ["LAYOUT_PIN_NOT_SHOWN"] and "bme2801.NOPE" in bad["issues"][0]["message"]
    [ok] = run([plan_job("Weather station with a BME280", edit=connect("bme2801", "SDA", "board", "GPIO4"))])
    assert "LAYOUT_PIN_NOT_SHOWN" not in codes(ok)


def test_long_names_are_clipped_to_their_box():
    def rename(d):
        text = json.dumps(d).replace('"bme2801"', '"outdoor_temperature_humidity_pressure_sensor"')
        d.clear()
        d.update(json.loads(text))
    [out] = run([plan_job("Weather station with a BME280", edit=rename)])
    assert out["issues"] == [] and out["wires"]


# --- Rules on hand-made layouts -----------------------------------------------------------------

def layout(parts=(), routes=(), labels=(), box=(-24, -24, 600, 300), board_h=200):
    """A board 220 wide at the origin, parts as (iid, x, y, w, h), routes as (a, b, points)."""
    model = {"boardIid": "board", "board": {"h": board_h}, "dropped": [],
             "inst": {p[0]: dict(zip(("iid", "x", "y", "w", "h"), p)) for p in parts}}
    lay = {"routes": [{"e": {"id": f"c{k}", "a": {"i": a.split(".")[0], "p": a.split(".")[1]},
                             "b": {"i": b.split(".")[0], "p": b.split(".")[1]}},
                       "A": {}, "B": {}, "pts": pts} for k, (a, b, pts) in enumerate(routes)],
           "labels": [{"owner": o, "text": t, "box": dict(zip("xywh", bx))} for o, t, bx in labels],
           "box": dict(zip("xywh", box))}
    return {"model": model, "layout": lay}


def check(*jobs):
    return [codes(i) for i in run(list(jobs))]


def test_box_overlap():
    assert check(layout([("a", 300, 0, 120, 80), ("b", 300, 60, 120, 80)]),
                 layout([("a", 300, 0, 120, 80), ("b", 300, 98, 120, 80)])) == [["LAYOUT_BOX_OVERLAP"], []]
    assert check(layout([("a", 200, 0, 120, 80)])) == [["LAYOUT_BOX_OVERLAP"]]  # over the board


def test_wire_through_box():
    part = ("p", 400, 0, 120, 80)
    under = [("p.X", "board.GND", [[400, 40], [380, 40], [380, 120], [220, 120]])]
    helper = ("h", 260, 100, 100, 60)  # sits on the run at y=120
    assert check(layout([part, helper], under), layout([part], under)) == [["LAYOUT_WIRE_THROUGH_BOX"], []]


def test_wire_overlap():
    a = [[220, 100], [300, 100], [300, 140], [400, 140]]
    b = [[220, 140], [330, 140], [330, 180], [400, 180]]  # its first run lies on a's last run
    parts = [("p", 400, 90, 120, 120)]
    bad, same_pin = check(layout(parts, [("p.X", "board.GPIO4", a), ("p.Y", "board.GND", b)]),
                          layout(parts, [("p.X", "board.GPIO4", a), ("p.X", "board.GND", b)]))
    assert bad == ["LAYOUT_WIRE_OVERLAP"] and same_pin == []  # wires leaving one pin may share a run


def test_out_of_frame():
    part = ("p", 300, 0, 120, 80)
    assert check(layout([part], box=(-24, -24, 300, 300)), layout([part])) == [["LAYOUT_OUT_OF_FRAME"], []]
    wire = [("p.X", "board.GND", [[300, 40], [260, 40], [260, 400], [220, 400]])]
    assert check(layout([part], wire)) == [["LAYOUT_OUT_OF_FRAME"]]


def test_label_collision():
    part = ("p", 300, 0, 120, 80)
    inside = [("p", "SDA", (310, 40, 20, 11)), ("p", "VCC", (380, 40, 20, 11))]
    overlap = [("p", "SDA", (310, 40, 50, 11)), ("p", "VCC", (350, 40, 50, 11))]
    sticks_out = [("p", "a_very_long_label", (310, 40, 140, 11))]
    assert check(layout([part], labels=inside), layout([part], labels=overlap), layout([part], labels=sticks_out)) == [
        [], ["LAYOUT_LABEL_COLLISION"], ["LAYOUT_LABEL_COLLISION"]]


def test_a_part_row_in_line_with_another_board_wire_is_moved_off_it():
    # Live plan (2026-12-09): the HC-SR04 GND row sat at the height of board.GPIO4, so the GPIO4 -> TRIG run
    # and the GND run lay on one line in the wiring style and GPIO4 could not be traced.
    def e05(d):
        d["bom"]["components"] = [
            {"instance_id": "board", "id": "esp32_devkitc"},
            {"instance_id": "ultrasonic_sensor", "id": "hc_sr04"},
            {"instance_id": "echo_level_shifter", "id": "voltage_divider"}]
        pc = lambda a, b: {"from": {"instance_id": a[0], "pin": a[1]}, "to": {"instance_id": b[0], "pin": b[1]}}
        d["wiring"]["connections"] = [
            {**pc(("board", "GPIO4"), ("ultrasonic_sensor", "TRIG")), "signal": "digital"},
            {**pc(("ultrasonic_sensor", "ECHO"), ("echo_level_shifter", "IN")), "signal": "digital"},
            {**pc(("echo_level_shifter", "OUT"), ("board", "GPIO5")), "signal": "digital"}]
        d["wiring"]["power_connections"] = [pc(("board", "5V"), ("ultrasonic_sensor", "VCC")),
                                            pc(("board", "GND"), ("ultrasonic_sensor", "GND")),
                                            pc(("board", "GND"), ("echo_level_shifter", "GND"))]
    for style in ("wiring", "schematic"):
        out = run([plan_job("Measure distance with an ultrasonic sensor", "esp32_devkitc", e05, style)])[0]
        assert codes(out) == [] and out["wires"] == 6, style


# --- Plain circuits (no microcontroller): drawn around their main part --------------------------

def _plain_job(topology_id: str, style: str) -> dict:
    from app.topology import get_index

    record = get_index().get(topology_id)
    resp = pipeline.recommend(record["query_examples"][0], Constraints(board="none"), generator=pipeline.Generator(),
                              catalog=CAT)
    assert resp.spec.topology == topology_id, (topology_id, resp.spec.topology)
    hub = next(c.id for c in resp.bom.components if c.instance_id == resp.layout_hub)
    return {"resp": resp.model_dump(mode="json", by_alias=True), "pinout": CAT.hub_pinout(hub).model_dump(mode="json"),
            "catalog": CATALOG, "style": style}


@pytest.mark.parametrize("style", ["schematic", "wiring"])
def test_reference_circuits_draw_cleanly(style):
    from app.topology import get_index

    ids = [r["id"] for r in get_index().records if r.get("template")]
    jobs = [_plain_job(i, style) for i in ids]
    out = run(jobs)
    found = {n: [f'{i["code"]}: {i["message"]}' for i in o["issues"]] for n, o in zip(ids, out) if o["issues"]}
    assert found == {}
    for job, o in zip(jobs, out):
        w = job["resp"]["wiring"]
        assert o["wires"] == len(w["connections"]) + len(w["power_connections"])


@pytest.mark.parametrize("style", ["schematic", "wiring"])
def test_flight_controller_and_stm32_plans_draw_cleanly(style):
    texts = ["GPS'li, eve dönebilen bir quadcopter drone", "Black Pill ile servo ve OLED ekran",
             "STM32 Blue Pill ile hareket sensörü ve LED"]
    out = run([plan_job(t, style=style) for t in texts])
    assert [o["issues"] for o in out] == [[]] * len(texts)


@pytest.mark.parametrize("style", ["schematic", "wiring"])
def test_each_device_of_a_two_device_plan_draws_cleanly(style):
    """The page draws one device at a time around its own board (frontend `deviceResult`)."""
    from app import devices

    resp = pipeline.recommend("remote control car with nrf24 and a joystick", generator=pipeline.Generator(), catalog=CAT)
    jobs = []
    for dev in resp.bom.devices:
        bom = devices.split_bom(resp.bom, dev.id)
        part = resp.model_copy(update={"bom": bom, "wiring": devices.split_wiring(resp.bom, resp.wiring, dev.id),
                                       "layout_hub": f"board_{dev.id}"})
        board_id = next(c.id for c in bom.components if c.instance_id == f"board_{dev.id}")
        jobs.append({"resp": part.model_dump(mode="json", by_alias=True), "style": style, "catalog": CATALOG,
                     "pinout": CAT.pinout(board_id).model_dump(mode="json")})
    out = run(jobs)
    assert len(out) == 2 and [o["issues"] for o in out] == [[], []]
    for job, o in zip(jobs, out):
        w = job["resp"]["wiring"]
        assert o["wires"] == len(w["connections"]) + len(w["power_connections"]) > 0


@pytest.mark.parametrize("style", ["schematic", "wiring"])
def test_flight_controller_with_a_companion_computer_draws_cleanly(style):
    """The Pixhawk stays in the middle; the Raspberry Pi is a box with the pins the wiring uses."""
    job = plan_job("Kamerayla nesne tanıyan, GPS'li bir quadcopter drone; Raspberry Pi görüntüyü işlesin", style=style)
    assert job["pinout"]["board_id"] == "pixhawk_6c" and set(job["boards"]) == {"raspberry_pi_5"}
    out = run([job])[0]
    w = job["resp"]["wiring"]
    assert out["issues"] == [] and out["wires"] == len(w["connections"]) + len(w["power_connections"])
