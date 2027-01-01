"""Demeter — nutrition («Nutrition», dossier docs/work/2026-10-24-whole-cindy-brainstorm W5 A5).

The diet (daily kcal and protein targets, rules in plain words), the meals Marko logs (text; kcal and protein when they are
known, otherwise an estimate the assistant writes later through Oracle use case ``demeter.estimate``, marked as
such). The supplements are in ``supplements.py``. Demeter is a coach of the weekly plan: every group of supplements is a ``slot``
need; the plan puts it in the right part of the day (next to the workout when it is taken only on training days).
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta
from typing import Any, Callable
from zoneinfo import ZoneInfo

from hestia_common import i18n, identity, occurred
from hestia_common.module_kit import Invalid, NotFound, new_id, now_iso, number, parse_dt
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

from .supplements import Supplements

logger = logging.getLogger("hestia_demeter.service")

SLOTS = {"breakfast": "Breakfast", "lunch": "Lunch", "dinner": "Dinner", "snack": "Snack"}
FOODS = {"yes": "Good for you", "careful": "With care", "no": "To avoid"}
ESTIMATE_USE = "demeter.estimate"


def guess_slot(at: datetime) -> str:
    h = at.hour
    return "breakfast" if h < 11 else "lunch" if h < 15 else "snack" if h < 18 else "dinner"


# what a dish looks like: the icons the model may choose from
ICONS = {"bowl": "soup, pasta, rice, other dishes in a bowl", "pizza": "pizza, flatbread", "meat": "meat, chicken", "fish": "fish, seafood", "egg": "eggs",
         "leaf": "salad, vegetables", "sandwich": "sandwich, toast, burger", "apple": "fruit, nuts", "cake": "sweets, biscuits, cereals", "cup": "coffee, milk, yogurt",
         "glass": "drinks"}
LATE_SNACK_HOUR = 22
FAR = 2.0                                          # his number against a normal portion: more than this is worth a word
_DISH = """What a person ate, as they wrote it: «{text}». Part of the day: {slot}. Reply ONLY JSON:
{{"name":"","portion":"","kcal":0,"protein":0,"icon":""}}
name = the usual name of the dish in {language}, spelled right, at most 6 words, capital first letter; several things: «Pizza and beer»; nothing that was not said.
portion = how much, in everyday words of {language} («1 plate», «2 slices»), what they said or a normal portion; never grams.
kcal and protein (g) of that portion, realistic. icon = one of: {icons}."""


def parse_dish(text: str | None) -> dict | None:
    """The standard entry from the model's answer; None when unusable."""
    out = parse_estimate(text)
    if not out:
        return None
    raw = json.loads(re.search(r"\{.*?\}", text or "", re.S).group(0))
    said = lambda k, top: " ".join(str(raw.get(k) or "").split())[:top] if isinstance(raw.get(k), str) else ""   # noqa: E731
    portion = said("portion", 40)
    return {**out, "name": said("name", 60).strip(" .«»\""), "icon": raw.get("icon") if raw.get("icon") in ICONS else "",
            "portion": "" if re.search(r"\d\s*(g|gr|grams?|ml)\b", portion, re.I) else portion}


def parse_estimate(text: str | None) -> dict | None:
    """``{"kcal": 520, "protein": 30}`` from the model's answer (first JSON object); None when unusable."""
    m = re.search(r"\{.*?\}", text or "", re.S)
    if not m:
        return None
    try:
        raw = json.loads(m.group(0))
        kcal = int(round(float(raw.get("kcal"))))
        protein = raw.get("protein")
        protein = int(round(float(protein))) if protein not in (None, "") else None
    except (ValueError, TypeError, AttributeError, OverflowError):
        return None
    return {"kcal": kcal, "protein": protein} if 0 < kcal < 5000 else None


def _words(value: Any, top: int, also: str = "") -> list[str]:
    """One per line (or separated by «;», and by ``also``): what the owner wrote in a field, or a list."""
    rows = re.split(rf"[\n;{also}]", value) if isinstance(value, str) else value or []
    return list(dict.fromkeys(str(r).strip()[:top] for r in rows if str(r).strip()))[:60]


