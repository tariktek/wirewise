"""Rule-based wiring validation (spec §7). Pure Python, no LLM.

Two kinds of nets are built from the wiring:
- electrical nets: pins joined by wires (used for voltage, power, ground and pull-up rules);
- logical nets: electrical nets also joined *through* signal pass-through helpers (voltage divider
  IN/OUT, level shifter HVn/LVn, series resistor 1/2), so a signal that crosses a divider still
  "arrives" at the board pin (used for capability, conflict and bus rules).
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from app import devices
from app.catalog import Catalog, get_catalog
from app.models import (
    Bom, BoardPin, BoardPinout, Component, ComponentPin, Constraints, ValidationIssue, ValidationResult, Wiring,
)
from app.units import fmt, parse_value

Node = tuple[str, str]  # (instance_id, pin name)

LOGIC_5V = 4.5
VOLTAGE_TOLERANCE = 0.10
LEVEL_FIX = {"level_shift", "voltage_divider"}

SHAREABLE = {"i2c_sda", "i2c_scl", "spi_mosi", "spi_miso", "spi_sck", "onewire", "i2s_bclk", "i2s_ws"}
BOARD_DRIVES = {"digital_in", "pwm_in", "uart_rx", "spi_mosi", "spi_sck", "spi_cs", "i2s_bclk", "i2s_ws",
                "i2s_data_in", "i2c_sda", "i2c_scl", "onewire", "digital_io", "analog_in"}
POWER_TYPES = {"power_in", "power_out", "ground", "load_plus", "load_minus"}
NEUTRAL_TYPES = {"passive"}
SIGNAL_TYPES = {"digital_in", "digital_out", "digital_io", "analog_out", "analog_in", "pwm_in", "i2c_sda", "i2c_scl",
                "spi_mosi", "spi_miso", "spi_sck", "spi_cs", "uart_tx", "uart_rx", "onewire", "i2s_bclk",
                "i2s_ws", "i2s_data_in", "i2s_data_out", "csi"}

# Component-to-component pairs that may be wired directly (unordered).
_PAIRS = [
    ("uart_tx", "uart_rx"), ("i2s_data_out", "i2s_data_in"),
    ("digital_out", "digital_in"), ("digital_out", "digital_io"), ("digital_io", "digital_in"),
    ("digital_out", "pwm_in"), ("digital_io", "pwm_in"),
    ("power_out", "power_in"), ("power_out", "load_plus"), ("power_in", "load_plus"),
    ("load_plus", "load_minus"), ("load_minus", "ground"), ("load_minus", "power_in"),
    ("digital_in", "power_in"), ("digital_in", "power_out"), ("digital_in", "ground"),  # tied inputs
    # Comparator / op-amp / 555 inputs: read a signal, a node of the same circuit or a rail.
    ("analog_in", "analog_out"), ("analog_in", "digital_out"), ("analog_in", "digital_io"),
    ("analog_in", "power_out"), ("analog_in", "power_in"), ("analog_in", "ground"),
]
COMPATIBLE = {frozenset(p) for p in _PAIRS} | {
    frozenset({t}) for t in SHAREABLE | {"csi", "digital_io", "digital_in", "analog_in", "ground", "power_in",
                                         "load_plus", "load_minus"}
}

# A dedicated function pin (flight-controller socket: UART, motor output, I2C) is not a GPIO but takes
# exactly this signal.
DEDICATED_CAPS = {
    "uart_tx": {"uart_tx", "uart_rx"}, "uart_rx": {"uart_tx", "uart_rx"}, "pwm_in": {"pwm"},
    "i2c_sda": {"i2c_sda_default"}, "i2c_scl": {"i2c_scl_default"},
}

BUS_DEFAULT_CAP = {
    "i2c_sda": "i2c_sda_default", "i2c_scl": "i2c_scl_default",
    "spi_mosi": "spi_mosi_default", "spi_miso": "spi_miso_default", "spi_sck": "spi_sck_default",
}


class _UF:
    def __init__(self):
        self.parent: dict = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        self.parent[self.find(a)] = self.find(b)

    def groups(self) -> dict:
        out = defaultdict(set)
        for x in list(self.parent):
            out[self.find(x)].add(x)
        return out


@dataclass
class _Edge:
    a: Node
    b: Node
    vias: list[str] = field(default_factory=list)


def _fmt(n: Node) -> str:
    return f"{n[0]}.{n[1]}"


def _issue(level, code, message, nodes=(), instance_ids=()) -> ValidationIssue:
    ids = list(dict.fromkeys([*instance_ids, *(n[0] for n in nodes)]))
    return ValidationIssue(level=level, code=code, message=message, instance_ids=ids,
                           pins=[_fmt(n) for n in nodes])


def _in_range(src: list[float], sink: list[float], tol: float = VOLTAGE_TOLERANCE) -> bool:
    lo, hi = min(sink), max(sink)
    return min(src) >= lo * (1 - tol) and max(src) <= hi * (1 + tol)


class _Ctx:
    def __init__(self, bom: Bom, wiring: Wiring, catalog: Catalog, constraints: Constraints | None):
        self.catalog = catalog
        self.bom = bom
        self.wiring = wiring
        self.constraints = constraints or Constraints()
        self.issues: list[ValidationIssue] = []

        self.parts: dict[str, Component] = {
            bc.instance_id: catalog.get(bc.id) for bc in bom.components if bc.id in catalog
        }
        self.qty = {bc.instance_id: bc.quantity for bc in bom.components}
        # Every board of the plan: the main board (the microcontroller or flight controller) and, in one
        # device, a companion computer wired to it (a Linux board: Raspberry Pi). Each board pin is checked
        # against its own board's pinout.
        self.boards: dict[str, BoardPinout] = {}
        for bc in bom.components:
            comp = catalog.get(bc.id) if bc.id in catalog else None
            if comp is not None and comp.category == "board" and catalog.pinout(bc.id) is not None:
                self.boards.setdefault(bc.instance_id, catalog.pinout(bc.id))
        self.board_iid: str | None = main_board(bom, catalog)
        self.board: Component | None = self.parts.get(self.board_iid) if self.board_iid else None
        self.pinout: BoardPinout | None = self.boards.get(self.board_iid) if self.board_iid else None

        self.edges: list[_Edge] = []
        self._roles: dict[Node, str] = {}
        self.via_only: set[str] = set()
        self._collect_edges()
        self.connected: set[Node] = {n for e in self.edges for n in (e.a, e.b)}

        self.elec = _UF()
        self.logic = _UF()
        for n in self.connected:
            self.elec.find(n)
            self.logic.find(n)
        for e in self.edges:
            self.elec.union(e.a, e.b)
            self.logic.union(e.a, e.b)
        self._pass_through()
        self.elec_groups = self.elec.groups()
        self.logic_groups = self.logic.groups()

    # --- construction -----------------------------------------------------------------------
    def _known(self, node: Node) -> bool:
        iid, pin = node
        if iid in self.boards:
            return bool(self.boards[iid].pins_named(pin))
        comp = self.parts.get(iid)
        return bool(comp and comp.pin(pin))

    def _check_ref(self, node: Node) -> bool:
        iid, pin = node
        if iid not in self.parts:
            self.issues.append(_issue("error", "UNKNOWN_INSTANCE",
                                      f"'{iid}' is not an instance in the BOM.", instance_ids=[iid]))
            return False
        if not self._known(node):
            what = f"the board {iid}" if iid in self.boards else self.parts[iid].name
            self.issues.append(_issue("error", "UNKNOWN_PIN", f"{what} has no pin '{pin}'.", [node]))
            return False
        return True

    def _collect_edges(self):
        raw = [(c.from_, c.to, [v.instance_id for v in c.via]) for c in self.wiring.connections]
        raw += [(p.from_, p.to, []) for p in self.wiring.power_connections]
        for frm, to, vias in raw:
            for v in vias:
                if v not in self.parts:
                    self.issues.append(_issue("error", "UNKNOWN_INSTANCE",
                                              f"via '{v}' is not an instance in the BOM.", instance_ids=[v]))
            a, b = (frm.instance_id, frm.pin), (to.instance_id, to.pin)
            ok_a, ok_b = self._check_ref(a), self._check_ref(b)
            if ok_a and ok_b:
                self.edges.append(_Edge(a, b, [v for v in vias if v in self.parts]))
        wired = {n[0] for e in self.edges for n in (e.a, e.b)}
        self.via_only = {v for e in self.edges for v in e.vias} - wired

    def _pass_through(self):
        """Join logical nets across dividers, level shifters and series resistors. An inline power module
        (current sensor between battery and ESCs) is copper from IN to OUT: one electrical net."""
        for iid, comp in self.parts.items():
            if "inline_power" in comp.provides:
                for x, y in (("IN+", "OUT+"), ("IN-", "OUT-")):
                    a, b = (iid, x), (iid, y)
                    if a in self.connected and b in self.connected:
                        self.elec.union(a, b)
                        self.logic.union(a, b)
                continue
            pairs = []
            if "voltage_divider" in comp.provides:
                pairs = [("IN", "OUT")]
            elif "level_shift" in comp.provides:
                pairs = [(p.name, "LV" + p.name[2:]) for p in comp.pins if p.name.startswith("HV") and p.name != "HV"]
            elif "series_resistor" in comp.provides:
                pairs = [("1", "2")]
            for x, y in pairs:
                a, b = (iid, x), (iid, y)
                if a in self.connected and b in self.connected:
                    self.logic.union(a, b)

    # --- node helpers -------------------------------------------------------------------------
    def is_board(self, n: Node) -> bool:
        return n[0] in self.boards

    def pinout_of(self, n: Node) -> BoardPinout | None:
        return self.boards.get(n[0])

    def board_pins(self, n: Node) -> list[BoardPin]:
        po = self.boards.get(n[0])
        return po.pins_named(n[1]) if po else []

    def board_caps(self, n: Node) -> set[str]:
        return {c for p in self.board_pins(n) for c in p.caps}

    def board_role(self, n: Node) -> str:
        caps = self.board_caps(n)
        if "ground" in caps:
            return "ground"
        if "power" in caps:
            return "power"
        if caps & {"control", "nc"}:
            return "control"
        return "signal"

    def comp_pin(self, n: Node) -> ComponentPin | None:
        comp = self.parts.get(n[0])
        return comp.pin(n[1]) if comp and not self.is_board(n) else None

    def ptype(self, n: Node) -> str | None:
        """The pin's type; for a dual-role pin ('RXD/SDA') the role the wiring gives it."""
        p = self.comp_pin(n)
        if p is None:
            return None
        if not p.alt_types:
            return p.type
        if n not in self._roles:
            self._roles[n] = self._pick_role(n, [p.type, *p.alt_types])
        return self._roles[n]

    def _pick_role(self, n: Node, roles: list[str]) -> str:
        """The first role that the rest of the net takes: a board pin with that bus capability, or a part
        pin of a matching type (single-role pins only, so this never recurses). Otherwise the main type."""
        caps = {c for m in self.lnet(n) if self.is_board(m) for c in self.board_caps(m)}
        others = set()
        for m in self.lnet(n):
            q = self.comp_pin(m) if m != n else None
            if q is not None and not q.alt_types:
                others.add(q.type)
        for t in roles:
            if t in BUS_DEFAULT_CAP and BUS_DEFAULT_CAP[t] in caps:
                return t
            if t in DEDICATED_CAPS and caps & DEDICATED_CAPS[t] and not t.startswith("i2c"):
                return t
            if any(frozenset({t, o}) in COMPATIBLE and o not in NEUTRAL_TYPES for o in others):
                return t
        return roles[0]

    def net(self, n: Node) -> set[Node]:
        return self.elec_groups.get(self.elec.find(n), {n})

    def lnet(self, n: Node) -> set[Node]:
        return self.logic_groups.get(self.logic.find(n), {n})

    def board_signal_nodes(self) -> list[Node]:
        return sorted({n for n in self.connected if self.is_board(n) and self.board_role(n) == "signal"})

    def sources(self, net: set[Node]) -> list[tuple[Node, list[float]]]:
        """Power sources in a net: board rails that supply a voltage and component power_out pins."""
        out = []
        for n in net:
            if self.is_board(n):
                rail = self.boards[n[0]].rail(n[1])
                if rail and rail.voltage and self.board_role(n) == "power":
                    out.append((n, [rail.voltage]))
            else:
                p = self.comp_pin(n)
                if p and p.type == "power_out" and p.voltage:
                    out.append((n, p.voltage))
        return out

    def net_vias(self, net: set[Node]) -> set[str]:
        return {v for e in self.edges if e.a in net or e.b in net for v in e.vias}

    @property
    def uses_wifi(self) -> bool:
        return "wifi" in self.bom.connectivity or self.constraints.wireless == "wifi"

    def is_3v3_only(self, iid: str) -> bool:
        po = self.boards.get(iid)
        return bool(po) and po.logic_v < LOGIC_5V and not po.five_v_tolerant

    def board_uart_dir(self, n: Node) -> str | None:
        """'uart_tx' / 'uart_rx' for a board pin that is one hardware UART line, else None."""
        caps = self.board_caps(n) & {"uart_tx", "uart_rx"}
        return next(iter(caps)) if len(caps) == 1 else None


