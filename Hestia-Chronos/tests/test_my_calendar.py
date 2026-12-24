"""The owner's calendar (docs/work/2026-12-22-pages-redesign §3.3): layers, free time, writing where a thing lives,
events deleted at the provider, reminders told at their time. Archive and Hecate mocked in memory."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest

TZ = ZoneInfo("Europe/Rome")
DAY = date(2027, 3, 10)


def _at(h, m=0, d=DAY):
    return datetime(d.year, d.month, d.day, h, m, tzinfo=TZ).isoformat()


def _item(key, *, type_="event", owner="kairos", created_by=None, start=None, params=None, recurrence=None, title="x"):
    return {"id": key, "external_id": key, "source": "hestia", "kind": type_, "title": title, "start_at": start or _at(9),
            "end_at": None, "status": "confirmed", "recurrence": recurrence,
            "meta": {"type": type_, "owner": owner, "created_by": created_by or owner, "params": params or {}, "tz": "Europe/Rome"}}


@pytest.fixture
def store():
    from services import agenda as A
    from services import my_calendar as C
    rows: dict[tuple, dict] = {}

    def add(row):
        rows[(row["source"], row["external_id"])] = {"id": len(rows) + 1, "status": "confirmed", **row}

    def route(method, path, body=None, query=None, timeout=10):
        q = query or {}
        if method == "GET":
            out = [r for r in rows.values() if (not q.get("source") or r["source"] == q["source"])
                   and r["source"] != q.get("exclude_source")]
            return [r for r in out if r["external_id"] in q["external_ids"].split(",")] if q.get("external_ids") else out
        if method == "DELETE":
            return rows.pop(tuple(path.split("by-external/")[1].split("/")), None)
        add({**rows.get((body["source"], body["external_id"]), {}), **body})
        return rows[(body["source"], body["external_id"])]

    sent: list[tuple] = []
    active: list[str] = []

    def hecate(method, path, **kw):
        sent.append((method, path, kw))
        if path.endswith("providers"):
            return 200, {"runtime": {"active": active}}
        return 200, {"results": [{"provider": "google", "success": True, "event_id": "g1"}]} if method == "POST" else {"success": True}

    with patch.object(A.archive_client, "_route_archive", side_effect=route), patch.object(C, "_hecate", side_effect=hecate), \
            patch.object(C, "_changed"), patch.object(C, "_holidays", return_value=[]):
        yield C, rows, add, sent, active


@pytest.mark.unit
def test_every_layer_in_one_list(store):
    C, _, add, _, _ = store
    add({"external_id": "g", "source": "google", "kind": "event", "title": "Dentist", "start_at": _at(9), "end_at": _at(10)})
    add({"external_id": "r", "source": "local", "kind": "reminder", "title": "Call", "start_at": _at(15), "end_at": None})
    add(_item("kairos.1", title="Deadline: Gas", params={"calendar": {"layer": "deadlines", "label": "Gas", "page": "deadline/1"}}))
    add(_item("special.a", owner="chronos", title="Anna", params={"special": {"kind": "birthday"}}))
    add(_item("coach.w.x", owner="hercules", title="Legs", start=_at(18), params={
        "coach": True, "week": "w", "kind": "block", "coach_status": "planned", "link": "today"}))
    add(_item("forge.repair", owner="hephaestus", title="Repair to approve"))
    rows = C.span(DAY, DAY)
    assert {(r["title"], r["layer"]) for r in rows} == {
        ("Dentist", "commitments"), ("Call", "reminders"), ("Gas", "deadlines"), ("Anna", "people"), ("Legs", "plan")}
    assert next(r for r in rows if r["title"] == "Gas")["page"] == "deadline/1"
    assert "Repair to approve" in [r["title"] for r in C.span(DAY, DAY, own=True)]


@pytest.mark.unit
def test_an_appointment_of_a_module_keeps_its_hour(store):
    C, _, add, _, _ = store
    add(_item("scout.visit.1", owner="scout", title="Visit: Flat", start=_at(18), params={
        "calendar": {"layer": "commitments", "timed": True, "detail": "Via Lecco 9", "page": "houses/1"}}))
    row = C.span(DAY, DAY)[0]
    assert not row["all_day"] and row["start"] and row["layer"] == "commitments" and row["page"] == "houses/1"


@pytest.mark.unit
def test_own_layer_leaves_out_jobs_that_run_all_day_long(store):
    C, _, add, _, _ = store
    add(_item("a", type_="job", owner="argus", title="Every minute", recurrence="RRULE:FREQ=MINUTELY;INTERVAL=5"))
    add(_item("b", type_="job", owner="athena", title="Evening recap", start=_at(21), recurrence="RRULE:FREQ=DAILY"))
    assert [r["title"] for r in C.span(DAY, DAY, own=True)] == ["Evening recap"]


@pytest.mark.unit
def test_a_holiday_of_several_days_is_on_each_of_them(store):
    C, _, add, _, _ = store
    add({"external_id": "h", "source": "google", "kind": "event", "title": "Ski", "all_day": True,
         "start_at": "2027-03-08T00:00:00+00:00", "end_at": "2027-03-11T00:00:00+00:00"})
    row = C.span(DAY, DAY)[0]
    assert (row["first"], row["last"], row["all_day"]) == ("2027-03-08", "2027-03-10", True)
    assert C.span(date(2027, 3, 11), date(2027, 3, 11)) == []


@pytest.mark.unit
def test_free_time_says_the_longest_gap(store):
    C, _, add, _, _ = store
    assert C.free([], DAY) == "Giornata libera."
    add({"external_id": "a", "source": "google", "kind": "event", "title": "A", "start_at": _at(9), "end_at": _at(11)})
    add({"external_id": "b", "source": "google", "kind": "event", "title": "B", "start_at": _at(18), "end_at": _at(21, 30)})
    assert C.free(C.span(DAY, DAY), DAY) == "Hai libero dalle 11 alle 18."


@pytest.mark.unit
def test_without_a_linked_calendar_a_commitment_is_kept_here(store):
    C, rows, _, sent, _ = store
    out = C.create({"title": "Dinner", "start": "2027-03-10T20:00", "location": "Da Mario"})
    row = rows[("local", out["id"].split(":")[1])]
    assert out["source"] == "local" and row["end_at"] == _at(21) and row["location"] == "Da Mario"
    assert [s[1] for s in sent] == ["api/gateway/providers"]


@pytest.mark.unit
def test_with_a_linked_calendar_it_goes_there_and_here_at_once(store):
    C, rows, _, sent, active = store
    active.append("google")
    out = C.create({"title": "Ski", "start": "2027-03-10", "end": "2027-03-12", "all_day": True})
    event = sent[-1][2]["body"]["event"]
    assert out["id"] == "google:g1" and ("google", "g1") in rows
    assert (event["start_datetime"], event["end_datetime"], event["all_day"]) == ("2027-03-10", "2027-03-13", True)   # the day after, for calendars
    C.create({"title": "Call", "start": "2027-03-10T15:30", "kind": "reminder"})
    assert sum(1 for s in sent if s[0] == "POST") == 1            # a reminder never leaves


@pytest.mark.unit
def test_moving_keeps_the_length_and_the_words(store):
    C, rows, add, sent, _ = store
    add({"external_id": "g1", "source": "google", "kind": "event", "title": "Dentist", "location": "Via Roma", "start_at": _at(9), "end_at": _at(10, 30)})
    C.change("google:g1", {"start": "2027-03-11T14:00"})
    row = rows[("google", "g1")]
    assert (row["start_at"], row["end_at"], row["title"], row["location"]) == (
        _at(14, d=date(2027, 3, 11)), _at(15, 30, d=date(2027, 3, 11)), "Dentist", "Via Roma")
    assert set(sent[-1][2]["body"]["updates"]) == {"start_datetime", "end_datetime", "all_day", "timezone"}
    C.remove("google:g1")
    assert sent[-1][0] == "DELETE" and ("google", "g1") not in rows


@pytest.mark.unit
def test_wrong_dates_and_things_of_others_are_refused(store):
    C, *_ = store
    with pytest.raises(C.CalendarError):
        C.create({"title": "X", "start": "2027-03-10T20:00", "end": "2027-03-10T19:00"})
    with pytest.raises(C.CalendarError):
        C.create({"title": " ", "start": "2027-03-10T20:00"})
    with pytest.raises(C.CalendarError):
        C.change("holiday:2027-12-25", {"start": "2027-12-26"})


@pytest.mark.unit
def test_public_holidays_of_the_clocks_country():
    from services import my_calendar as C
    with patch.object(C, "country", return_value="IT"):
        assert [r["first"] for r in C._holidays(date(2026, 12, 24), date(2026, 12, 27))] == ["2026-12-25", "2026-12-26"]
    with patch.object(C, "country", return_value=""):
        assert C._holidays(date(2026, 12, 24), date(2026, 12, 27)) == []


@pytest.mark.unit
def test_an_event_deleted_at_the_provider_leaves_the_calendar(store):
    from services import sync_worker as S
    _, rows, add, _, _ = store
    for ext, day in (("kept", 10), ("gone", 11)):
        add({"external_id": ext, "source": "google", "kind": "event", "title": ext, "start_at": _at(9, d=date(2027, 3, day))})
    lo, hi = datetime(2027, 3, 1, tzinfo=timezone.utc), datetime(2027, 4, 1, tzinfo=timezone.utc)
    assert S._drop_removed("google", [{"event_id": "kept", "start_datetime": _at(9)}], lo, hi) == 1
    assert list(rows) == [("google", "kept")]


@pytest.mark.unit
def test_a_reminder_is_told_at_its_time_only():
    from services import notification_worker as N
    assert N._reminder_due(30) is None and N._reminder_due(0.5) == "now" and N._reminder_due(-3) == "now" and N._reminder_due(-90) is None
    assert N._morning_of(datetime(2027, 3, 10, tzinfo=timezone.utc)) == datetime(2027, 3, 10, 9, tzinfo=TZ)


@pytest.mark.api
def test_calendar_endpoints(store):
    from fastapi.testclient import TestClient
    import main
    client = TestClient(main.app)
    made = client.post("/api/agenda/calendar/reminder", json={"title": "Call", "start": "2027-03-10T15:30"}).json()
    body = client.get("/api/agenda/calendar", params={"start": "2027-03-10", "end": "2027-03-10"}).json()
    assert [i["id"] for i in body["items"]] == [made["id"]] and body["layers"][0]["id"] == "commitments" and body["headline"]["text"]
    assert client.patch("/api/agenda/calendar", json={"id": made["id"], "start": "2027-03-10T16:00"}).status_code == 200
    assert client.delete("/api/agenda/calendar", params={"id": made["id"]}).status_code == 200
    assert client.get("/api/agenda/calendar", params={"start": "2027-03-10", "end": "2027-03-10"}).json()["items"] == []
    assert client.get("/api/agenda/calendar", params={"start": "2027-01-01", "end": "2027-12-31"}).status_code == 422


@pytest.mark.unit
def test_the_list_of_the_assistant_has_what_lives_only_here(store, monkeypatch):
    """No calendar linked: the dentist was saved, and the list with the ids to change it was empty (2026-12-24)."""
    import main
    from schemas.events import ListEventsRequest
    C, rows, add, sent, active = store
    add({"source": "local", "external_id": "d1", "kind": "event", "title": "Dentist", "start_at": _at(9), "end_at": _at(10)})
    asked = []
    monkeypatch.setattr(main, "_route_hecate", lambda **kw: (asked.append(kw["query"]["provider"]), (200, {"events": [
        {"provider": "google", "event_id": "g1", "title": "Early call", "start_datetime": _at(8)}]}))[1])
    body = {"start_datetime": _at(0), "end_datetime": _at(23)}
    out = main.list_events(ListEventsRequest(**body)).events
    assert [(e.provider, e.event_id) for e in out] == [("google", "g1"), ("local", "d1")] and asked == [None]
    assert [e.event_id for e in main.list_events(ListEventsRequest(**body, target_providers=["local"])).events] == ["d1"]
    assert [e.event_id for e in main.list_events(ListEventsRequest(**body, target_providers=["google"])).events] == ["g1"]
    assert asked == [None, "google"]
