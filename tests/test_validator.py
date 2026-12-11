import pytest

from app.models import Bom, BomComponent, Constraints, PartRequest
from app.validator import validate_bom


def bom(*parts, connectivity=()) -> Bom:
    """parts: 'catalog_id', ('catalog_id', qty) or ('catalog_id', qty, interface)."""
    comps, seen = [], {}
    for p in parts:
        cid, qty, iface = (p, 1, "") if isinstance(p, str) else (*p, "")[:3]
        seen[cid] = seen.get(cid, 0) + 1
        iid = "board" if cid in BOARDS and seen[cid] == 1 else f"{cid}{seen[cid]}"
        comps.append(BomComponent(instance_id=iid, id=cid, quantity=qty, interface=iface))
    return Bom(components=comps, connectivity=list(connectivity))


BOARDS = {"esp32_devkitc", "esp32_s3_devkitc", "esp32_cam", "pico_w", "arduino_uno_r4_wifi",
          "arduino_nano", "raspberry_pi_5", "nucleo_f401re"}


def codes(result, level=None):
    groups = {"error": result.errors, "warning": result.warnings, "info": result.info}
    items = groups[level] if level else result.errors + result.warnings + result.info
    return [i.code for i in items]


def issue(result, code):
    return next(i for i in result.errors + result.warnings + result.info if i.code == code)


# --- a realistic clean design produces no errors or warnings ---------------------------------

def test_clean_greenhouse_design():
    r = validate_bom(bom("esp32_devkitc", "soil_moisture_cap", "bme280", "relay_1ch",
                         "water_pump_5v", "adapter_5v_2a", connectivity=["wifi"]))
    assert r.errors == [] and r.warnings == []


# --- UNKNOWN_COMPONENT ------------------------------------------------------------------------

def test_unknown_component():
    r = validate_bom(bom("esp32_devkitc", "dht11"))
    assert codes(r, "error") == ["UNKNOWN_COMPONENT"]
    assert issue(r, "UNKNOWN_COMPONENT").instance_ids == ["dht111"]


def test_known_components_pass():
    assert "UNKNOWN_COMPONENT" not in codes(validate_bom(bom("esp32_devkitc", "dht22")))


# --- DUPLICATE_INSTANCE_ID ----------------------------------------------------------------------

def test_duplicate_instance_id():
    b = Bom(components=[BomComponent(instance_id="board", id="pico_w"),
                        BomComponent(instance_id="s1", id="bme280"),
                        BomComponent(instance_id="s1", id="sht31")])
    r = validate_bom(b)
    assert "DUPLICATE_INSTANCE_ID" in codes(r, "error")
    assert issue(r, "DUPLICATE_INSTANCE_ID").instance_ids == ["s1"]


def test_unique_instance_ids_pass():
    assert "DUPLICATE_INSTANCE_ID" not in codes(validate_bom(bom("pico_w", "bme280", "sht31")))


# --- NO_BOARD / MULTIPLE_BOARDS -----------------------------------------------------------------

def test_no_board():
    assert codes(validate_bom(bom("bme280")), "error") == ["NO_BOARD"]


def test_multiple_boards():
    r = validate_bom(bom("esp32_devkitc", "pico_w"))
    assert codes(r, "warning") == ["MULTIPLE_BOARDS"]
    assert codes(validate_bom(bom(("esp32_devkitc", 2))), "warning") == ["MULTIPLE_BOARDS"]


def test_single_board_passes():
    r = validate_bom(bom("esp32_devkitc"))
    assert "NO_BOARD" not in codes(r) and "MULTIPLE_BOARDS" not in codes(r)


# --- LOGIC_LEVEL_MISMATCH -----------------------------------------------------------------------

def test_5v_sensor_on_3v3_board():
    r = validate_bom(bom("esp32_devkitc", "hc_sr04"))
    assert codes(r, "warning") == ["LOGIC_LEVEL_MISMATCH"]
    assert issue(r, "LOGIC_LEVEL_MISMATCH").instance_ids == ["hc_sr041"]