def main_board(bom: Bom, catalog: Catalog) -> str | None:
    """The instance of the plan's main board: the first board that is not a companion computer (a Linux
    board wired to a microcontroller or flight controller), else the first board."""
    boards = [bc for bc in bom.components if bc.id in catalog and catalog.get(bc.id).category == "board"]
    main = next((bc for bc in boards if not is_companion(catalog.get(bc.id))), None) or (boards[0] if boards else None)
    return main.instance_id if main else None


def companion_board(bom: Bom, catalog: Catalog) -> str | None:
    """The instance of the companion computer wired to the main board, if the plan has exactly that pair."""
    main = main_board(bom, catalog)
    boards = [bc for bc in bom.components if bc.id in catalog and catalog.get(bc.id).category == "board"
              and bc.instance_id != main]
    if len(boards) == 1 and main and is_companion(catalog.get(boards[0].id)) \
            and not is_companion(catalog.get(next(bc.id for bc in bom.components if bc.instance_id == main))):
        return boards[0].instance_id
    return None


def is_companion(comp: Component | None) -> bool:
    """A board that can run beside the main board as its companion computer (vision, logging, links)."""
    return comp is not None and comp.category == "board" and "linux" in comp.provides


# ---------------------------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------------------------

SERIES_HELPERS = {"series_resistor", "voltage_divider", "level_shift", "pullup"}


def _via_not_helper(ctx: _Ctx):
    """`via` names a helper the signal passes through (resistor, divider, level shifter). A switch, relay
    or module named there is not wired at all: the wire is drawn straight past it."""
    seen = set()
    for e in ctx.edges:
        for v in e.vias:
            comp = ctx.parts[v]
            if v in seen or SERIES_HELPERS & set(comp.provides) or "resistor" in comp.id:
                continue
            seen.add(v)
            ctx.issues.append(_issue("error", "VIA_NOT_HELPER",
                                     f"{comp.name} ({v}) is named in `via`, but only series helpers (resistor, "
                                     f"divider, level shifter) go there. Wire its own pins instead"
                                     + (" (COM to the supply, NO to the load)." if _switch_throws(comp) else "."),
                                     [e.a, e.b], [v]))


