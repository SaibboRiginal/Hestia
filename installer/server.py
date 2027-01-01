"""The page of the installation, served before Docker exists (docs/work/2027-01-01-everything-from-the-page §3.2).

install.sh starts it on Linux and macOS (installer/server.ps1 does the same on Windows). It asks the questions, runs the
same install.sh again with the answers, and shows what that run tells: one line «<what><TAB><value>» at a time in the
file ``told``. Only Python's own library: nothing is installed yet.

Who may use it: this computer, or a device of the home network that types the code shown in the terminal.
"""
from __future__ import annotations

import argparse
import hmac
import ipaddress
import json
import os
import platform
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from http import cookies
import socketserver
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAW = os.environ.get("HESTIA_RAW_URL", "https://raw.githubusercontent.com/SaibboRiginal/Hestia/main")
STEPS = ("check", "tools", "models", "code", "base", "modules", "finish")
WEIGHTS = {"check": 2, "tools": 13, "models": 10, "code": 5, "base": 35, "modules": 30, "finish": 5}
NEED_GB = {"all": 20, "central": 14, "satellite": 14, "update": 8}        # the same numbers install.sh checks
AGAIN = (20, 60, 120, 300)          # seconds before trying again by itself, when only internet is missing
MAX_BODY = 8192
NAMES = {"it": "Italiano", "en": "English"}


def clean_address(text: str) -> str:
    """The address of another Hestia: a name or a number, with the port if there is one."""
    text = re.sub(r"^https?://", "", text.strip()).rstrip("/")
    return text if re.fullmatch(r"[A-Za-z0-9.-]{1,120}(:\d{1,5})?", text) else ""


class Texts:
    """The installer's own catalog: «English<TAB>translation» (Hestia-Shared/hestia_common/locales/<code>/installer.tsv)."""

    def __init__(self, lang: str, file: str):
        self.known: dict[str, dict[str, str]] = {"en": {}}
        if file and Path(file).is_file():
            self.known[lang] = self.read(Path(file).read_text(encoding="utf-8"))

    @staticmethod
    def read(text: str) -> dict[str, str]:
        return dict(line.split("\t", 1) for line in text.splitlines() if "\t" in line)

    def of(self, lang: str) -> dict[str, str]:
        if lang in self.known or lang not in NAMES:
            return self.known.get(lang, {})
        try:
            with urllib.request.urlopen(f"{RAW}/Hestia-Shared/hestia_common/locales/{lang}/installer.tsv", timeout=10) as r:
                self.known[lang] = self.read(r.read().decode("utf-8"))
        except OSError:
            return {}                   # no network yet: English, and it is asked again next time
        return self.known[lang]


