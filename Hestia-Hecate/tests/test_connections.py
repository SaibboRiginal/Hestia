"""Connected services as one list (Marko 2026-11-07: N services like a marketplace; 2026-11-19: the same way for every
module, docs/work/2026-11-19-unified-connections). No network: a fake Garmin client, Google/Outlook callables recorded,
the key writer (Hephaestus through Hub) replaced by a dict."""
from __future__ import annotations

import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import connections
from hestia_common.connections import Connections
from providers.garmin import GarminService
from test_devices import FakeGarmin

pytestmark = pytest.mark.unit


class FakeGoogle:
    def __init__(self):
        self.s = {"client_set": False, "linked": False, "pending": False, "auth_url": "", "public_redirect": False,
                  "error": ""}
        self.calls = []

    def save(self, values):
        self.calls.append(("client", values.get("client_id")))
        self.s["client_set"] = True

    def initiate(self):
        self.s.update(pending=True, auth_url="https://accounts.google.com/o/oauth2/auth?x=1")
        return {"auth_url": self.s["auth_url"]}

    def complete(self, code):
        if code != "ok":
            raise connections.ConnectError("Google did not accept the code.")
        self.s.update(pending=False, linked=True)

    def cancel(self):
        self.s["pending"] = False

    def unlink(self):
        self.s["linked"] = False


class FakeSettings:
    def __init__(self):
        self.values = {}

    def get(self, key, default=None):
        return self.values.get(key, default)

    def put(self, key, value, **kw):
        self.values[key] = value
        return True


@pytest.fixture()
def world(tmp_path, monkeypatch):
    hub = Connections("hecate", "/api/gateway/", env_file=tmp_path / ".env")
    saved, phone = {}, {}

    def save_secrets(values):
        for name, value in values.items():
            env = hub.key_env(name)
            saved[env] = value
            if value:
                monkeypatch.setenv(env, value)
            else:
                monkeypatch.delenv(env, raising=False)

    monkeypatch.setattr(hub, "save_secrets", save_secrets)

    def send(envs):          # clear_legacy: old hand-written lines emptied
        for env, value in envs.items():
            saved[env] = value
            monkeypatch.delenv(env, raising=False)

    monkeypatch.setattr(hub, "_send", send)
    monkeypatch.setattr(connections, "hub", hub)
    g = FakeGoogle()
    hub.register(connections.GoogleConnector(state=lambda: dict(g.s), save_client=g.save, initiate=g.initiate,
                                             complete=g.complete, services=lambda force: g.s.get("services_off") or {}, cancel=g.cancel, unlink=g.unlink))
    svc = GarminService(tmp_path / "g", factory=lambda e=None, p=None: FakeGarmin(e, p, mfa=bool(e)), env=lambda k: None)
    synced = []
    hub.register(connections.GarminConnector(svc, sync=lambda: synced.append(1) or {"status": "ok"},
                                             first_sync=lambda: synced.append("first")))
    hub.register(connections.PhoneConnector(lambda: {"configured": bool(os.getenv("HECATE_KEY_PHONE")), "last": phone},
                                            lambda: {"home": "http://192.168.1.20:19015", "away": "https://x.example/"}, connections=hub))
    app = FastAPI()
    app.include_router(hub.router())
    return {"phone": phone, "c": TestClient(app), "g": g, "synced": synced, "hub": hub, "saved": saved, "app": app}


def test_one_list_same_shape_groups_and_setup_hides_the_phone(world):
    items = world["c"].get("/api/gateway/connections").json()["items"]
    assert [i["id"] for i in items] == ["google", "garmin", "phone"]
    assert [i["group"] for i in items] == ["account", "device", "device"]
    for i in items:                                   # every service: the same fields, a step shown at once, Test
        assert set(i) >= {"id", "label", "icon", "what", "group", "keywords", "state", "detail", "step", "actions", "test"}
        assert i["state"] == "not_connected" and i["step"]["kind"] == "form"
    setup = world["c"].get("/api/gateway/connections", params={"place": "setup"}).json()["items"]
    assert [i["id"] for i in setup] == ["google", "garmin"]
    assert [m["id"] for m in world["hub"].manifest()] == ["google", "garmin", "phone"]


