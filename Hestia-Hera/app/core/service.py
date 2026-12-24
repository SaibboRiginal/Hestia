"""Hera — the important people («People», dossier docs/work/2026-10-24-whole-cindy-brainstorm W5 A4).

A card per person: relation, birthday and other dates, likes and dislikes, gift ideas (from conversations: the
assistant adds them with ``people_gift_idea``), notes, last contact and how often Marko wants to hear from them.
Dates go to the calendar as Chronos special events (``POST /api/special``, stable key ``hera-<id>-<n>``, the
owner's edits in the calendar win); on the day Chronos pushes ``special_moment`` here and Hera answers with the gift
ideas. A daily agenda job sends one notice per person that is due a call (``contact_every_days``).
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta
from typing import Any, Callable
from zoneinfo import ZoneInfo

from hestia_common import occurred
from hestia_common.search import named
from hestia_common.module_kit import Invalid, NotFound, new_id, now_iso, number
from hestia_common import i18n, identity
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_hera.service")

RELATIONS = ("partner", "family", "friend", "colleague", "other")
GIFT_USE = "hera.gift"
GIFT_STATES = ("idea", "planned", "given")
ITEMS = ("fact", "like", "dislike", "gift", "date")
SOON = 45                                                  # days before a date in which a gift is worth thinking about

_GIFT = """Think of ONE gift for a person dear to the user. Reply ONLY JSON: {{"idea":"the gift, few words","why":"one short sentence to the user"}}
Person: {who}
Occasion: {when}
Likes: {likes}
Dislikes, to avoid: {dislikes}
What the user told about them: {facts}
Already given, proposed or thought of, never again: {old}
Concrete and easy to find, not expensive unless the person's tastes say so. why = which of the things above it comes from; invent nothing about the person.
idea and why in {language}."""
DATE_KINDS = ("birthday", "anniversary", "custom")
_MMDD = re.compile(r"^(?:(\d{4})-)?(\d{2})-(\d{2})$")


def parse_day(text: Any) -> str:
    """``YYYY-MM-DD`` or ``MM-DD`` (year unknown) or ``DD/MM[/YYYY]`` → normalised; Invalid otherwise."""
    s = str(text or "").strip()
    m = re.match(r"^(\d{1,2})/(\d{1,2})(?:/(\d{4}))?$", s)
    if m:
        s = f"{m.group(3) + '-' if m.group(3) else ''}{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    m = _MMDD.match(s)
    if not m:
        raise Invalid(tr("invalid date: use DD/MM or YYYY-MM-DD"))
    year, month, day = m.group(1), int(m.group(2)), int(m.group(3))
    try:
        date(int(year or 2000), month, day)
    except ValueError:
        raise Invalid(tr("invalid date: this day does not exist")) from None
    return f"{year + '-' if year else ''}{month:02d}-{day:02d}"


def next_occurrence(day: str, today: date) -> date:
    m = _MMDD.match(day)
    month, d = int(m.group(2)), int(m.group(3))
    for year in (today.year, today.year + 1):
        try:
            when = date(year, month, d)
        except ValueError:                                  # 29/02 in a common year → 28/02
            when = date(year, month, 28)
        if when >= today:
            return when
    return when


def _day_of(text: Any) -> date | None:
    try:
        return date.fromisoformat(str(text or "")[:10])
    except ValueError:
        return None


def _list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [v for v in re.split(r"[,;]\s*", value) if v.strip()]
    return [str(v).strip()[:120] for v in value or [] if str(v).strip()][:40]


class People:
    def __init__(self, store, get: Callable[[str, Any], Any], *, tz_name: str = "Europe/Rome", hub=None):
        self.store = store
        self.get = get
        self.tz = ZoneInfo(tz_name)
        self.hub = hub

    def today(self) -> date:
        return occurred.now(self.tz).date()

    # ── cards ───────────────────────────────────────────────────────────────
    def list(self, query: str = "") -> list[dict]:
        self.store.refresh()
        q = query.strip().casefold()
        rows = [self.view(p) for p in self.store.items("person")
                if not q or q in p.get("name", "").casefold() or q in (p.get("relation") or "")]
        return sorted(rows, key=lambda p: p["name"].casefold())

    def find(self, ref: str) -> dict:
        self.store.refresh()
        p = self.store.data("person", ref)
        if p:
            return p
        hits = named(ref, self.store.items("person"), lambda p: p.get("name", ""))
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise NotFound(tr("no person «{0}»", ref))
        raise Invalid(tr("several people match: ") + ", ".join(h["name"] for h in hits[:5]))

    @staticmethod
    def _dates(p: dict) -> list[dict]:
        """Each date with a stable id: the older ones took their place in the list, and that is their key in the calendar."""
        return [{**d, "id": str(d.get("id") or i)} for i, d in enumerate(p.get("dates") or [])]

    @staticmethod
    def _gift(g: dict) -> dict:
        return {**g, "state": g.get("state") if g.get("state") in GIFT_STATES else "given" if g.get("done") else "idea"}

    def view(self, p: dict) -> dict:
        today = self.today()
        dates = []
        for i, d in enumerate(self._dates(p)):
            nxt = next_occurrence(d["day"], today)
            dates.append({**d, "n": i, "label": tr("Birthday") if d.get("kind") == "birthday" else d.get("label"), "next": nxt.isoformat(),
                          "in_days": (nxt - today).days, "turns": nxt.year - int(d["day"][:4]) if len(d["day"]) == 10 else None})
        dates.sort(key=lambda d: d["in_days"])
        due = None
        since = _day_of(p.get("last_contact")) or _day_of(p.get("contact_since")) or _day_of(p.get("updated_at"))
        if p.get("contact_every_days") and since:
            last = since
            due = (last + timedelta(days=int(p["contact_every_days"])) - today).days
        gifts = sorted((self._gift(g) for g in p.get("gift_ideas") or []), key=lambda g: (GIFT_STATES.index(g["state"]) if g["state"] != "planned" else -1))
        return {**p, "dates": dates, "contact_due_in": due, "detail": p.get("detail") or "", "facts": p.get("facts") or [], "gifts": gifts,
                "gift_ideas": [g for g in gifts if g["state"] != "given"], "suggestion": p.get("suggestion"), "known": bool(p.get("likes") or p.get("facts"))}

    def save(self, body: dict, pid: str | None = None) -> dict:
        old = self.find(pid) if pid else {}
        name = str(body.get("name") or old.get("name") or "").strip()[:80]
        if not name:
            raise Invalid(tr("the name is needed"))
        relation = body.get("relation", old.get("relation") or "other")
        relation = relation if relation in RELATIONS else "other"
        dates = self._dates(old)
        lead = number(body.get("lead_days"), tr("notice days"), whole=True, low=0, high=365)
        every = number(body.get("contact_every_days"), tr("days"), whole=True, low=0, high=3650) or None
        if body.get("birthday"):
            was = next((d for d in dates if d.get("kind") == "birthday"), None)      # it keeps its place in the calendar
            new = {"kind": "birthday", "label": "Birthday", "day": parse_day(body["birthday"]),
                   "lead_days": lead if lead is not None else (was or {}).get("lead_days", 7)}
            dates = [{**new, "id": d["id"]} if d is was else d for d in dates] if was else [*dates, {**new, "id": new_id("d")}]
        for d in body.get("dates") or []:
            label, days = str(d.get("label") or tr("Important date"))[:60], number(d.get("lead_days"), tr("notice days"), whole=True, low=0, high=365)
            was = next((x for x in dates if x.get("kind") != "birthday" and str(x.get("label") or "").casefold() == label.casefold()), None)
            new = {"id": was["id"] if was else new_id("d"), "kind": d.get("kind") if d.get("kind") in DATE_KINDS else "custom",
                   "label": label, "day": parse_day(d.get("day")), "lead_days": days if days is not None else (was or {}).get("lead_days", 7)}
            dates = [new if x is was else x for x in dates] if was else [*dates, new]
        data = {**{k: v for k, v in old.items() if k != "id"}, "name": name, "relation": relation, "dates": dates,
                "likes": _list(body["likes"]) if "likes" in body else old.get("likes") or [],
                "dislikes": _list(body["dislikes"]) if "dislikes" in body else old.get("dislikes") or [],
                "detail": str(body.get("detail", old.get("detail")) or "").strip()[:60], "facts": old.get("facts") or [],
                "notes": str(body.get("notes", old.get("notes")) or "")[:2000],
                "contact_every_days": every if "contact_every_days" in body else old.get("contact_every_days"),
                "contact_since": old.get("contact_since") or (self.today().isoformat() if every else None),   # nobody heard yet: count from here
                "gift_ideas": old.get("gift_ideas") or [], "last_contact": old.get("last_contact"),
                "updated_at": now_iso()}
        pid = old.get("id") or new_id("p")
        self.store.upsert("person", pid, data, ref_id=name.casefold())
        self.sync_calendar({**data, "id": pid})
        logger.info("event=person_saved dates=%d", len(dates))
        return self.view({**data, "id": pid})

    def delete(self, ref: str) -> dict:
        p = self.find(ref)
        self.store.delete("person", p["id"])
        for i in [i["id"] for i in self.store.items("interaction") if i.get("person_id") == p["id"]]:
            self.store.delete("interaction", i)
        for d in self._dates(p):
            self._hub("DELETE", f"api/special/hera-{p['id']}-{d['id']}")
        for g in p.get("gift_ideas") or []:
            if g.get("reminder"):
                self._hub("DELETE", "api/agenda/calendar", query={"id": g["reminder"]})
        return {"deleted": True, "name": p["name"]}

    # ── what the assistant learns in conversations ──────────────────────────
    def gift_idea(self, ref: str, text: str, source: str = "chat") -> dict:
        p = self.find(ref)
        text = str(text or "").strip()[:200]
        if not text:
            raise Invalid(tr("which gift idea?"))
        ideas = p.get("gift_ideas") or []
        if any(g["text"].casefold() == text.casefold() for g in ideas):
            return self.view(p)
        ideas.append({"id": new_id("g"), "text": text, "source": source, "at": now_iso(), "state": "idea"})
        return self._patch(p, gift_ideas=ideas)

    def gift_done(self, ref: str, idea_id: str) -> dict:
        return self.gift_state(ref, idea_id, "given")

    def gift_state(self, ref: str, gift: str, state: str) -> dict:
        """idea → planned (a reminder in the calendar, a few days before the date) → given (stays, so that it is not given twice)."""
        p = self.find(ref)
        if state not in GIFT_STATES:
            raise Invalid(tr("invalid state"))
        g = self._pick(p.get("gift_ideas") or [], gift)
        new = {**{k: v for k, v in g.items() if k not in ("done", "given_on", "reminder", "remind_on")}, "state": state}
        if g.get("reminder"):
            self._hub("DELETE", "api/agenda/calendar", query={"id": g["reminder"]})
        if state == "given":
            new["given_on"] = self.today().isoformat()
        elif state == "planned":
            soon = min((d["in_days"] for d in self.view(p)["dates"]), default=0)
            day = self.today() + timedelta(days=max(1, soon - 7 if soon <= 60 else 1))
            made = self._hub("POST", "api/agenda/calendar/reminder", {"title": tr("Gift for {0}: {1}", p["name"], g["text"]),
                                                                    "start": datetime(day.year, day.month, day.day, 10, tzinfo=self.tz).isoformat()})
            new.update({"reminder": (made or {}).get("id"), "remind_on": day.isoformat() if (made or {}).get("id") else None})
        return self._patch(p, gift_ideas=[new if x is g else x for x in p["gift_ideas"]])

    @staticmethod
    def _pick(rows: list[dict], ref: str) -> dict:
        """By id, by its text, or by the only one whose text holds the words."""
        q = str(ref or "").strip().casefold()
        hits = [r for r in rows if r["id"] == ref] or [r for r in rows if r["text"].casefold() == q] or [r for r in rows if q and q in r["text"].casefold()]
        if len(hits) != 1:
            raise NotFound(tr("I can't find «{0}»", ref)) if not hits else Invalid(tr("several things match: ") + ", ".join(h["text"] for h in hits[:5]))
        return hits[0]

    def remember(self, ref: str, text: str) -> dict:
        """Something about them the owner may want to have at hand: a new job, an exam, what to ask next time."""
        p, text = self.find(ref), str(text or "").strip()[:300]
        if not text:
            raise Invalid(tr("what should I remember?"))
        facts = p.get("facts") or []
        if any(f["text"].casefold() == text.casefold() for f in facts):
            return self.view(p)
        return self._patch(p, facts=[{"id": new_id("f"), "text": text, "at": now_iso()}, *facts][:60])

    def forget(self, ref: str, kind: str, item: str) -> dict:
        """Take away one thing of the card: a fact, a taste, a gift, a date (also from the calendar)."""
        p = self.find(ref)
        if kind not in ITEMS:
            raise Invalid(tr("I can't find «{0}»", kind))
        if kind == "date":
            d = next((d for d in self._dates(p) if item in (d["id"], d.get("label"), d.get("kind"))), None)
            if not d:
                raise NotFound(tr("I can't find «{0}»", item))
            self._hub("DELETE", f"api/special/hera-{p['id']}-{d['id']}")
            return self._patch(p, dates=[x for x in self._dates(p) if x["id"] != d["id"]])
        if kind in ("like", "dislike"):
            key, q = f"{kind}s", item.strip().casefold()
            if q not in {v.casefold() for v in p.get(key) or []}:
                raise NotFound(tr("I can't find «{0}»", item))
            return self._patch(p, **{key: [v for v in p[key] if v.casefold() != q]})
        key = "facts" if kind == "fact" else "gift_ideas"
        gone = self._pick(p.get(key) or [], item)
        if gone.get("reminder"):
            self._hub("DELETE", "api/agenda/calendar", query={"id": gone["reminder"]})
        return self._patch(p, **{key: [x for x in p[key] if x is not gone]})

    def suggest_gift(self, ref: str, again: bool = False) -> dict:
        """One gift from what the owner told about the person. It stays a proposal until the owner takes it."""
        p = self.find(ref)
        v = self.view(p)
        if v["suggestion"] and not again:
            return v
        if not v["known"]:
            raise Invalid(tr("Tell me first something {0} likes.", p["name"]))
        nxt = v["dates"][0] if v["dates"] else None
        past = [g["text"] for g in p.get("gift_ideas") or []] + (p.get("refused") or [])
        if v["suggestion"]:
            past.append(v["suggestion"]["idea"])
        raw = self.hub.llm(_GIFT.format(
            who=", ".join(filter(None, (p["name"], p.get("detail") or p.get("relation"), f"turns {nxt['turns']}" if nxt and nxt["turns"] and nxt["kind"] == "birthday" else ""))),
            when=f"{nxt['kind']} in {nxt['in_days']} days" if nxt else "no date, a thought", likes="; ".join(p.get("likes") or []) or "unknown",
            dislikes="; ".join(p.get("dislikes") or []) or "unknown", facts="; ".join(f"{f['text']} ({f['at'][:10]})" for f in v["facts"][:12]) or "nothing",
            old="; ".join(past[-30:]) or "nothing", language=identity.LANGUAGES.get(i18n.current()[:2], "English")), use_case=GIFT_USE, max_tokens=200, temperature=.8) if self.hub else None
        found = re.search(r"\{.*\}", raw or "", re.S)
        try:
            got = json.loads(found.group(0)) if found else {}
        except ValueError:
            got = {}
        idea = str(got.get("idea") or "").strip()[:120] if isinstance(got, dict) else ""
        if not idea:
            logger.warning("[🔄] event=gift_suggestion_empty fallback=keep_previous")
            return {**v, "failed": True}
        return self._patch(p, suggestion={"idea": idea, "why": str(got.get("why") or "").strip()[:240], "at": now_iso()},
                           refused=((p.get("refused") or []) + ([v["suggestion"]["idea"]] if v["suggestion"] else []))[-20:])

    def take_suggestion(self, ref: str) -> dict:
        """«Good idea»: it joins the gifts, with the reminder to get it."""
        p = self.find(ref)
        s = p.get("suggestion")
        if not s:
            raise NotFound(tr("which gift idea?"))
        self._patch(p, suggestion=None)
        self.gift_idea(p["id"], s["idea"], source="assistant")
        return self.gift_state(p["id"], s["idea"], "planned")

    def like(self, ref: str, text: str, dislike: bool = False) -> dict:
        p = self.find(ref)
        key = "dislikes" if dislike else "likes"
        values = p.get(key) or []
        if text.strip() and text.strip().casefold() not in {v.casefold() for v in values}:
            values.append(text.strip()[:120])
        return self._patch(p, **{key: values})

    def contact(self, ref: str, note: str = "", when: str = "") -> dict:
        p = self.find(ref)
        said = _day_of(when) if when else self.today()
        if not said or said > self.today():
            raise Invalid(tr("invalid date: {0}", when))
        day, last = said.isoformat(), _day_of(p.get("last_contact"))
        self.store.upsert("interaction", new_id("i"), {"person_id": p["id"], "date": day, "note": note[:500]},
                          parent_id=p["id"], at=f"{day}T12:00:00+00:00")
        return self._patch(p, last_contact=max(said, last or said).isoformat())

    def _patch(self, p: dict, **changes) -> dict:
        data = {**{k: v for k, v in p.items() if k != "id"}, **changes, "updated_at": now_iso()}
        self.store.upsert("person", p["id"], data, ref_id=p["name"].casefold())
        return self.view({**data, "id": p["id"]})

    # ── calendar and moments ────────────────────────────────────────────────
    def _hub(self, method: str, path: str, body: Any = None, query: dict | None = None) -> Any:
        if not self.hub:
            return None
        try:
            return self.hub.ok("chronos", method, path, body=body, query=query, timeout=10)
        except Exception as exc:
            logger.warning("[🔄] event=hera_calendar_failed path=%s error=%s fallback=next_save", path, exc)
            return None

    def sync_calendar(self, p: dict) -> None:
        """Every date of the card → a yearly special event in the calendar (Chronos keeps the owner's edits)."""
        for d in self._dates(p):
            label = tr("Birthday") if d["kind"] == "birthday" else d["label"]
            day = d["day"] if len(d["day"]) == 10 else f"2000-{d['day']}"
            title = tr("{0} of {1}", label, p['name']) if d["kind"] != "custom" else f"{d['label']} · {p['name']}"
            self._hub("POST", "api/special", {"title": title, "day": day, "kind": d["kind"], "lead_days": d["lead_days"],
                                              "person": p["name"], "person_id": p["id"], "yearly": True,
                                              "source": "people", "key": f"hera-{p['id']}-{d['id']}", "by": "hera"})

    def upcoming(self, days: int = 30) -> list[dict]:
        out = []
        for p in self.list():
            for d in p["dates"]:
                if d["in_days"] <= days:
                    out.append({"person": p["name"], "person_id": p["id"], "label": d["label"], "kind": d["kind"], "date_id": d["id"], "turns": d["turns"], "next": d["next"],
                                "in_days": d["in_days"], "gift_ideas": [g["text"] for g in p["gift_ideas"]][:5]})
        return sorted(out, key=lambda x: x["in_days"])

    def moment(self, moment: dict) -> dict:
        """Chronos ``special_moment`` of today: a person's date → the gift ideas as a notice."""
        pid = moment.get("person_id")
        p = self.store.data("person", pid) if pid else None
        if not p:
            return {"handled": False}
        ideas = [g["text"] for g in self.view(p)["gift_ideas"]][:5]
        if self.hub and ideas:
            self.hub.notify({"event_type": "service.action_required", "domain": "people", "entity_id": f"hera-{pid}",
                             "payload": {"kind": "hera.gift", "service": "hera", "_source": tr("People"),
                                         "_title": tr("Ideas for {0}", p['name']), "level": "info", "target": "owner",
                                         "_message": tr("You noted: ") + "; ".join(ideas), "icon": "heart",
                                         "replaces": f"hera.gift.{pid}",
                                         "_link": {"module": "hera", "page": f"person/{pid}"}}})
        return {"handled": True, "ideas": len(ideas)}

    def daily(self) -> dict:
        """Agenda job: one «call …» notice per person due a contact today (never piling up: ``replaces``)."""
        due = [p for p in self.list() if p.get("contact_due_in") is not None and p["contact_due_in"] <= 0]
        for p in due:
            if self.hub:
                self.hub.notify({"event_type": "service.action_required", "domain": "people",
                                 "entity_id": f"hera-contact-{p['id']}",
                                 "payload": {"kind": "hera.contact", "service": "hera", "_source": tr("People"),
                                             "_title": tr("Call {0}?", p['name']), "level": "info", "target": "owner",
                                             "_message": tr("Last time: {0}.", _day_of(p["last_contact"]).strftime("%d/%m/%Y")) if _day_of(p.get("last_contact")) else tr("You wanted to hear from them every {0} days.", p["contact_every_days"]), "icon": "user",
                                             "replaces": f"hera.contact.{p['id']}",
                                             "_actions": [{"id": "done", "label": tr("Talked"), "service": "hera",
                                                           "path": f"/api/people/{p['id']}/contact", "body": {},
                                                           "resolves": True}]}})
        return {"due": len(due)}

    def recap(self, day: date, nxt: date) -> dict:
        soon = [u for u in self.upcoming(7) if u["in_days"] <= (nxt - self.today()).days + 6]
        return {"next": [{"text": tr("{0} of {1} ", u['label'], u['person']) + (tr("tomorrow") if u["in_days"] == 1 else
                                                                       tr("in {0} days", u['in_days'])
                                                                       if u["in_days"] else tr("today"))}
                         for u in soon[:4]]}
