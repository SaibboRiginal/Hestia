"""Agenda rows (core review 2026-11-27).

- Finished one-offs (history) are left out by the Archive query itself: ordered by start, they used to push new tasks
  past the row limit, so those tasks never fired.
- The hourly re-assert of an unchanged module rule writes nothing, and never puts back an old ``last_fired``.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest


def _row(key, *, status="confirmed", last_fired=None):
    return {"id": key, "external_id": key, "title": key, "start_at": "2026-01-01T00:00:00+00:00",
            "recurrence": "RRULE:FREQ=HOURLY", "status": status, "kind": "job",
            "meta": {"type": "job", "owner": "scout", "created_by": "scout", "params": {},
                     "action": {"service": "scout", "path": "/api/scout/cycle"}, "last_fired": last_fired}}


@pytest.fixture
def store():
    from services import agenda as A
    rows = {"scout.cycle": _row("scout.cycle", last_fired="2026-11-27T10:00:00+00:00"),
            "old.task": _row("old.task", status="completed")}
    calls: list = []

    def route(method, path, body=None, query=None, timeout=10):
        calls.append((method, path, dict(query or {}), body))
        if method == "GET":
            out = list(rows.values())
            skip = set(filter(None, str((query or {}).get("exclude_statuses") or "").split(",")))
            keys = set(filter(None, str((query or {}).get("external_ids") or "").split(",")))
            return [r for r in out if r["status"] not in skip and (not keys or r["external_id"] in keys)]
        rows[body["external_id"]] = {**body, "id": body["external_id"]}
        return rows[body["external_id"]]

    with patch.object(A.archive_client, "_route_archive", side_effect=route):
        yield A, rows, calls


@pytest.mark.unit
def test_live_items_exclude_finished_in_the_query(store):
    A, _rows, calls = store
    assert [i["key"] for i in A.list_items()] == ["scout.cycle"]
    query = calls[-1][2]
    assert query["exclude_statuses"] == "cancelled,completed" and query["limit"] >= 5000


@pytest.mark.unit
def test_get_finds_a_finished_item_by_key(store):
    A, _rows, _calls = store
    assert A.get("old.task")["status"] == "completed"


@pytest.mark.unit
def test_unchanged_rule_is_not_rewritten(store):
    A, rows, calls = store
    rule = {"key": "scout.cycle", "type": "job", "title": "scout.cycle", "start_at": "2026-01-01T00:00:00+00:00",
            "recurrence": "FREQ=HOURLY", "action": {"service": "scout", "path": "/api/scout/cycle"}, "params": {}}
    A.register_rules("scout", [rule])
    assert not [c for c in calls if c[0] == "POST"]
    assert rows["scout.cycle"]["meta"]["last_fired"] == "2026-11-27T10:00:00+00:00"


@pytest.mark.unit
def test_a_finished_one_off_moved_ahead_is_to_be_done_again(store):
    from datetime import datetime, timedelta, timezone
    A, rows, _calls = store
    rows["once"] = {**_row("once", status="completed", last_fired="2026-01-01T00:00:00+00:00"), "recurrence": None}
    later = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    item = A.update("once", {"start_at": later})
    assert item["status"] == "confirmed" and not item["last_fired"]
    rows["once"]["status"] = "completed"
    past = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    assert A.update("once", {"start_at": past})["status"] == "completed"      # corrected in the past: stays done


def _iso(**delta):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) + timedelta(**delta)).isoformat()


@pytest.mark.unit
def test_a_resumed_job_waits_for_its_next_time(store):
    """Paused a month and switched on again at 22:00, the 8 o'clock job used to run on the spot."""
    A, rows, _calls = store
    rows["scout.cycle"]["status"] = "paused"
    assert A.update("scout.cycle", {"status": "confirmed"})["resumed_at"]
    with patch.object(A, "_fire", return_value=(True, "ok")) as fire:
        A.tick()
    fire.assert_not_called()


@pytest.mark.unit
def test_a_one_off_run_now_is_not_run_again_at_its_time(store):
    A, rows, _calls = store
    rows["once"] = {**_row("once"), "recurrence": None, "start_at": _iso(days=1)}
    with patch.object(A, "_fire", return_value=(True, "ok")):
        A.run_now("once")
    assert rows["once"]["status"] == "completed"