def _forbidden(ctx: _Ctx):
    for n in sorted(ctx.connected):
        if ctx.is_board(n) and n[1] in set(ctx.pinout_of(n).forbidden_pins):
            note = next((p.note for p in ctx.board_pins(n) if p.note), "reserved on this board")
            ctx.issues.append(_issue("error", "FORBIDDEN_PIN", f"{_fmt(n)} must not be used: {note}.", [n]))


def _pin_conflict(ctx: _Ctx):
    for b in ctx.board_signal_nodes():
        net = ctx.lnet(b)
        board_nodes = sorted(n for n in net if ctx.is_board(n))
        comp_nodes = sorted(n for n in net if not ctx.is_board(n) and ctx.ptype(n) not in NEUTRAL_TYPES | {None})
        # A supply rail read through a divider (battery monitor) is one measured voltage, not several signals:
        # the power pins that reach the board pin only through the divider count as one signal.
        # Everything on that rail counts, also the loads it feeds (seen: a 12V rail that also feeds a siren's M+).
        copper = ctx.net(b)
        rail = [n for n in comp_nodes if n not in copper
                and (ctx.ptype(n) in ("power_in", "power_out") or ctx.sources(ctx.net(n)))]
        comp_nodes = [n for n in comp_nodes if n not in rail] + rail[:1]
        if b != board_nodes[0]:
            continue  # report each net once
        types = {ctx.ptype(n) for n in comp_nodes}
        shared_ok = len(types) == 1 and types <= SHAREABLE
        # Two boards may share a net (flight controller TX to the companion's RX); two pins of one board may not.
        same = next((g for g in (sorted(n for n in board_nodes if n[0] == iid) for iid in ctx.boards) if len(g) > 1), None)
        if same:
            ctx.issues.append(_issue("error", "PIN_CONFLICT",
                                     "Board pins " + ", ".join(_fmt(n) for n in same) + " are wired together.",
                                     same))
        elif len(comp_nodes) > 1 and not shared_ok and not _is_level_shift_pair(ctx, comp_nodes):
            ctx.issues.append(_issue("error", "PIN_CONFLICT",
                                     f"{_fmt(b)} carries several different signals: "
                                     + ", ".join(_fmt(n) for n in comp_nodes) + ".", [b, *comp_nodes]))


def _is_level_shift_pair(ctx: _Ctx, nodes: list[Node]) -> bool:
    """A signal plus the level-shifter channel it passes through is one signal, not a conflict."""
    real = [n for n in nodes if "level_shift" not in ctx.parts[n[0]].provides]
    return len(real) <= 1


def _input_only(ctx: _Ctx):
    for b in ctx.board_signal_nodes():
        if "input_only" not in ctx.board_caps(b):
            continue
        for n in sorted(ctx.lnet(b)):
            t = ctx.ptype(n)
            if t in BOARD_DRIVES and "level_shift" not in ctx.parts[n[0]].provides:
                ctx.issues.append(_issue("error", "INPUT_ONLY_AS_OUTPUT",
                                         f"{_fmt(b)} is input-only but {_fmt(n)} ({t}) must be driven by the board.",
                                         [b, n]))
        # A switch to GND needs a pull-up; input-only pins (ESP32 GPIO34-39) have no internal one.
        switches = [n for n in sorted(ctx.lnet(b)) if (p := ctx.comp_pin(n)) and p.needs_pullup]
        net = ctx.net(b)
        pulled = any("pullup" in ctx.parts[m[0]].provides for m in net if not ctx.is_board(m))             or any("pullup" in ctx.parts[v].provides for v in ctx.net_vias(net))
        if switches and not pulled:
            ctx.issues.append(_issue("warning", "INPUT_ONLY_NO_PULLUP",
                                     f"{_fmt(switches[0])} is a switch to GND on {_fmt(b)}, which is input-only "
                                     "and has no internal pull-up: add a 10k pull-up to 3V3 or use another GPIO.",
                                     [b, switches[0]]))


def _capability(ctx: _Ctx):
    for b in ctx.board_signal_nodes():
        matrix = ctx.pinout_of(b).pin_matrix
        caps = ctx.board_caps(b)
        for n in sorted(ctx.lnet(b)):
            t = ctx.ptype(n)
            if t is None or t in NEUTRAL_TYPES or "level_shift" in ctx.parts[n[0]].provides:
                continue
            need = None
            if t == "analog_out" and not caps & {"adc", "adc1", "adc2"}:
                need = "an ADC"
            elif t == "pwm_in" and "pwm" not in caps:
                need = "PWM"
            elif t == "csi" and "csi" not in caps:
                need = "a camera (CSI) connector"
            elif t.startswith("i2s_") and "i2s_capable" not in caps:
                need = "I2S"
            elif t in BUS_DEFAULT_CAP and not matrix and BUS_DEFAULT_CAP[t] not in caps:
                need = f"the board's fixed {t.replace('_', ' ').upper()} pin"
            elif t in SIGNAL_TYPES - {"analog_out", "csi"} and not caps & ({"gpio", "input_only"} | DEDICATED_CAPS.get(t, set())):
                need = "a GPIO"
            if need:
                ctx.issues.append(_issue("error", "CAPABILITY_MISMATCH",
                                         f"{_fmt(n)} ({t}) is on {_fmt(b)}, which lacks {need}.", [b, n]))


def _adc2_wifi(ctx: _Ctx):
    if not ctx.uses_wifi:
        return
    for b in ctx.board_signal_nodes():
        caps = ctx.board_caps(b)
        if "adc2" in caps and not caps & {"adc1", "adc"}:
            for n in sorted(ctx.lnet(b)):
                if ctx.ptype(n) == "analog_out":
                    ctx.issues.append(_issue("warning", "ADC2_WITH_WIFI",
                                             f"{_fmt(n)} is read on {_fmt(b)} (ADC2), which does not work while "
                                             "WiFi is on; use an ADC1 pin.", [b, n]))


def _strapping(ctx: _Ctx):
    for b in ctx.board_signal_nodes():
        caps = ctx.board_caps(b)
        if caps & {"strapping", "boot_sensitive"}:
            note = next((p.note for p in ctx.board_pins(b) if p.note), "affects boot")
            ctx.issues.append(_issue("warning", "STRAPPING_PIN_USED",
                                     f"{_fmt(b)} is a strapping/boot-sensitive pin ({note}).", [b]))


def _non_default_bus(ctx: _Ctx):
    for b in ctx.board_signal_nodes():
        matrix = ctx.pinout_of(b).pin_matrix
        caps = ctx.board_caps(b)
        for n in sorted(ctx.lnet(b)):
            t = ctx.ptype(n)
            if matrix and t in BUS_DEFAULT_CAP and BUS_DEFAULT_CAP[t] not in caps:
                ctx.issues.append(_issue("info", "NON_DEFAULT_BUS_PIN",
                                         f"{t.upper()} on {_fmt(b)} is not the default pin; "
                                         "set the pins explicitly in firmware.", [b, n]))
            elif t in ("uart_tx", "uart_rx") and not caps & {"uart_tx", "uart_rx"}:
                how = "set the pins explicitly in firmware" if matrix else "use a software serial port"
                ctx.issues.append(_issue("info", "NON_DEFAULT_BUS_PIN",
                                         f"UART on {_fmt(b)} is not a hardware UART pin; {how}.", [b, n]))


def _bus_split(ctx: _Ctx):
    """One I2C bus per board. A board with several I2C sockets (a flight controller: GPS1, I2C) has one bus
    per default pin pair, so parts on different sockets are not split."""
    for iid, po in ctx.boards.items():
        _bus_split_on(ctx, iid, len(po.pins_with("i2c_sda_default")) > 1)


