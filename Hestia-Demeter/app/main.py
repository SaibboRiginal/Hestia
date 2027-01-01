"""Hestia-Demeter — nutrition («Nutrition», port 19026, dossier docs/work/2026-10-24-whole-cindy-brainstorm W5 A5).

Data in Archive (``/api/food-store``): diet, meals, supplements and intakes. A coach of the weekly plan (Hub tag
``coach``, ``/api/coach/*``), kcal estimates from Oracle (use case ``demeter.estimate``, async, never blocking the log),
a piece of the daily recap, tools for the assistant and Telegram over MCP.
"""
from __future__ import annotations

import sys
import threading
from datetime import date
from pathlib import Path

from fastapi import Body
from hestia_common.i18n import t as tr, weekday_name  # fixed texts in the owner's language

try:
    import hestia_common  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Hestia-Shared"))

from hestia_common import recap
from hestia_common.coach import CoachClient, CoachRouter
from hestia_common.day_steps import capabilities as day_capabilities, day_router
from hestia_common.display import action, display, item, page as place
from hestia_common.mcp_helpers import MCPTool, undo as mcp_undo
from hestia_common.plugin_client import each_of, on_device, page, widget
from hestia_common.module_kit import Invalid, ModuleKit, NotFound
from hestia_common.oracle_usecases import capabilities as llm_capabilities, usecase
from hestia_common.photos import PhotoError
from hestia_common.transfer import StoreSection, Transfer

from .core.dishes import PHOTO_USE, Dishes
from .core.service import ESTIMATE_USE, FOODS, SLOTS, Nutrition
from .core.supplements import MOMENTS, STATUSES
from .core.table import MENU_USE, Table

API = "/api/food"
kit = ModuleKit("demeter", port=19026, api=API, domain="food", title="Nutrition", store="food-store",
                tags=("coach",),
                when_to_use="nutrition: diet, meals eaten, calories, supplements to take",
                manual="Diet (food_diet: daily kcal and protein, rules), meals (food_meal logs what was EATEN; if no kcal given the assistant estimates them), day summary (food_today), the dishes he usually eats, also per restaurant (food_usual), what he is GOING to eat (food_plan, food_week; ideas for one meal food_ideas, for the empty meals of a week food_week_ideas, then food_week_accept only after his yes), shopping list (food_shopping, made by the planned dishes; food_shopping_add, food_bought), supplements in groups by moment or by the user's own name (food_supplements, food_supplement to add or change, food_taken = one call for the whole group).")
app = kit.app
coach = CoachClient("demeter", kit.hub_url)


def _coach_event(event: str, data: dict) -> None:
    def _send():
        if event == "done":
            coach.done(data.get("need_id") or "supplement", data.get("at"))
        elif event == "changed":
            coach.changed()
    threading.Thread(target=_send, daemon=True, name=f"demeter-coach-{event}").start()


food = Nutrition(kit.store, kit.settings.get, tz_name=kit.tz, hub=kit.hub, on_event=_coach_event)
table = Table(food)
dishes = Dishes(food, table, API)


def _estimate_async(meal: dict) -> None:
    """Name, portion, numbers and icon arrive a moment later."""
    if not meal.get("checked"):
        threading.Thread(target=lambda: _safe_estimate(meal["id"]), daemon=True, name="demeter-estimate").start()


def _safe_estimate(mid: str) -> None:
    try:
        food.estimate(mid)
    except Exception as exc:
        kit.logger.warning("[🔄] event=demeter_estimate_failed error=%s fallback=no_numbers", exc)


def _describe_async(plan: dict) -> dict:
    """Calories and shopping of a dish the owner wrote arrive a moment later."""
    if plan.get("text") and not plan.get("buy"):
        def _run():
            try:
                table.describe(plan["id"])
            except Exception as exc:
                kit.logger.warning("[🔄] event=dish_not_described error=%s fallback=name_only", exc)
        threading.Thread(target=_run, daemon=True, name="demeter-dish").start()
    return plan


