"""Kairos — deadlines of everything, with advice («Deadlines», dossier docs/work/2026-10-24-whole-cindy-brainstorm W5 B7).

Bills, insurance, car tax, inspection, servicing, documents, subscriptions. A deadline has a due day, an optional
amount, a recurrence (rolls on when marked paid/done), a lead time and an advice line (deterministic per category;
the assistant may write a better one through Oracle use case ``kairos.advice``). Every open deadline is mirrored
in the calendar (agenda event ``kairos.<id>``). Mails arrive by push (Iris subscription ``kairos:mail``): a mail that
clearly names a due date becomes a **proposal** the owner confirms in a Hermes card; nothing is added on its own.
The daily agenda job sends one notice at the lead time and one on the day (``replaces``: never piling up).
"""
from __future__ import annotations

import calendar as _cal
import logging
import re
from datetime import date, datetime, timedelta
from typing import Any, Callable
from zoneinfo import ZoneInfo

from hestia_common import occurred
from hestia_common.display import money
from hestia_common.search import named
from hestia_common.module_kit import Invalid, NotFound, new_id, now_iso, number
from hestia_common.typed_numbers import typed_number
from hestia_common.i18n import t as tr, word_regex, word_set  # owner language; owner words per language

logger = logging.getLogger("hestia_kairos.service")

CATEGORIES = {
    "bill": ("Bill", 5, "Check the reading and that the charge went through; compare with the same month last year."),
    "insurance": ("Insurance", 30, "A month before, ask for two quotes: the automatic renewal often costs more."),
    "car_tax": ("Car tax", 15, "You pay online (PagoPA) or at the tobacconist; check the region and the amount."),
    "inspection": ("Car inspection", 30, "Book the centre in time; bring the logbook and the previous certificate."),
    "service": ("Car service", 21, "Ask for the quote first and check what the service booklet foresees."),
    "document": ("Document", 60, "ID card and passport: the appointment at the town hall or police station can take weeks."),
    "subscription": ("Subscription", 7, "Decide whether to keep it before the renewal: cancelling afterwards costs a month."),
    "tax": ("Taxes", 15, "Check the F24 or the notice; record the receipt after paying."),
    "other": ("Deadline", 7, ""),
}
RECURRENCES = ("none", "monthly", "bimonthly", "quarterly", "semiannual", "yearly", "biennial")
_MONTHS = {"none": 0, "monthly": 1, "bimonthly": 2, "quarterly": 3, "semiannual": 6, "yearly": 12, "biennial": 24}
_NUMERIC_DATE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b")
_FIGURE = r"\d{1,3}(?:\.\d{3}){1,4}(?:,\d{2})?(?!\d)|\d{1,3}(?:,\d{3}){1,4}(?:\.\d{2})?(?!\d)|\d{1,9}(?:[.,]\d{2})?(?!\d)"   # 1.250,50 · 1,250.50 · 82,50
_AMOUNT = re.compile(rf"(?:€|EUR)\s?({_FIGURE})|(?<![\d.,])({_FIGURE})\s?(?:€|EUR|euro)", re.I)
RECURRENCE_WORDS = {"monthly": "every month", "bimonthly": "every 2 months", "quarterly": "every 3 months",
                    "semiannual": "every 6 months", "yearly": "every year", "biennial": "every 2 years"}   # through tr


def _named_dates() -> "re.Pattern[str]":
    """«12 March 2027» or the same in another language: month names of every language (``date.month.<n>``)."""
    return word_regex(r"\b(\d{{1,2}})\s+(" + "|".join(f"{{{n}}}" for n in range(12)) + r")\s+(\d{{4}})\b",
                      *(f"date.month.{n}" for n in range(1, 13)))


def _month_number(name: str) -> int:
    low = name.lower()
    return next(n for n in range(1, 13) if any(re.fullmatch(w, low) for w in word_set(f"date.month.{n}")))


def add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, _cal.monthrange(y, m)[1]))


def guess_category(text: str) -> str:
    low = (text or "").lower()
    return next((c for c in CATEGORIES if c != "other" and word_regex("{0}", f"kairos.category.{c}").search(low)), "other")