@pytest.mark.parametrize("fix", ["voltage_divider", "level_shifter_bss138"])
def test_level_fix_clears_mismatch(fix):
    assert "LOGIC_LEVEL_MISMATCH" not in codes(validate_bom(bom("esp32_devkitc", "hc_sr04", fix)))


def test_5v_sensor_on_5v_board_passes():
    assert "LOGIC_LEVEL_MISMATCH" not in codes(validate_bom(bom("arduino_nano", "hc_sr04")))


def test_3v3_output_on_3v3_board_passes():
    # HC-SR501 needs 5V supply but drives a 3.3V output.
    assert "LOGIC_LEVEL_MISMATCH" not in codes(validate_bom(bom("pico_w", "hc_sr501")))


# --- I2C_ADDRESS_CONFLICT -----------------------------------------------------------------------

def test_two_vl53l0x_conflict():
    r = validate_bom(bom("esp32_devkitc", ("vl53l0x", 2)))
    assert codes(r, "warning") == ["I2C_ADDRESS_CONFLICT"]


def test_overlapping_pools_conflict():
    # INA219 x4 takes 0x40/41/44/45, leaving nothing for an SHT31 (0x44/45).
    r = validate_bom(bom("esp32_devkitc", ("ina219", 4), "sht31"))
    assert "I2C_ADDRESS_CONFLICT" in codes(r)


def test_two_bme280_fit_in_two_addresses():
    assert "I2C_ADDRESS_CONFLICT" not in codes(validate_bom(bom("esp32_devkitc", ("bme280", 2))))


def test_overlapping_pools_that_fit_pass():
    # INA219 x2 can use 0x40/0x41 so both SHT31 addresses stay free.
    assert "I2C_ADDRESS_CONFLICT" not in codes(validate_bom(bom("esp32_devkitc", ("ina219", 2), ("sht31", 2))))


def test_mux_clears_conflict():
    assert "I2C_ADDRESS_CONFLICT" not in codes(validate_bom(bom("esp32_devkitc", ("vl53l0x", 3), "tca9548a")))


def test_spi_mode_device_not_counted():
    assert "I2C_ADDRESS_CONFLICT" not in codes(
        validate_bom(bom("esp32_devkitc", ("bme280", 2), ("bme280", 1, "spi"))))


# --- INSUFFICIENT_ADC ---------------------------------------------------------------------------

def test_no_adc_on_pi():
    r = validate_bom(bom("raspberry_pi_5", "soil_moisture_cap"))
    assert codes(r, "error") == ["INSUFFICIENT_ADC"]


def test_too_many_analog_on_pico():
    assert "INSUFFICIENT_ADC" in codes(validate_bom(bom("pico_w", ("soil_moisture_cap", 4))))


def test_esp32_cam_no_adc_with_wifi():
    r = validate_bom(bom("esp32_cam", "soil_moisture_cap", connectivity=["wifi"]))
    assert "INSUFFICIENT_ADC" in codes(r)
    assert "WiFi" in issue(r, "INSUFFICIENT_ADC").message
    # Without WiFi the ADC2 pins work.
    assert "INSUFFICIENT_ADC" not in codes(validate_bom(bom("esp32_cam", "soil_moisture_cap")))


def test_wifi_from_constraints():
    r = validate_bom(bom("esp32_cam", "soil_moisture_cap"), constraints=Constraints(wireless="wifi"))
    assert "INSUFFICIENT_ADC" in codes(r)


def test_enough_adc_passes():
    assert "INSUFFICIENT_ADC" not in codes(validate_bom(bom("pico_w", ("soil_moisture_cap", 3))))


def test_two_axis_joystick_needs_two_channels():
    # Pico W has 3 ADC inputs: one joystick (2) + one soil sensor fits, two joysticks (4) do not.
    assert "INSUFFICIENT_ADC" not in codes(validate_bom(bom("pico_w", "joystick_ky023", "soil_moisture_cap")))
    assert "INSUFFICIENT_ADC" in codes(validate_bom(bom("pico_w", ("joystick_ky023", 2))))


# --- MISSING_INTERFACE --------------------------------------------------------------------------

