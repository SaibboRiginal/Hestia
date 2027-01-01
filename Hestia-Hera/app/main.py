"""Hestia-Hera — important people («People», port 19025, dossier docs/work/2026-10-24-whole-cindy-brainstorm W5 A4).

Data in Archive (``/api/people-store``), dates in the calendar as Chronos special events, notices through Hermes,
settings in Themis, the daily check in the agenda, tools for the assistant and Telegram over MCP.
"""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi import Body
from hestia_common.i18n import t as tr, word_regex  # fixed texts in the owner's language

try:
    import hestia_common  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Hestia-Shared"))

from hestia_common import recap
from hestia_common.agenda_client import job_rule, tells
from hestia_common.display import action, display, item, page as place
from hestia_common.mcp_helpers import MCPTool, undo
from hestia_common.module_kit import ModuleKit
from hestia_common.oracle_usecases import capabilities as llm_capabilities, usecase
from hestia_common.plugin_client import on_device, page, widget
from hestia_common.transfer import StoreSection, Transfer

from .core.service import GIFT_USE, People

API = "/api/people"
kit = ModuleKit("hera", port=19025, api=API, domain="people", title="People", store="people-store",
                when_to_use="important people: birthdays, anniversaries, tastes, gift ideas, when to reach out",
                manual="People cards (people_list, people_get): relationship, important dates (go to the calendar with notice), likes and dislikes, gift ideas. When the user mentions a gift or a taste of a person save it (people_gift_idea, people_like); anything else worth having at hand about them (new job, exam, trip, what to ask next time) with people_remember. The user writes and calls people on their own: you see none of it, know only what they tell you. people_contact marks that they were in touch.")
app = kit.app
people = People(kit.store, kit.settings.get, tz_name=kit.tz, hub=kit.hub)


# ── REST (WebUI plugin, Hermes actions, Chronos push) ────────────────────────
@app.get(API)
def list_people(q: str = ""):
    return {"items": people.list(q)}


@app.post(API)
def add_person(body: dict = Body(...)):
    return people.save(body)


@app.get(f"{API}/upcoming")
def upcoming(days: int = 30):
    return {"items": people.upcoming(days)}


@app.get(f"{API}/{{pid}}")
def get_person(pid: str):
    return people.view(people.find(pid))


@app.put(f"{API}/{{pid}}")
def update_person(pid: str, body: dict = Body(...)):
    return people.save(body, pid)


@app.delete(f"{API}/{{pid}}")
def delete_person(pid: str):
    return people.delete(pid)


@app.post(f"{API}/{{pid}}/contact")
def contact(pid: str, body: dict = Body(default={})):
    return people.contact(pid, str(body.get("note") or ""), str(body.get("date") or ""))


@app.post(f"{API}/{{pid}}/gift")
def add_gift(pid: str, body: dict = Body(...)):
    return people.gift_idea(pid, str(body.get("idea") or ""), source="webui")


@app.post(f"{API}/{{pid}}/gift/{{gid}}/done")
def gift_done(pid: str, gid: str):
    return people.gift_done(pid, gid)


@app.post(f"{API}/{{pid}}/like")
def add_like(pid: str, body: dict = Body(...)):
    return people.like(pid, str(body.get("text") or ""), bool(body.get("dislike")))


@app.put(f"{API}/{{pid}}/gift/{{gid}}")
def gift_state(pid: str, gid: str, body: dict = Body(...)):
    """{state: idea | planned | given}: planned = a reminder in the calendar to get it."""
    return people.gift_state(pid, gid, str(body.get("state") or ""))


@app.post(f"{API}/{{pid}}/fact")
def add_fact(pid: str, body: dict = Body(...)):
    return people.remember(pid, str(body.get("text") or ""))


@app.delete(f"{API}/{{pid}}/item/{{kind}}")
def drop_item(pid: str, kind: str, ref: str):
    """kind: fact | like | dislike | gift | date; ref = its id or its text."""
    return people.forget(pid, kind, ref)


@app.post(f"{API}/{{pid}}/suggest")
def suggest(pid: str, body: dict = Body(default={})):
    """One gift thought of from what is known; again = another one. Only a proposal."""
    return people.suggest_gift(pid, bool(body.get("again")))


@app.post(f"{API}/{{pid}}/suggest/take")
def suggest_take(pid: str):
    return people.take_suggestion(pid)


