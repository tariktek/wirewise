"""A second board inside one device (Phase 2): a companion computer (a Linux board such as the Raspberry Pi 5)
wired to the main board (Pixhawk flight controller, Arduino, ESP32). Each board pin is checked against its own
board's pinout; the link between the boards is checked at both ends."""

from app.models import Bom, BomComponent, Connection, PinRef, PowerConnection, Wiring
from app.validator import validate_bom
from app.wiring_validator import validate_wiring


def comp(iid, cid):
    return BomComponent(instance_id=iid, id=cid)


def edge(a, b):
    (ia, pa), (ib, pb) = a.split(".", 1), b.split(".", 1)
    return Connection.model_validate({"from": PinRef(instance_id=ia, pin=pa), "to": PinRef(instance_id=ib, pin=pb)})


def power(a, b):
    (ia, pa), (ib, pb) = a.split(".", 1), b.split(".", 1)
    return PowerConnection.model_validate({"from": PinRef(instance_id=ia, pin=pa), "to": PinRef(instance_id=ib, pin=pb)})


def codes(result, level=None):
    groups = {"error": result.errors, "warning": result.warnings, "info": result.info}
    return [i.code for i in (groups[level] if level else result.errors + result.warnings + result.info)]


def drone_pi(*extra) -> Bom:
    return Bom(components=[comp("board", "pixhawk_6c"), comp("pi", "raspberry_pi_5"), comp("bat", "lipo_3s_2200"),
                           comp("bec", "lm2596_buck"), *extra])


LINK = [edge("board.TELEM1_TX", "pi.GPIO15"), edge("board.TELEM1_RX", "pi.GPIO14"), edge("board.GND", "pi.GND")]
PI_SUPPLY = [power("bat.BAT+", "bec.IN+"), power("bat.BAT-", "bec.IN-"), power("bec.OUT+", "pi.5V"),
             power("bec.OUT-", "pi.GND")]


def wiring(*conns, supply=True) -> Wiring:
    return Wiring(connections=[*LINK, *conns], power_connections=PI_SUPPLY if supply else [])


# --- BOM ------------------------------------------------------------------------------------------

def test_companion_computer_is_not_multiple_boards():
    assert "MULTIPLE_BOARDS" not in codes(validate_bom(drone_pi()))


def test_two_microcontrollers_are_still_multiple_boards():
    bom = Bom(components=[comp("board", "esp32_devkitc"), comp("nano", "arduino_nano")])
    assert "MULTIPLE_BOARDS" in codes(validate_bom(bom))


def test_two_companions_are_multiple_boards():
    bom = Bom(components=[comp("board", "raspberry_pi_5"), comp("pi2", "raspberry_pi_5")])
    assert "MULTIPLE_BOARDS" in codes(validate_bom(bom))


def test_camera_on_the_companion_has_its_interface():
    assert "MISSING_INTERFACE" not in codes(validate_bom(drone_pi(comp("cam", "pi_camera_v3"))))
    alone = Bom(components=[comp("board", "pixhawk_6c"), comp("cam", "pi_camera_v3")])
    assert "MISSING_INTERFACE" in codes(validate_bom(alone))


# --- Wiring: pins of each board ---------------------------------------------------------------------

def test_link_between_flight_controller_and_companion_is_clean():
    r = validate_wiring(drone_pi(), wiring())
    assert codes(r, "error") == [] and "COMPANION_POWER" not in codes(r)


def test_companion_pins_are_checked_against_its_own_pinout():
    r = validate_wiring(drone_pi(), wiring(edge("board.TELEM2_TX", "pi.GPIO99")))
    assert codes(r, "error") == ["UNKNOWN_PIN"] and "pi" in r.errors[0].message


def test_part_on_the_companion_uses_the_companion_pins():
    r = validate_wiring(drone_pi(comp("cam", "pi_camera_v3")), wiring(edge("cam.CSI", "pi.CAM0")))
    assert codes(r, "error") == []
    wrong = validate_wiring(drone_pi(comp("cam", "pi_camera_v3")), wiring(edge("cam.CSI", "pi.GPIO17")))
    assert "CAPABILITY_MISMATCH" in codes(wrong, "error")


