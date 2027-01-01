"""«How did it go?» (docs/work/2026-12-24-day-in-one-tap): a workout of the gym's app written down in three taps."""
from datetime import datetime, timedelta

import pytest

from app.core import domain
from app.core.activities import Activities
from app.core.after import After

from .test_activities import FakeAgenda, FakeHub
from .test_hercules import _template, hc  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit
API = "/api/hercules"


@pytest.fixture
def env(hc):  # noqa: F811
    t = _template(hc)
    return hc, After(hc, Activities(hc, FakeHub(hc.today()), FakeAgenda(), api=API), API), t


def _weekly(hc, t, weekday):
    hc.save("program", {"name": "Settimana", "mode": "weekly", "active": True, "days": [{"weekday": weekday, "template_id": t["id"]}]})


def _sets(hc, sid):
    return [s for s in hc.store.items("set") if s["session_id"] == sid]


def test_all_the_same_repeats_the_last_time_and_is_saved_once(env):
    hc, after, t = env
    first = after.save({"id": "dev-1", "template_id": t["id"], "changes": "panca 82,5", "effort": "right"})
    assert first["saved"] and not first["unknown"] and first["effort"] == "right"
    assert {s["weight_kg"] for s in _sets(hc, "dev-1")} == {82.5, 100}
    assert after.save({"id": "dev-1", "template_id": t["id"]})["already"] and len(_sets(hc, "dev-1")) == 6
    after.save({"id": "dev-2", "template_id": t["id"]})
    assert {s["weight_kg"] for s in _sets(hc, "dev-2")} == {82.5, 100}      # «the same» = the last time, not the plan


def test_changes_in_his_words(env):
    _, after, t = env
    rows = after.last_sets(t)
    assert after.changes("panca 4x10, squat +5, il resto uguale", rows) == []
    assert [s["reps"] for s in rows[0]["sets"]] == [10] * 4 and rows[0]["sets"][0]["weight_kg"] == 80
    assert {s["weight_kg"] for s in rows[1]["sets"]} == {105}
    assert after.changes("canottaggio 40", rows) == ["canottaggio 40"]


def test_the_time_it_was_really_done(env):
    hc, after, t = env
    at = datetime.now(hc.tz) - timedelta(days=2, hours=1)
    after.save({"id": "late", "template_id": t["id"], "at": at.isoformat(), "minutes": 30})
    done = after.steps(at.date())
    assert [s["id"] for s in done] == ["done:late"] and done[0]["state"] == "done"
    with pytest.raises(domain.Invalid):
        after.save({"template_id": t["id"], "date": (hc.today() + timedelta(days=1)).isoformat()})


def test_exercises_done_yesterday_without_a_plan(env):
    """«yesterday I did bench 4x8 with 60»: it was written on today, in a workout left open (real run, 2027-01-01)."""
    hc, after, _ = env
    day = hc.today() - timedelta(days=1)
    out = after.sets_done("panca piana 60x8x4", day.isoformat())
    assert out["logged"] == 4 and out["date"] == day.isoformat() and not hc.active_session()
    assert after.sets_done("squat 80x5", day.isoformat())["session_id"] == out["session_id"]
    assert [s["id"] for s in after.steps(day)] == [f"done:{out['session_id']}"]
    assert len(_sets(hc, out["session_id"])) == 5 and after._done_on(hc.today()) == []
    assert not after.sets_done("bla bla", day.isoformat())["saved"]
    with pytest.raises(domain.Invalid):
        after.sets_done("panca piana 60x8", (hc.today() + timedelta(days=1)).isoformat())


def test_an_activity_is_written_once_and_taken_back(env):
    hc, after, _ = env
    a = after.save({"id": "x", "kind": "stretch", "minutes": 15})
    assert a["saved"] and after.save({"id": "x", "kind": "stretch", "minutes": 15})["already"]
    assert len(after.a.logs(hc.today(), hc.today())) == 1
    after.undo(a["id"])
    assert after.a.logs(hc.today(), hc.today()) == []


def test_the_day_suggests_today_and_never_reproaches_yesterday(env):
    hc, after, t = env
    today = hc.today()
    _weekly(hc, t, today.weekday())
    step = next(s for s in after.steps(today) if s["id"] == "workout")
    assert step["state"] == "open" and step["skip"]["method"] == "POST" and step["skip"]["back"]["method"] == "DELETE"
    assert after.steps(today - timedelta(days=7)) == []
    hc.skip_day(today.isoformat())
    assert after.steps(today) == []


