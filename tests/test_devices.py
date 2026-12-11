"""Projects of separate devices (app/devices.py): each device is checked like a one-board plan, no wire runs
between devices, and the devices share a kind of radio."""

import json

import pytest

from app.catalog import get_catalog
from app.exporters import to_markdown, to_wokwi
from app.mock_llm import mock_devices
from app.models import Bom, BomComponent, Connection, Device, PinRef, ProductSpec, Wiring
from app.pipeline import recommend
from app.validator import validate_bom
from app.wiring_validator import validate_wiring

DEVICES = [Device(id="tx", name="Transmitter"), Device(id="rx", name="Receiver")]


def comp(iid, cid, device=""):
    return BomComponent(instance_id=iid, id=cid, device=device)


def lora_pair(rx_radio=True, rx_board="esp32_devkitc") -> Bom:
    comps = [comp("board_tx", "esp32_devkitc", "tx"), comp("lora_tx", "rfm95w_lora", "tx"),
             comp("board_rx", rx_board, "rx")]
    if rx_radio:
        comps.append(comp("lora_rx", "rfm95w_lora", "rx"))
    return Bom(components=comps, devices=DEVICES)


def edge(a, b):
    (ia, pa), (ib, pb) = a.split(".", 1), b.split(".", 1)
    return Connection.model_validate({"from": PinRef(instance_id=ia, pin=pa), "to": PinRef(instance_id=ib, pin=pb)})


def lora_wires(radio, board):
    pins = [("3.3V", "3V3"), ("GND", "GND"), ("SCK", "GPIO18"), ("MISO", "GPIO19"), ("MOSI", "GPIO23"),
            ("NSS", "GPIO5"), ("RESET", "GPIO14"), ("DIO0", "GPIO26"), ("DIO1", "GPIO27")]
    return [edge(f"{radio}.{p}", f"{board}.{b}") for p, b in pins]


def codes(result, level=None):
    groups = {"error": result.errors, "warning": result.warnings, "info": result.info}
    return [i.code for i in (groups[level] if level else result.errors + result.warnings + result.info)]


# --- BOM ------------------------------------------------------------------------------------------

def test_two_devices_each_with_a_board_are_not_multiple_boards():
    r = validate_bom(lora_pair())
    assert "MULTIPLE_BOARDS" not in codes(r) and "NO_BOARD" not in codes(r)
    assert "RADIO_UNPAIRED" not in codes(r) and "DEVICE_UNKNOWN" not in codes(r)


def test_one_board_plan_with_two_boards_still_warns():
    """Negative: without devices, two boards are still one plan with an extra board."""
    bom = Bom(components=[BomComponent(instance_id="board", id="esp32_devkitc"),
                          BomComponent(instance_id="board2", id="arduino_nano")])
    assert "MULTIPLE_BOARDS" in codes(validate_bom(bom))


def test_each_device_needs_its_own_board():
    bom = lora_pair()
    bom.components = [c for c in bom.components if c.instance_id != "board_rx"]
    r = validate_bom(bom)
    no_board = [i for i in r.errors if i.code == "NO_BOARD"]
    assert len(no_board) == 1 and no_board[0].message.startswith("[Receiver]")


def test_part_without_a_known_device():
    bom = lora_pair()
    bom.components.append(comp("led1", "led_5mm", "car"))
    assert "DEVICE_UNKNOWN" in codes(validate_bom(bom), "error")
    assert "DEVICE_UNKNOWN" not in codes(validate_bom(lora_pair()))


def test_radio_without_a_partner_device():
    r = validate_bom(lora_pair(rx_radio=False, rx_board="arduino_nano"))
    unpaired = [i for i in r.warnings if i.code == "RADIO_UNPAIRED"]
    assert unpaired and {"Transmitter", "Receiver"} & {i.message.split(" has")[0] for i in unpaired}


def test_two_wifi_boards_pair_without_a_radio_module():
    """ESP32 to ESP32 (ESP-NOW / WiFi) is a pair even with no radio module."""
    bom = Bom(components=[comp("board_tx", "esp32_devkitc", "tx"), comp("board_rx", "esp32_devkitc", "rx")],
              devices=DEVICES)
    assert "RADIO_UNPAIRED" not in codes(validate_bom(bom))


# --- Wiring ---------------------------------------------------------------------------------------

def test_each_device_wired_on_its_own_board_is_clean():
    wiring = Wiring(connections=lora_wires("lora_tx", "board_tx") + lora_wires("lora_rx", "board_rx"))
    assert codes(validate_wiring(lora_pair(), wiring), "error") == []


