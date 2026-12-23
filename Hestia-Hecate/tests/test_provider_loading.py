import os
from app.main import detect_gateway_providers


def _providers_index(rows: list[dict]) -> dict[str, dict]:
    return {str(row.get("provider")): row for row in rows}


def test_detect_gateway_providers_empty(monkeypatch):
    keys = [
        "GOOGLE_TOKEN_JSON",
        "GOOGLE_CREDENTIALS_JSON",
        "HECATE_KEY_GOOGLE_CLIENT_ID",
        "HECATE_KEY_GOOGLE_CLIENT_SECRET",
        "GOOGLE_REFRESH_TOKEN",
        "HECATE_KEY_OUTLOOK_CLIENT_ID",
        "HECATE_KEY_OUTLOOK_CLIENT_SECRET",
        "HECATE_KEY_OUTLOOK_TENANT",
        "OUTLOOK_REFRESH_TOKEN",
    ]
    for key in keys:
        monkeypatch.delenv(key, raising=False)

    providers = detect_gateway_providers()
    assert providers == []


def test_detect_gateway_providers_configured_google(monkeypatch):
    monkeypatch.setenv("HECATE_KEY_GOOGLE_CLIENT_ID", "x")
    monkeypatch.setenv("HECATE_KEY_GOOGLE_CLIENT_SECRET", "y")
    monkeypatch.setattr("providers.google.has_stored_token", lambda: True)

    providers = _providers_index(detect_gateway_providers())
    assert "google" in providers
    assert providers["google"]["configured"] is True
    assert providers["google"]["auth_status"] == "configured"


def test_old_env_token_moves_into_the_token_file(monkeypatch, tmp_path):
    """2026-12-22: a refresh token written by hand in .env becomes data/google_token.json, then is not read again."""
    from providers import google as gp
    monkeypatch.setattr(gp, "_TOKEN_FILE", tmp_path / "google_token.json")
    monkeypatch.setenv(
        "GOOGLE_TOKEN_JSON",
        '{"token":"x","refresh_token":"y","client_id":"z","client_secret":"w"}',
    )
    assert gp.adopt_env_token() is True
    assert "GOOGLE_TOKEN_JSON" not in os.environ and gp.has_stored_token()
    monkeypatch.setenv("GOOGLE_REFRESH_TOKEN", "other")
    assert gp.adopt_env_token() is False          # a token file is already there: it wins
    import json as _json
    assert _json.loads((tmp_path / "google_token.json").read_text())["refresh_token"] == "y"

    providers = _providers_index(detect_gateway_providers())
    assert "google" in providers
    assert providers["google"]["configured"] is True
    assert providers["google"]["auth_status"] == "configured"


def test_old_google_lines_saved_as_key_then_emptied(monkeypatch):
    """The service account written by hand becomes HECATE_KEY_GOOGLE_SERVICE_ACCOUNT; every old line is emptied."""
    import app.main as m
    calls = {}
    monkeypatch.setenv("GOOGLE_CREDENTIALS_JSON", '{"type": "service_account"}')
    monkeypatch.delenv("HECATE_KEY_GOOGLE_SERVICE_ACCOUNT", raising=False)
    monkeypatch.setattr(m, "_GOOGLE_OLD_ENV", ["GOOGLE_REFRESH_TOKEN", "GOOGLE_CREDENTIALS_JSON"])
    monkeypatch.setattr(m.connections.hub, "save_secret", lambda n, v: calls.setdefault("saved", (n, v)))
    monkeypatch.setattr(m.connections.hub, "clear_legacy", lambda envs: calls.setdefault("cleared", envs))
    m._adopt_old_google_lines()
    assert calls["saved"][0] == "google_service_account"
    assert calls["cleared"] == ["GOOGLE_REFRESH_TOKEN", "GOOGLE_CREDENTIALS_JSON"] and m._GOOGLE_OLD_ENV == []
    assert "GOOGLE_CREDENTIALS_JSON" not in os.environ


def test_a_token_that_cannot_be_written_keeps_its_old_line(monkeypatch, tmp_path):
    """data/ not writable: the refresh token exists only in .env, so that line must not be emptied."""
    import app.main as m
    from providers import google as gp
    blocked = tmp_path / "file"
    blocked.write_text("x")
    monkeypatch.setattr(gp, "_TOKEN_FILE", blocked / "google_token.json")
    monkeypatch.setattr(gp, "token_move_failed", False)
    monkeypatch.setenv("GOOGLE_REFRESH_TOKEN", "rt")
    assert gp.adopt_env_token() is False
    cleared = []
    monkeypatch.setattr(m._google_provider, "token_move_failed", gp.token_move_failed)
    monkeypatch.setattr(m, "_GOOGLE_OLD_ENV", ["GOOGLE_REFRESH_TOKEN"])
    monkeypatch.setattr(m.connections.hub, "clear_legacy", cleared.append)
    m._adopt_old_google_lines()
    assert cleared == []


def test_changes_between_a_timed_and_an_all_day_event():
    """Moving an all-day event used to send it as a timed one (docs/work/2026-12-22-pages-redesign §3.3)."""
    from providers.google import _build_google_patch_body
    from providers.outlook import _build_outlook_patch_body, _outlook_item_to_record
    days = {"start_datetime": "2027-03-10", "end_datetime": "2027-03-11", "all_day": True}
    assert _build_google_patch_body(days, {})["start"] == {"date": "2027-03-10", "dateTime": None, "timeZone": None}
    hour = _build_google_patch_body({"start_datetime": "2027-03-10T09:00:00+01:00", "timezone": "Europe/Rome"}, {"start": {"date": "2027-03-10"}})
    assert hour["start"] == {"dateTime": "2027-03-10T09:00:00+01:00", "timeZone": "Europe/Rome", "date": None}
    assert _build_outlook_patch_body(days)["isAllDay"] is True
    row = {"id": "1", "isAllDay": True, "start": {"dateTime": "2027-03-10T00:00:00.0000000", "timeZone": "UTC"}, "end": {}}
    assert _outlook_item_to_record(row).start_datetime == "2027-03-10"
    assert _outlook_item_to_record({**row, "isAllDay": False}).start_datetime.endswith("Z")


def test_refreshed_token_is_stored_without_the_client_secret(monkeypatch, tmp_path):
    """The secret has one place, the card's key; a token file that is the only one to hold it is left alone."""
    import json as _json
    import providers.google as gp

    class Creds:
        valid, expiry, token, refresh_token, client_id, token_uri, scopes = False, None, "new", "r", "cid", "https://t", ["s"]

        def refresh(self, _request):
            pass

    monkeypatch.setattr(gp, "_TOKEN_FILE", tmp_path / "google_token.json")
    monkeypatch.setattr(gp.Credentials, "from_authorized_user_info", lambda data, scopes: Creds())
    for key, expected in (("card-secret", None), ("", "file-secret")):
        monkeypatch.setenv("HECATE_KEY_GOOGLE_CLIENT_ID", "cid" if key else "")
        monkeypatch.setenv("HECATE_KEY_GOOGLE_CLIENT_SECRET", key)
        (tmp_path / "google_token.json").write_text(
            '{"refresh_token": "r", "client_id": "cid", "client_secret": "file-secret"}')
        creds, error = gp.load_google_credentials()
        stored = _json.loads((tmp_path / "google_token.json").read_text())
        assert creds and not error and stored.get("token") == ("new" if key else None) and stored.get("client_secret") == expected