@app.post(f"{API}/moment")
def special_moment(body: dict = Body(...)):
    """Chronos ``special_moment`` (capability ``special_moment_endpoint``)."""
    return people.moment(body)


@app.post(f"{API}/daily")
def daily():
    """Agenda job ``hera.daily``."""
    return people.daily()


app.include_router(recap.recap_router("hera", lambda d, n: recap.piece("hera", tr("People"), icon="user", order=25,
                                                                       **people.recap(d, n)),
                                      today=people.today))


# ── tools ────────────────────────────────────────────────────────────────────
def _when(days: int) -> str:
    return tr("today") if days == 0 else tr("tomorrow") if days == 1 else tr("in {0} days", days)


def _card(p: dict) -> dict:
    lines = [f"{d['label']}: {d['day'][-2:]}/{d['day'][-5:-3]} ({_when(d['in_days'])})" for d in p["dates"]]
    if p.get("likes"):
        lines.append(tr("Likes: ") + ", ".join(p["likes"][:8]))
    if p.get("dislikes"):
        lines.append(tr("Dislikes: ") + ", ".join(p["dislikes"][:8]))
    if p.get("gift_ideas"):
        lines.append(tr("Gift ideas: ") + "; ".join(g["text"] for g in p["gift_ideas"][:6]))
    lines += [f"• {f['text']}" for f in p["facts"][:5]]
    if p.get("suggestion"):
        lines.append(tr("A gift I thought of: {0}", f"{p['suggestion']['idea']}. {p['suggestion']['why']}"))
    if p.get("last_contact"):
        lines.append(tr("Last talked: {0}", p['last_contact']))
    return display(p["name"], subtitle=p.get("detail") or _relation(p.get("relation")), lines=lines,
                   actions=[action(tr("Think of a gift"), "people_gift_suggest", {"person": p["id"]}),
                            action(tr("Remember"), "people_remember", {"person": p["id"]}),
                            action(tr("Gift idea"), "people_gift_idea", {"person": p["id"]}),
                            action(tr("I talked to them"), "people_contact", {"person": p["id"]}, style="primary")],
                   open=place(f"person/{p['id']}"))


def _list(query: str = "") -> dict:
    items = people.list(query)
    return {"count": len(items), "items": [{"id": p["id"], "name": p["name"], "relation": p.get("relation")}
                                           for p in items],
            "display": display(tr("People"), items=[item(p["name"], [p.get("detail") or _relation(p.get("relation"))],
                                                                  open=place(f"person/{p['id']}")) for p in items[:30]],
                               lines=[] if items else [tr("No person saved.")],
                               actions=[action(tr("Add"), "people_add", style="primary")])}


def _get(person: str) -> dict:
    p = people.view(people.find(person))
    return {**p, "display": _card(p)}


def _add(name: str, relation: str = "", detail: str = "", birthday: str = "", likes: list | None = None, notes: str = "",
         contact_every_days: int | None = None) -> dict:
    p = people.save({"name": name, "relation": relation or "other", "detail": detail, "birthday": birthday, "likes": likes or [],
                     "notes": notes, "contact_every_days": contact_every_days})
    return {"saved": True, "id": p["id"], "name": p["name"], "undo": undo("people_delete", person=p["id"]),
            "display": _card(p)}


def _update(person: str, relation: str = "", detail: str = "", birthday: str = "", notes: str = "", contact_every_days: int | None = None,
            date_label: str = "", date_day: str = "") -> dict:
    body = {k: v for k, v in {"relation": relation, "detail": detail, "birthday": birthday, "notes": notes,
                              "contact_every_days": contact_every_days}.items() if v}
    if date_label and date_day:
        body["dates"] = [{"label": date_label, "day": date_day, "kind": "anniversary"
                          if word_regex("{0}", "people.anniversary").search(date_label) else "custom"}]
    p = people.save(body, people.find(person)["id"])
    return {"saved": True, "display": _card(p)}


def _suggest(person: str, again: bool = False) -> dict:
    p = people.suggest_gift(person, again)
    s = p.get("suggestion")
    if not s or p.get("failed"):
        return {"idea": None, "display": display(p["name"], lines=[tr("Nothing comes to mind right now.")])}
    return {"idea": s["idea"], "why": s["why"], "display": display(tr("A gift for {0}", p["name"]), subtitle=s["idea"], lines=[s["why"]] if s["why"] else [], open=place("gifts"),
            actions=[action(tr("Keep the idea"), "people_gift_idea", {"person": p["id"], "idea": s["idea"]}, style="primary"),
                     action(tr("Another idea"), "people_gift_suggest", {"person": p["id"], "again": True})])}


