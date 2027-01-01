"""The page of one house: each fact once, prices among similar homes, what the listing contradicts
(docs/work/2026-12-31-all-listing-data §8). Invented data."""
from __future__ import annotations

import pytest

import ui_api
from domain import opinion
from domain.kinds import alike, kind_of, not_shown_yet

pytestmark = pytest.mark.unit


def _record(key: str, title: str, price: int, m2: int, lines: list[str], **more) -> dict:
    return {"canonical_key": key, "payload": {"url": f"https://example.org/{key}", "title": title, "price": price,
            "address": "Via Uno, Salò", "specs": {"surface_m2": m2, **more.pop("specs", {})}, "additional_features": lines, **more}}


def _views(*records: dict) -> list[dict]:
    return [ui_api.detail_view(r) for r in records]


def test_a_ruin_is_not_a_bargain_beside_the_flats():
    ruin, flat = _views(_record("a", "Casale/cascina in vendita", 100000, 500, ["Da ristrutturare"]),
                        _record("b", "Trilocale in vendita", 200000, 100, ["Buono stato"]))
    assert kind_of("Casale/cascina in vendita") == "house" and kind_of("Trilocale in vendita") == "flat"
    assert not alike(ruin, flat) and alike(flat, {**flat, "surface_m2": 110})


def test_a_line_said_by_a_field_is_not_said_again():
    view = {"land_m2": 10200, "rooms": 3, "bathrooms": 2, "surface_m2": 500, "property_state": "Buono stato", "year_built": 1900,
            "heating": "Senza riscaldamento", "property_type": "Casale/cascina", "lift": None, "floor": ""}
    lines = ["Casale/cascina", "500 m² commerciali", "3 locali", "2 bagni", "Terreno di 10.200 m²", "Buono stato", "Costruito nel 1900",
             "Senza riscaldamento", "Cantina", "Camino"]
    assert not_shown_yet(lines, view) == ["Cantina", "Camino"]


def test_a_farmhouse_is_not_asked_about_lift_and_fees_and_its_two_lands_are_told():
    view = _views(_record("a", "Casale/cascina in vendita", 100000, 500, [], specs={"land_m2": 10200},
                          summary="Rustico di 500 mq. Attorno un terreno agricolo di ben 5.500 mq, perfetto per un orto."))[0]
    assert opinion.land_doubt(view) == (10200, 5500)
    assert opinion.land_doubt({**view, "land_m2": 5400}) is None
    said = ui_api.advice({**view, "checks": [], "area": None})
    assert any("10.200" in p["text"] and "5.500" in p["text"] for p in said["points"])
    assert "ascensore" not in said["message"] and "condominio" not in said["message"]