# ── REST (WebUI plugin, Hermes actions) ──────────────────────────────────────
@app.get(f"{API}/today")
def today(day: str = ""):
    return table.today(day)


@app.get(f"{API}/history")
def history(days: int = 30):
    return table.history(days)


@app.get(f"{API}/week")
def week(start: str = ""):
    return table.week(start)


@app.post(f"{API}/week/ideas")
def week_ideas(body: dict = Body(default={})):
    return table.propose(body.get("start", ""), str(body.get("wish") or ""))


@app.post(f"{API}/week/answer")
def week_answer(body: dict = Body(default={})):
    return table.answer(body.get("start", ""), body.get("yes", True) is not False)


@app.put(f"{API}/plan")
def put_plan(body: dict = Body(...)):
    dish = {k: body.get(k) for k in ("kcal", "protein", "buy", "icon")} if body.get("buy") else None
    return _describe_async(table.put(body.get("date", ""), body.get("slot", ""), text=body.get("text", ""), out=body.get("out") is True,
                                     people=body.get("people"), dish=dish))


@app.delete(f"{API}/plan")
def delete_plan(date: str, slot: str):
    return table.remove(date, slot)


@app.post(f"{API}/plan/eaten")
def eat_plan(body: dict = Body(...)):
    meal = table.eat(body.get("date", ""), body.get("slot", ""))
    _estimate_async(meal)
    return meal


@app.post(f"{API}/ideas")
def ideas(body: dict = Body(default={})):
    return table.ideas(body.get("date", ""), body.get("slot", ""), wish=str(body.get("wish") or ""), again=body.get("again") is True)


@app.get(f"{API}/shopping")
def shopping():
    return table.shopping()


@app.post(f"{API}/shopping")
def shopping_add(body: dict = Body(...)):
    return {"added": table.add(body.get("text", "")), **table.shopping()}


@app.put(f"{API}/shopping/{{iid}}")
def shopping_buy(iid: str, body: dict = Body(default={})):
    return table.buy(iid, body.get("done", True) is not False)


@app.delete(f"{API}/shopping/{{iid}}")
def shopping_drop(iid: str):
    return table.drop(iid)


# ── the dishes he eats, the card on the home, the steps on the path (docs/work/2026-12-24-day-in-one-tap) ──
@app.get(f"{API}/tile")
def tile():
    return dishes.tile()


@app.get(f"{API}/usual")
def usual(slot: str = "", place: str = "", limit: int = 12):
    return dishes.usual(slot, place, limit)


@app.post(f"{API}/eat")
def eat(body: dict = Body(...)):
    """One tap on a dish; ``id`` comes from the device, so sent twice it is saved once."""
    meal = dishes.eat(body)
    _estimate_async(meal)
    return meal


@app.put(f"{API}/dishes/{{did}}")
def dish_edit(did: str, body: dict = Body(...)):
    return dishes.edit(did, body)


@app.delete(f"{API}/dishes/{{did}}")
def dish_forget(did: str):
    return dishes.forget(did)


@app.post(f"{API}/dish-photo")
def dish_photo(body: dict = Body(...)):
    """What is on the plate (``{name, mime, data_b64}``), with rough numbers. Nothing is saved."""
    try:
        return dishes.read_photo(body)
    except PhotoError as exc:
        raise Invalid(str(exc))


app.include_router(day_router("demeter", dishes.steps, today=food.today))


@app.get(f"{API}/meals")
def meals(day: str = "", days: int = 7):
    return {"items": food.meals(day, days)}


@app.post(f"{API}/meals")
def add_meal(body: dict = Body(...)):
    meal = food.add_meal(body.get("text", ""), slot=body.get("slot", ""), day=body.get("date", ""),
                         kcal=body.get("kcal"), protein=body.get("protein"))
    _estimate_async(meal)
    return meal


@app.put(f"{API}/meals/{{mid}}")
def update_meal(mid: str, body: dict = Body(...)):
    meal = food.update_meal(mid, body)
    _estimate_async(meal)
    return meal


