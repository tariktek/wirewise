import pytest

from app.models import Bom, BomComponent, Connection, Constraints, PinRef, Via, Wiring
from app.wiring_validator import validate_wiring


def make_bom(board: str, parts: dict[str, str], connectivity=()) -> Bom:
    comps = [BomComponent(instance_id="board", id=board)]
    comps += [BomComponent(instance_id=iid, id=cid) for iid, cid in parts.items()]
    return Bom(components=comps, connectivity=list(connectivity))


def edge(a: str, b: str, *vias: str) -> Connection:
    (ia, pa), (ib, pb) = a.split(".", 1), b.split(".", 1)
    return Connection.model_validate({"from": PinRef(instance_id=ia, pin=pa), "to": PinRef(instance_id=ib, pin=pb),
                                      "via": [Via(instance_id=v) for v in vias]})


def check(board, parts, edges, connectivity=(), constraints=None):
    bom = make_bom(board, parts, connectivity)
    return validate_wiring(bom, Wiring(connections=edges), constraints=constraints)


def codes(r, level=None):
    groups = {"error": r.errors, "warning": r.warnings, "info": r.info}
    return [i.code for i in (groups[level] if level else r.errors + r.warnings + r.info)]


BME = {"bme1": "bme280"}
BME_WIRED = [edge("bme1.VIN", "board.3V3"), edge("bme1.GND", "board.GND"),
             edge("bme1.SDA", "board.GPIO21"), edge("bme1.SCL", "board.GPIO22")]


def powered(iid, vcc="VCC", rail="3V3"):
    return [edge(f"{iid}.{vcc}", f"board.{rail}"), edge(f"{iid}.GND", "board.GND")]


def test_clean_i2c_sensor():
    r = check("esp32_devkitc", BME, BME_WIRED)
    assert codes(r) == []


# --- UNKNOWN_INSTANCE / UNKNOWN_PIN --------------------------------------------------------------

def test_unknown_instance():
    r = check("esp32_devkitc", BME, BME_WIRED + [edge("ghost.SDA", "board.GPIO21")])
    assert codes(r, "error") == ["UNKNOWN_INSTANCE"]
    r = check("esp32_devkitc", BME, BME_WIRED[:2] + [edge("bme1.SDA", "board.GPIO21", "r_missing"),
                                                     BME_WIRED[3]])
    assert codes(r, "error") == ["UNKNOWN_INSTANCE"]


def test_unknown_pin():
    r = check("esp32_devkitc", BME, BME_WIRED + [edge("bme1.DATA", "board.GPIO25")])
    assert codes(r, "error") == ["UNKNOWN_PIN"]
    r = check("esp32_devkitc", BME, BME_WIRED[:3] + [edge("bme1.SCL", "board.GPIO99")])
    assert "UNKNOWN_PIN" in codes(r, "error")


def test_known_refs_pass():
    assert not {"UNKNOWN_PIN", "UNKNOWN_INSTANCE"} & set(codes(check("esp32_devkitc", BME, BME_WIRED)))


# --- FORBIDDEN_PIN ------------------------------------------------------------------------------

def test_forbidden_pin():
    r = check("esp32_devkitc", {"dht1": "dht22"}, powered("dht1") + [edge("dht1.DATA", "board.GPIO6")])
    assert "FORBIDDEN_PIN" in codes(r, "error")


def test_allowed_pin():
    r = check("esp32_devkitc", {"dht1": "dht22"}, powered("dht1") + [edge("dht1.DATA", "board.GPIO27")])
    assert codes(r) == []


# --- PIN_CONFLICT -------------------------------------------------------------------------------

def test_two_signals_on_one_pin():
    parts = {"dht1": "dht22", "relay1": "relay_1ch"}
    edges = powered("dht1") + powered("relay1", rail="5V") + [
        edge("dht1.DATA", "board.GPIO27"), edge("relay1.IN", "board.GPIO27")]
    assert "PIN_CONFLICT" in codes(check("esp32_devkitc", parts, edges), "error")


def test_board_pins_shorted():
    r = check("esp32_devkitc", BME, BME_WIRED + [edge("board.GPIO25", "board.GPIO26")])
    assert "PIN_CONFLICT" in codes(r, "error")


def test_shared_i2c_bus_is_not_a_conflict():
    parts = {"bme1": "bme280", "oled1": "ssd1306_oled"}
    edges = BME_WIRED + powered("oled1") + [edge("oled1.SDA", "board.GPIO21"), edge("oled1.SCL", "board.GPIO22")]
    assert codes(check("esp32_devkitc", parts, edges)) == []


BAT_MON = {"bat1": "battery_18650", "chg1": "tp4056_charger", "boost1": "mt3608_boost", "div1": "voltage_divider"}
BAT_MON_EDGES = [edge("bat1.BAT+", "chg1.B+"), edge("bat1.BAT-", "chg1.B-"), edge("chg1.OUT+", "boost1.VIN+"),
                 edge("chg1.OUT-", "boost1.VIN-"), edge("chg1.OUT-", "board.GND"), edge("boost1.VOUT+", "board.5V"),
                 edge("boost1.VOUT-", "board.GND"), edge("chg1.OUT+", "div1.IN"), edge("div1.GND", "board.GND")]


def test_battery_voltage_read_through_a_divider_is_one_signal():
    edges = BAT_MON_EDGES + [edge("div1.OUT", "board.GPIO34")]
    assert "PIN_CONFLICT" not in codes(check("esp32_devkitc", BAT_MON, edges), "error")


