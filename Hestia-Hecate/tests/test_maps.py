"""Maps provider: roads along the streets, services nearby, answers kept (no network)."""
from __future__ import annotations

import json

import pytest
import requests

from providers.maps import MapsService

pytestmark = pytest.mark.unit
HOUSE, WORK = (45.4642, 9.19), {"id": "work", "name": "Secret office", "lat": 45.580049, "lon": 9.270049}


class FakeHttp:
    def __init__(self, down=()):
        self.calls, self.down = [], down

    def request(self, method, url, **kw):
        self.calls.append((url, kw))
        if any(d in url for d in self.down):
            raise requests.ConnectionError("down")
        if "overpass" in url:
            data = {"elements": [
                {"lat": 45.465, "lon": 9.191, "tags": {"shop": "supermarket", "name": "Near by air"}},
                {"center": {"lat": 45.468, "lon": 9.19}, "tags": {"shop": "supermarket", "name": "Near by road"}},
                {"lat": 45.6, "lon": 9.4, "tags": {"shop": "supermarket", "name": "Far"}},
                {"lat": 45.466, "lon": 9.19, "tags": {"amenity": "pharmacy", "name": "Pharmacy"}}]}
        elif "nominatim" in url:
            data = [{"lat": "45.1", "lon": "9.2", "display_name": "Example street 1"}]
        else:
            points = url.rsplit("/", 1)[1].split(";")[1:]
            seconds = [None if p.startswith("0.0,") else 1500 if p == "9.191,45.465" else 300 for p in points]
            data = {"code": "Ok", "durations": [[0, *seconds]], "distances": [[0, *[s and s * 2 for s in seconds]]]}
        return type("R", (), {"status_code": 200, "json": lambda self: data})()


@pytest.fixture()
def world(tmp_path):
    http, waits = FakeHttp(), []
    return MapsService(tmp_path / "maps.json", http=http, clock=lambda: 1000.0, sleep=waits.append), http, waits, tmp_path


def test_the_nearest_is_the_one_nearest_along_the_streets(world):
    maps, http, waits, _ = world
    out = maps.around(*HOUSE, [WORK])
    assert out["complete"] and out["places"][0]["car"] == {"km": 0.6, "min": 5} and out["places"][0]["id"] == "work"
    assert [(s["kind"], s["name"]) for s in out["services"]] == [("supermarket", "Near by road"), ("pharmacy", "Pharmacy")]
    assert len(http.calls) == 3 and len(waits) >= 2             # one by one, with a pause


def test_no_name_leaves_and_the_owners_places_are_rounded(world):
    maps, http, _, _ = world
    maps.around(*HOUSE, [WORK])
    sent = json.dumps([[u, str(k)] for u, k in http.calls])
    assert "Secret" not in sent and "45.580049" not in sent and "9.27,45.58" in sent


def test_answers_are_kept_also_after_a_restart(world):
    maps, http, _, folder = world
    first = maps.around(*HOUSE, [WORK])
    again = MapsService(folder / "maps.json", http=http, clock=lambda: 2000.0, sleep=lambda _s: None)
    assert again.around(*HOUSE, [WORK]) == first and len(http.calls) == 3


def test_a_service_away_is_said_and_asked_again(world):
    maps, http, _, _ = world
    http.down = ("routed-foot",)
    out = maps.around(*HOUSE, [WORK])
    assert out["complete"] is False and out["places"][0]["foot"] is None and out["places"][0]["car"]
    http.down = ()
    assert maps.around(*HOUSE, [WORK])["places"][0]["foot"]


def test_no_road_is_not_a_number(world):
    assert world[0].around(*HOUSE, [{"id": "x", "lat": 0.0, "lon": 0.0}])["places"][0]["car"] is None


def test_an_address_becomes_a_position(world):
    maps, _, _, _ = world
    assert maps.find(" Example  street 1 ")["lat"] == 45.1 and maps.find("") is None
