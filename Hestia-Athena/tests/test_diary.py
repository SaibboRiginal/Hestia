"""The assistant's diary and «What I know about you» (docs/work/2026-12-22-pages-redesign §3.4): Archive, Hermes, Oracle
and the modules are a fake behind ``Learning._route``; the clock is fixed."""
from __future__ import annotations

import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

_APP = Path(__file__).parents[1] / "app"
_SHARED = Path(__file__).parents[2] / "Hestia-Shared"
for _p in (str(_APP), str(_SHARED)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from core.diary import Diary, build_router, notice_entry, plain, telegram_card  # noqa: E402
from core.learning import Learning  # noqa: E402

NOW = datetime(2026, 12, 22, 18, 0).astimezone()


def _at(h, day=22):
    return datetime(2026, 12, day, h, 0).astimezone().isoformat()


class _Hub:
    def __init__(self):
        self.calls: list[tuple] = []
        self.jobs: list[dict] = []
        self.rows = [{"id": "l1", "kind": "learning", "ref_id": "1", "at": _at(3), "data": {
            "id": "l1", "action": "add", "memory_id": 1, "fact": "No mushrooms", "quote": "I never eat mushrooms", "at": _at(3)}}]
        self.notices = [
            {"id": "n1", "created_at": _at(9, 20), "title": "Payment", "message": "🔑 <b>Add it?</b>", "level": "info", "pending": True,
             "actions": [{"id": "yes", "label": "✅ Yes"}], "source": "plutus"},
            {"id": "n2", "created_at": _at(11), "title": "Plan updated", "message": "I moved the run.", "level": "info", "source": "chronos"},
            {"id": "n3", "created_at": _at(12), "title": "x", "message": "x", "event_type": "assistant.digest"},
            {"id": "n4", "created_at": _at(12, 21), "title": "Old", "message": "Yesterday's", "source": "chronos"}]

    def __call__(self, service, method, path, body=None, query=None, timeout=10):
        self.calls.append((service, method, path, body))
        if path.startswith("api/athena-store"):
            if method == "PUT":
                self.rows = [r for r in self.rows if r["id"] != body["rows"][0]["id"]] + body["rows"]
                return 200, {}
            return 200, {"rows": [r for r in self.rows if r["kind"] == query["kind"]]}
        if service == "hermes" and method == "GET":
            return 200, {"items": [n for n in self.notices if query["filter"] == "all" or n.get("pending")]}
        if service == "hermes":
            return 409, {"status": "already_handled"}
        if service == "chronos":
            return 200, {"overlays": []}
        if path == "api/ui/memory" and method == "GET":
            return 200, {"memories": [{"id": 1, "fact": "No mushrooms", "domains": ["food"]}, {"id": 2, "fact": "Short answers", "domains": ["general"]}]}
        if path == "api/ui/doing":
            return 200, {"jobs": self.jobs if query["day"] == "2026-12-22" else []}
        if path.startswith("api/ui/doing/"):
            return 200, {"running": [], "rev": 1, "asked": query}
        return 200, {"status": "ok"}


@pytest.fixture
def diary(monkeypatch):
    hub, learning = _Hub(), Learning("http://hub/api")
    monkeypatch.setattr(learning, "_route", hub)
    pieces = [{"module": "plutus", "title": "Expenses", "handled": [{"text": "2 payments", "at": _at(10), "why": "In your emails", "page": "transactions"}]},
              {"module": "chronos", "title": "Agenda", "handled": [{"text": "Backup"}]}]
    runtime = SimpleNamespace(recap=SimpleNamespace(collect=lambda a, b: pieces), evidence=SimpleNamespace(known_days=lambda: 39),
                              reflection=SimpleNamespace(observations=lambda since_days: [{"id": "o1", "day": "2026-12-22", "at": _at(8), "text": "You order on Thursdays", "reasoning": "4 of 5"}]),
                              talk=SimpleNamespace(recent=lambda days: []))
    return Diary(runtime, learning, now=lambda: NOW), hub


@pytest.mark.unit
def test_one_line_of_time_with_the_questions_on_top(diary):
    d, _ = diary
    out = d.day()
    assert [e["kind"] for e in out["entries"]] == ["told", "did", "noticed", "learned", "did"]    # newest first, no time = last
    assert out["waiting"][0]["text"] == "Add it?" and out["waiting"][0]["actions"][0]["label"] == "Yes"
    did = out["entries"][1]
    assert did["why"] == "In your emails" and did["link"] == {"module": "plutus", "page": "transactions"}
    assert out["entries"][3]["undo"] == "l1" and "I never eat mushrooms" in out["entries"][3]["why"]
    assert (out["me"]["known"], out["me"]["days"], out["me"]["done"]) == (2, 39, 3)


@pytest.mark.unit
def test_a_day_before_has_its_own_things_and_no_questions(diary):
    d, _ = diary
    out = d.day(date(2026, 12, 21))
    assert out["waiting"] == [] and "me" not in out
    assert [e["text"] for e in out["entries"] if e["kind"] == "told"] == ["Yesterday's"]
    assert d.day(date(2027, 1, 1))["day"] == "2026-12-22"                      # never a day to come


@pytest.mark.unit
def test_a_part_that_fails_never_hides_the_day(diary):
    d, _ = diary
    d.runtime.recap.collect = lambda a, b: 1 / 0
    assert {e["kind"] for e in d.day()["entries"]} == {"told", "noticed", "learned"}


@pytest.mark.unit
def test_long_notices_are_said_in_one_sentence():
    long = "Version 1.0.2 is out (you have 1.0.1). News:\n" + "• something\n" * 40
    assert notice_entry({"id": "a", "title": "Update", "message": long, "pending": True})["text"] == "Version 1.0.2 is out (you have 1.0.1)."
    assert notice_entry({"id": "a", "title": "New houses", "message": "x " * 300})["text"] == "New houses"
    assert notice_entry({"id": "a", "title": "Price", "message": "<b>Price</b>\n\nDown to 200"})["text"] == "Price: Down to 200"
    assert plain("🔑 <b>A &amp; B</b>") == "A & B"


@pytest.mark.unit
def test_what_i_know_asks_only_what_is_not_confirmed(diary):
    d, _ = diary
    status, out = d.known()
    assert status == 200 and out["items"][0]["quote"] == "I never eat mushrooms"
    assert [c["id"] for c in out["confirm"]] == ["l1"] and out["confirm_total"] == 1
    assert d.learning.confirm("l1")[0] == 200 and d.known()[1]["confirm"] == []
    assert d.learning.confirm("nope")[0] == 404


@pytest.mark.api
def test_endpoints(diary):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    d, hub = diary
    app = FastAPI()
    app.include_router(build_router(d))
    c = TestClient(app)
    assert c.get("/api/athena/diary").json()["today"] is True
    assert c.get("/api/athena/diary?day=yesterday").status_code == 422
    assert c.post("/api/athena/diary/answer/n1", json={"action_id": "yes"}).status_code == 409
    assert hub.calls[-1][2:] == ("api/notifications/n1/answer", {"action_id": "yes", "client": "webui"})
    c.post("/api/athena/diary/answer/n1", json={"answer": "no"})
    assert hub.calls[-1][2] == "api/notifications/n1/reply"
    assert c.patch("/api/athena/known/1", json={"fact": "Mushrooms only fried", "entry": "l1"}).status_code == 200
    assert ("oracle", "PATCH", "api/ui/memory/1", {"fact": "Mushrooms only fried"}) in hub.calls and d.known()[1]["confirm"] == []
    assert c.delete("/api/athena/known/1").status_code == 200


@pytest.mark.unit
def test_the_card_for_telegram(diary):
    card = telegram_card(diary[0].day())
    assert card["items"][0]["title"] == "Add it?" and card["items"][1]["title"].startswith("11:00 I moved the run.")


@pytest.mark.unit
def test_a_day_that_could_not_be_read_says_so(diary, monkeypatch):
    diary, _ = diary
    assert diary.day()["missing"] is False
    route = diary.learning._route
    monkeypatch.setattr(diary.learning, "_route",
                        lambda service, *a, **k: (0, None) if service == "hermes" else route(service, *a, **k))
    day = diary.day()
    assert day["missing"] is True and day["entries"]                  # the rest of the day is still there
    assert telegram_card({**day, "entries": []})["lines"]


def _job(id, hour, name="I sort the mail", status="done", ended=True):
    at = datetime(2026, 12, 22, hour, 0).astimezone().timestamp()
    return {"id": id, "subject": "Email", "name": name, "icon": "mail", "model_label": "Gemini Flash", "status": status, "at": at,
            "ended_at": at + 9 if ended else None, "detail": "No model was free" if status == "failed" else ""}


@pytest.mark.unit
def test_the_jobs_of_a_kind_are_one_line_with_their_times(diary):
    d, hub = diary
    hub.jobs = [_job("now", 17, ended=False), _job("b", 16, status="failed"), _job("a", 9), _job("c", 8, name="I read listings")]
    jobs = [e for e in d.day()["entries"] if e["kind"] == "job"]
    assert [(j["text"], [r["id"] for r in j["runs"]], j["tone"]) for j in jobs] == [("I sort the mail", ["b", "a"], "error"), ("I read listings", ["c"], "")]
    assert all("I sort the mail" not in i["title"] for i in telegram_card(d.day())["items"])


@pytest.mark.api
def test_what_she_does_now_comes_from_who_runs_the_models(diary):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    d, hub = diary
    app = FastAPI()
    app.include_router(build_router(d))
    client = TestClient(app)
    assert client.get("/api/athena/doing/now", params={"job": "x"}).json()["asked"] == {"job": "x"}
    assert client.get("/api/athena/doing/x").status_code == 200
    assert ("oracle", "GET", "api/ui/doing/x", None) in hub.calls