def test_divider_reading_a_rail_that_also_feeds_a_load_is_one_signal():
    # Seen with Haiku (h16 alarm panel): a divider watching the 12V adapter, which also feeds a siren's M+.
    parts = {"ps": "adapter_12v_3a", "fan": "fan_12v", "q": "irlz44n_mosfet", "div1": "voltage_divider"}
    edges = [edge("ps.+12V", "fan.FAN+"), edge("ps.GND", "board.GND"), edge("ps.+12V", "div1.IN"),
             edge("div1.GND", "board.GND"), edge("div1.OUT", "board.GPIO34")]
    assert "PIN_CONFLICT" not in codes(check("esp32_devkitc", parts, edges), "error")


def test_divider_reading_and_another_signal_on_one_pin():
    parts = {**BAT_MON, "dht1": "dht22"}
    edges = BAT_MON_EDGES + powered("dht1") + [edge("div1.OUT", "board.GPIO32"), edge("dht1.DATA", "board.GPIO32")]
    assert "PIN_CONFLICT" in codes(check("esp32_devkitc", parts, edges), "error")


# --- SELF_CONNECTION / SHORTED_PART -------------------------------------------------------------

LED = {"led1": "led_5mm", "r1": "resistor_330r"}
LED_EDGES = [edge("board.GPIO25", "r1.1"), edge("r1.2", "led1.A"), edge("led1.K", "board.GND")]


def test_wire_from_a_pin_to_itself():
    assert "SELF_CONNECTION" in codes(check("esp32_devkitc", LED, LED_EDGES + [edge("led1.A", "led1.A")]), "error")


def test_led_with_series_resistor_is_clean():
    assert codes(check("esp32_devkitc", LED, LED_EDGES)) == []


def test_resistor_with_a_wire_around_it_is_shorted():
    r = check("esp32_devkitc", LED, LED_EDGES + [edge("board.GPIO25", "led1.A")])
    assert "SHORTED_PART" in codes(r, "error")


def test_relay_contact_bridged_by_a_wire_is_shorted():
    edges = STRIP_BASE + [edge("psu1.+5V", "rly1.COM"), edge("rly1.NO", "strip1.5V"), edge("psu1.+5V", "strip1.5V")]
    r = check("esp32_devkitc", {**STRIP, "r1": "resistor_330r"}, edges)
    assert "SHORTED_PART" in codes(r, "error")


# --- INPUT_ONLY_AS_OUTPUT -----------------------------------------------------------------------

def test_input_only_pin_driving_relay():
    edges = powered("relay1", rail="5V") + [edge("relay1.IN", "board.GPIO34")]
    assert "INPUT_ONLY_AS_OUTPUT" in codes(check("esp32_devkitc", {"relay1": "relay_1ch"}, edges), "error")


def test_input_only_pin_reading_sensor():
    edges = powered("pir1", rail="5V") + [edge("pir1.OUT", "board.GPIO34")]
    assert codes(check("esp32_devkitc", {"pir1": "hc_sr501"}, edges)) == []


# --- INPUT_ONLY_NO_PULLUP -----------------------------------------------------------------------

JOY = {"joy1": "joystick_ky023"}


def joystick(sw_pin, *extra):
    return powered("joy1", vcc="+5V") + [edge("joy1.VRx", "board.GPIO32"), edge("joy1.VRy", "board.GPIO33"),
                                         edge("joy1.SW", f"board.{sw_pin}", *extra)]


def test_switch_on_input_only_pin_without_pullup():
    assert "INPUT_ONLY_NO_PULLUP" in codes(check("esp32_devkitc", JOY, joystick("GPIO34")), "warning")
    edges = [edge("btn1.1", "board.GPIO35"), edge("btn1.2", "board.GND")]
    assert "INPUT_ONLY_NO_PULLUP" in codes(check("esp32_devkitc", {"btn1": "push_button"}, edges), "warning")


def test_switch_on_gpio_or_with_external_pullup():
    assert codes(check("esp32_devkitc", JOY, joystick("GPIO25"))) == []
    parts = JOY | {"pu1": "resistor_10k_pullup"}
    edges = joystick("GPIO34") + [edge("pu1.1", "board.GPIO34"), edge("pu1.2", "board.3V3")]
    assert "INPUT_ONLY_NO_PULLUP" not in codes(check("esp32_devkitc", parts, edges))


# --- CAPABILITY_MISMATCH ------------------------------------------------------------------------

@pytest.mark.parametrize("board,parts,extra", [
    ("esp32_devkitc", {"soil1": "soil_moisture_cap"}, [edge("soil1.AOUT", "board.GPIO23")]),   # no ADC
    ("arduino_nano", {"servo1": "sg90_servo"}, [edge("servo1.PWM", "board.D4")]),               # no PWM
    ("arduino_nano", {"oled1": "ssd1306_oled"}, [edge("oled1.SDA", "board.D2"), edge("oled1.SCL", "board.A5")]),
    ("raspberry_pi_5", {"cam1": "pi_camera_v3"}, [edge("cam1.CSI", "board.GPIO17")]),           # CSI on GPIO
])
def test_capability_mismatch(board, parts, extra):
    iid = next(iter(parts))
    vcc = {"sg90_servo": "VCC", "pi_camera_v3": None}.get(parts[iid], "VCC")
    base = powered(iid, rail="5V") if vcc else []
    assert "CAPABILITY_MISMATCH" in codes(check(board, parts, base + extra), "error")


