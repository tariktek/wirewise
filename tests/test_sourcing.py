"""Part finder (Phase 16): checks, catalog learning, Tavily full text, and the graph with fakes.
No network, no API key; learned parts go to fresh catalogs or tmp_path, never to catalog/learned/."""

import json

import httpx
import pytest
from langchain_core.messages import AIMessage, ToolMessage

from app import pipeline, prompts
from app.catalog import load_catalog
from app.models import Component, Constraints, PartRequest
from app.research import SearchError, TavilySearcher
from app.sourcing import check_part, find_part, gather_pages, is_unfit_source, known_part, norm, screen_request, to_component
from tests.test_graph import bom_args, call, tool

PAGE = ("Adafruit BMP388 breakout pinout. Power pins: VIN - this is the power pin, give it 3.3V to 5V DC. "
        "GND - common ground for power and logic. I2C pins: SCL - I2C clock pin, connect to your "
        "microcontroller's I2C clock line. SDA - I2C data pin. Default I2C address is 0x77. " + "x" * 200)
PAGES = [{"title": "Adafruit BMP388 pinouts", "url": "https://example.com/bmp388-pinouts", "content": PAGE}]
REQ = PartRequest(request_id="barometer", what="BMP388 barometric pressure sensor breakout", why="altitude",
                  connects=["VIN", "GND", "SCL", "SDA"])


def pin(name, type_, quote, source=1, **kw):
    return {"name": name, "type": type_, "voltage": kw.get("voltage", []), "required": kw.get("required", True),
            "needs_pullup": False, "note": "", "source": source, "quote": quote}


def part_args(**over):
    args = {"found": True, "reason": "", "id": "bmp388", "name": "BMP388 Barometric Pressure Sensor (breakout)",
            "category": "sensor", "measures": ["pressure", "temperature"], "interfaces": ["i2c"],
            "i2c_addresses": ["0x77"], "supply_v": [3.3, 5.0],
            "supply_quote": {"source": 1, "text": "give it 3.3V to 5V DC"}, "logic_v": 3.3, "five_v_tolerant": False,
            "typ_current_ma": 1, "peak_current_ma": 1, "needs": [], "provides": [], "onboard_pullups": True,
            "price_tier": "low", "notes": "Breakout has a regulator and level shifting.",
            "pins": [pin("VIN", "power_in", "VIN - this is the power pin", voltage=[3.3, 5.0]),
                     pin("GND", "ground", "GND - common ground for power and logic"),
                     pin("SCL", "i2c_scl", "SCL - I2C clock pin"),
                     pin("SDA", "i2c_sda", "SDA - I2C data pin")]}
    args.update(over)
    return args


def codes(args, pages=PAGES):
    return [i.code for i in check_part(args, pages)]


# --- check_part: one positive and one negative test per rule ------------------------------------

def test_a_quoted_part_passes():
    assert codes(part_args()) == []


def test_quotes_survive_dashes_and_spacing():
    pages = [dict(PAGES[0], content=PAGE.replace("VIN - this", "VIN –  this"))]
    assert norm("VIN –  this") == "vin - this" and codes(part_args(), pages) == []


def test_board_cannot_be_learned():
    assert "PART_IS_BOARD" in codes(part_args(category="board"))


def test_part_needs_pins():
    assert "PART_NO_PINS" in codes(part_args(pins=[]))


def test_duplicate_pin():
    args = part_args()
    args["pins"].append(pin("SDA", "i2c_sda", "SDA - I2C data pin"))
    assert codes(args) == ["PART_DUPLICATE_PIN"]


def test_pin_source_must_be_a_page():
    args = part_args()
    args["pins"][2]["source"] = 3
    assert codes(args) == ["PART_BAD_SOURCE"]


def test_invented_quote_is_caught():
    args = part_args()
    args["pins"].append(pin("INT", "digital_out", "INT - interrupt output"))
    assert codes(args) == ["PART_QUOTE_NOT_FOUND"]


def test_quote_must_name_its_pin():
    args = part_args()
    args["pins"][3]["quote"] = "I2C clock pin"
    assert codes(args) == ["PART_PIN_NOT_IN_QUOTE"]


def test_supply_needs_ground():
    args = part_args()
    args["pins"] = [p for p in args["pins"] if p["type"] != "ground"]
    assert codes(args) == ["PART_NO_GROUND"]


MOTOR_PAGE = [{"title": "RS-775 motor", "url": "https://example.com/rs775",
               "content": "RS-775 brushed DC motor. Rated voltage: 12V DC. No-load speed 10000 rpm. "
                          "Stall current: 18A at 12V. Two solder tabs on the rear cap. " + "y" * 200}]