@app.post(f"{API}/meals/{{mid}}/normal")
def normal_meal(mid: str):
    """His numbers were far from a normal portion: take the normal ones."""
    return food.set_right(mid)


@app.delete(f"{API}/meals/{{mid}}")
def delete_meal(mid: str):
    return food.delete_meal(mid)


@app.get(f"{API}/diet")
def get_diet():
    return food.diet()


@app.put(f"{API}/diet")
def put_diet(body: dict = Body(...)):
    return food.set_diet(body)


@app.get(f"{API}/supplements")
def supplements(all: bool = False):
    return {"items": food.supplements(all), "today": food.supplements_today(), "groups": food.supplement_groups()}


# one tap for a whole group (before «{sid}», which would take «groups» as a name)
@app.get(f"{API}/supplements/groups")
def supplement_groups(day: str = ""):
    d = food._parse(day)
    return {"date": d.isoformat(), "groups": food.supplement_groups(d)}


@app.post(f"{API}/supplements/groups/take")
def take_group(body: dict = Body(default={})):
    return food.take_group(str(body.get("group") or ""), str(body.get("date") or ""), str(body.get("at") or ""), body.get("skip"))


@app.delete(f"{API}/supplements/groups/take")
def untake_group(group: str, date: str = ""):
    return food.untake_group(group, date)


@app.post(f"{API}/supplements")
def add_supplement(body: dict = Body(...)):
    return food.save_supplement(body)


@app.put(f"{API}/supplements/{{sid}}")
def update_supplement(sid: str, body: dict = Body(...)):
    return food.save_supplement(body, sid)


@app.delete(f"{API}/supplements/{{sid}}")
def delete_supplement(sid: str):
    return food.delete_supplement(sid)


@app.post(f"{API}/supplements/{{sid}}/take")
def take(sid: str, body: dict = Body(default={})):
    return food.take(sid, str(body.get("date") or ""), str(body.get("moment") or ""), str(body.get("at") or ""))


@app.delete(f"{API}/supplements/{{sid}}/take")
def untake(sid: str, date: str = "", moment: str = ""):
    return food.untake(sid, date, moment)


@app.post(f"{API}/supplements/{{sid}}/photo")
def supplement_photo_add(sid: str, body: dict = Body(...)):
    try:
        return food.supplement_photo_add(sid, body.get("photo") or body)
    except PhotoError as exc:
        raise Invalid(str(exc))


@app.delete(f"{API}/supplements/{{sid}}/photo")
def supplement_photo_remove(sid: str):
    return food.supplement_photo_remove(sid)


@app.get(f"{API}/supplements/{{sid}}/photo")
def supplement_photo(sid: str, size: str = "thumb"):
    """``size`` thumb | medium | original; base64 (the page shows it as a data address)."""
    return food.supplement_photo(sid, size)


app.include_router(CoachRouter("demeter", "food", "Nutrition", needs=lambda s, e: food.needs(s, e),
                               review=lambda s, e: food.review(s, e)).router)
app.include_router(recap.recap_router(
    "demeter", lambda d, n: recap.piece("demeter", tr("Nutrition"), icon="leaf", order=45, **food.recap(d, n)),
    today=food.today))


# ── tools ────────────────────────────────────────────────────────────────────
def _today_display(t: dict) -> dict:
    lines = [f"{t['kcal']}" + (f" / {t['kcal_target']}" if t["kcal_target"] else "") + " kcal"
             + (tr(" · protein {0}", t['protein']) + (f"/{t['protein_target']}" if t["protein_target"] else "") + " g")]
    if t["unknown"]:
        lines.append(tr("{0} meals still without numbers", t['unknown']))
    items = [item(f"{tr(SLOTS.get(m['slot'], m['slot']))}: {m['text']}",
                  [f"{'~' if m.get('estimated') else ''}{m['kcal']} kcal" if m["kcal"] is not None else "—"])
             for m in t["meals"]]
    items += [item((tr("Taken: ") if g["done"] else tr("To take: ")) + g["title"],
                   [", ".join(x["name"] for x in g["items"] if x["taken"] or not g["done"])]) for g in t["groups"]]
    return display(tr("At the table today"), lines=lines, items=items,
                   actions=[action(tr("Log meal"), "food_meal", style="primary")] + _group_buttons(t["groups"]))