@pytest.mark.parametrize("board,parts,extra", [
    ("esp32_devkitc", {"soil1": "soil_moisture_cap"}, [edge("soil1.AOUT", "board.GPIO32")]),
    ("arduino_nano", {"servo1": "sg90_servo"}, [edge("servo1.PWM", "board.D9")]),
    ("arduino_nano", {"oled1": "ssd1306_oled"}, [edge("oled1.SDA", "board.A4"), edge("oled1.SCL", "board.A5")]),
    ("raspberry_pi_5", {"cam1": "pi_camera_v3"}, [edge("cam1.CSI", "board.CAM0")]),
])
def test_capability_ok(board, parts, extra):
    iid = next(iter(parts))
    base = [] if parts[iid] == "pi_camera_v3" else powered(iid, rail="5V")
    assert "CAPABILITY_MISMATCH" not in codes(check(board, parts, base + extra))


# --- ADC2_WITH_WIFI -----------------------------------------------------------------------------

SOIL = {"soil1": "soil_moisture_cap"}


def test_adc2_with_wifi():
    edges = powered("soil1") + [edge("soil1.AOUT", "board.GPIO25")]
    assert codes(check("esp32_devkitc", SOIL, edges, ["wifi"]), "warning") == ["ADC2_WITH_WIFI"]
    r = check("esp32_devkitc", SOIL, edges, constraints=Constraints(wireless="wifi"))
    assert codes(r, "warning") == ["ADC2_WITH_WIFI"]


def test_adc2_without_wifi_or_adc1_with_wifi():
    edges = powered("soil1") + [edge("soil1.AOUT", "board.GPIO25")]
    assert codes(check("esp32_devkitc", SOIL, edges)) == []
    edges = powered("soil1") + [edge("soil1.AOUT", "board.GPIO33")]
    assert codes(check("esp32_devkitc", SOIL, edges, ["wifi"])) == []


# --- STRAPPING_PIN_USED -------------------------------------------------------------------------

def test_strapping_pin():
    edges = powered("relay1", rail="5V") + [edge("relay1.IN", "board.GPIO12")]
    assert codes(check("esp32_devkitc", {"relay1": "relay_1ch"}, edges), "warning") == ["STRAPPING_PIN_USED"]


def test_normal_pin_no_strapping_warning():
    edges = powered("relay1", rail="5V") + [edge("relay1.IN", "board.GPIO26")]
    assert codes(check("esp32_devkitc", {"relay1": "relay_1ch"}, edges)) == []


# --- NON_DEFAULT_BUS_PIN ------------------------------------------------------------------------

def test_i2c_on_non_default_pins_of_matrix_board():
    edges = BME_WIRED[:2] + [edge("bme1.SDA", "board.GPIO25"), edge("bme1.SCL", "board.GPIO26")]
    r = check("esp32_devkitc", BME, edges)
    assert codes(r, "info") == ["NON_DEFAULT_BUS_PIN", "NON_DEFAULT_BUS_PIN"] and r.errors == []


def test_software_serial_on_nano():
    edges = powered("gps1", rail="5V") + [edge("gps1.TX", "board.D3"), edge("gps1.RX", "board.D4")]
    r = check("arduino_nano", {"gps1": "neo6m_gps"}, edges)
    assert set(codes(r, "info")) == {"NON_DEFAULT_BUS_PIN"} and r.errors == []
    assert "software serial" in r.info[0].message


def test_default_bus_pins_no_info():
    assert codes(check("esp32_devkitc", BME, BME_WIRED), "info") == []


# --- BUS_SPLIT ----------------------------------------------------------------------------------

def test_bus_split():
    parts = {"bme1": "bme280", "sht1": "sht31"}
    edges = BME_WIRED + powered("sht1", "VIN") + [edge("sht1.SDA", "board.GPIO25"), edge("sht1.SCL", "board.GPIO26")]
    assert codes(check("esp32_devkitc", parts, edges), "warning") == ["BUS_SPLIT", "BUS_SPLIT"]


def test_one_bus_no_split():
    parts = {"bme1": "bme280", "sht1": "sht31"}
    edges = BME_WIRED + powered("sht1", "VIN") + [edge("sht1.SDA", "board.GPIO21"), edge("sht1.SCL", "board.GPIO22")]
    assert "BUS_SPLIT" not in codes(check("esp32_devkitc", parts, edges))


# --- SIGNAL_TYPE_MISMATCH -----------------------------------------------------------------------

@pytest.mark.parametrize("parts,extra", [
    ({"bme1": "bme280", "sht1": "sht31"}, [edge("bme1.SDA", "sht1.SCL")]),     # SDA to SCL
    ({"dht1": "dht22"}, [edge("dht1.DATA", "board.3V3")]),                     # signal on a rail
    ({"bme1": "bme280"}, [edge("bme1.VIN", "board.GPIO25")]),                  # powered from a GPIO
    ({"pump1": "water_pump_5v"}, [edge("pump1.M+", "board.GPIO26")]),          # load on a GPIO
    ({"bme1": "bme280"}, [edge("bme1.GND", "board.5V")]),                      # ground to a rail
])
def test_signal_type_mismatch(parts, extra):
    assert "SIGNAL_TYPE_MISMATCH" in codes(check("esp32_devkitc", parts, extra), "error")