def _bus_split_on(ctx: _Ctx, iid: str, sockets: bool):
    for sig in ("i2c_sda", "i2c_scl"):
        pins = sorted({b for b in ctx.board_signal_nodes()
                       if b[0] == iid and any(ctx.ptype(n) == sig for n in ctx.lnet(b))})
        if sockets and all(BUS_DEFAULT_CAP[sig] in ctx.board_caps(b) for b in pins):
            continue
        if len(pins) > 1:
            ctx.issues.append(_issue("warning", "BUS_SPLIT",
                                     f"I2C devices use several {sig[-3:].upper()} pins (" + ", ".join(p[1] for p in pins)
                                     + "); put them on one bus.", pins))


def _edge_types_ok(ctx: _Ctx, a: Node, b: Node) -> bool:
    if ctx.is_board(a) and ctx.is_board(b):
        ra, rb = ctx.board_role(a), ctx.board_role(b)
        if a[0] != b[0]:  # a link between two boards: signal to signal, rail to rail, ground to ground
            return ra == rb and ra != "control"
        return not ({ra, rb} == {"power", "ground"} or (ra != rb and "ground" in {ra, rb}))
    if ctx.is_board(b):
        a, b = b, a
    if ctx.is_board(a):
        role, t = ctx.board_role(a), ctx.ptype(b)
        if t in NEUTRAL_TYPES:
            return True
        if t == "not_connected":
            return False
        tie = ctx.comp_pin(b).tie_to
        if role == "signal":
            return t in SIGNAL_TYPES
        if role == "power":
            return t in {"power_in", "power_out", "load_plus", "load_minus", "digital_in"} or tie == "VCC"
        if role == "ground":
            return t in {"ground", "load_minus", "digital_in"} or tie == "GND"
        return False  # control / nc pins
    ta, tb = ctx.ptype(a), ctx.ptype(b)
    if NEUTRAL_TYPES & {ta, tb}:
        return True
    if "not_connected" in (ta, tb):
        return False
    if {ta, tb} & {"load_plus", "load_minus"} and "digital_out" in (ta, tb):
        out = ctx.comp_pin(a) if ta == "digital_out" else ctx.comp_pin(b)
        return bool(out.max_current_ma)  # an output rated to drive a load (555 OUT: 200 mA); load checked by OUTPUT_OVERLOAD
    ties = {ctx.comp_pin(a).tie_to, ctx.comp_pin(b).tie_to}
    if "GND" in ties and "ground" in (ta, tb) or "VCC" in ties and {"power_in", "power_out"} & {ta, tb}:
        return True
    return frozenset({ta, tb}) in COMPATIBLE


def _signal_types(ctx: _Ctx):
    for e in ctx.edges:
        ta, tb = ctx.ptype(e.a), ctx.ptype(e.b)
        if {ta, tb} <= {"uart_tx", "uart_rx"} and ta == tb:
            continue  # reported as UART_NOT_CROSSED
        if not _edge_types_ok(ctx, e.a, e.b):
            da = ta or f"board {ctx.board_role(e.a)} pin"
            db = tb or f"board {ctx.board_role(e.b)} pin"
            ctx.issues.append(_issue("error", "SIGNAL_TYPE_MISMATCH",
                                     f"{_fmt(e.a)} ({da}) cannot connect to {_fmt(e.b)} ({db}).", [e.a, e.b]))


def _uart_crossed(ctx: _Ctx):
    seen = set()
    for e in ctx.edges:
        if ctx.is_board(e.a) and ctx.is_board(e.b) and e.a[0] != e.b[0]:
            da, db = ctx.board_uart_dir(e.a), ctx.board_uart_dir(e.b)
            if da and da == db:  # flight controller TELEM1_TX to the companion's TX
                want = "RX" if da == "uart_tx" else "TX"
                ctx.issues.append(_issue("error", "UART_NOT_CROSSED",
                                         f"{_fmt(e.a)} ({da[-2:].upper()}) must go to the other board's {want}, "
                                         f"not {_fmt(e.b)}.", [e.a, e.b]))
            continue
        for a, b in ((e.a, e.b), (e.b, e.a)):
            t = ctx.ptype(a)
            if t not in ("uart_tx", "uart_rx"):
                continue
            other = ctx.ptype(b)
            bad = other == t
            if ctx.is_board(b):
                caps = ctx.board_caps(b)
                bad = t in caps and ({"uart_tx", "uart_rx"} - {t}).isdisjoint(caps)
            key = frozenset({a, b})
            if bad and key not in seen:
                seen.add(key)
                want = "RX" if t == "uart_tx" else "TX"
                ctx.issues.append(_issue("error", "UART_NOT_CROSSED",
                                         f"{_fmt(a)} ({t[-2:].upper()}) must go to the other side's {want}, "
                                         f"not {_fmt(b)}.", [a, b]))


def _voltage(ctx: _Ctx):
    for n in sorted(ctx.connected):
        p = ctx.comp_pin(n)
        if p and p.type == "power_in" and p.voltage:
            bridge = "amplifier" in ctx.parts[n[0]].needs
            for src, v in ctx.sources(ctx.net(n)):
                if bridge and not _in_range(v, p.voltage) and max(v) <= max(p.voltage) * (1 + VOLTAGE_TOLERANCE):
                    # A bare bridge (load cell, strain gauge) gives a smaller signal at a lower excitation; it
                    # does not fail. Its range is the recommended one (HX711 modules give it about 4.3 V).
                    ctx.issues.append(_issue("warning", "LOW_EXCITATION",
                                             f"{_fmt(n)} is excited with {_vtext(v)} from {_fmt(src)}, below its "
                                             f"recommended {_vtext(p.voltage)}: the signal is smaller (calibrate "
                                             "after wiring).", [n, src]))
                elif not _in_range(v, p.voltage):
                    ctx.issues.append(_issue("error", "VOLTAGE_MISMATCH",
                                             f"{_fmt(n)} accepts {_vtext(p.voltage)} but is fed {_vtext(v)} "
                                             f"from {_fmt(src)}.", [n, src]))
        if p and p.type == "power_out" and p.voltage:
            for m in ctx.net(n):
                rail = ctx.pinout_of(m).rail(m[1]) if ctx.is_board(m) else None
                if not rail or ctx.board_role(m) != "power":
                    continue
                accepts = rail.accepts or ([rail.voltage] if rail.voltage else None)
                if accepts and not _in_range(p.voltage, accepts, 0 if rail.accepts else VOLTAGE_TOLERANCE):
                    ctx.issues.append(_issue("error", "VOLTAGE_MISMATCH",
                                             f"{_fmt(n)} supplies {_vtext(p.voltage)} but {_fmt(m)} accepts "
                                             f"{_vtext(accepts)}.", [n, m]))


def _vtext(v: list[float]) -> str:
    return f"{v[0]:g}V" if len(v) == 1 or v[0] == v[-1] else f"{min(v):g}-{max(v):g}V"


