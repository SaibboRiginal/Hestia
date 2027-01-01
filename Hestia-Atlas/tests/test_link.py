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


def test_one_confirmation_opens_one_program_one_port_one_address(home, monkeypatch):
    asked = []
    monkeypatch.setattr(link.socket, "gethostbyname", lambda _name: "10.0.0.9")
    monkeypatch.setattr(host, "stop", lambda: True)
    monkeypatch.setattr(link, "old_shortcut", lambda: home / "old.lnk")
    monkeypatch.setattr(link, "start_with_windows", lambda: True)
    monkeypatch.setattr(link, "as_administrator", lambda command: asked.append(command) or True)
    assert link.set_up("c") is True and len(asked) == 1
    assert "remoteip=10.0.0.9" in asked[0] and f"localport={link.LAN_PORT}" in asked[0] and "program=" in asked[0]
    assert asked[0].index("delete rule") < asked[0].index("add rule")       # linked again: one rule, not two


def test_the_copy_of_python_can_still_make_an_environment():
    top = link.sys.base_prefix
    assert link.left_out(top, ["Lib", "Scripts", "Doc", "python.exe"]) == {"Scripts", "Doc"}
    assert link.left_out(f"{top}/Lib/venv", ["scripts", "__pycache__"]) == {"__pycache__"}


def test_the_file_of_the_page_brings_the_code_and_the_language(home, monkeypatch, capsys):
    monkeypatch.setattr(host, "WINDOWS", False)
    monkeypatch.setattr(host, "prepare", lambda _log: True)
    monkeypatch.setenv("HESTIA_LANG", "it")
    given = []
    monkeypatch.setattr(link, "join", lambda central, code: given.append(code) or {"central": central, "address": "10.0.0.2", "token": "t"})
    assert link.main(["c", "123456"]) == 0 and given == ["123456"]
    assert "Collegato" in capsys.readouterr().out


@pytest.mark.skipif(link.os.name != "nt", reason="Windows only")
def test_it_is_among_the_start_up_apps_and_leaves_no_trace(home, monkeypatch):
    import winreg
    monkeypatch.setattr(link, "RUN", r"Software\HestiaTest")
    monkeypatch.setattr(link, "program", lambda: home / "Hestia - Atlas.exe")
    monkeypatch.setattr(host, "stop", lambda: True)
    monkeypatch.setattr(link, "old_shortcut", lambda: home / "old.lnk")
    monkeypatch.setattr(link.subprocess, "Popen", lambda *_a, **_k: None)
    try:
        assert link.start_with_windows() is True
        assert link.remove() == 0
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, link.RUN) as key, pytest.raises(FileNotFoundError):
            winreg.QueryValueEx(key, link.NAME)
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, link.RUN)


def test_the_key_is_kept_only_for_the_owner_and_never_printed(home, monkeypatch, capsys):
    monkeypatch.setattr(host, "WINDOWS", False)
    monkeypatch.setattr(host, "prepare", lambda _log: True)
    monkeypatch.setattr("builtins.input", lambda _text: "123 456")
    monkeypatch.setattr(link, "join", lambda central, _code: {"central": central, "address": "10.0.0.2", "token": "secret-key"})
    assert link.main(["c"]) == 0 and link.saved()["token"] == "secret-key"
    assert "secret-key" not in capsys.readouterr().out + (home / "atlas.log").read_text()
    if link.os.name != "nt":
        assert (home / "link.json").stat().st_mode & 0o777 == 0o600


@pytest.mark.skipif(link.os.name != "nt", reason="Windows only")
def test_windows_other_accounts_cannot_read_the_key(tmp_path):
    file = tmp_path / "link.json"
    file.touch()
    link.only_mine(file)
    file.write_text("secret-key", encoding="utf-8")
    rights = link.subprocess.run(["icacls", str(file)], capture_output=True, text=True, errors="replace").stdout
    assert file.read_text(encoding="utf-8") == "secret-key" and rights.count(":(") == 1


@pytest.mark.skipif(link.os.name != "nt", reason="Windows only")
def test_a_refused_confirmation_is_asked_again(home, monkeypatch, capsys):
    monkeypatch.setattr(link, "RUN", r"Software\HestiaTest")
    monkeypatch.setattr(host, "stop", lambda: True)
    monkeypatch.setattr(link, "old_shortcut", lambda: home / "old.lnk")
    (home / "link.json").write_text(json.dumps({"central": "c", "address": "10.0.0.2", "token": "t"}))
    said = []
    monkeypatch.setattr(link, "as_administrator", lambda _command: said.append(1) or len(said) > 1)
    import winreg
    winreg.CreateKey(winreg.HKEY_CURRENT_USER, link.RUN).Close()
    try:
        assert link.remove() == 1 and link.saved()          # the rule is still there, and so is the way to know it
        assert link.remove() == 0 and len(said) == 2 and not link.saved()
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, link.RUN)