def test_tied_inputs_are_fine():
    edges = [edge("mic1.VDD", "board.3V3"), edge("mic1.GND", "board.GND"), edge("mic1.L/R", "board.GND"),
             edge("mic1.WS", "board.GPIO25"), edge("mic1.SCK", "board.GPIO26"), edge("mic1.SD", "board.GPIO33")]
    assert codes(check("esp32_devkitc", {"mic1": "inmp441"}, edges)) == []


# --- UART_NOT_CROSSED ---------------------------------------------------------------------------

GPS = {"gps1": "neo6m_gps"}


def test_uart_not_crossed():
    edges = powered("gps1") + [edge("gps1.TX", "board.GPIO17"), edge("gps1.RX", "board.GPIO16")]
    r = check("esp32_devkitc", GPS, edges)
    assert codes(r, "error") == ["UART_NOT_CROSSED", "UART_NOT_CROSSED"]


def test_uart_tx_to_tx_between_parts():
    parts = {"gps1": "neo6m_gps", "lte1": "sim7600_lte"}
    assert "UART_NOT_CROSSED" in codes(check("esp32_devkitc", parts, [edge("gps1.TX", "lte1.TXD")]), "error")


def test_uart_crossed():
    edges = powered("gps1") + [edge("gps1.TX", "board.GPIO16"), edge("gps1.RX", "board.GPIO17")]
    assert codes(check("esp32_devkitc", GPS, edges)) == []


# --- VOLTAGE_MISMATCH ---------------------------------------------------------------------------

def test_5v_part_on_3v3_rail():
    edges = powered("us1", rail="3V3") + [edge("us1.TRIG", "board.D2"), edge("us1.ECHO", "board.D3")]
    assert "VOLTAGE_MISMATCH" in codes(check("arduino_nano", {"us1": "hc_sr04"}, edges), "error")


def test_3v3_only_part_on_5v_rail():
    edges = [edge("mic1.VDD", "board.5V"), edge("mic1.GND", "board.GND"), edge("mic1.L/R", "board.GND"),
             edge("mic1.WS", "board.GPIO25"), edge("mic1.SCK", "board.GPIO26"), edge("mic1.SD", "board.GPIO33")]
    assert "VOLTAGE_MISMATCH" in codes(check("esp32_devkitc", {"mic1": "inmp441"}, edges), "error")


def test_li_ion_into_5v_pin():
    parts = {"bat1": "battery_18650"}
    edges = [edge("bat1.BAT+", "board.5V"), edge("bat1.BAT-", "board.GND")]
    assert "VOLTAGE_MISMATCH" in codes(check("esp32_devkitc", parts, edges), "error")
    edges = [edge("bat1.BAT+", "board.VSYS"), edge("bat1.BAT-", "board.GND")]
    assert codes(check("pico_w", parts, edges)) == []


def test_matching_voltage():
    edges = powered("us1", rail="5V") + [edge("us1.TRIG", "board.D2"), edge("us1.ECHO", "board.D3")]
    assert codes(check("arduino_nano", {"us1": "hc_sr04"}, edges)) == []


# --- UNSAFE_LOGIC_LEVEL -------------------------------------------------------------------------

US = {"us1": "hc_sr04"}
US_BASE = powered("us1", rail="5V") + [edge("us1.TRIG", "board.GPIO26")]


def test_5v_echo_straight_into_esp32():
    r = check("esp32_devkitc", US, US_BASE + [edge("us1.ECHO", "board.GPIO27")])
    assert codes(r, "error") == ["UNSAFE_LOGIC_LEVEL"]


def test_echo_via_divider_annotation():
    parts = {**US, "div1": "voltage_divider"}
    r = check("esp32_devkitc", parts, US_BASE + [edge("us1.ECHO", "board.GPIO27", "div1")])
    assert "UNSAFE_LOGIC_LEVEL" not in codes(r)


def test_echo_through_wired_divider():
    parts = {**US, "div1": "voltage_divider"}
    edges = US_BASE + [edge("us1.ECHO", "div1.IN"), edge("div1.OUT", "board.GPIO27"), edge("div1.GND", "board.GND")]
    assert codes(check("esp32_devkitc", parts, edges)) == []


def test_echo_through_level_shifter():
    parts = {**US, "ls1": "level_shifter_bss138"}
    edges = US_BASE + [edge("ls1.HV", "board.5V"), edge("ls1.LV", "board.3V3"), edge("ls1.GND", "board.GND"),
                       edge("us1.ECHO", "ls1.HV1"), edge("ls1.LV1", "board.GPIO27")]
    assert codes(check("esp32_devkitc", parts, edges)) == []


def test_5v_echo_on_5v_board():
    edges = powered("us1", rail="5V") + [edge("us1.TRIG", "board.D2"), edge("us1.ECHO", "board.D3")]
    assert "UNSAFE_LOGIC_LEVEL" not in codes(check("arduino_nano", US, edges))


def test_mq2_analog_needs_divider():
    edges = powered("gas1", rail="5V") + [edge("gas1.AOUT", "board.GPIO32")]
    assert "UNSAFE_LOGIC_LEVEL" in codes(check("esp32_devkitc", {"gas1": "mq2"}, edges), "error")


# --- MISSING_POWER / MISSING_GROUND / UNCONNECTED_REQUIRED_PIN -----------------------------------

def test_missing_ground():
    r = check("esp32_devkitc", BME, [BME_WIRED[0], *BME_WIRED[2:]])
    assert codes(r, "error") == ["MISSING_GROUND"]


def test_missing_power():
    r = check("esp32_devkitc", BME, BME_WIRED[1:])
    assert codes(r, "error") == ["MISSING_POWER"]


