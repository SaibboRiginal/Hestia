"""The owner's pins, the real way to them, the opinion on a house, the pages still to read (dossier 2026-12-31 §8)."""
from __future__ import annotations

import json

import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import ui_api
from core import places_client, scout_settings
from domain import opinion as opinions
from domain.listing_key import listing_key

pytestmark = pytest.mark.unit
URL = "https://www.example.it/annunci/1"
HOME = {"id": "home", "name": "Home", "address": "Milan", "kind": "home"}


class FakeSettings:
    def __init__(self):
        self.values = {scout_settings.PLACES: [dict(HOME)], scout_settings.ROADS_ENABLED: False}
        self.ok = True
        self._defs = scout_settings.settings._defs

    def get(self, key, default=None):
        return self.values.get(key, self._defs.get(key, {}).get("default", default))

    def put(self, key, value, **_kw):
        if self.ok:
            self.values[key] = value
        return self.ok

    def took(self, key, value):
        self.values[key] = value


class FakeArchive:
    def __init__(self):
        self.record = {"entity_id": URL, "domain": "real_estate", "status": "active", "created_at": "2026-12-30T10:00:00+00:00",
                       "payload": {"url": URL, "title": "House 1", "price": 250000, "address": "Via Roma 3, Monza",
                                   "specs": {"surface_m2": 88}, "location": {"lat": 45.58, "lon": 9.27}}}

    def get_entity_records(self, **_kw):
        return [self.record]

    def upsert_entity(self, _body):
        return True


@pytest.fixture()
def world(monkeypatch):
    settings, asked, said = FakeSettings(), [], []
    monkeypatch.setattr(scout_settings, "settings", settings)
    monkeypatch.setattr(places_client, "_written", {"rows": None, "until": 0.0})
    monkeypatch.setattr(places_client, "_cache", {"for": None, "until": 0.0, "rows": {}})

    def hecate(method, path, *, query=None, body=None, timeout=10):
        asked.append((path, query or body))
        if path == "weather/places":
            return {"places": [{"id": "home", "name": "Home", "lat": 45.46, "lon": 9.19}]}
        if path == "maps/find":
            return {"status": "ok", "lat": 45.5, "lon": 9.2} if "nowhere" not in query["q"] else {"status": "not_found"}
        return {"complete": True, "places": [{"id": p["id"], "car": {"km": 12.4, "min": 21}, "foot": None} for p in body["places"]],
                "services": [{"kind": "supermarket", "name": "Shop", "lat": 45.581, "lon": 9.27, "car": None, "foot": {"km": 0.4, "min": 5}}]}

    monkeypatch.setattr(places_client, "hecate", hecate)

    def evaluate(_self, text):
        said.append(json.loads(text))
        return {"raw_response": 'Here: ```{"for": ["21 min from work"], "against": [], "opinion": "Go and see it."}```', "error": None}

    monkeypatch.setattr(ui_api.OpinionWriter, "evaluate", evaluate)
    app = FastAPI()
    app.include_router(ui_api.build_router(ui_api.ListingStore(FakeArchive(), "real_estate"), dict, dict))
    return TestClient(app), settings, asked, said


def test_a_pin_by_address_or_by_point_changed_and_taken_away(world):
    c, settings, asked, _ = world
    pins = c.post("/api/ui/pins", json={"name": "Gym", "icon": "🏋️", "address": "Via Verdi 1, Monza"}).json()["places"]
    assert [(p["name"], p["icon"], p["exact"]) for p in pins] == [("Home", "🏠", False), ("Gym", "🏋️", True)]
    pins = c.post("/api/ui/pins", json={"name": "Parents", "lat": 45.6, "lon": 9.3}).json()["places"]
    assert pins[-1]["icon"] == "📍" and len([a for a in asked if a[0] == "maps/find"]) == 1     # a point is not looked up
    pins = c.post("/api/ui/pins", json={"id": "gym", "name": "Pool", "icon": "🏊"}).json()["places"]
    assert (pins[1]["id"], pins[1]["name"], pins[1]["lat"]) == ("gym", "Pool", 45.5)
    assert [p["name"] for p in c.delete("/api/ui/pins/gym").json()["places"]] == ["Home", "Parents"]
    assert settings.values[scout_settings.PLACES][0] == HOME                                # Home as it was


