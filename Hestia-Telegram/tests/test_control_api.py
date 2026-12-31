"""Tests — Telegram control API (Phase 2.5)

Tests for the HTTP control service (GET /health, GET /api/logs,
POST /api/events/registry-changed; the legacy /api/dispatch/send is gone).
Uses a minimal threaded server spin-up.
"""
from __future__ import annotations

import json
import threading
import time
from http.server import ThreadingHTTPServer
from io import BytesIO
from unittest.mock import MagicMock, patch
import pytest

# conftest adds app/ to sys.path and patches telebot + sets env vars


# ─────────────────────────────────────────────────────────────────────────────
# Minimal test client for the ControlRequestHandler
# ─────────────────────────────────────────────────────────────────────────────


class _FakeRFile:
    """Minimal read-only file-like for simulating HTTP body."""

    def __init__(self, body: bytes = b""):
        self._buf = BytesIO(body)

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)


class _FakeWFile:
    """Captures written bytes."""

    def __init__(self):
        self.written = BytesIO()

    def write(self, data: bytes):
        self.written.write(data)

    def flush(self):
        pass


class _FakeHeaders(dict):
    def get(self, key, default=None):
        return super().get(key, default)


class _FakeRequestHandler:
    """Drive ControlRequestHandler without a real socket."""

    def __init__(self, path: str, method: str = "GET", body: bytes = b""):
        from telegram_bot.services.control_service import ControlRequestHandler

        self._handler_cls = ControlRequestHandler
        self.path = path
        self.method = method
        self.body = body
        self.headers = _FakeHeaders({"Content-Length": str(len(body))})
        self._responses: list[tuple[int, dict]] = []

    def _run(self):
        handler = object.__new__(self._handler_cls)
        handler.path = self.path
        handler.headers = self.headers
        handler.rfile = _FakeRFile(self.body)
        handler.wfile = _FakeWFile()

        captured: list[tuple[int, dict]] = []

        def _fake_send_json(status_code: int, payload: dict):
            captured.append((status_code, payload))

        handler._send_json = _fake_send_json

        if self.method == "GET":
            handler.do_GET()
        elif self.method == "POST":
            handler.do_POST()

        self._responses = captured

    def response(self) -> tuple[int, dict]:
        self._run()
        if self._responses:
            return self._responses[0]
        return (0, {})


# ─────────────────────────────────────────────────────────────────────────────
# Tests
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.api
class TestControlApiHealth:
    def test_get_health_returns_200_ok(self, monkeypatch):
        import telegram_bot.core as core_module
        core_module.LOG_BUFFER = MagicMock()
        core_module.LOG_BUFFER.query.return_value = []
        handler = _FakeRequestHandler("/health", method="GET")
        status, body = handler.response()
        assert status == 200
        assert body.get("status") == "ok"

    def test_get_health_service_name_is_telegram(self, monkeypatch):
        handler = _FakeRequestHandler("/health", method="GET")
        _, body = handler.response()
        assert body.get("service") == "telegram"


@pytest.mark.api
class TestControlApiLogs:
    def test_get_logs_returns_200(self, monkeypatch):
        import telegram_bot.core as core_module
        core_module.LOG_BUFFER = MagicMock()
        core_module.LOG_BUFFER.query.return_value = [
            {"level": "INFO", "message": "test log", "ts": "2025-01-01T00:00:00"}
        ]
        handler = _FakeRequestHandler("/api/logs", method="GET")
        status, body = handler.response()
        assert status == 200

    def test_get_logs_body_has_service_field(self, monkeypatch):
        import telegram_bot.core as core_module
        core_module.LOG_BUFFER = MagicMock()
        core_module.LOG_BUFFER.query.return_value = []
        handler = _FakeRequestHandler("/api/logs", method="GET")
        _, body = handler.response()
        assert body.get("service") == "hestia_telegram"
        assert "logs" in body

    def test_get_unknown_path_returns_404(self):
        handler = _FakeRequestHandler("/api/nonexistent", method="GET")
        status, _ = handler.response()
        assert status == 404


@pytest.mark.api
class TestControlApiRegistryChanged:
    def test_registry_changed_refreshes_the_catalog(self, monkeypatch):
        calls = []
        monkeypatch.setattr("telegram_bot.catalog.refresh", lambda force=False: calls.append(force))
        handler = _FakeRequestHandler(
            "/api/events/registry-changed", method="POST", body=b"")
        status, body = handler.response()
        assert status == 200
        assert body.get("status") == "ok"
        time.sleep(0.05)
        assert calls == [True]


@pytest.mark.api
class TestControlApiLegacyDispatchRemoved:
    def test_dispatch_send_is_gone(self):
        status, _ = _FakeRequestHandler("/api/dispatch/send", method="POST", body=b"{}").response()
        assert status == 404


