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
import math
import os
import re
import threading
from collections import Counter
from functools import lru_cache
from pathlib import Path

from app.models import BoardPinout, Component
from app.topology import tokens

CATALOG_DIR = Path(__file__).resolve().parent.parent / "catalog"

# Fields left out of the Step 1 prompt summary (pin details go to Step 2 only).
_SUMMARY_DROP = {"pins", "price_tier", "source"}

# The parts designer sees every part, but only the boards, the curated supplies and helpers, and the parts
# that fit the request with all their facts; every other part is one line (id: name). A thousand parts in
# full would be ~150k prompt tokens.
FOCUS_PARTS = 60
_ALWAYS_FULL = {"board", "power", "passive_helper", "ic"}  # curated ones: needed by almost every plan

# Turkish request words -> the English words the catalog is written in (folded, before stemming).
_GLOSSARY = {
    "sicaklik": "temperature", "isi": "temperature heat", "termometre": "temperature", "nem": "humidity",
    "basinc": "pressure", "mesafe": "distance range", "uzaklik": "distance", "isik": "light", "aydinlik": "light",
    "ses": "sound audio", "mikrofon": "microphone", "hoparlor": "speaker", "muzik": "music audio mp3",
    "ekran": "display screen", "goruntu": "camera image", "kamera": "camera", "buton": "button",
    "dugme": "button switch", "anahtar": "switch", "role": "relay", "pompa": "pump", "su": "water",
    "toprak": "soil", "gaz": "gas", "duman": "smoke", "alev": "flame", "yangin": "fire flame smoke",
    "hareket": "motion pir", "konum": "gps location", "pil": "battery", "batarya": "battery",
    "sarj": "charger charging", "gunes": "solar", "kilit": "lock solenoid", "kapi": "door", "pencere": "window",
    "kalp": "heart pulse", "nabiz": "pulse heart", "oksijen": "oxygen spo2", "agirlik": "weight load cell",
    "tarti": "scale load cell", "akim": "current", "gerilim": "voltage", "voltaj": "voltage",
    "titresim": "vibration", "egim": "tilt", "ivme": "accelerometer", "jiroskop": "gyro", "pusula": "compass",
    "manyetik": "magnetic hall", "miknatis": "magnet hall reed", "yagmur": "rain", "ruzgar": "wind anemometer",
    "hiz": "speed", "devir": "rpm speed encoder", "kumanda": "remote controller", "kablosuz": "wireless",
    "saat": "clock rtc", "takvim": "calendar clock", "zaman": "clock timer", "parmak": "fingerprint",
    "tus": "keypad key", "tuş": "keypad", "toz": "dust particle", "hava": "air", "kalite": "quality",
    "karbondioksit": "co2", "isitici": "heater", "sogutma": "cooling fan peltier", "serit": "strip",
    "lamba": "lamp light", "siren": "siren", "alarm": "alarm buzzer", "zil": "buzzer bell",
    "perde": "curtain motor", "akvaryum": "aquarium water temperature", "sera": "greenhouse",
    "bitki": "plant soil", "sulama": "irrigation pump valve", "vana": "valve", "araba": "car motor",
    "tekerlek": "wheel motor", "kol": "arm servo", "dengeleyen": "balance gyro", "enkoder": "encoder",
    "surucu": "driver", "cizgi": "line", "engel": "obstacle", "kizilotesi": "infrared ir", "uzaktan": "remote",
    "dokunmatik": "touch", "dokunma": "touch", "lazer": "laser", "renk": "color rgb",
    "seviye": "level", "akis": "flow", "debi": "flow",
    "telsiz": "radio", "mesaj": "sms gsm", "haberlesme": "communication", "yazici": "printer thermal",
    "klavye": "keyboard", "fare": "mouse", "oyun": "game", "rakam": "digit display", "sayac": "counter",
    "ucak": "airplane aircraft", "pervane": "propeller brushless", "kart okuyucu": "card reader",
    "otopark": "distance ultrasonic", "yaklas": "distance proximity", "yakin": "proximity distance",
    # English words that name a need, not a part
    "parking": "distance ultrasonic", "closer": "distance", "near": "proximity distance", "beep": "buzzer",
    "beeps": "buzzer", "drone": "flight controller brushless esc lipo", "quadcopter": "flight controller brushless esc",
    "weigh": "load cell weight", "intruder": "motion pir", "plant": "soil", "unlock": "lock solenoid",
}
_GLOSSARY_TOKENS = {t: en for tr, en in _GLOSSARY.items() for t in tokens(tr)}


