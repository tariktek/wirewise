"""Projects made of separate devices (a remote and its car, an RF transmitter and its receiver, a sensor node
and its gateway): each device has its own board and power, and no wire runs between devices.

A plan with two or more `Bom.devices` is checked device by device with the single-board rules, which stay
unchanged: `split_bom` / `split_wiring` cut out one device, `tag` names the device in each finding. The rules
that only make sense across devices (a part with no device, a wire between devices, a radio with no partner)
live here too.
"""

from __future__ import annotations

import re

from app.catalog import Catalog
from app.models import Bom, Component, Connection, PowerConnection, ValidationIssue, Wiring


def is_multi(bom: Bom) -> bool:
    return len(bom.devices) >= 2


def device_names(bom: Bom) -> dict[str, str]:
    return {d.id: d.name or d.id for d in bom.devices}


def device_of(bom: Bom) -> dict[str, str]:
    """instance_id -> device id ("" when the part names no known device)."""
    ids = {d.id for d in bom.devices}
    return {c.instance_id: c.device if c.device in ids else "" for c in bom.components}


def split_bom(bom: Bom, device: str) -> Bom:
    """The parts of one device as a one-device BOM (the single-board rules run on it unchanged)."""
    return bom.model_copy(update={"components": [c for c in bom.components if c.device == device], "devices": []})


def _edge_device(owner: dict[str, str], ends: list[str]) -> str | None:
    """The device a wire belongs to: the device of its known ends. None when its ends are in two devices.
    An end that is not in the BOM follows the other end, so that device's check reports UNKNOWN_INSTANCE."""
    known = {owner[i] for i in ends if i in owner}
    if len(known) > 1:
        return None
    return next(iter(known), "")


def cross_device_wires(bom: Bom, wiring: Wiring) -> list[ValidationIssue]:
    owner, names = device_of(bom), device_names(bom)
    issues = []
    for c in [*wiring.connections, *wiring.power_connections]:
        ends = [c.from_.instance_id, c.to.instance_id] + [v.instance_id for v in getattr(c, "via", [])]
        if _edge_device(owner, ends) is None:
            devs = sorted({names.get(owner[i], owner[i]) for i in ends if i in owner and owner[i]})
            issues.append(ValidationIssue(
                level="error", code="CROSS_DEVICE_WIRE",
                message=f"{c.from_} -> {c.to} runs between separate devices ({', '.join(devs)}). Devices are "
                        "not wired to each other: each one has its own board and power, and they talk by radio.",
                instance_ids=[c.from_.instance_id, c.to.instance_id]))
    return issues


def split_wiring(bom: Bom, wiring: Wiring, device: str) -> Wiring:
    """The wires of one device (wires between devices are left out: `cross_device_wires` reports them)."""
    owner = device_of(bom)

    def mine(c: Connection | PowerConnection) -> bool:
        ends = [c.from_.instance_id, c.to.instance_id] + [v.instance_id for v in getattr(c, "via", [])]
        return _edge_device(owner, ends) == device

    return wiring.model_copy(update={
        "connections": [c for c in wiring.connections if mine(c)],
        "power_connections": [c for c in wiring.power_connections if mine(c)],
    })


def merge_wirings(parts: list[tuple[str, Wiring]]) -> Wiring:
    """One wiring from each device's wiring; notes and warnings name their device."""
    out = Wiring()
    for name, w in parts:
        out.connections += w.connections
        out.power_connections += w.power_connections
        out.buses += [b.model_copy(update={"name": f"{name} {b.name or b.type}"}) for b in w.buses]
        out.firmware_pin_map |= {f"[{name}] {k}": v for k, v in w.firmware_pin_map.items()}
        out.wiring_notes += [f"[{name}] {n}" for n in w.wiring_notes]
        out.safety_warnings += [f"[{name}] {n}" for n in w.safety_warnings]
    return out


def tag(issues: list[ValidationIssue], name: str) -> list[ValidationIssue]:
    """Name the device at the start of each finding's message."""
    return [i.model_copy(update={"message": f"[{name}] {i.message}"}) for i in issues]


def unassigned_parts(bom: Bom) -> list[ValidationIssue]:
    ids = sorted(d.id for d in bom.devices)
    return [ValidationIssue(
        level="error", code="DEVICE_UNKNOWN",
        message=f"{c.instance_id} has device '{c.device}', which is not one of the plan's devices {ids}. "
                "Give every part the id of the device it is built into.",
        instance_ids=[c.instance_id]) for c in bom.components if c.device not in ids]


# Radio kinds a device can talk over. A pair of devices needs the same kind at both ends.
_RADIO_WORDS = [
    ("lora", r"lora|sx127\d|sx126\d|rfm9\d|ra-?0[12]|e22|e32|rylr"),
    ("nrf24", r"nrf24"),
    ("bt_classic", r"hc-?0[56]|bluetooth_classic|bluetooth classic"),
    ("rf433", r"433|fs1000a|hc-?12|cc1101|rfm69"),
    ("cellular", r"\blte\b|gsm|sim7\d{3}|sim800|nb-?iot|cellular"),
]
_PROVIDES_KIND = {"wifi": "wifi", "ble": "ble", "lora": "lora", "bluetooth_classic": "bt_classic",
                  "radio_2_4ghz": "nrf24", "lte": "cellular", "cellular": "cellular"}


def radio_kinds(comp: Component) -> set[str]:
    kinds = {_PROVIDES_KIND[p] for p in comp.provides if p in _PROVIDES_KIND}
    if comp.category in ("communication", "board"):
        text = f"{comp.id} {comp.name}".lower()
        kinds |= {k for k, pat in _RADIO_WORDS if re.search(pat, text)}
    return kinds


def unpaired_radios(bom: Bom, catalog: Catalog) -> list[ValidationIssue]:
    """Each device must share a radio kind with at least one other device (cellular reaches any device
    through the network, so it pairs with any other radio-capable device)."""
    names = device_names(bom)
    kinds: dict[str, set[str]] = {d.id: set() for d in bom.devices}
    for c in bom.components:
        comp = catalog.get(c.id)
        if comp is not None and c.device in kinds:
            kinds[c.device] |= radio_kinds(comp)
    issues = []
    for dev, mine in kinds.items():
        others = set().union(*(k for d, k in kinds.items() if d != dev))
        paired = bool(mine & others) or ("cellular" in mine and others) or ("cellular" in others and mine)
        if not paired:
            have = ", ".join(sorted(mine)) or "no radio"
            issues.append(ValidationIssue(
                level="warning", code="RADIO_UNPAIRED",
                message=f"{names.get(dev, dev)} has {have}, and no other device has the same kind of radio. "
                        "Put matching radios (e.g. nRF24L01 at both ends, LoRa at both ends, or two "
                        "ESP32 boards) in the devices that talk to each other.",
                instance_ids=[c.instance_id for c in bom.components if c.device == dev]))
    return issues
