"""House hunt page (docs/work/2026-12-22-pages-redesign §3.7): a house next to what the owner looks for."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import ui_api
from core import scout_settings
from domain.listing_key import listing_key
from domain.wish import Wish, facts_of, ground_floor, has_all, judge
from worker.runner import with_history

pytestmark = pytest.mark.unit

WISH = Wish(towns=("Monza",), price_max=270000, rooms_min=3, must=("balcony", "upstairs"))
NOW = datetime.now(timezone.utc)


def _house(n: int, **over) -> dict:
    specs = {"surface_m2": 88, "rooms": 3, "floor": "2", "balcony_or_terrace": True, **over.pop("specs", {})}
    url = f"https://www.example.it/annunci/{n}"
    return {"entity_id": url, "domain": "real_estate", "status": "active", "created_at": (NOW - timedelta(minutes=n)).isoformat(),
            "payload": {"url": url, "title": f"House {n}", "address": "Via Lecco 9, Monza", "price": 259000, "specs": specs, **over}}


def _states(payload: dict, wish: Wish = WISH) -> list[str]:
    return [c["state"] for c in judge(facts_of(payload), payload, wish)["checks"]]


def test_what_is_written_what_is_wrong_what_to_ask():
    good = _house(1)["payload"]
    assert _states(good) == ["yes"] * 5 and judge(facts_of(good), good, WISH)["fits"]
    dear = _house(2, price=300000)["payload"]
    assert not judge(facts_of(dear), dear, WISH)["fits"]
    silent = _house(3, specs={"balcony_or_terrace": False, "floor": None})["payload"]
    verdict = judge(facts_of(silent), silent, WISH)
    assert verdict["fits"] and [c["state"] for c in verdict["checks"]][-2:] == ["ask", "ask"]     # not said ≠ a fault
    ground = _house(4, specs={"floor": "T"})["payload"]
    assert _states(ground)[-1] == "no" and judge(facts_of(ground), ground, WISH)["fits"]          # orders, never hides
    assert not Wish() and judge(facts_of(dear), dear, Wish())["fits"]


def test_ground_floor_words():
    assert ground_floor("Piano terra") and ground_floor("T") and ground_floor("piano rialzato")
    assert ground_floor("Piano 3 con ascensore") is False and ground_floor(None) is None


def test_search_by_things():
    assert has_all({"garage_or_parking": True, "floor": "2"}, ["parking", "upstairs"])
    assert not has_all({"floor": "2"}, ["parking"])


def test_old_price_is_remembered_once():
    before = {"price": 265000}
    after = with_history(before, {"price": 259000})
    assert [p["price"] for p in after["price_history"]] == [265000]
    assert "price_history" not in with_history(after, {"price": 259000})
    assert "price_history" not in with_history({}, {"price": 259000})


class FakeArchive:
    def __init__(self, records):
        self.records = records

    def get_entity_records(self, **_kw):
        return self.records

    def upsert_entity(self, _body):
        return True


class FakeAgenda:
    def __init__(self):
        self.shown, self.cancelled = {}, []

    def show(self, key, title, at, **kw):
        self.shown[key] = (at, kw)
        return {"key": key}

    def cancel(self, key):
        self.cancelled.append(key)


@pytest.fixture
def page(monkeypatch):
    houses = [_house(1), _house(2, price=300000), _house(3, specs={"balcony_or_terrace": False}),
              _house(4, price=200000, price_history=[{"at": NOW.isoformat(), "price": 210000}])]
    monkeypatch.setattr(ui_api, "saved_places", lambda: [{"name": "Work", "kind": "work", "lat": 45.58, "lon": 9.27}])
    monkeypatch.setattr(scout_settings, "wish", lambda: WISH)
    agenda, app = FakeAgenda(), FastAPI()
    app.include_router(ui_api.build_router(ui_api.ListingStore(FakeArchive(houses), "real_estate"), dict, dict, agenda))
    return TestClient(app), agenda


def test_the_right_ones_first_the_others_apart(page):
    c, _ = page
    assert [i["title"] for i in c.get("/api/ui/listings").json()["items"]] == ["House 1", "House 4", "House 3"]
    apart = c.get("/api/ui/listings", params={"flag": "outside"}).json()["items"]
    assert [i["title"] for i in apart] == ["House 2"] and apart[0]["note"]["tone"] == "danger"
    o = c.get("/api/ui/overview").json()
    assert (o["todo"], o["just_right"], o["outside"], o["wish"]["price_max"]) == (3, 2, 1, 270000)


def test_one_house_says_price_and_questions(page):
    c, _ = page
    d = c.get(f"/api/ui/listings/{listing_key('https://www.example.it/annunci/4')}").json()
    assert d["was"]["price"] == 210000 and d["area"]["count"] == 4 and d["ask"] and d["title"] in d["message"]
    assert not any(k.startswith("_") for k in d)


def test_visit_goes_in_the_calendar_and_away(page):
    c, agenda = page
    key = listing_key("https://www.example.it/annunci/1")
    assert c.post(f"/api/ui/listings/{key}/visit", json={"at": "2027-01-05T18:00:00+01:00"}).json()["visit_at"]
    assert agenda.shown[f"scout.visit.{key}"][1]["params"]["calendar"]["timed"]
    assert c.get("/api/ui/listings", params={"flag": "visit"}).json()["total"] == 1
    assert c.delete(f"/api/ui/listings/{key}/visit").json()["visit_at"] == "" and agenda.cancelled


def test_wish_is_saved_in_the_settings(page, monkeypatch):
    c, _ = page
    saved = {}
    monkeypatch.setattr(scout_settings.settings, "put", lambda key, value, **_kw: saved.update({key: value}) or True)
    out = c.put("/api/ui/wish", json={"price_max": 320000, "must": ["parking", "nonsense"], "rooms_min": 3}).json()
    assert saved == {"scout.wish.price_max": 320000, "scout.wish.must": ["parking"]}       # only what changed
    assert out["wish"]["price_max"] == 320000 and out["outside"] == 0