def _amount(value: Any, what: str, top: int) -> int | None:
    return number(value, what, whole=True, low=0, high=top)


class Nutrition(Supplements):
    def __init__(self, store, get: Callable[[str, Any], Any], *, tz_name: str = "Europe/Rome", hub=None,
                 on_event: Callable[[str, dict], Any] | None = None):
        self.store = store
        self.get = get
        self.tz = ZoneInfo(tz_name)
        self.hub = hub
        self.on_event = on_event or (lambda *_: None)
        self.dishes = None                   # the dishes he eats (core/dishes.py), told of every meal

    def now(self) -> datetime:
        return occurred.now(self.tz)

    def today(self) -> date:
        return self.now().date()

    # ── diet ────────────────────────────────────────────────────────────────
    def diet(self) -> dict:
        self.store.refresh()
        return {"kcal": None, "protein": None, "target_weight": None, "rules": [], "intolerances": [], "foods": {k: [] for k in FOODS}, "notes": "",
                **(self.store.data("diet", "current") or {})}

    def set_diet(self, body: dict) -> dict:
        old = self.diet()
        data = {"kcal": number(body.get("kcal", old["kcal"]), "kcal", whole=True), "updated_at": now_iso(),
                "protein": number(body.get("protein", old["protein"]), tr("protein"), whole=True, low=0, high=1000) or None,
                "target_weight": number(body.get("target_weight", old["target_weight"]), tr("target weight"), low=0, high=400) or None,
                "rules": _words(body.get("rules", old["rules"]), 200), "notes": str(body.get("notes", old["notes"]) or "")[:2000],
                "intolerances": _words(body.get("intolerances", old["intolerances"]), 60, ",")}
        if data["kcal"] is not None and not 800 <= data["kcal"] <= 6000:
            raise Invalid(tr("kcal per day between 800 and 6000"))
        foods, said = old["foods"], body.get("foods") if isinstance(body.get("foods"), dict) else {}
        new = {k: _words(said.get(k, foods.get(k)), 60, ",") for k in FOODS}
        moved = {f.casefold() for k in said for f in new.get(k, [])}            # a food said now leaves the list it was in
        data["foods"] = {k: [f for f in rows if k in said or f.casefold() not in moved] for k, rows in new.items()}
        self.store.upsert("diet", "current", data)
        self.on_event("changed", {})
        return data

    # ── meals ───────────────────────────────────────────────────────────────
    def add_meal(self, text: str, *, slot: str = "", day: str = "", kcal: Any = None, protein: Any = None,
                 source: str = "manual", place: str = "", mid: str = "", when: datetime | None = None) -> dict:
        text = str(text or "").strip()[:500]
        if not text:
            raise Invalid(tr("what did you eat?"))
        now = when or self.now()
        try:
            d = date.fromisoformat(day[:10]) if day else now.date()
        except ValueError:
            raise Invalid(tr("date YYYY-MM-DD")) from None
        slot = slot if slot in SLOTS else self._slot_now(now, d)
        kcal, protein = _amount(kcal, "kcal", 10_000), _amount(protein, tr("protein"), 1_000)
        place = str(place or "").strip()[:60]
        known = self.dishes.known(text, place) if self.dishes and kcal is None else None      # told once, it keeps its numbers
        meal = {"date": d.isoformat(), "slot": slot, "text": text,
                "kcal": kcal, "protein": protein,
                "estimated": False, "source": source, "at": now_iso()}
        if known and known.get("kcal") is not None:
            meal.update(kcal=known["kcal"], protein=known.get("protein") if protein is None else protein, estimated=bool(known.get("estimated")))
            if known.get("checked"):
                meal.update(text=known["name"], checked=True, **{k: known[k] for k in ("icon", "portion") if known.get(k)},
                            **({"said": text} if known["name"] != text else {}))
        if place:
            meal["place"] = place
        if d == now.date():
            meal["eaten_at"] = now.isoformat(timespec="seconds")
        mid = mid or new_id("m")
        self.store.upsert("meal", mid, meal, at=f"{d.isoformat()}T12:00:00+00:00")
        self._remember(meal)
        logger.info("event=meal_logged slot=%s has_kcal=%s", slot, meal["kcal"] is not None)
        return {**meal, "id": mid}

    def estimate(self, mid: str) -> dict:
        """Oracle turns what he wrote into a standard entry: usual name, portion in words, rough kcal and protein (``estimated``), an icon.
        The owner's numbers win; far from a normal portion they get a ``hint`` he can accept."""
        meal = self.store.data("meal", mid)
        if not meal:
            raise NotFound(tr("meal not found"))
        if meal.get("checked") or not self.hub:
            return {**meal, "id": mid}
        out = parse_dish(self.hub.llm(_DISH.format(text=meal["text"], slot=meal["slot"], language=identity.LANGUAGES.get(i18n.current()[:2], "English"),
                                                   icons="; ".join(f"{k} ({v})" for k, v in ICONS.items())), use_case=ESTIMATE_USE, max_tokens=140, temperature=0))
        now = self.store.data("meal", mid)                       # the model takes a while: deleted, or the owner changed it
        if not out or not now or now["text"] != meal["text"]:
            return {**(now or meal), "id": mid}
        before, now = dict(now), {k: v for k, v in now.items() if k != "id"}
        new = {**now, "checked": True, **{k: out[k] for k in ("icon", "portion") if out[k]}}
        if out["name"] and out["name"] != now["text"]:
            new.update(text=out["name"], said=now["text"])
        if now.get("kcal") is None:
            new.update(kcal=out["kcal"], protein=out["protein"], estimated=True)
        elif not now.get("estimated") and not now["kcal"] / FAR <= out["kcal"] <= now["kcal"] * FAR:
            new["hint"] = {"kcal": out["kcal"], "protein": out["protein"]}
        self.store.upsert("meal", mid, new, at=f"{meal['date']}T12:00:00+00:00")
        if new["text"] != before["text"]:
            self._remember(before, -1)
            self._remember(new)
        else:
            self._remember(new, 0)
        return {**new, "id": mid}

    def _slot_now(self, now: datetime, day: date) -> str:
        """Which meal it is by the hour; something eaten late, or well after that meal, is a snack."""
        slot = guess_slot(now)
        if day != now.date():
            return slot
        if now.hour >= LATE_SNACK_HOUR or now.hour < 4:
            return "snack"
        last = max((str(m.get("eaten_at") or "") for m in self.meals(day.isoformat()) if m["slot"] == slot), default="")
        at = parse_dt(last) if last else None
        return "snack" if at and (now - at).total_seconds() > 90 * 60 else slot

    def set_right(self, mid: str) -> dict:
        """«Use the normal value»: his numbers were far from a normal portion and he agrees."""
        meal = self.store.data("meal", mid)
        if not meal or not meal.get("hint"):
            raise NotFound(tr("meal not found"))
        return self.update_meal(mid, {"kcal": meal["hint"]["kcal"], "protein": meal["hint"].get("protein")})

    def _remember(self, meal: dict, n: int = 1) -> None:
        if self.dishes:
            self.dishes.remember(meal, n)

    def mark_estimated(self, mid: str, **also) -> dict:
        """The numbers come from the assistant (a planned dish), not from the owner."""
        meal = {k: v for k, v in (self.store.data("meal", mid) or {}).items() if k != "id"} | {"estimated": True} | also
        self.store.upsert("meal", mid, meal, at=f"{meal['date']}T12:00:00+00:00")
        return {**meal, "id": mid}

    def update_meal(self, mid: str, body: dict) -> dict:
        meal = self.store.data("meal", mid)
        if not meal:
            raise NotFound(tr("meal not found"))
        before = dict(meal)
        if body.get("slot") in SLOTS:
            meal["slot"] = body["slot"]
        text = str(body.get("text") or "").strip()[:500]
        if text and text != meal["text"]:
            if meal.get("estimated"):                            # the numbers were of the other dish
                meal.update(kcal=None, protein=None, estimated=False)
            meal["text"] = text
            for k in ("icon", "portion", "said", "checked", "hint"):
                meal.pop(k, None)
        for k in ("kcal", "protein"):
            if k in body:
                meal[k] = _amount(body[k], tr("protein") if k == "protein" else k, 10_000)
                meal["estimated"] = False
                meal.pop("hint", None)
        self.store.upsert("meal", mid, meal, at=f"{meal['date']}T12:00:00+00:00")
        if (before["text"], before["slot"]) != (meal["text"], meal["slot"]):
            self._remember(before, -1)
            self._remember(meal)
        else:
            self._remember(meal, 0)
        return {**meal, "id": mid}

    def delete_meal(self, mid: str) -> dict:
        meal = self.store.data("meal", mid)
        if not meal or not self.store.delete("meal", mid):
            raise NotFound(tr("meal not found"))
        self._remember(meal, -1)
        return {"deleted": True}

    def meals(self, day: str = "", days: int = 1) -> list[dict]:
        self.store.refresh()
        end = date.fromisoformat(day[:10]) if day else self.today()
        start = (end - timedelta(days=max(1, days) - 1)).isoformat()
        rows = [{**r["data"], "id": r["id"]} for r in self.store.all("meal")
                if start <= r["data"].get("date", "") <= end.isoformat()]
        order = list(SLOTS)
        return sorted(rows, key=lambda m: (m["date"], order.index(m["slot"]) if m["slot"] in order else 9))

    def day_summary(self, day: date | None = None) -> dict:
        day = day or self.today()
        meals = self.meals(day.isoformat())
        diet = self.diet()
        kcal = sum(m["kcal"] or 0 for m in meals)
        protein = sum(m["protein"] or 0 for m in meals)
        return {"date": day.isoformat(), "meals": meals, "kcal": kcal, "protein": protein,
                "kcal_target": diet["kcal"], "protein_target": diet["protein"],
                "unknown": sum(1 for m in meals if m["kcal"] is None),
                "supplements": self.supplements_today(day), "groups": self.supplement_groups(day)}

    # ── coach of the weekly plan ────────────────────────────────────────────
    def needs(self, start: date, end: date) -> dict:
        t = self.day_summary()
        state = tr("today {0}", t['kcal']) + (f"/{t['kcal_target']}" if t["kcal_target"] else "") + " kcal"
        return {"state": state, "needs": self.supplement_needs()}

    def review(self, start: date, end: date) -> dict:
        days = [start + timedelta(days=i) for i in range((end - start).days)]
        done, due = self.supplement_review(start, end)
        diet, notes = self.diet(), []
        if diet["kcal"]:
            logged = [self.day_summary(d) for d in days]
            logged = [x for x in logged if x["meals"] and not x["unknown"]]
            if logged:
                avg = sum(x["kcal"] for x in logged) / len(logged)
                notes.append(f"average {avg:.0f} kcal over {len(logged)} days (goal {diet['kcal']})")
        return {"done": done, "adherence": round(done / due, 2) if due else None,
                "notes": notes}

    def recap(self, day: date, nxt: date) -> dict:
        y = self.day_summary(day)
        done = []
        if y["meals"]:
            text = tr("{0} meals, {1} kcal", len(y['meals']), y['kcal']) + (tr("goal:: of {0}", y['kcal_target']) if y["kcal_target"] else "")
            if y["unknown"]:
                text += tr(" ({0} without numbers)", y['unknown'])
            done.append({"text": text})
        todo = [g["title"] for g in self.supplement_groups(nxt)]
        low = [tr("{0} is running out", s["name"]) for s in self.running_low()]
        return {"done": done, "next": [{"text": t} for t in ([", ".join(todo[:6])] if todo else []) + low[:3]]}
