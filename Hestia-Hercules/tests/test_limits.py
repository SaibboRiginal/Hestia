"""How a set is done, what the body cannot do, heart and pace (docs/work/2027-01-01-day-food-training §3.5). Markers: unit"""
import pytest

from app.core import domain
from app.core.activities import Activities, pace
from tests.test_hercules import _ex, _template, hc  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


def test_a_set_says_how_it_is_done():
    s = domain.planned_set({"reps": 10, "per_side": True, "tempo": "3110", "hold_s": "20"})
    assert s["per_side"] is True and s["tempo"] == "3-1-1-0" and s["hold_s"] == 20
    assert domain.planned_set({"reps": 10, "tempo": "3-1-X-0"})["tempo"] == "3-1-x-0"
    assert not {"per_side", "tempo", "hold_s"} & set(domain.planned_set({"reps": 10}))      # only what was said
    with pytest.raises(domain.Invalid):
        domain.planned_set({"tempo": "slow"})


def test_a_limit_is_respected_by_every_adaptation(hc):  # noqa: F811
    hc.save_limit({"area": "spalla", "level": "avoid", "note": "no press"})
    saved = hc.save_limit({"area": "shoulder", "level": "avoid"})          # said again: the same one, its note stays
    assert len(hc.limits()) == 1 and saved["note"] == "no press" and saved["area"] == "shoulder"
    t = _template(hc)
    got = hc.adapt_today({}, template_id=t["id"])
    press = [e for e in got["exercises"] if e.get("replaced_from") or e.get("skipped")]
    assert press and all(e.get("replaced_reason") == "limit" for e in press if e.get("replaced_from"))
    exs = {e["id"]: e for e in hc.store.items("exercise")}
    assert not any("shoulder" in (exs[e["exercise_id"]].get("stress_joints") or []) for e in got["exercises"] if not e.get("skipped"))
    assert not any("physiotherapist" in w for w in got["warnings"])        # a limit is not today's pain
    hc.save_limit({"until": "2020-01-01"}, saved["id"])
    assert hc.limits() == [] and not any(e.get("replaced_from") for e in hc.adapt_today({}, template_id=t["id"])["exercises"])
    with pytest.raises(domain.Invalid):
        hc.save_limit({"area": "the moon"})


def test_a_replacement_says_why(hc):  # noqa: F811
    t = _template(hc)
    s = hc.start_session(t["id"])
    other = _ex(hc, "pushup")["id"] if _ex(hc, "pushup") else next(e["id"] for e in hc.exercises())
    s = hc.add_exercise(s["id"], other, replace=s["exercises"][0]["id"], reason="equipment")
    assert s["exercises"][0]["replaced_reason"] == "equipment"


def test_heart_and_pace_of_a_run(hc):  # noqa: F811
    a = Activities(hc, lambda *a, **k: {}, None, api="/api/training")
    out = a.log("run", "", 28, 5, hr_avg=152, hr_max=175)
    row = a.logs()[-1]
    assert out["pace"] == "5:36" and row["hr_avg"] == 152 and row["hr_max"] == 175
    assert pace({"kind": "bike", "minutes": 60, "km": 20}) == ""
