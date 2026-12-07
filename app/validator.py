"""Rule-based BOM validation (spec §6). Pure Python, no LLM."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from app.catalog import Catalog, get_catalog
from app.models import Bom, BomComponent, Component, Constraints, ValidationIssue, ValidationResult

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
    def __init__(self, bom: Bom, catalog: Catalog, constraints: Constraints | None):
        self.bom = bom
        self.catalog = catalog
        self.constraints = constraints or Constraints()
        self.parts = [_Part(bc, catalog.get(bc.id)) for bc in bom.components if bc.id in catalog]
        boards = [p for p in self.parts if p.comp.category == "board"]
        self.board = boards[0] if boards else None
        self.others = [p for p in self.parts if p is not self.board and p.comp.category != "board"]
        self.provided = {f for p in self.parts for f in p.comp.provides}

    @property
    def uses_wifi(self) -> bool:
        return "wifi" in self.bom.connectivity or self.constraints.wireless == "wifi"

    @property
    def has_external_supply(self) -> bool:
        return bool(EXTERNAL_SUPPLY & {f for p in self.others for f in p.comp.provides})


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
    if not boards:
        return [_issue("error", "NO_BOARD", "The BOM has no development board.")]
    if len(boards) > 1 or boards[0].bc.quantity > 1:
        return [_issue("warning", "MULTIPLE_BOARDS",
                       "More than one board; only the first is used for wiring.",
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
    facts = ctx.catalog.board_facts(ctx.board.bc.id)
    available = facts["adc_channels_with_wifi"] if ctx.uses_wifi else facts["adc_channels"]
    if needed <= available:
        return []
    why = " usable while WiFi is on" if ctx.uses_wifi and facts["adc_channels"] != available else ""
    return [_issue("error", "INSUFFICIENT_ADC",
                   f"{needed} analog input(s) needed but {ctx.board.comp.name} has {available} ADC channel(s){why}.",
                   [p.bc.instance_id for p in needers])]


def _missing_interface(ctx: _Ctx) -> list[ValidationIssue]:
    if not ctx.board:
        return []
    board_id = ctx.board.bc.id
    po = ctx.catalog.pinout(board_id)
    has = {
        "i2s": bool(po and po.pins_with("i2s_capable")),
        "csi": "csi" in ctx.board.comp.provides,
        "camera": "camera" in ctx.board.comp.provides,
    }
    issues = []
    for p in ctx.others:
        for need in p.comp.needs:
            if need in has and not has[need]:
                issues.append(_issue("error", "MISSING_INTERFACE",
                                     f"{p.comp.name} needs {need.upper()} but {ctx.board.comp.name} has none.",
                                     [p.bc.instance_id]))
    return issues


def _uart(ctx: _Ctx) -> list[ValidationIssue]:
    if not ctx.board or ctx.board.bc.id not in ctx.catalog.pinouts:
        return []
    needers = [p for p in ctx.others if "uart" in p.comp.needs or p.bc.interface == "uart"]
    # A part with several analog outputs (e.g. a 2-axis joystick) needs one channel per output.
    needed = sum(p.bc.quantity * max(1, sum(pin.type == "analog_out" and pin.required for pin in p.comp.pins))
                 for p in needers)
    available = ctx.catalog.pinout(ctx.board.bc.id).uart_count
    if needed <= available:
        return []
    return [_issue("warning", "UART_SHORTAGE",
                   f"{needed} UART device(s) but {ctx.board.comp.name} has {available} free hardware UART(s); "
                   "a software UART or another board may be needed.", [p.bc.instance_id for p in needers])]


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
    board = [ctx.board] if ctx.board else []
    return sum(p.comp.typ_current_ma * p.bc.quantity for p in board + ctx.others)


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
    when = f"~{hours:.0f} h" if hours < 48 else f"~{hours / 24:.1f} days"
    return [_issue("info", "BATTERY_RUNTIME",
                   f"Rough runtime {when} ({capacity:.0f} mAh at ~{total:.0f} mA average, no sleep modes). "
                   "Deep sleep can extend this a lot.", [p.bc.instance_id for p in batteries])]


RULES = [
    _unknown_component, _duplicate_instance_id, _boards, _logic_level, _i2c_addresses,
    _adc, _missing_interface, _uart, _high_current, _power_budget, _battery_runtime,
]


def validate_bom(bom: Bom, catalog: Catalog | None = None, constraints: Constraints | None = None) -> ValidationResult:
    ctx = _Ctx(bom, catalog or get_catalog(), constraints)
    issues: list[ValidationIssue] = []
    for rule in RULES:
        issues.extend(rule(ctx))
    return ValidationResult.from_issues(issues)
