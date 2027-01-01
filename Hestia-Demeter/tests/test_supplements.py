"""Supplements in groups (docs/work/2027-01-01-day-food-training §3.1): one tap, what is left, periods, prices. Markers: unit"""
from datetime import timedelta

import pytest

from hestia_common.coach import validate_need
from hestia_common.module_kit import Invalid, NotFound

from app.core.dishes import Dishes
from app.core.table import Table

from .test_demeter import nf  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


def _three(food):
    return [food.save_supplement({"name": n, "moments": ["morning"], **more})["id"] for n, more in
            (("Omega 3", {"size": 60, "per_dose": 2}), ("Vitamin D", {}), ("Zinc", {"moments": ["morning", "evening"]}))]


def test_one_tap_takes_the_group_and_a_single_one_can_be_taken_out(nf):  # noqa: F811
    food, _, events = nf
    omega, vit, zinc = _three(food)
    assert [(g["key"], len(g["items"])) for g in food.supplement_groups()] == [("morning", 3), ("evening", 1)]
    assert food.take_group("morning")["done"] and food.take_group("morning")["taken"] == 3
    assert food.find_supplement(omega)["left"] == 58                      # the same tap twice counts once
    food.untake(vit, moment="morning")
    g = food.find_group("morning")
    assert g["done"] and g["taken"] == 2                                 # told: it does not ask again for the one he left out
    assert not food.find_group("evening")["done"]                       # the same supplement, at another hour, is still to take
    food.untake_group("morning")
    assert not food.find_group("morning")["done"] and food.find_supplement(omega)["left"] == 60
    for sid in (omega, vit, zinc):
        food.take(sid, moment="morning")
    assert food.find_group("morning")["done"] and events.count("done") >= 2


def test_skip_and_own_groups_and_the_group_that_comes_now(nf, monkeypatch):  # noqa: F811
    food, _, _ = nf
    _three(food)
    food.save_supplement({"name": "Creatine", "moments": ["morning"], "group": "Before the gym"})
    assert [g["key"] for g in food.supplement_groups()] == ["morning", "morning.before-the-gym", "evening"]
    assert food.take_group("before the gym")["items"][0]["name"] == "Creatine"
    now = food.now().replace(hour=21)
    monkeypatch.setattr(food, "now", lambda: now)
    assert food.find_group()["moment"] == "evening"
    zinc = food.find_supplement("zinc")["id"]
    assert food.take_group("morning", skip=[zinc])["taken"] == 2 and not any(
        x["taken"] for x in food.supplements_today() if x["id"] == zinc)
    with pytest.raises(NotFound):
        food.find_group("lunch")


def test_as_needed_is_never_waited_for(nf):  # noqa: F811
    food, _, _ = nf
    s = food.save_supplement({"name": "Magnesium", "as_needed": True, "left": 10})
    assert food.supplement_groups() == [] and food.supplement_needs() == []
    now = food.now()
    if (now.hour, now.minute) == (0, 0):
        pytest.skip("the first minute of the day has no earlier one: the two taps would be the same")
    at = now.replace(hour=0, minute=0)
    food.take(s["id"], at=at.isoformat())
    food.take(s["id"])
    assert food.find_supplement(s["id"])["left"] == 8 and all(x["extra"] for x in food.supplements_today())
    food.untake(s["id"])
    assert food.find_supplement(s["id"])["left"] == 9


def test_periods_and_the_one_that_starts_after_another(nf):  # noqa: F811
    food, _, _ = nf
    today = food.today().isoformat()
    a = food.save_supplement({"name": "Carnitine", "started_on": "2026-11-01"})
    b = food.save_supplement({"name": "Tyrosine", "start_after": "carnitine"})
    assert b["status"] == "spare" and [x["name"] for x in food.supplements()] == ["Carnitine"]
    a = food.save_supplement({"status": "finished"}, a["id"])
    assert a["periods"] == [{"from": "2026-11-01", "to": today}]
    b = food.supplement_view(food.find_supplement(b["id"]))
    assert b["status"] == "active" and b["periods"] == [{"from": today, "to": None}] and not b["start_after"]
    a = food.save_supplement({"status": "active"}, a["id"])
    assert len(a["periods"]) == 2
    old = food.save_supplement({"name": "Old one", "status": "finished", "started_on": "2026-01-01", "ended_on": "2026-03-01"})
    assert old["periods"] == [{"from": "2026-01-01", "to": "2026-03-01"}]
    with pytest.raises(Invalid):
        food.save_supplement({"ended_on": "2025-01-01"}, old["id"])