class Install:
    """The run in the background: what it was asked, what it says, what stopped it."""

    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.lock = threading.RLock()
        self.saved = HERE / "answers.json"
        self.told = HERE / "told"
        self.phase = "ask"              # ask · working · problem · done
        self.lang = args.lang if args.lang in NAMES else "en"
        self.answers: dict = {}
        self.step = ""
        self.ready = self.prepared = self.preparing = self.seen_done = False
        self.problem: dict = {}
        self.notes: list[str] = []
        self.site = ""
        self.tries = 0
        self.again_at = 0.0
        self.started = time.time()
        self.step_since = time.time()
        self.child: subprocess.Popen | None = None
        try:
            kept = json.loads(self.saved.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kept = {}
        self.lang = kept.get("lang", self.lang) if kept else self.lang
        if kept.get("answers"):         # closed or switched off halfway: it goes on with the same answers
            self.answers = kept["answers"]
            self.run()
        else:
            self.prepare()

    # ── what this computer is ────────────────────────────────────────────
    def facts(self) -> dict:
        folder = self.answers.get("dir") or self.args.dir
        ram = int(self.args.ram or 0)
        try:
            ram = ram or round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3 + 0.3)
        except (ValueError, OSError, AttributeError):
            pass
        model = ""
        try:
            model = Path("/proc/device-tree/model").read_text().strip("\0 \n")
        except OSError:
            pass
        small = bool(model) or 0 < ram <= 4
        return {"os": self.args.os, "ram": ram, "gpu": self.args.gpu == "yes", "board": model.split(" Rev")[0],
                "name": platform.node().split(".")[0], "small": small, "role": self.args.role, "central": self.args.central,
                "code": self.args.code, "languages": NAMES, **self.folder(folder)}

    def folder(self, text: str) -> dict:
        path = Path(text).expanduser()
        if not path.is_absolute() or any(ord(c) < 32 for c in text):
            return {"dir": text, "dir_ok": False, "free": 0, "existing": False, "need": NEED_GB}
        there = path
        while not there.is_dir() and there != there.parent:
            there = there.parent
        existing = (path / "docker-compose.global.yml").is_file() and (path / ".hestia-install").is_dir()
        taken = path.is_dir() and not existing and not (path / "docker-compose.global.yml").is_file() and any(path.iterdir())
        return {"dir": str(path), "dir_ok": os.access(there, os.W_OK) and not taken, "taken": taken,
                "free": shutil.disk_usage(there).free // 1024 ** 3, "existing": existing, "need": NEED_GB}

    # ── the run ──────────────────────────────────────────────────────────
    def start(self, options: list[str], extra: dict[str, str] | None = None) -> None:
        self.told.write_text("", encoding="utf-8")
        env = {**os.environ, "HESTIA_PAGE_DIR": str(HERE), "HESTIA_LANG": self.lang, **(extra or {})}
        if self.args.os == "windows":       # the same options, as install.ps1 writes them
            names = {"--join": "-Join", "--prepare": "-Prepare", "--uninstall": "-Uninstall", "--purge": "-Purge"}
            command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HERE / "install.ps1"), "-NoBrowser",
                       "-Lang", self.lang, *(names.get(o, "-" + o[2:].capitalize()) if o.startswith("--") else o for o in options)]
        else:
            command = ["bash", str(HERE / "install.sh"), "--no-browser", "--lang", self.lang, *options]
        log = open(HERE / "run.log", "a", encoding="utf-8")
        self.child = subprocess.Popen(command, cwd=Path.home(), stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env,
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        log.close()
        threading.Thread(target=self.follow, args=(self.child,), daemon=True).start()

    def prepare(self) -> None:
        """Docker and git are needed whatever the answers are: they arrive while the person answers."""
        self.preparing = True
        self.start(["--prepare", "--dir", self.args.dir])

    def begin(self, answers: dict) -> str:
        """Checks the answers and starts. Returns what is wrong, or nothing."""
        kind = answers.get("kind")
        folder = self.folder(str(answers.get("dir") or self.args.dir))
        if not folder["dir_ok"] and not folder["existing"]:
            return "folder"
        clean = {"dir": folder["dir"]}
        if kind in ("update", "erase"):
            if not folder["existing"] or (kind == "erase" and answers.get("sure") is not True):
                return "sure"
            clean["kind"] = kind
        if kind != "update":
            role = answers.get("role")
            if role not in ("all", "central", "satellite"):
                return "role"
            clean["role"] = role
            if role == "satellite":
                clean["central"] = clean_address(str(answers.get("central") or ""))
                clean["code"] = re.sub(r"\D", "", str(answers.get("code") or ""))[:12]
                if not clean["central"]:
                    return "central"
                if len(clean["code"]) < 4:
                    return "code"
            elif answers.get("models") in ("none", "local"):
                clean["models"] = answers["models"]
        with self.lock:
            self.answers = clean
            self.keep()
        self.run()
        return ""

    def keep(self) -> None:
        self.saved.write_text(json.dumps({"lang": self.lang, "answers": self.answers}), encoding="utf-8")
        self.saved.chmod(0o600)

    def run(self, fix: str = "") -> None:
        threading.Thread(target=self._run, args=(fix,), daemon=True).start()

    def _run(self, fix: str) -> None:
        with self.lock:
            if self.phase in ("working", "done"):
                return
            self.phase, self.problem, self.again_at = "working", {}, 0.0
            waiting = self.child if self.preparing else None
        if waiting:
            waiting.wait()              # the same programs must not be installed twice at once
            self.preparing = False
        if fix == "restart" and self.args.os == "windows":
            subprocess.Popen(["shutdown", "/r", "/t", "5"])     # afterwards Windows launches it again, with the same answers
            return
        a, extra = self.answers, {"HESTIA_STOP_OTHER": "1"} if fix == "stop_other" else {}
        if a.get("kind") == "erase" and not a.get("erased"):
            self.start(["--uninstall", "--purge", "--dir", a["dir"]], {"HESTIA_ERASE": "1"})
            if self.child.wait() != 0:
                return
            a["erased"] = True
            self.keep()
        options = ["--dir", a["dir"]]
        for name, option in (("role", "--role"), ("central", "--central"), ("code", "--join"), ("models", "--models")):
            if a.get(name):
                options += [option, a[name]]
        if self.args.test:
            options += ["--test", self.args.test]
        elif self.args.channel and a.get("kind") != "update":
            options += ["--channel", {"news": "latest"}.get(self.args.channel, self.args.channel)]
        self.start(options, extra)

    def follow(self, child: subprocess.Popen) -> None:
        """Reads what the run tells until it ends."""
        said: dict[str, str] = {}
        with open(self.told, encoding="utf-8-sig", errors="replace") as lines:
            while True:
                ended = child.poll() is not None
                while line := lines.readline():
                    what, _, value = line.rstrip("\n").partition("\t")
                    said[what] = value
                    with self.lock:
                        if what == "step" and value in STEPS and STEPS.index(value) >= (STEPS.index(self.step) if self.step else 0):
                            if value != self.step:
                                self.step, self.step_since = value, time.time()
                        elif what == "ready":
                            self.ready, self.site = True, value
                        elif what == "prepared":
                            self.prepared = True
                        elif what == "note":
                            self.notes.append(value)
                        elif what == "done":
                            self.phase, self.site = "done", value
                            self.saved.unlink(missing_ok=True)
                if ended:
                    break
                time.sleep(0.4)
        with self.lock:
            if child is not self.child or self.phase == "done" or child.returncode == 0:      # 0 without «done»: only a part
                return
            # What went wrong while only preparing is told when the answers are in: the real run meets it again.
            if self.preparing:
                return
            self.phase = "problem"
            fix = said.get("fix", "")
            self.problem = {"text": said.get("problem") or "", "fix": fix, "log": str(Path(self.args.state) / "install.log")}
            if fix == "internet":
                wait = AGAIN[min(self.tries, len(AGAIN) - 1)]
                self.tries += 1
                self.again_at = time.time() + wait
                threading.Timer(wait, self.try_again, args=(self.again_at,)).start()

    def try_again(self, when: float) -> None:
        if self.phase == "problem" and self.again_at == when:
            self.run()

    def change(self) -> None:
        """Back to the questions: nothing of what has arrived is lost."""
        with self.lock:
            if self.phase == "problem":
                self.phase, self.problem, self.again_at, self.answers = "ask", {}, 0.0, {}
                self.saved.unlink(missing_ok=True)

    # ── how far it is ────────────────────────────────────────────────────
    def pulled(self) -> dict:
        """The download of the modules: compose says every layer (install.sh, pull_with_progress)."""
        try:
            lines = (Path(self.args.state) / "pull").read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return {}
        unit = {"": 1e-6, "k": 0.001, "K": 0.001, "M": 1.0, "G": 1000.0}
        got, full, done, total = {}, {}, 0, 0
        for line in lines:
            if line.startswith("count "):
                done, total = (int(x) for x in line.split()[1:3])
                continue
            layer = line.split()[0] if line.split() else ""
            sizes = re.findall(r"([0-9.]+)([kKMG]?)B", line)
            if sizes:
                got[layer] = float(sizes[0][0]) * unit[sizes[0][1]]
                if len(sizes) > 1:
                    full[layer] = float(sizes[1][0]) * unit[sizes[1][1]]
        return {"done": done, "total": total, "mb": round(sum(got.values())), "of_mb": round(sum(full.values()))}

    def progress(self) -> dict:
        step, pull = self.step or "check", self.pulled()
        before = sum(WEIGHTS[s] for s in STEPS[:STEPS.index(step)])
        inside = 0.0
        left = None
        if pull.get("total"):
            inside = pull["done"] / pull["total"]
            if pull.get("of_mb"):
                inside = max(inside, min(0.97, pull["mb"] / pull["of_mb"]) * 0.9 * (pull["done"] + 1) / (pull["total"] + 1))
            spent = time.time() - self.step_since
            if inside > 0.08 and spent > 20:
                left = round(spent / inside * (1 - inside))
        else:
            inside = min(0.9, (time.time() - self.step_since) / 240)        # no numbers: it still moves, never to the end
        return {"step": step, "percent": 100 if self.phase == "done" else round(before + WEIGHTS[step] * inside, 1),
                "left": left, **pull}

    def state(self) -> dict:
        with self.lock:
            if self.phase == "done":
                self.seen_done = True
            return {"phase": self.phase, "lang": self.lang, "answers": {k: v for k, v in self.answers.items() if k != "code"},
                    "ready": self.ready, "site": self.site, "problem": self.problem, "notes": self.notes,
                    "again_in": max(0, round(self.again_at - time.time())) if self.again_at else 0, "progress": self.progress()}


class Door:
    """This computer enters; a device of the home types the code of the terminal (ten wrong ones close it)."""

    def __init__(self):
        self.code = f"{secrets.randbelow(10 ** 6):06d}"
        self.key = secrets.token_urlsafe(24)
        self.wrong = 0

    def enter(self, code: str) -> bool:
        if self.wrong >= 10:
            return False
        if hmac.compare_digest(code.encode(), self.code.encode()):
            return True
        self.wrong += 1
        return False


def handler(install: Install, door: Door, texts: Texts):
    class Page(BaseHTTPRequestHandler):
        server_version, sys_version = "Hestia", ""

        def log_message(self, *args):
            pass

        def own_name(self) -> bool:
            """A page of the internet whose name leads here is not this page: only numbers and names of home."""
            host = re.sub(r":\d+$", "", self.headers.get("Host", "")).strip("[]").lower()
            try:
                return ipaddress.ip_address(host) is not None
            except ValueError:
                return "." not in host or host.endswith((".local", ".lan", ".home", ".internal"))

        def allowed(self) -> bool:
            if ipaddress.ip_address(self.client_address[0]).is_loopback:
                return True
            jar = cookies.SimpleCookie(self.headers.get("Cookie", ""))
            return "hestia_install" in jar and hmac.compare_digest(jar["hestia_install"].value.encode(), door.key.encode())

        def reply(self, body, status: int = 200, kind: str = "application/json", cookie: str = "") -> None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
            if cookie:
                self.send_header("Set-Cookie", f"hestia_install={cookie}; Path=/; HttpOnly; SameSite=Strict")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path, _, query = self.path.partition("?")
            if not self.own_name():
                return self.reply({}, 403)
            if path == "/":
                return self.reply((HERE / "page.html").read_bytes(), kind="text/html")
            if path == "/texts":
                lang = query.removeprefix("lang=") or install.lang
                return self.reply({"lang": lang if lang in NAMES else "en", "texts": texts.of(lang)})
            if not self.allowed():
                return self.reply({"code": door.wrong < 10}, 401)
            if path == "/state":
                return self.reply(install.state())
            if path == "/facts":
                return self.reply(install.facts())
            self.reply({}, 404)

        def do_POST(self):
            # The header makes a page of another site ask first, and nobody here says yes.
            if not self.own_name() or self.headers.get("X-Hestia") != "1":
                return self.reply({}, 403)
            try:
                size = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(size) or b"{}") if 0 <= size <= MAX_BODY else None
            except ValueError:
                body = None
            if not isinstance(body, dict):
                return self.reply({}, 400)
            if self.path == "/enter":
                if door.enter(str(body.get("code") or "")):
                    return self.reply({"ok": True}, cookie=door.key)
                return self.reply({"code": door.wrong < 10}, 401)
            if not self.allowed():
                return self.reply({}, 401)
            if self.path == "/language" and body.get("lang") in NAMES:
                install.lang = body["lang"]
            elif self.path == "/folder":
                return self.reply(install.folder(str(body.get("dir") or "")))
            elif self.path == "/begin" and install.phase == "ask":
                wrong = install.begin(body)
                return self.reply({"wrong": wrong} if wrong else {"ok": True}, 422 if wrong else 200)
            elif self.path == "/again" and install.phase == "problem":
                install.run(str(body.get("fix") or ""))
            elif self.path == "/change":
                install.change()
            else:
                return self.reply({}, 404)
            self.reply({"ok": True})

    return Page


