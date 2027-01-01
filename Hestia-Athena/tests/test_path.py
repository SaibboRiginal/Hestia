"""The path of the day (docs/work/2026-12-24-day-in-one-tap): one line of time, the past only with what was done."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta

import pytest
from hestia_common.day_steps import call, step
from hestia_common import tiles

from core import path as path_
from core.recap import RecapComposer
from core.today import TodayView
from .test_recap import FakeHub, _Resp

pytestmark = pytest.mark.unit
TZ = timezone(timedelta(hours=1))
MORNING, NIGHT = datetime(2026, 12, 24, 8, tzinfo=TZ), datetime(2026, 12, 24, 21, 30, tzinfo=TZ)
FACE = step("face", "Viso", slot="morning", rank=10, do=call("POST", "/api/selfcare/x"), undo=call("DELETE", "/api/selfcare/x"))
WEAR = step("wear", "Vestirsi", slot="morning", rank=20, page="today")
GYM = step("workout", "Allenamento", slot="evening", rank=40, need="workout", page="done",
           skip=call("POST", "/api/hercules/days/skip", back=call("DELETE", "/api/hercules/days/skip")))


def _event(at, title, **kw):
    return {"ref": title, "at": f"2026-12-24T{at}:00+01:00", "title": title, "kind": "event", "module": "chronos", "state": "later", **kw}


def _answers():
    return [{"module": "wardrobe", "steps": [dict(WEAR)]}, {"module": "hygieia", "steps": [dict(FACE)]}, {"module": "hercules", "steps": [dict(GYM)]}]


def test_the_face_comes_before_the_clothes_and_everything_is_on_one_line():
    out = path_.lay([_event("11:00", "Visita casa")], _answers(), now=MORNING)
    assert [i["title"] for i in out] == ["Viso", "Vestirsi", "Visita casa", "Allenamento"]


def test_the_plan_gives_the_hour_and_is_not_said_twice():
    plan = _event("18:30", "Push A", kind="plan", module="hercules", need_id="workout.1")
    out = path_.lay([plan], _answers(), now=MORNING)
    gym = [i for i in out if i["module"] == "hercules"]
    assert len(gym) == 1 and gym[0]["at"][11:16] == "18:30"


def test_what_was_not_done_leaves_without_a_trace():
    done = {**FACE, "state": "done", "at": "2026-12-24T07:10:00+00:00"}
    answers = [{"module": "wardrobe", "steps": [dict(WEAR)]}, {"module": "hygieia", "steps": [done]}]
    out = path_.lay([_event("18:30", "Push A", kind="plan", module="plutus", state="past")], answers, now=NIGHT)
    assert [(i["title"], i["state"], i["at"][11:16]) for i in out] == [("Viso", "done", "08:10")]


def test_words_find_a_step():
    items = path_.lay([], _answers(), now=MORNING)
    assert path_.find(items, "hygieia:face")["title"] == "Viso" and path_.find(items, "allenamento")["module"] == "hercules"
    assert path_.find(items, "dentista") is None and path_.find(items, "") is None


class PathHub(FakeHub):
    """Modules with steps; remembers the calls that change something."""

    def __init__(self, status=200):
        super().__init__({}, services=[{"name": a["module"], "status": "online", "capabilities": {"day_endpoint": "/api/module/day"}} for a in _answers()])
        self.did, self.status = [], status

    def post(self, url, json=None, timeout=None):
        service, path = url.split("/route/", 1)[1].split("/", 1)
        if path.startswith("api/module/day"):
            return _Resp({"status_code": 200, "payload": next(a for a in _answers() if a["module"] == service)})
        if service == "chronos":
            return _Resp({"status_code": 200, "payload": {"items": []}})
        self.did.append((json["method"], path))
        return _Resp({"status_code": self.status, "payload": {"detail": "no"} if self.status >= 400 else {}})


def _today(hub, now=MORNING):
    return TodayView(RecapComposer("http://hub/api", session=hub, now=lambda: now), now=lambda: now)


def test_do_a_step():
    hub = PathHub()
    out = _today(hub).act("do", "hygieia:face")
    assert out["done"] and out["day"]["timeline"] and hub.did == [("POST", "api/selfcare/x")]
    assert _today(PathHub(status=409)).act("do", "hygieia:face") == {"done": False, "error": "no"}


def test_a_step_that_needs_a_choice_opens_its_page():
    out = _today(PathHub()).act("do", "wardrobe:wear")
    assert out["done"] is False and out["open"] == {"module": "wardrobe", "page": "today"}


def test_not_today_and_back():
    view = _today(PathHub())
    out = view.act("skip", "wardrobe:wear")
    assert out["can_undo"] and "wardrobe:wear" not in {i["ref"] for i in out["day"]["timeline"]} and view.kept()["steps"] == ["wardrobe:wear"]
    assert "wardrobe:wear" in {i["ref"] for i in view.act("undo", "wardrobe:wear")["day"]["timeline"]}


def test_not_today_of_the_module_is_taken_back_by_the_module():
    hub = PathHub()
    view = _today(hub)
    assert view.act("skip", "hercules:workout")["can_undo"]
    assert view.act("undo", "hercules:workout")["done"]
    assert hub.did == [("POST", "api/hercules/days/skip"), ("DELETE", "api/hercules/days/skip")]


def test_what_he_does_not_want_today_survives_a_restart_but_not_the_night():
    view = _today(PathHub())
    view.take_kept({"day": "2026-12-24", "steps": ["wardrobe:wear"]})
    assert "wardrobe:wear" not in {i["ref"] for i in view.view()["timeline"]}
    view = _today(PathHub())
    view.take_kept({"day": "2026-12-23", "steps": ["wardrobe:wear"]})
    assert "wardrobe:wear" in {i["ref"] for i in view.view()["timeline"]}


def test_cards_and_steps_keep_their_contract():
    card = tiles.tile("steps", value="2 of 4", figure=tiles.ring(2, 4))
    assert card["figure"] == {"kind": "ring", "at": 2, "of": 4} and card["keep"] and card["updated_at"]
    assert tiles.dots(3, 2)["of"] == 3 and tiles.dots(1, 12)["kind"] == "ring"
    for bad in ({"slot": "noon"}, {"state": "missed"}):
        with pytest.raises(ValueError):
            step("x", "X", **bad)


def test_a_skip_that_arrives_late_does_nothing_and_does_not_complain():
    view = _today(PathHub(), now=NIGHT)
    assert view.act("skip", "wardrobe:wear", "2026-12-24")["done"] and view.kept()["steps"] == []      # its hour went by
    assert view.act("skip", "hercules:workout", "2026-12-23")["done"]                                   # it was about yesterday
    assert "hercules:workout" in {i["ref"] for i in view.view()["timeline"]}


def test_what_can_be_done_now_comes_before_what_has_a_later_hour():
    """docs/work/2027-01-01-day-food-training §3.5: the houses stood after the appointment of the evening."""
    houses = {"module": "scout", "steps": [step("new", "Guardare le case", slot="any", rank=70)]}
    dinner = {"module": "demeter", "steps": [step("meal:dinner", "Cena", slot="evening", rank=120), step("meal:lunch", "Pranzo", slot="midday", rank=30)]}
    face = {"module": "hygieia", "steps": [step("night", "Viso, sera", slot="evening", rank=210)]}
    now = datetime(2026, 12, 24, 10, 14, tzinfo=TZ)
    out = path_.lay([_event("18:00", "Dentista"), _event("08:00", "Push A", kind="plan", module="hercules", need_id="workout.1")],
                    [*_answers(), houses, dinner, face], now=now)
    assert [i["title"] for i in out] == ["Viso", "Vestirsi", "Guardare le case", "Pranzo", "Dentista", "Allenamento", "Cena", "Viso, sera"]
    assert next(i for i in out if i["title"] == "Allenamento")["at"] is None        # the 8:00 of the plan is over, the workout is not
    assert [i["title"] for i in path_.ordered(out)] == [i["title"] for i in out]
