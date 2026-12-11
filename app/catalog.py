"""Catalog and pinout loading, lookup and prompt summaries.

Two kinds of parts (Phase 16):
- curated: catalog/components.json, written and checked by hand against official pinouts;
- learned: catalog/learned/components.json, found on the web by the part finder for a plan that
  needed them. Each carries `source` (the pages it was read from) and starts unverified. They are
  checked by code before they are added (app/sourcing.py) and are reused by every later plan.
Boards are always curated.
"""

from __future__ import annotations

import json
import os
import re
import threading
from functools import lru_cache
from pathlib import Path

from app.models import BoardPinout, Component

CATALOG_DIR = Path(__file__).resolve().parent.parent / "catalog"

# Fields left out of the Step 1 prompt summary (pin details go to Step 2 only).
_SUMMARY_DROP = {"pins", "price_tier", "source"}


class Catalog:
    def __init__(self, components: list[Component], pinouts: list[BoardPinout],
                 learned: list[Component] | None = None, learned_path: Path | None = None):
        self.components: dict[str, Component] = {c.id: c for c in components}
        self.pinouts: dict[str, BoardPinout] = {p.board_id: p for p in pinouts}
        for c in learned or []:
            self.components.setdefault(c.id, c)  # a curated part always wins over a learned one
        # Where learned parts are saved; None keeps them in memory only (tests, copies).
        self.learned_path = learned_path
        self._lock = threading.Lock()

    # --- learned parts (Phase 16) ---------------------------------------------------------------
    def learned(self) -> list[Component]:
        return [c for c in self.components.values() if c.source is not None]

    def free_id(self, wanted: str) -> str:
        """A catalog id like `wanted` (snake_case) that no part uses yet."""
        base = re.sub(r"[^a-z0-9]+", "_", wanted.lower()).strip("_")[:48] or "part"
        cid, k = base, 2
        while cid in self.components:
            cid, k = f"{base}_{k}", k + 1
        return cid

    def learn(self, component: Component) -> Component:
        """Add a learned part (its id must be free) and save the learned list when this catalog has a file."""
        if component.source is None or component.category == "board":
            raise ValueError("Only non-board parts with a source can be learned.")
        with self._lock:
            if component.id in self.components:
                raise ValueError(f"Catalog id {component.id} is taken.")
            self.components[component.id] = component
            self._save_learned()
        return component

    def _learned_part(self, component_id: str) -> Component:
        comp = self.components.get(component_id)
        if comp is None:
            raise KeyError(component_id)
        if comp.source is None:
            raise ValueError(f"{component_id} is a curated part: edit catalog/components.json by hand.")
        return comp

    def set_verified(self, component_id: str, verified: bool = True) -> Component:
        """A person checked (or un-checked) a learned part against its datasheet."""
        with self._lock:
            comp = self._learned_part(component_id)
            comp.source = comp.source.model_copy(update={"verified": verified})
            self._save_learned()
        return comp

    def forget(self, component_id: str) -> Component:
        """Remove a wrong learned part. Plans that still list it fail the BOM checks (unknown part)."""
        with self._lock:
            comp = self._learned_part(component_id)
            del self.components[component_id]
            self._save_learned()
        return comp

    def _save_learned(self) -> None:
        """Write the learned list (call with the lock held). No file: memory only."""
        if self.learned_path is None:
            return
        self.learned_path.parent.mkdir(parents=True, exist_ok=True)
        data = [c.model_dump(mode="json", exclude_defaults=True) for c in self.learned()]
        tmp = self.learned_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, self.learned_path)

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

    def hub_pinout(self, component_id: str) -> BoardPinout | None:
        """A drawing-only pinout for a part that sits in the middle of a diagram without a board (the main IC
        of a plain circuit, or its supply). DIP parts keep the package order: pins 1..n/2 down the left,
        n/2+1..n up the right, each labelled with its real pin number. Never used by the validators."""
        comp = self.components.get(component_id)
        if comp is None or not comp.pins or comp.category == "board":
            return None
        pins = sorted(comp.pins, key=lambda p: p.number or 0) if all(p.number for p in comp.pins) else comp.pins
        n = len(pins)
        left, right = pins[: (n + 1) // 2], pins[(n + 1) // 2:]
        if all(p.number for p in comp.pins):
            right = list(reversed(right))
        caps = {"power_in": ["power"], "power_out": ["power"], "ground": ["ground"]}
        out = []
        for side, group in (("left", left), ("right", right)):
            for k, p in enumerate(group, 1):
                out.append({"name": p.name, "side": side, "index": k, "number": p.number,
                            "caps": caps.get(p.type, ["gpio"]), "note": p.note})
        rails = [{"pin": p.name, "voltage": (max(p.voltage) if p.voltage else None)}
                 for p in comp.pins if p.type in ("power_in", "power_out")]
        rails += [{"pin": p.name, "voltage": 0.0} for p in comp.pins if p.type == "ground"]
        return BoardPinout.model_validate({
            "board_id": comp.id, "logic_v": 0, "five_v_tolerant": False, "pin_matrix": False, "uart_count": 0,
            "layout": {"type": "dual_row", "rows": ["left", "right"],
                       "pins_per_row": {"left": len(left), "right": max(len(right), 1)}},
            "power_rails": rails, "pins": out, "notes": [],
        })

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

    def wiring_context(self, board_id: str | None, component_ids: list[str]) -> str:
        """Full pinouts of the chosen board and parts only, for the Step 2 prompt. A plan without a board
        (architecture mcu_less) gets the parts only."""
        data = {
            "board": self.pinouts[board_id].model_dump(exclude_defaults=True) if board_id else None,
            "components": [
                self.components[cid].model_dump(exclude_defaults=True, exclude={"source"})
                for cid in dict.fromkeys(component_ids)
                if cid in self.components and cid != board_id
            ],
        }
        return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def load_catalog(root: Path = CATALOG_DIR, learn: bool = True, learned_dir: Path | None = None) -> Catalog:
    """`learn`: load the learned parts and save newly learned ones. They live in `learned_dir`
    (default catalog/learned/). A new, empty `learned_dir` starts from the parts in catalog/learned/,
    so a server can keep them on a persistent volume and still begin with the ones in the repository."""
    raw = json.loads((root / "components.json").read_text(encoding="utf-8"))
    components = [Component.model_validate(c) for c in raw]
    pinouts = [
        BoardPinout.model_validate_json(f.read_text(encoding="utf-8"))
        for f in sorted((root / "pinouts").glob("*.json"))
    ]
    if not learn:
        return Catalog(components, pinouts)
    path = (learned_dir or root / "learned") / "components.json"
    seed = path if path.exists() else root / "learned" / "components.json"
    learned = ([Component.model_validate(c) for c in json.loads(seed.read_text(encoding="utf-8"))]
               if seed.exists() else [])
    return Catalog(components, pinouts, learned, learned_path=path)


@lru_cache(maxsize=1)
def get_catalog() -> Catalog:
    """The process-wide catalog. WIREWISE_LEARNED=0 leaves learned parts out (tests: curated only, no writes);
    WIREWISE_LEARNED_DIR moves the learned parts to another folder (a server's persistent volume)."""
    folder = os.getenv("WIREWISE_LEARNED_DIR", "").strip()
    return load_catalog(learn=os.getenv("WIREWISE_LEARNED", "1") != "0", learned_dir=Path(folder) if folder else None)
