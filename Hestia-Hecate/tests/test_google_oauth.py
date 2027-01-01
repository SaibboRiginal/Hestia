"""Google OAuth loopback + PKCE flow (replaces the OOB flow Google blocked in 2023)."""
from __future__ import annotations

import json
import os
from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

import app.main as hecate_main
from core import google_oauth
from providers import google as google_provider


@pytest.fixture()
def client():
    return TestClient(hecate_main.app, raise_server_exceptions=False)


@pytest.fixture()
def google_env(monkeypatch):
    monkeypatch.setenv("HECATE_KEY_GOOGLE_CLIENT_ID", "gid.apps.googleusercontent.com")
    monkeypatch.setenv("HECATE_KEY_GOOGLE_CLIENT_SECRET", "gsecret")
    monkeypatch.delenv("GOOGLE_OAUTH_REDIRECT_URI", raising=False)
    monkeypatch.delenv("HECATE_KEY_GOOGLE_CLIENT_KIND", raising=False)
    monkeypatch.setattr(hecate_main, "_refresh_calendar_registry",
                        lambda: {"active": ["google"], "unavailable": {}})


def _token_response(status=200, payload=None):
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = payload if payload is not None else {
        "access_token": "ya29.access",
        "refresh_token": "1//refresh",
        "expires_in": 3599,
        "scope": "https://www.googleapis.com/auth/calendar",
        "token_type": "Bearer",
    }
    resp.text = json.dumps(resp.json.return_value)
    return resp


@pytest.mark.unit
def test_initiate_never_uses_oob(client, google_env):
    resp = client.post("/api/gateway/auth/initiate/google")
    assert resp.status_code == 200
    data = resp.json()
    qs = parse_qs(urlparse(data["auth_url"]).query)
    assert "oob" not in data["auth_url"]
    assert qs["redirect_uri"] == [google_oauth.DEFAULT_REDIRECT_URI]
    assert qs["access_type"] == ["offline"]
    assert qs["prompt"] == ["consent"]
    assert qs["code_challenge_method"] == ["S256"]
    assert qs["state"][0]


@pytest.mark.unit
def test_initiate_respects_custom_redirect(client, google_env, monkeypatch):
    monkeypatch.setenv("GOOGLE_OAUTH_REDIRECT_URI", "http://127.0.0.1:8765/cb")
    data = client.post("/api/gateway/auth/initiate/google").json()
    assert parse_qs(urlparse(data["auth_url"]).query)["redirect_uri"] == ["http://127.0.0.1:8765/cb"]


@pytest.mark.unit
def test_initiate_missing_client_creds(client, monkeypatch):
    monkeypatch.setenv("HECATE_KEY_GOOGLE_CLIENT_ID", "")
    monkeypatch.setenv("HECATE_KEY_GOOGLE_CLIENT_SECRET", "")
    resp = client.post("/api/gateway/auth/initiate/google")
    assert resp.status_code == 400
    assert "Google" in resp.json()["detail"]["error"] and "KEY" not in resp.json()["detail"]["error"]


@pytest.mark.unit
@pytest.mark.parametrize("raw,expected", [
    ("4/0AbCd", ("4/0AbCd", None, None)),
    ("http://localhost:19003/api/gateway/auth/callback/google?state=S1&code=4/xyz&scope=a",
     ("4/xyz", "S1", None)),
    ("?code=abc&state=S2", ("abc", "S2", None)),
    ("http://localhost/?error=access_denied&state=S3", ("", "S3", "access_denied")),
    ("  'C0DE'  ", ("C0DE", None, None)),
    # The answer Google really gives: its scope holds addresses, and the page of the return hands over the bare query.
    ("?state=S4.eyJv&iss=https://accounts.google.com&code=4/0Ab_c-d&scope=email%20https://www.googleapis.com/auth/calendar%20"
     "https://www.googleapis.com/auth/gmail.readonly&authuser=0&prompt=consent", ("4/0Ab_c-d", "S4.eyJv", None)),
    ("state=S5&code=4/xy&scope=https://www.googleapis.com/auth/drive.file", ("4/xy", "S5", None)),
])
def test_parse_code_input(raw, expected):
    assert google_oauth.parse_code_input(raw) == expected


