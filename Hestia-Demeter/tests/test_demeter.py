"""Demeter (Alimentazione): diet, meals, estimates, supplements, coach needs, endpoints. Markers: unit, api"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

_ROOT = Path(__file__).parents[1]
for _p in (str(_ROOT), str(_ROOT.parent / "Hestia-Shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from hestia_common.coach import validate_need
from hestia_common.module_kit import FakeArchive, Invalid, NotFound, Store

from app.core.service import Nutrition, parse_estimate
from app.core.table import Table

pytestmark = pytest.mark.unit


class LlmHub(FakeArchive):
    answer = 'Ecco: {"kcal": 640, "protein": 32}'

    def llm(self, prompt, **kw):
        self.calls.append(("oracle", "POST", kw.get("use_case")))
        return self.answer


@pytest.fixture
def nf():
    hub, events = LlmHub(), []
    food = Nutrition(Store(hub, "food-store", min_refresh_seconds=0), lambda k, d=None: d, hub=hub,
                     on_event=lambda e, d: events.append(e))
    return food, hub, events


def test_parse_estimate():
    assert parse_estimate('{"kcal": 500.4, "protein": "20"}') == {"kcal": 500, "protein": 20}
    assert parse_estimate("non so") is None and parse_estimate('{"kcal": 0}') is None


def test_meals_diet_and_estimate(nf):
    food, hub, events = nf
    food.set_diet({"kcal": 2200, "protein": 140, "rules": "poco zucchero\nverdura a ogni pasto"})
    assert food.diet()["rules"] == ["poco zucchero", "verdura a ogni pasto"] and "changed" in events
    with pytest.raises(Invalid):
        food.set_diet({"kcal": 100})
    a = food.add_meal("Pasta al pomodoro", slot="lunch")
    food.add_meal("Yogurt", slot="snack", kcal=120, protein=10)
    assert food.day_summary()["unknown"] == 1
    est = food.estimate(a["id"])
    assert est["kcal"] == 640 and est["estimated"] is True and ("oracle", "POST", "demeter.estimate") in hub.calls
    assert food.update_meal(a["id"], {"kcal": 700})["estimated"] is False
    t = food.day_summary()
    assert t["kcal"] == 820 and t["kcal_target"] == 2200 and t["unknown"] == 0


def test_supplements_and_coach_needs(nf):
    food, hub, events = nf
    s = food.save_supplement({"name": "Creatina", "dose": "5 g", "time_of_day": "afternoon", "training_days_only": True})
    food.save_supplement({"name": "Vitamina D", "time_of_day": "morning", "days": [0, 3]})
    needs = food.needs(food.today(), food.today() + timedelta(days=7))["needs"]
    assert len(needs) == 2 and all(validate_need(n) for n in needs)
    crea = next(n for n in needs if n["id"] == f"supplement.{s['id']}")
    assert crea["with"] == {"tag": "workout", "relation": "same_day"}
    food.take("creatina")
    assert "done" in events and next(x for x in food.supplements_today() if x["name"] == "Creatina")["taken"]
    assert food.recap(food.today(), food.today() + timedelta(days=1)) is not None


@pytest.mark.api
def test_endpoints_and_tools(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    hub = LlmHub()
    monkeypatch.setattr(main, "food", Nutrition(Store(hub, "food-store", min_refresh_seconds=0),
                                                lambda k, d=None: d, hub=hub))
    monkeypatch.setattr(main, "table", Table(main.food))
    monkeypatch.setattr(main, "_estimate_async", lambda meal: None)
    monkeypatch.setattr(main, "_describe_async", lambda plan: plan)
    c = TestClient(main.app)
    assert c.post("/api/food/tools/meal", json={"text": "Insalata", "kcal": 300}).json()["saved"] is True
    assert c.get("/api/food/today").json()["kcal"] == 300
    assert c.post("/api/food/tools/supplement", json={"name": "Omega 3"}).json()["name"] == "Omega 3"
    assert c.post("/api/food/tools/taken", json={"supplement": "omega"}).json()["taken"] is True
    # «I take creatine»: the model says the new one in «supplement» too, and it was an error (2026-12-24)
    assert c.post("/api/food/tools/supplement", json={"supplement": "creatina", "dose": "5 g"}).json()["name"] == "creatina"
    assert c.post("/api/food/tools/supplement", json={"supplement": "creatina", "dose": "3 g"}).json()["dose"] == "3 g"
    assert [x["name"] for x in main.food.supplements()] == ["creatina", "Omega 3"]
    c.post("/api/food/tools/supplement", json={"supplement": "zinco", "status": "paused"})   # pausing what is not there
    assert len(main.food.supplements(True)) == 2
    assert c.get("/api/coach/needs").json()["needs"][0]["kind"] == "slot"
    assert "coach" in main.kit.registration()["tags"]
    day = main.food.today().isoformat()
    assert c.put("/api/food/plan", json={"date": day, "slot": "dinner", "text": "Zuppa"}).json()["text"] == "Zuppa"
    assert c.post("/api/food/tools/shopping_add", json={"text": "latte, uova"}).json()["added"] == ["latte", "uova"]
    assert c.post("/api/food/tools/bought", json={"item": "latte"}).json()["left"] == 1
    undo = c.post("/api/food/tools/plan", json={"date": day, "slot": "dinner", "out": True}).json()["undo"]
    assert undo["args"]["remove"] is True and c.post("/api/food/tools/plan", json=undo["args"]).json()["removed"] is True
    assert c.get("/api/food/week").json()["today"] == day


# ── the table (docs/work/2026-12-22-pages-redesign §3.11) ─────────────────────
DISHES = [("Zuppa di ceci", ["ceci", "carote"]), ("Orata e patate", ["orata", "patate"]), ("Frittata", ["uova", "carote"])]


class MenuHub(LlmHub):
    """A model that answers dishes, and a week plan with or without a workout."""
    workout = False
    broken = False

    def llm(self, prompt, **kw):
        self.prompt = prompt
        self.asked = getattr(self, "asked", 0) + 1
        if self.broken:
            return None
        if prompt.startswith("Dish"):
            return json.dumps({"kcal": 500, "protein": 30, "buy": ["Pane", "pane", "tonno"]})
        wanted = [line.split(" | ")[0] for line in prompt.splitlines() if line[:1].isdigit() and " | " in line]
        return "Ecco " + json.dumps({"meals": [{"n": int(n), "text": DISHES[(int(n) - 1 + self.asked) % 3][0], "kcal": 600, "protein": "31.6",
                                                "buy": DISHES[(int(n) - 1 + self.asked) % 3][1]} for n in wanted]})

    def ok(self, service, method, path, **kw):
        if service == "chronos":
            return {"items": [{"domain": "fitness", "status": "planned"}] if self.workout else []}
        return super().ok(service, method, path, **kw)


@pytest.fixture
def tb(monkeypatch):
    """A Wednesday, 18:30: lunch is behind, dinner comes."""
    hub = MenuHub()
    food = Nutrition(Store(hub, "food-store", min_refresh_seconds=0), lambda k, d=None: d, hub=hub)
    food.now = lambda: datetime(2026, 12, 23, 18, 30, tzinfo=food.tz)
    return Table(food), hub


def test_what_is_left_for_the_meal_that_comes(tb):
    table, hub = tb
    table.food.set_diet({"kcal": 2100, "protein": 130})
    table.food.add_meal("Pasta", slot="lunch", kcal=640, protein=24)
    s = table.today()
    assert (s["slot"], s["left"], s["protein_left"]) == ("dinner", 1460, 106)
    table.food.add_meal("Pizza", slot="dinner", kcal=900)
    assert table.today()["slot"] is None and table.today("2026-12-20")["slot"] is None


def test_a_supplement_of_training_days_only_when_there_is_a_workout(tb):
    table, hub = tb
    table.food.save_supplement({"name": "Creatina", "training_days_only": True})
    table.food.save_supplement({"name": "Vitamina D"})
    assert [x["name"] for x in table.today()["supplements"]] == ["Vitamina D"]
    hub.workout = True
    assert len(table.today()["supplements"]) == 2 and table.today()["training"] is True


def test_ideas_are_only_proposals_and_do_not_ask_the_model_twice(tb):
    table, hub = tb
    a = table.ideas()
    assert a["slot"] == "dinner" and len(a["options"]) == 3 and a["idea"]["text"] == a["options"][0]["text"] and a["idea"]["protein"] == 32
    assert table.plans(table.food.today(), table.food.today()) == {} and table.today()["idea"]["text"] == a["idea"]["text"]
    assert table.ideas(again=True)["idea"]["text"] == a["options"][1]["text"] and table.ideas(again=True)["idea"]["text"] == a["options"][2]["text"]
    assert hub.asked == 1
    table.ideas(again=True)
    assert hub.asked == 2 and "Not these" in hub.prompt
    hub.broken = True
    assert table.ideas(slot="lunch")["options"] == []


def test_the_week_is_filled_only_after_a_yes(tb):
    table, hub = tb
    table.put("2026-12-24", "dinner", text="Cenone")
    w = table.week()
    assert w["from"] == "2026-12-21" and len(w["holes"]) == 8              # today only dinner (18:30), then lunch and dinner but the Cenone
    w = table.propose(wish="qualcosa di veloce")
    assert w["ideas"] == 8 and len(w["holes"]) == 8 and "qualcosa di veloce" in hub.prompt
    table.put("2026-12-25", "lunch", text="Pranzo di Natale")              # the owner's dish wins over the idea
    out = table.answer()
    assert out["kept"] == 7 and out["ideas"] == 0 and out["holes"] == []
    assert table.plans(table.food.today(), table.food.today() + timedelta(days=5))[("2026-12-25", "lunch")]["text"] == "Pranzo di Natale"
    table.remove("2026-12-26", "lunch")
    table.propose()
    assert table.answer(yes=False)["kept"] == 0 and len(table.week()["holes"]) == 1


def test_shopping_comes_from_the_dishes(tb):
    table, hub = tb
    table.put("2026-12-23", "dinner", text="Zuppa", dish={"buy": ["ceci", "carote"]})
    table.put("2026-12-24", "dinner", text="Uscita", out=True)
    pid = table.put("2026-12-25", "lunch", text="Panino")["id"]
    assert [x["text"] for x in table.shopping()["items"]] == ["carote", "ceci"]
    assert table.describe(pid)["buy"] == ["pane", "tonno"]
    table.buy("carote")
    s = table.shopping()
    assert s["left"] == 3 and s["until"] == "2026-12-25" and s["items"][-1]["text"] == "carote"
    table.put("2026-12-26", "lunch", text="Frittata", dish={"buy": ["uova", "Carote"]})
    assert not next(x for x in table.shopping()["items"] if x["text"].lower() == "carote")["done"]        # needed again after what was bought
    table.eat("2026-12-23", "dinner")
    assert "ceci" not in [x["text"] for x in table.shopping()["items"]]
    table.add("latte, uova")
    assert {x["text"]: x["mine"] for x in table.shopping()["items"]}["latte"] is True
    table.drop("latte")
    with pytest.raises(NotFound):
        table.buy("latte")


def test_a_planned_dish_becomes_a_meal(tb):
    table, hub = tb
    table.put("2026-12-23", "dinner", text="Zuppa", dish={"kcal": 520, "protein": 24, "buy": ["ceci"]})
    meal = table.eat("2026-12-23", "dinner")
    assert meal["kcal"] == 520 and meal["estimated"] is True and table.today()["planned"] == []
    table.put("2026-12-24", "dinner", out=True)
    with pytest.raises(NotFound):
        table.eat("2026-12-24", "dinner")
    with pytest.raises(Invalid):
        table.put("2026-12-24", "dinner")


def test_how_it_is_going_counts_only_whole_days(tb):
    table, hub = tb
    table.food.set_diet({"kcal": 2000})
    for day, kcals in (("2026-12-22", (800, 1000)), ("2026-12-21", (900,)), ("2026-12-20", (700, None)), ("2026-12-23", (300, 300))):
        for slot, kcal in zip(("lunch", "dinner"), kcals):
            table.food.add_meal("Riso", slot=slot, day=day, kcal=kcal)
    h = table.history()
    assert h["whole"] == 1 and h["kcal"] == 1800 and len(h["days"]) == 30 and h["often"][0] == {"text": "Riso", "times": 7}


def test_dish_numbers_written_as_text_are_read(tb):
    table, hub = tb
    hub.llm = lambda prompt, **kw: json.dumps({"meals": [{"n": "2", "text": "Risotto"}, {"n": "9", "text": "Fuori"}, {"n": None, "text": "No"}]})
    day = table.food.today()
    assert [(i, d["text"]) for i, d in table._ask([(day, "lunch"), (day, "dinner")])] == [(1, "Risotto")]


# ── three review rounds (docs/work/2026-12-23-three-review-rounds) ────────────
def test_numbers_as_people_type_them_and_goals_that_can_be_cleared(nf):
    food, hub, _ = nf
    assert food.add_meal("Pasta", kcal="640,0", protein="24")["kcal"] == 640
    with pytest.raises(Invalid):
        food.add_meal("Pasta", kcal="tante")
    food.set_diet({"kcal": "2200", "protein": 140})
    assert food.set_diet({"notes": "ciao"})["kcal"] == 2200
    assert food.set_diet({"kcal": "", "protein": None})["kcal"] is None and food.diet()["protein"] is None


def test_an_estimate_never_covers_what_happened_meanwhile(nf):
    food, hub, _ = nf
    a = food.add_meal("Pasta")
    hub.llm = lambda prompt, **kw: (food.update_meal(a["id"], {"kcal": 500}), '{"kcal": 640}')[1]
    assert food.estimate(a["id"])["kcal"] == 500
    b = food.add_meal("Riso")
    hub.llm = lambda prompt, **kw: (food.delete_meal(b["id"]), '{"kcal": 640}')[1]
    food.estimate(b["id"])
    assert b["id"] not in [m["id"] for m in food.meals()]
    c = food.add_meal("Mela")
    hub.llm = lambda prompt, **kw: '{"kcal": 80}'
    food.estimate(c["id"])
    changed = food.update_meal(c["id"], {"text": "Torta"})
    assert changed["kcal"] is None and changed["estimated"] is False


def test_only_due_supplements_are_counted(nf):
    food, hub, events = nf
    a, b = food.save_supplement({"name": "Zinco"}), food.save_supplement({"name": "Creatina", "training_days_only": True})
    food.take(a["id"])
    food.take(b["id"])
    with pytest.raises(ValueError):
        food.take(a["id"], "2026-13-40")
    out = food.review(food.today(), food.today() + timedelta(days=1))
    assert out["done"] == 1 and "missed" not in out and out["adherence"] == 1