S, I, L = {"type": "string"}, {"type": "integer"}, {"type": "array", "items": {"type": "string"}}
P = {"type": "string", "description": "person's name or id"}
G = "people"
kit.tools([
    MCPTool(name="people_list", description="The important people saved (query = part of the name or relation).",
            parameters={"type": "object", "properties": {"query": S}}, handler=_list, title="People",
            clients=["telegram", "ui"], telegram_group=G, telegram={"section": "People", "primary": 1}),
    MCPTool(name="people_get", description="A person's card: dates, likes, gift ideas, last contact.",
            parameters={"type": "object", "properties": {"person": P}, "required": ["person"]}, handler=_get,
            title="Person card", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "People"}),
    MCPTool(name="people_add", description=("Add a person. relation: partner|family|friend|colleague|other; birthday DD/MM or YYYY-MM-DD "
                                            "(goes into the calendar with a reminder)."),
            parameters={"type": "object", "properties": {"name": S, "relation": {"type": "string", "enum": [
                "partner", "family", "friend", "colleague", "other"]}, "detail": {"type": "string", "description": "who they are to the user: sister, neighbour, boss"}, "birthday": S, "likes": L, "notes": S,
                "contact_every_days": I}, "required": ["name"]},
            handler=_add, title="Add person", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "People", "primary": 2}),
    MCPTool(name="people_update", description="Edit a person; date_label + date_day add a date (e.g. «Anniversary» 14/02).",
            parameters={"type": "object", "properties": {"person": P, "relation": S, "detail": S, "birthday": S, "notes": S,
                                                         "contact_every_days": I, "date_label": S, "date_day": S},
                        "required": ["person"]},
            handler=_update, title="Edit person", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "People"}),
    MCPTool(name="people_delete", description="Delete a person's card (and their dates from the calendar).",
            parameters={"type": "object", "properties": {"person": P}, "required": ["person"]},
            handler=lambda person: people.delete(person), title="Delete person", method="POST",
            clients=["telegram", "ui"], telegram_group=G, telegram={"section": "People"}),
    MCPTool(name="people_gift_idea", description="Save a gift idea for a person (also said in passing in chat: «Anna would like…»).",
            parameters={"type": "object", "properties": {"person": P, "idea": S}, "required": ["person", "idea"]},
            handler=lambda person, idea: {"saved": True, **_short(people.gift_idea(person, idea))},
            title="Gift idea", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "Gifts", "primary": 3}),
    MCPTool(name="people_like", description="Save a like (or with dislike=true something they do not like).",
            parameters={"type": "object", "properties": {"person": P, "text": S, "dislike": {"type": "boolean"}},
                        "required": ["person", "text"]},
            handler=lambda person, text, dislike=False: {"saved": True, **_short(people.like(person, text, dislike))},
            title="A person's taste", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "People"}),
    MCPTool(name="people_remember", description="Save something about a person worth having at hand (a new job, an exam, what to ask them next time).",
            parameters={"type": "object", "properties": {"person": P, "text": S}, "required": ["person", "text"]},
            handler=lambda person, text: {"saved": True, **_short(people.remember(person, text))}, title="Something to remember",
            method="POST", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "People"}),
    MCPTool(name="people_forget", description="Take one thing off a person's card: kind fact|like|dislike|gift|date, item = its text or label.",
            parameters={"type": "object", "properties": {"person": P, "kind": {"type": "string", "enum": ["fact", "like", "dislike", "gift", "date"]},
                                                         "item": S}, "required": ["person", "kind", "item"]},
            handler=lambda person, kind, item: {"removed": True, **_short(people.forget(person, kind, item))}, title="Forget one thing",
            method="POST", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "People"}),
    MCPTool(name="people_gift_state", description="A gift idea becomes planned (reminder in the calendar to get it), given (history) or idea again.",
            parameters={"type": "object", "properties": {"person": P, "gift": S, "state": {"type": "string", "enum": ["idea", "planned", "given"]}},
                        "required": ["person", "gift", "state"]},
            handler=lambda person, gift, state: {"saved": True, "display": _card(people.gift_state(person, gift, state))}, title="Gift chosen or given",
            method="POST", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Gifts"}),
    MCPTool(name="people_gift_suggest", description="Think of one gift from what is known about the person (again = another one). A proposal.",
            parameters={"type": "object", "properties": {"person": P, "again": {"type": "boolean"}}, "required": ["person"]},
            handler=_suggest, title="Think of a gift", method="POST", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Gifts"}),
    MCPTool(name="people_contact", description="Mark that the user heard from/saw a person (optional notes).",
            parameters={"type": "object", "properties": {"person": P, "note": S}, "required": ["person"]},
            handler=lambda person, note="": {"saved": True, **_short(people.contact(person, note))},
            title="I talked to them", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "People"}),
    MCPTool(name="people_upcoming", description="Birthdays and important dates of the next days (days, default 30) with gift ideas.",
            parameters={"type": "object", "properties": {"days": I}},
            handler=lambda days=30: {"items": people.upcoming(days),
                                     "display": display(tr("Upcoming dates"), open=place("dates"), items=[
                                         item(tr("{0} of {1}", u['label'], u['person']), [u["next"][8:10] + "/" + u["next"][5:7],
                                                                                _when(u['in_days'])])
                                         for u in people.upcoming(days)[:20]])},
            title="Upcoming dates", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "Gifts", "primary": 4}),
], prefix="people_")