def _unsafe_logic(ctx: _Ctx):
    if not any(ctx.is_3v3_only(iid) for iid in ctx.boards):
        return
    for e in ctx.edges:  # a 5V board's signal straight into a 3.3V board (Arduino TX into a Raspberry Pi RX)
        if not (ctx.is_board(e.a) and ctx.is_board(e.b) and e.a[0] != e.b[0]):
            continue
        for hi, lo in ((e.a, e.b), (e.b, e.a)):
            if ctx.board_uart_dir(hi) == "uart_rx" or ctx.board_uart_dir(lo) == "uart_tx":
                continue  # the 5V side only listens here
            if ctx.board_role(hi) == "signal" and ctx.pinout_of(hi).logic_v >= LOGIC_5V and ctx.is_3v3_only(lo[0]) \
                    and not any(LEVEL_FIX & set(ctx.parts[v].provides) for v in e.vias):
                ctx.issues.append(_issue("error", "UNSAFE_LOGIC_LEVEL",
                                         f"{_fmt(hi)} drives {ctx.pinout_of(hi).logic_v:g}V logic straight into "
                                         f"{_fmt(lo)} (3.3V, not 5V tolerant); put a level shifter between the boards.",
                                         [hi, lo]))
    for n in sorted(ctx.connected):
        p = ctx.comp_pin(n)
        if not p or (p.output_v or 0) < LOGIC_5V:
            continue
        net = ctx.net(n)
        board_hits = sorted(m for m in net if ctx.is_board(m) and ctx.board_role(m) == "signal" and ctx.is_3v3_only(m[0]))
        fixed = any(LEVEL_FIX & set(ctx.parts[v].provides) for v in ctx.net_vias(net))
        if board_hits and not fixed:
            ctx.issues.append(_issue("error", "UNSAFE_LOGIC_LEVEL",
                                     f"{_fmt(n)} outputs {p.output_v:g}V straight into {_fmt(board_hits[0])} "
                                     "(3.3V, not 5V tolerant); add a voltage divider or level shifter.",
                                     [n, *board_hits]))


def _switch_throws(comp: Component) -> tuple[str, list[str]] | None:
    """A switch or relay contact set: its COM pin and its throws (NO / NC), else None."""
    names = {p.name.upper(): p.name for p in comp.pins}
    throws = [names[t] for t in ("NO", "NC") if t in names]
    return (names["COM"], throws) if "COM" in names and throws else None


def _switched_supply(ctx: _Ctx) -> _UF:
    """Copper nets joined through relay contacts (a part whose load pins are all load_plus: COM/NO/NC)
    and through switch contacts (COM/NO/NC, e.g. a power toggle switch). A load behind a relay or a power
    switch is powered when the contact closes, so its supply counts."""
    sw = _UF()
    for e in ctx.edges:
        sw.union(e.a, e.b)
    for iid, comp in ctx.parts.items():
        if any(p.type == "power_out" for p in comp.pins):
            continue
        loads = [p for p in comp.pins if p.type in ("load_plus", "load_minus")]
        if loads and all(p.type == "load_plus" for p in loads):
            for p in loads[1:]:
                sw.union((iid, loads[0].name), (iid, p.name))
        if contacts := _switch_throws(comp):
            for t in contacts[1]:
                sw.union((iid, contacts[0]), (iid, t))
    return sw


def _reaches_supply_through_switch(ctx: _Ctx, sw: _UF, node: Node) -> bool:
    root = sw.find(node)
    return any(ctx.sources({m}) for m in ctx.connected if sw.find(m) == root)


def _supply_hint(ctx: _Ctx, iid: str, pins: list[ComponentPin]) -> str:
    """The supplies this plan has, so a small model knows what to wire the pin to (it tends to invent
    jumpers otherwise). Board rails and the power outputs of BOM parts, matched to the pin's voltage."""
    want = {v for p in pins for v in (p.voltage or [])}
    # What this part feeds is not its supply (seen with Haiku: a buck converter whose output feeds board.5V
    # was told to take its input from board.5V). When it powers the board, every board rail is downstream.
    own: set[Node] = set()
    for p in ctx.parts[iid].pins:
        if p.type == "power_out" and (iid, p.name) in ctx.connected:
            own |= ctx.net((iid, p.name))
    fed = {n[0] for n in own if ctx.is_board(n) and ctx.board_role(n) == "power"}
    rails = [(f"{b}.{r.pin}", [r.voltage]) for b, po in ctx.boards.items() if b not in fed
             for r in po.power_rails if r.voltage]
    outs = [(f"{i}.{p.name}", p.voltage) for i, c in ctx.parts.items() if i != iid for p in c.pins
            if p.type == "power_out" and p.voltage and (i, p.name) not in own]
    fits = [(n, v) for n, v in rails + outs if not want or _in_range(v, sorted(want))]
    if not fits:
        return (" No supply in this plan fits it: add one to the BOM." if want else "")
    shown = ", ".join(f"{n} ({'/'.join(f'{x:g}' for x in v)}V)" for n, v in fits[:6])
    return f" Supplies in this plan that fit: {shown}. Wire {iid}'s power pin to one of them (directly or through a switch's COM -> NO)."


def _power_ground_required(ctx: _Ctx):
    sw: _UF | None = None
    for iid, comp in ctx.parts.items():
        if iid in ctx.boards or iid in ctx.via_only or not comp.pins:
            continue
        pins = comp.pins
        power_in = [p for p in pins if p.type == "power_in"]
        grounds = [p for p in pins if p.type == "ground"]
        conn = {p.name for p in pins if (iid, p.name) in ctx.connected}
        missing_power = False

        if power_in:
            powered = [p for p in power_in if p.name in conn]
            if not powered:
                missing_power = True
                ctx.issues.append(_issue("error", "MISSING_POWER", f"{comp.name} ({iid}) has no power connection."
                                         + _supply_hint(ctx, iid, power_in), instance_ids=[iid]))
            elif not any(ctx.sources(ctx.net((iid, p.name))) for p in powered):
                sw = sw or _switched_supply(ctx)
                if not any(_reaches_supply_through_switch(ctx, sw, (iid, p.name)) for p in powered):
                    missing_power = True
                    ctx.issues.append(_issue("error", "MISSING_POWER",
                                             f"{iid} power pin is wired but never reaches a supply."
                                             + _supply_hint(ctx, iid, powered),
                                             [(iid, p.name) for p in powered]))
            if grounds and not any(g.name in conn for g in grounds):
                ctx.issues.append(_issue("error", "MISSING_GROUND", f"{comp.name} ({iid}) has no GND connection.",
                                         instance_ids=[iid]))

        contacts = _switch_throws(comp)
        # A changeover (SPDT) contact used as on/off leaves one throw free: one connected throw is enough.
        free_throw = set(contacts[1]) if contacts and len(contacts[1]) > 1 and conn & set(contacts[1]) else set()
        for p in pins:
            if not p.required or p.type in ("ground", "not_connected") or p.name in conn or p.name in free_throw:
                continue
            if p.type == "power_in" and missing_power:
                continue
            ctx.issues.append(_issue("error", "UNCONNECTED_REQUIRED_PIN",
                                     f"{iid}.{p.name} must be connected.", [(iid, p.name)]))


def _floating_ground(ctx: _Ctx):
    if not ctx.board_iid:
        _return_path(ctx)
        return
    g = _UF()
    for e in ctx.edges:
        g.union(e.a, e.b)
    for iid, comp in ctx.parts.items():  # a part's own GND pins are one node
        gpins = [(iid, p.name) for p in comp.pins if p.type == "ground"]
        for a in gpins[1:]:
            g.union(gpins[0], a)
    board_gnd = (ctx.board_iid, "GND")
    # A second board wired to the main board shares its ground, or the signals between them have no reference.
    for iid in ctx.boards:
        linked = any(e for e in ctx.edges if {e.a[0], e.b[0]} == {iid, ctx.board_iid}
                     and ctx.board_role(e.a) == ctx.board_role(e.b) == "signal")
        if iid != ctx.board_iid and linked and g.find((iid, "GND")) != g.find(board_gnd):
            ctx.issues.append(_issue("error", "FLOATING_GROUND",
                                     f"{iid} talks to {ctx.board_iid} but their grounds are not tied: wire "
                                     f"{iid}.GND to {ctx.board_iid}.GND.", [(iid, "GND"), board_gnd]))
    for iid, comp in ctx.parts.items():
        if iid in ctx.boards or not any(p.type == "power_out" for p in comp.pins):
            continue
        gpins = [(iid, p.name) for p in comp.pins if p.type == "ground"]
        if not gpins or not any((iid, p.name) in ctx.connected for p in comp.pins):
            continue
        if not any(g.find(x) == g.find((b, "GND")) for x in gpins for b in ctx.boards):
            ctx.issues.append(_issue("error", "FLOATING_GROUND",
                                     f"{comp.name} ({iid}) ground is not tied to the board GND.", gpins[:1]))


