"""Tests — Argus health polling and alert service (Phase 10)

Tests for Argus health_poller, schemas, and API health endpoint.
All HTTP calls are mocked.
"""
from __future__ import annotations

import pytest
from datetime import datetime
from unittest.mock import MagicMock, patch


# ─────────────────────────────────────────────────────────────────────────────
# HealthReport schema
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestHealthReportSchema:
    def test_status_up(self):
        from schemas.reports import HealthReport
        r = HealthReport(service="oracle", status="up")
        assert r.status == "up"
        assert r.error is None

    def test_status_down_with_error(self):
        from schemas.reports import HealthReport
        r = HealthReport(service="oracle", status="down",
                         error="Connection refused")
        assert r.error == "Connection refused"

    def test_defaults_applied(self):
        from schemas.reports import HealthReport
        r = HealthReport(service="hub", status="up")
        assert isinstance(r.checked_at, datetime)
        assert r.details == {}


# ─────────────────────────────────────────────────────────────────────────────
# poll_service — unit test
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestPollService:
    def test_200_response_returns_up(self, monkeypatch):
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.json.return_value = {"status": "ok", "service": "oracle"}
        monkeypatch.setattr("requests.get", lambda *a, **kw: fake_resp)
        from core.health_poller import poll_service
        report = poll_service(
            {"name": "oracle", "base_url": "http://oracle:19004"})
        assert report.status == "up"
        assert report.service == "oracle"

    def test_non_200_returns_degraded(self, monkeypatch):
        fake_resp = MagicMock()
        fake_resp.status_code = 503
        monkeypatch.setattr("requests.get", lambda *a, **kw: fake_resp)
        from core.health_poller import poll_service
        report = poll_service(
            {"name": "archive", "base_url": "http://archive:19002"})
        assert report.status == "degraded"
        assert "503" in (report.error or "")

    def test_connection_error_returns_down(self, monkeypatch):
        import requests as req
        monkeypatch.setattr("requests.get", lambda *a, **kw: (_ for _ in ()
                                                              ).throw(req.exceptions.ConnectionError("refused")))
        from core.health_poller import poll_service
        report = poll_service(
            {"name": "hermes", "base_url": "http://hermes:19005"})
        assert report.status == "down"

    def test_poll_all_returns_dict(self, monkeypatch):
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.json.return_value = {"status": "ok"}
        monkeypatch.setattr("requests.get", lambda *a, **kw: fake_resp)
        from core.health_poller import poll_all
        results = poll_all([
            {"name": "hub", "base_url": "http://hub:19001"},
            {"name": "oracle", "base_url": "http://oracle:19004"},
        ])
        assert "hub" in results
        assert "oracle" in results
        assert results["hub"].status == "up"


# ─────────────────────────────────────────────────────────────────────────────
# Argus health endpoint
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.api
class TestArgusHealth:
    def test_health_returns_200(self):
        with patch("requests.post"), patch("requests.get"), \
                patch("core.hub_client.register"), \
                patch("core.hub_client.discover_services", return_value=[]), \
                patch("hestia_common.startup_utils.wait_for_http_ready"), \
                patch("core.context_loader.get_context", return_value=""):
            from fastapi.testclient import TestClient
            import main as argus_main
            client = TestClient(argus_main.app, raise_server_exceptions=False)
            resp = client.get("/health")
        assert resp.status_code == 200

    def test_health_body_service_argus(self):
        with patch("requests.post"), patch("requests.get"), \
                patch("core.hub_client.register"), \
                patch("core.hub_client.discover_services", return_value=[]), \
                patch("hestia_common.startup_utils.wait_for_http_ready"), \
                patch("core.context_loader.get_context", return_value=""):
            from fastapi.testclient import TestClient
            import main as argus_main
            client = TestClient(argus_main.app, raise_server_exceptions=False)
            body = client.get("/health").json()
        assert "argus" in body.get("service", "").lower()


