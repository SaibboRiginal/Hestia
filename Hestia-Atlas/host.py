"""Keep Atlas running on the owner's computer, without any window (Marko 2026-12-31) (dossier docs/work/2026-12-23-web-search-own-browser).

Atlas works outside Docker because it opens the owner's Edge. This file needs only Python itself: it prepares the
module's own environment (``.venv``, again when ``requirements.txt`` changes), starts it and starts it again if it
stops. The installer puts it among the programs that open with Windows, run by ``pythonw`` (no console): not a Windows
service, because services have no desktop and could not open the owner's Edge. It is listed by name in Windows' startup
apps, and it writes what it does in ``data/atlas.log``. ``run_host.bat`` / ``run_host.sh`` run it by hand, in a window.

    python host.py            prepare and keep running (does nothing when it is already running)
    python host.py --prepare  only prepare the environment
    python host.py --stop     ask the running one to stop and wait for it
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
WINDOWS = os.name == "nt"
PORT = int(os.getenv("FETCH_PORT") or 19030)
# On Windows, Docker Desktop reaches a program that listens only on this computer: Atlas opens any address it is given,
# so it is not offered to the home network. On Linux the containers come in from Docker's own network.
LISTEN = os.getenv("FETCH_HOST") or ("127.0.0.1" if WINDOWS else "0.0.0.0")
MAX_LOG = 2_000_000


def hidden() -> dict:
    """What a child needs when this program has no console (``pythonw``): without it Windows opens one for each child.
    With a console the children share it, so closing that window stops them too."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS and not sys.__stdout__ else {}


def venv_python() -> Path:
    return ROOT / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def log_file():
    DATA.mkdir(exist_ok=True)
    path = DATA / "atlas.log"
    if path.exists() and path.stat().st_size > MAX_LOG:
        path.replace(DATA / "atlas.old.log")
    return open(path, "a", encoding="utf-8", buffering=1)


def prepare(log) -> bool:
    """The module's environment, made once and refreshed when its requirements change."""
    wanted = hashlib.sha256((ROOT / "requirements.txt").read_bytes()).hexdigest()
    mark = ROOT / ".venv" / "requirements.sha256"
    if venv_python().exists() and mark.exists() and mark.read_text().strip() == wanted:
        return True
    log.write("event=atlas_host_prepare\n")
    steps = [[str(venv_python()), "-m", "pip", "install", "--disable-pip-version-check", "-r", "requirements.txt"]]
    if not venv_python().exists():
        steps.insert(0, [sys.executable, "-m", "venv", ".venv"])
    for step in steps:
        if subprocess.run(step, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                          **hidden()).returncode:
            log.write(f"[🔄] event=atlas_host_prepare_failed step={step[2]}\n")
            return False
    mark.write_text(wanted)
    return True


def take_lock():
    """An open file only one running host can hold; None = another one is running."""
    DATA.mkdir(exist_ok=True)
    handle = open(DATA / "host.lock", "a+")
    try:
        if WINDOWS:
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def stop(wait_seconds: int = 30) -> bool:
    lock = take_lock()
    if lock:
        lock.close()
        return True
    (DATA / "stop").touch()
    for _ in range(wait_seconds):
        time.sleep(1)
        lock = take_lock()
        if lock:
            lock.close()
            return True
    return False


def keep_running(log) -> int:
    import link
    lock = take_lock()
    if not lock:
        return 0
    if sys.__stdout__:
        if WINDOWS:
            os.system("title Hestia - Atlas")
        print(f"Hestia - Atlas: web search and page reading. Close this window to stop it. Log: {DATA / 'atlas.log'}", flush=True)
    asked = DATA / "stop"
    asked.unlink(missing_ok=True)
    delay = 5
    try:
        while not prepare(log):     # no network at the first start: it tries again by itself
            if _pause(delay, asked):
                return 0
            delay = min(delay * 2, 300)
        delay = 5
        while True:
            started = time.time()
            relay = link.start_relay(log)       # None on a computer that is not linked by ``link.py``
            child = _start_atlas(log)
            running = [p for p in (child, relay) if p]
            try:
                while all(p.poll() is None for p in running) and not asked.exists():
                    time.sleep(1)
            finally:
                for p in running:
                    if p.poll() is None:
                        p.terminate()
                        p.wait(timeout=20)
            if asked.exists():
                return 0
            delay = 5 if time.time() - started > 60 else min(delay * 2, 300)
            log.write(f"[🔄] event=atlas_host_restart code={child.returncode} next_in={delay}s\n")
            if _pause(delay, asked):
                return 0
    except KeyboardInterrupt:
        return 0
    finally:
        asked.unlink(missing_ok=True)
        lock.close()


def _start_atlas(log):
    import link
    return subprocess.Popen(
        [str(venv_python()), "-m", "uvicorn", "app.main:app", "--host", LISTEN, "--port", str(PORT)],
        cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        env={**os.environ, "PYTHONUTF8": "1", **link.atlas_env()}, **hidden())


def _pause(seconds: int, asked: Path) -> bool:
    for _ in range(seconds):
        if asked.exists():
            return True
        time.sleep(1)
    return False


def main(argv: list[str]) -> int:
    if "--stop" in argv:
        return 0 if stop() else 1
    with log_file() as log:
        if "--prepare" in argv:
            return 0 if prepare(log) else 1
        if not sys.stderr:                  # no console: an error of this program goes to the log, not nowhere
            sys.stderr = log
        return keep_running(log)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
