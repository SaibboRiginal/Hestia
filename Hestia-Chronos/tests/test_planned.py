"""«Notices and planned things» (docs/work/2026-12-22-pages-redesign §3.5): sentences from the agenda, changing a word,
the switch, words turned into a proposal. Archive, Themis and the model mocked in memory."""
from __future__ import annotations

import json
from unittest.mock import patch

import pytest

BUDGET = {"text": "When a budget reaches {plutus.alerts.threshold}%, I tell you at {time}.", "on": "plutus.alerts.enabled"}


def _row(key, *, owner="plutus", tells=None, recurrence="RRULE:FREQ=DAILY", start="2026-01-01T21:00:00+01:00", params=None, **more):
    return {"id": key, "external_id": key, "source": "hestia", "kind": "job", "title": key, "start_at": start, "end_at": None,
            "status": "confirmed", "recurrence": recurrence,
            "meta": {"type": "job", "owner": owner, "created_by": owner, "tz": "Europe/Rome", "action": {"path": "/x"},
                     "params": {**(params or {}), **({"tells": tells} if tells else {})}}, **more}


@pytest.fixture
def desk():
    from services import planned as P
    rows: dict[str, dict] = {}
    values = {"plutus.alerts.threshold": {"key": "plutus.alerts.threshold", "value": 80, "min": 1, "max": 100},
              "plutus.alerts.enabled": {"key": "plutus.alerts.enabled", "value": True}}

    def route(method, path, body=None, query=None, timeout=10):
        if method == "GET":
            wanted = (query or {}).get("external_ids")
            return [r for r in rows.values() if not wanted or r["external_id"] in wanted.split(",")]
        rows[body["external_id"]] = {**rows.get(body["external_id"], {"id": body["external_id"]}), **body}
        return rows[body["external_id"]]

    def put(key, value, **_):
        values[key] = {**values.get(key, {}), "value": value}
        return True

    with patch.object(P.A.archive_client, "_route_archive", side_effect=route), patch.object(P.CS.settings, "catalog", side_effect=lambda: dict(values)), \
            patch.object(P.CS.settings, "put", side_effect=put), patch.object(P.routines, "refresh_mail_subscriptions"), \
            patch.object(P, "tr", side_effect=lambda t, *a: str(t).split("::")[-1].format(*a) if a else str(t).split("::")[-1]):
        yield P, rows, values


def _add(rows, *items):
    for r in items:
        rows[r["external_id"]] = r


@pytest.mark.unit
def test_only_what_speaks_to_the_owner_is_a_line(desk):
    P, rows, _ = desk
    _add(rows, _row("plutus.daily", tells=BUDGET), _row("archive.backup", owner="archive"),
         _row("psyche.checkin", owner="psyche", tells={"text": "{days} at {time} I ask you how today went."}))
    lines = P.listing()["items"]
    assert [(x["key"], x["group"], x["text"]) for x in lines] == [
        ("psyche.checkin", "clock", "Every day at 21:00 I ask you how today went."),
        ("plutus.daily", "fact", "When a budget reaches 80%, I tell you at 21:00.")]
    assert lines[0]["next"] and lines[1]["next"] is None


@pytest.mark.unit
def test_the_switch_is_the_setting_when_there_is_one_else_the_rule(desk):
    P, rows, values = desk
    _add(rows, _row("plutus.daily", tells=BUDGET), _row("kairos.daily", owner="kairos", tells={"text": "When a deadline is near, I remind you at {time}."}))
    assert P.change("plutus.daily", {"on": False})["on"] is False
    assert values["plutus.alerts.enabled"]["value"] is False and rows["plutus.daily"]["status"] == "confirmed"
    assert P.change("kairos.daily", {"on": False})["on"] is False and rows["kairos.daily"]["status"] == "paused"
    assert P.change("kairos.daily", {"on": True})["on"] is True


@pytest.mark.unit
@pytest.mark.parametrize("value, rule, text", [
    ({"every": "week", "days": ["MO", "TU", "WE", "TH", "FR"]}, "RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", "On weekdays"),
    ({"every": "week", "days": ["SU"]}, "RRULE:FREQ=WEEKLY;BYDAY=SU", "Every Sunday"),
    ({"every": "month", "month_days": [1]}, "RRULE:FREQ=MONTHLY;BYMONTHDAY=1", "On the first of the month")])
def test_days(desk, value, rule, text):
    P, rows, _ = desk
    _add(rows, _row("a", tells={"text": "{days} at {time} I do it."}))
    assert P.change("a", {"days": value})["text"].startswith(text) and rows["a"]["recurrence"] == rule