def bare_motor(**over):
    """A bare motor answer: terminal names by convention (no quotes), rating and stall current quoted."""
    args = part_args(category="actuator", interfaces=["power"], i2c_addresses=[], supply_v=[12.0],
                     supply_quote={"source": 1, "text": "Rated voltage: 12V DC"}, peak_current_ma=18000,
                     current_quote={"source": 1, "text": "Stall current: 18A at 12V"}, needs=["driver"],
                     pins=[pin("M+", "load_plus", "", source=0, voltage=[12.0]), pin("M-", "load_minus", "", source=0)])
    args.update(over)
    return args


def test_bare_motor_needs_no_pin_quotes_or_ground():
    assert codes(bare_motor(), MOTOR_PAGE) == []


def test_bare_motor_terminals_follow_the_sign_convention():
    bad = bare_motor(pins=[pin("A", "load_plus", "", source=0), pin("M-", "load_minus", "", source=0)])
    assert codes(bad, MOTOR_PAGE) == ["PART_LOAD_PIN_NAME"]


def test_bare_motor_needs_a_quoted_rating():
    assert "PART_LOAD_NO_RATING" in codes(bare_motor(supply_v=[], supply_quote={"source": 0, "text": ""}),
                                          MOTOR_PAGE)


def test_bare_motor_needs_a_quoted_current():
    assert codes(bare_motor(current_quote={"source": 0, "text": ""}), MOTOR_PAGE) == ["PART_LOAD_NO_CURRENT"]
    assert codes(bare_motor(peak_current_ma=0), MOTOR_PAGE) == ["PART_LOAD_NO_CURRENT"]
    assert codes(bare_motor(current_quote={"source": 1, "text": "Stall current: 99A"}), MOTOR_PAGE) == [
        "PART_LOAD_NO_CURRENT"]  # not in the page


def test_bare_motor_current_must_match_its_quote():
    assert codes(bare_motor(peak_current_ma=25000), MOTOR_PAGE) == ["PART_CURRENT_NOT_IN_QUOTE"]
    assert codes(bare_motor(peak_current_ma=18), MOTOR_PAGE) == ["PART_CURRENT_NOT_IN_QUOTE"]  # 18 A, not 18 mA
    assert codes(bare_motor(peak_current_ma=12), MOTOR_PAGE) == ["PART_CURRENT_NOT_IN_QUOTE"]  # "12V" is no current


def test_bare_load_queries_ask_for_the_datasheet():
    from app.sourcing import queries_for_part
    motor = PartRequest(request_id="ffb_motor", what="RS-775 12V brushed DC motor", connects=["M+", "M-"])
    assert all("pinout" not in q for q in queries_for_part(motor))
    assert any("stall current" in q for q in queries_for_part(motor))
    assert any("pinout" in q for q in queries_for_part(REQ))


def test_supply_needs_a_quote():
    assert codes(part_args(supply_quote={"source": 1, "text": "runs on any voltage"})) == ["PART_SUPPLY_UNSUPPORTED"]


def test_supply_numbers_must_be_in_the_quote():
    assert codes(part_args(supply_v=[1.8, 5.0])) == ["PART_SUPPLY_NOT_IN_QUOTE"]


# --- catalog entry and learning ------------------------------------------------------------------

def test_to_component_keeps_facts_and_sources_and_frees_the_id():
    cat = load_catalog(learn=False)
    comp = to_component(part_args(id="bme280"), REQ, PAGES, cat, "fake-model")  # id taken by a curated part
    assert comp.id == "bme280_2" and [p.name for p in comp.pins] == ["VIN", "GND", "SCL", "SDA"]
    assert comp.pin("VIN").voltage == [3.3, 5.0] and comp.source.urls == [PAGES[0]["url"]]
    assert comp.source.request == REQ.what and comp.source.verified is False


def test_to_component_writes_silkscreen_minus_signs_as_a_plain_dash():
    cat = load_catalog(learn=False)
    args = part_args()
    args["pins"] = [dict(p) for p in args["pins"]]
    args["pins"][1]["name"] = "–"  # en dash, as a KY-012 page prints its GND pin
    comp = to_component(args, REQ, PAGES, cat, "m")
    assert [p.name for p in comp.pins] == ["VIN", "-", "SCL", "SDA"]
    assert to_component(part_args(), REQ, PAGES, cat, "m").pin("GND") is not None  # plain names untouched


