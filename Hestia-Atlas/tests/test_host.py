"""The program that keeps Atlas running: one at a time, stopped on request."""
from __future__ import annotations

import io
import sys
import threading
import time

import pytest

import host

pytestmark = pytest.mark.unit


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(host, "ROOT", tmp_path)
    monkeypatch.setattr(host, "DATA", tmp_path / "data")
    monkeypatch.setattr(host, "prepare", lambda log: True)
    return tmp_path


def test_a_second_host_leaves_the_first_alone_and_stop_ends_it(home, monkeypatch):
    real, started = host.subprocess.Popen, []

    def popen(cmd, **kw):
        started.append(cmd)
        return real([sys.executable, "-c", "import time; time.sleep(60)"], creationflags=0)
    monkeypatch.setattr(host.subprocess, "Popen", popen)
    first = threading.Thread(target=host.keep_running, args=(io.StringIO(),))
    first.start()
    time.sleep(1)
    assert host.keep_running(io.StringIO()) == 0 and len(started) == 1
    assert host.stop() and not (home / "data" / "stop").exists()
    first.join(5)
    assert not first.is_alive()


def test_stop_without_a_running_host_is_fine(home):
    assert host.stop(1) and not (home / "data" / "stop").exists()


def test_atlas_starts_from_the_folder_without_anything_installed():
    """It stopped at once with «No module named hestia_common»: the path was set after the first import that needs it."""
    import subprocess
    from pathlib import Path
    root = Path(host.__file__).resolve().parent
    out = subprocess.run([sys.executable, "-c", "import app.main"], cwd=root, capture_output=True, text=True, timeout=60,
                         env={k: v for k, v in __import__("os").environ.items() if k != "PYTHONPATH"})
    assert out.returncode == 0, out.stderr[-400:]
