"""Checks the page of the installation without installing (installer/server.py, on Linux, macOS and Windows; CI installer.yml).

A stand-in takes the place of install.sh / install.ps1 and tells the page the same words: internet missing, another Hestia
on, the base ready, the end. Run: python tools/release/page_check.py
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WINDOWS = os.name == "nt"
STORY = [("step", "check"), ("fix", "internet"), ("problem", "no internet")], [("fix", "stop_other"), ("problem", "another")], [
    ("step", "base"), ("ready", "http://localhost:19015/setup"), ("step", "modules"), ("note", "a note"), ("done", "http://localhost:19015/setup")]

STAND_IN = """import json, os, sys
page = os.environ["HESTIA_PAGE_DIR"]
with open(os.path.join(page, "asked"), "a") as f: f.write(json.dumps([sys.argv[1:], os.environ.get("HESTIA_STOP_OTHER", "")]) + "\\n")
if any(a.lower().strip("-") == "prepare" for a in sys.argv): sys.exit(0)
n = sum("repare" not in l for l in open(os.path.join(page, "asked"))) - 1
with open(os.path.join(page, "told"), "a") as f: f.writelines("\\t".join(x) + "\\n" for x in STORY[n])
sys.exit(0 if n == 2 else 1)
"""


def main() -> None:
    work = Path(tempfile.mkdtemp())
    page, home = work / "page", work / "home"
    shutil.copytree(ROOT / "installer", page)
    (page / "stand_in.py").write_text(f"STORY = {STORY!r}\n" + STAND_IN.replace("\\\\", "\\"))
    if WINDOWS:
        (page / "install.ps1").write_text(f'& "{sys.executable}" "{page / "stand_in.py"}" @args; exit $LASTEXITCODE')
    else:
        (page / "install.sh").write_text(f'exec "{sys.executable}" "{page / "stand_in.py"}" "$@"')
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = subprocess.Popen([sys.executable, str(page / "server.py"), f"--port={port}", f"--dir={home}", "--lang=it", "--role=", "--ram=16",
                               f"--os={'windows' if WINDOWS else 'linux'}", f"--state={work}",
                               f"--texts={ROOT / 'Hestia-Shared/hestia_common/locales/it/installer.tsv'}"])

    def ask(path, body=None, host="localhost", mine=True):
        headers = {"Host": host, **({"X-Hestia": "1"} if mine else {})}
        request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", None if body is None else json.dumps(body).encode(), headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, {}

    def wait(what, seconds=40):
        end = time.time() + seconds
        while time.time() < end:
            try:
                state = ask("/state")[1]
                if what(state):
                    return state
            except OSError:
                pass
            time.sleep(0.3)
        raise SystemExit(f"never arrived: {ask('/state')}")

    try:
        wait(lambda s: s.get("phase") == "ask")
        assert ask("/texts?lang=it")[1]["texts"].get("Next")
        assert ask("/state", host="evil.example")[0] == 403 and ask("/begin", {}, mine=False)[0] == 403
        assert ask("/folder", {"dir": str(ROOT / "docs")})[1]["dir_ok"] is False
        assert ask("/begin", {"kind": "new", "role": "satellite", "central": "a b", "code": "123456", "dir": str(home)})[0] == 422
        assert ask("/begin", {"kind": "new", "role": "all", "models": "none", "dir": str(home)})[0] == 200
        assert wait(lambda s: s["phase"] == "problem")["problem"]["fix"] == "internet"
        ask("/again", {"fix": "internet"})
        wait(lambda s: s["phase"] == "problem" and s["problem"]["fix"] == "stop_other")
        ask("/again", {"fix": "stop_other"})
        end = wait(lambda s: s["phase"] == "done")
        assert end["ready"] and end["notes"] == ["a note"] and end["progress"]["percent"] == 100
        asked = [json.loads(x) for x in (page / "asked").read_text().splitlines()]
        words = [a.lower().strip("-") for a in asked[-1][0]]
        assert words[words.index("models") + 1] == "none" and words[words.index("role") + 1] == "all" and asked[-1][1] == "1"
        assert not (page / "answers.json").exists()
        print("page_check: ok")
    finally:
        server.kill()


if __name__ == "__main__":
    main()
