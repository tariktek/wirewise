"""Exports (spec §9): Markdown report and JSON. Wokwi diagram.json comes in Phase 8."""

from __future__ import annotations

import json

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