def test_power_pin_that_never_reaches_a_supply():
    parts = {"bme1": "bme280", "sht1": "sht31"}
    edges = BME_WIRED + [edge("sht1.VIN", "bme1.GND"), edge("sht1.GND", "board.GND")]
    r = check("esp32_devkitc", parts, edges + [edge("sht1.SDA", "board.GPIO21"), edge("sht1.SCL", "board.GPIO22")])
    assert "MISSING_POWER" in codes(r, "error")


STRIP = {"psu1": "adapter_5v_2a", "rly1": "relay_1ch", "strip1": "ws2812b_strip"}
STRIP_BASE = [edge("psu1.GND", "board.GND"), edge("rly1.VCC", "board.5V"), edge("rly1.GND", "board.GND"),
              edge("rly1.IN", "board.GPIO25"), edge("strip1.DIN", "board.GPIO26", "r1"),
              edge("strip1.GND", "psu1.GND")]


def test_power_switched_by_a_relay_reaches_its_supply():
    # The strip's 5V goes through the relay contact (COM -> NO): powered when the relay closes.
    edges = STRIP_BASE + [edge("psu1.+5V", "rly1.COM"), edge("rly1.NO", "strip1.5V")]
    r = check("esp32_devkitc", {**STRIP, "r1": "resistor_330r"}, edges)
    assert "MISSING_POWER" not in codes(r, "error")


def test_relay_contact_with_no_supply_behind_it():
    edges = STRIP_BASE + [edge("rly1.NO", "strip1.5V")]  # COM goes nowhere
    r = check("esp32_devkitc", {**STRIP, "r1": "resistor_330r"}, edges)
    assert "MISSING_POWER" in codes(r, "error")


def test_unconnected_required_pin():
    r = check("esp32_devkitc", US, powered("us1", rail="5V") + [edge("us1.ECHO", "board.GPIO27", "div1")],
              )
    assert "UNCONNECTED_REQUIRED_PIN" in codes(r, "error")


def test_optional_and_via_only_pins_not_required():
    parts = {"lux1": "bh1750", "r1": "resistor_4k7_pullup"}  # ADDR optional; r1 only used as a via
    edges = powered("lux1") + [edge("lux1.SDA", "board.GPIO21", "r1"), edge("lux1.SCL", "board.GPIO22")]
    assert codes(check("esp32_devkitc", parts, edges)) == []


# --- FLOATING_GROUND ----------------------------------------------------------------------------

SERVO = {"servo1": "sg90_servo", "psu1": "adapter_5v_2a"}
SERVO_BASE = [edge("psu1.+5V", "servo1.VCC"), edge("psu1.GND", "servo1.GND"), edge("servo1.PWM", "board.GPIO26")]


def test_floating_ground():
    assert "FLOATING_GROUND" in codes(check("esp32_devkitc", SERVO, SERVO_BASE), "error")


def test_shared_ground():
    r = check("esp32_devkitc", SERVO, SERVO_BASE + [edge("psu1.GND", "board.GND")])
    assert codes(r) == []


def test_battery_ground_through_charger():
    parts = {"bat1": "battery_18650", "chg1": "tp4056_charger", "boost1": "mt3608_boost"}
    edges = [edge("bat1.BAT+", "chg1.B+"), edge("bat1.BAT-", "chg1.B-"), edge("chg1.OUT+", "boost1.VIN+"),
             edge("chg1.OUT-", "board.GND"), edge("boost1.VIN-", "board.GND"), edge("boost1.VOUT-", "board.GND"),
             edge("boost1.VOUT+", "board.5V")]
    assert codes(check("esp32_devkitc", parts, edges)) == []


# --- RAIL_OVERCURRENT ---------------------------------------------------------------------------

def test_rail_overcurrent():
    parts = {"lora1": "rfm95w_lora"}
    edges = [edge("lora1.3.3V", "board.3V3"), edge("lora1.GND", "board.GND"),
             edge("lora1.SCK", "board.D13"), edge("lora1.MISO", "board.D12"), edge("lora1.MOSI", "board.D11"),
             edge("lora1.NSS", "board.D10"), edge("lora1.RESET", "board.D9"), edge("lora1.DIO0", "board.D2")]
    r = check("arduino_nano", parts, edges)
    assert codes(r, "warning") == ["RAIL_OVERCURRENT"]


def test_led_strip_on_board_5v():
    parts = {"strip1": "ws2812b_strip"}
    edges = [edge("strip1.5V", "board.5V"), edge("strip1.GND", "board.GND"), edge("strip1.DIN", "board.GPIO26")]
    assert "RAIL_OVERCURRENT" in codes(check("esp32_devkitc", parts, edges), "warning")


def test_led_strip_on_external_supply():
    parts = {"strip1": "ws2812b_strip", "psu1": "adapter_5v_2a"}
    edges = [edge("psu1.+5V", "strip1.5V"), edge("strip1.GND", "board.GND"), edge("psu1.GND", "board.GND"),
             edge("strip1.DIN", "board.GPIO26")]
    assert "RAIL_OVERCURRENT" not in codes(check("esp32_devkitc", parts, edges))


# --- MISSING_PULLUP -----------------------------------------------------------------------------

DS = {"temp1": "ds18b20_waterproof"}
DS_BASE = [edge("temp1.VDD", "board.3V3"), edge("temp1.GND", "board.GND")]