def find_due(text: str, today: date) -> date | None:
    """The first future date in a text that talks about a deadline (deterministic; None when unsure)."""
    if not word_regex("{0}", "kairos.due").search(text or ""):
        return None
    for rx in (_NUMERIC_DATE, _named_dates()):
        for m in rx.finditer(text):
            d, mo, y = m.group(1), m.group(2), m.group(3)
            mo = _month_number(mo) if not mo.isdigit() else int(mo)
            y = int(y) + (2000 if len(y) == 2 else 0)
            try:
                when = date(y, mo, int(d))
            except ValueError:
                continue
            if today <= when <= today + timedelta(days=800):
                return when
    return None


def find_amount(text: str) -> float | None:
    m = _AMOUNT.search(text or "")
    if not m:
        return None
    raw = m.group(1) or m.group(2)
    n = typed_number(raw.replace(",", "") if re.fullmatch(r"\d{1,3}(?:,\d{3}){1,4}", raw) else raw)
    return round(n, 2) if n is not None else None


class Deadlines:
    def __init__(self, store, get: Callable[[str, Any], Any], *, tz_name: str = "Europe/Rome", hub=None,
                 agenda=None):
        self.store = store
        self.get = get
        self.tz = ZoneInfo(tz_name)
        self.hub = hub
        self.agenda = agenda

    def today(self) -> date:
        return occurred.now(self.tz).date()

    # ── reading ─────────────────────────────────────────────────────────────
    def view(self, d: dict) -> dict:
        due = date.fromisoformat(d["due"])
        label, lead, advice = CATEGORIES.get(d.get("category") or "other", CATEGORIES["other"])
        return {**d, "category_label": label, "in_days": (due - self.today()).days,
                "advice": d.get("advice") or advice,
                "lead_days": d.get("lead_days") if d.get("lead_days") is not None else lead}

    def list(self, status: str = "open", days: int | None = None, category: str = "") -> list[dict]:
        self.store.refresh()
        rows = [self.view(d) for d in self.store.items("deadline")
                if (not status or d.get("status") == status) and (not category or d.get("category") == category)]
        if days is not None:
            rows = [d for d in rows if d["in_days"] <= days]
        return sorted(rows, key=lambda d: d["due"])

    def find(self, ref: str) -> dict:
        self.store.refresh()
        d = self.store.data("deadline", ref)
        if d:
            return d
        hits = named(ref, (d for d in self.store.items("deadline") if d.get("status") in ("open", "proposed")),
                     lambda d: d.get("title", ""))
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise NotFound(tr("no deadline «{0}»", ref))
        raise Invalid(tr("several deadlines match: ") + ", ".join(h["title"] for h in hits[:5]))

    # ── writing ─────────────────────────────────────────────────────────────
    def save(self, body: dict, did: str | None = None, *, source: str = "manual", status: str = "open") -> dict:
        old = self.find(did) if did else {}
        title = str(body.get("title") or old.get("title") or "").strip()[:120]
        if not title:
            raise Invalid(tr("a title is needed (e.g. «Car tax»)"))
        try:
            due = date.fromisoformat(str(body.get("due") or old.get("due") or "")[:10])
        except ValueError:
            raise Invalid(tr("due date YYYY-MM-DD")) from None
        category = body.get("category") or old.get("category") or guess_category(title)
        # The owner's word for a category («car tax», «tax») → its stored id, in any language of the words files.
        category = category if category in CATEGORIES else guess_category(str(category).replace("_", " "))
        recurrence = body.get("recurrence") or old.get("recurrence") or "none"
        if recurrence not in RECURRENCES:
            raise Invalid(tr("recurrence: ") + ", ".join(RECURRENCES))
        amount = number(body.get("amount", old.get("amount")), tr("amount"), low=0, high=100_000_000)
        lead = number(body.get("lead_days"), tr("notice days"), whole=True, low=0, high=365)
        anchor = old.get("day") if old.get("due") == due.isoformat() else None      # the 31st stays the 31st after February
        data = {**{k: v for k, v in old.items() if k != "id"}, "title": title, "due": due.isoformat(),
                "category": category, "recurrence": recurrence,
                "amount": round(amount, 2) if amount is not None else None,
                "day": anchor or due.day,
                "lead_days": lead if lead is not None else old.get("lead_days"),
                "notes": str(body.get("notes", old.get("notes")) or "")[:1000],
                "status": old.get("status") or status, "source": old.get("source") or source,
                "mail_ref": body.get("mail_ref") or old.get("mail_ref"), "updated_at": now_iso()}
        did = old.get("id") or new_id("d")
        self.store.upsert("deadline", did, data, at=f"{data['due']}T12:00:00+00:00")
        out = self.view({**data, "id": did})
        if out["status"] == "open":
            self._calendar(out)
        logger.info("event=deadline_saved category=%s source=%s status=%s", category, data["source"], data["status"])
        return out

    def _calendar(self, d: dict) -> None:
        if not self.agenda:
            return
        start = datetime.combine(date.fromisoformat(d["due"]), datetime.min.time().replace(hour=9), self.tz)
        self.agenda.show(f"kairos.{d['id']}", tr("Deadline: {0}", d['title']), start,
                         description=(f"{money(d['amount'])}. " if d.get("amount") else "") + tr(d.get("advice") or ""),
                         end_at=start + timedelta(minutes=30), params={
                             "deadline_id": d["id"], "calendar": {"layer": "deadlines", "label": d["title"], "page": f"deadline/{d['id']}",
                                                                  "detail": money(d["amount"]) if d.get("amount") else ""}})

    def done(self, ref: str) -> dict:
        """Paid / done: a recurring deadline rolls on to the next due day, a one-off one closes."""
        d = self.find(ref)
        months = _MONTHS.get(d.get("recurrence") or "none", 0)
        data = {**{k: v for k, v in d.items() if k != "id"}, "last_done": self.today().isoformat(),
                "updated_at": now_iso(), "notified": {}}
        if months:
            due = date.fromisoformat(d["due"])
            after = add_months(due.replace(day=1), months)
            data["due"] = after.replace(day=min(d.get("day") or due.day, _cal.monthrange(after.year, after.month)[1])).isoformat()
        else:
            data["status"] = "done"
        self.store.upsert("deadline", d["id"], data, at=f"{data['due']}T12:00:00+00:00")
        if months:
            self._calendar(self.view({**data, "id": d["id"]}))
        elif self.agenda:
            self.agenda.done(f"kairos.{d['id']}")
        return self.view({**data, "id": d["id"]})

    def snooze(self, ref: str, days: int = 3) -> dict:
        d = self.find(ref)
        # «In N days» = remind again then: the stage already notified must fire once more after the pause
        data = {**{k: v for k, v in d.items() if k != "id"}, "snoozed_until":
                (self.today() + timedelta(days=number(days, tr("days"), whole=True, low=1, high=365) or 3)).isoformat(), "notified": {},
                "updated_at": now_iso()}
        self.store.upsert("deadline", d["id"], data, at=f"{d['due']}T12:00:00+00:00")
        return self.view({**data, "id": d["id"]})

    def delete(self, ref: str) -> dict:
        d = self.find(ref)
        self.store.delete("deadline", d["id"])
        if self.agenda:
            self.agenda.cancel(f"kairos.{d['id']}")
        return {"deleted": True, "title": d["title"]}

    def confirm(self, did: str) -> dict:
        d = self.find(did)
        if d.get("status") != "proposed":
            return self.view(d)
        data = {**{k: v for k, v in d.items() if k != "id"}, "status": "open", "updated_at": now_iso()}
        self.store.upsert("deadline", d["id"], data, at=f"{d['due']}T12:00:00+00:00")
        out = self.view({**data, "id": d["id"]})
        self._calendar(out)
        return out

    def dismiss(self, did: str) -> dict:
        d = self.find(did)
        self.store.upsert("deadline", d["id"], {**{k: v for k, v in d.items() if k != "id"}, "status": "dismissed",
                                                "updated_at": now_iso()})
        return {"dismissed": True}

    def set_advice(self, ref: str, advice: str) -> dict:
        d = self.find(ref)
        data = {**{k: v for k, v in d.items() if k != "id"}, "advice": advice.strip()[:500], "updated_at": now_iso()}
        self.store.upsert("deadline", d["id"], data, at=f"{d['due']}T12:00:00+00:00")
        return self.view({**data, "id": d["id"]})

    # ── mail (pushed by Iris) ───────────────────────────────────────────────
    def from_mail(self, record: dict) -> dict:
        """One mail record → a proposed deadline (Hermes card) when it clearly names a future due day."""
        payload = record.get("payload") or {}
        ref = str(payload.get("reference_id") or record.get("reference_id") or record.get("id") or "")
        subject, body = str(payload.get("title") or ""), str(payload.get("body") or "")
        if ref and any(d.get("mail_ref") == ref for d in self.store.items("deadline")):
            return {"status": "seen"}
        text = f"{subject}\n{body}"
        due = find_due(text, self.today())
        if not due:
            return {"status": "ignored"}
        d = self.save({"title": subject[:120] or tr("Deadline from email"), "due": due.isoformat(),
                       "amount": find_amount(text), "category": guess_category(text), "mail_ref": ref},
                      source="mail", status="proposed")
        if self.hub:
            amount = f" · {money(d['amount'])}" if d.get("amount") else ""
            self.hub.notify({"event_type": "service.action_required", "domain": "deadlines",
                             "entity_id": f"kairos-proposal-{d['id']}",
                             "payload": {"kind": "kairos.proposal", "service": "kairos", "_source": tr("Deadlines"),
                                         "_title": tr("New deadline?"), "level": "info", "target": "owner", "icon": "clock",
                                         "_message": tr("<b>{0}</b> by {1}{2}.", d['title'], due.strftime('%d/%m/%Y'), amount),
                                         "_actions": [
                                             {"id": "si", "label": tr("Add"), "style": "primary", "service": "kairos",
                                              "path": f"/api/deadlines/{d['id']}/confirm", "body": {}, "resolves": True},
                                             {"id": "no", "label": "No", "service": "kairos",
                                              "path": f"/api/deadlines/{d['id']}/dismiss", "body": {}, "resolves": True}]}})
        return {"status": "proposed", "id": d["id"]}

    # ── daily notices ───────────────────────────────────────────────────────
    def daily(self) -> dict:
        sent = 0
        today = self.today().isoformat()
        for d in self.list("open"):
            self._calendar(d)               # the calendar's copy says the same as the deadline, whatever wrote it before
            if d.get("snoozed_until") and d["snoozed_until"] > today:
                continue
            stage = "today" if d["in_days"] <= 0 else ("lead" if d["in_days"] <= d["lead_days"] else "")
            if not stage or (d.get("notified") or {}).get(stage) == d["due"]:
                continue
            when = tr("today") if d["in_days"] == 0 else (tr("f::expired") if d["in_days"] < 0 else tr("in {0} days", d['in_days']))
            if self.hub and not self.hub.notify({"event_type": "service.action_required", "domain": "deadlines",
                                 "entity_id": f"kairos-{d['id']}",
                                 "payload": {"kind": "kairos.due", "service": "kairos", "_source": tr("Deadlines"),
                                             "_title": f"{d['title']} {when}", "target": "owner", "icon": "clock",
                                             "level": "warning" if stage == "today" else "info",
                                             "_message": tr(d.get("advice") or ""), "replaces": f"kairos.{d['id']}",
                                             "_actions": [{"id": "done", "label": tr("Done"), "style": "primary",
                                                           "service": "kairos", "path": f"/api/deadlines/{d['id']}/done",
                                                           "body": {}, "resolves": True},
                                                          {"id": "later", "label": tr("In 3 days"), "service": "kairos",
                                                           "path": f"/api/deadlines/{d['id']}/snooze",
                                                           "body": {"days": 3}}]}}):
                continue                    # not delivered: told tomorrow, never marked as said
            raw = self.store.data("deadline", d["id"]) or {}
            raw["notified"] = {**(raw.get("notified") or {}), stage: d["due"]}
            self.store.upsert("deadline", d["id"], {k: v for k, v in raw.items() if k != "id"},
                              at=f"{d['due']}T12:00:00+00:00")
            sent += 1
        return {"sent": sent}

    def recap(self, day: date, nxt: date) -> dict:
        soon = [d for d in self.list("open", days=7)]
        return {"next": [{"text": f"{d['title']} " + (tr("f::expired") if d["in_days"] < 0 else tr("today") if d["in_days"] == 0
                                                      else tr("in {0} days", d['in_days'])),
                          "tone": "warning" if d["in_days"] <= 1 else ""} for d in soon[:4]]}
