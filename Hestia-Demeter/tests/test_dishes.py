"""A dish told once stays that dish, also per restaurant (docs/work/2026-12-24-day-in-one-tap)."""
from datetime import timedelta

import pytest
from hestia_common.module_kit import NotFound

from app.core.dishes import Dishes, dish_id
from app.core.table import Table

from .test_demeter import nf  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


@pytest.fixture
def env(nf):  # noqa: F811
    food, hub, _ = nf
    return food, Dishes(food, Table(food), "/api/food"), hub


def test_a_dish_is_kept_with_its_numbers_and_per_place(env):
    food, dishes, _ = env
    food.add_meal("Carbonara", slot="lunch", kcal=700, protein=28)
    food.add_meal("Carbonara", slot="dinner", kcal=950, protein=35, place="Da Mario")
    assert dishes.known("carbonara")["kcal"] == 700 and dishes.known("Carbonara", "da mario")["kcal"] == 950
    assert dishes.usual(place="Da Mario")["dishes"][0]["kcal"] == 950 and dishes.usual()["places"] == ["Da Mario"]


def test_one_tap_saves_once(env):
    food, dishes, _ = env
    food.add_meal("Yogurt", slot="snack", kcal=120, protein=10)
    m = dishes.eat({"id": "dev-1", "dish": dish_id("Yogurt"), "slot": "snack"})
    assert m["kcal"] == 120 and dishes.eat({"id": "dev-1", "dish": dish_id("Yogurt")})["already"]
    assert len(food.meals(food.today().isoformat())) == 2 and dishes.known("Yogurt")["uses"] == 2
    with pytest.raises(NotFound):
        dishes.eat({"dish": "d-nothing"})


def test_his_numbers_win_over_the_estimate(env):
    food, dishes, _ = env
    a = food.add_meal("Risotto", slot="lunch")
    food.estimate(a["id"])
    assert dishes.known("Risotto")["kcal"] == 640 and dishes.known("Risotto")["estimated"]
    dishes.edit(dish_id("Risotto"), {"kcal": 500})
    assert dishes.known("Risotto")["kcal"] == 500 and not dishes.known("Risotto")["estimated"]
    assert food.add_meal("Risotto", slot="dinner")["kcal"] == 500


def test_a_renamed_dish_keeps_its_history_and_a_forgotten_one_goes(env):
    food, dishes, _ = env
    food.add_meal("Pizza", slot="dinner", kcal=900)
    dishes.edit(dish_id("Pizza"), {"name": "Pizza margherita"})
    assert dishes.known("Pizza") is None and dishes.known("Pizza margherita")["kcal"] == 900
    dishes.forget(dish_id("Pizza margherita"))
    assert dishes.known("Pizza margherita") is None


def test_the_past_shows_only_what_was_eaten(env):
    food, dishes, _ = env
    yesterday = food.today() - timedelta(days=1)
    assert dishes.steps(yesterday) == []
    food.add_meal("Pasta", slot="lunch", day=yesterday.isoformat(), kcal=600)
    assert [(s["title"], s["state"]) for s in dishes.steps(yesterday)] == [("Pasta", "done")]
    assert all(s["state"] == "open" for s in dishes.steps(food.today() + timedelta(days=1)))


def test_a_meal_written_down_later_has_no_hour(env):
    food, dishes, _ = env
    at = f"{food.today()}T21:00:00+00:00"
    assert dishes._hour({"eaten_at": at}, "breakfast") == "" and dishes._hour({"eaten_at": at}, "dinner") == at


def test_tile_fills_up_to_the_target(env):
    food, dishes, _ = env
    food.set_diet({"kcal": 2000})
    food.add_meal("Pasta", slot="lunch", kcal=500)
    card = dishes.tile()
    assert card["value"] == "500" and card["figure"] == {"kind": "fill", "at": 500, "of": 2000}