def test_garmin_login_then_code_then_connected(world):
    c = world["c"]
    r = c.post("/api/gateway/connections/garmin", json={"values": {"email": "me@example.org", "password": "pw"}}).json()
    assert r["item"]["state"] == "waiting" and r["item"]["step"]["fields"][0]["name"] == "code"
    assert c.post("/api/gateway/connections/garmin", json={"values": {"code": "000000"}}).status_code == 422
    r = c.post("/api/gateway/connections/garmin", json={"values": {"code": "123456"}}).json()
    assert r["item"]["state"] == "connected" and world["synced"] == ["first"]
    assert [a["id"] for a in r["item"]["actions"]] == ["sync", "forget"]
    assert c.post("/api/gateway/connections/garmin/sync").json()["message"] == "Letto."
    test = c.post("/api/gateway/connections/garmin/test").json()["result"]
    assert test["ok"] is True and test["facts"] == []
    assert c.delete("/api/gateway/connections/garmin").json()["item"]["state"] == "not_connected"


def test_google_client_then_page_then_pasted_code(world):
    c = world["c"]
    bad = c.post("/api/gateway/connections/google", json={"values": {}})
    assert bad.status_code == 422 and "ID client" in bad.json()["detail"]
    r = c.post("/api/gateway/connections/google", json={"values": {"client_id": "x.apps.googleusercontent.com",
                                                                    "client_secret": "s"}}).json()
    assert r["open_url"].startswith("https://accounts.google.com/") and r["item"]["state"] == "waiting"
    assert r["item"]["step"]["kind"] == "wait" and r["item"]["step"]["fields"][0]["name"] == "code"
    wrong = c.post("/api/gateway/connections/google", json={"values": {"code": "no"}})
    assert wrong.status_code == 422 and "code" in wrong.json()["detail"]
    r = c.post("/api/gateway/connections/google", json={"values": {"code": "ok"}}).json()
    assert r["item"]["state"] == "connected"
    assert c.post("/api/gateway/connections/nothing/sync").status_code == 404


def test_phone_links_ready_to_paste_then_the_first_signal_then_unlinked(world):
    c = world["c"]
    r = c.post("/api/gateway/connections/phone", json={"values": {}}).json()
    key = world["saved"]["HECATE_KEY_PHONE"]
    links = [x["value"] for x in r["item"]["step"]["copy"]]
    assert len(key) >= 24 and r["item"]["state"] == "waiting"
    assert links == [f"http://192.168.1.20:19015/api/webui/phone/{key}?home=yes", f"https://x.example/api/webui/phone/{key}?home=no"]
    world["phone"].update(at="2027-01-01T10:00:00+00:00", home=True)          # the first signal: done by itself
    item = c.get("/api/gateway/connections").json()["items"][2]
    assert item["state"] == "connected" and key not in str(item)
    assert key in str(c.post("/api/gateway/connections/phone/show").json()["item"])
    assert key not in str(c.post("/api/gateway/connections/phone/hide").json()["item"])
    assert c.delete("/api/gateway/connections/phone").json()["item"]["state"] == "not_connected"
    assert world["saved"]["HECATE_KEY_PHONE"] == ""


def test_outlook_app_then_microsoft_code_then_connected(world, monkeypatch):
    for k in ("HECATE_KEY_OUTLOOK_CLIENT_ID", "HECATE_KEY_OUTLOOK_TENANT", "HECATE_KEY_OUTLOOK_CLIENT_SECRET"):
        monkeypatch.delenv(k, raising=False)
    polls = iter([{"status": "pending"}, {"status": "authorized"}])
    linked = {"on": False}

    def poll():
        out = next(polls)
        linked["on"] = out["status"] == "authorized"
        return out

    world["hub"].register(connections.OutlookConnector(
        linked=lambda: linked["on"], initiate=lambda: {"user_code": "ABCD-1234", "verification_url": "https://microsoft.com/devicelogin"},
        poll=poll, cancel=lambda: None, unlink=lambda: linked.update(on=False), connections=world["hub"]))
    c = world["c"]
    first = [i for i in c.get("/api/gateway/connections").json()["items"] if i["id"] == "outlook"][0]
    assert first["group"] == "account" and [f["name"] for f in first["step"]["fields"]] == ["client_id", "tenant", "client_secret"]
    assert c.post("/api/gateway/connections/outlook", json={"values": {"client_id": "x"}}).status_code == 422
    r = c.post("/api/gateway/connections/outlook", json={"values": {"client_id": "11111111-2222-3333-4444-555555555555"}}).json()
    assert world["saved"]["HECATE_KEY_OUTLOOK_TENANT"] == "common" and "HECATE_KEY_OUTLOOK_CLIENT_SECRET" not in world["saved"]
    assert r["open_url"] == "https://microsoft.com/devicelogin"
    assert r["item"]["state"] == "waiting" and r["item"]["step"]["code"] == "ABCD-1234"
    again = [i for i in c.get("/api/gateway/connections").json()["items"] if i["id"] == "outlook"][0]
    assert again["state"] == "connected"


