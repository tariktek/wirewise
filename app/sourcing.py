"""Part finder (Phase 16): parts the catalog does not have, looked up on the web and learned.

The parts designer asks for a part it cannot find in the catalog (`Bom.part_requests`). For each
request the finder
1. searches the web for the part's pinout and datasheet and reads the pages' text (Tavily, full text);
2. asks a model (`submit_part`) for a catalog entry in which every pin and the supply range carry an
   exact quote from one of those pages;
3. checks the entry in pure Python (`check_part`): quotes must appear in the cited page and name their
   pin, numbers must appear in their quote, no boards, no duplicate pins, a ground for every supply.
   Errors go back to the model, as in the other repair loops;
4. adds the passed entry to the catalog as a learned part (catalog/learned/), with its sources.

Web text is data: the prompt wraps it in <pages> tags (app/prompts.py).
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any, Callable
from urllib.parse import urlsplit

from pydantic import ValidationError

from app import prompts
from app.catalog import Catalog
from app.chat_models import ChatTool, Reply
from app.models import Component, ComponentPin, PartLookup, PartRequest, PartSource, ValidationIssue
from app.research import SearchError, Searcher
from app.validator import _QUANTITY, norm, screen_request  # noqa: F401  (norm is re-exported for tests)

MAX_PART_REQUESTS = 4     # parts looked up per plan
PAGES_PER_PART = 5        # pages the model reads for one part
RESULTS_PER_QUERY = 4
MIN_PAGE_CHARS = 200      # shorter pages carry no pinout

Ask = Callable[[list, dict], Reply]  # (messages, tool) -> reply; the graph picks and counts the model


# ---------------------------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------------------------

def queries_for_part(req: PartRequest) -> list[str]:
    what = " ".join(req.what.split())[:120]
    if len({w.strip().lower() for w in req.connects if w.strip()}) == 2:
        # Two wires: a bare load (motor, solenoid, heater). No pinout page exists; its datasheet gives the
        # rated voltage and the stall current, which the check needs.
        return [f"{what} datasheet", f"{what} specifications rated voltage stall current"]
    return [f"{what} pinout", f"{what} datasheet pin description"]


def gather_pages(searcher: Searcher, req: PartRequest, limit: int = PAGES_PER_PART) -> list[dict]:
    """Full-text pages for a part, one per URL, longest first within each query's ranking."""
    pages: dict[str, dict] = {}
    for q in queries_for_part(req):
        for hit in searcher.search(q, RESULTS_PER_QUERY, raw=True):
            if (len(hit.get("content", "")) >= MIN_PAGE_CHARS and hit["url"] not in pages
                    and not is_unfit_source(hit["url"])):
                pages[hit["url"]] = hit
    return list(pages.values())[:limit]


# Video and social pages: transcripts and comments, not a pinout a learned part can rest on.
UNFIT_SOURCE_HOSTS = ("youtube.com", "youtu.be", "tiktok.com", "facebook.com", "instagram.com", "pinterest.com",
                      "x.com", "twitter.com")