def _rail_current(ctx: _Ctx):
    if not ctx.boards:
        return
    cur = _UF()
    for e in ctx.edges:
        cur.union(e.a, e.b)
    for iid, comp in ctx.parts.items():
        loads = [p for p in comp.pins if p.type in ("load_plus", "load_minus")]
        supplies = [p for p in comp.pins if p.type == "power_in" and p.voltage]
        if loads and supplies:  # driver: output current comes from its highest-voltage supply pin
            vm = max(supplies, key=lambda p: max(p.voltage))
            for p in loads:
                cur.union((iid, p.name), (iid, vm.name))
        elif loads and all(p.type == "load_plus" for p in loads):  # relay contacts pass current through
            for p in loads[1:]:
                cur.union((iid, loads[0].name), (iid, p.name))
    for b, po in ctx.boards.items():
        for rail in po.power_rails:
            if not rail.max_current_ma or not rail.voltage:
                continue
            rail_node = (b, rail.pin)
            if any(not ctx.is_board(src) for src, _ in ctx.sources(ctx.net(rail_node))):
                continue  # rail is fed by an external supply, not the board's regulator
            root = cur.find(rail_node)
            total, users = 0.0, []
            for iid, comp in ctx.parts.items():
                if iid == b:
                    continue
                if iid in ctx.boards:  # a second board fed from this rail is a load like any part
                    feeds = [p for p in ctx.boards[iid].power_rails if p.accepts or p.voltage]
                    on = [r for r in feeds if ctx.board_role((iid, r.pin)) == "power" and (iid, r.pin) in ctx.connected
                          and cur.find((iid, r.pin)) == root]
                    hit = bool(on)
                else:
                    pins = [p for p in comp.pins if p.type == "power_in"] or [p for p in comp.pins if p.type == "load_plus"]
                    hit = any((iid, p.name) in ctx.connected and cur.find((iid, p.name)) == root for p in pins)
                if hit:
                    total += comp.peak_current_ma * ctx.qty.get(iid, 1)
                    users.append(iid)
            if total > rail.max_current_ma:
                ctx.issues.append(_issue("warning", "RAIL_OVERCURRENT",
                                         f"Parts on {b}.{rail.pin} can draw ~{total:.0f} mA at peak, above its "
                                         f"~{rail.max_current_ma:.0f} mA limit; use an external supply.",
                                         [rail_node], users))


def _companion_power(ctx: _Ctx):
    """A companion computer (Raspberry Pi) beside the main board needs its own supply: on a drone or robot
    there is no wall socket for its USB-C adapter, and the main board's 5V rail cannot carry it."""
    for iid in ctx.boards:
        if iid == ctx.board_iid or not ctx.board_iid:
            continue
        rails = [(iid, r.pin) for r in ctx.boards[iid].power_rails if r.accepts]
        if not any(n in ctx.connected and any(not ctx.is_board(s) for s, _ in ctx.sources(ctx.net(n))) for n in rails):
            need = " / ".join(f"{_fmt(n)} ({_vtext(ctx.boards[iid].rail(n[1]).accepts)})" for n in rails) or "its power input"
            ctx.issues.append(_issue("warning", "COMPANION_POWER",
                                     f"{ctx.parts[iid].name} ({iid}) has no supply of its own in the wiring: feed "
                                     f"{need} from a regulator or BEC sized for it (a Raspberry Pi 5 wants 5V 5A), "
                                     f"or say it runs from its own USB-C adapter.", instance_ids=[iid]))


def _pullups(ctx: _Ctx):
    seen = set()
    for n in sorted(ctx.connected):
        t = ctx.ptype(n)
        if t not in ("i2c_sda", "i2c_scl", "onewire"):
            continue
        root = ctx.elec.find(n)
        if root in seen:
            continue
        seen.add(root)
        net = ctx.net(n)
        ok = any(ctx.parts[m[0]].onboard_pullups for m in net if not ctx.is_board(m))
        ok = ok or any("pull-up" in (p.note or "") for m in net for p in ctx.board_pins(m))
        ok = ok or any("pullup" in ctx.parts[m[0]].provides for m in net if not ctx.is_board(m))
        ok = ok or any("pullup" in ctx.parts[v].provides for v in ctx.net_vias(net))
        if not ok:
            users = sorted(m for m in net if ctx.ptype(m) == t)
            kind = "1-Wire" if t == "onewire" else "I2C"
            ctx.issues.append(_issue("warning", "MISSING_PULLUP",
                                     f"{kind} line {_fmt(users[0])} has no pull-up resistor "
                                     f"({'4.7k' if kind == '1-Wire' else '4.7k-10k'} to the logic rail).", users))


def _self_connection(ctx: _Ctx):
    for e in ctx.edges:
        if e.a == e.b:
            ctx.issues.append(_issue("error", "SELF_CONNECTION",
                                     f"A wire runs from {_fmt(e.a)} to itself; remove it or wire the pin it was meant for.",
                                     [e.a]))


SHORTABLE = ("passive", "load_plus", "load_minus")  # the two ends of a resistor, LED, switch, contact or motor


def _shorted_part(ctx: _Ctx):
    """Two ends of a two-terminal path (resistor, LED, button, switch, relay contact, motor output) on one copper
    net: the part is bypassed or short-circuited, e.g. a power switch with a wire around it."""
    for iid, comp in ctx.parts.items():
        if iid in ctx.boards:
            continue
        if contacts := _switch_throws(comp):
            # A changeover contact still switches while one throw is open: a spare wire from COM to the
            # other throw is harmless. Bypassed means every connected throw sits on COM's net.
            com = (iid, contacts[0])
            used = [(iid, t) for t in contacts[1]  # a throw wired to something outside the switch
                    if any(n[0] != iid for n in ctx.net((iid, t)))]
            if com in ctx.connected and used and all(ctx.elec.find(t) == ctx.elec.find(com) for t in used):
                ctx.issues.append(_issue("error", "SHORTED_PART",
                                         f"{_fmt(com)} and {_fmt(used[0])} are on the same net, so {comp.name} "
                                         f"({iid}) is bypassed and switches nothing; COM and the throw it closes "
                                         "need their own nets.", [com, used[0]]))
            continue
        ends = [(iid, p.name) for p in comp.pins if p.type in SHORTABLE and (iid, p.name) in ctx.connected]
        for i, a in enumerate(ends):
            b = next((b for b in ends[i + 1:] if ctx.elec.find(a) == ctx.elec.find(b)), None)
            if b is not None:
                ctx.issues.append(_issue("error", "SHORTED_PART",
                                         f"{_fmt(a)} and {_fmt(b)} are on the same net, so {comp.name} ({iid}) is "
                                         "bypassed or short-circuited; each end needs its own net.", [a, b]))
                break


# ---------------------------------------------------------------------------------------------
# Circuit rules (plans without a microcontroller, and LEDs everywhere)
# ---------------------------------------------------------------------------------------------

V_F_LED = 2.0  # forward voltage assumed for the current check: the lowest common colour gives the most current
INDUCTIVE = re.compile(r"motor|pump|fan|solenoid|valve|lock|relay")