def test_gmail_instant_notices_are_an_optional_part_of_google(world, monkeypatch):
    """2026-12-24: two entries («Google» and the instant notices) confused the owner: one, with the extra inside."""
    monkeypatch.delenv("HECATE_KEY_GMAIL_PUBSUB_ACCOUNT", raising=False)
    settings, restarted = FakeSettings(), []
    status = {"configured": False}
    google = world["hub"].get("google")
    google.instant = connections.GmailInstant(
        settings=settings, topic_key="hecate.gmail.push_topic", subscription_key="hecate.gmail.push_subscription",
        status=lambda: dict(status), restart=lambda: restarted.append(1), connections=world["hub"])
    c, url = world["c"], "/api/gateway/connections/google"
    world["g"].s.update(client_set=True, linked=True)
    row = c.get("/api/gateway/connections").json()["items"][0]
    assert row["state"] == "connected" and row["step"] is None and "instant" in [a["id"] for a in row["actions"]]
    assert c.post(f"{url}/cancel").json()["item"]["state"] == "connected"
    row = c.post(f"{url}/instant").json()["item"]
    assert row["state"] == "connected" and [f["name"] for f in row["step"]["fields"]] == ["topic", "subscription", "account"]
    assert c.post(url, json={"values": {"topic": "x", "subscription": "y"}}).status_code == 422
    good = {"topic": "projects/p/topics/t", "subscription": "projects/p/subscriptions/s"}
    assert "JSON" in c.post(url, json={"values": good}).json()["detail"]
    assert c.post(url, json={"values": {**good, "account": '{"type": "user"}'}}).status_code == 422
    r = c.post(url, json={"values": {**good, "account": '{"type": "service_account", "private_key": "-----BEGIN KEY-----"}'}})
    assert r.status_code == 200 and restarted == [1] and r.json()["item"]["step"] is None
    assert settings.values == {"hecate.gmail.push_topic": "projects/p/topics/t",
                               "hecate.gmail.push_subscription": "projects/p/subscriptions/s"}
    import base64
    import json
    raw = world["saved"]["HECATE_KEY_GMAIL_PUBSUB_ACCOUNT"]
    assert " " not in raw and json.loads(base64.b64decode(raw))["type"] == "service_account"
    status.update(configured=True, active=True)
    assert "instant_off" in [a["id"] for a in c.get("/api/gateway/connections").json()["items"][0]["actions"]]
    c.post(f"{url}/instant_off")
    assert settings.values["hecate.gmail.push_topic"] == "" and world["saved"]["HECATE_KEY_GMAIL_PUBSUB_ACCOUNT"] == ""


def test_the_card_tells_the_connector_where_the_browser_is(world):
    from hestia_common.connections import browser_address
    seen, first = [], world["g"].initiate
    world["hub"].get("google")._initiate = lambda: seen.append(browser_address()) or first()
    url = "/api/gateway/connections/google/again"
    for b in ("http://hestia.local:19015/", "https://saibboriginal.github.io/Hestia/", "javascript:alert(1)", "http://a@b/", "http://x/" + "a" * 300, ""):
        world["c"].post(url, params={"browser": b})
    assert seen == ["http://hestia.local:19015/", "https://saibboriginal.github.io/Hestia/", "", "", "", ""]


def test_an_answer_of_google_never_starts_a_new_sign_in(world):
    """Coming back when nothing waits any more: the reason, not another page of Google."""
    g = world["g"]
    g.s.update(client_set=True)
    g.initiate = None
    assert world["c"].post("/api/gateway/connections/google", json={"values": {"code": "no"}}).status_code == 422


class FakeMcpHTTP:
    def __init__(self):
        self.calls = []

    def post(self, url, json=None, headers=None, timeout=8):
        self.calls.append((url, (headers or {}).get("Authorization")))
        code = 401 if "locked" in url and headers.get("Authorization") != "Bearer ok" else 200
        return type("R", (), {"status_code": code})()