@pytest.mark.parametrize("board,part", [
    ("arduino_nano", "inmp441"),          # no I2S
    ("esp32_devkitc", "pi_camera_v3"),    # no CSI
    ("esp32_cam", "pi_camera_v3"),        # camera connector is not CSI
    ("raspberry_pi_5", "ov2640"),         # OV2640 only on ESP32-CAM
])
def test_missing_interface(board, part):
    assert "MISSING_INTERFACE" in codes(validate_bom(bom(board, part)), "error")


@pytest.mark.parametrize("board,part", [
    ("esp32_s3_devkitc", "inmp441"),
    ("pico_w", "max98357a"),
    ("raspberry_pi_5", "pi_camera_v3"),
    ("esp32_cam", "ov2640"),
])
def test_interface_available(board, part):
    assert "MISSING_INTERFACE" not in codes(validate_bom(bom(board, part)))


# --- UART_SHORTAGE ------------------------------------------------------------------------------

def test_uart_shortage_on_nano():
    assert "UART_SHORTAGE" in codes(validate_bom(bom("arduino_nano", "neo6m_gps")), "warning")


def test_uart_shortage_three_devices_on_esp32():
    r = validate_bom(bom("esp32_devkitc", ("neo6m_gps", 2), "sim7600_lte", "adapter_5v_2a"))
    assert "UART_SHORTAGE" in codes(r)


def test_enough_uarts_pass():
    r = validate_bom(bom("esp32_devkitc", "neo6m_gps", "sim7600_lte", "adapter_5v_2a"))
    assert "UART_SHORTAGE" not in codes(r)


# --- HIGH_CURRENT_LOAD --------------------------------------------------------------------------

@pytest.mark.parametrize("load", ["sg90_servo", "water_pump_5v", "ws2812b_strip", "sim7600_lte"])
def test_high_current_without_supply(load):
    r = validate_bom(bom("esp32_devkitc", load))
    assert "HIGH_CURRENT_LOAD" in codes(r, "warning")


@pytest.mark.parametrize("supply", ["adapter_5v_2a", "battery_18650", "mp1584_buck"])
def test_external_supply_clears_high_current(supply):
    assert "HIGH_CURRENT_LOAD" not in codes(validate_bom(bom("esp32_devkitc", "sg90_servo", supply)))


def test_small_loads_pass():
    assert "HIGH_CURRENT_LOAD" not in codes(validate_bom(bom("esp32_devkitc", "relay_1ch", "bme280")))


# --- POWER_BUDGET -------------------------------------------------------------------------------

def test_power_budget_over_usb():
    # 80 + 2*150 (MQ-2 heaters) + 180 (pump) = 560 mA typical
    r = validate_bom(bom("esp32_devkitc", ("mq2", 2), "water_pump_5v"))
    assert "POWER_BUDGET" in codes(r, "warning")


def test_power_budget_with_adapter_passes():
    r = validate_bom(bom("esp32_devkitc", ("mq2", 2), "water_pump_5v", "adapter_5v_2a"))
    assert "POWER_BUDGET" not in codes(r)


def test_power_budget_small_design_passes():
    assert "POWER_BUDGET" not in codes(validate_bom(bom("esp32_devkitc", "bme280", "ssd1306_oled")))


# --- BATTERY_RUNTIME ----------------------------------------------------------------------------

def test_battery_runtime_info():
    r = validate_bom(bom("esp32_devkitc", "bme280", "battery_18650", "tp4056_charger"))
    assert codes(r, "info") == ["BATTERY_RUNTIME"]
    # 2600 mAh * 0.8 / (80 + 1) mA ~= 26 h
    assert "~26 h" in issue(r, "BATTERY_RUNTIME").message


def test_short_flight_runtime_is_in_minutes():
    r = validate_bom(bom("pixhawk_6c", "holybro_pm02_v3", "lipo_3s_2200", *["esc_30a_blheli"] * 4,
                         *["brushless_2212_920kv"] * 4))
    msg = issue(r, "BATTERY_RUNTIME").message
    assert " min " in msg and "Deep sleep" not in msg


def test_no_battery_no_runtime():
    assert codes(validate_bom(bom("esp32_devkitc", "bme280")), "info") == []


