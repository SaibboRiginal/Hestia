"""Aphrodite — how the clients look («Look», dossier docs/work/2026-10-24-whole-cindy-brainstorm W5 A2).

Profiles (palette, a light effect, a background); the characters on the clients are in ``characters.py``. Aphrodite decides
by itself which profile is on: a special moment of today pushed by the calendar (the owner's birthday, the owner's
important events), then the holidays (Christmas, New Year, Valentine's Day, Easter, Halloween…), then the season.
Marko's only switch is per client: ``auto`` off = the standard look. The assistant's figure and the pet are per-client choices. Pictures are
asked to the image module (``POST /api/images/jobs`` with a callback here); clients only read ``GET /now``.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from typing import Any, Callable
from zoneinfo import ZoneInfo

from hestia_common.module_kit import Invalid, NotFound, new_id, now_iso
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

from .characters import NONE, Characters
from .studio import Studio

logger = logging.getLogger("hestia_aphrodite.service")

EFFECTS = ("none", "snow", "leaves", "petals", "sun", "hearts", "confetti", "pumpkins", "stars", "fireworks")
CLIENTS = {"webui": "Site"}


def easter(year: int) -> date:
    """Gregorian Easter (anonymous algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    return date(year, month, (h + l - 7 * m + 114) % 31 + 1)


# key: (name, palette, effect, background prompt). Palettes are accents over the client's own light/dark theme.
BUILTIN: dict[str, dict] = {
    "standard": {"name": "Standard", "palette": {}, "effect": "none", "prompt": ""},
    "birthday": {"name": "Birthday", "palette": {"accent": "#D97706", "accent2": "#DB2777"}, "effect": "confetti",
                   "prompt": "soft festive birthday background, balloons, warm light, minimal, no text"},
    "event": {"name": "Special day", "palette": {"accent": "#7C3AED"}, "effect": "stars",
               "prompt": "soft celebratory background, gentle sparkles, minimal, no text"},
    "new_year": {"name": "New Year", "palette": {"accent": "#CA8A04", "accent2": "#1E3A8A"}, "effect": "fireworks",
                  "prompt": "new year night, gold fireworks, elegant minimal, no text"},
    "christmas": {"name": "Christmas", "palette": {"accent": "#B91C1C", "accent2": "#166534"}, "effect": "snow",
               "prompt": "cozy christmas, warm lights, snow, minimal illustration, no text"},
    "valentines": {"name": "Valentine's Day", "palette": {"accent": "#DB2777"}, "effect": "hearts",
                      "prompt": "soft pink hearts, minimal, no text"},
    "easter": {"name": "Easter", "palette": {"accent": "#65A30D", "accent2": "#EAB308"}, "effect": "petals",
               "prompt": "spring easter, pastel flowers, minimal, no text"},
    "halloween": {"name": "Halloween", "palette": {"accent": "#EA580C", "accent2": "#6D28D9"}, "effect": "pumpkins",
                  "prompt": "friendly halloween, pumpkins, purple dusk, minimal illustration, no text"},
    "spring": {"name": "Spring", "palette": {"accent": "#16A34A"}, "effect": "petals", "prompt": ""},
    "summer": {"name": "Summer", "palette": {"accent": "#0284C7"}, "effect": "sun", "prompt": ""},
    "autumn": {"name": "Autumn", "palette": {"accent": "#C2410C"}, "effect": "leaves", "prompt": ""},
    "winter": {"name": "Winter", "palette": {"accent": "#2563EB"}, "effect": "none", "prompt": ""},
}


# What a theme hangs on the home page: a garland under the bar on top, something lying on the cards. Plain names, the client
# draws them. A look made by the owner takes them from the effect it chose.
DECOR: dict[str, dict] = {
    "christmas": {"garland": "lights", "topping": "snow"}, "new_year": {"garland": "lights", "topping": "snow"},
    "birthday": {"garland": "balloons", "topping": ""}, "event": {"garland": "flags", "topping": ""},
    "valentines": {"garland": "hearts", "topping": ""}, "easter": {"garland": "eggs", "topping": "petals"},
    "halloween": {"garland": "pumpkins", "topping": "leaves"}, "spring": {"garland": "", "topping": "petals"},
    "autumn": {"garland": "", "topping": "leaves"}}
DECOR_OF_EFFECT = {"snow": "christmas", "hearts": "valentines", "pumpkins": "halloween", "confetti": "birthday", "stars": "event", "fireworks": "new_year",
                   "leaves": "autumn", "petals": "spring"}


def decor(key: str, effect: str = "") -> dict:
    return DECOR.get(key) or ({} if key in BUILTIN else DECOR.get(DECOR_OF_EFFECT.get(effect, ""), {})) or {"garland": "", "topping": ""}


def greeting(key: str, day: date) -> str:
    """How she greets on a day like this; '' = the client greets by the hour."""
    md = (day.month, day.day)
    if key == "christmas":
        return {(12, 24): tr("Happy Christmas Eve"), (12, 25): tr("Merry Christmas"), (12, 26): tr("Happy holidays"),
                (1, 6): tr("Happy Epiphany")}.get(md, "")
    if key == "new_year":
        return tr("Happy New Year's Eve") if md == (12, 31) else tr("Happy New Year")
    return {"birthday": lambda: tr("Happy birthday"), "easter": lambda: tr("Happy Easter"), "valentines": lambda: tr("Happy Valentine's Day"),
            "halloween": lambda: tr("Happy Halloween") if md == (10, 31) else ""}.get(key, lambda: "")()


def holiday(day: date) -> str | None:
    md = (day.month, day.day)
    if md in ((12, 31), (1, 1)):
        return "new_year"
    if (12, 8) <= md or md <= (1, 6):
        return "christmas"
    if md == (2, 14):
        return "valentines"
    if abs((day - easter(day.year)).days) <= 1:
        return "easter"
    if (10, 25) <= md <= (10, 31) or md == (11, 1):
        return "halloween"
    return None


def month_day(value: Any) -> bool:
    """``MM-DD`` of a real day (29 February too)."""
    try:
        return bool(re.fullmatch(r"[0-9]{2}-[0-9]{2}", str(value))) and bool(date.fromisoformat(f"2024-{value}"))
    except ValueError:
        return False


def season(day: date) -> str:
    md = (day.month, day.day)
    if (3, 21) <= md < (6, 21):
        return "spring"
    if (6, 21) <= md < (9, 23):
        return "summer"
    if (9, 23) <= md < (12, 21):
        return "autumn"
    return "winter"


class Appearance:
    def __init__(self, store, hub, *, tz_name: str = "Europe/Rome", get: Callable[[str, Any], Any] = lambda k, d=None: d):
        self.store = store
        self.hub = hub
        self.tz = ZoneInfo(tz_name)
        self.get = get
        self.characters = Characters(store)
        self.studio = Studio(self.characters, hub)

    def today(self) -> date:
        return datetime.now(self.tz).date()

    # ── profiles ────────────────────────────────────────────────────────────
    def profiles(self) -> list[dict]:
        self.store.refresh()
        stored = {p["id"]: p for p in self.store.items("profile")}
        out = [{**v, "id": k, "builtin": True, **stored.pop(k, {})} for k, v in BUILTIN.items()]
        return out + [{**p, "builtin": False} for p in stored.values()]

    def profile(self, key: str) -> dict:
        p = next((p for p in self.profiles() if p["id"] == key), None)
        if not p:
            raise NotFound(tr("no profile «{0}»", key))
        return p

    def save_profile(self, body: dict, key: str | None = None) -> dict:
        old = self.profile(key) if key else {}
        name = str(body.get("name") or old.get("name") or "").strip()[:40]
        if key in BUILTIN and name == tr(BUILTIN[key]["name"]):
            name = BUILTIN[key]["name"]                         # it comes back as it is shown: kept in every language
        if not name:
            raise Invalid(tr("a name is needed"))
        effect = body.get("effect") or old.get("effect") or "none"
        if effect not in EFFECTS:
            raise Invalid(tr("effect: ") + ", ".join(EFFECTS))
        palette = body.get("palette") if isinstance(body.get("palette"), dict) else old.get("palette") or {}
        when = body["when"] if isinstance(body.get("when"), dict) or ("when" in body and not body["when"]) else old.get("when")   # empty = no dates
        if when and not all(month_day(when.get(k)) for k in ("from", "to")):
            raise Invalid(tr("when: {from: MM-DD, to: MM-DD}"))
        palette = {k: str(v).strip() for k, v in palette.items() if k in ("accent", "accent2") and v}
        if not all(re.fullmatch(r"#[0-9A-Fa-f]{6}", v) for v in palette.values()):
            raise Invalid(tr("a colour is written like #7C3AED"))
        data = {"name": name, "palette": palette,
                "effect": effect, "prompt": str(body.get("prompt", old.get("prompt") or ""))[:400], "when": when,
                "background": old.get("background"), "updated_at": now_iso()}
        key = key or new_id("pr")
        self.store.upsert("profile", key, data)
        return {**data, "id": key}

    def moment(self, moment: dict) -> dict:
        """Calendar ``special_moment`` of today: the owner's own moments change the look for the day."""
        if moment.get("person_id"):
            return {"handled": False}                       # other people's dates: gifts, not decorations
        kind = "birthday" if moment.get("kind") == "birthday" else "event"
        day = str(moment.get("date") or self.today().isoformat())[:10]
        self.store.upsert("moment", f"{day}-{moment.get('key') or kind}", {
            "date": day, "profile": kind, "title": str(moment.get("title") or "")[:80]})
        return {"handled": True, "profile": kind}

    def active(self, day: date | None = None) -> tuple[str, str]:
        """(profile key, why) for a day: today's moment > custom dated profiles > holidays > season."""
        day = day or self.today()
        self.store.refresh()
        moments = [m for m in self.store.items("moment") if m.get("date") == day.isoformat()]
        if moments:
            m = sorted(moments, key=lambda m: m["profile"] != "birthday")[0]
            return m["profile"], m.get("title") or BUILTIN[m["profile"]]["name"]
        md = f"{day.month:02d}-{day.day:02d}"
        for p in self.profiles():
            w = p.get("when")
            if w and (w["from"] <= md <= w["to"] if w["from"] <= w["to"] else (md >= w["from"] or md <= w["to"])):
                return p["id"], p["name"]
        h = holiday(day)
        if h:
            return h, BUILTIN[h]["name"]
        s = season(day)
        return s, BUILTIN[s]["name"]

    # ── per client ──────────────────────────────────────────────────────────
    def choice(self, client: str) -> dict:
        """``assistant`` / ``pet``: a character id, ``none`` = nobody, '' = never chosen (the built-in one)."""
        self.store.refresh()
        return {"client": client, "auto": True, "assistant": "", "pet": "", **(self.store.data("choice", client) or {})}

    def set_choice(self, client: str, *, auto: bool | None = None, assistant: str | None = None, pet: str | None = None) -> dict:
        client = str(client or "webui")[:20]
        old = self.choice(client)
        data = {"auto": old["auto"] if auto is None else bool(auto), "updated_at": now_iso()}
        for role, ref in (("assistant", assistant), ("pet", pet)):
            if ref in (None, "", NONE):
                data[role] = old[role] if ref is None else ref
                continue
            c = self.characters.get(ref, role)
            if not c.get("sheet"):
                raise Invalid(tr("«{0}» is still being drawn", c["name"]))
            data[role] = c["id"]
        self.store.upsert("choice", client, data)
        return {"client": client, **data}

    def now(self, client: str = "webui") -> dict:
        c = self.choice(client)
        key, why = self.active() if c["auto"] else ("standard", tr("chosen by you"))
        p = self.profile(key)
        return {"client": client, "auto": c["auto"], "profile": {
            "key": key, "name": p["name"], "palette": p.get("palette") or {}, "effect": p.get("effect") or "none",
            "background": p.get("background")}, "why": why, "decor": decor(key, p.get("effect") or ""), "greeting": greeting(key, self.today()),
            "assistant": self.characters.shown(c["assistant"], "assistant"), "pet": self.characters.shown(c["pet"], "pet")}

    # ── pictures from the image module ──────────────────────────────────────
    def generate(self, ref: str) -> dict:
        """Ask a profile's background. The result comes back by push (``image_done``)."""
        p = self.profile(ref)
        if not p.get("prompt"):
            raise Invalid(tr("this profile has no description for the background"))
        key = f"profile:{p['id']}:background"
        out = self.hub.ok("apollo", "POST", "api/images/jobs", body={
            "prompt": p["prompt"], "purpose": "background", "width": 1536, "height": 864, "ref": key, "by": "aphrodite",
            "callback": {"service": "aphrodite", "path": "/api/appearance/images/done"}}, timeout=15) or {}
        return {"asked": 1, "jobs": [{"ref": key, "job_id": out.get("id"), "status": out.get("status"), "error": out.get("error")}]}

    def image_done(self, body: dict) -> dict:
        ref = str(body.get("ref") or "")
        if ref.startswith("character:"):
            _, cid, pose = (ref + "::").split(":")[:3]
            return self.studio.done(cid, pose, body)
        blobs = body.get("blob_ids") or []
        if body.get("status") != "done" or not blobs:
            logger.info("event=aphrodite_image_not_done ref=%s error=%s", ref, body.get("error"))
            return {"stored": False}
        kind, _, rest = ref.partition(":")
        oid, _, slot = rest.partition(":")
        if kind == "profile":
            p = self.profile(oid)
            data = {k: v for k, v in p.items() if k not in ("id", "builtin")}
            self.store.upsert("profile", oid, {**data, "background": blobs[0], "updated_at": now_iso()})
        else:
            return {"stored": False}
        return {"stored": True}

    def upcoming(self, days: int = 60) -> list[dict]:
        """What the look will be in the next days (only the changes)."""
        out, last = [], None
        for i in range(days):
            d = self.today() + timedelta(days=i)
            key, why = self.active(d)
            if key != last:
                out.append({"date": d.isoformat(), "profile": key, "why": why})
                last = key
        return out