def test_prices_links_and_what_is_left(nf):  # noqa: F811
    food, _, _ = nf
    s = food.save_supplement({"name": "Omega 3", "price": "12,50", "shop": "A", "url": "https://a.example/x", "size": 30,
                              "links": ["https://www.b.example/y", "javascript:alert(1)"]})
    assert s["days_left"] == 30 and s["links"] == [{"url": "https://www.b.example/y", "shop": "b.example"}]
    s = food.save_supplement({"dose": "1"}, s["id"])
    assert len(s["prices"]) == 1
    s = food.save_supplement({"price": 9.9, "shop": "B"}, s["id"])
    assert [p["price"] for p in s["prices"]] == [12.5, 9.9]
    with pytest.raises(Invalid):
        food.save_supplement({"url": "javascript:alert(1)"}, s["id"])
    food.save_supplement({"left": 3}, s["id"])
    assert any("Omega 3" in x["text"] for x in food.recap(food.today(), food.today() + timedelta(days=1))["next"])


def test_the_rows_of_before_still_count(nf):  # noqa: F811
    """His own rows have ``time_of_day`` and an intake without a moment."""
    food, _, _ = nf
    d = food.today().isoformat()
    food.store.upsert("supplement", "s1", {"name": "Zinc", "time_of_day": "evening", "status": "active", "days": []})
    food.store.upsert("intake", f"s1-{d}", {"supplement_id": "s1", "date": d, "at": f"{d}T08:00:00+00:00"})
    g, = food.supplement_groups()
    assert g["moment"] == "evening" and g["done"]
    food.untake("s1")
    assert not food.supplement_groups()[0]["done"]


def test_the_path_has_one_step_per_group(nf):  # noqa: F811
    food, _, _ = nf
    _three(food)
    steps = Dishes(food, Table(food), "/api/food").steps
    got = [s for s in steps(food.today()) if s["id"].startswith("supplements:")]
    assert [s["id"] for s in got] == ["supplements:morning", "supplements:evening"] and got[0]["detail"] == "Omega 3, Vitamin D, Zinc"
    yesterday = food.today() - timedelta(days=1)
    food.take("zinc", yesterday.isoformat(), "evening")
    past = [s for s in steps(yesterday) if s["id"].startswith("supplements:")]
    assert [(s["id"], s["state"], s["detail"]) for s in past] == [("supplements:evening", "done", "Zinc")]      # only what was done
    assert all(validate_need(n) for n in food.supplement_needs())


def test_the_diet_knows_what_he_cannot_eat(nf):  # noqa: F811
    food, _, _ = nf
    food.set_diet({"intolerances": "lactose, nickel", "foods": {"no": ["mushrooms"], "careful": "tomato"}, "target_weight": "80"})
    food.set_diet({"foods": {"yes": ["Tomato"]}})                          # changed his mind: one list only
    d = food.diet()
    assert d["foods"] == {"yes": ["Tomato"], "careful": [], "no": ["mushrooms"]} and d["target_weight"] == 80
    facts = Table(food)._facts(food.today())
    assert "lactose, nickel" in facts and "mushrooms" in facts


def test_taking_only_one_is_enough_and_an_empty_moment_is_not_there(nf):  # noqa: F811
    food, *_ = nf
    omega = food.save_supplement({"name": "Omega 3", "moments": ["morning"]})
    food.save_supplement({"name": "Multivitamin", "moments": ["morning"]})
    assert [g["key"] for g in food.supplement_groups()] == ["morning"]
    food.take(omega["id"])
    (g,) = food.supplement_groups()
    assert g["done"] and g["taken"] == 1                       # the other one is not asked again
    food.take_group("morning")
    assert food.supplement_groups()[0]["taken"] == 2
