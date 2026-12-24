"""The wardrobe on the home and on the path of the day (docs/work/2026-12-24-day-in-one-tap)."""
from datetime import timedelta

import pytest

from app.core.day import WardrobeDay

from .test_wardrobe import _basics, wd  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


def test_nothing_to_wear_is_no_step(wd):  # noqa: F811
    day = WardrobeDay(wd, "/api/wardrobe")
    assert day.steps(wd.today()) == [] and day.tile()["done"] is False


def test_an_idea_becomes_done_and_can_be_taken_back(wd):  # noqa: F811
    tee, jeans, sneak, coat = _basics(wd)
    day = WardrobeDay(wd, "/api/wardrobe")
    assert [s["state"] for s in day.steps(wd.today())] == ["open"]
    w = wd.mark_worn({"piece_ids": [tee["id"], jeans["id"], sneak["id"], coat["id"]]})
    s = day.steps(wd.today())[0]
    assert s["state"] == "done" and s["undo"]["path"].startswith("/api/wardrobe/wears/") and day.tile()["done"]
    assert w and day.worn(wd.today())["outfit_name"] == ""
    assert day.steps(wd.today() - timedelta(days=1)) == []


def test_ideas_are_asked_again_only_when_something_changed(wd, monkeypatch):  # noqa: F811
    tee, *_ = _basics(wd)
    day, asked, real = WardrobeDay(wd, "/api/wardrobe"), [], wd.suggest
    monkeypatch.setattr(wd, "suggest", lambda *a, **k: asked.append(1) or real(*a, **k))
    day.ideas(), day.ideas()
    assert len(asked) == 1
    wd.save_piece({"name": "Maglione", "category": "sweater", "colors": ["grey"]})
    day.ideas()
    assert len(asked) == 2


def test_degrees():
    assert WardrobeDay.degrees(None) == "" and WardrobeDay.degrees({"temp_c": 7.2, "min_c": 2}) .startswith("2-7 ")
