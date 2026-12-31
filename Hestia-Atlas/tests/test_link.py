"""Atlas alone linked to a central home (docs/work/2026-12-31-all-listing-data, step 4)."""
from __future__ import annotations

import io
import json

import pytest

import host
import link

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(host, "DATA", tmp_path)
    return tmp_path


def test_not_linked_nothing_changes():
    assert link.atlas_env() == {} and link.start_relay(io.StringIO()) is None


def test_linked_the_open_door_stays_on_this_computer(home):
    (home / "link.json").write_text(json.dumps({"central": "c", "address": "10.0.0.2", "token": "t"}))
    env = link.relay_env(link.saved())
    assert env["HUB_LOCAL_ADDRESS"] == "127.0.0.1" and env["HUB_UPSTREAM_URL"] == "http://c:19031/api"
    assert {"19001", "19031"}.isdisjoint({env["HUB_PORT"], env["HUB_LAN_PORT"]})      # a whole Hestia uses those
    assert link.atlas_env()["HUB_API_URL"] == f"http://127.0.0.1:{env['HUB_PORT']}/api"


def test_the_firewall_opens_one_program_one_port_one_address(monkeypatch):
    asked = []
    monkeypatch.setattr(link.socket, "gethostbyname", lambda _name: "10.0.0.9")
    monkeypatch.setattr(link.subprocess, "run", lambda cmd, **_kw: asked.append(cmd[-1]) or type("R", (), {"returncode": 1})())
    assert link.open_door("c") is False
    assert "remoteip=10.0.0.9" in asked[0] and f"localport={link.LAN_PORT}" in asked[0] and "program=" in asked[0]


def test_the_key_is_kept_only_for_the_owner_and_never_printed(home, monkeypatch, capsys):
    monkeypatch.setattr(host, "WINDOWS", False)
    monkeypatch.setattr(host, "prepare", lambda _log: True)
    monkeypatch.setattr("builtins.input", lambda _text: "123 456")
    monkeypatch.setattr(link, "join", lambda central, _code: {"central": central, "address": "10.0.0.2", "token": "secret-key"})
    assert link.main(["c"]) == 0 and link.saved()["token"] == "secret-key"
    assert "secret-key" not in capsys.readouterr().out + (home / "atlas.log").read_text()
    if link.os.name != "nt":
        assert (home / "link.json").stat().st_mode & 0o777 == 0o600