@pytest.mark.unit
def test_complete_with_pasted_url_persists_token(client, google_env, monkeypatch):
    auth_url = client.post("/api/gateway/auth/initiate/google").json()["auth_url"]
    state = parse_qs(urlparse(auth_url).query)["state"][0]
    post = MagicMock(return_value=_token_response())
    monkeypatch.setattr(google_oauth.requests, "post", post)

    pasted = f"http://localhost:19003/api/gateway/auth/callback/google?state={state}&code=4/abc"
    resp = client.post("/api/gateway/auth/complete/google", json={"code": pasted})

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "authorized"
    # Other requests.post calls may follow (e.g. notifications): pick the token exchange.
    token_calls = [c for c in post.call_args_list if c.args and c.args[0] == google_oauth.TOKEN_ENDPOINT]
    assert token_calls, post.call_args_list
    sent = token_calls[-1].kwargs["data"]
    assert sent["code"] == "4/abc"
    assert sent["grant_type"] == "authorization_code"
    assert sent["redirect_uri"] == google_oauth.DEFAULT_REDIRECT_URI
    assert len(sent["code_verifier"]) >= 43
    stored = json.loads(open(os.environ["GOOGLE_TOKEN_FILE"]).read())
    assert stored["refresh_token"] == "1//refresh"
    assert stored["expiry"].endswith("Z")
    # The client secret stays in one place, the key saved by the card (GitHub security notes 2026-12-23).
    assert "client_secret" not in stored and os.stat(os.environ["GOOGLE_TOKEN_FILE"]).st_mode & 0o077 == 0
    # pending flow consumed
    assert google_oauth.pending() is None


@pytest.mark.unit
def test_complete_rejects_state_mismatch(client, google_env, monkeypatch):
    client.post("/api/gateway/auth/initiate/google")
    monkeypatch.setattr(google_oauth.requests, "post", MagicMock())
    resp = client.post("/api/gateway/auth/complete/google",
                       json={"code": "http://localhost/?state=WRONG&code=x"})
    assert resp.status_code == 400
    assert "tentativo precedente" in resp.json()["detail"]["error"]


@pytest.mark.unit
def test_complete_reports_google_error_with_hint(client, google_env, monkeypatch):
    client.post("/api/gateway/auth/initiate/google")
    monkeypatch.setattr(google_oauth.requests, "post", MagicMock(return_value=_token_response(
        400, {"error": "redirect_uri_mismatch", "error_description": "Bad Request"})))
    resp = client.post("/api/gateway/auth/complete/google", json={"code": "abc"})
    assert resp.status_code == 400
    assert "reindirizzamento" in resp.json()["detail"]["hint"]


@pytest.mark.unit
def test_complete_without_refresh_token(client, google_env, monkeypatch):
    client.post("/api/gateway/auth/initiate/google")
    monkeypatch.setattr(google_oauth.requests, "post", MagicMock(return_value=_token_response(
        200, {"access_token": "a", "expires_in": 3600})))
    resp = client.post("/api/gateway/auth/complete/google", json={"code": "abc"})
    assert resp.status_code == 400
    assert "duraturo" in resp.json()["detail"]["error"]


@pytest.mark.unit
def test_pending_flow_survives_restart(client, google_env):
    client.post("/api/gateway/auth/initiate/google")
    # Simulate a new process: in-memory dict is gone, disk session remains.
    hecate_main._pending_auth.clear()
    assert google_oauth.pending() is not None
    assert client.get("/api/gateway/auth/poll/google").json()["status"] == "pending"


@pytest.mark.unit
def test_callback_endpoint_completes_flow(client, google_env, monkeypatch):
    auth_url = client.post("/api/gateway/auth/initiate/google").json()["auth_url"]
    state = parse_qs(urlparse(auth_url).query)["state"][0]
    monkeypatch.setattr(google_oauth.requests, "post", MagicMock(return_value=_token_response()))
    resp = client.get(f"/api/gateway/auth/callback/google?code=4/abc&state={state}")
    assert resp.status_code == 200
    assert "collegat" in resp.text
    again = client.get(f"/api/gateway/auth/callback/google?code=4/abc&state={state}")      # the page read again
    assert again.status_code == 200 and "scadut" not in again.text


@pytest.mark.unit
def test_callback_of_a_sign_in_begun_on_another_hestia_says_what_to_do(client, google_env):
    google_oauth.cancel()
    resp = client.get("/api/gateway/auth/callback/google?code=4/abc&state=elsewhere")
    assert resp.status_code == 409 and 'id="copy"' in resp.text and "scadut" not in resp.text


@pytest.mark.unit
def test_callback_endpoint_shows_error(client, google_env):
    auth_url = client.post("/api/gateway/auth/initiate/google").json()["auth_url"]
    state = parse_qs(urlparse(auth_url).query)["state"][0]
    resp = client.get(f"/api/gateway/auth/callback/google?error=access_denied&state={state}")
    assert resp.status_code == 400 and "permesso" in resp.text
    # The card goes back to «Link» with the reason: it does not wait for ever.
    assert google_oauth.pending() is None and "permesso" in client.get("/api/gateway/auth/google").json()["failure"]
    client.post("/api/gateway/auth/initiate/google")
    assert client.get("/api/gateway/auth/google").json()["failure"] == ""