@pytest.mark.unit
def test_time_moves_the_rule_and_an_hour_outside_the_range_is_that_hour(desk):
    P, rows, _ = desk
    _add(rows, _row("a", tells={"text": "{days} at {time} I do it."}, recurrence="RRULE:FREQ=DAILY;BYHOUR=8;BYMINUTE=0",
                    params={"flex": {"earliest": "20:00", "latest": "23:30"}}))
    assert P.change("a", {"time": "19:05"})["text"] == "Every day at 19:05 I do it."
    assert rows["a"]["recurrence"] == "RRULE:FREQ=DAILY;BYHOUR=19;BYMINUTE=5" and "flex" not in rows["a"]["meta"]["params"]
    with pytest.raises(P.A.AgendaError):
        P.change("a", {"time": "25:00"})
    with pytest.raises(P.A.AgendaError):
        P.change("a", {"plutus.alerts.threshold": 5})       # not a word of this line


@pytest.mark.unit
def test_a_window_keeps_its_two_hours(desk):
    P, rows, _ = desk
    _add(rows, {**_row("t", tells={"text": "{days} between {time} and {until} I may write."}, start="2026-01-01T09:00:00+01:00"),
                "end_at": "2026-01-01T21:00:00+01:00"})
    assert P.change("t", {"until": "23:00"})["text"] == "Every day between 9:00 and 23:00 I may write."
    assert P.change("t", {"time": "10:30"})["text"] == "Every day between 10:30 and 23:00 I may write."


@pytest.mark.unit
def test_words_can_close_the_window_earlier(desk):
    P, rows, _ = desk
    _add(rows, {**_row("t", tells={"text": "{days} between {time} and {until} I may write."}, start="2026-01-01T09:00:00+01:00"),
                "end_at": "2026-01-01T21:00:00+01:00"})
    with patch.object(P.agenda_parse, "_generate", return_value='{"key":"t","until":"19:00"}'):
        got = P.understand("write to me less in the evening")
    assert got["changes"] == {"until": "19:00"} and "".join(p["text"] for p in got["pieces"]) == "Every day between 9:00 and 19:00 I may write."


@pytest.mark.unit
def test_a_number_in_the_sentence_is_a_setting(desk):
    P, rows, values = desk
    _add(rows, _row("plutus.daily", tells=BUDGET))
    assert "70%" in P.change("plutus.daily", {"plutus.alerts.threshold": 70})["text"] and values["plutus.alerts.threshold"]["value"] == 70


@pytest.mark.unit
def test_words_become_a_proposal_and_nothing_is_saved_until_yes(desk):
    P, rows, _ = desk
    said = {"title": "Spent", "instruction": "Tell me how much I spent last month", "says": "I tell you how much you spent.", "when": "clock",
            "every": "month", "month_days": [1], "time": "9:00", "deliver": "hermes"}
    with patch.object(P.agenda_parse, "_generate", return_value=json.dumps(said)):
        got = P.understand("on the first tell me how much I spent")
    assert got["kind"] == "new" and not rows
    assert "".join(p["text"] for p in got["pieces"]) == "On the first of the month at 9:00 I tell you how much you spent, with a notice."
    later = P.redraw(got["draft"], "time", "07:30")
    line = P.add(later["draft"])
    assert line["mine"] and line["text"].startswith("On the first of the month at 7:30 I tell you") and len(rows) == 1


@pytest.mark.unit
def test_words_that_change_a_line_there(desk):
    P, rows, _ = desk
    _add(rows, _row("plutus.daily", tells=BUDGET))
    with patch.object(P.agenda_parse, "_generate", return_value='{"key": "plutus.daily", "time": "20:00", "every": "week", "days": ["MO"], "on": null}'):
        got = P.understand("tell me about budgets at eight")
    assert got["kind"] == "change" and got["changes"] == {"time": "20:00"}          # the sentence has no days
    assert rows["plutus.daily"]["start_at"].startswith("2026-01-01T21")


@pytest.mark.unit
def test_an_idea_needs_its_fields(desk):
    P, rows, _ = desk
    got = P.idea("radar")
    assert got["fields"][0]["required"] and "…" in "".join(p["text"] for p in got["pieces"])
    with pytest.raises(P.A.AgendaError):
        P.add(got["draft"])
    line = P.add(P.idea("radar", {"topic": "solar"}, {"start_at": "2026-01-01T06:45:00+01:00", "recurrence": "FREQ=DAILY"})["draft"])
    assert "solar" in line["text"] and "6:45" in line["text"]


@pytest.mark.unit
def test_the_sentence_follows_the_code_on_a_rule_the_owner_changed(desk):
    P, rows, _ = desk
    _add(rows, _row("kairos.daily", owner="kairos"))
    rows["kairos.daily"]["meta"]["user_modified"] = True
    P.A.register_rules("kairos", [{"key": "kairos.daily", "start_at": "2026-01-01T08:30:00", "params": {"tells": {"text": "At {time}."}}}])
    row = rows["kairos.daily"]
    assert row["meta"]["params"]["tells"] and row["start_at"].startswith("2026-01-01T21")