class Server(ThreadingHTTPServer):
    def server_bind(self) -> None:
        """Without Python's look up of this computer's name, never used here: on a Mac it can take half a minute."""
        socketserver.TCPServer.server_bind(self)


def main() -> int:
    for out in (sys.stdout, sys.stderr):
        out.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser()
    for name in ("port", "dir", "lang", "os", "lan", "open", "gpu", "texts", "channel", "test", "state", "ram", "role", "central", "code"):
        p.add_argument(f"--{name}", default="")
    args = p.parse_args()
    texts, door = Texts(args.lang, args.texts), Door()
    words = texts.of(args.lang)

    def t(english: str, *values) -> str:
        out = words.get(english, english)
        for i, v in enumerate(values):
            out = out.replace(f"{{{i}}}", str(v))
        return out

    def say(line: str) -> None:
        print(f"\033[1;33m[Hestia]\033[0m {line}", flush=True)

    socket.setdefaulttimeout(30)
    try:
        server = Server(("0.0.0.0", int(args.port)), BaseHTTPRequestHandler)
    except OSError as error:
        print(error, file=sys.stderr)
        return 1
    server.daemon_threads = True
    install = Install(args)
    server.RequestHandlerClass = handler(install, door, texts)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    here = f"http://localhost:{args.port}"
    if args.open == "windows":
        os.startfile(here)
        say(t("Everything goes on in the page that has just opened: {0}", here))
    elif args.open:
        subprocess.Popen([args.open, here], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        say(t("Everything goes on in the page that has just opened: {0}", here))
    else:
        say(t("Everything goes on in a page. Open it in the browser of this computer: {0}", here))
    if args.lan:
        say(t("From another device at home: {0} and the code {1}", f"http://{args.lan}:{args.port}", door.code))

    def stop(*_):
        if install.child and install.child.poll() is None:
            install.child.terminate()
        raise SystemExit(2)

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    told = False
    ended = 0.0
    while True:                     # the page reads the end before this closes; nobody looking = ten minutes
        time.sleep(1)
        if install.phase == "done":
            ended = ended or time.time()
            if not told:
                say(t("Hestia is ready: {0}", install.site or here))
                told = True
            if (install.seen_done and time.time() - ended > 30) or time.time() - ended > 600:
                return 0


if __name__ == "__main__":
    sys.exit(main())