def _part_text(c: Component) -> str:
    words = [c.name, c.name, c.id.replace("_", " "), c.category, " ".join(c.measures * 2), " ".join(c.interfaces),
             " ".join(c.provides).replace("_", " "), c.notes[:300]]
    return " ".join(words)


class _PartIndex:
    """BM25 over the parts' names, ids, measures and notes (same tokens as the topology search)."""

    def __init__(self, parts: list[Component]):
        self.ids = [c.id for c in parts]
        self.docs = [Counter(tokens(_part_text(c))) for c in parts]
        n = len(self.docs)
        df = Counter(t for d in self.docs for t in d)
        self.idf = {t: math.log(1 + (n - k + 0.5) / (k + 0.5)) for t, k in df.items()}
        self.avg = sum(sum(d.values()) for d in self.docs) / max(n, 1)

    def rank(self, query: str) -> list[str]:
        q = set(tokens(query))
        q |= {t for w in q if w in _GLOSSARY_TOKENS for t in tokens(_GLOSSARY_TOKENS[w])}
        k1, b = 1.2, 0.75
        scored = []
        for i, doc in enumerate(self.docs):
            length = sum(doc.values())
            s = sum(self.idf[t] * doc[t] * (k1 + 1) / (doc[t] + k1 * (1 - b + b * length / self.avg))
                    for t in q if t in doc)
            if s > 0:
                scored.append((-s, i))
        return [self.ids[i] for _, i in sorted(scored)]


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
        self._index: _PartIndex | None = None   # built on first use, rebuilt when parts are added or deleted
        self._index_key: tuple[str, ...] = ()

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
    def _facts(self, c: Component) -> dict:
        d = c.model_dump(exclude=_SUMMARY_DROP, exclude_defaults=True)
        if c.category == "board" and c.id in self.pinouts:
            d["board"] = self.board_facts(c.id)
        return d

    def focus_ids(self, focus: str, limit: int = FOCUS_PARTS) -> list[str]:
        """The parts that get all their facts in the parts designer's prompt: boards, curated supplies and
        helpers, and the `limit` parts that fit the request best (BM25). Catalog order."""
        always = {c.id for c in self.components.values()
                  if c.category in _ALWAYS_FULL and (c.category == "board" or c.source is None)}
        key = tuple(self.components)
        if self._index is None or self._index_key != key:
            self._index = _PartIndex([c for c in self.components.values() if c.id not in always])
            self._index_key = key
        chosen = always | set(self._index.rank(focus)[:limit])
        return [i for i in self.components if i in chosen]

    def prompt_summary(self, focus: str | None = None) -> str:
        """The catalog without pin details, for the Step 1 system prompt. Without `focus`: every part in
        full (compact JSON). With `focus` (the request, spec and research): the focus parts in full, every
        other part as one `id: name` line, so the model still knows it exists."""
        if focus is None:
            return json.dumps([self._facts(c) for c in self.components.values()], ensure_ascii=False,
                              separators=(",", ":"))
        full = set(self.focus_ids(focus))
        rest = [c for c in self.components.values() if c.id not in full]
        out = json.dumps([self._facts(self.components[i]) for i in self.components if i in full],
                         ensure_ascii=False, separators=(",", ":"))
        if rest:
            out += ("\n\nMore catalog parts, facts left out (id: name). Use them like the parts above when they "
                    "fit better; the checks know all their facts:\n" + "\n".join(f"{c.id}: {c.name}" for c in rest))
        return out

    def wiring_context(self, board_id: str | list[str] | None, component_ids: list[str]) -> str:
        """Full pinouts of the chosen board(s) and parts only, for the Step 2 prompt. A plan without a board
        (architecture mcu_less) gets the parts only; a plan of several devices gets every board's pinout."""
        boards = list(dict.fromkeys([board_id] if isinstance(board_id, str) else board_id or []))
        pinouts = [self.pinouts[b].model_dump(exclude_defaults=True) for b in boards if b in self.pinouts]
        data: dict = {"boards": pinouts} if len(pinouts) > 1 else {"board": pinouts[0] if pinouts else None}
        data["components"] = [
            self.components[cid].model_dump(exclude_defaults=True, exclude={"source"})
            for cid in dict.fromkeys(component_ids)
            if cid in self.components and cid not in boards
        ]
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
