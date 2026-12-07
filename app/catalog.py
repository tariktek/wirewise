"""Catalog and pinout loading, lookup and prompt summaries."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.models import BoardPinout, Component

CATALOG_DIR = Path(__file__).resolve().parent.parent / "catalog"

# Fields left out of the Step 1 prompt summary (pin details go to Step 2 only).
_SUMMARY_DROP = {"pins", "price_tier"}


class Catalog:
    def __init__(self, components: list[Component], pinouts: list[BoardPinout]):
        self.components: dict[str, Component] = {c.id: c for c in components}
        self.pinouts: dict[str, BoardPinout] = {p.board_id: p for p in pinouts}

    # --- lookup -----------------------------------------------------------------------------
    def get(self, component_id: str) -> Component | None:
        return self.components.get(component_id)

    def __contains__(self, component_id: str) -> bool:
        return component_id in self.components

    def pinout(self, board_id: str) -> BoardPinout | None:
        return self.pinouts.get(board_id)

    def by_category(self, category: str) -> list[Component]:
        return [c for c in self.components.values() if c.category == category]

    def boards(self) -> list[Component]:
        return self.by_category("board")

    # --- board facts derived from the pinout -------------------------------------------------
    def board_facts(self, board_id: str) -> dict:
        po = self.pinouts[board_id]
        adc_pins = [p.name for p in po.pins if {"adc", "adc1", "adc2"} & set(p.caps)]
        adc_wifi_safe = [p.name for p in po.pins if {"adc", "adc1"} & set(p.caps)]
        return {
            "logic_v": po.logic_v,
            "five_v_tolerant": po.five_v_tolerant,
            "adc_channels": len(adc_pins),
            "adc_channels_with_wifi": len(adc_wifi_safe),
            "uart_count": po.uart_count,
            "i2s": bool(po.pins_with("i2s_capable")),
            "csi": bool(po.pins_with("csi")),
            "rails": {r.pin: r.voltage for r in po.power_rails if r.pin != "GND" and r.voltage is not None},
        }

    # --- prompt material -----------------------------------------------------------------------
    def prompt_summary(self) -> str:
        """Compact JSON of the whole catalog without pin details, for the Step 1 system prompt."""
        items = []
        for c in self.components.values():
            d = c.model_dump(exclude=_SUMMARY_DROP, exclude_defaults=True)
            if c.category == "board" and c.id in self.pinouts:
                d["board"] = self.board_facts(c.id)
            items.append(d)
        return json.dumps(items, ensure_ascii=False, separators=(",", ":"))

    def wiring_context(self, board_id: str, component_ids: list[str]) -> str:
        """Full pinouts of the chosen board and parts only, for the Step 2 prompt."""
        data = {
            "board": self.pinouts[board_id].model_dump(exclude_defaults=True),
            "components": [
                self.components[cid].model_dump(exclude_defaults=True)
                for cid in dict.fromkeys(component_ids)
                if cid in self.components and cid != board_id
            ],
        }
        return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def load_catalog(root: Path = CATALOG_DIR) -> Catalog:
    raw = json.loads((root / "components.json").read_text(encoding="utf-8"))
    components = [Component.model_validate(c) for c in raw]
    pinouts = [
        BoardPinout.model_validate_json(f.read_text(encoding="utf-8"))
        for f in sorted((root / "pinouts").glob("*.json"))
    ]
    return Catalog(components, pinouts)


@lru_cache(maxsize=1)
def get_catalog() -> Catalog:
    return load_catalog()
