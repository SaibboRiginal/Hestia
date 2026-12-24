"""Psyche («Umore»): check-ins, chat capture merge/undo, summaries, insights, signals, recap, endpoints. Markers: unit"""
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

_ROOT = Path(__file__).parents[1]
for _p in (str(_ROOT), str(_ROOT.parent / "Hestia-Shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from hestia_common.module_kit import FakeArchive, Invalid, NotFound, Store

from app.core.service import Psyche

pytestmark = pytest.mark.unit


def _settings(values=None):
    values = values or {}
    return lambda k, d=None: values.get(k, d)


@pytest.fixture
def ps():
    hub = FakeArchive()
    return Psyche(Store(hub, "mood-store", min_refresh_seconds=0), _settings()), hub


def _day(p, n):
    return (p.today() - timedelta(days=n)).isoformat()


def test_log_validates_and_keeps_only_the_vocabulary(ps):
    p, _ = ps
    r = p.log({"mood": "2", "energy": 1, "labels": ["Stanco", "giu", "boh"], "causes": "lavoro, sonno, x",
               "source": "tap"})
    assert r["mood"] == 2 and r["energy"] == 1 and r["labels"] == ["tired", "down"]
    assert r["causes"] == ["work", "sleep"] and r["source"] == "tap" and r["mood_word"] == "giù"
    assert r["date"] == p.today().isoformat()
    for bad in ({"mood": 0}, {"mood": 6}, {}, {"mood": "molto"}, {"mood": 3, "date": "2999-01-01"}):
        with pytest.raises(Invalid):
            p.log(bad)
    assert p.log({"mood": 4, "date": "ieri"})["date"] == _day(p, 1)


def test_update_delete_and_not_found(ps):
    p, _ = ps
    r = p.log({"mood": 3})
    assert p.update(r["id"], {"mood": 5, "note": "cena con amici"})["mood"] == 5
    assert p.find(r["id"])["note"] == "cena con amici"
    assert p.delete(r["id"])["deleted"]
    with pytest.raises(NotFound):
        p.find(r["id"])


def test_chat_capture_merges_close_ones_and_undo_removes_the_last(ps):
    p, _ = ps
    a = p.capture({"mood": 2, "energy": 1, "labels": ["stanco"], "quote": "oggi sono stanco morto"})
    assert not a["merged"] and a["source"] == "chat"
    b = p.capture({"mood": 3, "labels": ["nervoso"], "quote": "e pure nervoso"})
    assert b["merged"] and b["id"] == a["id"] and b["labels"] == ["tired", "nervous"]
    assert b["energy"] == 1 and "stanco morto" in b["quote"] and "nervoso" in b["quote"]
    assert len(p.entries()) == 1
    p.log({"mood": 4, "source": "tap"})                  # a tap is never undone by «non segnarlo»
    out = p.undo_capture()
    assert out["deleted"] and out["id"] == a["id"]
    assert [r["source"] for r in p.entries()] == ["tap"]
    assert p.undo_capture() == {"deleted": False}


def test_capture_without_merge_window_adds(ps):
    hub = FakeArchive()
    p = Psyche(Store(hub, "mood-store", min_refresh_seconds=0), _settings({"psyche.capture.merge_minutes": 0}))
    p.capture({"mood": 2, "quote": "stanco"})
    p.capture({"mood": 4, "quote": "ora meglio"})
    assert len(p.entries()) == 2


def test_day_summary_last_wins(ps):
    p, _ = ps
    p.log({"mood": 2, "labels": ["stanco"]})
    p.log({"mood": 4, "labels": ["contento"], "energy": 3})
    s = p.today_view()["summary"]
    assert s["mood"] == 4 and s["min"] == 2 and s["max"] == 4 and s["labels"] == ["tired", "happy"]
    assert s["count"] == 2 and s["energy"] == 3


def test_insights_need_enough_days_then_speak_plainly(ps):
    p, _ = ps
    p.log({"mood": 3})
    out = p.insights()
    assert not out["enough"] and "Servono ancora 6 giorni" in out["sentences"][0]
    for n in range(1, 12):
        p.log({"mood": 2 if n % 2 else 4, "date": _day(p, n), "labels": ["stanco"] if n % 2 else ["sereno"],
               "causes": ["work"] if n % 2 else ["sport"]})
    out = p.insights()
    text = " ".join(out["sentences"])
    assert out["enough"] and "Ultimi 30 giorni" in text and "stanco" in text
    assert "«lavoro»" in text and "«sport»" in text
    assert "perché" not in text.lower()                  # never a cause


def test_signals_low_streak_energy_and_weekly_metrics(ps):
    p, _ = ps
    for n in range(0, 4):
        p.log({"mood": 1, "energy": 1, "date": _day(p, n)})
    sigs, mets = p.signals()
    keys = {s["key"] for s in sigs}
    assert {"low_streak", "energy_low"} <= keys
    assert {m["name"] for m in mets} == {"mood.avg", "mood.energy"}


def test_signals_drop_and_good_streak(ps):
    p, _ = ps
    for n in range(8, 20):
        p.log({"mood": 5, "date": _day(p, n)})
    for n in range(0, 5):
        p.log({"mood": 3, "date": _day(p, n)})
    keys = {s["key"] for s in p.signals()[0]}
    assert "mood_drop" in keys and "good_streak" not in keys
    hub = FakeArchive()
    q = Psyche(Store(hub, "mood-store", min_refresh_seconds=0), _settings())
    for n in range(0, 6):
        q.log({"mood": 5, "date": _day(q, n)})
    assert "good_streak" in {s["key"] for s in q.signals()[0]}


def test_recap_piece_and_checkin(ps):
    p, _ = ps
    today = p.today()
    r = p.recap(today, today + timedelta(days=1))
    assert r["done"] == [] and r["actions"] == [{"label": "Come stai?", "command": "mood_log"}]
    ask = p.checkin()
    assert ask["key"] == "psyche.checkin" and len(ask["actions"]) == 3
    assert all(a["service"] == "psyche" and a["path"] == "/api/mood" and a["resolves"] for a in ask["actions"])
    for n in range(0, 3):
        p.log({"mood": 2, "energy": 2, "labels": ["stanco"], "date": _day(p, n)})
    r = p.recap(today, today + timedelta(days=1))
    assert r["done"][0]["text"].startswith("Umore 2/5") and r["done"][0]["tone"] == "warning"
    assert r["next"] and not r["actions"] and p.checkin() is None


def test_context_text(ps):
    p, _ = ps
    assert "no data" in p.context_text()
    p.log({"mood": 4, "labels": ["sereno"]})
    assert "4/5 (calm)" in p.context_text()


def test_endpoints_capture_and_tools():
    from fastapi.testclient import TestClient
    from app import main
    hub = FakeArchive()
    main.psyche.store = Store(hub, "mood-store", min_refresh_seconds=0)
    main.signals.changed = lambda: None
    c = TestClient(main.app)
    assert "logs" in c.get("/api/logs").json()        # System health reads every module's log
    out = c.post("/api/mood/capture", json={"mood": 2, "labels": ["stanco"], "quote": "sono stanco"}).json()
    assert out["source"] == "chat" and out["labels"] == ["tired"]
    assert c.get("/api/mood/today").json()["summary"]["mood"] == 2
    assert c.post("/api/mood/capture/undo").json()["deleted"]
    assert c.post("/api/mood/tap", json={"mood": 4}).json()["source"] == "tap"
    logged = c.post("/api/mood/tools/log", json={"mood": "5", "labels": "contento"}).json()
    assert logged["saved"] and logged["undo"]["tool"] == "mood_delete"
    assert "display" in c.get("/api/mood/tools/history").json()
    assert c.post("/api/mood/tools/delete", json={"last": True}).json()["deleted"]
    assert c.post("/api/mood", json={"mood": 9}).status_code == 422
    assert c.get("/api/mood/options").json()["labels"][0] == "tired"
    assert "Mood" in c.get("/api/module/context").json()["text"]
    assert c.post("/api/mood/checkin").json() == {"sent": False, "reason": "reminders_off"}
    piece = c.get("/api/module/recap").json()
    assert piece["module"] == "psyche"
    assert main.kit.registration()["capabilities"]["mood_capture_endpoint"] == "/api/mood/capture"


# ── «Today» and «How I'm doing» (docs/work/2026-12-22-pages-redesign §3.14) ──
def test_what_came_from_chat_waits_until_it_is_read(ps):
    p, _ = ps
    made = p.capture({"mood": 2, "quote": "sono distrutto"})
    assert p.today_view()["captured"]["id"] == made["id"]
    p.update(made["id"], {"seen": True})
    assert p.today_view()["captured"] is None
    p.capture({"mood": 1, "quote": "peggio"})                       # said again soon after: merged, to be read again
    assert p.today_view()["captured"]["id"] == made["id"]


def test_an_entry_put_back_keeps_its_hour_and_words(ps):
    p, _ = ps
    old = p.log({"mood": 2, "date": _day(p, 3), "quote": "stanco morto", "source": "chat"})
    p.delete(old["id"])
    back = p.log({**old, "seen": True})
    assert (back["at"], back["quote"], back["source"], back["date"]) == (old["at"], old["quote"], "chat", old["date"])


def test_a_past_day_has_its_own_view(ps):
    p, _ = ps
    p.log({"mood": 4, "date": _day(p, 2)})
    p.log({"mood": 2, "date": _day(p, 5), "note": "pioggia"})
    v = p.today_view(_day(p, 2))
    assert v["summary"]["mood"] == 4 and [d["said"] for d in v["recent"]] == ["pioggia"] and v["entries"] == 2


def test_a_pattern_needs_a_clear_difference_and_can_be_refused(ps):
    p, _ = ps
    for n in range(1, 5):
        p.log({"mood": 2, "causes": ["sleep"], "date": _day(p, n)})
    assert p.patterns() == []                                       # nothing to compare with
    for n in range(5, 15):
        p.log({"mood": 4, "causes": ["work"], "date": _day(p, n)})
    keys = [x["key"] for x in p.patterns()]
    assert "sleep.bad" in keys and p.trend()["pattern"] is not None
    p.refuse("sleep.bad")
    assert "sleep.bad" not in [x["key"] for x in p.patterns()] and not any("sonno" in s for s in p.insights()["sentences"])
    p.refuse("sleep.bad", back=True)
    assert "sleep.bad" in [x["key"] for x in p.patterns()]
    with pytest.raises(Invalid):
        p.refuse("moon.bad")


def test_the_five_weeks_begin_on_a_monday(ps):
    p, _ = ps
    p.log({"mood": 5})
    t = p.trend()
    assert date.fromisoformat(t["from"]).weekday() == 0 and p.today().isoformat() in t["days"] and len(t["weekdays"]) == 7


def test_a_quiet_capture_never_empties_the_note(ps):
    p = ps[0] if isinstance(ps, tuple) else ps
    p.capture({"mood": 3, "note": "esame passato", "quote": "ho passato l'esame"})
    assert p.capture({"mood": 4, "note": "", "quote": "che bello"})["note"] == "esame passato"
    with pytest.raises(Invalid):
        p.capture({"mood": "inf"})
