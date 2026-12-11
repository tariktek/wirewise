"""The deterministic allocator must produce wiring that passes the wiring validator.

When evals/cases.json exists (Phase 7) the same check also runs on every scenario's mock BOM.
"""

import pytest

from app.catalog import get_catalog
from app.models import Bom, BomComponent
from app.pin_allocator import allocate_wiring
from app.wiring_validator import validate_wiring


def bom(*ids, connectivity=()) -> Bom:
    comps, seen = [], {}
    for cid in ids:
        seen[cid] = seen.get(cid, 0) + 1
        iid = "board" if not comps else f"{cid}{seen[cid]}"
        comps.append(BomComponent(instance_id=iid, id=cid))
    return Bom(components=comps, connectivity=list(connectivity))


DESIGNS = {
    "greenhouse": bom("esp32_devkitc", "soil_moisture_cap", "bme280", "relay_1ch", "water_pump_5v",
                      "diode_1n4007", "adapter_5v_2a", connectivity=["wifi"]),
    "distance_display": bom("esp32_devkitc", "hc_sr04", "voltage_divider", "ssd1306_oled"),
    "pico_solar_weather": bom("pico_w", "bme280", "bh1750", "battery_18650", "tp4056_charger",
                              "solar_panel_6v", connectivity=["wifi"]),
    "esp32_solar_weather": bom("esp32_devkitc", "bme280", "battery_18650", "tp4056_charger", "mt3608_boost",
                               "solar_panel_6v", connectivity=["wifi"]),
    "aquarium": bom("arduino_uno_r4_wifi", "ds18b20_waterproof", "resistor_4k7_pullup", "relay_1ch",
                    "ssd1306_oled", connectivity=["wifi"]),
    "voice_assistant": bom("esp32_s3_devkitc", "inmp441", "max98357a", "speaker_4ohm_3w", "adapter_5v_2a",
                           connectivity=["wifi"]),
    "pi_voice_camera": bom("raspberry_pi_5", "inmp441", "max98357a", "speaker_4ohm_3w", "pi_camera_v3"),
    "robot_car": bom("esp32_devkitc", "tb6612fng", "dc_motor_tt", "dc_motor_tt", "hc_sr04", "voltage_divider",
                     "battery_18650", "tp4056_charger", "mt3608_boost"),
    "led_effects": bom("esp32_devkitc", "ws2812b_strip", "resistor_330r", "capacitor_1000uf", "adapter_5v_2a",
                       "push_button"),
    "joystick_remote": bom("esp32_devkitc", "joystick_ky023", "push_button", connectivity=["wifi"]),
    "gps_tracker": bom("esp32_devkitc", "neo6m_gps", "sim7600_lte", "adapter_5v_2a", "capacitor_1000uf"),
    "lora_node": bom("pico_w", "rfm95w_lora", "sht31", "battery_18650", "tp4056_charger"),
    "gas_alarm_nano": bom("arduino_nano", "mq2", "hc_sr501", "led_5mm", "resistor_330r"),
    "bird_house_cam": bom("esp32_cam", "ov2640", "hc_sr501", connectivity=["wifi"]),
    "epaper_calendar": bom("esp32_devkitc", "epaper_29", "sht31", connectivity=["wifi"]),
    "heart_rate": bom("nucleo_f401re", "max30102", "ssd1306_oled"),
    "energy_meter": bom("esp32_devkitc", "ina219", "ssd1306_oled", connectivity=["wifi"]),
    "vibration_gas": bom("esp32_devkitc", "mq2", "voltage_divider", "adxl345", connectivity=["wifi"]),
    "two_tof_with_mux": bom("esp32_devkitc", "vl53l0x", "vl53l0x", "tca9548a"),
    "pico_servo": bom("pico_w", "sg90_servo", "hc_sr501", "adapter_5v_2a"),
    "blackpill_servo_oled": bom("blackpill_f411", "sg90_servo", "ssd1306_oled", "adapter_5v_2a"),
    "bluepill_gps_led": bom("bluepill_f103", "neo6m_gps", "led_5mm", "resistor_330r"),
    "quadcopter": bom("pixhawk_6c", "holybro_pm02_v3", "lipo_3s_2200", *["esc_30a_blheli"] * 4,
                      *["brushless_2212_920kv"] * 4, "holybro_m10_gps", "elrs_receiver"),
}


@pytest.mark.parametrize("name", DESIGNS)
def test_allocated_wiring_is_valid(name):
    b = DESIGNS[name]
    result = validate_wiring(b, allocate_wiring(b))
    assert result.errors == [], [f"{i.code}: {i.message}" for i in result.errors]


@pytest.mark.parametrize("name", DESIGNS)
def test_allocation_is_deterministic(name):
    b = DESIGNS[name]
    assert allocate_wiring(b).model_dump() == allocate_wiring(b).model_dump()


def pins_of(wiring, iid):
    out = {}
    for c in wiring.connections + wiring.power_connections:
        for a, b in ((c.from_, c.to), (c.to, c.from_)):
            if a.instance_id == iid:
                out.setdefault(a.pin, []).append(f"{b.instance_id}.{b.pin}")
    return out


