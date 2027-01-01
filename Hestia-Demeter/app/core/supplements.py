"""The supplements (docs/work/2027-01-01-day-food-training §3.1): what he takes, in groups, and what is left of it.

- ``supplement`` rows: the product (brand, size, price, link, photo) and how it is taken (moments of the day, days, as needed).
- A **group** = the supplements with the same ``group`` name at the same moment; without a name the moment itself is the group. One
  tap takes the group; ``intake_group`` remembers it was told, so a single one unticked does not ask again.
- ``intake`` rows: one per supplement, day and moment, with the real hour and the units used (they come back when it is undone).
  The moment is advice: he writes it when he does it.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any

from hestia_common import photos, prices
from hestia_common.i18n import t as tr
from hestia_common.module_kit import Invalid, NotFound, new_id, now_iso, number, parse_dt
from hestia_common.search import fold, named

logger = logging.getLogger("hestia_demeter.supplements")

MOMENTS = {"morning": "in the morning", "midday": "at lunch", "afternoon": "in the afternoon", "evening": "in the evening",
           "any": "whenever you like"}
GROUP_TITLES = {"morning": "Morning supplements", "midday": "Lunch supplements", "afternoon": "Afternoon supplements",
                "evening": "Evening supplements", "any": "Supplements"}
STARTS = {"morning": 0, "midday": 11, "afternoon": 15, "evening": 18}
STATUSES = {"active": "In use", "paused": "Paused", "spare": "In stock", "finished": "Finished", "removed": "Removed"}
OVER = ("finished", "removed")
AS_NEEDED = "as_needed"
PHOTO_KEYS = ("photo", "photo_medium", "photo_thumb")
PHOTO_MAX_MB = 10
TEXTS = {"brand": 80, "dose": 60, "unit": 30, "shop": 80, "notes": 500, "group": 60}
LOW_DAYS = 7                                       # left for so many days: time to buy it again


def _slug(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.casefold()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40] or "x"


def _list(value: Any) -> list:
    if value in (None, ""):
        return []
    return [x.strip() for x in value.split(",") if x.strip()] if isinstance(value, str) else list(value)


def _day(value: Any, what: str) -> str | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        raise Invalid(tr("{0}: date YYYY-MM-DD", what)) from None


def _moment(word: Any) -> str:
    """«morning», or the owner's word for it, in any language Hestia speaks; anything else stays as it is and is refused."""
    said = fold(word).strip()
    return next((k for k, label in MOMENTS.items() if said and (said == k or said in fold(tr(label)))), said)


def moments_of(s: dict) -> list[str]:
    return s.get("moments") or [s.get("time_of_day") or "morning"]


