"""Hestia-Kairos — deadlines with advice («Deadlines», port 19028, dossier docs/work/2026-10-24-whole-cindy-brainstorm W5 B7).

Data in Archive (``/api/deadlines-store``), each open deadline in the calendar (agenda events), mails by push from
Iris (subscription ``kairos:mail``: only proposals the owner confirms), notices through Hermes, the daily check in
the agenda, a better advice from Oracle (use case ``kairos.advice``), tools for the assistant and Telegram.
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

from fastapi import Body
from hestia_common.i18n import t as tr, words  # owner language; owner words per language

try:
    import hestia_common  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Hestia-Shared"))

from hestia_common import failures, recap
from hestia_common.agenda_client import AgendaClient, job_rule, tells
from hestia_common.display import action, display, item, money, page as place
from hestia_common.mail_client import MailClient, mail_rule, read_result
from hestia_common.mcp_helpers import MCPTool, undo
from hestia_common.plugin_client import each_of, on_device, page, widget
from hestia_common.module_kit import ModuleKit, StoreUnavailable
from hestia_common.oracle_usecases import capabilities as llm_capabilities, usecase
from hestia_common.settings_client import setting
from hestia_common.transfer import StoreSection, Transfer

from .core.service import CATEGORIES, RECURRENCE_WORDS, RECURRENCES, Deadlines

API = "/api/deadlines"
DOMAIN = "deadlines"
MAIL_KEY = "mail"
ADVICE_USE = "kairos.advice"
DEFAULT_MAIL_WORDS = words("kairos.mail_subject")          # subject words of every language (locales/*/words.json)

kit = ModuleKit("kairos", port=19028, api=API, domain=DOMAIN, title="Deadlines", store="deadlines-store",
                when_to_use="deadlines: bills, insurance, car tax, car inspection, service, documents, subscriptions",
                manual="Deadlines (deadlines_list): title, date, amount, recurrence, notice and a tip. deadlines_add for a new one, deadlines_done when paid/done (recurring ones move to the next by themselves). Emails with a deadline become proposals the user confirms.")
app = kit.app
kit.settings.declare([
    setting("kairos.mail.words", "Words of emails with deadlines", "list", list(DEFAULT_MAIL_WORDS), group="Email",
            order=0, help="Emails with one of these words in the subject go to Deadlines, which proposes the deadline only if there is a clear date."),
])
agenda = AgendaClient("kairos", kit.hub_url)
deadlines = Deadlines(kit.store, kit.settings.get, tz_name=kit.tz, hub=kit.hub, agenda=agenda)
mail = MailClient("kairos", kit.hub_url)
_mail_lock = threading.Lock()


# ── REST (WebUI plugin, Hermes actions, Iris push) ───────────────────────────
@app.get(API)
def list_deadlines(status: str = "open", days: int | None = None, category: str = ""):
    return {"items": deadlines.list(status, days, category)}


@app.post(API)
def add_deadline(body: dict = Body(...)):
    return deadlines.save(body)


@app.get(f"{API}/categories")
def categories():
    return {"categories": [{"key": k, "label": v[0], "lead_days": v[1], "advice": v[2]} for k, v in CATEGORIES.items()],
            "recurrences": list(RECURRENCES)}


@app.post(f"{API}/daily")
def daily():
    """Agenda job ``kairos.daily``."""
    return deadlines.daily()


@app.post(f"{API}/mail")
def mail_delivered(body: dict = Body(default={})):
    """Iris rang: mails are waiting in Archive → proposals (async)."""
    threading.Thread(target=process_pending_mail, daemon=True, name="kairos-mail").start()
    return {"status": "started"}


@app.get(f"{API}/{{did}}")
def get_deadline(did: str):
    return deadlines.view(deadlines.find(did))


@app.put(f"{API}/{{did}}")
def update_deadline(did: str, body: dict = Body(...)):
    return deadlines.save(body, did)


@app.delete(f"{API}/{{did}}")
def delete_deadline(did: str):
    return deadlines.delete(did)


@app.post(f"{API}/{{did}}/done")
def done(did: str):
    return deadlines.done(did)


@app.post(f"{API}/{{did}}/snooze")
def snooze(did: str, body: dict = Body(default={})):
    return deadlines.snooze(did, body.get("days") or 3)


@app.post(f"{API}/{{did}}/confirm")
def confirm(did: str):
    return deadlines.confirm(did)


@app.post(f"{API}/{{did}}/dismiss")
def dismiss(did: str):
    return deadlines.dismiss(did)


app.include_router(recap.recap_router("kairos", lambda d, n: recap.piece("kairos", tr("Deadlines"), icon="clock", order=15,
                                                                         **deadlines.recap(d, n)),
                                      today=deadlines.today))


def process_pending_mail() -> dict:
    """Pending ``deadlines`` mail records in Archive (stored by Iris) → proposals; mark evaluated."""
    if not _mail_lock.acquire(blocking=False):
        return {"status": "busy"}
    try:
        try:
            pending = kit.hub.ok("archive", "GET", f"api/archive/{DOMAIN}/unevaluated", timeout=15) or []
        except Exception as exc:
            kit.logger.warning("[🔄] event=kairos_mail_pending_failed error=%s fallback=next_ring", exc)
            return {"status": "error"}
        proposed, done = 0, []
        for record in pending if isinstance(pending, list) else []:
            try:
                out = deadlines.from_mail(record)
                proposed += out.get("status") == "proposed"
                kit.hub.ok("archive", "PATCH", f"api/archive/{record['id']}", body={"evaluation": out}, timeout=10)
                done.append(read_result(record, True))
            except StoreUnavailable as exc:
                kit.logger.warning("[🔄] event=kairos_mail_store_down error=%s fallback=next_ring", exc)
                break
            except Exception as exc:
                kit.logger.warning("[🔄] event=kairos_mail_record_failed id=%s error=%s", record.get("id"), exc)
                done.append(read_result(record, False, failures.why(exc).text))
        mail.read(done)
        return {"status": "ok", "processed": len(pending or []), "proposed": proposed}
    finally:
        _mail_lock.release()


def _mail_rules() -> list[dict]:
    words = kit.settings.get("kairos.mail.words", DEFAULT_MAIL_WORDS) or DEFAULT_MAIL_WORDS
    return [mail_rule(MAIL_KEY, "Emails with deadlines", path=f"{API}/mail", domain=DOMAIN, subject_contains=words,
                      description="Bills, renewals, notices: Deadlines proposes the deadline, you confirm.",
                      group="Deadlines", icon="calendar", color="amber", done="the date waits for your yes", page="kairos:deadlines")]


def _settings_changed(changed: dict) -> None:
    if "kairos.mail.words" in changed:
        mail.refresh()


kit.settings.on_change(_settings_changed)


# ── tools ────────────────────────────────────────────────────────────────────
def _when(d: dict) -> str:
    return tr("f::expired") if d["in_days"] < 0 else tr("today") if d["in_days"] == 0 else tr("in {0} d", d['in_days'])


def _card(d: dict) -> dict:
    lines = [f"{tr(d['category_label'])} · {d['due'][8:10]}/{d['due'][5:7]}/{d['due'][:4]} ({_when(d)})"]
    if d.get("amount"):
        lines.append(tr("Amount: {0}", money(d['amount'])))
    if d.get("recurrence") and d["recurrence"] != "none":
        lines.append(tr("Recurrence: {0}", tr(RECURRENCE_WORDS.get(d["recurrence"], d["recurrence"]))))
    if d.get("advice"):
        lines.append(tr(d["advice"]))
    return display(d["title"], lines=lines,
                   actions=[action(tr("Done"), "deadlines_done", {"deadline": d["id"]}, style="primary"),
                            action(tr("In 3 days"), "deadlines_snooze", {"deadline": d["id"], "days": 3}),
                            action(tr("Tip"), "deadlines_advice", {"deadline": d["id"]})],
                   open=place(f"deadline/{d['id']}"))


def _list(days: int | None = None, category: str = "", status: str = "open") -> dict:
    items = deadlines.list(status, days, category)
    # «none in the next 7 days» was told as «no open deadlines», with two a month away
    more = {"later": len(deadlines.list(status, None, category)) - len(items)} if days is not None else {}
    return {"count": len(items), **more, "items": [{"id": d["id"], "title": d["title"], "due": d["due"], "in_days": d["in_days"],
                                            "amount": d.get("amount"), "status": d["status"]} for d in items],
            "display": display(tr("Deadlines"), items=[item(d["title"], [_when(d)] + ([money(d['amount'])]
                                                                               if d.get("amount") else []),
                                                                 open=place(f"deadline/{d['id']}"))
                                                  for d in items[:30]],
                               lines=[] if items else [tr("No deadlines.")],
                               actions=[action(tr("Add"), "deadlines_add", style="primary")])}


def _add(title: str, due: str, category: str = "", amount: float | None = None, recurrence: str = "none",
         lead_days: int | None = None, notes: str = "") -> dict:
    d = deadlines.save({"title": title, "due": due, "category": category, "amount": amount, "recurrence": recurrence,
                        "lead_days": lead_days, "notes": notes})
    return {"saved": True, "id": d["id"], "undo": undo("deadlines_delete", deadline=d["id"]), "display": _card(d)}


def _update(deadline: str, title: str = "", due: str = "", amount: float | None = None, recurrence: str = "",
            lead_days: int | None = None, notes: str = "") -> dict:
    body = {k: v for k, v in {"title": title, "due": due, "amount": amount, "recurrence": recurrence,
                              "lead_days": lead_days, "notes": notes}.items() if v not in (None, "")}
    d = deadlines.save(body, deadlines.find(deadline)["id"])
    return {"saved": True, "display": _card(d)}


def _advice(deadline: str) -> dict:
    """Oracle writes a short, practical advice for this deadline; the category one stays when it is offline."""
    d = deadlines.view(deadlines.find(deadline))
    from hestia_common import i18n, identity
    language = identity.LANGUAGES[i18n.language(kit.settings.get)]
    text = kit.hub.llm(f"Deadline: {d['title']} ({d['category_label']}), on {d['due']}"
                       + (f", {d['amount']:.2f} €" if d.get("amount") else "")
                       + (f". Notes: {d['notes']}" if d.get("notes") else "")
                       + f". Give 1-2 practical tips in {language}, max 300 characters, no preamble.",
                       use_case=ADVICE_USE, max_tokens=200)
    if not text or not text.strip():
        return {"saved": False, "advice": d["advice"], "display": _card(d)}
    d = deadlines.set_advice(d["id"], text.strip())
    return {"saved": True, "advice": d["advice"], "display": _card(d)}


S, I, N = {"type": "string"}, {"type": "integer"}, {"type": "number"}
D = {"type": "string", "description": "id or part of the deadline title"}
CAT = {"type": "string", "enum": list(CATEGORIES)}
REC = {"type": "string", "enum": list(RECURRENCES)}
G = "deadlines"
kit.tools([
    MCPTool(name="deadlines_list", description="The open deadlines (days = only within so many days, later = how many come after; category; status open|proposed|done).",
            parameters={"type": "object", "properties": {"days": I, "category": CAT, "status": S}}, handler=_list,
            title="Deadlines", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Deadlines", "primary": 1}),
    MCPTool(name="deadlines_get", description="One deadline with tip and amount.",
            parameters={"type": "object", "properties": {"deadline": D}, "required": ["deadline"]},
            handler=lambda deadline: (lambda d: {**d, "display": _card(d)})(deadlines.view(deadlines.find(deadline))),
            title="Deadline", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Deadlines"}),
    MCPTool(name="deadlines_add", description=("New deadline: title, due YYYY-MM-DD, category, amount €, recurrence (monthly, yearly…), "
                                              "lead_days of notice. Goes into the calendar."),
            parameters={"type": "object", "properties": {"title": S, "due": S, "category": CAT, "amount": N,
                                                         "recurrence": REC, "lead_days": I, "notes": S},
                        "required": ["title", "due"]},
            handler=_add, title="New deadline", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "Deadlines", "primary": 2}),
    MCPTool(name="deadlines_update", description="Edit a deadline.",
            parameters={"type": "object", "properties": {"deadline": D, "title": S, "due": S, "amount": N,
                                                         "recurrence": REC, "lead_days": I, "notes": S},
                        "required": ["deadline"]},
            handler=_update, title="Edit deadline", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "Deadlines"}),
    MCPTool(name="deadlines_done", description="Mark paid/done: recurring ones move to the next date.",
            parameters={"type": "object", "properties": {"deadline": D}, "required": ["deadline"]},
            handler=lambda deadline: (lambda d: {"saved": True, "title": d["title"], "status": d["status"], "next_due": d["due"],
                                                 "display": _card(d)})(deadlines.done(deadline)),
            title="Done", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "Deadlines", "primary": 3}),
    MCPTool(name="deadlines_snooze", description="Postpone the reminder by a few days (days, default 3).",
            parameters={"type": "object", "properties": {"deadline": D, "days": I}, "required": ["deadline"]},
            handler=lambda deadline, days=3: (lambda d: {"saved": True, "title": d["title"], "until": d["snoozed_until"]})(
                deadlines.snooze(deadline, days)),
            title="Postpone notice", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "Deadlines"}),
    MCPTool(name="deadlines_delete", description="Delete a deadline (and from the calendar).",
            parameters={"type": "object", "properties": {"deadline": D}, "required": ["deadline"]},
            handler=lambda deadline: deadlines.delete(deadline), title="Delete deadline", method="POST",
            clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Deadlines"}),
    MCPTool(name="deadlines_advice", description="A practical tip on this deadline (saved on its card).",
            parameters={"type": "object", "properties": {"deadline": D}, "required": ["deadline"]}, handler=_advice,
            title="Tip", method="POST", read_only=True, clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "Deadlines", "primary": 4}),
], prefix="deadlines_")

transfer = Transfer("kairos", kit.hub, sections=[
    StoreSection("deadlines", "Deadlines", kit.store, ["deadline"], icon="clock", title=lambda r: r["data"].get("title", "")),
])
app.include_router(transfer.router())
kit.caps.update({**recap.capabilities(), **llm_capabilities([
    usecase(ADVICE_USE, "Deadlines · tips", chain="fast", help="A short practical tip about a deadline.")])})
kit.capabilities(transfer.capabilities)
kit.agenda_rules(lambda: [job_rule("kairos.daily", tr("Deadlines: notices"), service="kairos", path=f"{API}/daily",
                                   recurrence="FREQ=DAILY", start_at="2026-01-01T08:30:00", tz=kit.tz,
                                   tells=tells("When a deadline is near, I remind you at {time}.", page="kairos:deadlines"),
                                   description="A notice at the advance warning and one on the day of the deadline.")])
kit.on_warm(lambda: (mail.subscribe_async(_mail_rules), process_pending_mail()))
kit.search("Deadlines", rows=lambda: deadlines.list(status=""), title=lambda d: d.get("title"), icon="clock", order=40,
           hint=lambda d: f"{tr(d['category_label'])} · {d['due']}", link=lambda d: f"deadline/{d['id']}",
           more=lambda d: [d.get("notes"), tr(d["category_label"])])
kit.webui(offline=on_device(ready=[
        f"{API}?status=open",
        f"{API}?status=proposed",
        f"{API}?status=done",
        f"{API}?status=open&days=30",
        f"{API}/categories"], each=[each_of(f"{API}?status=open", f"{API}/{{id}}"), each_of(f"{API}?status=proposed", f"{API}/{{id}}")], hide=["amount"], writes=[
            f"POST {API}", f"POST {API}/*/done", f"POST {API}/*/snooze"]), icon="clock", color="orange", description="Bills, insurance, car tax, inspection, documents: alerts and tips.",
          pages=[page("deadlines", "Deadlines", element="kairos-list", icon="clock", order=70, place="agenda",
                      help="The deadlines with the advance warning, those found in emails to confirm, a tip for each. «Done» moves recurring ones to the next date."),
                 page("deadline/:id", "Deadline", element="kairos-detail", detail=True, parent="deadlines")],
          widgets=[widget("upcoming", "Deadlines", element="kairos-widget", sizes=["s", "m", "l"], size="m", auto=True,
                          open_page="deadlines", icon="clock")])
kit.finish()