def _short(p: dict) -> dict:
    return {"id": p["id"], "name": p["name"]}


transfer = Transfer("hera", kit.hub, sections=[
    StoreSection("people", "People", kit.store, ["person"], icon="user", title=lambda r: r["data"].get("name", "")),
    StoreSection("contacts", "Contacts", kit.store, ["interaction"], icon="list", depends_on=["people"]),
])
app.include_router(transfer.router())
kit.caps.update({"special_moment_endpoint": f"{API}/moment", **recap.capabilities(),
                 **llm_capabilities([usecase(GIFT_USE, "People · ideas for a gift", chain="fast", help="Thinks of a gift from what you told about a person.")])})
kit.capabilities(transfer.capabilities)
kit.agenda_rules(lambda: [job_rule("hera.daily", tr("People: who to call"), service="hera", path=f"{API}/daily",
                                   recurrence="FREQ=DAILY", start_at="2026-01-01T18:00:00", tz=kit.tz,
                                   tells=tells("When you have not heard from someone for longer than you wanted, I tell you at {time}.",
                                               page="hera:people"),
                                   description="A notice for whoever you haven't heard from for longer than the time you chose.")])
kit.on_warm(lambda: [people.sync_calendar(p) for p in people.store.items("person")])
def _relation(value: str | None) -> str:
    return {"partner": tr("Partner"), "family": tr("Family"), "friend": tr("Friend"), "colleague": tr("Colleague"),
            "other": tr("Other")}.get(value or "other", tr("Other"))


kit.search("People", rows=people.list, title=lambda p: p["name"], icon="user", order=30,
           hint=lambda p: _relation(p.get("relation")), link=lambda p: f"person/{p['id']}",
           more=lambda p: [p.get("relation"), p.get("notes"), p.get("likes"), [g.get("text") for g in p.get("gift_ideas") or []], [f.get("text") for f in p.get("facts") or []]])
kit.webui(offline=on_device(ready=[
        f"{API}"], writes=[
            f"POST {API}/*/contact", f"POST {API}/*/gift", f"POST {API}/*/gift/*/done", f"POST {API}/*/like",
            f"POST {API}/*/fact"]), icon="user", color="pink", description="The important people: dates in the calendar, tastes, gift ideas.",
          pages=[page("people", "People", element="hera-people", icon="user", order=90, inside="Who I care about",
                      help="Who matters to you: dates to remember, what they like, gifts, things you told me about them."),
                 page("person/:id", "Person", element="hera-person", detail=True, parent="people"),
                 page("dates", "Special dates", element="hera-dates", detail=True, parent="people"),
                 page("gifts", "Gift ideas", element="hera-gifts", detail=True, parent="people")],
          widgets=[widget("upcoming", "Upcoming dates", element="hera-soon-widget", sizes=["s", "m", "l"], size="m",
                          auto=True, open_page="people", icon="heart")])
kit.finish()
