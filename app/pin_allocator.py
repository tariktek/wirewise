"""Deterministic pin assignment: BOM -> Wiring, no LLM (mock mode and eval baseline, spec §5.6).

Strategy: buses on the board's default pins, analog on ADC1 pins (ADC2 only without WiFi), outputs on
free non-strapping GPIOs (least valuable pins first), power pins on the rail that matches the part's
voltage range, high-current loads on the external supply, and helper parts (divider, level shifter,
series resistor, pull-up, flyback diode, capacitor) inserted where the BOM provides them.
"""

from __future__ import annotations

import re
from collections import Counter

from app.catalog import Catalog, get_catalog
from app.models import (
    Bom, BoardPin, Bus, Component, ComponentPin, Connection, Constraints, PinRef, PowerConnection, Via, Wiring,
)
from app.wiring_validator import LOGIC_5V

WIRE_COLORS = {
    "power": "red", "ground": "black",
    "i2c_sda": "blue", "spi_mosi": "blue", "spi_miso": "blue", "i2s_data_in": "blue", "i2s_data_out": "blue",
    "i2c_scl": "yellow", "spi_sck": "yellow", "i2s_bclk": "yellow", "i2s_ws": "yellow",
    "pwm_in": "orange", "analog_out": "purple", "uart_tx": "white", "uart_rx": "white",
}
VALUABLE_CAPS = {"adc", "adc1", "adc2", "dac", "i2c_sda_default", "i2c_scl_default", "spi_mosi_default",
                 "spi_miso_default", "spi_sck_default", "spi_cs_default", "uart_tx", "uart_rx", "touch"}
AVOID_CAPS = {"strapping", "boot_sensitive", "usb"}
HIGH_CURRENT_MA = 300
HELPERS = {"pullup", "series_resistor", "bulk_capacitor", "flyback_diode", "voltage_divider", "level_shift",
           "breadboard"}


def wire_color(signal: str) -> str:
    return WIRE_COLORS.get(signal, "green")


