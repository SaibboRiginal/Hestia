"""The Google notice tells the true reason and leaves when it is done (docs/work/2026-12-24-real-test-fixes)."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

import main as hecate
from providers import mail as mail_mod
from providers.google import GoogleMailApiOff, GoogleMailAuthError

pytestmark = pytest.mark.unit


class Mail:
    def __init__(self, ok=False, error="", scope=False):
        self.ok, self._init_error, self.scope_missing = ok, error, scope

    def is_available(self):
        return self.ok


@pytest.fixture
def world(monkeypatch):
    sent = []
    monkeypatch.setattr(hecate.requests, "post", lambda url, json=None, timeout=0: sent.append(json["body"]) or MagicMock())
    monkeypatch.setattr(hecate, "_action_notify_cooldown", {})
    monkeypatch.setattr(hecate.hecate_settings, "get", lambda key: 300)
    reg = MagicMock(active_names=["google"], unavailable={})
    reg.status_report.return_value = {"active": ["google"], "unavailable": {}}
    monkeypatch.setattr(hecate, "_calendar_registry", reg)
    monkeypatch.setattr(hecate, "_calendars", lambda: reg)
    flags = {"linked": True, "revoked": False}
    monkeypatch.setattr(hecate, "_provider_env_is_configured", lambda p: flags["linked"])
    monkeypatch.setattr(hecate._google_provider, "was_revoked", lambda: flags["revoked"])
    gateway = mail_mod.MailGateway()
    monkeypatch.setattr(hecate, "mail_gateway", gateway)

    def mail(m):
        monkeypatch.setattr(gateway, "gmail", lambda: m)
    mail(Mail(ok=True))
    told = lambda: [b["payload"] for b in sent if b["payload"].get("_message")]
    over = lambda: {b["payload"]["closes"] for b in sent if b["payload"].get("closes")}
    return {"told": told, "over": over, "flags": flags, "mail": mail, "gw": gateway, "reg": reg}


def test_never_linked_is_no_notice(world):
    world["flags"]["linked"] = False
    hecate._mail_unavailable(mail_mod.MailUnavailable("no token", auth_required=True))
    hecate._check_auth_and_notify()
    assert not world["told"]()


def test_mail_not_allowed_says_so_and_the_card_too(world):
    world["mail"](Mail(error="Gmail scope 'x' not granted", scope=True))
    hecate._check_auth_and_notify()
    (n,) = world["told"]()
    assert n["dedupe_key"] == "hecate.reauth_google_gmail"
    assert n["_actions"][0]["connection"] == "hecate.google" and n["_actions"][0]["command"]
    state = hecate.gateway_auth_google_state()
    assert state["linked"] and state["mail_trouble"] == "scope"


def test_all_working_takes_the_notices_away(world):
    hecate._check_auth_and_notify()
    assert not world["told"]()
    assert {"hecate.reauth_google_calendar", "hecate.reauth_google_gmail"} <= world["over"]()


def test_gmail_off_is_not_called_not_linked(world, monkeypatch):
    """2026-12-25: Google linked, Gmail switched off in the project, and the «Email» page said «not linked»."""
    monkeypatch.setenv("HECATE_KEY_GOOGLE_CLIENT_ID", "123456-abc.apps.googleusercontent.com")
    world["mail"](Mail(ok=True))
    world["gw"].note(GoogleMailApiOff("off"))
    out = hecate._mail_unavailable(mail_mod.MailUnavailable("403", auth_required=True))
    assert out["problem"] == "api_off" and out["action_required"] is None and "Gmail" in out["error"]
    assert out["fix_url"] == "https://console.cloud.google.com/apis/library/gmail.googleapis.com?project=123456"


def test_each_google_service_is_tried_alone(monkeypatch):
    from core.google_services import GoogleServices

    def off():
        raise RuntimeError("Google Calendar API has not been used in project 1 before or it is disabled")

    def away():
        raise RuntimeError("timed out")
    s = GoogleServices({"calendar": off, "mail": lambda: "scope", "drive": away})
    assert s.check(force=True) == {"calendar": "api_off", "mail": "scope"}
    s.probes = {"calendar": lambda: "", "mail": lambda: "", "drive": lambda: ""}
    assert s.check() and s.check(force=True) == {}
    words = hecate.connections.GoogleConnector.off_words({"mail": {"why": "api_off"}, "drive": {"why": "api_off"}})
    assert "Gmail, Google Drive" in words


def test_access_taken_back_is_one_notice_and_not_linked(world):
    world["flags"]["revoked"] = True
    world["mail"](Mail(error="Google not authorized yet: no refresh token found"))
    hecate._check_auth_and_notify()
    hecate._mail_unavailable(mail_mod.MailUnavailable("x", auth_required=True))
    assert [n["dedupe_key"] for n in world["told"]()] == ["hecate.reauth_google_calendar"]
    assert hecate.gateway_auth_google_state()["linked"] is False


def test_a_refusal_is_remembered_until_it_works(world):
    gw = world["gw"]
    gw.note(GoogleMailApiOff("off"))
    assert gw.trouble() == "api_off"
    gw.note(GoogleMailAuthError("OAuth token refresh error: timed out"))      # Google away: nothing new is known
    assert gw.trouble() == "api_off"
    gw.note(GoogleMailAuthError("401"))
    assert gw.trouble() == "access"
    gw.note()
    assert gw.trouble() == ""