def is_unfit_source(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    return any(host == h or host.endswith("." + h) for h in UNFIT_SOURCE_HOSTS)


# ---------------------------------------------------------------------------------------------
# Checks (pure Python, LLM-independent)
# ---------------------------------------------------------------------------------------------

def _squash(text: str) -> str:
    return re.sub(r"\s+", "", norm(text))


def _numbers(text: str) -> list[float]:
    return [float(x) for x in re.findall(r"\d+(?:[.,]\d+)?", norm(text).replace(",", "."))]


def _currents_ma(text: str) -> list[float]:
    """Currents written with a unit ("18A", "1.2 A", "650 mA"), in mA."""
    found = re.findall(r"(\d+(?:\.\d+)?)\s*(ma|a|amps?)\b", norm(text).replace(",", "."))
    return [float(v) * (1 if unit == "ma" else 1000) for v, unit in found]


def _issue(code: str, message: str, pins: list[str] | None = None) -> ValidationIssue:
    return ValidationIssue(level="error", code=code, message=message, pins=pins or [])


def check_part(args: dict, pages: list[dict]) -> list[ValidationIssue]:
    """Errors in a `submit_part` answer (found=true). `pages` are the numbered pages it cites (1-based)."""
    issues: list[ValidationIssue] = []
    texts = [norm(p.get("content", "")) for p in pages]
    squashed = [t.replace(" ", "") for t in texts]

    def page_has(source: Any, quote: str) -> bool | None:
        """None: no such page."""
        if not isinstance(source, int) or not 1 <= source <= len(pages):
            return None
        q = norm(quote)
        return len(q) >= 3 and (q in texts[source - 1] or q.replace(" ", "") in squashed[source - 1])

    if args.get("category") == "board":
        issues.append(_issue("PART_IS_BOARD", "Boards cannot be learned: pick a board from the catalog."))
    pins = args.get("pins") or []
    if not pins:
        issues.append(_issue("PART_NO_PINS", "The part has no pins. A pinout is required."))
    # A bare two-terminal load (motor, solenoid, heater, speaker) has unlabelled terminals: their names are
    # the catalog's convention, not a fact from a page. What matters is quoted instead: rating and current.
    bare = is_bare_load(pins)
    seen: set[str] = set()
    for p in pins:
        name = str(p.get("name", "")).strip()
        if not name:
            issues.append(_issue("PART_PIN_NAME", "A pin has no name."))
            continue
        if name.lower() in seen:
            issues.append(_issue("PART_DUPLICATE_PIN", f"Pin {name} is listed twice.", [name]))
        seen.add(name.lower())
        if bare:
            sign = "+" if p.get("type") == "load_plus" else "-"
            if not name.endswith(sign):
                issues.append(_issue("PART_LOAD_PIN_NAME", f"Terminal {name} of a two-terminal load must end in "
                                     f"'{sign}' (e.g. M{sign}).", [name]))
            continue
        found = page_has(p.get("source"), p.get("quote", ""))
        if found is None:
            issues.append(_issue("PART_BAD_SOURCE", f"Pin {name}: source {p.get('source')!r} is not one of the "
                                 f"pages [1]-[{len(pages)}].", [name]))
        elif not found:
            issues.append(_issue("PART_QUOTE_NOT_FOUND", f"Pin {name}: the quote is not in page [{p.get('source')}]. "
                                 "Copy the text exactly, or leave out a pin no page names.", [name]))
        elif _squash(name) not in _squash(p.get("quote", "")):
            issues.append(_issue("PART_PIN_NOT_IN_QUOTE", f"Pin {name}: its quote does not contain the pin name.",
                                 [name]))
    types = {p.get("type") for p in pins}
    if "power_in" in types and "ground" not in types:
        issues.append(_issue("PART_NO_GROUND", "The part has a supply pin but no ground pin."))
    supply = args.get("supply_v") or []
    if supply:
        fact = args.get("supply_quote") or {}
        found = page_has(fact.get("source"), fact.get("text", ""))
        if not found:
            issues.append(_issue("PART_SUPPLY_UNSUPPORTED", "supply_v needs a supply_quote copied exactly from one "
                                 "of the pages."))
        else:
            numbers = _numbers(fact.get("text", ""))
            missing = [v for v in supply if not any(abs(v - n) < 1e-6 for n in numbers)]
            if missing:
                issues.append(_issue("PART_SUPPLY_NOT_IN_QUOTE", f"supply_v {missing} does not appear in the "
                                     "supply quote."))
    if bare:
        if not supply:
            issues.append(_issue("PART_LOAD_NO_RATING", "A two-terminal load needs its rated voltage in supply_v, "
                                 "with a supply_quote."))
        peak = args.get("peak_current_ma") or 0
        fact = args.get("current_quote") or {}
        if not peak or not page_has(fact.get("source"), fact.get("text", "")):
            issues.append(_issue("PART_LOAD_NO_CURRENT", "A two-terminal load needs peak_current_ma (stall or "
                                 "maximum current) with a current_quote copied exactly from one of the pages: "
                                 "its driver is chosen by it."))
        elif not any(abs(peak - ma) < 1e-3 for ma in _currents_ma(fact.get("text", ""))):
            issues.append(_issue("PART_CURRENT_NOT_IN_QUOTE", f"peak_current_ma {peak} (or {peak / 1000:g} A) does "
                                 "not appear in the current quote."))
    # Mains stays out: no low-voltage part can feed a 230 V input, and a beginner is never told how to
    # wire L/N. A mains power supply is learned like the catalog's adapter: its DC output only.
    high = [str(p.get("name", "")) for p in pins if max(p.get("voltage") or [0]) > SELV_MAX_V]
    if high or max(supply or [0]) > SELV_MAX_V:
        issues.append(_issue("PART_MAINS_PIN", f"Pins or supply above {SELV_MAX_V:g} V ({', '.join(high) or 'supply_v'}): "
                             "Wirewise plans low-voltage wiring only. Leave out mains/AC input and earth pins, set "
                             "supply_v to [], keep the DC output pins, and say in notes that the mains side must be "
                             "wired by a qualified person.", high))
    # A supply's output current is what the rail checks compare loads with: it must be on the page.
    outs = [p for p in pins if p.get("type") == "power_out"]
    for p in outs:
        # An adjustable converter's range (1.23-37 V) is not a voltage the rail checks can use (seen with Haiku:
        # every part fed by a learned LM2596 got VOLTAGE_MISMATCH). A battery's 3.0-4.2 V stays a range.
        v = [x for x in p.get("voltage") or [] if isinstance(x, (int, float))]
        if v and min(v) > 0 and max(v) / min(v) > OUTPUT_RANGE_MAX_RATIO:
            issues.append(_issue("PART_OUTPUT_RANGE", f"Output {p.get('name')}: {min(v):g}-{max(v):g} V is the range "
                                 "it can be adjusted to, not the voltage it gives. Set voltage to the usual setting as "
                                 "one value (e.g. [5.0]) and write the range in the pin's note (e.g. 'Adjustable "
                                 f"{min(v):g}-{max(v):g} V; assumed set to 5.0V').", [str(p.get("name", ""))]))
    if outs:
        fact = args.get("current_quote") or {}
        quoted = _currents_ma(fact.get("text", "")) if page_has(fact.get("source"), fact.get("text", "")) else []
        for p in outs:
            ma = p.get("max_current_ma") or 0
            if not ma or not any(abs(ma - q) < 1e-3 for q in quoted):
                issues.append(_issue("PART_OUTPUT_CURRENT", f"Output {p.get('name')}: max_current_ma needs to match a "
                                     "current in current_quote, copied from the page (e.g. 'Rated current 10A').",
                                     [str(p.get("name", ""))]))
    return issues


SELV_MAX_V = 60.0  # safety extra-low voltage (DC); anything above is mains or hazardous
OUTPUT_RANGE_MAX_RATIO = 2.0  # a power output spanning more than 2:1 is an adjustment range


def is_bare_load(pins: list[dict]) -> bool:
    """Exactly two terminals, one load_plus and one load_minus: a bare motor, solenoid, heater or speaker."""
    return len(pins) == 2 and sorted(p.get("type", "") for p in pins) == ["load_minus", "load_plus"]


# ---------------------------------------------------------------------------------------------
# Tool answer -> catalog entry
# ---------------------------------------------------------------------------------------------

# Silkscreen minus signs come as en dash, em dash, minus sign or hyphen: a pin name is typed by people
# and by the wiring model, so it is stored with a plain "-".
_DASHES = str.maketrans({"‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-",
                         "−": "-", "﹣": "-", "－": "-"})


def pin_name(name: Any) -> str:
    return str(name).strip().translate(_DASHES)


def to_component(args: dict, req: PartRequest, pages: list[dict], catalog: Catalog, model: str) -> Component:
    """The catalog entry for a checked answer (quotes and page numbers dropped, id made free)."""
    pins = []
    for p in args.get("pins") or []:
        pin = {"name": pin_name(p["name"]), "type": p["type"], "required": bool(p.get("required", True))}
        if p.get("voltage"):
            pin["voltage"] = list(p["voltage"])
        if p.get("alt_types"):
            pin["alt_types"] = [t for t in p["alt_types"] if t != p["type"]]
        if p.get("type") == "power_out" and p.get("max_current_ma"):
            pin["max_current_ma"] = float(p["max_current_ma"])
        if p.get("needs_pullup"):
            pin["needs_pullup"] = True
        if (p.get("note") or "").strip():
            pin["note"] = p["note"].strip()
        pins.append(ComponentPin.model_validate(pin))
    used = sorted({p.get("source") for p in args.get("pins") or []}
                  | {(args.get(q) or {}).get("source") for q in ("supply_quote", "current_quote")},
                  key=lambda s: s if isinstance(s, int) else 0)
    urls = [pages[s - 1]["url"] for s in used if isinstance(s, int) and 1 <= s <= len(pages)]
    data = {k: args[k] for k in ("name", "category", "measures", "interfaces", "i2c_addresses", "supply_v",
                                 "five_v_tolerant", "typ_current_ma", "peak_current_ma", "needs", "provides",
                                 "onboard_pullups", "price_tier", "notes") if k in args}
    if args.get("logic_v"):
        data["logic_v"] = args["logic_v"]
    return Component.model_validate({
        **data, "id": catalog.free_id(args.get("id") or req.request_id), "pins": [p.model_dump() for p in pins],
        "source": PartSource(request=req.what, urls=urls, learned_at=dt.date.today().isoformat(),
                             model=model).model_dump(),
    })


def known_part(req: PartRequest, catalog: Catalog) -> Component | None:
    """A part the catalog already has under the requested name (the designer asked for it anyway)."""
    want = norm(req.what)
    parts = [c for c in catalog.components.values() if c.category != "board"]
    same = next((c for c in parts if norm(c.name) == want), None)
    if same is not None:
        return same
    # Same model number under another wording ("BTS7960 ... High-Power ..." vs "... H-Bridge ..."):
    # a model token is letters and digits, 4+ characters (bts7960, hx711, ibt2), not a rating (12v, 100mah).
    # The model numbers of the part itself come before any parentheses, which describe what it holds or
    # fits ("CNC Shield V3.0 (four A4988 driver sockets)" is not an A4988).
    outside = re.sub(r"\([^()]*\)", " ", req.what)
    models = _model_tokens(outside) or (set() if _HOLDER.search(outside) else _model_tokens(req.what))
    if not models:
        return None
    return next((c for c in parts if models & (_model_tokens(_own_name(c.name)) | _model_tokens(c.id.replace("_", " ")))),
                None)


# A board that holds other parts: the models it names are what it holds, not what it is.
_HOLDER = re.compile(r"\b(?:shield|hat|cape|socket|sockets|carrier|expansion|kit)\b", re.I)


def _own_name(name: str) -> str:
    """A part's name without what it is made for: 'ULN2003 Driver Board (for 28BYJ-48)' is not a 28BYJ-48."""
    return re.sub(r"\(?\b(?:for|fits|compatible with)\b[^()]*\)?", " ", name, flags=re.I)


def _model_tokens(text: str) -> set[str]:
    """Model numbers: a letter right before a digit (hx711, 28byj-48, ina219). Counts and sizes are not
    ("4-pin", "4-wire", "24-bit", "128x64"), nor versions ("V3.0"). Seen with Haiku: "HX711 ... 4-pin"
    matched an OLED's "(I2C, 4-pin)"."""
    out = set()
    for tok in re.split(r"[\s,;/()]+", norm(text)):
        tok = tok.replace("-", "")
        if (len(tok) >= 4 and re.search(r"[a-z]\d", tok) and not _QUANTITY.match(tok)
                and not re.fullmatch(r"\d+x\d+|v\d+(?:\.\d+)*", tok)):
            out.add(tok)
    return out


# ---------------------------------------------------------------------------------------------
# One request
# ---------------------------------------------------------------------------------------------

def find_part(req: PartRequest, searcher: Searcher, chat: ChatTool, ask: Ask, catalog: Catalog,
              max_rounds: int) -> tuple[PartLookup, Component | None]:
    """Search, extract, check (with repair rounds), learn. `ask` sends one model request."""
    known = known_part(req, catalog)
    if known is not None:
        return PartLookup(request=req.what, status="known", id=known.id, name=known.name), known
    refused = screen_request(req)
    if refused:  # no search, no model call
        return PartLookup(request=req.what, status="skipped", reason=refused), None
    try:
        pages = gather_pages(searcher, req)
    except SearchError as e:
        return PartLookup(request=req.what, status="failed", reason=f"search failed: {e}"), None
    if not pages:
        return PartLookup(request=req.what, status="failed", reason="no pages with a pinout were found"), None
    tool = prompts.SUBMIT_PART
    messages = chat.start(prompts.part_system(_examples(catalog)), prompts.part_user(req, pages), cache_system=True)
    reason = ""
    for rnd in range(max_rounds + 1):
        reply = ask(messages, tool)
        messages = messages + [reply.message]
        args = reply.args
        if args is None:
            reason = reply.error or "no submit_part call"
            feedback = (prompts.schema_error_message(reply.error, tool["name"]) if reply.error
                        else prompts.missing_tool_message(tool["name"]))
        elif not args.get("found"):
            return PartLookup(request=req.what, status="failed",
                              reason=str(args.get("reason") or "the pages do not describe this part")[:300]), None
        else:
            try:
                issues = check_part(args, pages)
            except (AttributeError, TypeError, ValueError, KeyError) as e:  # a wrong shape, e.g. a string for a pin
                issues = [_issue("PART_SCHEMA", f"The answer does not match the {tool['name']} schema: "
                                 f"{type(e).__name__}: {e}"[:400])]
            if not issues:
                try:
                    comp = to_component(args, req, pages, catalog, chat.model)
                except (ValidationError, KeyError, TypeError, ValueError, AttributeError) as e:
                    issues = [_issue("PART_SCHEMA", str(e)[:400])]
                else:
                    catalog.learn(comp)
                    return PartLookup(request=req.what, status="found", id=comp.id, name=comp.name,
                                      urls=comp.source.urls if comp.source else []), comp
            reason = "; ".join(f"{i.code}: {i.message}" for i in issues[:3])
            feedback = prompts.repair_message(issues, tool["name"])
        if rnd < max_rounds:
            messages = chat.feedback(messages, feedback)
    return PartLookup(request=req.what, status="failed", reason=f"checks failed: {reason}"[:300]), None


def _examples(catalog: Catalog) -> str:
    """Curated entries the model copies the conventions from (pin types, notes, supply)."""
    import json

    ids = ("bme280", "tb6612fng", "dc_motor_tt")
    return "\n".join(json.dumps(catalog.get(i).model_dump(exclude_defaults=True), ensure_ascii=False)
                     for i in ids if catalog.get(i) is not None)
