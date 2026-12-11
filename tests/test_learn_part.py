"""scripts/learn_part.py: answers written in a coding session are learned only when the part finder's checks
pass. No network: the pages are written to disk here."""

import importlib.util
import json
from pathlib import Path

from app.catalog import load_catalog

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("learn_part", ROOT / "scripts" / "learn_part.py")
learn_part = importlib.util.module_from_spec(spec)
spec.loader.exec_module(learn_part)

PAGE = ("Pinout | 1 | VCC | Power supply 3.3V to 5V | 2 | GND | Ground | 3 | OUT | Digital output, "
        "low when a tilt is detected. Operating Voltage: 3.3V to 5V")


def _answer(**changes) -> dict:
    a = {"key": "tilt", "what": "SW-520D tilt switch module", "id": "sw520d_tilt", "name": "SW-520D Tilt Module",
         "category": "sensor", "measures": ["tilt"], "interfaces": ["gpio"], "i2c_addresses": [],
         "supply_v": [3.3, 5], "supply_quote": {"source": 1, "text": "Operating Voltage: 3.3V to 5V"},
         "current_quote": {"source": 0, "text": ""}, "logic_v": 3.3, "five_v_tolerant": True,
         "typ_current_ma": 1, "peak_current_ma": 1, "needs": [], "provides": [], "onboard_pullups": True,
         "price_tier": "low", "notes": "Reads low when tilted.",
         "pins": [
             {"name": "VCC", "type": "power_in", "voltage": [3.3, 5], "required": True, "note": "", "source": 1,
              "quote": "VCC | Power supply 3.3V to 5V"},
             {"name": "GND", "type": "ground", "required": True, "note": "", "source": 1, "quote": "2 | GND | Ground"},
             {"name": "OUT", "type": "digital_out", "required": True, "note": "", "source": 1,
              "quote": "OUT | Digital output, low when a tilt is detected."},
         ]}
    a.update(changes)
    return a


def _setup(tmp_path: Path, answers: list[dict]):
    pages = tmp_path / "pages"
    (pages / "tilt").mkdir(parents=True)
    (pages / "tilt" / "1.json").write_text(json.dumps({"url": "https://example.com/sw520d", "content": PAGE}),
                                           encoding="utf-8")
    (tmp_path / "answers.json").write_text(json.dumps(answers), encoding="utf-8")
    catalog = load_catalog(learn=False)
    catalog.learned_path = tmp_path / "learned" / "components.json"
    return pages, catalog


def test_a_quoted_answer_is_learned_with_its_source(tmp_path):
    pages, catalog = _setup(tmp_path, [_answer()])
    progress = tmp_path / "progress.json"
    assert learn_part.learn(pages, tmp_path / "answers.json", catalog, progress) == 0
    part = catalog.components["sw520d_tilt"]
    assert [p.name for p in part.pins] == ["VCC", "GND", "OUT"]
    assert part.source.urls == ["https://example.com/sw520d"] and part.source.verified is False
    assert json.loads(catalog.learned_path.read_text(encoding="utf-8"))[0]["id"] == "sw520d_tilt"
    assert json.loads(progress.read_text(encoding="utf-8"))["SW-520D tilt switch module"]["status"] == "found"


def test_check_reports_without_writing(tmp_path):
    """Several sessions check their answers at once; only the one `learn` run afterwards writes the files."""
    pages, catalog = _setup(tmp_path, [_answer()])
    progress = tmp_path / "progress.json"
    assert learn_part.learn(pages, tmp_path / "answers.json", catalog, progress, write=False) == 0
    assert "sw520d_tilt" not in catalog.components
    assert not catalog.learned_path.exists() and not progress.exists()


def test_a_pin_no_page_names_is_not_learned(tmp_path):
    a = _answer()
    a["pins"].append({"name": "AO", "type": "analog_out", "required": False, "note": "", "source": 1,
                      "quote": "AO | Analog output"})
    pages, catalog = _setup(tmp_path, [a])
    progress = tmp_path / "progress.json"
    assert learn_part.learn(pages, tmp_path / "answers.json", catalog, progress) == 1
    assert "sw520d_tilt" not in catalog.components
    assert not catalog.learned_path.exists()


def test_learned_parts_in_the_repository_are_well_formed():
    """catalog/learned/components.json (read only): sourced, unverified until a person checks them, no board,
    no id of a curated part, and the facts the validators rely on."""
    from app.models import Component

    path = ROOT / "catalog" / "learned" / "components.json"
    if not path.exists():
        return
    curated = load_catalog(learn=False).components
    parts = [Component.model_validate(c) for c in json.loads(path.read_text(encoding="utf-8"))]
    assert len({p.id for p in parts}) == len(parts)
    for p in parts:
        types = {pin.type for pin in p.pins}
        assert p.id not in curated and p.category != "board", p.id
        assert p.source and p.source.urls and p.source.model, p.id
        assert p.pins and len({pin.name.lower() for pin in p.pins}) == len(p.pins), p.id
        assert "power_in" not in types or "ground" in types, p.id
        assert not types & {"i2c_sda", "i2c_scl"} or p.i2c_addresses, p.id


def test_page_text_keeps_table_cells_and_drops_scripts():
    text = learn_part.page_text("<html><head><title>x</title></head><body><script>var a=1</script>"
                                "<table><tr><td>VCC</td><td>3.3V</td></tr></table><p>GND &amp; ground</p></body>")
    assert "var a" not in text and "x" not in text.split()
    assert "| VCC | 3.3V" in text and "GND & ground" in text
