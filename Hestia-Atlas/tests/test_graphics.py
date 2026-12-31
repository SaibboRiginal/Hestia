"""Who holds the graphics card: real names, the engine recognised by its port, no card = unknown."""
import pytest

from app import graphics

pytestmark = pytest.mark.unit


def _p(pid, parent, name, command="", title=""):
    return pid, {"pid": pid, "parent": parent, "name": name, "command": command, "title": title}


PROCESSES = dict([
    _p(10, 1, "explorer.exe"),
    _p(20, 10, "Engine App.exe"), _p(21, 20, "python.exe", 'python.exe "C:\\engine\\server.py"'), _p(22, 21, "engine-core.exe"),
    _p(30, 10, "steam.exe"), _p(31, 30, "game.exe", title="A Great Game"),
    _p(40, 10, "cmd.exe"), _p(41, 40, "python.exe", '"C:\\py\\python.exe" "C:\\AI\\ComfyUI\\main.py" --listen'),
    _p(50, 10, "Cutter.exe"), _p(51, 50, "ffmpeg.exe", "ffmpeg.exe -i a.mp4"),
])


@pytest.fixture
def card(monkeypatch):
    now = {"total_mb": 16000, "free_mb": 800, "processes": PROCESSES, "ports": {47832: 21},
           "memory": {22: 11000, 31: 3000, 51: 900, 41: 300}}
    monkeypatch.setattr(graphics, "_look", lambda: now)
    return now


@pytest.mark.parametrize("pid,name", [(31, "A Great Game"), (41, "ComfyUI"), (51, "Cutter"), (22, "engine-core")])
def test_the_name_is_the_one_a_person_knows(pid, name):
    assert graphics.name_of(PROCESSES, pid) == name


def test_the_engine_is_recognised_by_its_port(card):
    out = graphics.state(47832)
    assert out["known"] and out["engine_found"]
    assert [(p["name"], p["mb"], p["engine"]) for p in out["programs"]] == [
        ("engine-core", 11000, True), ("A Great Game", 3000, False), ("Cutter", 900, False), ("ComfyUI", 300, False)]
    assert not graphics.state(0)["engine_found"]


def test_the_family_stops_at_the_desktop():
    assert graphics.family(PROCESSES, 21) == {20, 21, 22}


def test_an_engine_outside_the_family():
    """Seen on a real PC: the port belongs to the window's server, the engine was started by a process that has ended."""
    def exe(pid, parent, name, path):
        return pid, {"pid": pid, "parent": parent, "name": name, "command": "", "title": "", "path": path}
    processes = dict([exe(1000, 9, "explorer.exe", "C:\\Windows\\explorer.exe"),
                      exe(1001, 1000, "bigmodel-desktop.exe", "C:\\Apps\\bigmodel-desktop.exe"), exe(1002, 1001, "node.exe", "C:\\Apps\\node.exe"),
                      exe(1003, 999, "python.exe", "C:\\py\\python.exe"), exe(1004, 1003, "core.exe", "C:\\x\\core.exe"),
                      exe(1005, 998, "worker.exe", "C:\\Users\\me\\Bigmodel\\engine\\worker.exe"),
                      exe(1006, 1000, "game.exe", "C:\\Games\\game.exe")])
    now = {"processes": processes, "ports": {47832: 1002, 5555: 1003, 7777: 1006}, "links": [(1002, 5555), (1006, 47832)]}
    assert graphics.engine(now, 47832) == {1001, 1002, 1003, 1004, 1005}      # who only asks it questions is not part of it
    assert graphics.engine(now, 1) == set()


def test_the_desktop_is_not_a_program(card):
    card["processes"] = {**PROCESSES, 60: {"pid": 60, "parent": 1, "name": "dwm.exe", "command": "", "title": ""}}
    card["memory"] = {**card["memory"], 60: 8988}
    assert "dwm" not in [p["name"] for p in graphics.state(47832)["programs"]]


def test_without_a_card_it_says_so(monkeypatch):
    def none():
        raise FileNotFoundError("nvidia-smi")
    monkeypatch.setattr(graphics, "_kept", (0.0, {}))
    monkeypatch.setattr(graphics, "_card", none)
    assert graphics.state()["known"] is False
