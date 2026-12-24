"""Faults found by the three review rounds before 1.1.0 (docs/work/2026-12-23-three-review-rounds)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from app.core import adapt, domain, importer, progression
from app.core.service import Conflict
from app.core.signals import low_checkins
from app.core.store import Store, StoreUnavailable
from tests.test_activities import env  # noqa: F401  (fixture)
from tests.test_hercules import _program, _template, _view, hc  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


def test_a_plan_on_words_is_refused_and_a_moment_is_kept_in_utc():
    for kind, body in (("plan", {"date": "in 3 giorni"}), ("session", {"started_at": "ieri sera!"}),
                       ("template", {"name": "A", "items": ["bench"]}), ("activity", {"kind": "run", "date": "domenica"})):
        with pytest.raises(domain.Invalid):
            domain.normalize(kind, body)
    assert domain.normalize("session", {"started_at": "2026-12-24T01:00:00+01:00"})["started_at"].startswith("2026-12-24T00:00")


def test_the_new_weight_starts_from_the_one_really_used(hc):
    from app.core import catalog
    ex = catalog.exercise_id("bench_press")
    t = _template(hc)
    s = hc.start_session(t["id"])
    for _ in range(3):
        hc.log_set(s["id"], {"session_exercise_id": s["blocks"][0]["id"], "weight_kg": 81.25, "reps": 8})
    hc.finish_session(s["id"])
    sug = next(i for i in hc.template_detail(t["id"])["items"] if i["exercise_id"] == ex)["suggestion"]
    assert sug["sets"][0]["weight_kg"] == 83.75                       # it used to say «+2.5 kg» and ask 85


def test_a_light_weight_never_becomes_nothing():
    ex = {"planned": [{"weight_kg": 1.0}]}
    adapt._scale(ex, 10, 2.0)
    assert ex["planned"][0]["weight_kg"] == 0.9
    assert progression.plates(60, 20, [0, 20])["per_side"] == [20]    # a zero among the plates never ends


def test_pain_and_equipment_in_the_owners_words():
    assert adapt.resolve_equipment(["Bilanciere", "cable"]) == {"barbell", "cable"}
    assert adapt.unknown_areas(["ginocchio", "gambe", "mignolo"]) == ["mignolo"]
    assert (adapt.muscle_key("petto"), adapt.muscle_key("gambe"), adapt.muscle_key("boh")) == ("chest", "legs", "")


def test_nothing_understood_leaves_no_empty_workout(hc):
    out = hc.log_sets_text(None, "blablabla 80x8")
    assert out["logged"] == 0 and out["unknown"] and hc.active_session() is None


def test_unskip_gives_back_the_workout_moved_there(hc):
    _program(hc, {3: "Pull"})
    hc.postpone(hc.today().isoformat(), (hc.today() + timedelta(days=3)).isoformat())
    assert _view(hc)["name"] == "Pull"
    hc.skip_day()
    assert _view(hc)["status"] == "skipped"
    hc.unskip_day()
    assert _view(hc)["name"] == "Pull"
    hc.unskip_day()                                                   # nothing skipped: the move is not touched
    assert _view(hc)["name"] == "Pull"


def test_on_a_rest_day_the_workout_that_moves_leaves_its_own_day(hc):
    _program(hc, {2: "Push"})
    hc.postpone(hc.today().isoformat())
    assert _view(hc)["name"] == "Push" and _view(hc, 2)["status"] == "rest"


def test_the_watch_sending_the_day_again_is_one_low_day(hc):
    for score in (10, 12, 14):
        hc.checkin_from_wearable({"date": hc.today().isoformat(), "sleep": {"score": 30}, "body_battery": {"morning": score}})
    assert len(hc.store.items("checkin")) == 1 and len(low_checkins(hc, hc.today())) == 1


def test_an_adaptation_applied_once_never_touches_a_finished_workout(hc):
    _template(hc)
    a = hc.adapt_today({"energy": 2})
    d = hc.apply_adaptation(a["adaptation_id"])
    hc.finish_session(d["id"])
    with pytest.raises(Conflict):
        hc.apply_adaptation(a["adaptation_id"])
    with pytest.raises(LookupError):
        hc.apply_adaptation("")


def test_one_unreadable_row_never_blocks_the_phone(hc):
    out = hc.sync("d", 0, [{"op_id": "1", "kind": "template", "id": "a", "fields": {"name": "A", "items": "x"}}, "junk",
                           {"op_id": "2", "kind": "measurement", "id": "b", "updated_at": "now",
                            "fields": {"kind": "bodyweight", "value": 80, "taken_at": "2026-12-24T08:00:00Z"}}])
    assert [r["op_id"] for r in out["rejected"]] == ["1"] and out["applied"] == ["2"]


def test_an_archive_never_read_is_not_an_empty_one():
    class Down:
        calls = 0

        def ok(self, *_a, **_k):
            self.calls += 1
            raise RuntimeError("down")
    hub = Down()
    store = Store(hub)
    for _ in range(3):
        with pytest.raises(StoreUnavailable):
            store.refresh()
    assert hub.calls == 1                                            # and the next pages do not wait for it again


def test_files_of_the_apps_in_pounds_and_with_the_new_columns():
    from datetime import timezone
    strong = ("Date;Workout Name;Duration (sec);Exercise Name;Set Order;Weight (lbs);Reps;RPE;Distance (meters);Seconds\n"
              "2026-01-10 18:00:00;Push;3600;Bench Press (Barbell);1;100;8;;;\n"
              "2026-01-10 18:00:00;Push;3600;Bench Press (Barbell);Rest Timer;;;;;90\n")
    w = importer.parse(strong, timezone.utc)["workouts"][0]
    assert w["exercises"]["Bench Press (Barbell)"] == [{**w["exercises"]["Bench Press (Barbell)"][0], "weight_kg": 45.36, "reps": 8}]
    assert (w["ended_at"] - w["started_at"]) == timedelta(hours=1)
    hevy = "title,start_time,end_time,exercise_title,weight_lbs,reps,distance_miles\nPull,2026-01-10 18:00:00,,Row,50,8,5.012\n"
    st = importer.parse(hevy, timezone.utc)["workouts"][0]["exercises"]["Row"][0]
    assert st["weight_kg"] == 22.68 and st["distance_m"] == 8066


def test_answers_pressed_twice_and_words_instead_of_a_time(env):  # noqa: F811
    h, _, _, a = env
    p = a.propose("run", times=2, week="next")
    with pytest.raises(domain.Invalid):
        a.confirm(p["plan_id"], ["giovedì sera presto"])
    assert h.store.data("activity_plan", p["plan_id"])["status"] == "proposed"     # nothing was thrown away
    a.confirm(p["plan_id"], ["1", "1"])
    a.confirm(p["plan_id"], ["1"])
    slots = [s for s in h.store.data("activity_plan", p["plan_id"])["slots"] if s["status"] == "planned"]
    assert len(slots) == 1
    a.slot_done(p["plan_id"], slots[0]["id"])
    a.slot_missed(p["plan_id"], slots[0]["id"])
    assert a.logs() == []
    a.slot_moved(p["plan_id"], slots[0]["id"], "2027-01-05T10:00")
    a.slot_moved(p["plan_id"], slots[0]["id"], "2027-01-06T10:00")
    assert sum(1 for s in h.store.data("activity_plan", p["plan_id"])["slots"] if s["status"] == "planned") == 1


def test_a_hub_that_does_not_answer_is_the_modules_own_error(monkeypatch):
    import requests
    from app.core.hub import Hub, HubError
    hub = Hub("http://hub/api")

    def gone(*a, **k):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(hub._session, "post", gone)
    with pytest.raises(HubError) as err:
        hub.ok("archive", "GET", "api/x")
    assert err.value.status == 503