def test_wire_between_devices_is_an_error():
    wiring = Wiring(connections=lora_wires("lora_tx", "board_tx") + lora_wires("lora_rx", "board_rx")
                    + [edge("lora_tx.DIO1", "board_rx.GPIO33")])
    r = validate_wiring(lora_pair(), wiring)
    assert codes(r, "error") == ["CROSS_DEVICE_WIRE"]


def test_findings_name_their_device():
    rx = [w for w in lora_wires("lora_rx", "board_rx") if w.from_.pin != "NSS"]  # chip select left out
    wiring = Wiring(connections=lora_wires("lora_tx", "board_tx") + rx)
    r = validate_wiring(lora_pair(), wiring)
    msgs = [i.message for i in r.errors]
    assert msgs and all(m.startswith("[Receiver]") for m in msgs)


# --- Offline planner, end to end ------------------------------------------------------------------

RF_TR = "LoRa verici ve alıcı yapmak istiyorum, vericide sıcaklık sensörü olsun alıcıda OLED ekran"
CAR_EN = "remote control car with nrf24 and a joystick"


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setenv("MOCK_LLM", "1")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


@pytest.mark.parametrize("description, ids", [(RF_TR, ["tx", "rx"]), (CAR_EN, ["remote", "vehicle"]),
                                              ("LoRa sensor node with soil moisture and a gateway with an OLED",
                                               ["node", "gateway"])])
def test_offline_plan_of_two_devices_is_clean(offline, description, ids):
    resp = recommend(description)
    assert [d.id for d in resp.bom.devices] == ids
    boards = {c.instance_id: c.device for c in resp.bom.components
              if get_catalog().get(c.id).category == "board"}
    assert boards == {f"board_{i}": i for i in ids}
    assert resp.validation["bom"].errors == [] and resp.validation["wiring"].errors == []
    assert resp.wiring.connections and "CROSS_DEVICE_WIRE" not in codes(resp.validation["wiring"])


def test_offline_remote_runs_on_a_battery_and_the_car_has_motors(offline):
    resp = recommend(CAR_EN)
    by_dev = {d: {c.id for c in resp.bom.components if c.device == d} for d in ("remote", "vehicle")}
    assert {"joystick_ky023", "battery_18650"} <= by_dev["remote"]
    assert {"tb6612fng", "dc_motor_tt"} <= by_dev["vehicle"] and "joystick_ky023" not in by_dev["vehicle"]


@pytest.mark.parametrize("description", ["drone with an rc remote control and receiver",
                                         "remote monitoring of my greenhouse over WiFi",
                                         "a doorbell that notifies my phone"])
def test_one_device_requests_stay_one_device(description):
    assert mock_devices(description) == []


def test_wiring_context_gives_every_board_of_a_plan_of_devices():
    ctx = json.loads(get_catalog().wiring_context(["esp32_devkitc", "arduino_nano"], ["esp32_devkitc", "rfm95w_lora"]))
    assert [b["board_id"] for b in ctx["boards"]] == ["esp32_devkitc", "arduino_nano"]
    assert [c["id"] for c in ctx["components"]] == ["rfm95w_lora"]
    single = json.loads(get_catalog().wiring_context("esp32_devkitc", ["rfm95w_lora"]))
    assert single["board"]["board_id"] == "esp32_devkitc" and "boards" not in single


def test_exports_name_the_devices(offline):
    resp = recommend(RF_TR)
    md = to_markdown(resp)
    assert "## Devices" in md and "| Verici |" in md and "| Alıcı |" in md
    rx = to_wokwi(resp, "rx")
    ids = {p["id"] for p in rx.diagram["parts"]}
    assert "board_rx" in ids and "board_tx" not in ids and not any(i.startswith("tx_") for i in ids)
    assert rx.skipped_parts == ["rx_lora1"]  # Wokwi has no RFM95W: only its wires are dropped
    assert any("Device 'rx' only" in n for n in rx.notes)


def test_spec_writer_copies_devices_into_the_bom():
    from app.graph import tidy_bom
    spec = ProductSpec(devices=DEVICES)
    bom = Bom(components=[comp("board_tx", "esp32_devkitc", "tx")])
    tidy_bom({"spec": spec.model_dump(mode="json")}, bom)
    assert [d.id for d in bom.devices] == ["tx", "rx"]
    one = Bom(components=[comp("board", "esp32_devkitc")])
    tidy_bom({"spec": ProductSpec().model_dump(mode="json")}, one)
    assert one.devices == []
