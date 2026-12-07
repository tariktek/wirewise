"""Exports (spec §9): Markdown report, JSON and a Wokwi diagram.json."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from app.models import RecommendResponse

DISCLAIMER = (
    "Generated wiring is a planning aid, not a verified schematic. Always check part datasheets and pinouts "
    "before powering a circuit. Never work on mains voltage without proper knowledge and protection. "
    "Handle Li-ion cells with a protected charger."
)


def _cell(text) -> str:
    return str(text or "").replace("|", "\\|").replace("\n", " ")


def to_markdown(resp: RecommendResponse) -> str:
    bom, wiring = resp.bom, resp.wiring
    out = ["# Wirewise plan", "", bom.project_summary, ""]
    if bom.assumptions:
        out += ["## Assumptions", "", *[f"- {a}" for a in bom.assumptions], ""]
    if bom.clarifying_questions:
        out += ["## Open questions", "", *[f"- {q}" for q in bom.clarifying_questions], ""]

    out += ["## Bill of materials", "", "| Part | Qty | Role | Interface | Why |", "|---|---|---|---|---|"]
    for c in bom.components:
        out.append(f"| {_cell(c.name or c.id)} (`{c.instance_id}`) | {c.quantity} | {_cell(c.role)} | "
                   f"{_cell(c.interface)} | {_cell(c.why)} |")
    if bom.alternatives:
        out += ["", "**Alternatives**", "", *[f"- `{a.replace_id}` -> `{a.with_id}`: {a.tradeoff}"
                                               for a in bom.alternatives]]
    if bom.missing_from_catalog:
        out += ["", "**Not in the catalog:** " + ", ".join(bom.missing_from_catalog)]

    out += ["", "## Connections", "", "| # | From | To | Signal | Wire | Via | Note |", "|---|---|---|---|---|---|---|"]
    rows = [(c.from_, c.to, c.signal, c.wire_color, ", ".join(v.instance_id for v in c.via), c.note)
            for c in wiring.connections]
    rows += [(p.from_, p.to, "power", "red", "", p.note) for p in wiring.power_connections]
    for i, (a, b, sig, color, via, note) in enumerate(rows, 1):
        out.append(f"| {i} | `{a}` | `{b}` | {sig} | {color or ''} | {via} | {_cell(note)} |")

    if wiring.firmware_pin_map:
        out += ["", "## Firmware pin map", "", "```cpp"]
        out += [f"#define {k} {v}" for k, v in wiring.firmware_pin_map.items()]
        out += ["```"]

    out += ["", "## Power", "", bom.power_plan or "-"]
    if wiring.wiring_notes:
        out += ["", "## Wiring notes", "", *[f"- {n}" for n in wiring.wiring_notes]]
    issues = [i for r in resp.validation.values() for i in r.errors + r.warnings]
    if wiring.safety_warnings or issues:
        out += ["", "## Warnings", ""]
        out += [f"- {w}" for w in wiring.safety_warnings]
        out += [f"- **{i.level.upper()}** `{i.code}`: {i.message}" for i in issues]
    out += ["", "---", "", f"_{DISCLAIMER}_", ""]
    return "\n".join(out)


def to_json(resp: RecommendResponse) -> str:
    return json.dumps(resp.model_dump(mode="json", by_alias=True), ensure_ascii=False, indent=2)


# --- Wokwi diagram.json ---------------------------------------------------------------------------
# Pin names below come from Wokwi's own sources (wokwi-boards board.json files and wokwi-elements
# pinInfo), not from guesses. A catalog part or pin without a known Wokwi equivalent is left out and
# reported in WokwiExport.skipped.

_ESP32_PINS = {f"GPIO{n}": str(n) for n in (0, 2, 4, 5, 12, 13, 14, 15, 16, 17, 18, 19, 21, 22, 23,
                                             25, 26, 27, 32, 33, 34, 35)}
_ESP32_PINS |= {"GPIO1": "TX", "GPIO3": "RX", "GPIO36": "VP", "GPIO39": "VN", "3V3": "3V3", "5V": "5V",
                "EN": "EN"}  # GPIO6-11 (flash) are left out on purpose

_S3_PINS = {f"GPIO{n}": str(n) for n in [*range(0, 22), *range(35, 43), 45, 46, 47, 48]}
_S3_PINS |= {"GPIO43": "TX", "GPIO44": "RX", "3V3": "3V3.1", "5V": "5V", "RST": "RST"}

_PICO_PINS = {f"GP{n}": f"GP{n}" for n in [*range(0, 23), 26, 27, 28]}
_PICO_PINS |= {k: k for k in ("3V3", "3V3_EN", "ADC_VREF", "RUN", "VSYS", "VBUS")}

_NANO_PINS = {f"D{n}": str(n) for n in range(14)} | {f"A{n}": f"A{n}" for n in range(8)}
_NANO_PINS |= {"5V": "5V", "3V3": "3.3V", "VIN": "VIN", "AREF": "AREF", "RST": "RESET"}

_UNO_PINS = {f"D{n}": str(n) for n in range(14)} | {f"A{n}": f"A{n}" for n in range(6)}
_UNO_PINS |= {"5V": "5V", "VIN": "VIN"}

# catalog board id -> (Wokwi type, pin map, ground pins, substitution note)
WOKWI_BOARDS: dict[str, tuple[str, dict[str, str], list[str], str]] = {
    "esp32_devkitc": ("board-esp32-devkit-c-v4", _ESP32_PINS, ["GND.1", "GND.2", "GND.3"], ""),
    "esp32_s3_devkitc": ("board-esp32-s3-devkitc-1", _S3_PINS, ["GND.1", "GND.2", "GND.3", "GND.4"], ""),
    "pico_w": ("board-pi-pico-w", _PICO_PINS, [f"GND.{i}" for i in range(1, 9)], ""),
    "arduino_nano": ("wokwi-arduino-nano", _NANO_PINS, ["GND.1", "GND.2"], ""),
    "arduino_uno_r4_wifi": ("wokwi-arduino-uno", _UNO_PINS, ["GND.1", "GND.2", "GND.3"],
                            "Wokwi has no UNO R4 WiFi; it is drawn as an Arduino Uno (same header)."),
}

# catalog part id -> (Wokwi type, catalog pin -> Wokwi pin, attrs)
WOKWI_PARTS: dict[str, tuple[str, dict[str, str], dict[str, str]]] = {
    "led_5mm": ("wokwi-led", {"A": "A", "K": "C"}, {"color": "red"}),
    "push_button": ("wokwi-pushbutton", {"1": "1.l", "2": "2.l"}, {}),
    "resistor_330r": ("wokwi-resistor", {"1": "1", "2": "2"}, {"value": "330"}),
    "resistor_4k7_pullup": ("wokwi-resistor", {"1": "1", "2": "2"}, {"value": "4700"}),
    "resistor_10k_pullup": ("wokwi-resistor", {"1": "1", "2": "2"}, {"value": "10000"}),
    "potentiometer_10k": ("wokwi-potentiometer", {"VCC": "VCC", "W": "SIG", "GND": "GND"}, {}),
    "dht22": ("wokwi-dht22", {"VCC": "VCC", "DATA": "SDA", "GND": "GND"}, {}),
    "ds18b20_waterproof": ("wokwi-ds18b20", {"VDD": "VCC", "DATA": "DQ", "GND": "GND"}, {}),
    "hc_sr04": ("wokwi-hc-sr04", {p: p for p in ("VCC", "TRIG", "ECHO", "GND")}, {}),
    "hc_sr501": ("wokwi-pir-motion-sensor", {p: p for p in ("VCC", "OUT", "GND")}, {}),
    "sg90_servo": ("wokwi-servo", {"PWM": "PWM", "VCC": "V+", "GND": "GND"}, {}),
    "ssd1306_oled": ("board-ssd1306", {p: p for p in ("VCC", "GND", "SCL", "SDA")}, {"i2cAddress": "0x3c"}),
    "relay_1ch": ("wokwi-relay-module", {p: p for p in ("VCC", "GND", "IN", "COM", "NO", "NC")}, {}),
    "mpu6050": ("wokwi-mpu6050", {p: p for p in ("VCC", "GND", "SCL", "SDA", "AD0", "INT")}, {}),
    "joystick_ky023": ("wokwi-analog-joystick", {"+5V": "VCC", "VRx": "HORZ", "VRy": "VERT", "SW": "SEL", "GND": "GND"},
                       {}),
    "ws2812b_strip": ("wokwi-led-strip", {"5V": "VDD", "DIN": "DIN", "GND": "VSS"}, {"pixels": "8"}),
}

_COLORS = {"red", "black", "blue", "yellow", "green", "orange", "purple", "white"}


@dataclass
class WokwiExport:
    diagram: dict
    skipped_parts: list[str] = field(default_factory=list)      # instance ids with no Wokwi part
    skipped_connections: int = 0                                # wires touching a skipped part or pin
    notes: list[str] = field(default_factory=list)


def _is_ground(pin: str) -> bool:
    p = pin.upper()
    return p.startswith("GND") or p == "VSS" or p.endswith("-")


def to_wokwi(resp: RecommendResponse) -> WokwiExport:
    bom, wiring = resp.bom, resp.wiring
    parts, pinmaps, skipped, notes = [], {}, [], []
    grounds: list[str] = []
    gi = 0

    board = next((c for c in bom.components if c.instance_id == "board"), None)
    if board is not None:
        spec = WOKWI_BOARDS.get(board.id)
        if spec:
            wtype, pins, grounds, note = spec
            parts.append({"type": wtype, "id": "board", "top": 0, "left": 0, "attrs": {}})
            pinmaps["board"] = pins
            if note:
                notes.append(note)
        else:
            skipped.append("board")
            notes.append(f"Wokwi has no '{board.id}' board; only the parts are exported.")

    k = 0
    for c in bom.components:
        if c.instance_id == "board":
            continue
        spec = WOKWI_PARTS.get(c.id)
        if not spec:
            skipped.append(c.instance_id)
            continue
        wtype, pins, attrs = spec
        parts.append({"type": wtype, "id": c.instance_id, "top": -150 + (k // 4) * 170,
                      "left": 320 + (k % 4) * 170, "attrs": dict(attrs)})
        pinmaps[c.instance_id] = pins
        k += 1

    def ref(instance_id: str, pin: str) -> str | None:
        nonlocal gi
        pins = pinmaps.get(instance_id)
        if pins is None:
            return None
        if instance_id == "board" and pin == "GND" and grounds:
            gi += 1
            return f"board:{grounds[(gi - 1) % len(grounds)]}"
        return f"{instance_id}:{pins[pin]}" if pin in pins else None

    # Two-pin parts named only as `via` (never wired themselves) are put in series on that wire.
    wired = {r.instance_id for c in [*wiring.connections, *wiring.power_connections] for r in (c.from_, c.to)}
    kinds = {c.instance_id: c.id for c in bom.components}

    def color_for(color: str | None, a: str, b: str, signal: str) -> str:
        if color in _COLORS:
            return color
        if signal == "ground" or _is_ground(a) or _is_ground(b):
            return "black"
        return "red" if signal == "power" else "green"

    conns, dropped = [], 0
    edges = [(c.from_, c.to, c.signal, c.wire_color, [v.instance_id for v in c.via]) for c in wiring.connections]
    edges += [(p.from_, p.to, "power", None, []) for p in wiring.power_connections]
    for frm, to, signal, color, vias in edges:
        color = color_for(color, frm.pin, to.pin, signal)
        series = [v for v in vias if v not in wired and v in pinmaps and set(pinmaps[v]) == {"1", "2"}
                  and kinds.get(v, "").startswith("resistor")]
        chain = [ref(frm.instance_id, frm.pin)]
        for v in series:
            chain += [f"{v}:1", f"{v}:2"]
        chain.append(ref(to.instance_id, to.pin))
        if None in chain:
            dropped += 1
            continue
        for a, b in zip(chain[::2], chain[1::2]):
            conns.append([a, b, color, []])

    diagram = {"version": 1, "author": "Wirewise", "editor": "wokwi", "parts": parts, "connections": conns,
               "dependencies": {}}
    return WokwiExport(diagram, skipped, dropped, notes)
