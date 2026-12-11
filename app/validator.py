"""Rule-based BOM validation (spec §6). Pure Python, no LLM."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from app import devices
from app.catalog import Catalog, get_catalog
from app.models import (Bom, BomComponent, Component, Constraints, PartRequest, ValidationIssue,
                        ValidationResult)
from app.units import parse_value
from app.wiring_validator import is_companion

HIGH_CURRENT_MA = 300
USB_BUDGET_MA = 500
LOGIC_5V_THRESHOLD = 4.5  # an output at or above this is "5V logic"

EXTERNAL_SUPPLY = {"external_5v_supply", "battery", "regulator_adjustable"}
LEVEL_FIX = {"level_shift", "voltage_divider"}
OUTPUT_PIN_TYPES = {"digital_out", "digital_io", "analog_out", "uart_tx", "i2c_sda", "i2s_data_out", "onewire"}


@dataclass
class _Part:
    bc: BomComponent
    comp: Component


class _Ctx:
    def __init__(self, bom: Bom, catalog: Catalog, constraints: Constraints | None, architecture: str | None = None):
        self.bom = bom
        self.catalog = catalog
        self.constraints = constraints or Constraints()
        # "mcu", "mcu_less" (the approved spec's choice) or None: infer it ("none" in the form = no board).
        self.architecture = architecture or ("mcu_less" if self.constraints.board == "none" else "mcu")
        self.parts = [_Part(bc, catalog.get(bc.id)) for bc in bom.components if bc.id in catalog]
        boards = [p for p in self.parts if p.comp.category == "board"]
        # The main board (microcontroller / flight controller) and, in one device, a companion computer wired
        # to it (a Linux board: Raspberry Pi beside a Pixhawk or an Arduino).
        self.board = next((p for p in boards if not is_companion(p.comp)), boards[0] if boards else None)
        rest = [p for p in boards if p is not self.board]
        self.companion = rest[0] if len(rest) == 1 and is_companion(rest[0].comp) and self.board.bc.quantity == 1 \
            and rest[0].bc.quantity == 1 and not is_companion(self.board.comp) else None
        self.boards = [p for p in (self.board, self.companion) if p is not None]
        self.others = [p for p in self.parts if p.comp.category != "board"]
        self.provided = {f for p in self.parts for f in p.comp.provides}

    @property
    def uses_wifi(self) -> bool:
        return "wifi" in self.bom.connectivity or self.constraints.wireless == "wifi"

    @property
    def has_external_supply(self) -> bool:
        return bool(EXTERNAL_SUPPLY & {f for p in self.others for f in p.comp.provides})


# --- part requests (Phase 16): electronics only -------------------------------------------

_DASHES = str.maketrans({"–": "-", "—": "-", "−": "-", "‐": "-", " ": " ",
                         "‘": "'", "’": "'", "“": '"', "”": '"'})


def norm(text: str) -> str:
    """Lowercase, plain dashes and quotes, one space between words: how quotes are compared."""
    return " ".join(str(text).translate(_DASHES).lower().split())


# Words (English + Turkish) for the request screen. A request is mechanical when it names one of these
# and no electrical word: "gear motor" and "steering wheel button box" pass, "steering wheel rim" does not.
# Words of 4+ letters match as stems (Turkish suffixes, plurals); shorter ones only as whole words.
_MECHANICAL_WORDS = (
    "rim wheel steering housing enclosure case casing bracket mount gear shaft bearing bushing pulley belt "
    "coupler coupling spring screw bolt nut washer standoff frame chassis layer plate sheet acrylic plywood "
    "wood 3d-printed printed laser-cut quick-release hub knob handle grip pedal "
    "jant simit direksiyon kasa muhafaza kutu braket dişli mil rulman burç kasnak kayış kaplin yay vida "
    "cıvata somun çerçeve şasi katman plaka levha pleksi ahşap baskı göbek topuz sap")
_ELECTRICAL_WORDS = (
    "motor servo stepper solenoid pump fan heater buzzer speaker microphone camera sensor encoder hall "
    "switch button joystick keypad potentiometer load-cell relay driver h-bridge esc controller module "
    "breakout shield board display screen lcd oled led amplifier converter regulator charger battery "
    "transceiver radio usb rfid nfc gps adc dac mosfet transistor diode resistor capacitor ic chip "
    "sensör sürücü modül enkoder buton düğme potansiyometre röle ekran pil batarya şarj regülatör hoparlör "
    "mikrofon kamera pompa ısıtıcı hücre kart devre power-supply psu adapter güç-kaynağ adaptör")


def _word_re(words: str) -> re.Pattern:
    alts = [re.escape(w).replace(r"\-", "[- ]?") + ("" if len(w) >= 4 else r"\b") for w in words.split()]
    return re.compile(r"\b(" + "|".join(sorted(alts, key=len, reverse=True)) + ")")


_MECHANICAL, _ELECTRICAL = _word_re(_MECHANICAL_WORDS), _word_re(_ELECTRICAL_WORDS)
# Things that hold, cover or connect a part: an item naming one is an accessory even when it names the part
# too ("enclosure for the ESP32 board", "servo bracket", "USB-C cable", "LED diffuser", "battery holder").
_ACCESSORY = _word_re(
    "enclosure housing casing case bracket mount mounting holder cable cables jumper knob diffuser standoff "
    "lid cover strap antenna aerial kasa kutu kutusu muhafaza braket tutucu kablo kablosu topuz difüzör montaj "
    "kapak kılıf anten anteni")


def screen_request(req: PartRequest) -> str:
    """Why a part request is not looked up ("" = look it up). Wirewise plans electronics: a part the finder
    can learn has pins, so a request must name at least two wires and must not be a mechanical item."""
    wires = {w.strip().lower() for w in req.connects if w.strip()}
    if len(wires) < 2:
        return "not an electrical part: the request names no wires (connects), so it is not looked up"
    text = norm(f"{req.what} {req.request_id.replace('_', ' ')}")
    mech = _MECHANICAL.search(text)
    if mech and not _ELECTRICAL.search(text):
        return f"a mechanical part ({mech.group(0)}): Wirewise plans the electronics only, not looked up"
    acc = _ACCESSORY.search(text)
    if acc and not _ELECTRICAL.search(text):
        # Seen with Haiku: an LTE antenna learned with one "SMA" pin that no wire could reach.
        return f"an accessory ({acc.group(0)}): it plugs onto or holds a part, no wires to plan, not looked up"
    if not has_model_number(req.what):
        # A rating alone ("24V high-torque DC motor") finds shop listings and articles, not one datasheet.
        return ("too vague: it names no model number or standard size (e.g. RS-775, JGB37-520, NEMA 17, "
                "BTS7960); a rating like '24V' alone finds no datasheet")
    return ""


# A number with a unit is a rating, not a model: 24V, 3.3 V, 18A, 650mA, 10k, 5mm, 2.4GHz, 1000uF.
_QUANTITY = re.compile(r"^\d+(?:[.,]\d+)?(?:v|vdc|vac|a|ma|mah|w|kw|mm|cm|m|kg|g|rpm|nm|kgcm|k|kohm|ohm|"
                       r"uf|nf|pf|hz|khz|mhz|ghz|db|%|ppm)?$")
_UNIT = re.compile(r"^(?:v|vdc|vac|a|ma|mah|w|kw|mm|cm|m|kg|g|rpm|nm|k|ohm|ohms|uf|nf|pf|hz|khz|mhz|ghz|db|%)$")


def has_model_number(text: str) -> bool:
    """A token that names a model or a standard size: letters with digits that are not a quantity
    (RS-775, BTS7960, HX711, JGB37-520), or a bare number that no unit follows (NEMA 17, 775, 18650)."""
    tokens = [t for t in re.split(r"[\s,;/()]+", norm(text)) if t]
    for k, tok in enumerate(tokens):
        if not re.search(r"\d", tok):
            continue
        if not _QUANTITY.match(tok):
            return True
        bare = re.fullmatch(r"\d{2,}", tok)
        if bare and not (k + 1 < len(tokens) and _UNIT.match(tokens[k + 1])):
            return True
    return False


def _issue(level, code, message, instance_ids=()) -> ValidationIssue:
    return ValidationIssue(level=level, code=code, message=message, instance_ids=list(instance_ids))


# ---------------------------------------------------------------------------------------------
# Rules. Each takes the context and returns a list of issues.
# ---------------------------------------------------------------------------------------------

def _unknown_component(ctx: _Ctx) -> list[ValidationIssue]:
    return [
        _issue("error", "UNKNOWN_COMPONENT", f"'{bc.id}' is not in the catalog.", [bc.instance_id])
        for bc in ctx.bom.components if bc.id not in ctx.catalog
    ]


def _duplicate_instance_id(ctx: _Ctx) -> list[ValidationIssue]:
    counts = Counter(bc.instance_id for bc in ctx.bom.components)
    return [
        _issue("error", "DUPLICATE_INSTANCE_ID", f"instance_id '{iid}' is used {n} times.", [iid])
        for iid, n in counts.items() if n > 1
    ]


def _boards(ctx: _Ctx) -> list[ValidationIssue]:
    boards = [p for p in ctx.parts if p.comp.category == "board"]
    if ctx.architecture == "mcu_less":
        # Architecture lock: a repair round may not add a microcontroller to a design approved without one.
        return [_issue("error", "ARCHITECTURE_LOCK",
                       f"{p.comp.name} is a microcontroller board, but the approved design has no microcontroller "
                       "(architecture mcu_less). Remove it and build the function with the topology's parts "
                       "(timer, comparator, logic, transistor, switch).", [p.bc.instance_id]) for p in boards]
    if not boards:
        return [_issue("error", "NO_BOARD", "The BOM has no development board.")]
    if ctx.companion is not None:
        return []  # main board + companion computer, wired to each other
    if len(boards) > 1 or boards[0].bc.quantity > 1:
        return [_issue("warning", "MULTIPLE_BOARDS",
                       "More than one board. A second board is planned only as a companion computer (a Linux "
                       "board such as a Raspberry Pi) wired to one microcontroller or flight controller; units "
                       "that are not wired to each other (transmitter and receiver) are separate devices.",
                       [p.bc.instance_id for p in boards])]
    return []


def _logic_level(ctx: _Ctx) -> list[ValidationIssue]:
    if not ctx.board or ctx.board.comp.five_v_tolerant or (ctx.board.comp.logic_v or 0) >= LOGIC_5V_THRESHOLD:
        return []
    if LEVEL_FIX & ctx.provided:
        return []
    offenders = [
        p for p in ctx.others
        if any(pin.type in OUTPUT_PIN_TYPES and (pin.output_v or 0) >= LOGIC_5V_THRESHOLD for pin in p.comp.pins)
    ]
    return [
        _issue("warning", "LOGIC_LEVEL_MISMATCH",
               f"{p.comp.name} outputs 5V logic but {ctx.board.comp.name} is a 3.3V board; "
               "add a voltage divider or level shifter.", [p.bc.instance_id])
        for p in offenders
    ]


def _assign_addresses(pools: list[list[str]]) -> bool:
    """True if every device can get a distinct address from its own pool (bipartite matching)."""
    owner: dict[str, int] = {}

    def place(dev: int, seen: set[str]) -> bool:
        for addr in pools[dev]:
            if addr in seen:
                continue
            seen.add(addr)
            if addr not in owner or place(owner[addr], seen):
                owner[addr] = dev
                return True
        return False

    return all(place(i, set()) for i in range(len(pools)))


def _i2c_addresses(ctx: _Ctx) -> list[ValidationIssue]:
    if "i2c_mux" in ctx.provided:
        return []
    devices: list[_Part] = []
    pools: list[list[str]] = []
    for p in ctx.others:
        if "i2c" in p.comp.interfaces and p.comp.i2c_addresses and p.bc.interface in ("", "i2c"):
            for _ in range(p.bc.quantity):
                devices.append(p)
                pools.append([a.lower() for a in p.comp.i2c_addresses])
    if _assign_addresses(pools):
        return []
    # Report the devices whose pools are oversubscribed.
    by_pool: dict[frozenset, list[_Part]] = {}
    for p, pool in zip(devices, pools):
        by_pool.setdefault(frozenset(pool), []).append(p)
    crowded = [ps for pool, ps in by_pool.items() if len(ps) > len(pool)] or list(by_pool.values())
    ids = sorted({p.bc.instance_id for ps in crowded for p in ps})
    return [_issue("warning", "I2C_ADDRESS_CONFLICT",
                   "More I2C devices share an address range than there are addresses; "
                   "add a TCA9548A multiplexer or re-address the parts.", ids)]


def _adc(ctx: _Ctx) -> list[ValidationIssue]:
    if not ctx.board or ctx.board.bc.id not in ctx.catalog.pinouts:
        return []
    needers = [p for p in ctx.others if "adc" in p.comp.needs or p.bc.interface == "adc"]
    # A part with several analog outputs (e.g. a 2-axis joystick) needs one channel per output.
    needed = sum(p.bc.quantity * max(1, sum(pin.type == "analog_out" and pin.required for pin in p.comp.pins))
                 for p in needers)
    if not needed:
        return []
    facts = [ctx.catalog.board_facts(b.bc.id) for b in ctx.boards if b.bc.id in ctx.catalog.pinouts]
    available = sum(f["adc_channels_with_wifi"] if ctx.uses_wifi else f["adc_channels"] for f in facts)
    if needed <= available:
        return []
    why = " usable while WiFi is on" if ctx.uses_wifi and sum(f["adc_channels"] for f in facts) != available else ""
    names = " and ".join(b.comp.name for b in ctx.boards)
    return [_issue("error", "INSUFFICIENT_ADC",
                   f"{needed} analog input(s) needed but {names} {'have' if ctx.companion else 'has'} {available} "
                   f"ADC channel(s){why}.", [p.bc.instance_id for p in needers])]


def _missing_interface(ctx: _Ctx) -> list[ValidationIssue]:
    if not ctx.board:
        return []
    pinouts = [ctx.catalog.pinout(b.bc.id) for b in ctx.boards]
    has = {  # a camera on the companion computer is fine: it is wired there
        "i2s": any(po and po.pins_with("i2s_capable") for po in pinouts),
        "csi": any("csi" in b.comp.provides for b in ctx.boards),
        "camera": any("camera" in b.comp.provides for b in ctx.boards),
    }
    names = " or ".join(b.comp.name for b in ctx.boards)
    issues = []
    for p in ctx.others:
        for need in p.comp.needs:
            if need in has and not has[need]:
                issues.append(_issue("error", "MISSING_INTERFACE",
                                     f"{p.comp.name} needs {need.upper()} but {names} has none.",
                                     [p.bc.instance_id]))
    return issues


def _uart(ctx: _Ctx) -> list[ValidationIssue]:
    if not ctx.board or ctx.board.bc.id not in ctx.catalog.pinouts:
        return []
    needers = [p for p in ctx.others if "uart" in p.comp.needs or p.bc.interface == "uart"]
    # A part with several analog outputs (e.g. a 2-axis joystick) needs one channel per output.
    needed = sum(p.bc.quantity * max(1, sum(pin.type == "analog_out" and pin.required for pin in p.comp.pins))
                 for p in needers)
    pinouts = [ctx.catalog.pinout(b.bc.id) for b in ctx.boards if b.bc.id in ctx.catalog.pinouts]
    # The link between the main board and its companion takes one UART at each end.
    available = max(0, sum(po.uart_count for po in pinouts) - (2 if ctx.companion else 0))
    if needed <= available:
        return []
    names = " and ".join(b.comp.name for b in ctx.boards)
    return [_issue("warning", "UART_SHORTAGE",
                   f"{needed} UART device(s) but {names} {'have' if ctx.companion else 'has'} {available} free "
                   "hardware UART(s)" + (" besides their link" if ctx.companion else "")
                   + "; a software UART or another board may be needed.", [p.bc.instance_id for p in needers])]


def _high_current(ctx: _Ctx) -> list[ValidationIssue]:
    if ctx.has_external_supply:
        return []
    return [
        _issue("warning", "HIGH_CURRENT_LOAD",
               f"{p.comp.name} can draw ~{p.comp.peak_current_ma:.0f} mA; add an external supply "
               "instead of powering it from the board.", [p.bc.instance_id])
        for p in ctx.others if p.comp.peak_current_ma > HIGH_CURRENT_MA
    ]


def _total_typ_ma(ctx: _Ctx) -> float:
    return sum(p.comp.typ_current_ma * p.bc.quantity for p in ctx.boards + ctx.others)


def _power_budget(ctx: _Ctx) -> list[ValidationIssue]:
    if ctx.has_external_supply:
        return []
    total = _total_typ_ma(ctx)
    if total <= USB_BUDGET_MA:
        return []
    return [_issue("warning", "POWER_BUDGET",
                   f"Typical draw is ~{total:.0f} mA, above the ~{USB_BUDGET_MA} mA a USB port provides; "
                   "add an external supply.", [p.bc.instance_id for p in ctx.parts])]


def _battery_runtime(ctx: _Ctx) -> list[ValidationIssue]:
    batteries = [p for p in ctx.others if p.comp.capacity_mah]
    if not batteries:
        return []
    capacity = sum(p.comp.capacity_mah * p.bc.quantity for p in batteries)
    total = _total_typ_ma(ctx)
    if total <= 0:
        return []
    hours = capacity * 0.8 / total  # ~80% usable capacity
    when = f"~{hours * 60:.0f} min" if hours < 1 else f"~{hours:.0f} h" if hours < 48 else f"~{hours / 24:.1f} days"
    return [_issue("info", "BATTERY_RUNTIME",
                   f"Rough runtime {when} ({capacity:.0f} mAh at ~{total:.0f} mA average, no sleep modes)."
                   + (" Deep sleep can extend this a lot." if hours >= 1 else ""), [p.bc.instance_id for p in batteries])]


def _supply(ctx: _Ctx) -> list[ValidationIssue]:
    """Without a board nothing supplies power by itself: the BOM needs a battery, adapter or other source."""
    if ctx.architecture != "mcu_less" or not ctx.others:
        return []
    if any(pin.type == "power_out" for p in ctx.parts for pin in p.comp.pins):
        return []
    return [_issue("error", "NO_SUPPLY", "The circuit has no power source: add a battery or adapter from the "
                   "catalog (e.g. battery_9v, battery_pack_4xaa, adapter_5v_2a).")]


def _values(ctx: _Ctx) -> list[ValidationIssue]:
    """Parametric parts (generic resistor, capacitor, potentiometer) need a readable value per instance."""
    issues = []
    for p in ctx.parts:
        unit = p.comp.value_unit
        if not unit:
            continue
        example = "'47k', '680', '4k7'" if unit == "ohm" else "'100nF', '10uF', '4.7uF'"
        if not p.bc.value.strip():
            issues.append(_issue("error", "VALUE_MISSING",
                                 f"{p.bc.instance_id} ({p.comp.name}) needs its value in `value`, e.g. {example}.",
                                 [p.bc.instance_id]))
        elif parse_value(p.bc.value, unit) is None:
            issues.append(_issue("error", "VALUE_INVALID",
                                 f"{p.bc.instance_id} value '{p.bc.value}' is not a {'resistance' if unit == 'ohm' else 'capacitance'}"
                                 f"; write it like {example}.", [p.bc.instance_id]))
    return issues


def _part_requests(ctx: _Ctx) -> list[ValidationIssue]:
    """Rule 13 (Phase 16): a part request must be something the part finder can look up: an electrical
    part with wires and a model number, size or rating. The designer fixes it or moves it to the missing list."""
    issues = []
    for req in ctx.bom.part_requests:
        problem = screen_request(req)
        if problem:
            issues.append(_issue("error", "PART_REQUEST_INVALID",
                                 f"Part request '{req.what}' ({req.request_id}) is {problem}. Name a specific "
                                 "electrical part a maker can buy, with its model or rating (e.g. 'RS-775 12V "
                                 "brushed DC motor') and its wires in `connects`, or move it to "
                                 "missing_from_catalog if it is mechanical."))
    return issues


def unrequested_parts(bom: Bom) -> list[ValidationIssue]:
    """Electrical parts parked in missing_from_catalog instead of being requested (Phase 16). Only checked
    before the part finder runs (graph.BOM_STEP): afterwards the list also holds lookups that failed."""
    return [_issue("error", "PART_NOT_REQUESTED",
                   f"'{item}' in missing_from_catalog names an electrical part ({hit.group(0)}). Wirewise looks "
                   "parts up on the web: request it in part_requests with a model number and its wires (e.g. "
                   "'RS-775 12V brushed DC motor', connects M+/M-), or place it if the catalog has it. Keep only "
                   "the mechanical part here (e.g. 'gear/belt reduction').")
            for item in bom.missing_from_catalog
            if (hit := _ELECTRICAL.search(norm(item))) and not _ACCESSORY.search(norm(item))]


_SHARED_OK = {"battery", "bulk_capacitor", "breadboard"}  # units that are wired as one: a pack, caps in parallel


def _quantity_needs_instances(ctx: _Ctx) -> list[ValidationIssue]:
    """A BOM line is one wiring point. Two buttons, LEDs or motors on one line cannot each get their own
    pins, so the wiring wires one unit or shorts them together (seen: 3 buttons with one GPIO)."""
    return [
        _issue("error", "QUANTITY_NEEDS_INSTANCES",
               f"'{p.bc.instance_id}' is {p.bc.quantity} x {p.comp.name} on one line, but each unit needs its own "
               f"wires. List them as {p.bc.quantity} instances with quantity 1 "
               f"(e.g. '{p.bc.instance_id}_1', '{p.bc.instance_id}_2').", [p.bc.instance_id])
        for p in ctx.others
        if p.bc.quantity > 1 and p.comp.pins and p.comp.category != "power" and not _SHARED_OK & set(p.comp.provides)
    ]


RULES = [
    _unknown_component, _duplicate_instance_id, _boards, _logic_level, _i2c_addresses,
    _adc, _missing_interface, _uart, _high_current, _power_budget, _battery_runtime, _part_requests,
    _quantity_needs_instances, _supply, _values,
]


def validate_bom(bom: Bom, catalog: Catalog | None = None, constraints: Constraints | None = None,
                 architecture: str | None = None) -> ValidationResult:
    """`architecture`: "mcu" (a board is required), "mcu_less" (a board is refused: architecture lock) or
    None (from the form: board "none" means mcu_less, anything else mcu). A plan of separate devices is
    checked device by device (`app.devices`)."""
    catalog = catalog or get_catalog()
    if devices.is_multi(bom):
        issues = devices.unassigned_parts(bom) + devices.unpaired_radios(bom, catalog)
        names = devices.device_names(bom)
        for d in bom.devices:
            issues += devices.tag(_bom_issues(devices.split_bom(bom, d.id), catalog, constraints, architecture),
                                  names[d.id])
        return ValidationResult.from_issues(issues)
    return ValidationResult.from_issues(_bom_issues(bom, catalog, constraints, architecture))


def _bom_issues(bom: Bom, catalog: Catalog, constraints: Constraints | None,
                architecture: str | None) -> list[ValidationIssue]:
    ctx = _Ctx(bom, catalog, constraints, architecture)
    issues: list[ValidationIssue] = []
    for rule in RULES:
        issues.extend(rule(ctx))
    return issues
