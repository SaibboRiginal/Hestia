"""Regressions of the three review rounds (dossier docs/work/2026-12-23-three-review-rounds): each test is one fault."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def center():
    from modules.clients import NotifyClient
    from modules.notifications import NotificationCenter
    clients = MagicMock()
    clients.clients.return_value = [NotifyClient("telegram", "/api/notify"), NotifyClient("webui", "/api/notify")]
    c = NotificationCenter(MagicMock(), clients=clients, hub_api_url="http://hub/api")
    c.archive.find_active_outbound_event.return_value = None
    c.archive.patch_outbound_event.return_value = (200, {"outbound_event_id": "x", "payload": {}})
    c.presence = MagicMock()
    c.presence.effect.return_value = "all"
    c.presence.get.return_value = None
    return c


def _row(state, minutes, spec=None, deliveries=None):
    at = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
    return {"outbound_event_id": "n1", "lifecycle_state": state, "created_at": at,
            "payload": {"notification": spec or {"message": "x"}, "deliveries": deliveries or {}}}


def test_a_notification_left_half_way_by_a_restart_is_delivered(center):
    with patch.object(center, "_route", return_value=(200, {"delivered": True})) as sent:
        center.archive.get_outbound_events.return_value = [_row("created", 10)]
        assert center.retry_failed()["recovered"] == 2
        assert center.archive.patch_outbound_event.call_args[0][1] == "delivered"
        sent.reset_mock()
        center.archive.get_outbound_events.return_value = [_row("created", 0.5)]      # still being published
        assert center.retry_failed()["retried"] == 0 and not sent.called


def test_a_notification_already_read_does_not_ring_later(center):
    failed = {"telegram": {"state": "failed", "attempts": 1}}
    with patch.object(center, "_route", return_value=(200, {"delivered": True})) as sent:
        center.archive.get_outbound_events.return_value = [_row("seen", 10, deliveries=failed)]
        assert center.retry_failed()["retried"] == 0 and not sent.called
        asks = {"message": "x", "actions": [{"id": "a", "label": "Ok"}]}
        center.archive.get_outbound_events.return_value = [_row("seen", 10, asks, failed)]
        assert center.retry_failed()["retried"] == 1


def test_a_free_answer_keeps_all_its_lines(center):
    q = {"kind": "single_choice", "allow_other": True, "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}],
         "service": "athena", "path": "/x", "method": "POST", "body": {}}
    center.archive.get_outbound_event.return_value = {"payload": {"notification": {"question": q}}}
    with patch.object(center, "_route", return_value=(200, {})) as sent:
        center.reply("n1", "one\ntwo", "telegram")
        assert [c for c in sent.call_args_list if c[0][0] == "athena"][-1][0][2]["answer"] == "one\ntwo"
        center.reply("n1", "a\nb", "telegram")
        assert [c for c in sent.call_args_list if c[0][0] == "athena"][-1][0][2]["answer"] == "a"


def test_the_reminder_of_what_waits_is_not_something_skipped(center):
    center.archive.get_outbound_events.return_value = []
    with patch.object(center, "_route", return_value=(200, {"delivered": True})) as sent:
        out = center.publish(message="m", event_type="assistant.pending_reminder", domain="assistant",
                             replaces="hermes.pending_reminder", counted=False)
        assert "repeat" not in out and sent.call_args[0][2]["repeat"] is None


def test_storage_away_is_not_nobody_interested():
    from modules.service import HermesService, StorageUnavailable
    s = HermesService()
    s.archive = MagicMock()
    s.archive.get_active_subscriptions.return_value = None
    with pytest.raises(StorageUnavailable):
        s.process_event("x.y", "system", "1", {})


def test_texts_of_the_lists_are_read_by_people():
    from modules import ui_view, webpush
    from modules.notifications import plain
    assert plain("<b>Ciao</b>, l&#x27;ora<br>di &quot;pranzo&quot;") == "Ciao, l'ora di \"pranzo\""
    assert ui_view._plain("l&#x27;ora") == "l'ora"
    body = webpush.payload_of({"title": "t", "message": "l&#x27;ora", "question": {"kind": "confirm"}})
    assert body["body"] == "l'ora" and body["pending"]


def test_a_filter_of_the_deliveries_reaches_the_older_pages():
    from modules import ui_view
    rows = [{"outbound_event_id": str(i), "created_at": f"2026-12-01T00:{i // 60:02d}:{i % 60:02d}+00:00",
             "lifecycle_state": "delivered", "payload": {"notification": {"quiet": i == 3}}} for i in range(200)]
    archive = MagicMock()
    archive._route_archive.return_value = rows
    out = ui_view.deliveries(archive, flag="quiet", limit=50)
    assert len(out["items"]) == 1 and out["next_before"] == rows[-1]["created_at"]


def test_a_restored_listing_joins_the_live_batch():
    from modules import entity_batch_dispatcher as d
    assert d._queue_key(7, "all", "") == d._queue_key("7", "all", "")


def test_a_storage_that_does_not_answer_is_not_an_empty_list():
    from modules.archive_client import ArchiveClient, StorageUnavailable
    archive = ArchiveClient()
    with patch.object(archive, "_route_archive", return_value=None):
        for read in (lambda: archive.get_outbound_events({}), lambda: archive.get_outbound_event("n1"),
                     lambda: archive.find_active_outbound_event("k")):
            with pytest.raises(StorageUnavailable):
                read()
    with patch.object(archive, "_route_archive", return_value=[]):
        assert archive.get_outbound_event("n1") is None


def test_a_notification_goes_out_even_without_the_storage(center):
    from modules.archive_client import StorageUnavailable
    center.archive.find_active_outbound_event.side_effect = StorageUnavailable("x")
    center.archive.get_outbound_events.side_effect = StorageUnavailable("x")
    with patch.object(center, "_route", return_value=(200, {"delivered": True})):
        assert center.publish(message="hi", event_type="x.y", domain="x", dedupe_key="k")["deliveries"] == 2
        assert center.publish(message="hi", event_type="x.y", domain="x", replaces="k")["deliveries"] == 2