# --- result shape -------------------------------------------------------------------------------

def test_issue_fields():
    r = validate_bom(bom("esp32_devkitc", "hc_sr04"))
    i = r.warnings[0]
    assert i.level == "warning" and i.code and i.message and i.instance_ids


# --- rule 13: part requests the part finder can look up (Phase 16) ----------------------------------

def requesting(what, connects=("VCC", "GND")):
    b = bom("esp32_devkitc")
    b.part_requests = [PartRequest(request_id="x", what=what, connects=list(connects))]
    return validate_bom(b)


def test_specific_electrical_request_passes():
    assert "PART_REQUEST_INVALID" not in codes(requesting("RS-775 12V brushed DC motor", ("M+", "M-")))
    assert "PART_REQUEST_INVALID" not in codes(requesting("BTS7960 43A H-bridge motor driver module"))


def test_vague_mechanical_or_wireless_requests_fail():
    assert "too vague" in issue(requesting("Force feedback DC motor", ("M+", "M-")), "PART_REQUEST_INVALID").message
    assert "mechanical" in issue(requesting("Steering wheel rim 300mm"), "PART_REQUEST_INVALID").message
    assert "no wires" in issue(requesting("BMP388 sensor", ()), "PART_REQUEST_INVALID").message


def test_model_numbers_and_standard_sizes_count():
    from app.validator import has_model_number
    for what in ("RS-775 12V brushed DC motor", "JGB37-520 encoder gear motor", "NEMA 17 stepper", "HX711 amplifier",
                 "28BYJ-48 stepper", "775 motor 24 V"):
        assert has_model_number(what), what


def test_a_rating_alone_is_not_a_model():
    from app.validator import has_model_number
    for what in ("24V high-torque DC motor with encoder", "12 V motor", "10k potentiometer", "5mm LED", "Force feedback DC motor"):
        assert not has_model_number(what), what
    assert "too vague" in issue(requesting("24V high-torque DC motor", ("M+", "M-")), "PART_REQUEST_INVALID").message


def test_unrequested_parts_flags_electrical_items_only():
    from app.validator import unrequested_parts
    b = bom("esp32_devkitc")
    b.missing_from_catalog = ["Force feedback DC motor", "24V güç kaynağı", "Steering wheel rim", "Pedal mechanism"]
    flagged = [i.message.split("'")[1] for i in unrequested_parts(b)]
    assert flagged == ["Force feedback DC motor", "24V güç kaynağı"]
    assert all(i.code == "PART_NOT_REQUESTED" for i in unrequested_parts(b))


def test_unrequested_parts_leave_accessories_of_electrical_parts_alone():
    from app.validator import unrequested_parts
    b = bom("esp32_devkitc")
    b.missing_from_catalog = ["Enclosure for the ESP32 board", "USB-C cable", "SG90 servo mounting bracket",
                              "LED diffuser", "18650 battery holder", "Plastik lamba muhafazası", "Sensör kablosu",
                              "Active buzzer module", "Hoparlör"]
    flagged = [i.message.split("'")[1] for i in unrequested_parts(b)]
    assert flagged == ["Active buzzer module", "Hoparlör"]


# --- QUANTITY_NEEDS_INSTANCES ----------------------------------------------------------------------

def test_three_buttons_on_one_line_need_three_instances():
    # Seen with Haiku: btn_set x3 with one GPIO wired; the other two buttons were never connected.
    r = validate_bom(bom("esp32_devkitc", ("push_button", 3), ("dc_motor_tt", 2)))
    assert codes(r, "error") == ["QUANTITY_NEEDS_INSTANCES", "QUANTITY_NEEDS_INSTANCES"]
    assert "push_button1_1" in issue(r, "QUANTITY_NEEDS_INSTANCES").message


def test_packs_and_parallel_parts_may_share_a_line():
    r = validate_bom(bom("esp32_devkitc", ("battery_18650", 2), ("capacitor_1000uf", 2), "push_button",
                         "push_button"))
    assert "QUANTITY_NEEDS_INSTANCES" not in codes(r)
