"""What to train today without a fixed plan (docs/work/2027-01-01-day-food-training §3.7)."""
from datetime import timedelta

import pytest

from tests.test_hercules import _ex, hc  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


def _workout(h, name, *slugs):
    return h.save_template({"name": name, "items": [{"exercise_id": _ex(h, s)["id"], "sets": [{"reps_min": 8, "reps_max": 8, "weight_kg": 40}] * 4} for s in slugs]})


def _did(h, t, ago):
    return h.quick_done(t["id"], day=(h.today() - timedelta(days=ago)).isoformat())


@pytest.fixture
def two(hc):  # noqa: F811
    return hc, _workout(hc, "Chest day", "bench_press"), _workout(hc, "Leg day", "back_squat")


def test_what_was_worked_yesterday_rests(two):
    h, chest, legs = two
    _did(h, chest, 1)
    n = h.next_workout()
    assert n["template"]["id"] == legs["id"] and n["advised"] and not n["rest_day"]
    assert [c["ok"] for c in n["choices"]] == [True, False] and n["choices"][1]["why"]
    assert h.next_workout(wish="chest")["template"]["id"] == chest["id"]       # he wants it anyway: it is his call


def test_rest_when_everything_is_tired_or_after_many_days(two):
    h, chest, legs = two
    _did(h, chest, 1)
    _did(h, legs, 1)
    assert h.next_workout()["rest_day"] and h.week_view()["advice"]["rest_day"]
    for d in (2, 3, 4):
        _did(h, legs, d)
    assert "4" in h.next_workout()["reason"]


def test_a_limit_moves_the_workout_back(two):
    h, chest, legs = two
    _did(h, legs, 4)
    assert h.next_workout()["template"]["id"] == chest["id"]
    h.save_limit({"area": "shoulder", "level": "avoid"})
    assert h.next_workout()["template"]["id"] == legs["id"]


def test_a_programme_still_decides(two):
    h, chest, legs = two
    h.save("program", {"name": "P", "mode": "rotation", "active": True, "days": [{"template_id": chest["id"]}, {"template_id": legs["id"]}]})
    n = h.next_workout()
    assert n["template"]["id"] == chest["id"] and not n.get("advised") and h.week_view()["advice"] is None


def test_when_every_workout_meets_a_limit_the_reason_says_so(hc):  # noqa: F811
    _workout(hc, "Chest day", "bench_press")
    hc.save_limit({"area": "shoulder", "level": "avoid"})
    n = hc.next_workout()
    assert n["rest_day"] and "worked" not in n["reason"] and "lavorato" not in n["reason"]