def test_the_week_page_leaves_an_empty_day_empty(env):
    hc, _, t = env
    yesterday = hc.today() - timedelta(days=1)
    _weekly(hc, t, yesterday.weekday())
    assert "missed" not in str(hc.week_view()) and not hc.summary().get("missed_7d")


def test_a_plan_read_from_a_picture_is_looked_at_before_it_is_saved(env):
    hc, after, _ = env
    before = len(hc.templates())
    got = after.understood({"name": "Lunedì", "exercises": [{"name": "Panca", "sets": 4, "reps": 8, "weight_kg": 60}, {"name": ""}, "x"]})
    assert len(got["exercises"]) == 1 and got["exercises"][0]["sets"] == 4 and len(hc.templates()) == before
    after.save_plan(got)
    assert len(hc.templates()) == before + 1
    assert after.understood(None)["exercises"] == []


def test_tile_counts_the_week(env):
    _, after, t = env
    assert after.tile()["done"] is False
    after.save({"template_id": t["id"]})
    card = after.tile()
    assert card["done"] is True and card["value"] == "1"


def test_a_set_logged_wrong_is_corrected_not_added(env):
    """«the second one was 7 reps»: it was logged as one more set (real run, 2027-01-01)."""
    hc, _, _ = env
    sid = hc.log_sets_text(None, "panca piana 50x10, 60x8, 60x8; squat 80x5")["session_id"]
    out = hc.fix_set("panca piana", 2, reps=7)
    assert out["sets_now"][0]["sets"] == ["50x10", "60x7", "60x8"] and len(_sets(hc, sid)) == 4
    assert hc.fix_set("panca piana", remove=True)["sets_now"][0]["sets"] == ["50x10", "60x7"]
    hc.finish_session(sid)
    assert hc.fix_set(number=1, weight=82.5)["sets_now"][1]["sets"] == ["82.5x5"]
    with pytest.raises(Exception):
        hc.fix_set("panca piana", 9, reps=3)
    with pytest.raises(domain.Invalid):
        hc.fix_set("panca piana", 1)


@pytest.mark.parametrize("said", ["4x8 60kg", "4x8 con 60 kg", "4x8, 60 kg", "4x8 @60kg", "60 kg 4x8", "4x8x60", "4x8 60", "60x8x4"])
def test_sets_first_and_then_the_weight(env, said):
    """Seen with a real model (2027-01-01): one set with 4 kg, or sixty sets, in place of 4 x 8 with 60."""
    hc, after, _ = env
    out = after.sets_done(f"panca piana {said}", hc.today().isoformat())
    assert out["sets_now"][0]["sets"] == ["60x8"] * 4


def test_what_was_right_is_read_as_before(env):
    hc, _, _ = env
    def read(text):
        found, unknown = hc.read_sets(f"panca piana {text}")
        return [(s.get("weight_kg"), s["reps"]) for s in found], unknown
    assert read("80x8, 80x8, 77.5x7") == ([(80, 8), (80, 8), (77.5, 7)], [])
    assert read("20x10, 30x8 40x6") == ([(20, 10), (30, 8), (40, 6)], [])
    assert read("10x12x3") == ([(10, 12)] * 3, [])
    assert read("8, 7, 6") == ([(None, 8), (None, 7), (None, 6)], [])
    assert read("60 kg x 8, 65 kg x 6") == ([(60, 8), (65, 6)], [])
    # a sentence: its numbers are not repetitions, and nothing is invented
    assert read("4 serie da 8 con 60 kg")[0] == []


@pytest.mark.parametrize("name,slug", [("bench", "bench_press"), ("panca", "bench_press"), ("row", "barbell_row"), ("rematore", "barbell_row"),
                                       ("curl", "barbell_curl"), ("dip", "dip"), ("pull ups", "pull_up"), ("bench dip", "bench_dip")])
def test_short_names_are_the_exercise_people_mean(env, name, slug):
    """«bench 60x8» was the bench dip, without a weight: volume 0 (2027-01-01)."""
    hc, _, _ = env
    exs = [{**e, "aliases": []} for e in hc.store.items("exercise")]          # a store seeded before these words
    assert hc._find_exercise(name, exs)["slug"] == slug