@pytest.mark.unit
@pytest.mark.parametrize("answer", ["code=4/abc&scope=https://www.googleapis.com/auth/calendar", "?code=4/abc&state=", "?error=access_denied",
                                    "http://localhost:19003/api/gateway/auth/callback/google?code=4/abc"])
def test_an_answer_without_its_state_is_refused(client, google_env, monkeypatch, answer):
    client.post("/api/gateway/auth/initiate/google")
    post = MagicMock(return_value=_token_response())
    monkeypatch.setattr(google_oauth.requests, "post", post)
    with pytest.raises(google_oauth.GoogleOAuthError, match="incompleta"):
        google_oauth.complete(answer)
    assert not post.called and google_oauth.pending() is not None       # a stranger's link does not end the true sign-in


@pytest.mark.unit
def test_a_refused_return_address_is_told_before_google_opens(client, google_env, monkeypatch):
    monkeypatch.setenv("HECATE_KEY_GOOGLE_CLIENT_KIND", "web")
    monkeypatch.setattr(google_oauth, "refused_by_google", lambda url: "redirect_uri_mismatch")
    monkeypatch.setattr(hecate_main.connections.hub.get("google"), "_initiate", hecate_main._google_words(hecate_main._initiate_google_oauth))
    out = client.post("/api/gateway/connections/google/again")
    assert out.status_code == 422 and google_oauth.RETURN_PAGE in out.json()["detail"]
    assert google_oauth.pending() is None


@pytest.mark.unit
@pytest.mark.parametrize("told,expected", [("ChVyZWRpcmVjdF91cmlfbWlzbWF0Y2ggkAMyAggB", "redirect_uri_mismatch"),
                                           ("Cg5pbnZhbGlkX2NsaWVudBIfVGhlIE9BdXRoIGNsaWVudCB3YXMgbm90IGZvdW5kLiCRAw", "invalid_client"),
                                           ("", "")])
def test_google_error_page_is_read(monkeypatch, told, expected, _google_is_not_asked):
    """The real shape of Google's answer (2026-12-31): a redirect to its error page with the reason in base64."""
    monkeypatch.undo()
    where = f"https://accounts.google.com/signin/oauth/error?authError={told}&flowName=GeneralOAuthFlow" if told else "https://accounts.google.com/v3/signin/identifier"
    monkeypatch.setattr(google_oauth.requests, "get", lambda *a, **k: MagicMock(headers={"location": where}))
    assert google_oauth.refused_by_google("https://accounts.google.com/o/oauth2/v2/auth?x=1") == expected


@pytest.mark.unit
def test_token_file_counts_as_configured(monkeypatch):
    with open(os.environ["GOOGLE_TOKEN_FILE"], "w") as fh:
        json.dump({"refresh_token": "1//x"}, fh)
    providers = {p["provider"] for p in hecate_main.detect_gateway_providers()}
    assert "google" in providers


@pytest.mark.unit
def test_dead_file_token_is_dropped(monkeypatch):
    """A revoked token in the file is deleted, so the next Google sign-in starts clean (no .env fallback)."""
    from providers import google as gp

    with open(os.environ["GOOGLE_TOKEN_FILE"], "w") as fh:
        json.dump({"refresh_token": "dead"}, fh)
    monkeypatch.setenv("HECATE_KEY_GOOGLE_CLIENT_ID", "gid")
    monkeypatch.setenv("HECATE_KEY_GOOGLE_CLIENT_SECRET", "gsecret")

    def fake_refresh(self, request):
        raise Exception("invalid_grant: Token has been expired or revoked.")

    monkeypatch.setattr(gp.Credentials, "refresh", fake_refresh)
    provider = gp.GoogleCalendarProvider()
    assert not provider.is_available()
    assert not os.path.exists(os.environ["GOOGLE_TOKEN_FILE"])


@pytest.mark.unit
def test_provider_error_explains_testing_mode(monkeypatch):
    from providers import google as gp

    monkeypatch.setenv("HECATE_KEY_GOOGLE_CLIENT_ID", "gid")
    monkeypatch.setenv("HECATE_KEY_GOOGLE_CLIENT_SECRET", "gsecret")
    with open(os.environ["GOOGLE_TOKEN_FILE"], "w") as fh:
        json.dump({"refresh_token": "dead"}, fh)

    def fake_refresh(self, request):
        raise Exception("invalid_grant")

    monkeypatch.setattr(gp.Credentials, "refresh", fake_refresh)
    provider = gp.GoogleCalendarProvider()
    assert not provider.is_available()
    assert "In production" in provider._init_error