def test_onewire_without_pullup():
    r = check("esp32_devkitc", DS, DS_BASE + [edge("temp1.DATA", "board.GPIO4")])
    assert codes(r, "warning") == ["MISSING_PULLUP"]


def test_onewire_with_wired_pullup():
    parts = {**DS, "r1": "resistor_4k7_pullup"}
    edges = DS_BASE + [edge("temp1.DATA", "board.GPIO4"), edge("r1.1", "board.GPIO4"), edge("r1.2", "board.3V3")]
    assert codes(check("esp32_devkitc", parts, edges)) == []


def test_onewire_with_pullup_annotation():
    parts = {**DS, "r1": "resistor_4k7_pullup"}
    r = check("esp32_devkitc", parts, DS_BASE + [edge("temp1.DATA", "board.GPIO4", "r1")])
    assert "MISSING_PULLUP" not in codes(r)


def test_i2c_modules_have_pullups():
    assert "MISSING_PULLUP" not in codes(check("esp32_devkitc", BME, BME_WIRED))


# --- issue shape ---------------------------------------------------------------------------------

def test_issues_carry_pin_refs():
    r = check("esp32_devkitc", US, US_BASE + [edge("us1.ECHO", "board.GPIO27")])
    issue = r.errors[0]
    assert issue.pins == ["us1.ECHO", "board.GPIO27"] and issue.instance_ids == ["us1", "board"]


# --- power switches (SPDT toggle: COM / NO / NC), VIA_NOT_HELPER -----------------------------------

def _switch_catalog():
    from app.catalog import load_catalog
    from app.models import Component

    cat = load_catalog(learn=False)
    cat.components["test_toggle"] = Component.model_validate({
        "id": "test_toggle", "name": "SPDT toggle switch", "category": "passive_helper", "interfaces": ["gpio"],
        "price_tier": "low",
        "pins": [{"name": n, "type": "passive"} for n in ("COM", "NO", "NC")]})
    return cat


SW = {"cell": "battery_18650", "chg": "tp4056_charger", "sw": "test_toggle", "boost": "mt3608_boost"}
SW_BASE = [edge("cell.BAT+", "chg.B+"), edge("cell.BAT-", "chg.B-"), edge("chg.OUT-", "boost.VIN-"),
           edge("boost.VOUT+", "board.5V"), edge("boost.VOUT-", "board.GND")]


def check_sw(edges, parts=SW):
    return validate_wiring(make_bom("esp32_devkitc", parts), Wiring(connections=edges), _switch_catalog())


def test_power_through_a_toggle_switch_reaches_its_supply():
    # COM from the charger, NO to the boost, NC left free (SPDT used as on/off): a clean plan.
    r = check_sw(SW_BASE + [edge("chg.OUT+", "sw.COM"), edge("sw.NO", "boost.VIN+")])
    assert codes(r, "error") == []


def test_toggle_switch_with_nothing_behind_it():
    r = check_sw(SW_BASE + [edge("sw.NO", "boost.VIN+")])  # COM goes nowhere
    assert "MISSING_POWER" in codes(r, "error")


def test_toggle_switch_with_no_throw_wired():
    r = check_sw(SW_BASE + [edge("chg.OUT+", "sw.COM"), edge("chg.OUT+", "boost.VIN+")])
    errs = [i.message for i in r.errors if i.code == "UNCONNECTED_REQUIRED_PIN"]
    assert errs == ["sw.NO must be connected.", "sw.NC must be connected."]


def test_spare_wire_from_com_to_the_free_throw_is_harmless():
    # Seen with Haiku: NC tied back to COM. The switch still opens and closes COM -> NO.
    r = check_sw(SW_BASE + [edge("chg.OUT+", "sw.COM"), edge("sw.NO", "boost.VIN+"), edge("sw.NC", "sw.COM")])
    assert codes(r, "error") == []


def test_toggle_switch_jumpered_is_bypassed():
    r = check_sw(SW_BASE + [edge("chg.OUT+", "sw.COM"), edge("sw.NO", "boost.VIN+"), edge("sw.NO", "sw.COM")])
    assert codes(r, "error") == ["SHORTED_PART"]


def test_switch_named_in_via_is_not_wired():
    # Seen with Haiku: "charger OUT+ -> boost VIN+ via power_switch", the switch pins never wired.
    r = check_sw(SW_BASE + [edge("chg.OUT+", "boost.VIN+", "sw")])
    assert "VIA_NOT_HELPER" in codes(r, "error")


def test_resistor_and_divider_in_via_are_fine():
    parts = {"lux1": "bh1750", "r1": "resistor_4k7_pullup", "us1": "hc_sr04", "div1": "voltage_divider",
             "led1": "led_5mm", "rl": "resistor_330r"}
    edges = [edge("div1.IN", "us1.ECHO"), edge("div1.OUT", "board.GPIO27"), edge("div1.GND", "board.GND"),
             edge("us1.ECHO", "board.GPIO27", "div1"), edge("lux1.SDA", "board.GPIO21", "r1"),
             edge("board.GPIO25", "led1.A", "rl"), edge("rl.1", "board.GPIO25"), edge("rl.2", "led1.A")]
    assert "VIA_NOT_HELPER" not in codes(check("esp32_devkitc", parts, edges))


def test_missing_power_names_the_supplies_that_fit():
    r = check_sw(SW_BASE + [edge("sw.NO", "boost.VIN+")])  # COM goes nowhere
    msg = next(i.message for i in r.errors if i.code == "MISSING_POWER")
    assert "Supplies in this plan that fit:" in msg and "chg.OUT+" in msg and "cell.BAT+" in msg
    assert "boost.VOUT+" not in msg  # not its own output


