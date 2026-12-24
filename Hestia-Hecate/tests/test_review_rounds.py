"""Regressions of the three review rounds before 1.1.0 (docs/work/2026-12-23-three-review-rounds)."""
from __future__ import annotations

import base64
import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

import pytest

import connections
import devices_api
from core.state_manager import StateManager
from providers import google as g
from providers import mail as m
from providers import outlook as o
from providers.garmin import GarminError
from schemas.calendar_events import CalendarEvent

pytestmark = pytest.mark.unit


class Http(Exception):
    def __init__(self, status):
        super().__init__(f"event a404b: HTTP {status}")
        self.resp = NS(status=status)


def _event(**kw):
    return CalendarEvent.model_validate({"title": "x", "start_datetime": "2026-12-24T09:00:00", "end_datetime": "2026-12-24T10:00:00",
                                         "timezone": "Europe/Rome", **kw})


@pytest.mark.parametrize("query, expected", [
    ("from:(amazon)", "from:(amazon)"),
    ("(a) subject:(b)", "(a) subject:(b)"),
    ("(newer_than:2d)", "newer_than:2d"),
    ("have you seen it", "have you seen it"),
    ("UNSEEN", "is:unread"),
])
def test_a_gmail_search_keeps_its_brackets_and_words(query, expected):
    assert g.imap_to_gmail_query(query) == expected


def test_accents_of_an_old_mail_are_kept():
    data = base64.urlsafe_b64encode("perché è così".encode("cp1252")).decode()
    part = {"mimeType": "text/plain", "body": {"data": data},
            "headers": [{"name": "Content-Type", "value": 'text/plain; charset="windows-1252"'}]}
    assert g._gmail_body(part) == "perché è così"


@pytest.mark.parametrize("status, gone", [(404, True), (410, True), (500, False)])
def test_deleting_an_event_tells_gone_from_failed(status, gone):
    p = g.GoogleCalendarProvider.__new__(g.GoogleCalendarProvider)
    p._service = MagicMock()
    p._service.events().delete().execute.side_effect = Http(status)
    if gone:
        assert p.delete_event("a404b") is False
    else:
        with pytest.raises(RuntimeError):
            p.delete_event("a404b")


def test_a_time_without_offset_is_on_the_event_clock():
    assert datetime.fromisoformat(g._to_rfc3339(datetime(2026, 12, 24, 9), "Europe/Rome").replace("Z", "+00:00")) \
        == datetime(2026, 12, 24, 8, tzinfo=timezone.utc)
    assert o._build_outlook_event_body(_event())["start"] == {"dateTime": "2026-12-24T09:00:00", "timeZone": "Europe/Rome"}
    assert o._wall("2026-12-24T08:00:00+00:00", "Europe/Rome") == "2026-12-24T09:00:00"


def test_outlook_renews_the_access_once_and_reads_repeated_events():
    p = o.OutlookCalendarProvider.__new__(o.OutlookCalendarProvider)
    p._token, p._user_id = "old", "me"
    p.refresh = MagicMock(side_effect=lambda: setattr(p, "_token", "new") or True)
    answers = [NS(status_code=401), MagicMock(status_code=200, json=lambda: {"value": []})]
    now = datetime(2026, 12, 24, tzinfo=timezone.utc)
    with patch.object(o._requests, "request", side_effect=answers) as call:
        assert p.list_events(now, now + timedelta(days=1)) == []
    assert call.call_args.args[1].endswith("calendarView")
    assert call.call_args.kwargs["headers"]["Authorization"] == "Bearer new" and p.refresh.call_count == 1


def test_no_network_is_not_an_account_to_link_again():
    away = "OAuth token refresh error: Failed to resolve oauth2.googleapis.com"
    assert g.is_transient(away) and not g.is_transient("OAuth token refresh error: ('invalid_grant', ...)")
    dead, alive = MagicMock(_init_error=away), MagicMock()
    dead.is_available.return_value, alive.is_available.return_value = False, True
    with patch.object(m, "GoogleMailProvider", side_effect=[dead, alive]), patch.object(m, "RETRY_SECONDS", -1):
        gateway = m.MailGateway()
        with_first = gateway.gmail()
        assert with_first is dead and gateway.gmail() is alive


def test_an_access_taken_back_by_google_is_remembered_until_linked_again():
    g._TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    g._TOKEN_FILE.write_text("{}")
    g._drop_token_file("invalid_grant")
    assert g.was_revoked()
    g._drop_token_file("unlinked")
    assert not g.was_revoked()


def test_mail_history_longer_than_one_run_goes_on_from_the_last_page_read():
    p = g.GoogleMailProvider.__new__(g.GoogleMailProvider)
    p._service, p._require = MagicMock(), lambda: None
    p._service.users().history().list().execute.return_value = {
        "historyId": "900", "nextPageToken": "x", "history": [{"id": "42", "messagesAdded": [{"message": {"id": "a"}}]}]}
    assert p.added_since("1", max_pages=2) == (["a"], "42")


def test_a_broken_state_file_does_not_stop_the_start(tmp_path):
    f = tmp_path / "state.json"
    f.write_text('{"a": "2026')
    s = StateManager(str(f))
    s.mark_as_run("mail")
    assert "mail" in json.loads(f.read_text())


def test_moments_are_shown_on_the_owners_clock(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Rome")
    assert connections._clock("2026-12-24T08:30:00+00:00") == "2026-12-24 09:30"
    assert connections._clock("") == ""


def test_a_phone_may_send_words_for_yes_and_no():
    assert [devices_api._yes_no(v) for v in (True, "true", "1", "OFF", None, "boh")] == [True, True, True, False, None, None]


def test_a_calendar_that_did_not_answer_is_not_an_empty_one():
    from fetchers.gcal_fetcher import GCalFetcher
    answer = MagicMock(content=b"x", json=lambda: {"status_code": 200, "payload": {"events": [], "provider_errors": {"google": "away"}}})
    with patch("fetchers.gcal_fetcher.requests.post", return_value=answer), pytest.raises(RuntimeError):
        GCalFetcher().fetch_new_data(datetime.now(timezone.utc))


def test_a_garmin_that_answers_nothing_is_not_an_empty_day(tmp_path):
    from providers.garmin import GarminService
    service = GarminService(tmp_path)
    client = MagicMock(**{f"{n}.side_effect": OSError("away") for n in (
        "get_sleep_data", "get_stats", "get_hrv_data", "get_training_readiness", "get_activities_by_date")})
    with patch.object(service, "client", return_value=client), pytest.raises(GarminError):
        service.day(date(2026, 12, 23))


def test_places_of_another_alphabet_are_told_apart():
    from providers.weather import _norm
    assert _norm("Zürich, CH!") == "zurich, ch" and _norm("Київ") != _norm("Львів") != ""