# ─────────────────────────────────────────────────────────────────────────────
# Notification target alias: only Telegram knows the owner's chat id
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestOwnerTargetAlias:
    def test_owner_and_empty_resolve_to_first_allowed_user(self, monkeypatch):
        import telegram_bot.core as core_module
        monkeypatch.setattr(core_module, "ALLOWED_USER_ID", "111, 222")
        assert core_module.resolve_notify_target("owner") == "111"
        assert core_module.resolve_notify_target("OWNER") == "111"
        assert core_module.resolve_notify_target("") == "111"
        assert core_module.resolve_notify_target(None) == "111"

    def test_explicit_chat_id_is_kept(self, monkeypatch):
        import telegram_bot.core as core_module
        monkeypatch.setattr(core_module, "ALLOWED_USER_ID", "111")
        assert core_module.resolve_notify_target("999") == "999"

    def test_owner_without_allowed_users_is_unresolved(self, monkeypatch):
        import telegram_bot.core as core_module
        monkeypatch.setattr(core_module, "ALLOWED_USER_ID", "")
        assert core_module.resolve_notify_target("owner") == ""


@pytest.mark.api
class TestControlApiSettings:
    """Themis endpoints (GET effective, POST reload) on the plain http.server control API."""

    def teardown_method(self):
        import telegram_settings
        telegram_settings.settings.apply({})

    def test_get_effective_lists_telegram_values(self):
        status, body = _FakeRequestHandler("/api/settings/effective", method="GET").response()
        assert status == 200
        assert body["owner"] == "telegram"
        assert body["values"]["telegram.menu.layout"] == {}

    def test_post_reload_applies_pushed_values(self):
        import telegram_settings
        payload = json.dumps({"values": {"telegram.feedback.prompt_rate": 0.5}}).encode()
        status, body = _FakeRequestHandler("/api/settings/reload", method="POST", body=payload).response()
        assert status == 200
        assert body["applied"] == ["telegram.feedback.prompt_rate"]
        assert telegram_settings.settings.get(telegram_settings.FEEDBACK_PROMPT_RATE) == 0.5


@pytest.mark.unit
class TestLostDevice:
    """The owner lost the phone: the site stops this client (dossier 2026-12-24-app-on-phone-and-tablet)."""

    def test_stopped_answers_nobody_and_receives_nothing(self, tmp_path, monkeypatch):
        from telegram_bot import core
        from telegram_bot.services import notifications
        monkeypatch.setattr(core, "STOPPED_FILE", str(tmp_path / "x" / "stopped"))
        monkeypatch.setattr(core, "ALLOWED_USER_ID", "7")
        assert core.is_allowed_user(7)
        assert _FakeRequestHandler("/api/access", "POST", b'{"stopped": true}').response()[0] == 200
        assert core.stopped() and not core.is_allowed_user(7)
        assert notifications.handle_notify({"title": "secret"}) == (200, {"status": "skipped", "reason": "stopped"})
        assert _FakeRequestHandler("/api/access", "POST", b'{"stopped": "no"}').response()[0] == 400
        assert core.stopped()
        assert _FakeRequestHandler("/api/access", "POST", b'{"stopped": false}').response()[0] == 200
        assert core.is_allowed_user(7)


@pytest.mark.api
def test_the_site_asks_which_bot_to_open(monkeypatch):
    """The app, not connected, opens this bot with «connect me» ready (docs/work/2026-12-24-app-on-phone-and-tablet)."""
    from telegram_bot import core
    monkeypatch.setattr(core, "bot_name", lambda: "my_bot")
    status, body = _FakeRequestHandler("/api/access", "GET", b"").response()
    assert status == 200 and body["bot"] == "my_bot"


@pytest.mark.unit
def test_connect_me_opens_the_way_and_gives_the_app(monkeypatch):
    from hestia_common.i18n import word_set
    from telegram_bot import local_actions
    assert {"connect me", "connettimi"} <= word_set("telegram.connect")
    monkeypatch.setattr(local_actions.core, "bot", type("B", (), {"send_chat_action": lambda *a: None})())
    monkeypatch.setattr(local_actions, "_webui", lambda *a, **k: {"ready": True, "told": True, "link": "https://app.example/#way=x"})
    shown = local_actions._connect(1, {})
    assert shown.rows[0][0].url == "https://app.example/#way=x"
    monkeypatch.setattr(local_actions, "_webui", lambda *a, **k: {"ready": False})
    assert local_actions._connect(1, {}).actions[0].tool == "connect"
    # Once a device is recognised a login code opens nothing: the same answer as «Connect me», never a dead link.
    monkeypatch.setattr(local_actions, "_webui", lambda m, path, **k: {"closed": True} if path == "generate-token"
                        else {"ready": True, "told": True, "link": "https://app.example/#way=x"})
    assert local_actions._webui_token(1, {}).rows[0][0].url == "https://app.example/#way=x"
