"""Regressions of the three review rounds (docs/work/2026-12-23-three-review-rounds)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest

TZ = ZoneInfo("Europe/Rome")


def _at(d, h, m=0):
    return datetime(2026, 10, d, h, m, tzinfo=TZ)


def _ev(title, start, end, **more):
    return {"id": title, "external_id": title, "source": "google", "title": title, "start_at": start.isoformat(),
            "end_at": end.isoformat(), "all_day": False, "status": "confirmed", **more}


@pytest.mark.unit
def test_a_whole_day_stays_on_its_day_and_a_long_one_goes_on():
    from services import day_view as V
    rows = [_ev("Feast", datetime(2026, 10, 24, tzinfo=timezone.utc), datetime(2026, 10, 25, tzinfo=timezone.utc), all_day=True),
            _ev("Trip", _at(20, 9), _at(27, 18))]
    with patch.object(V.archive_client, "list_items", return_value=rows) as asked:
        names = {d: [e["title"] for e in V.user_events(*V._bounds(date(2026, 10, d)))] for d in (23, 24, 25, 28)}
    assert names == {23: ["Trip"], 24: ["Trip", "Feast"], 25: ["Trip"], 28: []}
    assert asked.call_args.kwargs["ongoing"] is True


@pytest.mark.unit
def test_the_proposed_gap_never_ends_over_the_next_commitment():
    from services import smart_calendar as S
    day = [{"_start": _at(27, 15, 35), "_end": _at(27, 16)}]
    with patch.object(S, "_gap", return_value=timedelta(0)):
        assert S.free_slot([], day, timedelta(minutes=30), _at(27, 15, 5)) == _at(27, 16)
        assert S.free_slot([], day, timedelta(minutes=30), _at(27, 6)) == _at(27, 8)


@pytest.mark.unit
def test_a_reminder_says_how_far_it_really_is():
    from services import notification_worker as N
    now = _at(24, 10)
    said = [N._heading(b, now + timedelta(minutes=m), now) for b, m in (("1d", 480), ("1d", 1200), ("2h", 120), ("2h", 50), ("30m", 12))]
    assert said == ["Promemoria — oggi", "Promemoria — domani", "Promemoria — tra 2 ore", "Promemoria — tra 50 minuti",
                    "Promemoria — tra 10 minuti"]


@pytest.mark.unit
def test_a_whole_day_event_is_told_the_day_before_and_never_at_night():
    from services import notification_worker as N
    row = _ev("Feast", datetime(2026, 10, 25, tzinfo=timezone.utc), datetime(2026, 10, 26, tzinfo=timezone.utc), all_day=True, kind="event")
    sent = []

    class Clock(datetime):
        at = _at(24, 10)

        @classmethod
        def now(cls, tz=None):
            return cls.at.astimezone(tz)

    with patch.object(N, "datetime", Clock), patch.object(N.archive_client, "list_upcoming", return_value=[row]), \
            patch.object(N.archive_client, "mark_notified"), \
            patch.object(N.hermes_client, "publish_event", side_effect=lambda **k: sent.append(k["payload"]["_message"]) or True):
        N._tick()
        for Clock.at in (_at(25, 0, 30), _at(25, 7), _at(25, 8, 40)):
            row["last_notified_bucket"] = "1d"
            N._tick()
    assert len(sent) == 1 and "domani" in sent[0] and "25 ottobre 2026 (tutto il giorno)" in sent[0]


@pytest.mark.unit
def test_an_event_the_window_reaches_is_not_new():
    from services import sync_worker as S
    now = datetime.now(timezone.utc)

    def rec(name, days):
        return {"event_id": name, "title": name.split("#")[0], "start_datetime": (now + timedelta(days=days)).isoformat()}

    answers: list = [None, [rec("a", 3)], [rec("a", 3), rec("far", 120.0001), rec("gym#1", 4), rec("gym#2", 11), rec("mine", 5)]]
    told = []

    class Resp:
        content = b"x"

        def __init__(self, rows):
            self.rows = rows

        def raise_for_status(self):
            if self.rows is None:
                raise OSError("down")

        def json(self):
            return {"status_code": 200, "payload": {"events": self.rows}}

    def post(_url, json, timeout):
        return Resp(rows if json["query"]["provider"] == "google" else [])

    S._known_external_ids.clear(), S._seen_until.clear()
    S._first_tick_done = False
    with patch.object(S.requests, "post", side_effect=post), patch.object(S, "_drop_removed"), \
            patch.object(S.archive_client, "upsert_calendar_item"), \
            patch.object(S.hermes_client, "publish_event", side_effect=lambda **k: told.append(k["payload"]["title"])):
        for rows in answers:
            if rows and len(rows) > 1:
                S.know("google", "mine")
            S._tick()
    assert told == ["gym"]


@pytest.mark.unit
@pytest.mark.parametrize("today,week", [(18, 19), (17, 19), (16, 19), (19, 19), (23, 26)])
def test_the_weekly_message_is_about_the_coming_week(today, week):
    from services import coach as C
    with patch.object(C, "replan", side_effect=RuntimeError) as plan, pytest.raises(RuntimeError):
        C.run_week(date(2026, 10, today))
    assert plan.call_args.kwargs["week_start"] == date(2026, 10, week)


@pytest.mark.unit
def test_two_reports_close_together_replan_both_weeks():
    from services import coach as C
    done = []

    class Timer:
        def __init__(self, _s, fn):
            self.fn = fn

        def start(self):
            pass

    with patch.object(C, "now", return_value=_at(20, 9)), patch.object(C.threading, "Timer", Timer), \
            patch.object(C, "_planned", return_value=False), patch.object(C, "replan", side_effect=lambda d, reason: done.append(d)):
        C.schedule_replan("moved", date(2026, 10, 28))
        C.schedule_replan("skipped")
        C._pending["timer"].fn()
    assert done == [date(2026, 10, 20), date(2026, 10, 28)] and C._pending["days"] == {}


@pytest.mark.unit
def test_the_mail_of_a_routine_that_could_not_run_comes_back():
    from services import routines as R
    calls = []
    rec = [{"id": 5, "reference_id": "m1", "payload": {"subject": "Hi"}}]

    class Now:
        def __init__(self, target, args=(), daemon=None):
            self.run = lambda: target(*args)

        def start(self):
            self.run()

    def route(method, path, **kw):
        calls.append(method)
        return rec
    from core import archive_client
    with patch.object(archive_client, "_route_archive", side_effect=route), patch.object(R.threading, "Thread", Now), \
            patch.object(R, "run", side_effect=[RuntimeError("no model"), {"ok": True}]), \
            patch.object(R.agenda, "create") as again:
        R.on_mail("routine.x", ["m1"])
        assert calls == ["GET"] and again.call_args.kwargs["action"]["body"] == {"key": "routine.x", "reference_ids": ["m1"], "attempt": 2}
        R.on_mail("routine.x", ["m1"], 2)
    assert calls == ["GET", "GET", "PATCH"]


def _rule(rule, **more):
    return {"id": 1, "key": "x.y", "type": "job", "owner": "x", "title": "T", "description": "d", "tz": "Europe/Rome",
            "start_at": "2026-01-01T00:00:00+01:00", "end_at": None, "recurrence": rule, "status": "confirmed", "action": None,
            "params": {}, "skips": [], "user_modified": False, "created_by": "x", "attempts": 0, **more}


@pytest.mark.unit
@pytest.mark.parametrize("rule, changes, expected", [
    ("RRULE:FREQ=DAILY;BYHOUR=8;BYMINUTE=0", {"start_at": "2026-01-01T09:30"}, "RRULE:FREQ=DAILY;BYHOUR=9;BYMINUTE=30"),
    ("RRULE:FREQ=DAILY;BYHOUR=8;BYMINUTE=0", {"start_at": "2026-02-01T00:00"}, "RRULE:FREQ=DAILY;BYHOUR=8;BYMINUTE=0"),
    ("RRULE:FREQ=DAILY;BYHOUR=8;BYMINUTE=0", {"start_at": "2026-02-01T09:00", "recurrence": "FREQ=DAILY;BYHOUR=7"}, "RRULE:FREQ=DAILY;BYHOUR=7"),
    ("RRULE:FREQ=DAILY;BYHOUR=8,20", {"start_at": "2026-02-01T09:00"}, "RRULE:FREQ=DAILY;BYHOUR=8,20"),
    ("RRULE:FREQ=DAILY", {"start_at": "2026-02-01T09:00"}, "RRULE:FREQ=DAILY")])
def test_a_rule_that_names_its_hour_moves_with_its_start(rule, changes, expected):
    from services import agenda as A
    with patch.object(A, "get", return_value=_rule(rule)), patch.object(A, "_save", side_effect=lambda i: i):
        assert A.update("x.y", changes)["recurrence"] == expected


@pytest.mark.unit
def test_an_empty_end_and_an_empty_description_take_them_away():
    from services import agenda as A
    item = _rule(None, type="event", end_at="2026-01-01T01:00:00+01:00")
    with patch.object(A, "get", return_value=item), patch.object(A, "_save", side_effect=lambda i: i):
        saved = A.update("x.y", {"end_at": "", "description": ""})
    assert saved["end_at"] is None and saved["description"] == ""


@pytest.mark.unit
def test_the_standard_list_holds_rules_not_the_tasks_of_a_moment():
    from services import agenda as A
    rows = [_rule("RRULE:FREQ=DAILY"), _rule(None, key="forge.task.1", type="event"), _rule(None, key="x.notice", type="event")]
    with patch.object(A, "list_items", return_value=rows), patch.object(A, "_DECLARED", {"x": {"x.notice": {}}}):
        assert {r["key"] for r in A.standard()["activities"]} == {"x.y", "x.notice"}


def test_an_archive_that_is_down_is_never_an_empty_agenda():
    from fastapi.testclient import TestClient
    from core import archive_client
    import main
    from services import agenda
    with patch.object(archive_client, "_route_archive", return_value=None) as route:
        client = TestClient(main.app)
        for path in ("/api/agenda", "/api/agenda/items", "/api/agenda/routines", "/api/agenda/special", "/api/agenda/ics",
                     "/api/calendar/agenda", "/api/agenda/runs", "/api/presence/history", "/api/agenda/coach/week"):
            assert client.get(path).status_code == 503, path
        # a rule registered again must not be written over the one the owner changed and nobody could read
        with pytest.raises(archive_client.ArchiveDown):
            agenda.register_rules("x", [{"key": "x.job", "type": "job", "title": "X", "start_at": "2026-01-01T09:00:00+01:00",
                                         "recurrence": "FREQ=DAILY", "action": {"service": "x", "method": "POST", "path": "/x"}}])
        assert not [c for c in route.call_args_list if c.args[0] == "POST"]