class _Allocator:
    def __init__(self, bom: Bom, catalog: Catalog, constraints: Constraints | None):
        self.catalog = catalog
        self.bom = bom
        self.constraints = constraints or Constraints()
        self.parts: dict[str, Component] = {bc.instance_id: catalog.get(bc.id) for bc in bom.components
                                            if bc.id in catalog}
        self.board_iid = next(iid for iid, c in self.parts.items() if c.category == "board")
        self.board_comp = self.parts[self.board_iid]
        self.po = catalog.pinout(self.board_comp.id)
        self.used: set[str] = set()
        self.connections: list[Connection] = []
        self.power: list[PowerConnection] = []
        self.pin_map: dict[str, str] = {}
        self.notes: list[str] = []
        self.done: set[tuple[str, str]] = set()  # component pins already wired
        self.helpers_used: set[str] = set()
        pwm_share = len(self.po.pins_with("pwm")) / max(1, len(self.po.pins_with("gpio")))
        self.valuable = VALUABLE_CAPS | ({"pwm"} if pwm_share < 0.8 else set())

    # --- helpers --------------------------------------------------------------------------------
    @property
    def uses_wifi(self) -> bool:
        return "wifi" in self.bom.connectivity or self.constraints.wireless == "wifi"

    @property
    def three_v3_only(self) -> bool:
        return self.po.logic_v < LOGIC_5V and not self.po.five_v_tolerant

    def others(self, *, provides: str | None = None, category: str | None = None) -> list[str]:
        return [iid for iid, c in self.parts.items() if iid != self.board_iid
                and (provides is None or provides in c.provides) and (category is None or c.category == category)]

    def take_helper(self, provides: str, prefer_value: str | None = None) -> str | None:
        free = [i for i in self.others(provides=provides) if i not in self.helpers_used]
        if prefer_value:
            free.sort(key=lambda i: self.parts[i].value != prefer_value)
        if free:
            self.helpers_used.add(free[0])
            return free[0]
        return None

    def rail(self, voltage: float) -> str | None:
        return next((r.pin for r in self.po.power_rails if r.voltage == voltage), None)

    @property
    def logic_rail(self) -> str:
        return self.rail(3.3) if self.po.logic_v < LOGIC_5V else (self.rail(5.0) or self.rail(3.3))

    def wire(self, a: tuple[str, str], b: tuple[str, str], signal: str, *, vias: list[str] = (), note=None):
        frm, to = PinRef(instance_id=a[0], pin=a[1]), PinRef(instance_id=b[0], pin=b[1])
        if signal in ("power", "ground") and self.board_iid not in (a[0], b[0]):
            self.power.append(PowerConnection.model_validate({"from": frm, "to": to, "note": note}))
        else:
            self.connections.append(Connection.model_validate({
                "from": frm, "to": to, "signal": signal, "wire_color": wire_color(signal),
                "via": [Via(instance_id=v) for v in vias], "note": note,
            }))
        for n in (a, b):
            if n[0] != self.board_iid:
                self.done.add(n)

    def board(self, pin: str) -> tuple[str, str]:
        return (self.board_iid, pin)

    def map_pin(self, iid: str, pin: str, board_pin: str):
        key = re.sub(r"[^A-Z0-9]+", "_", f"{iid}_{pin}".upper()).strip("_")
        self.pin_map[key] = board_pin

    # --- board pin picking ------------------------------------------------------------------------
    def candidates(self, need: set[str] | None = None, *, output=True) -> list[BoardPin]:
        forbidden = set(self.po.forbidden_pins)
        pins = []
        for p in self.po.pins:
            caps = set(p.caps)
            if p.name in self.used or p.name in forbidden or caps & {"power", "ground", "control", "nc"}:
                continue
            if output and "gpio" not in caps:
                continue
            if not output and not caps & {"gpio", "input_only"}:
                continue
            if need and not need <= caps:
                continue
            pins.append(p)
        order = {p.name: i for i, p in enumerate(self.po.pins)}
        return sorted(pins, key=lambda p: (bool(set(p.caps) & AVOID_CAPS),
                                            len(set(p.caps) & self.valuable), order[p.name]))

    def take(self, need: set[str] | None = None, *, output=True) -> str | None:
        c = self.candidates(need, output=output)
        if not c:
            return None
        self.used.add(c[0].name)
        return c[0].name

    def take_adc(self) -> str | None:
        # ADC1 / generic ADC first; ADC2 last (it fails while WiFi is on and the validator warns).
        for need in ({"adc1"}, {"adc"}, {"adc2"}):
            pin = self.take(need, output=False)
            if pin:
                return pin
        return None

    def default_pin(self, cap: str, *, output=True) -> str | None:
        """The board's conventional pin for a bus signal, or any free GPIO on pin-matrix boards."""
        p = next((p for p in self.po.pins if cap in p.caps and p.name not in self.po.forbidden_pins), None)
        if p:
            self.used.add(p.name)
            return p.name
        return self.take(output=output) if self.po.pin_matrix else None

    # --- power ------------------------------------------------------------------------------------
    def supply_for(self, comp: Component, pin: ComponentPin, ext5: tuple[str, str] | None) -> tuple[str, str] | None:
        rng = pin.voltage or comp.supply_v or [3.3]
        lo, hi = min(rng), max(rng)
        fits = lambda v: lo * 0.9 <= v <= hi * 1.1  # noqa: E731
        heavy = comp.peak_current_ma > HIGH_CURRENT_MA or "external_5v_supply" in comp.needs \
            or "motor supply" in (pin.note or "").lower()
        if heavy and ext5 and fits(5.0):
            return ext5
        prefer_5v = heavy or self.po.logic_v >= LOGIC_5V
        for v in ((5.0, 3.3) if prefer_5v else (3.3, 5.0)):
            r = self.rail(v)
            if r and fits(v):
                return self.board(r)
        if ext5 and fits(5.0):
            return ext5
        return None

    def plan_power_sources(self) -> tuple[str, str] | None:
        """Wire batteries, chargers, solar and converters. Returns the external 5V node for loads."""
        ext5 = None
        adapter = next(iter(self.others(provides="external_5v_supply")), None)
        if adapter:
            ext5 = (adapter, "+5V")
            self.wire((adapter, "GND"), self.board("GND"), "ground", note="Common ground with the board")

        battery = next(iter(self.others(provides="battery")), None)
        charger = next(iter(self.others(provides="battery_charger")), None)
        solar = next(iter(self.others(provides="solar")), None)
        boost = next(iter(self.others(provides="regulator_boost")), None)
        if charger and solar:
            self.wire((solar, "V+"), (charger, "IN+"), "power")
            self.wire((solar, "V-"), (charger, "IN-"), "ground")
        system = None
        if battery:
            if charger:
                self.wire((battery, "BAT+"), (charger, "B+"), "power")
                self.wire((battery, "BAT-"), (charger, "B-"), "ground")
                system = (charger, "OUT+")
                self.wire((charger, "OUT-"), self.board("GND"), "ground")
            else:
                system = (battery, "BAT+")
                self.wire((battery, "BAT-"), self.board("GND"), "ground")
        if system:
            five = self.rail(5.0)
            vsys = next((r.pin for r in self.po.power_rails if r.voltage is None and r.accepts
                         and r.accepts[0] <= 3.0 and r.accepts[1] >= 4.2), None)
            if boost:
                self.wire(system, (boost, "VIN+"), "power")
                self.wire((boost, "VIN-"), self.board("GND"), "ground")
                self.wire((boost, "VOUT-"), self.board("GND"), "ground")
                self.wire((boost, "VOUT+"), self.board(five), "power", note="Feeds the board's 5V pin")
                ext5 = ext5 or (boost, "VOUT+")
            elif vsys:
                self.wire(system, self.board(vsys), "power", note="Li-ion straight into the board's system input")
            else:
                self.wire(system, self.board(five), "power", note="Needs a 5V boost converter")
                self.notes.append("The battery needs a boost converter to feed the board's 5V pin.")
        return ext5

    # --- loads (pumps, motors, speakers) ----------------------------------------------------------
    def plan_loads(self, ext5):
        drivers = [i for i in self.others(provides="motor_driver")]
        channels = [(d, ch) for d in drivers for ch in ("A", "B")]
        relays = [i for i, c in self.parts.items() if i != self.board_iid and c.category == "actuator"
                  and sum(p.type == "load_plus" for p in c.pins) >= 2 and not any(p.type == "load_minus" for p in c.pins)]
        self.driver_channels: set[tuple[str, str]] = set()
        for iid, comp in self.parts.items():
            if iid == self.board_iid or comp.category != "actuator":
                continue
            plus = [p for p in comp.pins if p.type == "load_plus"]
            minus = [p for p in comp.pins if p.type == "load_minus"]
            if not (len(plus) == 1 and len(minus) == 1) or any(p.type == "power_in" for p in comp.pins):
                continue
            mp, mm = (iid, plus[0].name), (iid, minus[0].name)
            if comp.id.startswith("speaker"):
                amp = next((i for i, c in self.parts.items() if c.pin("SPK+") and i != iid
                            and (i, "SPK+") not in self.done), None)
                if amp:
                    self.wire((amp, "SPK+"), mp, "power")
                    self.wire((amp, "SPK-"), mm, "ground", note="Bridged output: never tie to GND")
                continue
            prefers_relay = comp.id == "water_pump_5v"
            if channels and (not prefers_relay or not relays):
                drv, ch = channels.pop(0)
                self.driver_channels.add((drv, ch))
                self.wire((drv, f"{ch}O1"), mp, "power")
                self.wire((drv, f"{ch}O2"), mm, "ground")
            elif relays:
                relay = relays.pop(0)
                src = ext5 or self.board(self.rail(5.0))
                gnd = self.board("GND") if src[0] == self.board_iid else \
                    (src[0], next(p.name for p in self.parts[src[0]].pins if p.type == "ground"))
                self.wire(src, (relay, "COM"), "power")
                self.wire((relay, "NO"), mp, "power", note="Switched supply")
                self.wire(mm, gnd, "ground")
                diode = self.take_helper("flyback_diode")
                if diode:
                    self.wire((diode, "K"), mp, "power", note="Flyback diode, cathode to +")
                    self.wire((diode, "A"), mm, "ground")

    # --- signals ----------------------------------------------------------------------------------
    def signal_into_board(self, node: tuple[str, str], pin: ComponentPin, board_pin: str, signal: str):
        """Wire a component output into a board pin, inserting a divider/level shifter for 5V outputs."""
        if (pin.output_v or 0) >= LOGIC_5V and self.three_v3_only:
            div = self.take_helper("voltage_divider")
            if div:
                self.wire(node, (div, "IN"), signal)
                self.wire((div, "OUT"), self.board(board_pin), signal)
                self.wire((div, "GND"), self.board("GND"), "ground")
                return
            ls = self.level_channel()
            if ls:
                shifter, n = ls
                self.wire(node, (shifter, f"HV{n}"), signal)
                self.wire((shifter, f"LV{n}"), self.board(board_pin), signal)
                return
        self.wire(node, self.board(board_pin), signal)

    def level_channel(self) -> tuple[str, int] | None:
        for ls in self.others(provides="level_shift"):
            used = getattr(self, "_ls_used", Counter())
            if used[ls] < 4:
                used[ls] += 1
                self._ls_used = used
                if used[ls] == 1:
                    self.wire((ls, "HV"), self.board(self.rail(5.0)), "power")
                    self.wire((ls, "LV"), self.board(self.rail(3.3)), "power")
                    self.wire((ls, "GND"), self.board("GND"), "ground")
                return ls, used[ls]
        return None

    def allocate(self) -> Wiring:
        ext5 = self.plan_power_sources()
        self.plan_loads(ext5)
        buses = self.plan_buses()

        for iid, comp in self.parts.items():
            if iid == self.board_iid or comp.category == "board":
                continue
            for pin in comp.pins:
                node = (iid, pin.name)
                if node in self.done:
                    continue
                self.wire_pin(iid, comp, pin, ext5)
        return Wiring(connections=self.connections, power_connections=self.power, buses=buses,
                      firmware_pin_map=self.pin_map, wiring_notes=self.assembly_notes(),
                      safety_warnings=self.safety())

    def wire_pin(self, iid: str, comp: Component, pin: ComponentPin, ext5):
        node, t = (iid, pin.name), pin.type
        if comp.category == "power" or (comp.category == "passive_helper" and set(comp.provides) & HELPERS):
            return  # supplies and helpers are wired where (and only if) they are used
        if t == "power_in":
            src = self.supply_for(comp, pin, ext5)
            if src:
                self.wire(src, node, "power") if src[0] != self.board_iid else self.wire(node, src, "power")
                if "bulk_capacitor" not in comp.provides and comp.peak_current_ma >= 1000:
                    cap = self.take_helper("bulk_capacitor")
                    if cap:
                        self.wire((cap, "+"), node, "power", note="Close to the part")
                        self.wire((cap, "-"), (iid, "GND"), "ground")
            return
        if t == "ground":
            if pin.required:
                self.wire(node, self.board("GND"), "ground")
            return
        if pin.tie_to:
            target = self.board("GND") if pin.tie_to == "GND" else self.board(self.logic_rail)
            self.wire(node, target, "ground" if pin.tie_to == "GND" else "power", note=f"Tie to {pin.tie_to}")
            return
        if not pin.required and not self.driver_pin_needed(iid, comp, pin):
            return
        if t == "analog_out":
            bp = self.take_adc()
            if bp:
                self.signal_into_board(node, pin, bp, t)
                self.map_pin(iid, pin.name, bp)
            return
        if t == "csi":
            bp = next((p.name for p in self.po.pins_with("csi") if p.name not in self.used), None)
            if bp:
                self.used.add(bp)
                self.wire(node, self.board(bp), "csi")
            return
        if t == "digital_out":
            bp = self.take(output=pin.needs_pullup)  # input-only pins (ESP32 34-39) have no internal pull-up
            if bp:
                self.signal_into_board(node, pin, bp, t)
                self.map_pin(iid, pin.name, bp)
            return
        if t in ("digital_in", "digital_io", "pwm_in"):
            bp = self.take({"pwm"} if t == "pwm_in" else None)
            if not bp:
                return
            series = self.take_helper("series_resistor") if comp.id in ("ws2812b_strip", "led_5mm") else None
            if series:
                self.wire(self.board(bp), (series, "1"), t)
                self.wire((series, "2"), node, t)
            else:
                self.wire(node, self.board(bp), t)
            self.map_pin(iid, pin.name, bp)
            return
        if t == "passive":  # LEDs and buttons
            if comp.id == "led_5mm":
                if pin.name == "K":
                    self.wire(node, self.board("GND"), "ground")
                else:
                    self.wire_pin(iid, comp, ComponentPin(name="A", type="digital_in"), ext5)
            elif comp.id == "push_button":
                if pin.name == "2":
                    self.wire(node, self.board("GND"), "ground")
                else:
                    bp = self.take()  # needs an internal pull-up, so not an input-only pin
                    if bp:
                        self.wire(node, self.board(bp), "digital_out", note="Enable the internal pull-up")
                        self.map_pin(iid, "BUTTON", bp)
            return
        if t in ("load_plus", "load_minus"):
            return  # handled by plan_loads; leftovers stay open and the validator reports them

    def driver_pin_needed(self, iid: str, comp: Component, pin: ComponentPin) -> bool:
        if "motor_driver" not in comp.provides:
            return False
        ch = pin.name[0] if pin.name[:1] in ("A", "B") else pin.name[3:4] if pin.name.startswith("PWM") else None
        return ch is not None and (iid, ch) in getattr(self, "driver_channels", set())

    def plan_buses(self) -> list[Bus]:
        buses: list[Bus] = []
        comps = [(iid, c) for iid, c in self.parts.items() if iid != self.board_iid]
        bc_iface = {bc.instance_id: bc.interface for bc in self.bom.components}

        # I2C ------------------------------------------------------------------------------------
        i2c = [(iid, c) for iid, c in comps if c.pin("SDA") and c.pin("SCL")
               and bc_iface.get(iid) in ("", "i2c") and "i2c_mux" not in c.provides]
        if i2c:
            sda, scl = self.default_pin("i2c_sda_default"), self.default_pin("i2c_scl_default")
            mux = next(iter(self.others(provides="i2c_mux")), None)
            pools = Counter()
            for iid, c in i2c:
                pools[frozenset(c.i2c_addresses)] += self.qty(iid)
            members, ch = [], 0
            if mux:
                self.wire((mux, "SDA"), self.board(sda), "i2c_sda")
                self.wire((mux, "SCL"), self.board(scl), "i2c_scl")
                members.append(mux)
            for iid, c in i2c:
                crowded = pools[frozenset(c.i2c_addresses)] > len(c.i2c_addresses)
                if mux and crowded and ch < 8:
                    self.wire((iid, "SDA"), (mux, f"SD{ch}"), "i2c_sda", note=f"Multiplexer channel {ch}")
                    self.wire((iid, "SCL"), (mux, f"SC{ch}"), "i2c_scl", note=f"Multiplexer channel {ch}")
                    ch += 1
                else:
                    self.wire((iid, "SDA"), self.board(sda), "i2c_sda")
                    self.wire((iid, "SCL"), self.board(scl), "i2c_scl")
                    members.append(iid)
            buses.append(Bus(type="i2c", name="I2C0", sda=sda, scl=scl, members=members,
                             pullups="on breakout modules" if all(c.onboard_pullups for _, c in i2c) else None))
            self.pin_map.update(I2C_SDA=sda, I2C_SCL=scl)

        # SPI ------------------------------------------------------------------------------------
        spi = [(iid, c) for iid, c in comps if any(p.type == "spi_sck" for p in c.pins)
               and bc_iface.get(iid) in ("", "spi")]
        if spi:
            pins = {"spi_mosi": self.default_pin("spi_mosi_default"),
                    "spi_miso": self.default_pin("spi_miso_default", output=False),
                    "spi_sck": self.default_pin("spi_sck_default")}
            cs_default = next((p.name for p in self.po.pins_with("spi_cs_default")
                               if p.name not in self.used and not set(p.caps) & AVOID_CAPS), None)
            for iid, c in spi:
                for p in c.pins:
                    if p.type in pins and pins[p.type]:
                        self.wire((iid, p.name), self.board(pins[p.type]), p.type)
                    elif p.type == "spi_cs":
                        cs, cs_default = (cs_default, None) if cs_default else (self.take(), None)
                        if cs:
                            self.used.add(cs)
                            self.wire((iid, p.name), self.board(cs), "spi_cs")
                            self.map_pin(iid, "CS", cs)
            buses.append(Bus(type="spi", name="SPI0", mosi=pins["spi_mosi"], miso=pins["spi_miso"],
                             sck=pins["spi_sck"], members=[iid for iid, _ in spi]))
            self.pin_map.update(SPI_MOSI=pins["spi_mosi"], SPI_MISO=pins["spi_miso"], SPI_SCK=pins["spi_sck"])

        # UART -----------------------------------------------------------------------------------
        ok = lambda p: not set(p.caps) & AVOID_CAPS and p.name not in self.po.forbidden_pins \
            and p.name not in self.used  # noqa: E731
        hw = [p.name for p in self.po.pins_with("uart_tx") if ok(p)]
        hr = [p.name for p in self.po.pins_with("uart_rx") if ok(p)]
        for iid, c in comps:
            tx = next((p for p in c.pins if p.type == "uart_tx"), None)
            rx = next((p for p in c.pins if p.type == "uart_rx"), None)
            if not (tx and rx):
                continue
            board_rx = hr.pop(0) if hr and hw else self.take(output=False)
            board_tx = hw.pop(0) if hw else self.take()
            if not (board_rx and board_tx):
                continue
            self.used |= {board_rx, board_tx}
            self.signal_into_board((iid, tx.name), tx, board_rx, "uart_tx")
            self.wire((iid, rx.name), self.board(board_tx), "uart_rx")
            self.map_pin(iid, "RX_PIN", board_rx)
            self.map_pin(iid, "TX_PIN", board_tx)

        # I2S (one shared bus) ---------------------------------------------------------------------
        i2s = [(iid, c) for iid, c in comps if any(p.type.startswith("i2s_") for p in c.pins)]
        if i2s:
            by_note = {k: next((p.name for p in self.po.pins if k in (p.note or "")), None)
                       for k in ("PCM_CLK", "PCM_FS", "PCM_DIN", "PCM_DOUT")}
            fixed = all(by_note.values())
            clk = by_note["PCM_CLK"] if fixed else self.take({"i2s_capable"})
            ws = by_note["PCM_FS"] if fixed else self.take({"i2s_capable"})
            if not (clk and ws):
                i2s = []  # board has no I2S; the BOM validator reports MISSING_INTERFACE
            self.used |= {clk, ws} - {None}
            for iid, c in i2s:
                for p in c.pins:
                    if p.type == "i2s_bclk":
                        self.wire((iid, p.name), self.board(clk), p.type)
                    elif p.type == "i2s_ws":
                        self.wire((iid, p.name), self.board(ws), p.type)
                    elif p.type in ("i2s_data_out", "i2s_data_in"):
                        bp = by_note["PCM_DIN" if p.type == "i2s_data_out" else "PCM_DOUT"] if fixed \
                            else self.take({"i2s_capable"})
                        if not bp:
                            continue
                        self.used.add(bp)
                        self.wire((iid, p.name), self.board(bp), p.type)
                        self.map_pin(iid, p.name, bp)
            if i2s:
                self.pin_map.update(I2S_BCLK=clk, I2S_WS=ws)
                buses.append(Bus(type="i2s", name="I2S0", sck=clk, members=[iid for iid, _ in i2s]))

        # 1-Wire (one shared pin + pull-up) --------------------------------------------------------
        ow = [(iid, c) for iid, c in comps if any(p.type == "onewire" for p in c.pins)]
        bp = self.take() if ow else None
        if bp:
            for iid, c in ow:
                p = next(p for p in c.pins if p.type == "onewire")
                self.wire((iid, p.name), self.board(bp), "onewire")
            r = self.take_helper("pullup", prefer_value="4.7k")
            if r:
                self.wire((r, "1"), self.board(bp), "onewire", note="Pull-up")
                self.wire((r, "2"), self.board(self.logic_rail), "power")
            self.pin_map["ONEWIRE"] = bp
            buses.append(Bus(type="onewire", name="1-Wire", members=[iid for iid, _ in ow],
                             pullups=f"{r} to {self.logic_rail}" if r else None))
        return buses

    def qty(self, iid: str) -> int:
        return next((bc.quantity for bc in self.bom.components if bc.instance_id == iid), 1)

    def assembly_notes(self) -> list[str]:
        notes = ["Unplug USB and every supply before wiring.",
                 "Wire all GND connections first, then power, then signals."]
        if any(c.peak_current_ma > HIGH_CURRENT_MA for i, c in self.parts.items() if i != self.board_iid):
            notes.append("Power high-current loads from the external supply, never from the board's 3V3 pin.")
        return notes + self.notes

    def safety(self) -> list[str]:
        out = []
        ids = {c.id for c in self.parts.values()}
        if ids & {"battery_18650"}:
            out.append("Li-ion cells: use the protected charger, never short or puncture the cell.")
        if ids & {"relay_1ch"}:
            out.append("Relay contacts can switch mains, but mains wiring is dangerous: use low-voltage loads.")
        if any(c.peak_current_ma >= 1000 for c in self.parts.values() if c.category != "board"):
            out.append("High currents: use thick enough wires and keep them off the breadboard.")
        return out


def allocate_wiring(bom: Bom, catalog: Catalog | None = None, constraints: Constraints | None = None) -> Wiring:
    catalog = catalog or get_catalog()
    if not any(catalog.get(bc.id) and catalog.get(bc.id).category == "board" for bc in bom.components):
        return Wiring(wiring_notes=["No board in the BOM: nothing to wire."])
    return _Allocator(bom, catalog, constraints).allocate()