def test_learned_parts_are_saved_and_loaded(tmp_path):
    root = tmp_path / "catalog"
    root.mkdir()
    src = load_catalog(learn=False)
    (root / "components.json").write_text(json.dumps([c.model_dump(mode="json", exclude_defaults=True)
                                                      for c in src.components.values() if c.source is None]),
                                          encoding="utf-8")
    (root / "pinouts").mkdir()
    for po in src.pinouts.values():
        (root / "pinouts" / f"{po.board_id}.json").write_text(po.model_dump_json(), encoding="utf-8")
    cat = load_catalog(root)
    comp = cat.learn(to_component(part_args(), REQ, PAGES, cat, "fake-model"))
    assert (root / "learned" / "components.json").exists()
    again = load_catalog(root)
    assert again.get(comp.id).source.urls == comp.source.urls and comp.id in again.prompt_summary()
    assert "source" not in again.prompt_summary() and "source" not in again.wiring_context("esp32_devkitc", [comp.id])


def test_learned_dir_starts_from_the_repository_and_keeps_its_own_parts(tmp_path):
    """WIREWISE_LEARNED_DIR (a server's persistent volume): the first load reads catalog/learned/,
    newly learned parts go to the volume only, and later loads read the volume."""
    root = tmp_path / "catalog"
    (root / "pinouts").mkdir(parents=True)
    src = load_catalog(learn=False)
    (root / "components.json").write_text(json.dumps([c.model_dump(mode="json", exclude_defaults=True)
                                                      for c in src.components.values() if c.source is None]),
                                          encoding="utf-8")
    for po in src.pinouts.values():
        (root / "pinouts" / f"{po.board_id}.json").write_text(po.model_dump_json(), encoding="utf-8")
    first = load_catalog(root).learn(to_component(part_args(), REQ, PAGES, load_catalog(root), "fake-model"))
    volume = tmp_path / "volume"
    cat = load_catalog(root, learned_dir=volume)
    assert cat.get(first.id) is not None  # seeded from the repository
    other = cat.learn(to_component(dict(part_args(), name="Second sensor"), REQ, PAGES, cat, "fake-model"))
    assert (volume / "components.json").exists()
    assert load_catalog(root).get(other.id) is None  # the repository file is untouched
    again = load_catalog(root, learned_dir=volume)
    assert again.get(first.id) is not None and again.get(other.id) is not None


def test_learn_refuses_boards_unsourced_parts_and_taken_ids():
    cat = load_catalog(learn=False)
    with pytest.raises(ValueError):
        cat.learn(cat.get("bme280"))  # no source
    comp = to_component(part_args(), REQ, PAGES, cat, "m")
    with pytest.raises(ValueError):
        cat.learn(Component.model_validate({**comp.model_dump(), "category": "board"}))
    cat.learn(comp)
    with pytest.raises(ValueError):
        cat.learn(comp)


# --- web pages --------------------------------------------------------------------------------------

class PageSearcher:
    name = "fake"

    def __init__(self, pages=PAGES, error=None):
        self.pages, self.error, self.calls = pages, error, []

    def search(self, query, max_results=5, raw=False):
        self.calls.append((query, raw))
        if self.error:
            raise SearchError(self.error)
        return [dict(p) for p in self.pages]


def test_gather_pages_reads_full_text_once_per_url():
    short = {"title": "stub", "url": "https://example.com/stub", "content": "too short"}
    s = PageSearcher(PAGES + [short])
    assert gather_pages(s, REQ) == PAGES
    assert [raw for _, raw in s.calls] == [True, True] and "pinout" in s.calls[0][0]