def test_missing_power_hint_matches_the_part_voltage():
    parts = {"lock": "relay_1ch"}
    r = validate_wiring(make_bom("esp32_devkitc", parts), Wiring(connections=[edge("lock.GND", "board.GND"),
                        edge("lock.IN", "board.GPIO25")]), _switch_catalog())
    msg = next(i.message for i in r.errors if i.code == "MISSING_POWER")
    assert "board.5V" in msg and "board.3V3" not in msg  # the relay is a 5V part


def test_missing_power_hint_leaves_out_what_the_part_feeds():
    # Seen with Haiku: a buck whose OUT+ feeds board.5V was told to take its input from board.5V.
    feeding = [edge("buck.OUT+", "board.5V"), edge("buck.OUT-", "board.GND"), edge("buck.IN-", "board.GND")]
    r = validate_wiring(make_bom("esp32_devkitc", {"buck": "mp1584_buck"}), Wiring(connections=feeding),
                        _switch_catalog())
    msg = next(i.message for i in r.errors if i.code == "MISSING_POWER")
    assert "board." not in msg and "No supply in this plan fits it" in msg
    alone = [edge("buck.IN-", "board.GND")]  # its output feeds nothing yet: the board rails are still offered
    r = validate_wiring(make_bom("esp32_devkitc", {"buck": "mp1584_buck"}), Wiring(connections=alone),
                        _switch_catalog())
    assert "board.5V" in next(i.message for i in r.errors if i.code == "MISSING_POWER")


# --- load cell excitation (Haiku run 2026-12-09: HX711 E+ is about 4.3 V, load cells recommend 5-10 V) ----------

def _cell_catalog(needs=("amplifier",)):
    from app.catalog import load_catalog
    from app.models import Component

    cat = load_catalog(learn=False)
    cat.components["test_cell"] = Component.model_validate({
        "id": "test_cell", "name": "Bar load cell", "category": "sensor", "interfaces": ["analog"],
        "supply_v": [5.0, 10.0], "needs": list(needs), "price_tier": "low",
        "pins": [{"name": "+E", "type": "power_in", "voltage": [5.0, 10.0]}, {"name": "-E", "type": "ground"},
                 {"name": "+S", "type": "analog_out"}, {"name": "-S", "type": "analog_out"}]})
    return cat


HX_WIRED = [edge("hx.VCC", "board.5V"), edge("hx.GND", "board.GND"), edge("hx.DT", "board.GPIO16"),
            edge("hx.SCK", "board.GPIO17"), edge("cell.-E", "hx.E-"), edge("cell.+S", "hx.A+"), edge("cell.-S", "hx.A-")]


def test_load_cell_on_hx711_excitation_is_only_a_warning():
    bom = make_bom("esp32_devkitc", {"hx": "hx711", "cell": "test_cell"})
    r = validate_wiring(bom, Wiring(connections=HX_WIRED + [edge("cell.+E", "hx.E+")]), catalog=_cell_catalog())
    assert r.errors == [] and codes(r, "warning") == ["LOW_EXCITATION"]


def test_low_supply_on_a_part_without_amplifier_is_still_an_error():
    bom = make_bom("esp32_devkitc", {"hx": "hx711", "cell": "test_cell"})
    r = validate_wiring(bom, Wiring(connections=HX_WIRED + [edge("cell.+E", "hx.E+")]), catalog=_cell_catalog(needs=()))
    assert "VOLTAGE_MISMATCH" in codes(r, "error") and "LOW_EXCITATION" not in codes(r)


def test_bridge_fed_above_its_range_is_still_an_error():
    from app.models import Component

    cat = _cell_catalog()
    cat.components["test_12v"] = Component.model_validate({
        "id": "test_12v", "name": "12V supply", "category": "power", "interfaces": ["power"], "price_tier": "low",
        "pins": [{"name": "+", "type": "power_out", "voltage": [12.0]}, {"name": "-", "type": "ground"}]})
    bom = make_bom("esp32_devkitc", {"hx": "hx711", "cell": "test_cell", "ps": "test_12v"})
    wires = HX_WIRED + [edge("cell.+E", "ps.+"), edge("ps.-", "board.GND")]
    assert "VOLTAGE_MISMATCH" in codes(validate_wiring(bom, Wiring(connections=wires), catalog=cat), "error")


# --- Flight controller: dedicated socket pins, inline power module ------------------------------

QUAD = {"pm": "holybro_pm02_v3", "lipo": "lipo_3s_2200", "esc": "esc_30a_blheli", "m": "brushless_2212_920kv"}
QUAD_POWER = [edge("lipo.BAT+", "pm.IN+"), edge("lipo.BAT-", "pm.IN-"), edge("pm.OUT+", "esc.BAT+"),
              edge("pm.OUT-", "esc.BAT-"), edge("pm.5V", "board.POWER1_5V"), edge("pm.GND", "board.GND"),
              edge("pm.CURRENT", "board.POWER1_CURRENT"), edge("pm.VOLTAGE", "board.POWER1_VOLTAGE"),
              edge("esc.GND", "board.GND"), edge("esc.A", "m.A"), edge("esc.B", "m.B"), edge("esc.C", "m.C")]


