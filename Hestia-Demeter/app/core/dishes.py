"""The dishes he eats (docs/work/2026-12-24-day-in-one-tap §3.5): a dish told once stays that dish, also per restaurant.

Rough numbers, never grams: the first time the assistant estimates them, then the same dish has the same numbers until he says
others. A ``dish`` row = name + place + kcal/protein + how often in each part of the day; it is written by every meal logged.
Also here: the living card and the steps of the table on the path of the day.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from collections import Counter
from datetime import date, timedelta
from typing import Any

from hestia_common import tiles
from hestia_common.day_steps import call, step
from hestia_common.i18n import t as tr
from hestia_common.module_kit import Invalid, NotFound, now_iso, parse_dt

from .service import SLOTS, Nutrition, _amount
from .table import MAIN, UNTIL, Table

PHOTO_USE = "demeter.dish_photo"
SEED_DAYS = 120
RANK = {"breakfast": 30, "lunch": 30, "snack": 30, "dinner": 120}        # minutes after the beginning of its part of the day
SUPPLEMENT_RANK = {"morning": 35, "midday": 40, "evening": 200}
PARTS = ("morning", "midday", "afternoon", "evening", "any")
PART = {"breakfast": "morning", "lunch": "midday", "snack": "afternoon", "dinner": "evening"}
HOURS = {"breakfast": (5, 12), "lunch": (11, 17), "snack": (0, 24), "dinner": (17, 24)}     # a meal written down later has no hour
STEP_TITLES = {"breakfast": "Breakfast", "lunch": "Lunch", "dinner": "Dinner", "snack": "Snack"}


def _key(text: str) -> str:
    return " ".join(str(text or "").casefold().split())


def dish_id(name: str, place: str = "") -> str:
    return "d-" + hashlib.sha1(f"{_key(name)}|{_key(place)}".encode()).hexdigest()[:14]


class Dishes:
    def __init__(self, food: Nutrition, table: Table, api: str):
        self.food = food
        self.table = table
        self.api = api
        food.dishes = self

    @property
    def store(self):
        return self.food.store

    # ── remembering ─────────────────────────────────────────────────────────
    def known(self, text: str, place: str = "") -> dict | None:
        """The dish with this name: at this place, otherwise the one of the same name eaten most."""
        self.store.refresh()
        here = self.store.data("dish", dish_id(text, place))
        if here:
            return here
        same = [d for d in self.store.items("dish") if _key(text) in (_key(d["name"]), *(d.get("said") or []))]
        same = [d for d in same if _key(d.get("place") or "") == _key(place)] if place else same
        return max(same, key=lambda d: d.get("uses") or 0) if same else None

    def _write(self, d: dict) -> dict:
        did = dish_id(d["name"], d.get("place") or "")
        data = {k: v for k, v in d.items() if k != "id"} | {"updated_at": now_iso()}
        self.store.upsert("dish", did, data, ref_id=_key(d.get("place") or "") or None, at=data.get("last_at"))
        return {**data, "id": did}

    def remember(self, meal: dict, n: int = 1) -> None:
        """One meal more (``n`` = 0: only its numbers changed, -1: it was taken back)."""
        text, place = str(meal.get("text") or "").strip(), str(meal.get("place") or "")
        if not text or len(text) > 120:            # a whole story is not a dish
            return
        old = self.store.data("dish", dish_id(text, place))
        if not old and n < 1:
            return
        d = old or {"name": text, "place": place, "kcal": None, "protein": None, "estimated": False, "uses": 0, "slots": {}, "last_at": None}
        if n < 0 and (d.get("uses") or 0) <= 1:
            self.store.delete("dish", d["id"])
            return
        slots = dict(d.get("slots") or {})
        slots[meal["slot"]] = max(0, slots.get(meal["slot"], 0) + n)
        d = {**d, "uses": max(1, (d.get("uses") or 0) + n), "slots": slots}
        if n >= 0:
            if meal.get("kcal") is not None and (d.get("kcal") is None or d.get("estimated") or not meal.get("estimated")):
                d.update(kcal=meal["kcal"], protein=meal.get("protein"), estimated=bool(meal.get("estimated")))
            d.update({k: meal[k] for k in ("icon", "portion", "checked") if meal.get(k)})
            if meal.get("said"):                   # told the same way again, it is this dish
                d["said"] = list(dict.fromkeys([*(d.get("said") or []), _key(meal["said"])]))[-12:]
            d["last_at"] = max(str(d.get("last_at") or ""), f"{meal['date']}T12:00:00+00:00")
        self._write(d)

    def _seed(self) -> None:
        """The first time: the dishes of the meals already written."""
        if self.store.data("dish_seed", "done"):
            return
        for m in self.food.meals("", SEED_DAYS):
            self.remember(m)
        self.store.upsert("dish_seed", "done", {"at": now_iso()})

    # ── choosing ────────────────────────────────────────────────────────────
    def usual(self, slot: str = "", place: str = "", limit: int = 12) -> dict:
        """The page «What did you eat?»: the dishes of this part of the day, the ones eaten most first, and the places."""
        self.store.refresh()
        self._seed()
        now = self.food.now()
        slot = slot if slot in SLOTS else self.table.next_slot() or ("snack" if now.hour < 18 else "dinner")
        rows = self.store.items("dish")
        recent = (self.food.today() - timedelta(days=60)).isoformat()

        def score(d: dict) -> tuple:
            return ((d.get("slots") or {}).get(slot, 0) * 3 + (d.get("uses") or 0) * (.4 if slot in d.get("slots", {}) else .1), str(d.get("last_at") or "") > recent, str(d.get("last_at") or ""))
        rows.sort(key=score, reverse=True)
        places = Counter()
        for d in rows:
            if d.get("place"):
                places[d["place"]] += d.get("uses") or 1
        shown = [d for d in rows if _key(d.get("place") or "") == _key(place)] if place else rows
        s = self.food.day_summary()
        planned = self.store.data("plan", f"{self.food.today()}-{slot}")
        return {"slot": slot, "slots": [{"id": k, "name": tr(v)} for k, v in SLOTS.items()], "place": place,
                "places": [p for p, _ in places.most_common(8)], "dishes": shown[:max(1, min(60, limit))],
                "planned": planned if planned and planned.get("text") and slot not in {m["slot"] for m in s["meals"]} else None,
                "today": {k: s[k] for k in ("meals", "kcal", "kcal_target", "unknown")}, "updated_at": now_iso()}

    def habit(self, slot: str) -> dict | None:
        """What he usually has at that meal: eaten there twice at least, most often in the last two months."""
        recent = (self.food.today() - timedelta(days=60)).isoformat()
        rows = [d for d in self.store.items("dish") if (d.get("slots") or {}).get(slot, 0) >= 2 and str(d.get("last_at") or "") > recent]
        return max(rows, key=lambda d: d["slots"][slot], default=None)

    def eat(self, body: dict) -> dict:
        """One meal from the phone: ``id`` (made there, sent twice = saved once), ``dish`` or ``text``, ``place``, ``slot``, ``at``."""
        mid = str(body.get("id") or "")[:80]
        old = self.store.data("meal", mid) if mid else None
        if old:
            return {**old, "already": True}
        d = self.store.data("dish", str(body.get("dish") or "")) if body.get("dish") else None
        if body.get("dish") and not d and not body.get("text"):
            raise NotFound(tr("I don't know this dish any more"))
        when = parse_dt(body.get("at")) if body.get("at") else None
        when = min(when.astimezone(self.food.tz), self.food.now()) if when else None
        return self.food.add_meal(d["name"] if d else body.get("text", ""), slot=str(body.get("slot") or ""), day=str(body.get("date") or ""),
                                  kcal=body.get("kcal"), protein=body.get("protein"), place=str((d or {}).get("place") or body.get("place") or ""),
                                  mid=mid, when=when, source="tap")

    def edit(self, did: str, body: dict) -> dict:
        d = self.store.data("dish", did)
        if not d:
            raise NotFound(tr("I don't know this dish any more"))
        name = str(body.get("name") or d["name"]).strip()[:120]
        place = str(body.get("place", d.get("place")) or "").strip()[:60]
        new = {**d, "name": name, "place": place}
        for k in ("kcal", "protein"):
            if k in body:
                new[k] = _amount(body[k], tr("protein") if k == "protein" else k, 10_000)
                new["estimated"] = False
        if dish_id(name, place) != did:
            self.store.delete("dish", did)
        return self._write(new)

    def forget(self, did: str) -> dict:
        if not self.store.delete("dish", did):
            raise NotFound(tr("I don't know this dish any more"))
        return {"deleted": True}

    # ── a picture of the plate, only if he wants ────────────────────────────
    def read_photo(self, upload: dict) -> dict:
        """What is on the plate, with rough numbers. Nothing is saved: he looks at it and taps."""
        from hestia_common import photos
        raw, mime = photos.process(photos.decode(upload, 15)[0])["medium"]
        prompt = ("Food on the picture. Name it like a dish of a menu, short, in " + self.table._language() + ". Rough numbers for the whole portion. "
                  'Reply ONLY JSON: {"text": "name", "kcal": 600, "protein": 30}. No food on it: {"text": ""}.')
        out = self.food.hub.ok("oracle", "POST", "api/llm/chat", timeout=90, body={
            "use_case": PHOTO_USE, "temperature": 0, "max_tokens": 200, "messages": [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(raw).decode()}"}}]}]}) or {}
        text = (out.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        if isinstance(text, list):
            text = " ".join(str(x.get("text", "")) for x in text if isinstance(x, dict))
        found = re.search(r"\{.*?\}", str(text), re.S)
        try:
            got = json.loads(found.group(0)) if found else {}
        except ValueError:
            got = {}
        name = str(got.get("text") or "").strip()[:120] if isinstance(got, dict) else ""
        if not name:
            raise Invalid(tr("I see no dish in this picture"))
        num = lambda k, top: int(got[k]) if isinstance(got.get(k), (int, float)) and 0 < got[k] <= top else None   # noqa: E731
        return {"text": name, "kcal": num("kcal", 4999), "protein": num("protein", 400), "known": self.known(name)}

    # ── the owner's day ─────────────────────────────────────────────────────
    def tile(self) -> dict:
        s = self.food.day_summary()
        about = "" if not s["meals"] else f"{s['kcal']}"
        if not s["kcal_target"]:
            return tiles.tile(tr("kcal so far") if s["meals"] else tr("What did you eat?"), value=about)
        return tiles.tile(tr("of {0} kcal", s["kcal_target"]), value=str(s["kcal"]), figure=tiles.fill(s["kcal"], s["kcal_target"]))

    def _hour(self, meal: dict, slot: str) -> str:
        at = parse_dt(meal.get("eaten_at")) if meal.get("eaten_at") else None
        first, last = HOURS[slot]
        return str(meal["eaten_at"]) if at and first <= at.astimezone(self.food.tz).hour < last else ""

    def steps(self, day: date) -> list[dict]:
        meals = self.food.meals(day.isoformat())
        out = []
        for slot in SLOTS:
            ate = [m for m in meals if m["slot"] == slot]
            if ate:
                kcal = sum(m["kcal"] or 0 for m in ate)
                out.append(step(f"meal:{slot}", ", ".join(dict.fromkeys(m["text"] for m in ate))[:120], detail=tr("about {0} kcal", kcal) if kcal else "", icon=ate[0].get("icon") or "bowl",
                                page="eat", at=self._hour(ate[-1], slot), slot=PART[slot], rank=RANK[slot], state="done"))
        if day < self.food.today():
            took = [{**x, "extra": x["moment"] not in PARTS} for x in self.food.supplements_today(day) if x["taken"]]       # only what was done
            return out + self._supplement_steps(day, took)
        eaten = {m["slot"] for m in meals}
        plans = self.table.plans(day, day)
        late = {s for s in SLOTS if day == self.food.today() and self.food.now().hour >= UNTIL.get(s, 24)}
        for slot in ("breakfast", *MAIN, "snack"):
            p = plans.get((day.isoformat(), slot)) or {}
            if slot in eaten or slot in late or slot == "snack" and not p:
                continue
            usual = self.habit(slot) if slot == "breakfast" and not p else None
            planned = p.get("text") or (tr("eating out") if p.get("out") else tr("{0}, as usual", usual["name"]) if usual else "")
            out.append(step(f"meal:{slot}", tr(STEP_TITLES[slot]), detail=planned or ("" if slot == "breakfast" else tr("what you like, or an idea of mine")),
                            icon=p.get("icon") or (usual or {}).get("icon") or ("cup" if slot == "breakfast" else "bowl"), page="eat",
                            slot=PART[slot], rank=RANK[slot], label=tr("I ate it") if p.get("text") or usual else tr("Write it down"),
                            do=call("POST", f"{self.api}/plan/eaten", {"date": day.isoformat(), "slot": slot}) if p.get("text")
                            else call("POST", f"{self.api}/eat", {"dish": usual["id"], "text": usual["name"], "slot": slot, "date": day.isoformat()}) if usual else None))
        rows = self.food.supplements_today(day)
        if any(x["training_days_only"] and not x["taken"] for x in rows) and self.table.training(day) is False:
            rows = [x for x in rows if x["taken"] or not x["training_days_only"]]
        return out + self._supplement_steps(day, rows)

    def _supplement_steps(self, day: date, rows: list[dict]) -> list[dict]:
        """One step per group (one tap), and what was taken because it was needed."""
        base, today = f"{self.api}/supplements/groups", day == self.food.today()
        out = [step(f"supplements:{g['key']}", g["title"], detail=", ".join(x["name"] for x in g["items"] if x["taken"] or not g["done"])[:160], icon="pill",
                    page="supplements", slot=g["moment"], rank=SUPPLEMENT_RANK.get(g["moment"], 60), state="done" if g["done"] else "open", label=tr("Taken"),
                    at=g["at"] or "" if g["done"] and today else "", need=f"supplements.{g['key']}",
                    do=call("POST", f"{base}/take", {"group": g["key"], "date": day.isoformat()}),
                    undo=call("DELETE", f"{base}/take?group={g['key']}&date={day.isoformat()}")) for g in self.food.supplement_groups(day, rows)]
        return out + [step(f"supplement:{x['id']}", x["name"], detail=x["dose"], icon="pill", page="supplements", rank=60, state="done", at=x["at"] if today else "")
                      for x in rows if x["moment"] not in PARTS]