def test_tavily_asks_for_raw_content():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"results": [{"title": "t", "url": "https://a.example/x",
                                                      "content": "snippet", "raw_content": "full   page text"}]})

    t = TavilySearcher("tvly-test", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert t.search("q", 3, raw=True)[0]["content"] == "full page text" and seen[0]["include_raw_content"] is True
    assert t.search("q", 3)[0]["content"] == "snippet" and "include_raw_content" not in seen[1]


# --- find_part ------------------------------------------------------------------------------------------

def finder(*replies):
    chat = tool(*replies)
    return chat, (lambda messages, t: chat.call(messages, t))


def test_find_part_learns_a_checked_part():
    cat = load_catalog(learn=False)
    chat, ask = finder(call(part_args(), "submit_part"))
    lookup, comp = find_part(REQ, PageSearcher(), chat, ask, cat, 2)
    assert lookup.status == "found" and cat.get(comp.id) is comp and lookup.urls == [PAGES[0]["url"]]
    system, user = chat.chat.seen[0][:2]
    assert '"tb6612fng"' in str(system.content) and "<pages>" in user.content and "[1] Adafruit" in user.content


def test_find_part_repairs_an_invented_pin():
    cat = load_catalog(learn=False)
    bad = part_args()
    bad["pins"].append(pin("INT", "digital_out", "INT - interrupt output"))
    chat, ask = finder(call(bad, "submit_part"), call(part_args(), "submit_part"))
    lookup, comp = find_part(REQ, PageSearcher(), chat, ask, cat, 2)
    assert lookup.status == "found" and "INT" not in [p.name for p in comp.pins]
    assert "PART_QUOTE_NOT_FOUND" in chat.chat.seen[1][-1].content


def test_find_part_repairs_a_wrongly_shaped_answer():
    cat = load_catalog(learn=False)
    bad = part_args()
    bad["pins"] = ["VCC", "GND"] + bad["pins"]  # strings where the schema asks for pin objects
    bad["supply_quote"] = "3.3V"
    chat, ask = finder(call(bad, "submit_part"), call(part_args(), "submit_part"))
    lookup, comp = find_part(REQ, PageSearcher(), chat, ask, cat, 2)
    assert lookup.status == "found" and comp is not None
    assert "PART_SCHEMA" in chat.chat.seen[1][-1].content


def test_find_part_gives_up_after_the_rounds():
    cat, bad = load_catalog(learn=False), part_args(supply_v=[1.8])
    chat, ask = finder(*[call(bad, "submit_part") for _ in range(3)])
    lookup, comp = find_part(REQ, PageSearcher(), chat, ask, cat, 2)
    assert comp is None and lookup.status == "failed" and "PART_SUPPLY_NOT_IN_QUOTE" in lookup.reason
    assert len(chat.chat.seen) == 3 and "bmp388" not in cat


def test_find_part_without_pages_or_search_makes_no_model_call():
    cat = load_catalog(learn=False)
    chat, ask = finder()
    assert find_part(REQ, PageSearcher(pages=[]), chat, ask, cat, 2)[0].status == "failed"
    lookup, _ = find_part(REQ, PageSearcher(error="limit"), chat, ask, cat, 2)
    assert lookup.status == "failed" and "limit" in lookup.reason and chat.chat.seen == []


def test_find_part_respects_not_found_and_known_parts():
    cat = load_catalog(learn=False)
    chat, ask = finder(call(part_args(found=False, reason="pages are about BMP280"), "submit_part"))
    lookup, comp = find_part(REQ, PageSearcher(), chat, ask, cat, 2)
    assert comp is None and "BMP280" in lookup.reason
    known = PartRequest(request_id="x", what=cat.get("bme280").name)
    lookup, comp = find_part(known, PageSearcher(), *finder(), cat, 2)
    assert lookup.status == "known" and comp.id == "bme280"


def test_note_feedback_is_not_an_error():
    chat = tool()
    msgs = [AIMessage(content="", tool_calls=[{"name": "submit_bom", "args": {}, "id": "t1"}])]
    note = chat.feedback(msgs, prompts.NOTE_PREFIX + "parts added")[-1]
    assert isinstance(note, ToolMessage) and note.status == "success" and not note.content.startswith("ERROR")
    assert chat.feedback(msgs, "fix it")[-1].content.startswith("ERROR: ")


# --- the graph -----------------------------------------------------------------------------------------

def requesting_bom():
    bom = bom_args()
    bom["part_requests"] = [{"request_id": "barometer", "what": REQ.what, "why": "altitude",
                            "connects": REQ.connects}]
    return bom


def plan(chat, searcher, cat):
    gen = pipeline.Generator(bom_llm=chat, searcher=searcher)
    events = list(pipeline.recommend_events("A barometer that logs altitude", Constraints(), generator=gen,
                                            catalog=cat, depth="fast"))
    return events, pipeline.RecommendResponse.model_validate(events[-1]["data"])


def test_requested_part_is_found_learned_and_placed():
    cat = load_catalog(learn=False)
    placed = bom_args("bmp388")
    chat = tool(call(requesting_bom()), call(part_args(), "submit_part"), call(placed))
    events, resp = plan(chat, PageSearcher(), cat)
    assert [c.id for c in resp.bom.components] == ["esp32_devkitc", "bmp388"]
    part = resp.bom.components[1]
    assert part.learned and part.source_url == PAGES[0]["url"] and resp.bom.missing_from_catalog == []
    assert [(x.status, x.id) for x in resp.sourcing] == [("found", "bmp388")]
    note = chat.chat.seen[2][-1]
    assert isinstance(note, ToolMessage) and '"id": "bmp388"' in note.content and "SDA" in note.content
    assert resp.meta.steps["parts"].calls == 1 and resp.meta.steps["bom"].calls == 2
    assert resp.wiring.connections and not resp.validation["wiring"].errors  # the allocator wired it
    finder_ev = next(e for e in events if e.get("node") == "parts_finder")
    assert finder_ev["found"] == ["bmp388"] and finder_ev["failed"] == []


def test_part_not_found_becomes_a_missing_part():
    cat = load_catalog(learn=False)
    chat = tool(call(requesting_bom()), call(part_args(found=False, reason="no pinout"), "submit_part"))
    events, resp = plan(chat, PageSearcher(), cat)
    assert len(chat.chat.seen) == 2  # no second parts-designer call
    assert resp.bom.missing_from_catalog == [f"{REQ.what} (no pinout)"] and resp.sourcing[0].status == "failed"


LATE = {"request_id": "wind", "what": "Davis 6410 anemometer", "why": "wind", "connects": ["SPEED", "GND"]}


def test_a_part_asked_for_after_the_first_lookups_gets_a_second_pass():
    # Seen with Haiku: the designer placed the found parts and only then asked for an RGB strip; it was dropped.
    cat = load_catalog(learn=False)
    placed = bom_args("bmp388")
    placed["part_requests"] = [LATE]
    chat = tool(call(requesting_bom()), call(part_args(), "submit_part"), call(placed),
                call(part_args(found=False, reason="no pinout"), "submit_part"))
    events, resp = plan(chat, PageSearcher(), cat)
    assert [(x.request, x.status) for x in resp.sourcing] == [(REQ.what, "found"), (LATE["what"], "failed")]
    assert resp.bom.missing_from_catalog == [f"{LATE['what']} (no pinout)"]
    assert resp.meta.steps["parts"].calls == 2 and resp.meta.steps["bom"].calls == 2


def test_a_request_already_looked_up_starts_no_new_pass():
    cat = load_catalog(learn=False)
    placed = bom_args("bmp388")
    placed["part_requests"] = requesting_bom()["part_requests"]  # asked again although it was found
    chat = tool(call(requesting_bom()), call(part_args(), "submit_part"), call(placed))
    events, resp = plan(chat, PageSearcher(), cat)
    assert len(chat.chat.seen) == 3 and [x.status for x in resp.sourcing] == ["found"]
    assert resp.bom.missing_from_catalog == []  # a found part is not reported missing


def test_without_a_search_key_requests_are_missing_parts():
    cat = load_catalog(learn=False)
    chat = tool(call(requesting_bom()))
    events, resp = plan(chat, None, cat)
    assert not any(e.get("node") == "parts_finder" for e in events)
    assert resp.bom.missing_from_catalog == [REQ.what] and resp.sourcing[0].status == "skipped"
    assert "TAVILY_API_KEY" in resp.sourcing[0].reason


# --- a person checks or removes a learned part ---------------------------------------------------

def test_verify_and_forget_learned_part_are_saved(tmp_path):
    cat = load_catalog(learn=False)
    cat.learned_path = tmp_path / "learned" / "components.json"
    comp = cat.learn(to_component(part_args(), REQ, PAGES, cat, "m"))
    assert cat.set_verified(comp.id).source.verified is True
    saved = json.loads(cat.learned_path.read_text(encoding="utf-8"))
    assert saved[0]["id"] == comp.id and saved[0]["source"]["verified"] is True
    assert cat.set_verified(comp.id, False).source.verified is False
    cat.forget(comp.id)
    assert cat.get(comp.id) is None and json.loads(cat.learned_path.read_text(encoding="utf-8")) == []


def test_curated_and_unknown_parts_cannot_be_verified_or_forgotten():
    cat = load_catalog(learn=False)
    with pytest.raises(ValueError):
        cat.set_verified("bme280")
    with pytest.raises(ValueError):
        cat.forget("bme280")
    with pytest.raises(KeyError):
        cat.forget("no_such_part")
    assert cat.get("bme280") is not None


def test_enrich_marks_verified_learned_parts():
    cat = load_catalog(learn=False)
    comp = cat.learn(to_component(part_args(), REQ, PAGES, cat, "m"))
    from app.models import Bom, BomComponent
    line = lambda: Bom(components=[BomComponent(instance_id="baro", id=comp.id, quantity=1, role="r", why="w",
                                                interface="i2c")])
    first = pipeline.enrich(line(), cat).components[0]
    assert first.learned and not first.verified and first.source_url == PAGES[0]["url"]
    cat.set_verified(comp.id)
    assert pipeline.enrich(line(), cat).components[0].verified


# --- request screen: electronics only (mechanical items are not looked up) --------------------------

def test_screen_passes_electrical_requests():
    assert screen_request(REQ) == ""
    for what in ("JGB37-520 12V gear motor with encoder", "Steering wheel button box with 12 buttons",
                 "BTS7960 43A H-bridge motor driver module", "HX711 load cell amplifier"):
        assert screen_request(PartRequest(request_id="x", what=what, connects=["VCC", "GND"])) == "", what


def test_screen_refuses_requests_without_wires():
    assert "no wires" in screen_request(REQ.model_copy(update={"connects": []}))
    assert "no wires" in screen_request(REQ.model_copy(update={"connects": ["GND", " gnd "]}))


def test_screen_refuses_mechanical_parts_in_english_and_turkish():
    for what in ("Steering wheel rim 280mm", "3D printed mechanical layers", "Quick release hub",
                 "Direksiyon simidi jantı", "Mekanik katmanlar", "Rulmanlı direksiyon mili"):
        reason = screen_request(PartRequest(request_id="x", what=what, connects=["M+", "M-"]))
        assert reason.startswith("a mechanical part"), what


def test_mechanical_request_goes_back_to_the_designer_and_is_never_searched():
    cat = load_catalog(learn=False)
    asking = bom_args()
    asking["part_requests"] = [{"request_id": "rim", "what": "Steering wheel rim 300mm", "why": "grip",
                                "connects": ["mount", "screws"]}]
    fixed = bom_args()
    fixed["missing_from_catalog"] = ["Steering wheel rim 300mm"]
    searcher = PageSearcher()
    chat = tool(call(asking), call(fixed))
    events, resp = plan(chat, searcher, cat)
    assert searcher.calls == [] and len(chat.chat.seen) == 2  # one repair round, no search, no part finder
    assert "PART_REQUEST_INVALID" in str(chat.chat.seen[1][-1].content)
    assert resp.bom.missing_from_catalog == ["Steering wheel rim 300mm"] and resp.sourcing == []


def test_find_part_still_refuses_a_mechanical_request():
    """If the designer keeps a bad request after its repair rounds, the finder does not search it."""
    cat = load_catalog(learn=False)
    searcher = PageSearcher()
    rim = PartRequest(request_id="rim", what="Steering wheel rim 300mm", connects=["mount", "screws"])
    lookup, comp = find_part(rim, searcher, *finder(), cat, 2)
    assert comp is None and lookup.status == "skipped" and "mechanical" in lookup.reason and searcher.calls == []


# --- second live run (2026-12-08): duplicate learned part, video source, motor never requested ------

def test_known_part_matches_the_model_number_under_another_wording():
    cat = load_catalog(learn=False)
    comp = cat.learn(to_component(part_args(), REQ, PAGES, cat, "m"))  # "BMP388 Barometric Pressure Sensor"
    other = PartRequest(request_id="b", what="BMP-388 high precision altimeter module", connects=["VIN", "GND"])
    assert known_part(other, cat) is comp


def test_known_part_ignores_ratings_and_other_models():
    cat = load_catalog(learn=False)
    cat.learn(to_component(part_args(), REQ, PAGES, cat, "m"))
    for what in ("BMP390 barometric sensor 3.3V", "RS-775 12V 100mAh motor"):
        assert known_part(PartRequest(request_id="b", what=what, connects=["a", "b"]), cat) is None, what


def test_known_part_is_not_a_part_made_for_that_model():
    # Seen with Haiku: "28BYJ-48 stepper motor" resolved to a learned "ULN2003 Driver Board (for 28BYJ-48)",
    # so the motor never reached the BOM. A model named after "for" is what the part fits, not what it is.
    from app.models import Component
    cat = load_catalog(learn=False)
    driver = Component.model_validate({
        "id": "uln2003_driver_only", "name": "ULN2003 Stepper Driver Board (for 28BYJ-48)", "category": "actuator",
        "price_tier": "low", "pins": [{"name": "IN1", "type": "digital_in"}],
        "source": {"request": "ULN2003 driver", "urls": ["https://example.test"], "learned_at": "2026-12-09"}})
    cat.learn(driver)
    motor = PartRequest(request_id="m", what="28BYJ-48 5V stepper motor", connects=["IN1", "IN2"])
    assert known_part(motor, cat).id == "stepper_28byj48_uln2003"  # the curated kit, not the driver
    board = PartRequest(request_id="d", what="ULN2003 driver board", connects=["IN1", "IN2"])
    assert "uln2003" in known_part(board, cat).id  # its own model number still matches


def test_video_and_social_pages_are_not_sources():
    pages = [dict(PAGES[0], url="https://www.youtube.com/watch?v=abc"), dict(PAGES[0], url="https://m.facebook.com/p")]
    assert gather_pages(PageSearcher(pages=pages), REQ) == []
    assert is_unfit_source("https://youtu.be/abc") and not is_unfit_source("https://learn.adafruit.com/bmp388")
    assert gather_pages(PageSearcher(), REQ)[0]["url"] == PAGES[0]["url"]


def test_electrical_part_parked_as_missing_goes_back_before_the_finder():
    cat = load_catalog(learn=False)
    parked = bom_args()
    parked["missing_from_catalog"] = ["High-torque 24V DC motor with gear reduction", "Pedal mechanism"]
    asking = bom_args()
    asking["missing_from_catalog"] = ["Gear reduction", "Pedal mechanism"]
    asking["part_requests"] = [{"request_id": "barometer", "what": REQ.what, "why": "x", "connects": REQ.connects}]
    placed = bom_args("bmp388")
    placed["missing_from_catalog"] = ["Gear reduction", "Pedal mechanism"]
    chat = tool(call(parked), call(asking), call(part_args(), "submit_part"), call(placed))
    events, resp = plan(chat, PageSearcher(), cat)
    first_error = str(chat.chat.seen[1][-1].content)
    assert "PART_NOT_REQUESTED" in first_error and "Pedal mechanism" not in first_error.split("PART_NOT_REQUESTED")[1][:60]
    assert [x.status for x in resp.sourcing] == ["found"] and resp.bom.missing_from_catalog == ["Gear reduction", "Pedal mechanism"]


def test_failed_lookups_in_missing_are_not_flagged_after_the_finder():
    cat = load_catalog(learn=False)
    chat = tool(call(requesting_bom()), call(part_args(found=False, reason="no pinout"), "submit_part"))
    events, resp = plan(chat, PageSearcher(), cat)
    assert len(chat.chat.seen) == 2 and resp.bom.missing_from_catalog[0].startswith(REQ.what)


# --- third live run (2026-12-08): a mains power supply learned with its AC pins ---------------------

PSU_PAGE = [{"title": "S-240-24", "url": "https://example.com/s-240-24.pdf",
             "content": "S-240-24 240W single output switching power supply. DC voltage 24V. Rated current 10A. "
                        "Input voltage range 88 ~ 264VAC. Terminal pin no. assignment: 1 AC/L, 2 AC/N, 3 FG, "
                        "4,5 -V, 6,7 +V. " + "z" * 200}]


def psu(**over):
    """The S-240-24 as Wirewise learns it: the DC side only, its output current quoted."""
    args = part_args(id="s_240_24", name="Mean Well S-240-24", category="power", interfaces=[], i2c_addresses=[],
                     supply_v=[], supply_quote={"source": 0, "text": ""}, logic_v=0, onboard_pullups=False,
                     current_quote={"source": 1, "text": "Rated current 10A"},
                     pins=[pin("+V", "power_out", "6,7 +V", voltage=[24.0]), pin("-V", "ground", "4,5 -V")])
    args["pins"][0]["max_current_ma"] = 10000
    args.update(over)
    return args


def test_mains_supply_with_dc_pins_only_passes():
    assert codes(psu(), PSU_PAGE) == []


def test_mains_input_pins_are_refused():
    ac = psu()
    ac["pins"] = ac["pins"] + [pin("AC/L", "power_in", "1 AC/L", voltage=[88.0, 264.0]),
                               pin("AC/N", "power_in", "2 AC/N", voltage=[88.0, 264.0])]
    issues = check_part(ac, PSU_PAGE)
    mains = next(i for i in issues if i.code == "PART_MAINS_PIN")
    assert mains.pins == ["AC/L", "AC/N"]
    assert "PART_MAINS_PIN" in codes(psu(supply_v=[88.0, 264.0], supply_quote={"source": 1, "text": "88 ~ 264VAC"}),
                                     PSU_PAGE)


def test_supply_output_needs_its_quoted_current():
    no_current = psu()
    no_current["pins"][0]["max_current_ma"] = 0
    assert codes(no_current, PSU_PAGE) == ["PART_OUTPUT_CURRENT"]
    wrong = psu()
    wrong["pins"][0]["max_current_ma"] = 24  # the 24V output voltage, not a current
    assert codes(wrong, PSU_PAGE) == ["PART_OUTPUT_CURRENT"]


def test_learned_supply_keeps_its_output_current():
    cat = load_catalog(learn=False)
    comp = to_component(psu(), REQ, PSU_PAGE, cat, "m")
    assert comp.pin("+V").max_current_ma == 10000 and comp.pin("-V").max_current_ma is None


def test_known_part_ignores_pin_counts_and_bit_widths():
    # Seen with Haiku (2026-12-09): "HX711 ... 4-pin ..." resolved to the SSD1306 OLED "(I2C, 4-pin)" and
    # "HX711 24-bit ... 4-wire bridge" to a learned "(4-wire strain gauge)" load cell; the HX711 never got placed.
    from app.models import Component
    cat = load_catalog(learn=False)
    cat.learn(Component.model_validate({
        "id": "yzc_133_5kg_load_cell", "name": "YZC-133 5kg Bar Load Cell (4-wire strain gauge)", "category": "sensor",
        "price_tier": "low", "pins": [{"name": "+E", "type": "power_in"}, {"name": "-E", "type": "ground"}],
        "source": {"request": "load cell", "urls": ["https://example.test"], "learned_at": "2026-12-09"}}))
    for what in ("HX711 24-bit load cell ADC breakout module (2.6-5.5V, 4-pin load cell input E+ E- A+ A-)",
                 "HX711 24-bit load cell amplifier breakout module (ADC for 4-wire bridge, DT/SCK digital output)"):
        assert known_part(PartRequest(request_id="h", what=what, connects=["DT", "SCK"]), cat).id == "hx711", what
    assert known_part(PartRequest(request_id="d", what="1.3 inch 128x64 display", connects=["SDA"]), cat) is None
    cell = PartRequest(request_id="c", what="YZC-133 50kg bar load cell (4-wire)", connects=["E+", "E-"])
    assert known_part(cell, cat).id == "yzc_133_5kg_load_cell"  # its own model number still matches


def test_known_part_uses_the_model_before_the_parentheses():
    # Seen with Haiku (2026-12-09): "CNC Shield V3.0 (... four A4988 driver sockets ...)" resolved to a
    # learned A4988 driver, and "17HS4401 NEMA17 ... 4-wire" to a "(4-wire ...)" load cell.
    from app.models import Component
    cat = load_catalog(learn=False)
    cat.learn(Component.model_validate({
        "id": "a4988_stepper_driver", "name": "A4988 Stepper Motor Driver (breakout)", "category": "actuator",
        "price_tier": "low", "pins": [{"name": "STEP", "type": "digital_in"}],
        "source": {"request": "A4988", "urls": ["https://example.test"], "learned_at": "2026-12-09"}}))
    shield = PartRequest(request_id="s", what="CNC Shield V3.0 for Arduino Uno (GRBL, four A4988 driver sockets)",
                         connects=["X.STEP", "X.DIR"])
    assert known_part(shield, cat) is None
    driver = PartRequest(request_id="d", what="Stepper driver module (A4988, Pololu size)", connects=["STEP", "DIR"])
    assert known_part(driver, cat).id == "a4988_stepper_driver"  # nothing outside: the parentheses count


def test_an_antenna_is_an_accessory_not_a_wired_part():
    # Seen with Haiku (2026-12-09): an LTE antenna was learned with one required "SMA" pin no wire could reach.
    antenna = PartRequest(request_id="a", what="SMA male 4G LTE antenna 698-2700 MHz (Powertec)",
                          connects=["SMA", "RF"])
    assert "accessory (antenna)" in screen_request(antenna)
    lora = PartRequest(request_id="l", what="RFM95W LoRa radio module with antenna pad",
                       connects=["MISO", "MOSI", "ANT"])
    assert screen_request(lora) == ""  # a radio module that has an antenna pad is still looked up


def test_an_adjustable_output_range_is_not_a_supply_voltage():
    # Seen with Haiku (2026-12-09): a learned LM2596 with OUT+ 1.23-37 V gave every part it fed VOLTAGE_MISMATCH.
    out = lambda v: pin("OUT", "power_out", "VIN - this is the power pin", voltage=v)  # noqa: E731
    adjustable = part_args(pins=part_args()["pins"] + [out([1.23, 37.0])])
    assert "PART_OUTPUT_RANGE" in codes(adjustable)
    cell = part_args(pins=part_args()["pins"] + [out([3.0, 4.2])])  # a battery's range is a real range
    assert "PART_OUTPUT_RANGE" not in codes(cell)