class Supplements:
    """The part of :class:`~app.core.service.Nutrition` that keeps the supplements (uses its store, clock and events)."""

    # ── what he has ─────────────────────────────────────────────────────────
    def supplements(self, include_paused: bool = False) -> list[dict]:
        """The ones in use, by name; ``include_paused`` = all of them, also spare, finished and removed."""
        self.store.refresh()
        return sorted([self.supplement_view(s) for s in self.store.items("supplement") if include_paused or s.get("status") == "active"],
                      key=lambda s: (list(STATUSES).index(s["status"]), s["name"].casefold()))

    def supplement_view(self, s: dict) -> dict:
        out = {"brand": "", "dose": "", "group": "", "as_needed": False, "days": [], "left": None, "per_dose": 1, "unit": "", "links": [], "prices": [],
               "periods": [], "start_after": "", "photo": None, **s, "moments": moments_of(s), "status": s.get("status") if s.get("status") in STATUSES else "active"}
        out.pop("time_of_day", None)
        return {**out, "days_left": self._days_left(out)}

    @staticmethod
    def _days_left(s: dict) -> int | None:
        if s.get("left") is None or s.get("as_needed") or s.get("training_days_only"):      # no steady use to count from
            return None
        per_week = (s.get("per_dose") or 1) * len(s["moments"]) * (len(s["days"]) or 7)
        return int(s["left"] / per_week * 7)

    def find_supplement(self, ref: str) -> dict:
        s = self.store.data("supplement", ref)
        if s:
            return s
        rows = self.store.items("supplement")
        hits = named(ref, rows)
        if len(hits) > 1:                                     # the one in use, not the old pack of the same thing
            hits = [h for h in hits if h.get("status") not in (*OVER, "spare")] or hits
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise NotFound(tr("no supplement «{0}»", ref))
        raise Invalid(tr("several supplements match: ") + ", ".join(h["name"] for h in hits[:5]))

    def save_supplement(self, body: dict, sid: str | None = None) -> dict:
        old = self.find_supplement(sid) if sid else {}
        get = lambda k, default=None: body[k] if k in body and body[k] is not None else old.get(k, default)   # noqa: E731
        name = str(body.get("name") or old.get("name") or "").strip()[:80]
        if not name:
            raise Invalid(tr("the name is needed"))
        moments = [_moment(m) for m in _list(body.get("moments"))] or moments_of(old)
        if any(m not in MOMENTS for m in moments):
            raise Invalid(tr("time: ") + ", ".join(tr(m) for m in MOMENTS.values()))
        days = [number(d, tr("days"), whole=True) for d in _list(get("days"))]
        status = body.get("status") or old.get("status") or "active"
        if status not in STATUSES:
            raise Invalid(tr("state: ") + ", ".join(tr(x) for x in STATUSES.values()))
        data = {**{k: old[k] for k in PHOTO_KEYS if old.get(k)}, "name": name, "moments": [m for m in MOMENTS if m in moments],
                "days": sorted({d for d in days if d is not None and 0 <= d <= 6}), "status": status, "updated_at": now_iso()}
        data.update({k: str(get(k) or "").strip()[:top] for k, top in TEXTS.items()})
        data.update({k: bool(get(k, False)) for k in ("training_days_only", "with_food", "as_needed")})
        for k, what in (("size", tr("size")), ("left", tr("what is left")), ("per_dose", tr("how many at a time")), ("price", tr("price"))):
            data[k] = number(body[k] if k in body else old.get(k), what, low=0, high=100_000)
        data["per_dose"] = data["per_dose"] or 1
        if data["left"] is None and data["size"] and not old and status in ("active", "spare"):
            data["left"] = data["size"]                        # a new pack is full
        data["expires_at"] = _day(body["expires_at"] if "expires_at" in body else old.get("expires_at"), tr("expiry"))
        url = str(get("url") or "").strip()[:1000]
        if url and not prices.is_link(url):
            raise Invalid(tr("the link must start with https://"))
        data.update(url=url, links=prices.clean_links(get("links")), currency=str(get("currency") or self.get("themis.personal.currency", "EUR") or "EUR")[:8])
        data["prices"] = prices.add_price(prices.clean_prices(get("prices"), today=self.today(), currency=data["currency"]), data["price"],
                                          day=self.today(), currency=data["currency"], shop=data["shop"])
        data["start_after"] = self._after(get("start_after"), old.get("id"))
        if data["start_after"] and status == "active":         # it waits in the cabinet
            status = data["status"] = "spare"
        data["periods"] = self._periods(body, old, status)
        sid = old.get("id") or new_id("s")
        self.store.upsert("supplement", sid, data, ref_id=name.casefold())
        if status == "finished" and old.get("status") != "finished":
            self._start_the_next(sid)
        self.on_event("changed", {})
        return self.supplement_view({**data, "id": sid})

    def _after(self, ref: Any, sid: str | None) -> str:
        if not ref:
            return ""
        other = self.find_supplement(str(ref))
        if other["id"] == sid:
            raise Invalid(tr("it cannot start after itself"))
        return other["id"]

    def _periods(self, body: dict, old: dict, status: str) -> list[dict]:
        """When it was taken: a new period at every start, closed at every stop. ``started_on`` / ``ended_on`` correct the last one."""
        today = self.today().isoformat()
        raw = body.get("periods") if isinstance(body.get("periods"), list) else old.get("periods") or []
        out = [{"from": _day(p.get("from"), tr("start")), "to": _day(p.get("to"), tr("end"))} for p in raw if isinstance(p, dict)]
        start, end = _day(body.get("started_on"), tr("start")), _day(body.get("ended_on"), tr("end"))
        if status == "active" and not (out and not out[-1]["to"]) and not end:
            out.append({"from": start or today, "to": None})
        elif (start or end) and not out:
            out.append({"from": start, "to": end})
        elif start and out:
            out[-1]["from"] = start
        if out and end:
            out[-1]["to"] = end
        elif out and status != "active" and not out[-1]["to"]:
            out[-1]["to"] = today
        if any(p["from"] and p["to"] and p["to"] < p["from"] for p in out):
            raise Invalid(tr("it ends before it starts"))
        return out[-40:]

    def _start_the_next(self, sid: str) -> None:
        """The one that was waiting for this one to finish starts today."""
        for s in self.store.items("supplement"):
            if s.get("start_after") == sid and s.get("status") not in OVER:
                self.save_supplement({"status": "active", "start_after": "", "started_on": self.today().isoformat()}, s["id"])

    def delete_supplement(self, ref: str) -> dict:
        s = self.find_supplement(ref)
        self.store.delete("supplement", s["id"])
        self._drop_photos(s)
        self.on_event("changed", {})
        return {"deleted": True, "name": s["name"]}

    # ── its picture ─────────────────────────────────────────────────────────
    def supplement_photo_add(self, sid: str, upload: dict) -> dict:
        s = self.find_supplement(sid)
        ids = photos.keep(self.store.hub, "demeter", photos.process(photos.decode(upload, PHOTO_MAX_MB)[0], trim=True), f"supplement:{s['id']}")
        return self._set_photo(s, {"photo": ids["original"], "photo_medium": ids["medium"], "photo_thumb": ids["thumb"]})

    def supplement_photo_remove(self, sid: str) -> dict:
        return self._set_photo(self.find_supplement(sid), {})

    def _set_photo(self, s: dict, new: dict) -> dict:
        data = {k: v for k, v in s.items() if k not in ("id", *PHOTO_KEYS)} | new
        self.store.upsert("supplement", s["id"], data, ref_id=s["name"].casefold())
        self._drop_photos(s)
        return self.supplement_view({**data, "id": s["id"]})

    def _drop_photos(self, s: dict) -> None:
        for bid in {s[k] for k in PHOTO_KEYS if s.get(k)}:
            try:
                self.store.hub.call("archive", "DELETE", f"api/blobs/{bid}", timeout=10)
            except Exception as exc:
                logger.warning("[🔄] event=supplement_blob_delete_failed blob=%s error=%s fallback=orphan_kept", bid, exc)

    def supplement_photo(self, sid: str, size: str = "thumb") -> dict:
        s = self.find_supplement(sid)
        bid = s.get({"medium": "photo_medium", "original": "photo"}.get(size, "photo_thumb")) or s.get("photo")
        if not bid:
            raise NotFound(tr("photo not found"))
        r = self.store.hub.ok("archive", "GET", f"api/blobs/{bid}/base64", timeout=20)
        return {"mime": r["mime"], "data_b64": r["data_b64"]}

    # ── the day ─────────────────────────────────────────────────────────────
    def _due_on(self, s: dict, day: date) -> bool:
        if s.get("as_needed") or (s.get("days") and day.weekday() not in s["days"]):
            return False
        periods = s.get("periods") or []
        return not periods or any((not p["from"] or p["from"] <= day.isoformat()) and (not p["to"] or day.isoformat() <= p["to"]) for p in periods)

    def intakes(self, day: date) -> dict[tuple[str, str], dict]:
        """What was taken that day: ``(supplement, moment) → intake``."""
        first = {s["id"]: moments_of(s)[0] for s in self.store.items("supplement")}
        rows = [r for r in self.store.all("intake") if r["data"].get("date") == day.isoformat()]
        return {(r["data"]["supplement_id"], r["data"].get("moment") or first.get(r["data"]["supplement_id"], "any")): {**r["data"], "id": r["id"]} for r in rows}

    def supplements_today(self, day: date | None = None) -> list[dict]:
        """One row per supplement and moment of that day, and what was taken on top (as needed, or at another moment)."""
        day = day or self.today()
        taken, rows = self.intakes(day), []
        for s in self.supplements():
            if self._due_on(s, day):
                rows += [self._today_row(s, m, taken.pop((s["id"], m), None)) for m in s["moments"]]
        for (sid, moment), t in taken.items():                # also of one he stopped later: what was taken stays
            s = self.store.data("supplement", sid)
            if s:
                rows.append({**self._today_row(self.supplement_view(s), moment, t), "extra": True})
        order = [*MOMENTS, AS_NEEDED]
        return sorted(rows, key=lambda r: (order.index(r["moment"]) if r["moment"] in order else 9, r["name"].casefold()))

    @staticmethod
    def _today_row(s: dict, moment: str, taken: dict | None) -> dict:
        return {"id": s["id"], "name": s["name"], "dose": s["dose"], "moment": moment if moment in MOMENTS else AS_NEEDED, "group": s["group"],
                "taken": bool(taken), "at": (taken or {}).get("at"), "with_food": bool(s.get("with_food")),
                "training_days_only": bool(s.get("training_days_only")), "left": s["left"], "days_left": s["days_left"],
                "photo": s.get("photo_thumb") or s.get("photo")}

    def supplement_groups(self, day: date | None = None, rows: list[dict] | None = None) -> list[dict]:
        """The groups of the day in order. ``done`` = the group was told (one tap), or every one of it is taken."""
        day = day or self.today()
        told = {r["id"] for r in self.store.all("intake_group") if r["data"].get("date") == day.isoformat()}
        groups: dict[str, dict] = {}
        for x in self.supplements_today(day) if rows is None else rows:
            if x.get("extra"):
                continue
            key = x["moment"] + (f".{_slug(x['group'])}" if x["group"] else "")
            g = groups.setdefault(key, {"key": key, "moment": x["moment"], "group": x["group"], "items": [],
                                        "title": x["group"] or tr(GROUP_TITLES[x["moment"]])})
            g["items"].append(x)
        out = []
        for g in groups.values():
            took = [x for x in g["items"] if x["taken"]]
            out.append({**g, "taken": len(took), "done": len(took) == len(g["items"]) or bool(took) and f"{day}-{g['key']}" in told,
                        "at": max((x["at"] or "" for x in took), default="") or None})
        same = [g["title"] for g in out]
        for g in out:                                          # «Magnesium» in the morning and in the evening: say which one
            if same.count(g["title"]) > 1:
                g["title"] += f" · {tr(MOMENTS[g['moment']])}"
        return sorted(out, key=lambda g: (list(MOMENTS).index(g["moment"]), bool(g["group"]), g["title"].casefold()))

    def find_group(self, ref: str = "", day: date | None = None) -> dict:
        """By key, by its name or moment; without a name the one that comes now (the first not done)."""
        day, ref = day or self.today(), str(ref or "").strip()
        rows = self.supplement_groups(day)
        hit = next((g for g in rows if g["key"] == ref), None) or next((g for g in rows if g["moment"] == ref and not g["group"]), None) \
            or next(iter(named(ref, rows, lambda g: g["title"])), None) if ref else None
        if not ref:
            hour, open_ = self.now().hour, [g for g in rows if not g["done"]]
            hit = next((g for g in reversed(open_) if STARTS.get(g["moment"], 0) <= hour), None) or next(iter(open_), None)
        if not hit:
            raise NotFound(tr("no group «{0}» that day", ref) if ref else tr("nothing left to take"))
        return hit

    def _parse(self, day: str) -> date:
        try:
            return date.fromisoformat(day[:10]) if day else self.today()
        except ValueError:
            raise Invalid(tr("date YYYY-MM-DD")) from None

    def take_group(self, ref: str = "", day: str = "", at: str = "", skip: Any = None) -> dict:
        """One tap: everything of the group; ``skip`` = ids not taken this time. Sent twice it counts once."""
        d = self._parse(day)
        g, skip = self.find_group(ref, d), set(_list(skip))
        for x in g["items"]:
            if x["id"] not in skip and not x["taken"]:
                self._write(x["id"], d, x["moment"], at)
        self.store.upsert("intake_group", f"{d}-{g['key']}", {"date": d.isoformat(), "key": g["key"], "at": self._at(d, at)}, at=f"{d}T12:00:00+00:00")
        self._told(g["key"], d, at)
        return {"taken": True, "title": g["title"], **self.find_group(g["key"], d), "date": d.isoformat()}

    def untake_group(self, ref: str, day: str = "") -> dict:
        d = self._parse(day)
        g = self.find_group(ref, d)
        for x in g["items"]:
            self._erase(x["id"], d, x["moment"])
        self.store.delete("intake_group", f"{d}-{g['key']}")
        return {**self.find_group(g["key"], d), "date": d.isoformat()}

    def _at(self, day: date, at: str = "") -> str:
        """The real hour: of the device that wrote it without network, or now."""
        when = parse_dt(at) if at else None
        if when and when.astimezone(self.tz).date() == day and when <= datetime.now(when.tzinfo):
            return when.isoformat()
        return now_iso() if day == self.today() else f"{day}T12:00:00+00:00"

    def _told(self, key: str, day: date, at: str = "") -> None:
        self.on_event("done", {"need_id": f"supplements.{key}", "at": self._at(day, at)})

    def _write(self, sid: str, day: date, moment: str, at: str = "") -> bool:
        s = self.store.data("supplement", sid)
        if not s or (sid, moment) in self.intakes(day):
            return False
        used = float(s.get("per_dose") or 1) if s.get("left") is not None else 0
        used = min(used, float(s.get("left") or 0))
        self.store.upsert("intake", f"{sid}-{day}-{moment}", {"supplement_id": sid, "date": day.isoformat(), "moment": moment, "at": self._at(day, at), "used": used},
                          parent_id=sid, at=f"{day}T12:00:00+00:00")
        self._stock(s, -used)
        return True

    def _erase(self, sid: str, day: date, moment: str) -> None:
        row = self.intakes(day).get((sid, moment))
        if row and self.store.delete("intake", row["id"]):
            self._stock(self.store.data("supplement", sid) or {}, float(row.get("used") or 0))

    def _stock(self, s: dict, change: float) -> None:
        if change and s.get("left") is not None:
            data = {k: v for k, v in s.items() if k != "id"} | {"left": round(max(0.0, float(s["left"]) + change), 3)}
            self.store.upsert("supplement", s["id"], data, ref_id=s["name"].casefold())

    def _moment_now(self, s: dict, day: date, moment: str, at: str, *, taken: bool) -> str:
        if s.get("as_needed"):
            when = parse_dt(self._at(day, at)) or self.now()
            mine = [m for (sid, m) in self.intakes(day) if sid == s["id"]]
            return f"{AS_NEEDED}-{when.astimezone(self.tz):%H%M}" if taken else (moment if moment in mine else max(mine, default=AS_NEEDED))
        if moment in MOMENTS:
            return moment
        got = {m for (sid, m) in self.intakes(day) if sid == s["id"]}
        mine = [m for m in moments_of(s) if (m in got) != taken]
        return (mine[0] if taken else mine[-1]) if mine else moments_of(s)[0]

    def take(self, ref: str, day: str = "", moment: str = "", at: str = "") -> dict:
        """One supplement. Without a moment the first of its moments still to take; one taken as needed counts every time."""
        s, d = self.find_supplement(ref), self._parse(day)
        m = self._moment_now(s, d, moment, at, taken=True)
        self._write(s["id"], d, m, at)
        for g in self.supplement_groups(d):
            if g["done"] and any(x["id"] == s["id"] and x["moment"] == m for x in g["items"]):
                self._told(g["key"], d, at)
        return {"taken": True, "name": s["name"], "date": d.isoformat(), "moment": m, "left": (self.store.data("supplement", s["id"]) or {}).get("left")}

    def untake(self, ref: str, day: str = "", moment: str = "") -> dict:
        s, d = self.find_supplement(ref), self._parse(day)
        m = self._moment_now(s, d, moment, "", taken=False)
        self._erase(s["id"], d, m)
        return {"taken": False, "name": s["name"], "date": d.isoformat(), "moment": m}

    # ── the weekly plan ─────────────────────────────────────────────────────
    def supplement_needs(self) -> list[dict]:
        """One need per group; the supplements of the training days only go next to the workout."""
        groups: dict[str, dict] = {}
        for s in self.supplements():
            if s["as_needed"]:
                continue
            for m in s["moments"]:
                key = m + (f".{_slug(s['group'])}" if s["group"] else "")
                groups.setdefault(key, {"title": s["group"] or tr(GROUP_TITLES[m]), "moment": m, "items": []})["items"].append(s)
        out = []
        for key, g in groups.items():
            only = all(s.get("training_days_only") for s in g["items"])
            days = set().union(*(s["days"] or range(7) for s in g["items"]))
            n = {"id": f"supplements.{key}", "title": g["title"], "kind": "slot", "per": "day", "count": 1, "time_of_day": g["moment"],
                 "days": [] if len(days) == 7 else sorted(days), "tags": [f"supplements.{key}"], "priority": "should", "link": "supplements",
                 "reason": ", ".join(s["name"] for s in g["items"])[:160] + (" · " + tr("on a full stomach") if any(s.get("with_food") for s in g["items"]) else "")}
            if only:
                n["with"] = {"tag": "workout", "relation": "same_day"}
            out.append(n)
        return out

    def supplement_review(self, start: date, end: date) -> tuple[int, int]:
        """``(taken, due)`` of a past period: every intake of every day, without the ones that depend on training."""
        rows = [s for s in self.supplements() if not s.get("training_days_only")]
        days = [start + timedelta(days=i) for i in range((end - start).days)]
        due = {(s["id"], d.isoformat(), m) for d in days for s in rows if self._due_on(s, d) for m in s["moments"]}
        got = {(sid, d.isoformat(), m) for d in days for (sid, m) in self.intakes(d)}
        return len(due & got), len(due)

    def running_low(self) -> list[dict]:
        return [s for s in self.supplements() if s["days_left"] is not None and s["days_left"] <= LOW_DAYS]

    def as_needed(self) -> list[dict]:
        return [s for s in self.supplements() if s["as_needed"]]