def _is_resistor(comp: Component) -> bool:
    return (comp.value_unit == "ohm" or "resistor" in comp.id
            or bool({"series_resistor", "pullup", "variable_resistor"} & set(comp.provides)))


def _resistance(ctx: _Ctx, iid: str) -> float | None:
    comp = ctx.parts[iid]
    bc = next((c for c in ctx.bom.components if c.instance_id == iid), None)
    text = (bc.value if bc and bc.value else "") or comp.value or ""
    return parse_value(text, "ohm") if text else None


def _is_ground_net(ctx: _Ctx, net: set[Node]) -> bool:
    return any(ctx.ptype(n) == "ground" or ctx.board_role(n) == "ground" and ctx.is_board(n) for n in net)


def _net_voltage(ctx: _Ctx, net: set[Node]) -> float | None:
    """The highest voltage a net is driven to: a supply in it, an output of a part (its own supply), or a
    board signal pin (the board's logic level)."""
    best = None
    for _, v in ctx.sources(net):
        best = max(best or 0, max(v))
    for n in net:
        if ctx.is_board(n) and ctx.board_role(n) == "signal":
            best = max(best or 0, ctx.pinout_of(n).logic_v)
        p = ctx.comp_pin(n)
        if p and p.type in ("digital_out", "analog_out", "digital_io") and not p.needs_pullup:
            for q in ctx.parts[n[0]].pins:
                if q.type == "power_in" and (n[0], q.name) in ctx.connected:
                    for _, v in ctx.sources(ctx.net((n[0], q.name))):
                        best = max(best or 0, max(v))
    return best


def _led_resistor(ctx: _Ctx):
    """A bare LED needs a current-limiting resistor in its path (LED_NO_RESISTOR); with the resistor's value
    and the driving voltage known, its current must stay within the LED's rating (LED_OVERCURRENT)."""
    leds = [iid for iid, c in ctx.parts.items() if "bare_led" in c.provides]
    if not leds:
        return
    # Nets joined through LEDs (LEDs in series share one resistor).
    chain = _UF()
    for iid in leds:
        a, k = (iid, "A"), (iid, "K")
        if a in ctx.connected and k in ctx.connected:
            chain.union(ctx.elec.find(a), ctx.elec.find(k))
    for iid in leds:
        a, k = (iid, "A"), (iid, "K")
        if a not in ctx.connected or k not in ctx.connected:
            continue
        group = chain.find(ctx.elec.find(a))
        nets = [g for root, g in ctx.elec_groups.items() if chain.find(root) == group]
        limited = any(m[0] != iid and m[0] in ctx.parts and _is_resistor(ctx.parts[m[0]]) for g in nets for m in g)
        limited = limited or any(_is_resistor(ctx.parts[v]) for g in nets for v in ctx.net_vias(g))
        if not limited:
            ctx.issues.append(_issue("error", "LED_NO_RESISTOR",
                                     f"{ctx.parts[iid].name} ({iid}) has no current-limiting resistor in its path: "
                                     "add one in series (R = (V - Vf) / I, about 10 mA).", [a, k]))
            continue
        # Current: one resistor straight on a pin of this LED, the other side of the path at ground.
        for mine, other in ((a, k), (k, a)):
            res = [m for m in ctx.net(mine) if m[0] != iid and m[0] in ctx.parts and _is_resistor(ctx.parts[m[0]])
                   and len(ctx.parts[m[0]].pins) == 2]
            if len(res) != 1:
                continue
            r_node = res[0]
            ohms = _resistance(ctx, r_node[0])
            far = next((ctx.net((r_node[0], p.name)) for p in ctx.parts[r_node[0]].pins if p.name != r_node[1]), set())
            if ohms is None or not far or not ((r_node[0], next(p.name for p in ctx.parts[r_node[0]].pins
                                                                   if p.name != r_node[1])) in ctx.connected):
                continue
            far_v, other_v = _net_voltage(ctx, far), _net_voltage(ctx, ctx.net(other))
            if far_v and _is_ground_net(ctx, ctx.net(other)):
                volts = far_v
            elif other_v and _is_ground_net(ctx, far):
                volts = other_v
            else:
                continue
            ma = (volts - V_F_LED) / ohms * 1000 if ohms > 0 else float("inf")
            limit = ctx.parts[iid].peak_current_ma or 20
            if ma > limit:
                best = (volts - V_F_LED) / (limit / 2 / 1000)
                ctx.issues.append(_issue("error", "LED_OVERCURRENT",
                                         f"{iid} gets about {ma:.0f} mA through {r_node[0]} ({fmt(ohms, 'ohm')}) from "
                                         f"{volts:g} V, above its {limit:g} mA rating; use about {fmt(best, 'ohm')} "
                                         "or more.", [a, r_node], [iid, r_node[0]]))
            break


def _output_drive(ctx: _Ctx):
    """An output wired straight to a load (555 OUT to a buzzer) must be rated for the load's current."""
    for e in ctx.edges:
        for out, load in ((e.a, e.b), (e.b, e.a)):
            po, pl = ctx.comp_pin(out), ctx.comp_pin(load)
            if not (po and pl and po.type == "digital_out" and po.max_current_ma and pl.type in ("load_plus", "load_minus")):
                continue
            need = ctx.parts[load[0]].peak_current_ma
            if need > po.max_current_ma:
                ctx.issues.append(_issue("error", "OUTPUT_OVERLOAD",
                                         f"{_fmt(out)} can drive {po.max_current_ma:g} mA but {_fmt(load)} draws up to "
                                         f"{need:g} mA: switch it with a transistor, MOSFET or relay.", [out, load]))


def _open_collector(ctx: _Ctx):
    """Open-collector outputs (LM393) only pull down: something must pull the line up (resistor, the load
    itself from +, or a board input with its pull-up)."""
    if ctx.board_iid:
        return  # boards enable internal pull-ups in firmware
    for n in sorted(ctx.connected):
        p = ctx.comp_pin(n)
        if not p or p.type != "digital_out" or not p.needs_pullup:
            continue
        net = ctx.net(n)
        ok = any(m[0] != n[0] and (ctx.ptype(m) in ("passive", "load_minus", "load_plus")
                                   or "pullup" in ctx.parts[m[0]].provides) for m in net)
        ok = ok or any(_is_resistor(ctx.parts[v]) for v in ctx.net_vias(net))
        if not ok:
            ctx.issues.append(_issue("warning", "OPEN_COLLECTOR_NO_PULLUP",
                                     f"{_fmt(n)} is an open-collector output with nothing pulling it up: add a "
                                     "10k resistor to the supply, or connect the load from + into it.", [n]))


def _unused_cmos_inputs(ctx: _Ctx):
    """CMOS logic inputs must never float: unused gates and flip-flops are tied to GND or VCC."""
    for iid, comp in ctx.parts.items():
        if "cmos_inputs" not in comp.provides or not any((iid, p.name) in ctx.connected for p in comp.pins):
            continue
        floating = [p.name for p in comp.pins if p.type == "digital_in" and (iid, p.name) not in ctx.connected]
        if floating:
            ctx.issues.append(_issue("warning", "UNUSED_CMOS_INPUT",
                                     f"{comp.name} ({iid}) inputs {', '.join(floating)} are not connected: tie each "
                                     "unused input to GND (or VCC) so the chip does not oscillate or draw extra current.",
                                     [(iid, x) for x in floating]))