def test_echo_goes_through_divider():
    w = allocate_wiring(DESIGNS["distance_display"])
    assert pins_of(w, "hc_sr041")["ECHO"] == ["voltage_divider1.IN"]
    assert pins_of(w, "hc_sr041")["VCC"] == ["board.5V"]


def test_analog_uses_adc1_with_wifi():
    w = allocate_wiring(DESIGNS["greenhouse"])
    board_pin = pins_of(w, "soil_moisture_cap1")["AOUT"][0].split(".")[1]
    assert "adc1" in get_catalog().pinout("esp32_devkitc").pin(board_pin).caps


def test_i2c_on_default_pins():
    w = allocate_wiring(DESIGNS["greenhouse"])
    assert pins_of(w, "bme2801")["SDA"] == ["board.GPIO21"]
    assert w.firmware_pin_map["I2C_SCL"] == "GPIO22"


def test_pump_switched_by_relay_from_external_supply():
    w = allocate_wiring(DESIGNS["greenhouse"])
    relay = pins_of(w, "relay_1ch1")
    assert relay["COM"] == ["adapter_5v_2a1.+5V"] and relay["NO"][0] == "water_pump_5v1.M+"
    assert "diode_1n40071.K" in pins_of(w, "water_pump_5v1")["M+"]


def test_same_address_sensors_go_on_mux_channels():
    w = allocate_wiring(DESIGNS["two_tof_with_mux"])
    assert pins_of(w, "vl53l0x1")["SDA"] == ["tca9548a1.SD0"]
    assert pins_of(w, "vl53l0x2")["SDA"] == ["tca9548a1.SD1"]


def test_pi_i2s_uses_pcm_pins():
    w = allocate_wiring(DESIGNS["pi_voice_camera"])
    assert pins_of(w, "inmp4411")["SCK"] == ["board.GPIO18"]
    assert pins_of(w, "max98357a1")["DIN"] == ["board.GPIO21"]
    assert pins_of(w, "pi_camera_v31")["CSI"] == ["board.CAM0"]


def test_motor_driver_channels_and_supply():
    w = allocate_wiring(DESIGNS["robot_car"])
    drv = pins_of(w, "tb6612fng1")
    assert drv["AO1"] == ["dc_motor_tt1.M+"] and drv["BO1"] == ["dc_motor_tt2.M+"]
    assert drv["VM"] == ["mt3608_boost1.VOUT+"]


def test_no_strapping_pins_in_simple_designs():
    po = get_catalog().pinout("esp32_devkitc")
    for name in ("greenhouse", "epaper_calendar", "robot_car", "led_effects"):
        w = allocate_wiring(DESIGNS[name])
        used = {c.to.pin for c in w.connections if c.to.instance_id == "board"}
        assert not [p for p in used if {"strapping", "boot_sensitive"} & set(po.pin(p).caps)], name


def test_bom_without_board():
    w = allocate_wiring(Bom(components=[BomComponent(instance_id="s1", id="bme280")]))
    assert w.connections == []


def test_eval_mock_boms_allocate_cleanly():
    from pathlib import Path
    cases = Path(__file__).resolve().parent.parent / "evals" / "cases.json"
    try:
        from app.mock_llm import mock_bom  # Phase 4
    except ImportError:
        pytest.skip("mock_llm not written yet (Phase 4)")
    if not cases.exists():
        pytest.skip("evals/cases.json not written yet (Phase 7)")
    import json
    for case in json.loads(cases.read_text(encoding="utf-8")):
        b = mock_bom(case["description"])
        if not any(get_catalog().get(c.id).category == "board" for c in b.components):
            continue
        r = validate_wiring(b, allocate_wiring(b))
        assert r.errors == [], (case["id"], [i.code for i in r.errors])


def test_switches_avoid_input_only_pins():
    b = DESIGNS["joystick_remote"]
    w = allocate_wiring(b)
    po = get_catalog().pinout("esp32_devkitc")
    pins = {(c.from_.instance_id, c.from_.pin): c.to.pin for c in w.connections}
    for key in (("joystick_ky0231", "SW"), ("push_button1", "1")):
        assert "input_only" not in po.pin(pins[key]).caps
    assert {"adc1"} <= set(po.pin(pins[("joystick_ky0231", "VRx")]).caps)  # ADC1 while WiFi is on


def test_quadcopter_goes_socket_by_socket():
    w = allocate_wiring(DESIGNS["quadcopter"])
    pm = pins_of(w, "holybro_pm02_v31")
    assert pm["5V"] == ["board.POWER1_5V"] and pm["CURRENT"] == ["board.POWER1_CURRENT"]
    assert pm["IN+"] == ["lipo_3s_22001.BAT+"]
    for k in range(1, 5):
        esc = pins_of(w, f"esc_30a_blheli{k}")
        assert esc["SIG"] == [f"board.MAIN{k}"] and esc["BAT+"] == ["holybro_pm02_v31.OUT+"]
        assert esc["A"] == [f"brushless_2212_920kv{k}.A"]
    assert pins_of(w, "holybro_m10_gps1")["TX"] == ["board.GPS1_RX"]
    assert pins_of(w, "elrs_receiver1")["TX"] == ["board.TELEM2_RX"]
    # the battery never reaches the board directly, and no generic battery chain is planned
    assert not any(c.to.instance_id == "board" and c.from_.instance_id == "lipo_3s_22001"
                   for c in w.connections + w.power_connections)
