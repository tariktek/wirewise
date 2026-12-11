"""The parts designer's catalog: the parts that fit the request in full, every other part by name."""

import json

import pytest

from app.catalog import FOCUS_PARTS, load_catalog
from app.models import Component, PartSource


@pytest.fixture()
def catalog():
    return load_catalog(learn=False)


def full_ids(summary: str) -> set[str]:
    return {d["id"] for d in json.loads(summary.split("\n\nMore catalog parts")[0])}


def test_without_focus_every_part_is_in_full(catalog):
    assert full_ids(catalog.prompt_summary()) == set(catalog.components)


@pytest.mark.parametrize("request_text,part", [
    ("Sera için toprak nemi ölçüp pompayı çalıştıran sulama", "soil_moisture_cap"),
    ("Mutfakta gaz kaçağını algılayan alarm", "mq2"),
    ("A parking sensor that beeps faster as the car gets closer", "hc_sr04"),
    ("GPS'li quadcopter drone", "esc_30a_blheli"),
    ("Kalp atışını ve oksijeni ölçen bileklik", "max30102"),
])
def test_the_part_the_request_needs_is_in_full(catalog, request_text, part):
    assert part in full_ids(catalog.prompt_summary(request_text))


def test_boards_and_curated_helpers_are_always_in_full(catalog):
    ids = full_ids(catalog.prompt_summary("xyz"))
    for c in catalog.components.values():
        if c.category in ("board", "power", "passive_helper", "ic"):
            assert c.id in ids, c.id


def test_no_part_is_hidden_and_the_rest_is_one_line_each(catalog):
    summary = catalog.prompt_summary("Sera için toprak nemi")
    full = full_ids(summary)
    lines = summary.split("\n\nMore catalog parts")[1].splitlines()[1:]
    rest = {line.split(":")[0] for line in lines}
    assert full | rest == set(catalog.components) and not full & rest
    assert len(summary) < len(catalog.prompt_summary())


def test_focus_size_is_bounded_as_the_catalog_grows(catalog):
    for k in range(600):  # a big learned catalog
        catalog.components[f"part_{k}"] = Component(
            id=f"part_{k}", name=f"Widget sensor model W{k}", category="sensor", price_tier="low",
            interfaces=["i2c"], supply_v=[3.3, 5.0], typ_current_ma=5, notes="A learned part like the real ones: " * 12,
            source=PartSource(request="x", urls=["u"], learned_at="2026-12-11"))
    always = sum(1 for c in catalog.components.values()
                 if c.category in ("board", "power", "passive_helper", "ic") and (c.category == "board" or c.source is None))
    assert len(catalog.focus_ids("widget sensor")) <= always + FOCUS_PARTS
    assert len(catalog.prompt_summary("widget sensor")) < len(catalog.prompt_summary()) / 3


def test_a_newly_learned_part_is_found(catalog):
    catalog.prompt_summary("anything")  # builds the index
    comp = Component(id="zz_flux_sensor", name="FLX3000 fluxgate magnetometer breakout", category="sensor",
                     price_tier="low", source=PartSource(request="x", urls=["u"], learned_at="2026-12-11"))
    catalog.components[comp.id] = comp
    assert comp.id in catalog.focus_ids("fluxgate magnetometer")