def test_esc_on_a_motor_output_and_receiver_on_a_uart_socket():
    parts = QUAD | {"rx": "elrs_receiver"}
    r = check("pixhawk_6c", parts, QUAD_POWER + [edge("esc.SIG", "board.MAIN1"), edge("rx.TX", "board.TELEM2_RX"),
                                                 edge("rx.RX", "board.TELEM2_TX")] + powered("rx", "5V", "5V"))
    assert codes(r, "error") == []


@pytest.mark.parametrize("sig_pin", ["TELEM2_TX", "RC_IN"])
def test_esc_on_a_socket_pin_that_is_not_a_motor_output(sig_pin):
    r = check("pixhawk_6c", QUAD, QUAD_POWER + [edge("esc.SIG", f"board.{sig_pin}")])
    assert "CAPABILITY_MISMATCH" in codes(r, "error")


def test_digital_input_on_a_motor_output_is_not_a_gpio():
    r = check("pixhawk_6c", {"us": "hc_sr04"}, powered("us", "VCC", "5V") + [edge("us.TRIG", "board.MAIN5")])
    assert "CAPABILITY_MISMATCH" in codes(r, "error")
    r = check("pixhawk_6c", {"us": "hc_sr04"}, powered("us", "VCC", "5V") + [edge("us.TRIG", "board.AUX5")])
    assert "CAPABILITY_MISMATCH" not in codes(r)  # AUX outputs can be GPIOs


def test_esc_fed_through_the_power_module_reaches_the_battery():
    r = check("pixhawk_6c", QUAD, QUAD_POWER + [edge("esc.SIG", "board.MAIN1")])
    assert "MISSING_POWER" not in codes(r) and codes(r, "error") == []


def test_power_module_without_a_battery_feeds_nothing():
    wiring = [e for e in QUAD_POWER if e.from_.instance_id != "lipo"] + [edge("esc.SIG", "board.MAIN1")]
    assert "MISSING_POWER" in codes(check("pixhawk_6c", QUAD, wiring), "error")


# --- Dual-role pins (alt_types) and I2C sockets ---------------------------------------------------

def _lidar_catalog():
    """A TF-Luna-like part: RXD/SDA and TXD/SCL are UART or I2C, picked by the wiring."""
    from app.catalog import load_catalog
    from app.models import Component, ComponentPin
    cat = load_catalog(learn=False)
    cat.components["lidar_dual"] = Component(
        id="lidar_dual", name="Dual-role lidar", category="sensor", price_tier="medium", i2c_addresses=["0x10"],
        supply_v=[5.0], pins=[
            ComponentPin(name="VCC", type="power_in", voltage=[5.0]), ComponentPin(name="GND", type="ground"),
            ComponentPin(name="RXD/SDA", type="uart_rx", alt_types=["i2c_sda"]),
            ComponentPin(name="TXD/SCL", type="uart_tx", alt_types=["i2c_scl"])])
    return cat


def _lidar_check(edges, board="esp32_devkitc"):
    bom = make_bom(board, {"lidar": "lidar_dual"})
    return validate_wiring(bom, Wiring(connections=edges), catalog=_lidar_catalog())


def test_dual_role_pin_takes_the_role_its_wiring_gives():
    """On flight-controller sockets (no GPIO) the pin must take the socket's role: I2C or UART."""
    power = [edge("lidar.VCC", "board.5V"), edge("lidar.GND", "board.GND")]
    i2c = _lidar_check(power + [edge("lidar.RXD/SDA", "board.I2C_SDA"), edge("lidar.TXD/SCL", "board.I2C_SCL")],
                       board="pixhawk_6c")
    assert "CAPABILITY_MISMATCH" not in codes(i2c) and "PIN_CONFLICT" not in codes(i2c)
    uart = _lidar_check(power + [edge("lidar.RXD/SDA", "board.TELEM1_TX"), edge("lidar.TXD/SCL", "board.TELEM1_RX")],
                        board="pixhawk_6c")
    assert "CAPABILITY_MISMATCH" not in codes(uart) and "UART_NOT_CROSSED" not in codes(uart)


def test_dual_role_pin_still_checked_on_a_pin_that_fits_no_role():
    """Negative: on a flight-controller motor output neither UART nor I2C fits."""
    r = _lidar_check([edge("lidar.VCC", "board.POWER1_5V"), edge("lidar.GND", "board.GND"),
                      edge("lidar.RXD/SDA", "board.MAIN5")], board="pixhawk_6c")
    assert "CAPABILITY_MISMATCH" in codes(r, "error")


def test_separate_i2c_sockets_are_not_a_bus_split():
    gps_and_lidar = QUAD_POWER + [edge("gps.SDA", "board.GPS1_SDA"), edge("gps.SCL", "board.GPS1_SCL"),
                                  edge("gps.VCC", "board.5V"), edge("gps.GND", "board.GND"),
                                  edge("tof.SDA", "board.I2C_SDA"), edge("tof.SCL", "board.I2C_SCL"),
                                  edge("tof.VIN", "board.5V"), edge("tof.GND", "board.GND")]
    r = check("pixhawk_6c", {**QUAD, "gps": "holybro_m10_gps", "tof": "vl53l0x"}, gps_and_lidar)
    assert "BUS_SPLIT" not in codes(r)


def test_one_bus_board_still_reports_a_split():
    r = check("esp32_devkitc", {"bme1": "bme280", "bh": "bh1750"},
              BME_WIRED + powered("bh") + [edge("bh.SDA", "board.GPIO25"), edge("bh.SCL", "board.GPIO26")])
    assert "BUS_SPLIT" in codes(r, "warning")