def _group_buttons(groups: list[dict]) -> list[dict]:
    return [action(tr("Taken: {0}", g["title"]), "food_taken", {"group": g["key"]}) for g in groups if not g["done"]][:5]


def _meal(text: str, slot: str = "", kcal: int | None = None, protein: int | None = None, date: str = "", place: str = "") -> dict:
    meal = food.add_meal(text, slot=slot, day=date, kcal=kcal, protein=protein, place=place)
    _estimate_async(meal)
    return {"saved": True, "id": meal["id"], "slot": meal["slot"], "kcal": meal["kcal"], "estimating": meal["kcal"] is None,
            "undo": mcp_undo("food_meal_delete", meal=meal["id"])}


def _usual(slot: str = "", place: str = "") -> dict:
    u = dishes.usual(slot, place)
    rows = u["dishes"]
    return {**u, "display": display(tr("Your usual dishes"), lines=[] if rows else [tr("None yet: tell me what you eat and I remember it.")], items=[
        item(d["name"], [f"~{d['kcal']} kcal" if d.get("kcal") else "", d.get("place") or ""]) for d in rows],
        actions=[action(d["name"], "food_meal", {"text": d["name"], "slot": u["slot"], "place": d.get("place") or ""}) for d in rows[:8]])}


def _diet(kcal: int | None = None, protein: int | None = None, rules: str = "", notes: str = "", target_weight: float | None = None,
          intolerances: str = "", food_item: str = "", suits: str = "") -> dict:
    said = {"kcal": kcal, "protein": protein, "rules": rules, "notes": notes, "target_weight": target_weight, "intolerances": intolerances}
    body = {k: v for k, v in said.items() if v not in (None, "")}
    if food_item:
        lists = food.diet()["foods"]
        body["foods"] = {suits if suits in FOODS else "careful": [*lists.get(suits if suits in FOODS else "careful", []), food_item]}
    d = food.set_diet(body) if body else {**food.diet(), "unchanged": True}   # read only: no «Done» in the chat
    lines = [tr("Goal: {0} kcal · {1} g protein", d['kcal'] or '—', d['protein'] or '—')]
    lines += [tr("Goal weight: {0} kg", f"{d['target_weight']:g}")] if d["target_weight"] else []
    lines += [tr("Intolerances: {0}", ", ".join(d["intolerances"]))] if d["intolerances"] else []
    lines += [f"{tr(FOODS[k])}: {', '.join(rows)}" for k, rows in d["foods"].items() if rows] + d["rules"][:10]
    return {**d, "display": display(tr("Diet"), open=place("diet"), lines=lines, actions=[action(tr("Edit"), "food_diet")])}


def _supplements() -> dict:
    items, groups = food.supplements(True), food.supplement_groups()
    return {"items": items, "groups": groups, "display": display(tr("Supplements"), open=place("supplements"), items=[
        item(s["name"], [s["brand"], s["dose"], tr("as needed") if s["as_needed"] else ", ".join(tr(MOMENTS[m]) for m in s["moments"]), s["group"],
                         tr(STATUSES[s["status"]]) if s["status"] != "active" else "",
                         tr("about {0} days left", s["days_left"]) if s["days_left"] is not None and s["status"] == "active" else ""])
        for s in items], lines=[] if items else [tr("No supplements.")],
        actions=_group_buttons(groups) + [action(tr("Add"), "food_supplement", style="primary")])}


def _supplement(supplement: str = "", **kw) -> dict:
    """Edit the one he has, or add it: a new one said in ``supplement`` («I take creatine») is a new supplement."""
    try:
        sid = food.find_supplement(supplement)["id"] if supplement else None
    except NotFound:
        if kw.get("status") in ("paused", "finished", "removed"):        # stopping what is not there is a mistake, not a new supplement
            raise
        sid, kw["name"] = None, kw.get("name") or supplement
    return food.save_supplement(kw, sid)


