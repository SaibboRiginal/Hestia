"""The table: what is meant to be eaten, ideas for the next meal, what to buy (docs/work/2026-12-22-pages-redesign §3.11).

- ``plan`` rows: one dish per day and part of the day («out» = the owner eats out). A dish the owner writes gets its calories
  and what to buy from the model afterwards; without the model it stays with its name only.
- Ideas are proposals: they become ``plan`` rows only when the owner says yes.
- The shopping list is not written anywhere: it is what the dishes still to be eaten need, plus what the owner added. ``shop``
  rows only keep what was bought and until which day it covers, so a food needed again later comes back on the list.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from collections import Counter
from datetime import date, timedelta
from typing import Any

from hestia_common import i18n, identity
from hestia_common.i18n import t as tr
from hestia_common.search import named
from hestia_common.module_kit import Invalid, NotFound, now_iso

from .service import ICONS, SLOTS, Nutrition

logger = logging.getLogger("hestia_demeter.table")

MENU_USE = "demeter.menu"
MAIN = ("lunch", "dinner")
SHARE = {"breakfast": .2, "lunch": .35, "dinner": .35, "snack": .1}      # of the day's calories
UNTIL = {"breakfast": 11, "lunch": 16, "dinner": 24}                     # hour after which that meal is not waited for any more
AHEAD = 14                                                              # days of dishes the shopping list looks at
IDEAS = 3

_MENU = """Choose meals for one person who cooks at home. Normal dishes of everyday life, short names, food in season in {month}.
{facts}
Meals to fill (n | day | part of the day | about how many kcal):
{lines}
{how}{wish}Reply ONLY JSON: {{"meals":[{{"n":1,"text":"name of the dish","kcal":600,"protein":35,"buy":["food to buy"]}}]}}
text and buy in {language}. buy = the main foods, 2-5, one or two words each, no amounts, no salt, oil, spices or water."""

_DISH = """Dish, as a person wrote it: «{text}». Normal portion for one person. Reply ONLY JSON: {{"text":"","kcal":600,"protein":35,"icon":"","buy":["food to buy"]}}
text = the usual name of the dish in {language}, spelled right, at most 6 words, nothing that was not said. icon = one of: {icons}.
buy = the main foods to make it, 2-5, one or two words each, in {language}, no amounts, no salt, oil, spices or water."""


def _json(raw: str | None) -> dict:
    found = re.search(r"\{.*\}", raw or "", re.S)
    try:
        data = json.loads(found.group(0)) if found else None
    except ValueError:
        data = None
    return data if isinstance(data, dict) else {}


def _number(value: Any, top: int) -> int | None:
    try:
        n = int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        return None
    return n if 0 < n <= top else None


def _dish(raw: Any) -> dict:
    """What the model says of a dish, only what can be used."""
    raw = raw if isinstance(raw, dict) else {}
    buy = raw.get("buy") if isinstance(raw.get("buy"), list) else []
    return {"text": str(raw.get("text") or "").strip()[:120], "kcal": _number(raw.get("kcal"), 4999), "protein": _number(raw.get("protein"), 400),
            "icon": raw.get("icon") if raw.get("icon") in ICONS else "", "buy": list(dict.fromkeys(str(b).strip().lower()[:40] for b in buy if isinstance(b, str) and b.strip()))[:8]}


def item_id(text: str) -> str:
    return hashlib.sha1(" ".join(text.casefold().split()).encode()).hexdigest()[:12]


class Table:
    def __init__(self, food: Nutrition):
        self.food = food

    @property
    def store(self):
        return self.food.store

    # ── small pieces ────────────────────────────────────────────────────────
    def _day(self, value: Any) -> date:
        if not value:
            return self.food.today()
        try:
            return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])
        except ValueError:
            raise Invalid(tr("date YYYY-MM-DD")) from None

    def _slot(self, value: Any, day: date) -> str:
        if value in SLOTS:
            return value
        if value:
            raise Invalid(tr("Which meal? Breakfast, lunch, dinner or snack."))
        return (self.next_slot(day) or "dinner") if day == self.food.today() else "dinner"

    def monday(self, day: date) -> date:
        return day - timedelta(days=day.weekday())

    def plans(self, start: date, end: date) -> dict[tuple[str, str], dict]:
        return {(p["date"], p["slot"]): p for p in self.store.items("plan") if start.isoformat() <= p.get("date", "") <= end.isoformat()}

    def next_slot(self, day: date | None = None, meals: list[dict] | None = None) -> str | None:
        """The meal that comes now: not eaten yet and not too late for it."""
        day = day or self.food.today()
        if day != self.food.today():
            return None
        eaten = {m["slot"] for m in (self.food.meals(day.isoformat()) if meals is None else meals)}
        hour, order = self.food.now().hour, list(UNTIL)
        return next((s for i, s in enumerate(order) if hour < UNTIL[s] and not eaten & set(order[i:])), None)

    def training(self, day: date, trained: bool | None = None) -> bool | None:
        """Did he train that day, or is there a workout in the weekly plan? None = nobody knows."""
        if not self.food.hub:
            return None
        if self.trained(day) if trained is None else trained:
            return True
        if day != self.food.today():
            return None
        try:
            got = self.food.hub.ok("chronos", "GET", "api/agenda/coach/today", timeout=4) or {}
            return any(i.get("domain") == "fitness" and i.get("status") not in ("skipped", "missed") for i in got.get("items") or [])
        except Exception as exc:
            logger.warning("[🔄] event=training_day_unknown error=%s fallback=every_day", exc)
            return None

    def trained(self, day: date) -> bool:
        """Something was really done that day: a workout, a run."""
        if not self.food.hub:
            return False
        try:
            got = self.food.hub.ok("hercules", "GET", "api/module/day", query={"day": day.isoformat()}, timeout=4) or {}
            return any(str(s.get("id", "")).startswith("done:") for s in got.get("steps") or [])
        except Exception as exc:
            logger.warning("[🔄] event=trained_unknown error=%s fallback=weekly_plan", exc)
            return False

    # ── today ───────────────────────────────────────────────────────────────
    def today(self, day: str | date = "") -> dict:
        """The page: what was eaten, what is left, the meal that comes with its dish or an idea already prepared."""
        d = self._day(day)
        s = self.food.day_summary(d)
        slot, trained = self.next_slot(d, s["meals"]), self.trained(d)
        training = True if trained else self.training(d, trained)
        eaten = {m["slot"] for m in s["meals"]}
        only = [x for x in s["supplements"] if training is False and x["training_days_only"] and not x["taken"]]
        if only:                                              # he may still train: they wait with the ones taken when needed
            s["supplements"] = [x for x in s["supplements"] if x["taken"] or not x["training_days_only"]]
            s["groups"] = self.food.supplement_groups(d, s["supplements"])
        idea = self.store.data("idea", f"{d}-{slot}") if slot else None
        return {**s, "slot": slot, "training": training, "trained": trained,
                "left": None if s["kcal_target"] is None else s["kcal_target"] - s["kcal"],
                "protein_left": None if s["protein_target"] is None else s["protein_target"] - s["protein"],
                "as_needed": [{k: x[k] for k in ("id", "name", "dose", "left", "days_left", "photo")} for x in self.food.as_needed()]
                + [{**{k: x[k] for k in ("id", "name", "dose", "left", "days_left", "photo", "moment")}, "training": True} for x in only],
                "usual": self.food.dishes.habit("breakfast") if slot == "breakfast" and self.food.dishes else None,
                "planned": [p for (_, k), p in sorted(self.plans(d, d).items(), key=lambda x: list(SLOTS).index(x[0][1])) if k not in eaten],
                "idea": self._idea_view(idea)}

    # ── the week ────────────────────────────────────────────────────────────
    def week(self, start: str | date = "") -> dict:
        now = self.food.today()
        first = self.monday(self._day(start))
        last = first + timedelta(days=6)
        plans, meals = self.plans(first, last), self.food.meals(last.isoformat(), 7)
        proposal = self._proposal(first)
        days = []
        for i in range(7):
            d = first + timedelta(days=i)
            cells = {}
            for s in SLOTS:
                ate = [m for m in meals if m["date"] == d.isoformat() and m["slot"] == s]
                p = plans.get((d.isoformat(), s))
                if ate or p or s != "snack":
                    cells[s] = {"eaten": [m["text"] for m in ate], "icon": next((m["icon"] for m in ate if m.get("icon")), "") or (p or {}).get("icon") or "", "plan": p, "idea": None if ate or p else proposal.get((d.isoformat(), s))}
            days.append({"date": d.isoformat(), "cells": cells})
        holes = [(x["date"], s) for x in days if x["date"] >= now.isoformat() for s in MAIN
                 if not x["cells"][s]["eaten"] and not x["cells"][s]["plan"] and not (x["date"] == now.isoformat() and self.food.now().hour >= UNTIL[s])]
        return {"from": first.isoformat(), "today": now.isoformat(), "days": days, "holes": [{"date": d, "slot": s} for d, s in holes],
                "ideas": len(proposal), "slots": [s for s in ("breakfast", "lunch", "snack", "dinner") if s != "snack" or any(x["cells"].get(s) for x in days)]}

    def put(self, day: Any, slot: str, *, text: str = "", out: bool = False, people: Any = None, dish: dict | None = None, by: str = "owner") -> dict:
        d = self._day(day)
        slot = self._slot(slot, d)
        text = str(text or "").strip()[:120]
        if not text and not out:
            raise Invalid(tr("What do you want to eat?"))
        pid = f"{d.isoformat()}-{slot}"
        old = self.store.data("plan", pid) or {}
        same = not out and old.get("text", "").casefold() == text.casefold()
        known = dish or ({k: old.get(k) for k in ("kcal", "protein", "buy", "icon")} if same else {})
        data = {"date": d.isoformat(), "slot": slot, "text": text, "out": bool(out), "people": _number(people, 30) if people is not None else old.get("people"),
                "kcal": known.get("kcal"), "protein": known.get("protein"), "buy": [] if out else known.get("buy") or [], "icon": known.get("icon") or "", "by": by, "at": now_iso()}
        self.store.upsert("plan", pid, data, at=f"{d.isoformat()}T12:00:00+00:00")
        return {**data, "id": pid}

    def describe(self, pid: str) -> dict | None:
        """Calories and shopping of a dish the owner wrote (in the background; the dish is already on the table)."""
        p = self.store.data("plan", pid)
        if not p or p.get("out") or p.get("buy") or not self.food.hub:
            return p
        got = _dish(_json(self.food.hub.llm(_DISH.format(text=p["text"], language=self._language(), icons=", ".join(ICONS)), use_case=MENU_USE, max_tokens=160, temperature=0)))
        now = self.store.data("plan", pid)
        if not now or now["text"] != p["text"] or not (got["buy"] or got["kcal"]):
            return now
        data = {**{k: v for k, v in now.items() if k != "id"}, "kcal": now.get("kcal") or got["kcal"], "protein": now.get("protein") or got["protein"], "buy": got["buy"], "icon": got["icon"], "text": got["text"] or now["text"]}
        self.store.upsert("plan", pid, data, at=f"{now['date']}T12:00:00+00:00")
        return {**data, "id": pid}

    def remove(self, day: Any, slot: str) -> dict:
        d = self._day(day)
        old = self.store.data("plan", f"{d}-{slot}")
        if not old or not self.store.delete("plan", old["id"]):
            raise NotFound(tr("Nothing planned for that meal."))
        return old

    def eat(self, day: Any, slot: str) -> dict:
        """The planned dish was eaten: it becomes a meal, with the calories of the plan."""
        d = self._day(day)
        p = self.store.data("plan", f"{d}-{slot}")
        if not p or p.get("out"):
            raise NotFound(tr("Nothing planned for that meal."))
        meal = self.food.add_meal(p["text"], slot=p["slot"], day=p["date"], kcal=p.get("kcal"), protein=p.get("protein"), source="plan")
        if meal["kcal"] is None:
            return meal
        return self.food.mark_estimated(meal["id"], **({"icon": p["icon"], "checked": True} if p.get("icon") else {}))

    # ── ideas ───────────────────────────────────────────────────────────────
    @staticmethod
    def _language() -> str:
        return identity.LANGUAGES.get(i18n.current()[:2], "English")

    def _facts(self, day: date) -> str:
        diet, now = self.food.diet(), self.food.today()
        rows = [f"Per day: {diet['kcal']} kcal" + (f", {diet['protein']} g protein" if diet["protein"] else "") if diet["kcal"] else "",
                "Rules, always respected: " + "; ".join(diet["rules"]) if diet["rules"] else "",
                "Intolerances, never in any dish: " + ", ".join(diet["intolerances"]) if diet["intolerances"] else "",
                "Never use: " + ", ".join(diet["foods"]["no"]) if diet["foods"]["no"] else "",
                "Rarely and little: " + ", ".join(diet["foods"]["careful"]) if diet["foods"]["careful"] else "",
                "Good choices: " + ", ".join(diet["foods"]["yes"][:30]) if diet["foods"]["yes"] else "",
                f"Goal weight: {diet['target_weight']:g} kg" if diet["target_weight"] else "", f"Notes: {diet['notes'][:400]}" if diet["notes"] else ""]
        near = [m["text"] for m in self.food.meals(now.isoformat(), 6) if m["slot"] in MAIN][-10:]
        near += [p["text"] for p in self.plans(now, now + timedelta(days=9)).values() if p["text"]]
        if near:
            rows.append("Eaten lately or already planned, do not repeat: " + "; ".join(dict.fromkeys(near)))
        if day == now and self.training(now):
            rows.append("Today there is a workout or it was just done: more protein, and carbohydrates after it.")
        return "\n".join(r for r in rows if r)

    def _kcal(self, day: date, slot: str) -> int:
        diet = self.food.diet()
        goal = round((diet["kcal"] or 2000) * SHARE[slot], -1)
        if day == self.food.today() and slot == "dinner" and diet["kcal"]:
            s = self.food.day_summary(day)
            if s["meals"] and not s["unknown"]:
                return max(250, min(1200, diet["kcal"] - s["kcal"]))
        return int(goal)

    def _ask(self, wanted: list[tuple[date, str]], *, wish: str = "", same: bool = False) -> list[tuple[int, dict]]:
        if not self.food.hub:
            return []
        lines = "\n".join(f"{n} | {d.strftime('%A %d')} | {s} | {self._kcal(d, s)}" for n, (d, s) in enumerate(wanted, 1))
        raw = self.food.hub.llm(_MENU.format(
            month=self.food.today().strftime("%B"), facts=self._facts(wanted[0][0]), lines=lines, language=self._language(),
            how="They are alternatives for the SAME meal: make them really different.\n" if same else "Vary from one day to the next; reuse foods bought once.\n",
            wish=f"What the person asks: {wish.strip()[:300]}\n" if wish.strip() else ""), use_case=MENU_USE, max_tokens=140 * len(wanted) + 200, temperature=.8)
        got = _json(raw).get("meals")
        out = []
        for m in got if isinstance(got, list) else []:
            dish, n = _dish(m), str(m.get("n") if isinstance(m, dict) else "").strip()      # "1" is as good as 1
            if dish["text"] and n.isdigit() and 1 <= int(n) <= len(wanted):
                out.append((int(n) - 1, dish))
        if not out:
            logger.warning("[🔄] event=menu_ideas_empty meals=%d fallback=owner_writes", len(wanted))
        return out

    @staticmethod
    def _idea_view(row: dict | None) -> dict | None:
        options = (row or {}).get("options") or []
        return {**options[row.get("n", 0) % len(options)], "date": row["date"], "slot": row["slot"], "more": len(options) - 1} if options else None

    def ideas(self, day: Any = "", slot: str = "", *, wish: str = "", again: bool = False) -> dict:
        """Up to three ideas for one meal, kept until that meal; ``again`` = the next one, new ones after the last."""
        d = self._day(day)
        slot = self._slot(slot, d)
        iid = f"{d}-{slot}"
        row = self.store.data("idea", iid)
        if row and not wish and (not again or row.get("n", 0) + 1 < len(row["options"])):
            if again:
                row["n"] = row.get("n", 0) + 1
                self.store.upsert("idea", iid, {k: v for k, v in row.items() if k != "id"}, at=f"{d}T12:00:00+00:00")
            return {"options": row["options"], "idea": self._idea_view(row), "date": d.isoformat(), "slot": slot}
        seen = [o["text"] for o in (row or {}).get("options", [])]
        got = [dish for _, dish in self._ask([(d, slot)] * IDEAS, same=True, wish=" ".join(filter(None, [wish, f"Not these: {'; '.join(seen)}." if seen else ""])))]
        if not got:
            return {"options": [], "idea": None, "date": d.isoformat(), "slot": slot}
        row = {"date": d.isoformat(), "slot": slot, "options": got, "n": 0, "at": now_iso()}
        self.store.upsert("idea", iid, row, at=f"{d}T12:00:00+00:00")
        return {"options": got, "idea": self._idea_view(row), "date": d.isoformat(), "slot": slot}

    def _proposal(self, monday: date) -> dict[tuple[str, str], dict]:
        row = self.store.data("proposal", monday.isoformat()) or {}
        return {(m["date"], m["slot"]): m for m in row.get("meals") or []}

    def propose(self, start: Any = "", wish: str = "") -> dict:
        """Dishes for the empty lunches and dinners of a week: shown, not planned, until the owner says yes."""
        w = self.week(start)
        holes = [(date.fromisoformat(h["date"]), h["slot"]) for h in w["holes"]]
        if holes:
            meals = [{**dish, "date": holes[i][0].isoformat(), "slot": holes[i][1]} for i, dish in dict(self._ask(holes, wish=wish)).items()]
            if meals:
                self.store.upsert("proposal", w["from"], {"meals": meals, "at": now_iso()}, at=f"{w['from']}T12:00:00+00:00")
                return self.week(start)
        return w

    def answer(self, start: Any = "", yes: bool = True) -> dict:
        """Yes = the proposed dishes go on the table (where it is still empty); no = they disappear."""
        monday = self.monday(self._day(start))
        proposal, taken = self._proposal(monday), self.plans(monday, monday + timedelta(days=6))
        kept = []
        for (d, s), m in proposal.items() if yes else ():
            if (d, s) not in taken and d >= self.food.today().isoformat():
                kept.append(self.put(d, s, text=m["text"], dish=m, by="assistant")["id"])
        if proposal:
            self.store.delete("proposal", monday.isoformat())
        return {"kept": len(kept), "ids": kept, **self.week(start)}

    # ── shopping ────────────────────────────────────────────────────────────
    def shopping(self) -> dict:
        now = self.food.today()
        eaten = {(m["date"], m["slot"]) for m in self.food.meals(now.isoformat())}
        rows: dict[str, dict] = {}
        last = ""
        for (d, s), p in sorted(self.plans(now, now + timedelta(days=AHEAD)).items()):
            if (d, s) in eaten or p.get("out"):
                continue
            last = max(last, d)
            for food in p.get("buy") or []:
                x = rows.setdefault(item_id(food), {"text": food, "for": [], "until": d, "mine": False})
                x["until"] = max(x["until"], d)
                if p["text"] not in x["for"]:
                    x["for"].append(p["text"])
        for r in self.store.items("shop"):
            if r.get("mine") and (not r.get("bought") or r["bought"] >= now.isoformat()):
                x = rows.setdefault(r["id"], {"text": r["text"], "for": [], "until": now.isoformat(), "mine": True})
                x["mine"] = True
        state = {r["id"]: r for r in self.store.items("shop")}
        items = [{**x, "id": k, "done": (state.get(k) or {}).get("bought", "") >= x["until"] if (state.get(k) or {}).get("bought") else False} for k, x in rows.items()]
        return {"items": sorted(items, key=lambda x: (x["done"], x["until"], x["text"])), "left": sum(1 for x in items if not x["done"]), "until": last or None}

    def _find(self, ref: str) -> dict:
        items = self.shopping()["items"]
        hits = [x for x in items if x["id"] == ref] or named(ref, items, lambda x: x["text"])
        if not hits:
            raise NotFound(tr("«{0}» is not on the list.", ref))
        return hits[0]

    def buy(self, ref: str, done: bool = True) -> dict:
        x = self._find(ref)
        old = self.store.data("shop", x["id"]) or {}
        self.store.upsert("shop", x["id"], {"text": x["text"], "mine": bool(old.get("mine")), "bought": x["until"] if done else None, "at": now_iso()})
        return {**x, "done": done}

    def add(self, text: str) -> list[dict]:
        """«milk, eggs» → two things on the list."""
        names = [t.strip()[:60] for t in re.split(r"[,;\n]", str(text or "")) if t.strip()][:30]
        if not names:
            raise Invalid(tr("What should be bought?"))
        rows = [{"kind": "shop", "id": item_id(n), "data": {"text": n, "mine": True, "bought": None, "at": now_iso()}} for n in names]
        self.store.write(list({r["id"]: r for r in rows}.values()))
        return [{"id": r["id"], "text": r["data"]["text"]} for r in rows]

    def drop(self, ref: str) -> dict:
        """Off the list: a thing the owner added is deleted, one a dish needs counts as already at home."""
        x = self._find(ref)
        if x["mine"] and not x["for"]:
            self.store.delete("shop", x["id"])
            return x
        return self.buy(x["id"])

    # ── how it is going ─────────────────────────────────────────────────────
    def history(self, days: int = 30) -> dict:
        days = max(7, min(int(days), 120))
        end, diet = self.food.today(), self.food.diet()
        meals = self.food.meals(end.isoformat(), days)
        by: dict[str, list[dict]] = {}
        for m in meals:
            by.setdefault(m["date"], []).append(m)
        rows = []
        for i in range(days):
            d = (end - timedelta(days=days - 1 - i)).isoformat()
            mine = by.get(d, [])
            rows.append({"date": d, "meals": len(mine), "what": [m["text"] for m in mine], "kcal": sum(m["kcal"] or 0 for m in mine),
                         "protein": sum(m["protein"] or 0 for m in mine), "unknown": sum(1 for m in mine if m["kcal"] is None)})
        whole = [r for r in rows if r["meals"] >= 2 and not r["unknown"] and r["date"] < end.isoformat()]     # today is not finished
        words = Counter(" ".join(m["text"].casefold().split()) for m in meals)
        names = {" ".join(m["text"].casefold().split()): m["text"] for m in meals}
        return {"days": rows, "whole": len(whole), "kcal_target": diet["kcal"], "protein_target": diet["protein"],
                "kcal": round(sum(r["kcal"] for r in whole) / len(whole)) if whole else None,
                "protein": round(sum(r["protein"] for r in whole) / len(whole)) if whole else None,
                "often": [{"text": names[k], "times": n} for k, n in words.most_common(6) if n > 1]}


__all__ = ["Table", "MENU_USE", "MAIN", "item_id"]