@pytest.mark.unit
def test_client_typed_in_webui_is_kept_and_used(client, monkeypatch, tmp_path):
    """Round 6 «Collega Google» by hand: the OAuth client from the page, no .env edit, no restart."""
    monkeypatch.delenv("HECATE_KEY_GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("HECATE_KEY_GOOGLE_CLIENT_SECRET", raising=False)
    monkeypatch.setenv("GOOGLE_TOKEN_FILE", str(tmp_path / "google_token.json"))
    assert client.get("/api/gateway/auth/google").json()["client_set"] is False
    bad = client.post("/api/gateway/auth/google/client", json={"client_id": "nope", "client_secret": "x"})
    assert bad.status_code == 400
    import connections
    saved = {}

    def save(values):            # Hephaestus through Hub writes Hecate's .env: here a dict + the process env
        for name, value in values.items():
            saved[connections.hub.key_env(name)] = value
            monkeypatch.setenv(connections.hub.key_env(name), value)

    monkeypatch.setattr(connections.hub, "save_secrets", save)
    raw = json.dumps({"installed": {"client_id": "abc.apps.googleusercontent.com", "client_secret": "GOCSPX-secret1"}})
    ok = client.post("/api/gateway/auth/google/client", json={"json": raw})
    assert set(saved) == {"HECATE_KEY_GOOGLE_CLIENT_ID", "HECATE_KEY_GOOGLE_CLIENT_SECRET", "HECATE_KEY_GOOGLE_CLIENT_KIND"}
    assert ok.status_code == 200 and "secret" not in json.dumps(ok.json()).replace("client_set", "")
    assert google_oauth.client_credentials() == ("abc.apps.googleusercontent.com", "GOCSPX-secret1")
    state = client.get("/api/gateway/auth/google").json()
    assert state["client_set"] is True and "GOCSPX" not in json.dumps(state)
    assert state["client_kind"] == "desktop" and saved["HECATE_KEY_GOOGLE_CLIENT_KIND"] == "desktop"


@pytest.mark.unit
def test_web_client_comes_back_by_itself_where_the_site_is_open(client, google_env, monkeypatch, tmp_path):
    """2026-12-24, Raspberry and PC: with a client of type Desktop, Google goes back to the computer of the browser, not
    to the Hestia that asked. A Web one goes to the fixed page, which brings the owner back where they were."""
    import base64
    monkeypatch.setenv("GOOGLE_TOKEN_FILE", str(tmp_path / "google_token.json"))
    monkeypatch.setenv("HECATE_KEY_GOOGLE_CLIENT_KIND", "web")
    monkeypatch.setattr(google_provider.GoogleCalendarProvider,
                        "persist_token", staticmethod(lambda t: None))
    # Another test file may have loaded the module under its other name: the card must use this one.
    monkeypatch.setattr(hecate_main.connections.hub.get("google"), "_complete", hecate_main._google_words(hecate_main._complete_google_card))
    url = "/api/gateway/connections/google"
    out = client.post(f"{url}/again", params={"browser": "http://hestia.local:19015/"}).json()
    qs = parse_qs(urlparse(out["open_url"]).query)
    assert qs["redirect_uri"] == [google_oauth.RETURN_PAGE]
    state = qs["state"][0]
    told = state.split(".")[1]
    assert json.loads(base64.urlsafe_b64decode(told + "=" * (-len(told) % 4)))["o"] == "http://hestia.local:19015/"
    assert out["item"]["step"]["fields"] == []          # nothing to copy
    post = MagicMock(return_value=_token_response())
    monkeypatch.setattr(google_oauth.requests, "post", post)
    monkeypatch.setattr(hecate_main, "_notify_action_required", lambda *a, **k: None)
    monkeypatch.setattr(hecate_main, "_google_notices_over", lambda *a: None)

    def exchanges():
        return [c.kwargs["data"] for c in post.call_args_list if c.args and c.args[0] == google_oauth.TOKEN_ENDPOINT]

    back = {"values": {"back": f"state={state}&iss=https://accounts.google.com&code=4%2Fabc&scope=https://www.googleapis.com/auth/calendar"}}
    first = client.post(url, json=back)
    assert first.status_code == 200, first.json()
    assert exchanges()[0]["redirect_uri"] == google_oauth.RETURN_PAGE and exchanges()[0]["code"] == "4/abc"
    again = client.post(url, json=back)                  # the page read again
    assert again.status_code == 200 and len(exchanges()) == 1, again.json()
    late = client.post(url, json={"values": {"back": "state=other&code=x"}})
    assert late.status_code == 422 and len(exchanges()) == 1
    bare = client.post(url, json={"values": {"back": "4/abc"}})      # only the owner's paste may be a bare code
    assert bare.status_code == 422 and len(exchanges()) == 1