@pytest.mark.unit
def test_taking_back_the_skip_of_a_one_off_brings_it_back(store):
    A, rows, _calls = store
    rows["once"] = {**_row("once"), "recurrence": None, "start_at": _iso(days=1)}
    A.skip("once")
    assert rows["once"]["status"] == "cancelled"
    assert A.unskip("once", rows["once"]["meta"]["skips"][0])["status"] == "confirmed"


@pytest.mark.unit
def test_a_module_brings_back_a_rule_it_had_withdrawn_but_never_one_the_user_deleted(store):
    A, rows, _calls = store
    rule = {"key": "scout.cycle", "type": "job", "title": "scout.cycle", "start_at": "2026-01-01T00:00:00+00:00",
            "recurrence": "FREQ=HOURLY", "action": {"service": "scout", "path": "/api/scout/cycle"}, "params": {}}
    A.retire_rules("scout", ["scout.cycle"])
    assert rows["scout.cycle"]["status"] == "cancelled"
    A.register_rules("scout", [rule])
    assert rows["scout.cycle"]["status"] == "confirmed"
    A.cancel("scout.cycle")
    A.register_rules("scout", [rule])
    assert rows["scout.cycle"]["status"] == "cancelled"


@pytest.mark.unit
def test_an_occurrence_moved_far_away_stays_on_the_calendar(store):
    from datetime import datetime, timezone
    A, _rows, _calls = store
    item = {"id": 1, "key": "k", "type": "event", "owner": "user", "title": "t", "tz": "UTC", "status": "confirmed",
            "start_at": "2026-01-01T10:00:00+00:00", "end_at": None, "recurrence": "FREQ=MONTHLY",
            "overrides": {"2026-02-01T10:00:00+00:00": {"start": "2026-02-20T10:00:00+00:00", "end": None}}}
    got = A.occurrences(item, datetime(2026, 2, 20, tzinfo=timezone.utc), datetime(2026, 2, 21, tzinfo=timezone.utc))
    assert [o["start"] for o in got] == ["2026-02-20T10:00:00+00:00"]


@pytest.mark.unit
@pytest.mark.parametrize("change", [{"recurrence": "FREQ=SOMETIMES"}, {"status": "whatever"}, {"end_at": "2020-01-01T00:00:00"}])
def test_what_could_never_happen_is_refused(store, change):
    A, rows, calls = store
    with pytest.raises(A.AgendaError):
        A.update("scout.cycle", change)
    assert not [c for c in calls if c[0] == "POST"]


@pytest.mark.unit
def test_an_end_in_utc_is_read(store):
    A, _rows, _calls = store
    rule = A._norm_rrule("FREQ=DAILY;UNTIL=20270115T120000Z")
    assert "Z" not in rule and "UNTIL=20270115T1" in rule
    A._check_rrule(rule)


@pytest.mark.api
def test_the_agenda_to_read_has_one_row_per_entry_and_the_owners_first(monkeypatch):
    """Two weeks were 3900 repetitions: the owner's «Gym» was cut out and the workout reminder moved instead (2026-12-24)."""
    import main
    occ = [{"item_id": 1, "key": "hecate.mail", "title": "Check new emails", "type": "job", "owner": "hecate", "created_by": "hecate",
            "start": f"2026-12-24T{h:02d}:{m:02d}:00+01:00"} for h in range(24) for m in range(0, 60, 15)]
    occ += [{"item_id": 49, "key": "user.gym", "title": "Gym", "type": "event", "owner": "user", "created_by": "user",
             "start": f"2026-12-{d}T18:00:00+01:00", "skipped": d == 28} for d in (24, 26, 28)]
    monkeypatch.setattr(main.agenda_assistant, "agenda", lambda *a, **k: occ)
    out = main.agenda_brief(days=14, owner=None)
    assert out["count"] == 2 and [r["item_id"] for r in out["occurrences"]] == [49, 1]
    gym, mail = out["occurrences"]
    assert gym["times"] == 3 and gym["then"] == ["2026-12-26T18:00:00+01:00"] and gym["skipped"] == ["2026-12-28T18:00:00+01:00"]
    assert mail["times"] == 96 and "then" not in mail