@pytest.mark.unit
def test_back_online_message_names_the_area_not_the_module(monkeypatch):
    """docs/work/2026-11-19-telegram-real-test-errors: the owner reads an area, never «chronos» or HTML code."""
    from worker import alert_worker
    sent = []
    monkeypatch.setattr(alert_worker.oracle_watch, "is_offline", lambda: True)
    monkeypatch.setattr(alert_worker.hermes_client, "publish_event", lambda **kw: sent.append(kw) or True)
    alert_worker.send_recovery("chronos")
    payload = sent[0]["payload"]
    assert "chronos" not in payload["_message"] and "<code>" not in payload["_message"] and payload["_title"]


@pytest.mark.unit
def test_health_states_are_sentences():
    """Daily use 2026-12-22: cards and notices showed «down» and «degraded»."""
    from services.health_history import status_text
    assert not {status_text(s) for s in ("up", "down", "degraded")} & {"up", "down", "degraded"}
    assert status_text("other") == "other"


@pytest.mark.unit
def test_a_service_that_is_off_is_said_once(monkeypatch, caplog):
    """Daily use 2026-12-22: nine warnings a minute, forever, about logs that could not be read."""
    from core import hub_client
    monkeypatch.setattr(hub_client.requests, "get", MagicMock(side_effect=OSError("off")))
    hub_client._no_logs.clear()
    with caplog.at_level("WARNING"):
        for _ in range(3):
            assert hub_client.fetch_service_log_events("atlas") == []
    assert len([r for r in caplog.records if "could_fetch_logs" in r.getMessage()]) == 1


@pytest.mark.unit
def test_a_second_fall_within_the_hour_is_told(monkeypatch):
    """The recovery cleared keys that no alert had written: the next fall of the hour was silent."""
    from schemas.reports import ServiceAlert
    from worker import alert_worker as aw
    sent = []
    monkeypatch.setattr(aw.oracle_watch, "is_offline", lambda: True)
    monkeypatch.setattr(aw.hermes_client, "publish_event", lambda **kw: sent.append(kw["payload"]["_level"]) or True)
    monkeypatch.setattr(aw, "_schedule_flush", lambda: None)
    aw._pending.clear(); aw._cooldown.clear()
    fall = ServiceAlert(service="chronos", kind="health", level="CRITICAL", message="down")
    aw.send_alert(fall)
    aw._flush_batch()
    aw.send_recovery("chronos")
    aw.send_alert(fall)
    assert sent == ["warning", "success"] and len(aw._pending) == 1
    aw.send_recovery("chronos")                 # back before the notice left: nothing to say
    aw._flush_batch()
    assert sent == ["warning", "success"]
    aw._cooldown.clear()


@pytest.mark.unit
def test_lines_of_before_the_start_are_not_new(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from schemas.reports import LogEvent
    from services import monitor_service as ms
    now = datetime.now(timezone.utc)
    rows = [LogEvent(timestamp=(now + timedelta(seconds=s)).isoformat(), service="iris", container="c", level="ERROR",
                     message=f"m{s}") for s in (-900, 5)]
    monkeypatch.setattr(ms.cfg, "get_str", lambda key: "hub")
    monkeypatch.setattr(ms.hub_client, "fetch_service_log_events", lambda *a, **k: rows)
    monkeypatch.setattr(ms, "_started_at", now.timestamp())
    assert [e.message for e in ms._collect_new_log_events("iris")] == ["m5"]
    assert ms._collect_new_log_events("iris") == []


@pytest.mark.unit
def test_the_period_of_the_logs_reads_days():
    from datetime import timedelta
    from services.analysis_service import _since_to_timedelta as since
    assert since("1d") == timedelta(days=1) and since("2 hours") == timedelta(hours=2)
    assert since("1h30m") == timedelta(minutes=90) and since("boh") == timedelta(minutes=30)


@pytest.mark.unit
def test_a_module_that_moved_is_checked_at_its_new_address_only():
    """The registry keeps the old address: checked last, it made Oracle «Not available» while it answered (2026-12-23)."""
    from core import hub_client

    rows = [{"name": "oracle", "base_url": "http://new:19004", "updated_at": 200.0},
            {"name": "oracle", "base_url": "http://old:19004", "updated_at": 100.0},
            {"name": "iris", "base_url": "http://iris:19012", "updated_at": 50.0}]
    with patch("core.hub_client.requests.get") as get:
        get.return_value.json.return_value = {"services": rows}
        assert [s["base_url"] for s in hub_client.discover_services()] == ["http://new:19004", "http://iris:19012"]