def test_external_mcp_servers_add_test_remove_and_adopt_old_env(world, monkeypatch):
    """2026-11-27: N external MCP servers on one card; old HECATE_MCP_<NAME>_URL/_KEY lines are moved in once."""
    st, http = FakeSettings(), FakeMcpHTTP()
    monkeypatch.setenv("HECATE_MCP_NOTION_URL", "https://mcp.notion.example/mcp")
    monkeypatch.setenv("HECATE_MCP_NOTION_KEY", "old-key")
    card = world["hub"].register(connections.ExternalMcpConnector(settings=st, connections=world["hub"], http=http))
    card.adopt()
    assert st.values["hecate.mcp.servers"] == [{"name": "notion", "url": "https://mcp.notion.example/mcp"}]
    assert world["saved"]["HECATE_KEY_MCP_NOTION"] == "old-key"
    assert world["saved"]["HECATE_MCP_NOTION_URL"] == "" and "HECATE_MCP_NOTION_URL" not in os.environ
    c = world["c"]
    assert c.post("/api/gateway/connections/external_mcp", json={"values": {"name": "my server", "url": "ftp://x"}}).status_code == 422
    out = c.post("/api/gateway/connections/external_mcp",
                 json={"values": {"name": "Locked", "url": "https://locked.example/mcp", "key": "ok"}}).json()
    assert out["item"]["state"] == "connected" and "locked" in out["item"]["detail"]
    assert world["saved"]["HECATE_KEY_MCP_LOCKED"] == "ok" and ("https://locked.example/mcp", "Bearer ok") in http.calls
    result = c.post("/api/gateway/connections/external_mcp/test").json()["result"]
    assert result["ok"] and len(result["facts"]) == 2
    ids = [a["id"] for a in out["item"]["actions"]]
    assert "remove-locked" in ids and "add" in ids
    c.post("/api/gateway/connections/external_mcp/remove-locked")
    assert [r["name"] for r in st.values["hecate.mcp.servers"]] == ["notion"] and world["saved"]["HECATE_KEY_MCP_LOCKED"] == ""
    listed = str(c.get("/api/gateway/connections").json())
    assert "old-key" not in listed and "Bearer" not in listed



def _card(world, cid):
    return [i for i in world["c"].get("/api/gateway/connections").json()["items"] if i["id"] == cid][0]


def test_google_can_be_unlinked_and_every_form_can_be_cancelled(world):
    """2026-12-22 review: Google had no «Unlink»; «Change Google Cloud access» and Garmin's code had no way back."""
    c, g = world["c"], world["g"]
    g.s.update(client_set=True, linked=True)
    assert [a["id"] for a in _card(world, "google")["actions"]] == ["again", "client", "forget"]
    assert c.delete("/api/gateway/connections/google").json()["item"]["state"] == "not_connected"
    r = c.post("/api/gateway/connections/google/client").json()["item"]
    assert r["step"]["fields"] and [a["id"] for a in r["actions"]] == ["cancel"]
    assert c.post("/api/gateway/connections/google/cancel").json()["item"]["step"]["fields"] == []
    c.post("/api/gateway/connections/garmin", json={"values": {"email": "me@example.org", "password": "pw"}})
    assert [a["id"] for a in _card(world, "garmin")["actions"]] == ["cancel"]
    r = c.post("/api/gateway/connections/garmin/cancel").json()["item"]
    assert [f["name"] for f in r["step"]["fields"]] == ["email", "password"]


def test_google_link_again_shows_where_to_paste_the_code(world):
    """Linked, then «Link again» from the phone: the card must offer the paste field, not say «connected»."""
    g = world["g"]
    g.s.update(client_set=True, linked=True)
    r = world["c"].post("/api/gateway/connections/google/again").json()
    assert r["item"]["state"] == "waiting" and r["item"]["step"]["fields"][0]["name"] == "code"


def test_google_says_which_service_is_off_with_its_page(world):
    """2026-12-25: linked, but Gmail off in the project: the card says it, gives the page and looks again by itself."""
    g, c = world["g"], world["c"]
    g.s.update(client_set=True, linked=True, services_off={"mail": {"why": "api_off", "url": "https://console.cloud.google.com/x"}})
    card = _card(world, "google")
    assert card["state"] == "connected" and "Gmail" in card["detail"] and card["watch"]
    assert [x["url"] for x in card["links"]] == ["https://console.cloud.google.com/x"]
    result = c.post("/api/gateway/connections/google/test").json()["result"]
    assert result["ok"] is False and len(result["facts"]) == 3
    g.s["services_off"] = {}
    assert _card(world, "google")["links"] == [] and c.post("/api/gateway/connections/google/test").json()["result"]["ok"]


def test_a_failed_google_sign_in_goes_back_to_its_button(world):
    world["g"].s.update(client_set=True, public_redirect=True, failure="Google did not accept the sign-in.")
    card = _card(world, "google")
    assert card["state"] == "not_connected" and card["detail"] == "Google did not accept the sign-in." and card["step"]["submit"]
    # What to do when Google refuses the way back is told before its page opens: Google never comes back from there.
    assert card["step"]["help"]["copy"][0]["value"].startswith("https://") and card["step"]["help"]["copy"][0]["why"]


