"""The built site with made-up answers: no Docker, no services, ready in a second.

    cd Hestia-WebUI/frontend && npx ng build
    python tools/webui_bench/server.py            # http://127.0.0.1:8123

What a page asks and nobody here knows is answered with an empty object, as a module that has nothing to say. Used to look
at the home and at the effects, and to measure how much work a phone has (`speed.js`). The
look comes from the environment (EFFECT, TOPPING, GARLAND, PET=0, ASSISTANT=0).
"""
from __future__ import annotations

import json
import mimetypes
import os
import sys
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "Hestia-WebUI" / "frontend" / "dist" / "frontend" / "browser"
FIGURES = ROOT / "Hestia-Aphrodite" / "app" / "assets" / "characters"
PORT = int(os.environ.get("PORT", "8123"))
SAVED: dict[str, object] = {}

SPACES = [  # module, page, label, icon, colour, tile
    ("hygieia", "today", "Self care", "sparkle", "pink", {"value": "1 of 2", "text": "Evening routine to do", "figure": {"kind": "dots", "at": 1, "of": 2}}),
    ("demeter", "food", "Food", "apple", "green", {"value": "1420", "text": "of 2100 kcal", "figure": {"kind": "ring", "at": 1420, "of": 2100}}),
    ("hercules", "training", "Training", "dumbbell", "orange", {"value": "Legs", "text": "last time three days ago"}),
    ("wardrobe", "items", "Wardrobe", "shirt", "blue", {"value": "60", "text": "items, 4 to wash"}),
    ("scout", "houses", "House hunting", "home", "teal", {"value": "3", "text": "new houses since yesterday"}),
    ("plutus", "expenses", "Expenses", "wallet", "amber", {"value": "412 €", "text": "this month", "figure": {"kind": "fill", "at": 412, "of": 900}}),
    ("iris", "mail", "Email", "mail", "indigo", {"value": "4", "text": "to read"}),
    ("hera", "people", "People", "user", "purple", None),
    ("calliope", "files", "Creations", "image", "red", None),
    ("lares", "home", "Smart home", "zap", "yellow", None),
]


def figure(role: str, key: str, on: str) -> dict | None:
    if os.environ.get(on, "1") == "0":
        return None
    meta = json.loads((FIGURES / "characters.json").read_text(encoding="utf-8"))[key]
    return {"id": f"builtin:{key}", "name": key, "builtin": True, "sheet": f"builtin:{key}", **{k: v for k, v in meta.items() if k != "file"}, "role": role}


def look() -> dict:
    env = os.environ.get
    return {"auto": True, "profile": {"key": "winter", "name": "Winter", "palette": {}, "effect": env("EFFECT", "none")}, "why": "",
            "decor": {"garland": env("GARLAND", ""), "topping": env("TOPPING", "")}, "greeting": "",
            "assistant": figure("assistant", "woman", "ASSISTANT"), "pet": figure("pet", "moss", "PET")}


def catalog() -> dict:
    mods = [*SPACES, ("aphrodite", "", "Look", "palette", "pink", None), ("athena", "", "Thoughts", "sun", "amber", None)]
    return {"revision": 1, "ui_revision": "1",
            "modules": [{"module": m, "title": t, "icon": i, "color": c, "description": "", "version": "1", "online": True,
                         "kind": "domain" if p else "core"} for m, p, t, i, c, _ in mods],
            "contributions": {"webui": {"page": [
                {"id": f"{m}.{p}", "local_id": p, "module": m, "label": t, "icon": i, "online": True, "element": f"hestia-{m}-{p}", "order": n,
                 "parent": "", "detail": False, "place": "space", "tile": {"source": f"/api/{m}/tile", "rank": n + 1} if tile else None}
                for n, (m, p, t, i, c, tile) in enumerate(SPACES)], "widget": [
                {"id": f"{m}.now", "local_id": "now", "module": m, "label": t, "icon": i, "online": True, "element": f"hestia-{m}-now", "sizes": ["s", "m", "l"],
                 "size": "sml"[n % 3], "auto": True, "params": {}, "open_page": p} for n, (m, p, t, i, c, _) in enumerate(SPACES[:6])], "quick_action": [], "settings_panel": [], "connection": [],
                "search": [], "bundle": []}}}