def _return_path(ctx: _Ctx):
    """Without a board: a part powered from a supply needs its ground back on that supply's ground."""
    g = _UF()
    for e in ctx.edges:
        g.union(e.a, e.b)
    for iid, comp in ctx.parts.items():
        gp = [(iid, p.name) for p in comp.pins if p.type == "ground"]
        for x in gp[1:]:
            g.union(gp[0], x)
    for iid, comp in ctx.parts.items():
        grounds = [(iid, p.name) for p in comp.pins if p.type == "ground"]
        if not grounds or not any(x in ctx.connected for x in grounds):
            continue
        for p in comp.pins:
            if p.type != "power_in" or (iid, p.name) not in ctx.connected:
                continue
            for src, _ in ctx.sources(ctx.net((iid, p.name))):
                sg = [(src[0], q.name) for q in ctx.parts[src[0]].pins if q.type == "ground"]
                if src[0] != iid and sg and not any(g.find(x) == g.find(y) for x in grounds for y in sg):
                    ctx.issues.append(_issue("error", "FLOATING_GROUND",
                                             f"{comp.name} ({iid}) is powered from {_fmt(src)} but its ground does not "
                                             f"return to {src[0]}'s ground: wire {_fmt(grounds[0])} to {_fmt(sg[0])}.",
                                             [grounds[0], sg[0]]))


def _flyback(ctx: _Ctx):
    """A motor, pump, solenoid or relay coil switched by a transistor needs a diode across it."""
    if ctx.board_iid:
        return  # board designs drive these through modules; the BOM rules and reviewers cover them
    for iid, comp in ctx.parts.items():
        loads = [p for p in comp.pins if p.type in ("load_plus", "load_minus")]
        if "driver" not in comp.needs or not INDUCTIVE.search(comp.id) or len(loads) != 2:
            continue
        ends = [(iid, p.name) for p in loads]
        if not all(x in ctx.connected for x in ends):
            continue
        nets = [ctx.net(x) for x in ends]
        switched = any("low_side_switch" in ctx.parts[m[0]].provides or "mosfet" in ctx.parts[m[0]].id
                       for net in nets for m in net if m[0] != iid)
        if not switched:
            continue
        protected = any(set(ctx.parts[m[0]].provides) & {"flyback_diode", "motor_driver"} for net in nets for m in net
                        if m[0] != iid)
        diode = any(any(m[0] == d[0] for m in nets[1]) for d in nets[0]
                    if d[0] != iid and "diode" in ctx.parts[d[0]].id)
        if not (protected or diode):
            ctx.issues.append(_issue("warning", "FLYBACK_MISSING",
                                     f"{comp.name} ({iid}) is switched by a transistor without a diode across it: "
                                     "add a 1N4007 (or Schottky) with its cathode to the + side.", ends))


def _caps_between(ctx: _Ctx, n1: set[Node], n2: set[Node], kind: str) -> list[float]:
    """Values of two-pin resistors (kind 'ohm') or capacitors ('F') with one end in each net."""
    out = []
    for iid, comp in ctx.parts.items():
        if len(comp.pins) != 2 or (kind == "ohm" and not _is_resistor(comp)) or \
                (kind == "F" and not (comp.value_unit == "F" or "capacitor" in comp.id)):
            continue
        x, y = ((iid, p.name) for p in comp.pins)
        if (x in n1 and y in n2) or (x in n2 and y in n1):
            bc = next((c for c in ctx.bom.components if c.instance_id == iid), None)
            v = parse_value((bc.value if bc and bc.value else comp.value) or "", kind)
            if v:
                out.append(v)
    return out


def _timing_555(ctx: _Ctx):
    """Work out a 555's frequency (astable) or pulse length (monostable) from the parts around it."""
    for iid, comp in ctx.parts.items():
        if "timer_555" not in comp.provides:
            continue
        pin = {p: (iid, p) for p in ("VCC", "GND", "TRIG", "THRES", "DISCH")}
        if not all(n in ctx.connected for n in pin.values()):
            continue
        vcc, gnd, thr, dis, trg = (ctx.net(pin[k]) for k in ("VCC", "GND", "THRES", "DISCH", "TRIG"))
        c = _caps_between(ctx, thr, gnd, "F")
        if not c:
            continue
        if pin["TRIG"] in thr and pin["DISCH"] not in thr:
            r1, r2 = _caps_between(ctx, vcc, dis, "ohm"), _caps_between(ctx, dis, thr, "ohm")
            if not (r1 and r2):
                continue
            f = 1.44 / ((r1[0] + 2 * r2[0]) * c[0])
            duty = (r1[0] + r2[0]) / (r1[0] + 2 * r2[0]) * 100
            ctx.issues.append(_issue("info", "TIMING_555",
                                     f"{iid} astable: about {f:.3g} Hz (period {1 / f:.3g} s, high {duty:.0f}% of it) "
                                     f"from R1 {fmt(r1[0], 'ohm')}, R2 {fmt(r2[0], 'ohm')}, C {fmt(c[0], 'F')}; "
                                     "capacitor tolerance makes it approximate.", [pin["THRES"]]))
            if r1[0] < 1000:
                ctx.issues.append(_issue("warning", "TIMING_555_R1",
                                         f"{iid}: R1 ({fmt(r1[0], 'ohm')}) below 1k overloads DISCH; use 1k or more.",
                                         [pin["DISCH"]]))
        elif pin["DISCH"] in thr and pin["TRIG"] not in thr:
            r = _caps_between(ctx, vcc, thr, "ohm")
            if r:
                t = 1.1 * r[0] * c[0]
                ctx.issues.append(_issue("info", "TIMING_555",
                                         f"{iid} monostable: output stays on about {t:.3g} s after each trigger "
                                         f"(R {fmt(r[0], 'ohm')}, C {fmt(c[0], 'F')}).", [pin["THRES"]]))


RULES = [
    _self_connection, _shorted_part, _via_not_helper, _forbidden, _pin_conflict, _input_only, _capability, _adc2_wifi, _strapping, _non_default_bus, _bus_split,
    _signal_types, _uart_crossed, _voltage, _unsafe_logic, _power_ground_required, _floating_ground,
    _rail_current, _companion_power, _pullups, _led_resistor, _output_drive, _open_collector, _unused_cmos_inputs, _flyback,
    _timing_555,
]


def validate_wiring(bom: Bom, wiring: Wiring, catalog: Catalog | None = None,
                    constraints: Constraints | None = None) -> ValidationResult:
    """All rules run with or without a board: the board rules find no board pins in a plain circuit,
    and the circuit rules (LEDs, 555, comparators, CMOS inputs, ground return) apply to both. A plan of
    separate devices is checked device by device (`app.devices`); a wire between devices is an error."""
    catalog = catalog or get_catalog()
    if devices.is_multi(bom):
        issues = devices.cross_device_wires(bom, wiring)
        names = devices.device_names(bom)
        for d in bom.devices:
            sub = devices.split_bom(bom, d.id)
            issues += devices.tag(_wiring_issues(sub, devices.split_wiring(bom, wiring, d.id), catalog, constraints),
                                  names[d.id])
        return ValidationResult.from_issues(issues)
    return ValidationResult.from_issues(_wiring_issues(bom, wiring, catalog, constraints))


def _wiring_issues(bom: Bom, wiring: Wiring, catalog: Catalog, constraints: Constraints | None) -> list[ValidationIssue]:
    ctx = _Ctx(bom, wiring, catalog, constraints)
    if ctx.board_iid or wiring.connections or wiring.power_connections:
        for rule in RULES:
            rule(ctx)
    return ctx.issues


def board_caps_reached(bom: Bom, wiring: Wiring, instance_id: str, pin: str,
                       catalog: Catalog | None = None) -> set[str]:
    """Capabilities of the board pins a part pin reaches, also through dividers, level shifters and
    series resistors (used by the eval `wiring_must_have` check)."""
    ctx = _Ctx(bom, wiring, catalog or get_catalog(), None)
    return {cap for n in ctx.lnet((instance_id, pin)) if ctx.is_board(n) for cap in ctx.board_caps(n)}