def test_a_pin_that_cannot_be_is_said_and_nothing_changes(world):
    c, settings, _, _ = world
    assert c.post("/api/ui/pins", json={"name": "X", "address": "nowhere"}).status_code == 422
    assert c.post("/api/ui/pins", json={"name": "X"}).status_code == 422
    assert c.post("/api/ui/pins", json={"address": "Via Verdi 1"}).status_code == 422
    assert c.delete("/api/ui/pins/none").status_code == 404
    settings.ok = False
    assert c.post("/api/ui/pins", json={"name": "X", "lat": 1, "lon": 1}).status_code == 502
    assert settings.values[scout_settings.PLACES] == [HOME]


def test_no_position_leaves_until_the_owner_says_so(world):
    c, _, asked, _ = world
    path = f"/api/ui/listings/{listing_key(URL)}/roads"
    assert c.get(path).json() == {"state": "off"} and not asked
    c.get(f"/api/ui/listings/{listing_key(URL)}/opinion")
    assert not [a for a in asked if a[0] == "maps/around"]
    c.post("/api/ui/pins", json={"name": "Work", "lat": 45.5, "lon": 9.2})
    assert c.put("/api/ui/roads", json={"on": True}).json() == {"on": True}
    got = c.get(path).json()
    assert [(p["name"], p["car"]["min"]) for p in got["places"]] == [("Work", 21)]              # Home is only a town: no distance
    assert got["services"][0]["foot"]["min"] == 5
    assert "Work" not in json.dumps(asked[-1])                                                 # its position, not its name


def _said(c, path: str) -> dict:
    """The page asks again until the assistant has thought."""
    for _ in range(100):
        out = c.get(path).json()
        if out["state"] != "thinking":
            return out
        time.sleep(0.02)
    raise AssertionError("still thinking")


def test_an_opinion_that_fails_is_told_once_and_tried_again(world, monkeypatch):
    c, _, _, said = world
    good, path = ui_api.OpinionWriter.evaluate, f"/api/ui/listings/{listing_key(URL)}/opinion"
    monkeypatch.setattr(ui_api.OpinionWriter, "evaluate", lambda self, t: {"raw_response": "", "error": "busy"})
    assert _said(c, path) == {"state": "error"}
    monkeypatch.setattr(ui_api.OpinionWriter, "evaluate", good)
    assert _said(c, path)["state"] == "ok"


def test_the_opinion_is_kept_until_a_fact_changes(world):
    c, _, _, said = world
    path = f"/api/ui/listings/{listing_key(URL)}/opinion"
    assert _said(c, path) == {"state": "ok", "short": "", "for": [{"text": "21 min from work", "about": ""}], "against": [], "doubts": [], "ask": [], "opinion": "Go and see it.", "message": ""}
    c.get(path)
    assert len(said) == 1 and said[0]["price"] == 250000
    c.put("/api/ui/roads", json={"on": True})
    _said(c, path)
    assert len(said) == 2 and said[1]["ways"] == {"nearest supermarket": "5 min on foot"}


def test_what_is_not_an_opinion_is_not_shown():
    assert opinions.parse("no idea") is None and opinions.parse("{}") is None and opinions.parse('{"for": "x"}') is None


def test_pages_left_behind_are_read_when_atlas_is_back(monkeypatch):
    import main
    started = []
    monkeypatch.setattr(main.ui_store, "records", lambda: [{"payload": {"pending_steps": {"listing_content_enrichment": True}}}])
    monkeypatch.setattr(main, "scout_cycle", lambda req: started.append(req.trigger) or {"status": "started"})
    monkeypatch.setattr(main, "_atlas_answers", lambda: False)
    assert main.scout_unread_pages()["status"] == "atlas_away" and not started
    monkeypatch.setattr(main, "_atlas_answers", lambda: True)
    assert main.scout_unread_pages() == {"status": "started", "waiting": 1} and started == ["unread_pages"]


def test_a_house_read_by_an_older_reader_is_read_again_once():
    from worker import extractor
    old = {"url": URL, "pending_steps": {"listing_content_enrichment": False}}
    assert extractor.page_to_read(old) and not extractor.page_to_read({**old, "page_reader": extractor.PAGE_READER})
    assert not extractor.page_to_read({**old, "listing_status": "sold"})
