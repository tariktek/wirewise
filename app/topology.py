"""Topology knowledge base (catalog/topologies.json): circuit patterns that need no microcontroller.

The spec writer (the project's architect) decides between a microcontroller design and a plain circuit.
Before it runs, `search()` finds the topology records that fit the request, so the architect is reminded
of the simple solutions (a 555 blinker, a comparator night light) instead of reaching for a board by habit.

Retrieval is plain Python: BM25 over each record's English/Turkish examples, keywords and title, with
Turkish letters folded and words cut to a 5-letter stem (Turkish suffixes, English -ing/-s). Thirty to
fifty curated records do not need embeddings; the records stay data, the choice stays with the model,
and the validators check whatever it builds.

A record's optional `template` is a reference circuit (BOM + wires) that the validators pass (tested):
offline mode (MOCK_LLM) builds it, and the BOM/wiring prompts show it as the worked example.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path

from app.models import Bom, BomComponent, Connection, PinRef, TopologyHit, Wiring

PATH = Path(__file__).resolve().parent.parent / "catalog" / "topologies.json"
MAX_CANDIDATES = 4
MIN_SCORE = 1.5   # below this a record shares only a common word with the request


def fold(text: str) -> str:
    """Lowercase, Turkish letters folded to ASCII (ı -> i, ş -> s, ...)."""
    text = text.lower().replace("ı", "i").replace("İ", "i")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


_STOP = set("a an the and or of to for with in on at my me i it is be when that this then by from "
            "bir ve ile icin bu su o da de ki mi ben bana olan olsun gibi zaman nasil yap yapmak istiyorum".split())


def tokens(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", fold(text)):
        if w in _STOP or (len(w) < 2 and not w.isdigit()):
            continue
        out.append(w[:5] if len(w) > 5 else w)
    return out


def _record_text(r: dict) -> str:
    return " ".join([r["title"], r["function"].replace("_", " "), *r["query_examples"], *r["keywords"], *r["keywords"]])


class TopologyIndex:
    def __init__(self, records: list[dict]):
        self.records = [r for r in records if r.get("review_status") != "rejected"]
        self.by_id = {r["id"]: r for r in self.records}
        self.docs = [Counter(tokens(_record_text(r))) for r in self.records]
        n = len(self.docs)
        df = Counter(t for d in self.docs for t in d)
        self.idf = {t: math.log(1 + (n - k + 0.5) / (k + 0.5)) for t, k in df.items()}
        self.avg = sum(sum(d.values()) for d in self.docs) / max(n, 1)

    def score(self, query: str) -> list[tuple[float, dict]]:
        q = set(tokens(query))
        k1, b = 1.2, 0.75
        out = []
        for doc, r in zip(self.docs, self.records):
            length = sum(doc.values())
            s = sum(self.idf[t] * doc[t] * (k1 + 1) / (doc[t] + k1 * (1 - b + b * length / self.avg))
                    for t in q if t in doc)
            if s > 0:
                out.append((round(s, 2), r))
        return sorted(out, key=lambda x: -x[0])

    def search(self, query: str, limit: int = MAX_CANDIDATES) -> list[TopologyHit]:
        return [TopologyHit(id=r["id"], title=r["title"], score=s, review_status=r.get("review_status", "draft"))
                for s, r in self.score(query)[:limit] if s >= MIN_SCORE]

    def get(self, topology_id: str) -> dict | None:
        return self.by_id.get(topology_id)


@lru_cache(maxsize=1)
def get_index() -> TopologyIndex:
    return TopologyIndex(json.loads(PATH.read_text(encoding="utf-8")))


# ---------------------------------------------------------------------------------------------
# What the request says about the architecture (deterministic, before any model call)
# ---------------------------------------------------------------------------------------------

# Words that need a microcontroller: a named board, firmware, a network or radio link, a screen with
# text, data handling. Matched on folded text as word starts; words of 3 letters or less only whole.
_MCU_WORDS = [
    "arduino", "esp32", "esp8266", "raspberry", "pico", "stm32", "nucleo", "attiny", "atmega", "microcontroller",
    "mikrodenetleyici", "mikroislemci", "mcu", "firmware", "yazilim", "kodla", "code", "program", "micropython",
    "wifi", "wi-fi", "bluetooth", "ble", "internet", "online", "cloud", "bulut", "mqtt", "telegram", "whatsapp",
    "phone", "telefon", "app", "uygulama", "notification", "bildirim", "sms", "gsm", "lte", "lora", "gps", "konum",
    "oled", "lcd", "display", "ekran", "screen", "log", "kaydet", "record", "sd card", "sd kart", "data", "veri",
    "grafik", "servo", "stepper", "step motor", "rfid", "nfc", "keypad", "sifre", "password", "parola", "usb",
    "hid", "gamepad", "joystick", "klavye", "keyboard", "takvim", "calendar", "o'clock", "schedule",
    "addressable", "adreslenebilir", "ws2812", "neopixel", "rgb", "pattern", "desen", "effect", "efekt",
    "animation", "animasyon", "melody", "melodi", "music", "muzik", "voice", "speech", "camera", "kamera",
    "robot", "mode", "modlar", "modu", "morse", "mors", "serial monitor", "seri monitor", "serial port", "seri port",
    "drone", "dron", "quadcopter", "multicopter", "multirotor", "ucak", "airplane", "ardupilot", "pixhawk", "px4",
    "betaflight", "flight controller", "ucus kontrol", "autopilot", "otopilot", "rover", "blackpill", "black pill",
    "bluepill", "blue pill",
]
# Words that ask for a circuit without one ("without Arduino" wins over "Arduino").
_NO_MCU_WORDS = [
    "mcu'suz", "mcusuz", "mikrodenetleyicisiz", "arduinosuz", "kodsuz", "without arduino",
    "without a microcontroller", "without microcontroller", "no microcontroller", "no arduino", "without code",
    "no code", "kod olmadan", "kod yazmadan", "mikrodenetleyici olmadan", "arduino olmadan", "555", "lm393", "4017",
    "transistorlu", "transistor ile", "analog devre", "discrete", "ayrik eleman",
]


def _word_hit(text: str, words: list[str]) -> str:
    for w in words:
        if re.search(r"(?<![a-z0-9])" + re.escape(w) + (r"(?![a-z0-9])" if len(w) <= 3 else ""), text):
            return w
    return ""


def architecture_hint(description: str) -> tuple[str, str]:
    """('mcu' | 'mcu_less' | '', the word that decided). An explicit request for a circuit without a
    microcontroller wins over the MCU words it may contain ("without Arduino")."""
    text = fold(description)
    no = _word_hit(text, _NO_MCU_WORDS)
    if no:
        return "mcu_less", no
    hit = _word_hit(text, _MCU_WORDS)
    return ("mcu", hit) if hit else ("", "")


# ---------------------------------------------------------------------------------------------
# Prompt material
# ---------------------------------------------------------------------------------------------

_CANDIDATE_KEYS = ("id", "title", "function", "parts", "design", "avoid_when", "mcu_when", "review_status")
_FULL_KEYS = ("id", "title", "function", "blocks", "parts", "part_requests", "required_inputs", "formula",
              "design", "constraints", "avoid_when", "checks", "source")


def candidates_json(hits: list[TopologyHit]) -> str:
    idx = get_index()
    out = [{k: v for k, v in idx.get(h.id).items() if k in _CANDIDATE_KEYS} for h in hits if idx.get(h.id)]
    return json.dumps(out, ensure_ascii=False, indent=1)


def record_json(topology_id: str) -> str:
    """The chosen record for the BOM and wiring steps, with its reference circuit when it has one."""
    r = get_index().get(topology_id)
    if r is None:
        return ""
    data = {k: r[k] for k in _FULL_KEYS if r.get(k)}
    if r.get("template"):
        t = r["template"]
        data["reference_circuit"] = {
            "parts": [{"instance_id": b["instance_id"], "id": b["id"], **({"value": b["value"]} if b.get("value") else {})}
                      for b in t["bom"]],
            "wires": t["wires"],
        }
    return json.dumps(data, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------------------------------------
# Reference circuits (offline mode, tests)
# ---------------------------------------------------------------------------------------------

def has_template(topology_id: str) -> bool:
    r = get_index().get(topology_id)
    return bool(r and r.get("template"))


def template_bom(topology_id: str, lang: str = "en", summary: str = "") -> Bom:
    r = get_index().get(topology_id)
    t = r["template"]
    comps = [BomComponent(instance_id=b["instance_id"], id=b["id"], role=b["role"][lang], value=b.get("value", ""),
                          interface="power" if b["id"].startswith("battery") else "",
                          why=("Part of the reference circuit." if lang == "en" else "Referans devrenin parçası."))
             for b in t["bom"]]
    return Bom(project_summary=summary or r["title"], components=comps, power_plan=t["power_plan"][lang],
               assumptions=[("No microcontroller: a plain circuit does the job."
                             if lang == "en" else "Mikrodenetleyici yok: iş basit bir devreyle yapılıyor.")])


_WIRE = re.compile(r"^(\S+)\.(\S+) > (\S+)\.(\S+)(?: (\S+))?$")
_COLOR = {"power": "red", "ground": "black", "clock": "yellow", "timing": "green", "analog": "purple"}


def parse_wires(wires: list[str]) -> list[Connection]:
    out = []
    for w in wires:
        m = _WIRE.match(w)
        if not m:
            raise ValueError(f"bad template wire: {w}")
        a, ap, b, bp, sig = m.groups()
        sig = sig or "signal"
        out.append(Connection.model_validate({"from": PinRef(instance_id=a, pin=ap), "to": PinRef(instance_id=b, pin=bp),
                                              "signal": sig, "wire_color": _COLOR.get(sig, "green")}))
    return out


def template_wiring(topology_id: str, bom: Bom, lang: str = "en") -> Wiring:
    """The reference wires for the instances this BOM still has (the user may have removed some)."""
    r = get_index().get(topology_id)
    have = {c.instance_id for c in bom.components}
    conns = [c for c in parse_wires(r["template"]["wires"]) if {c.from_.instance_id, c.to.instance_id} <= have]
    note = ("Build it on a breadboard; connect the battery last." if lang == "en"
            else "Breadboard üzerinde kur; pili en son bağla.")
    return Wiring(connections=conns, wiring_notes=[note])