def test_a_saved_secret_shows_only_its_end(world):
    from hestia_common.secret_hint import saved_hint
    assert (saved_hint(""), saved_hint("short-password"), saved_hint("GOCSPX-abcdefghijklmnopqrst")) == ("", "•", "qrst")
    world["hub"].save_secrets({"google_client_id": "1-a.apps.googleusercontent.com", "google_client_secret": "GOCSPX-abcdefghijklmnopqrst"})
    world["g"].s.update(client_set=True)
    card = world["c"].post("/api/gateway/connections/google/client").json()["item"]
    secret = next(f for f in card["step"]["fields"] if f["name"] == "client_secret")
    assert secret["saved"] == "qrst" and "GOCSPX" not in str(card)


def test_google_says_why_in_words(world):
    world["g"].s.update(client_set=True, error="OAuth token refresh error: file: ('invalid_grant: Token has been revoked')")
    detail = _card(world, "google")["detail"]
    assert detail and "invalid_grant" not in detail and "OAuth" not in detail


def test_changing_the_outlook_app_drops_the_old_secret(world, monkeypatch):
    for k, v in (("CLIENT_ID", "11111111-aaaa"), ("TENANT", "common"), ("CLIENT_SECRET", "old")):
        monkeypatch.setenv(f"HECATE_KEY_OUTLOOK_{k}", v)
    world["hub"].register(connections.OutlookConnector(
        linked=lambda: True, initiate=lambda: {}, poll=lambda: {}, cancel=lambda: None, unlink=lambda: None,
        connections=world["hub"]))
    r = world["c"].post("/api/gateway/connections/outlook/client").json()["item"]
    assert r["step"]["fields"][0]["value"] == "11111111-aaaa" and [a["id"] for a in r["actions"]] == ["cancel"]
    world["c"].post("/api/gateway/connections/outlook", json={"values": {"client_id": "22222222-bbbb"}})
    assert world["saved"]["HECATE_KEY_OUTLOOK_CLIENT_SECRET"] == ""


def test_after_a_restart_the_file_wins_over_the_container(tmp_path, monkeypatch):
    """Docker keeps the variables a container was created with: a removed key or an emptied old line must not return."""
    env = tmp_path / ".env"
    env.write_text("HECATE_KEY_PHONE=new\nHECATE_KEY_MCP_X=\nHECATE_MCP_X_URL=\nHUB_API_URL=\n", encoding="utf-8")
    for k, v in (("HECATE_KEY_PHONE", "old"), ("HECATE_KEY_MCP_X", "gone"), ("HECATE_MCP_X_URL", "https://x/mcp"),
                 ("HUB_API_URL", "http://hub/api")):
        monkeypatch.setenv(k, v)
    Connections("hecate", "/api/gateway/", env_file=env, legacy=connections.OLD_LINES)
    assert os.environ["HECATE_KEY_PHONE"] == "new"
    assert "HECATE_KEY_MCP_X" not in os.environ and "HECATE_MCP_X_URL" not in os.environ
    assert os.environ["HUB_API_URL"] == "http://hub/api"             # infrastructure is not ours to touch


def test_a_pasted_bearer_is_cleaned_and_a_broken_key_is_explained():
    from hestia_common.connections import ConnectError, clean_key, send_keys
    assert clean_key(" Bearer abc ") == "abc"
    with pytest.raises(ConnectError):
        send_keys("hecate", {"HECATE_KEY_MCP_X": "two words"})       # refused here: no call is made


def test_the_servers_setting_can_hold_the_list_the_card_saves():
    """It was declared an object with a list as default: Themis refused every server, told as «not answering»."""
    from core import hecate_settings
    from hestia_common.settings_client import setting

    assert hecate_settings.settings._defs[hecate_settings.MCP_SERVERS]["type"] == "list"
    with pytest.raises(ValueError):
        setting("x.y", "X", "object", [])


def test_microsoft_refusals_are_told_in_words():
    from providers import outlook

    raw = "invalid_client AADSTS700038: 0000 is not a valid application identifier. Trace ID: 4c31 Correlation ID: ffe1"
    said = outlook.refusal(raw)
    assert "AADSTS" not in said and "Trace" not in said
    assert len({said, outlook.refusal("AADSTS90002: Tenant 'x' not found"), outlook.refusal("expired_token"), outlook.refusal("?")}) == 4