def test_uart_link_must_cross():
    conns = [edge("board.TELEM1_TX", "pi.GPIO14"), edge("board.TELEM1_RX", "pi.GPIO15"), edge("board.GND", "pi.GND")]
    r = validate_wiring(drone_pi(), Wiring(connections=conns, power_connections=PI_SUPPLY))
    assert codes(r, "error") == ["UART_NOT_CROSSED", "UART_NOT_CROSSED"]


def test_board_link_needs_matching_roles():
    r = validate_wiring(drone_pi(), wiring(edge("board.5V", "pi.GPIO17")))
    assert "SIGNAL_TYPE_MISMATCH" in codes(r, "error")


def test_linked_boards_share_ground():
    conns = LINK[:2]
    r = validate_wiring(drone_pi(), Wiring(connections=conns, power_connections=[p for p in PI_SUPPLY
                                                                                   if "GND" not in p.to.pin]))
    assert "FLOATING_GROUND" in codes(r, "error")
    assert "FLOATING_GROUND" not in codes(validate_wiring(drone_pi(), wiring()))


def test_two_pins_of_one_board_still_conflict():
    r = validate_wiring(drone_pi(), wiring(edge("pi.GPIO17", "pi.GPIO27")))
    assert "PIN_CONFLICT" in codes(r, "error")


# --- Wiring: power ----------------------------------------------------------------------------------

def test_companion_without_a_supply_is_warned():
    r = validate_wiring(drone_pi(), wiring(supply=False))
    assert "COMPANION_POWER" in codes(r, "warning")


def test_companion_on_the_flight_controller_rail_is_overcurrent():
    """A Pi 5 (up to ~3 A) on the Pixhawk's 5V rail (1.5 A): no supply of its own, and the rail is overloaded."""
    r = validate_wiring(drone_pi(), Wiring(connections=LINK, power_connections=[power("board.5V", "pi.5V")]))
    assert {"COMPANION_POWER", "RAIL_OVERCURRENT"} <= set(codes(r, "warning"))


def test_five_volt_board_into_a_three_volt_companion_is_unsafe():
    bom = Bom(components=[comp("board", "arduino_nano"), comp("pi", "raspberry_pi_5")])
    conns = [edge("board.D1", "pi.GPIO15"), edge("board.D0", "pi.GPIO14"), edge("board.GND", "pi.GND")]
    r = validate_wiring(bom, Wiring(connections=conns))
    assert codes(r, "error").count("UNSAFE_LOGIC_LEVEL") == 1  # Nano TX into the Pi; the Pi's 3.3V TX is read fine
    assert "UNSAFE_LOGIC_LEVEL" not in codes(validate_wiring(drone_pi(), wiring()))


# --- Offline wiring (pin allocator) -----------------------------------------------------------------

def test_offline_wiring_puts_camera_and_spi_radio_on_the_companion():
    from app.pin_allocator import allocate_wiring

    bom = Bom(components=[comp("board", "pixhawk_6c"), comp("companion", "raspberry_pi_5"), comp("pm", "holybro_pm02_v3"),
                          comp("bat", "lipo_3s_2200"), comp("bec", "lm2596_buck"), comp("cam", "pi_camera_v3"),
                          comp("lora", "rfm95w_lora"), comp("gps", "holybro_m10_gps")])
    w = allocate_wiring(bom)
    ends = {(c.from_.instance_id, c.to.instance_id) for c in [*w.connections, *w.power_connections]}
    assert ("cam", "companion") in ends and ("lora", "companion") in ends and ("gps", "board") in ends
    assert ("board", "companion") in ends and ("bec", "companion") in ends
    r = validate_wiring(bom, w)
    assert codes(r, "error") == [] and "COMPANION_POWER" not in codes(r)


def test_companion_plans_are_wired_by_the_strong_model():
    from app.catalog import get_catalog
    from app.graph import wiring_is_hard

    small = Bom(components=[comp("board", "arduino_nano"), comp("companion", "raspberry_pi_5")])
    assert wiring_is_hard(small, get_catalog())
    assert not wiring_is_hard(Bom(components=[comp("board", "arduino_nano")]), get_catalog())