def today() -> dict:
    now = datetime.now().replace(minute=0, second=0, microsecond=0)
    steps = ["Breakfast", "Morning supplements", "Wash the face", "Choose the clothes", "Call the workshop", "Lunch", "Training", "Dinner", "Evening routine"]
    return {"date": now.strftime("%Y-%m-%d"), "part": "morning", "loose": [], "done": [], "handled": [], "offers": [],
            "headline": {"text": "Good morning. Two things first: the supplements and the face, then the day is yours.", "written": True},
            "timeline": [{"id": str(n), "kind": "step", "module": "athena", "page": "today", "icon": "sun", "title": t, "text": "", "state": "next" if n == 0 else "later",
                          "at": (now + timedelta(hours=n)).isoformat() if n % 2 else "", "all_day": False, "slot": "morning"} for n, t in enumerate(steps)]}


def answer(method: str, path: str, query: dict, body: object) -> object:
    if path == "/api/webui/plugins/catalog":
        return catalog()
    if path.endswith("/call/api/appearance/now"):
        return look()
    if path.endswith("/call/api/athena/today"):
        return today()
    if path.endswith("/tile"):
        t = next((s[5] for s in SPACES if f"/{s[0]}/" in path), None)
        return {"value": "", "text": "", "done": False, "keep": True, "updated_at": datetime.now().isoformat(), **(t or {})}
    if "/central-settings/key/" in path and method != "GET":
        SAVED[path.rsplit("/", 1)[1]] = (body or {}).get("value") if isinstance(body, dict) else body
        return {"ok": True}
    if path.startswith("/api/webui/central-settings"):
        return {"items": [{"key": k, "value": v} for k, v in SAVED.items()]}
    if path.endswith("/access") or path.endswith("/auth/local"):
        return {"local": True, "authenticated": True, "allowed": True}
    if path == "/api/webui/sessions/current":
        return {"sessionId": "bench"}
    if path == "/api/webui/setup/state":
        return {"completed": True}
    if path == "/api/webui/notifications/counts":
        return {"unread": 0, "pending": 0}
    if path == "/api/webui/notifications":
        return {"items": [], "counts": {"pending": 0, "unread": 0, "total": 0}}
    return {}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a) -> None:
        if os.environ.get("LOG"):
            sys.stderr.write("%s\n" % (a[1:] and a[1] or ""))

    def send(self, data: bytes, kind: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def any(self) -> None:
        url = urlsplit(self.path)
        path, query = unquote(url.path), parse_qs(url.query)
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if path == "/api/webui/i18n.js":
            return self.send(b'globalThis.__hestiaI18n={language:"en",texts:{}};', "text/javascript")
        if path.endswith("/image") and query.get("path", [""])[0].startswith("/api/appearance/image/"):
            key = unquote(query["path"][0]).rsplit(":", 1)[1]
            file = FIGURES / json.loads((FIGURES / "characters.json").read_text(encoding="utf-8"))[key]["file"]
            return self.send(file.read_bytes(), mimetypes.guess_type(file.name)[0] or "image/webp")
        if path.startswith("/api/"):
            try:
                body = json.loads(raw) if raw else None
            except ValueError:
                body = None
            return self.send(json.dumps(answer(self.command, path, query, body)).encode(), "application/json")
        if path.startswith("/hubs/"):
            return self.send(b"", "text/plain", 404)
        file = (SITE / path.lstrip("/")).resolve()
        if SITE not in file.parents or not file.is_file():
            file = SITE / "index.html"
        self.send(file.read_bytes(), mimetypes.guess_type(file.name)[0] or "application/octet-stream")

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = any


if __name__ == "__main__":
    print(f"http://127.0.0.1:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