def _taken(supplement: str = "", group: str = "", moment: str = "", date: str = "", undo: bool = False) -> dict:
    """One supplement, or a whole group: without either, the group that comes now."""
    if supplement:
        return food.untake(supplement, date, moment) if undo else food.take(supplement, date, moment)
    ref = group or moment
    if undo:
        g = food.untake_group(ref, date)
        return {"taken": False, "title": g["title"], "group": g["key"]}
    g = food.take_group(ref, date)
    return {"taken": True, "title": g["title"], "group": g["key"], "names": [x["name"] for x in g["items"] if x["taken"]],
            "undo": mcp_undo("food_taken", group=g["key"], date=g["date"], undo=True)}


IDEAS_FOR = {"breakfast": lambda: tr("Ideas for breakfast"), "lunch": lambda: tr("Ideas for lunch"), "dinner": lambda: tr("Ideas for dinner"),
             "snack": lambda: tr("Ideas for a snack")}


def _dish_line(m: dict) -> str:
    return tr("eating out") if m.get("out") else m.get("text", "")


def _day_name(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{weekday_name(d.weekday())} {d.day}"


def _week(date: str = "") -> dict:
    w = table.week(date)
    items = []
    for d in w["days"]:
        cells = [(s, ", ".join(c["eaten"]) or (_dish_line(c["plan"]) if c["plan"] else (tr("idea: {0}", c["idea"]["text"]) if c["idea"] else "")))
                 for s, c in d["cells"].items()]
        if any(text for _, text in cells):
            items.append(item(_day_name(d["date"]), [f"{tr(SLOTS[s])}: {text}" for s, text in cells if text]))
    actions = [action(tr("Keep them"), "food_week_accept", {"date": w["from"]}, style="primary")] if w["ideas"] else []
    if w["holes"]:
        actions.append(action(tr("Other ideas") if w["ideas"] else tr("Ideas for the empty meals"), "food_week_ideas", {"date": w["from"]}))
    actions.append(action(tr("Shopping list"), "food_shopping"))
    return {**w, "display": display(tr("The week at the table"), open=place("week"), items=items, lines=[] if items else [tr("Nothing planned yet.")], actions=actions)}


def _plan(date: str = "", slot: str = "", text: str = "", out: bool = False, people: int | None = None, remove: bool = False) -> dict:
    if remove:
        old = table.remove(date, slot)
        return {"removed": True, "undo": mcp_undo("food_plan", date=old["date"], slot=old["slot"], text=old["text"], out=old["out"])}
    p = _describe_async(table.put(date, slot, text=text, out=out, people=people))
    return {"saved": True, **p, "undo": mcp_undo("food_plan", date=p["date"], slot=p["slot"], remove=True)}


def _ideas(date: str = "", slot: str = "", wish: str = "", again: bool = False) -> dict:
    got = table.ideas(date, slot, wish=wish, again=again)
    lines = [] if got["options"] else [tr("No idea came this time: ask me again, maybe with a wish (fish, quick, something light).")]
    return {**got, "display": display(IDEAS_FOR[got["slot"]](), open=place("week"), lines=lines, items=[
        item(o["text"], [f"{o['kcal']} kcal" if o["kcal"] else "", tr("{0} g protein", o["protein"]) if o["protein"] else ""]) for o in got["options"]],
        actions=[action(o["text"], "food_plan", {"date": got["date"], "slot": got["slot"], "text": o["text"]}) for o in got["options"]])}


def _week_ideas(date: str = "", wish: str = "") -> dict:
    table.propose(date, wish)
    return _week(date)


def _shopping() -> dict:
    s = table.shopping()
    todo = [x for x in s["items"] if not x["done"]]
    return {**s, "display": display(tr("Shopping list"), open=place("week"), items=[item(x["text"], [", ".join(x["for"][:2])]) for x in todo],
                                    lines=[] if todo else [tr("Nothing to buy.")],
                                    actions=[action(tr("Add"), "food_shopping_add", style="primary")] +
                                            [action(tr("Bought: {0}", x["text"]), "food_bought", {"item": x["id"]}) for x in todo[:5]])}


def _bought(item: str, remove: bool = False) -> dict:
    x = table.drop(item) if remove else table.buy(item)
    return {"saved": True, "item": x["text"], "left": table.shopping()["left"]}


S, I, N, B = {"type": "string"}, {"type": "integer"}, {"type": "number"}, {"type": "boolean"}
SUP = {"type": "string", "description": "supplement id or name"}
G = "nutrition"
kit.tools([
    MCPTool(name="food_today", description="Today's summary: meals, kcal and protein against the diet, supplements.",
            parameters={"type": "object", "properties": {"date": S}},
            handler=lambda date="": (lambda t: {**t, "display": _today_display(t)})(table.today(date)),
            title="Today", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Meals", "primary": 1}),
    MCPTool(name="food_meal", description=("Log a meal: text (what), slot breakfast|lunch|dinner|snack, kcal and protein if known "
                                            "(otherwise the assistant estimates them; a dish said before keeps its numbers), place = the restaurant, if any. "
                                            "Never ask for grams."),
            parameters={"type": "object", "properties": {"text": S, "slot": {"type": "string", "enum": list(SLOTS)},
                                                         "kcal": I, "protein": I, "date": S, "place": S}, "required": ["text"]},
            handler=_meal, title="Log meal", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "Meals", "primary": 2}),
    MCPTool(name="food_usual", description="The dishes the user usually eats, with rough kcal: for a part of the day (slot) or at a restaurant (place).",
            parameters={"type": "object", "properties": {"slot": {"type": "string", "enum": list(SLOTS)}, "place": S}},
            handler=_usual, title="Usual dishes", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Meals", "primary": 3}),
    MCPTool(name="food_meals", description="Meals of the last days (days, default 7).",
            parameters={"type": "object", "properties": {"days": I}},
            handler=lambda days=7: {"items": food.meals("", days)}, title="Meals", clients=["telegram", "ui"],
            telegram_group=G, telegram={"section": "Meals"}),
    MCPTool(name="food_meal_delete", description="Delete a logged meal.",
            parameters={"type": "object", "properties": {"meal": S}, "required": ["meal"]},
            handler=lambda meal: food.delete_meal(meal), title="Delete meal", method="POST",
            clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Meals"}),
    MCPTool(name="food_week", description="The week at the table: dishes planned, eaten and proposed, day by day (date = any day of that week).",
            parameters={"type": "object", "properties": {"date": S}}, handler=_week, title="The week at the table",
            clients=["telegram", "ui"], telegram_group=G, telegram={"section": "The week", "primary": 6}),
    MCPTool(name="food_plan", description=("Plan what the user is GOING to eat (not eaten yet): date, slot breakfast|lunch|dinner|snack, text = the dish, "
                                            "or out=true when eating out; people = how many at the table; remove=true empties that meal."),
            parameters={"type": "object", "properties": {"date": S, "slot": {"type": "string", "enum": list(SLOTS)}, "text": S, "out": B,
                                                         "people": I, "remove": B}},
            handler=_plan, title="Plan a meal", method="POST", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "The week"}),
    MCPTool(name="food_ideas", description=("Up to three ideas for one meal (default: the next one), fitting the diet and what was eaten; wish = what "
                                            "the user feels like or has at home; again=true for the next idea. Nothing is planned until food_plan."),
            parameters={"type": "object", "properties": {"date": S, "slot": {"type": "string", "enum": list(SLOTS)}, "wish": S, "again": B}},
            handler=_ideas, title="Ideas for a meal", method="POST", read_only=True, clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "The week", "primary": 7}),
    MCPTool(name="food_week_ideas", description=("Propose dishes for the empty lunches and dinners of the week of date; wish = what the user asks. "
                                                 "Only a proposal: show it, then food_week_accept after the user's yes."),
            parameters={"type": "object", "properties": {"date": S, "wish": S}}, handler=_week_ideas, title="Ideas for the week",
            method="POST", read_only=True, clients=["telegram", "ui"], telegram_group=G, telegram={"section": "The week"}),
    MCPTool(name="food_week_accept", description="The user said yes (or no, yes=false) to the dishes proposed for the week.",
            parameters={"type": "object", "properties": {"date": S, "yes": B}}, handler=lambda date="", yes=True: {
                "saved": True, "kept": table.answer(date, yes)["kept"]},
            title="Keep the ideas", method="POST", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "The week"}),
    MCPTool(name="food_shopping", description="The FOOD shopping list: what the planned dishes need plus what the user added; what was already bought.",
            parameters={"type": "object", "properties": {}}, handler=_shopping, title="Shopping list",
            clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Shopping", "primary": 8}),
    MCPTool(name="food_shopping_add", description="Add things to the shopping list (text, several separated by commas).",
            parameters={"type": "object", "properties": {"text": S}, "required": ["text"]},
            handler=lambda text: {"saved": True, "added": [x["text"] for x in table.add(text)]}, title="Add to the shopping list",
            method="POST", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Shopping"}),
    MCPTool(name="food_bought", description="Something of the shopping list was bought or is already at home (remove=true: take it off).",
            parameters={"type": "object", "properties": {"item": S, "remove": B}, "required": ["item"]},
            handler=_bought, title="Bought", method="POST", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Shopping"}),
    MCPTool(name="food_diet", description=("The diet: with no arguments it shows it; kcal, protein (g), rules (one per line), notes, "
                                            "target_weight (kg) and intolerances (separated by commas, the whole list) change it. food_item + suits = one food "
                                            "and whether it is good for the user: yes | careful | no."),
            parameters={"type": "object", "properties": {"kcal": I, "protein": I, "rules": S, "notes": S, "target_weight": {"type": "number"},
                                                         "intolerances": S, "food_item": S, "suits": {"type": "string", "enum": list(FOODS)}}},
            handler=_diet, title="Diet", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "Diet", "primary": 3}),
    MCPTool(name="food_supplements", description="The supplements the user takes, has and had (states, what is left), and today's groups.",
            parameters={"type": "object", "properties": {}}, handler=_supplements, title="Supplements",
            clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Supplements", "primary": 4}),
    MCPTool(name="food_supplement", description=("Add or edit a supplement: name, brand, dose, moments (one or more of morning|midday|afternoon|evening|any), "
                                                  "group (a name of the user's for what is taken together), as_needed, days (0=Mon..6=Sun, empty = every day), "
                                                  "training_days_only, with_food, size (units in the pack), unit, per_dose (units each time), left (units left), "
                                                  "expires_at, price, shop, url, started_on, ended_on, start_after (another supplement: it starts when that one is "
                                                  "finished), status active|paused|spare|finished|removed."),
            parameters={"type": "object", "properties": {
                "supplement": SUP, "name": S, "brand": S, "dose": S, "moments": {"type": "array", "items": {"type": "string", "enum": list(MOMENTS)}},
                "group": S, "as_needed": B, "days": {"type": "array", "items": I}, "training_days_only": B, "with_food": B,
                "size": N, "unit": S, "per_dose": N, "left": N, "expires_at": S, "price": N, "shop": S, "url": S,
                "started_on": S, "ended_on": S, "start_after": S, "notes": S, "status": {"type": "string", "enum": list(STATUSES)}}},
            handler=_supplement,
            title="Supplement", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "Supplements"}),
    MCPTool(name="food_taken", description=("The user took their supplements: a whole group (group = its name, or moment morning|midday|afternoon|evening|any; "
                                            "neither = the group that comes now), or only one (supplement). date = another day; undo=true takes it back."),
            parameters={"type": "object", "properties": {"supplement": SUP, "group": S, "moment": {"type": "string", "enum": list(MOMENTS)}, "date": S, "undo": B}},
            handler=_taken, title="Taken", method="POST",
            clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Supplements", "primary": 5}),
    MCPTool(name="food_supplement_delete", description="Delete a supplement.",
            parameters={"type": "object", "properties": {"supplement": SUP}, "required": ["supplement"]},
            handler=lambda supplement: food.delete_supplement(supplement), title="Delete supplement",
            method="POST", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Supplements"}),
], prefix="food_")

transfer = Transfer("demeter", kit.hub, sections=[
    StoreSection("diet", "Diet", kit.store, ["diet"], icon="leaf"),
    StoreSection("meals", "Meals", kit.store, ["meal", "plan", "shop", "dish", "dish_seed"], icon="list", title=lambda r: r["data"].get("text", "")),
    StoreSection("supplements", "Supplements", kit.store, ["supplement", "intake", "intake_group"], item_kinds=["supplement"], icon="pill",
                 file_fields=["photo", "photo_medium", "photo_thumb"], optional_files=True,
                 title=lambda r: r["data"].get("name", "")),
])
app.include_router(transfer.router())
kit.caps.update({**recap.capabilities(), **day_capabilities(), **llm_capabilities([
    usecase(PHOTO_USE, "Nutrition · a dish from its photo", chain="vision", help="Name and rough kcal of what is on the plate."),
    usecase(ESTIMATE_USE, "Nutrition · kcal estimate", chain="fast",
            help="Gives a meal told in words its usual name, portion, kcal and protein."),
    usecase(MENU_USE, "Nutrition · ideas for meals", chain="fast",
            help="Finds dishes for the next meal and for the empty meals of the week, and what to buy for them.")])})
kit.capabilities(transfer.capabilities)
kit.webui(offline=on_device(ready=[
        f"{API}/usual?limit=24",
        f"{API}/today?day={{day}}",
        f"{API}/today",
        f"{API}/week",
        f"{API}/shopping",
        f"{API}/supplements?all=true",
        f"{API}/diet",
        f"{API}/history?days=30"], each=[
            each_of(f"{API}/supplements?all=true", pictures=[f"{API}/supplements/{{id}}/photo?size={size}&v={{photo}}" for size in ("thumb", "medium")])], hide=["price"], writes=[
            f"POST {API}/meals", f"POST {API}/eat", f"PUT {API}/dishes/*", f"DELETE {API}/dishes/*", f"PUT {API}/meals/*", f"DELETE {API}/meals/*", f"POST {API}/plan/eaten", f"POST {API}/meals/*/normal",
            f"PUT {API}/plan", f"DELETE {API}/plan", f"POST {API}/shopping", f"PUT {API}/shopping/*",
            f"DELETE {API}/shopping/*", f"POST {API}/supplements/*/take", f"POST {API}/supplements/groups/take", f"DELETE {API}/supplements/groups/take", f"DELETE {API}/supplements/*/take"]), icon="leaf", color="green", description="Diet, meals with estimated calories, supplements in the week plan.",
          pages=[page("today", "Nutrition", element="demeter-today", icon="leaf", order=80, inside="Today", tile={"source": f"{API}/tile", "rank": 40},
                      help="What you ate today and what is left, an idea for the next meal, the supplements to take."),
                 page("eat", "What did you eat?", element="demeter-eat", icon="bowl", order=80, parent="today", detail=True,
                      help="Your usual dishes, one tap each, also per restaurant."),
                 page("week", "The week at the table", element="demeter-week", icon="calendar", order=81, parent="today", detail=True,
                      help="What you are going to eat day by day, and the shopping list that comes out of it."),
                 page("supplements", "Supplements", element="demeter-supplements", icon="pill", order=82, parent="today", detail=True),
                 page("diet", "My diet", element="demeter-diet", icon="target", order=83, parent="today", detail=True),
                 page("history", "How I'm eating", element="demeter-history", icon="chart", order=84, parent="today", detail=True)],
          widgets=[widget("today", "Today's nutrition", element="demeter-widget", sizes=["s", "m"], size="m",
                          auto=True, open_page="today", icon="leaf")])
kit.finish()
