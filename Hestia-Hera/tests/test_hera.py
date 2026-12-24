"""Hera (Persone): cards, dates to the calendar, gift ideas, contacts, special moment, endpoints. Markers: unit, api"""
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

_ROOT = Path(__file__).parents[1]
for _p in (str(_ROOT), str(_ROOT.parent / "Hestia-Shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from hestia_common.module_kit import FakeArchive, Invalid, NotFound, Store

from app.core.service import People, next_occurrence, parse_day

pytestmark = pytest.mark.unit


@pytest.fixture
def hp():
    hub = FakeArchive()
    return People(Store(hub, "people-store", min_refresh_seconds=0), lambda k, d=None: d, hub=hub), hub


def test_parse_day_forms():
    assert parse_day("14/02") == "02-14"
    assert parse_day("3/7/1990") == "1990-07-03"
    assert parse_day("1990-07-03") == "1990-07-03"
    with pytest.raises(Invalid):
        parse_day("31/02")
    assert next_occurrence("02-29", date(2027, 3, 1)) == date(2028, 2, 29)


def test_card_dates_go_to_calendar(hp):
    people, hub = hp
    p = people.save({"name": "Anna", "relation": "friend", "birthday": "14/02", "likes": "libri, tè"})
    assert p["likes"] == ["libri", "tè"] and p["dates"][0]["kind"] == "birthday"
    assert ("chronos", "POST", "api/special") in hub.calls
    people.gift_idea("anna", "Un romanzo di Calvino")
    people.gift_idea("Anna", "un romanzo di calvino")          # same idea once
    assert len(people.find("Anna")["gift_ideas"]) == 1
    with pytest.raises(NotFound):
        people.find("Luca")


def test_contact_due_and_daily_notice(hp):
    people, hub = hp
    p = people.save({"name": "Nonna", "relation": "family", "contact_every_days": 7})
    people.contact(p["id"], when=(people.today() - timedelta(days=8)).isoformat())
    assert people.list()[0]["contact_due_in"] == -1
    assert people.daily()["due"] == 1 and ("hermes", "POST", f"hera-contact-{p['id']}") in hub.calls


def test_special_moment_sends_gift_ideas(hp):
    people, hub = hp
    p = people.save({"name": "Marta", "birthday": "01/01"})
    assert people.moment({"person_id": p["id"]})["ideas"] == 0
    people.gift_idea(p["id"], "Orecchini")
    assert people.moment({"person_id": p["id"]}) == {"handled": True, "ideas": 1}


@pytest.mark.api
def test_endpoints_and_tools(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    hub = FakeArchive()
    store = Store(hub, "people-store", min_refresh_seconds=0)
    monkeypatch.setattr(main, "people", People(store, lambda k, d=None: d, hub=hub))
    c = TestClient(main.app)
    pid = c.post("/api/people", json={"name": "Gio", "birthday": "05/05"}).json()["id"]
    assert c.get("/api/people").json()["items"][0]["name"] == "Gio"
    assert c.post("/api/people/tools/gift_idea", json={"person": "Gio", "idea": "Vinile"}).json()["saved"] is True
    assert c.get(f"/api/people/{pid}").json()["gift_ideas"][0]["text"] == "Vinile"
    reg = main.kit.registration()
    assert reg["capabilities"]["special_moment_endpoint"] == "/api/people/moment"
    assert reg["capabilities"]["recap_endpoint"]


# ── one person at a time (docs/work/2026-12-22-pages-redesign §3.13) ─────────
def test_a_date_keeps_its_place_in_the_calendar(hp):
    people, hub = hp
    p = people.save({"name": "Anna", "birthday": "14/02", "dates": [{"label": "Onomastico", "day": "26/07"}]})
    ids = {d["label"]: d["id"] for d in p["dates"]}
    again = people.save({"birthday": "15/02/1995"}, p["id"])
    assert {d["id"] for d in again["dates"]} == set(ids.values())
    born = next(d for d in again["dates"] if d["kind"] == "birthday")
    assert born["turns"] == int(born["next"][:4]) - 1995
    left = people.forget("Anna", "date", ids["Onomastico"])
    assert [d["kind"] for d in left["dates"]] == ["birthday"]
    assert ("chronos", "DELETE", f"api/special/hera-{p['id']}-{ids['Onomastico']}") in hub.calls


def test_older_dates_keep_the_key_they_had(hp):
    people, _ = hp
    p = people.save({"name": "Bea"})
    people.store.upsert("person", p["id"], {**people.store.data("person", p["id"]), "dates": [{"kind": "event", "label": "x", "day": "03-04", "lead_days": 7}]}, ref_id="bea")
    assert people.view(people.find("Bea"))["dates"][0]["id"] == "0"


def test_what_is_told_can_be_forgotten(hp):
    people, _ = hp
    p = people.save({"name": "Luca", "likes": ["jazz"], "detail": "amico di scuola", "contact_every_days": 10})
    p = people.remember("Luca", "Ha cambiato lavoro")
    assert p["detail"] == "amico di scuola" and len(people.remember("Luca", "ha cambiato lavoro")["facts"]) == 1
    assert people.forget("Luca", "fact", "cambiato")["facts"] == []
    assert people.forget("Luca", "like", "Jazz")["likes"] == []
    with pytest.raises(NotFound):
        people.forget("Luca", "like", "rock")
    assert people.save({"contact_every_days": None}, p["id"])["contact_every_days"] is None


def test_a_gift_becomes_a_reminder_then_history(hp):
    people, hub = hp
    p = people.save({"name": "Anna", "birthday": (people.today() + timedelta(days=20)).strftime("%d/%m")})
    people.gift_idea("Anna", "Acquerelli")
    g = people.gift_state("Anna", "acquerelli", "planned")["gifts"][0]
    assert g["state"] == "planned" and ("chronos", "POST", "api/agenda/calendar/reminder") in hub.calls
    v = people.gift_done("Anna", g["id"])
    assert v["gifts"][0]["state"] == "given" and v["gift_ideas"] == [] and v["gifts"][0]["given_on"] == people.today().isoformat()


def test_a_gift_is_thought_of_only_from_what_is_known(hp):
    people, hub = hp
    p = people.save({"name": "Anna"})
    with pytest.raises(Invalid):
        people.suggest_gift("Anna")
    people.like("Anna", "dipingere")
    asked = []
    hub.llm = lambda prompt, **kw: asked.append(prompt) or ('{"idea":"Acquerelli","why":"dipinge"}' if len(asked) == 1 else '{"idea":"Un corso","why":""}')
    assert people.suggest_gift("Anna")["suggestion"]["idea"] == "Acquerelli"
    assert people.suggest_gift("Anna")["suggestion"]["idea"] == "Acquerelli" and len(asked) == 1        # kept: no second call
    assert people.suggest_gift("Anna", again=True)["suggestion"]["idea"] == "Un corso" and "Acquerelli" in asked[1]
    v = people.take_suggestion("Anna")
    assert v["suggestion"] is None and v["gifts"][0]["state"] == "planned"
    hub.llm = lambda prompt, **kw: None
    assert people.suggest_gift(p["id"])["failed"] is True


def test_deleting_a_person_takes_the_gift_reminder_off_the_calendar(hp):
    people, _hub = hp
    asked = []
    people._hub = lambda method, path, body=None, query=None: asked.append((method, path, query)) or {"id": "cal-7"}
    p = people.save({"name": "Anna", "birthday": "14/02"})
    people.gift_idea("Anna", "Acquerelli")
    people.gift_state("Anna", "acquerelli", "planned")
    people.delete(p["id"])
    assert ("DELETE", "api/agenda/calendar", {"id": "cal-7"}) in asked


# ── three review rounds (docs/work/2026-12-23-three-review-rounds) ───────────
def test_contact_dates_are_checked_and_never_go_back(hp):
    people, hub = hp
    p = people.save({"name": "Luca", "contact_every_days": 10})
    assert people.list()[0]["contact_due_in"] == 10                    # never heard yet: counted from the day it was asked
    for bad in ("boh", (people.today() + timedelta(days=2)).isoformat()):
        with pytest.raises(Invalid):
            people.contact(p["id"], when=bad)
    people.contact(p["id"])
    people.contact(p["id"], when="2020-01-01")
    assert people.find("Luca")["last_contact"] == people.today().isoformat()
    people.delete(p["id"])
    assert people.store.items("interaction") == []


def test_dates_keep_their_notice_and_are_not_doubled(hp):
    people, _ = hp
    p = people.save({"name": "Ada", "birthday": "14/02", "lead_days": 20, "notes": None})
    assert p["notes"] == "" and people.save({"birthday": "15/02"}, p["id"])["dates"][0]["lead_days"] == 20
    for day in ("10/06", "11/06"):
        out = people.save({"dates": [{"label": "Laurea", "day": day}]}, p["id"])
    assert [d["day"] for d in out["dates"] if d["label"] == "Laurea"] == ["06-11"]
    with pytest.raises(Invalid):
        people.save({"contact_every_days": "spesso"}, p["id"])
