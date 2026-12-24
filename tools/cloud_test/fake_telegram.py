"""Bot API stand-in for the test bench: Telegram's own rules, so a message Telegram would refuse is refused here too.

  python tools/cloud_test/fake_telegram.py            # port 18081; the bot gets TELEGRAM_API_URL=http://<host>:18081

Checked like the real server (https://core.telegram.org/bots/api, limits): HTML entities, 4096 / 1024 characters, empty
text, unchanged edits, deleted messages, callback data of 1–64 bytes, button addresses (localhost is refused), command
names, name and description lengths. Every refusal is kept in ``GET /_test/refused``.

Driver doors: ``POST /_test/text {text, reply_to?}`` · ``/_test/press {message_id, data}`` · ``/_test/file {kind, b64}`` ·
``/_test/thing {location|contact|sticker|poll…: {…}}`` ·
``GET /_test/chat`` (messages as the owner sees them) · ``GET /_test/callbacks`` · ``GET /_test/profile``.
"""
from __future__ import annotations

import base64
import html
import json
import re
import threading
import time
import urllib.parse
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 18081
OWNER = 4242
TAGS = {"b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "span", "tg-spoiler", "a", "code", "pre",
        "blockquote", "tg-emoji"}
BOT = {"id": 123456, "is_bot": True, "first_name": "Bench", "username": "bench_bot"}


class Refused(Exception):
    pass


class _Entities(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.open, self.text = [], []

    def handle_starttag(self, tag, attrs):
        if tag not in TAGS:
            raise Refused(f"Bad Request: can't parse entities: Unsupported start tag \"{tag}\"")
        self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        raise Refused(f"Bad Request: can't parse entities: Unsupported start tag \"{tag}/\"")

    def handle_endtag(self, tag):
        if not self.open or self.open[-1] != tag:
            raise Refused(f"Bad Request: can't parse entities: Unmatched end tag, expected \"{self.open[-1:]}\", found \"{tag}\"")
        self.open.pop()

    def handle_data(self, data):
        if "<" in data:
            raise Refused("Bad Request: can't parse entities: unescaped «<»")
        self.text.append(data)

    def handle_entityref(self, name):
        self.text.append(html.unescape(f"&{name};"))

    def handle_charref(self, name):
        self.text.append(html.unescape(f"&#{name};"))


def shown(text: str, mode: str) -> str:
    if str(mode or "").upper() != "HTML":
        return text
    p = _Entities()
    p.feed(text)
    p.close()
    if p.open:
        raise Refused(f"Bad Request: can't parse entities: Can't find end tag corresponding to start tag \"{p.open[-1]}\"")
    return "".join(p.text)


def check_url(url: str) -> None:
    host = urllib.parse.urlparse(url).hostname or ""
    if not re.match(r"^(https?|tg)://", url) or (url.startswith("http") and "." not in host):
        raise Refused(f"Bad Request: inline keyboard button URL '{url}' is invalid: Wrong HTTP URL")


def check_markup(markup: dict | None) -> None:
    rows = (markup or {}).get("inline_keyboard") or []
    if sum(len(r) for r in rows) > 100:
        raise Refused("Bad Request: reply markup is too long")
    for row in rows:
        if len(row) > 8:
            raise Refused("Bad Request: too many buttons in a row")
        for b in row:
            if not str(b.get("text") or "").strip():
                raise Refused("Bad Request: text buttons are unallowed in the inline keyboard")
            kinds = [k for k in ("callback_data", "url", "web_app", "copy_text", "switch_inline_query", "disabled") if b.get(k) is not None]
            if len(kinds) != 1:
                raise Refused(f"Bad Request: button «{b['text']}» needs exactly one action, has {kinds}")
            if "callback_data" in kinds and not 1 <= len(b["callback_data"].encode()) <= 64:
                raise Refused("Bad Request: BUTTON_DATA_INVALID")
            if "url" in kinds:
                check_url(b["url"])
            if "web_app" in kinds and not b["web_app"]["url"].startswith("https://"):
                raise Refused("Bad Request: inline keyboard button Web App URL is invalid: Only HTTPS links are allowed")


class Telegram:
    def __init__(self):
        self.lock = threading.Condition()
        self.messages: dict[int, dict] = {}
        self.updates: list[dict] = []
        self.refused: list[dict] = []
        self.callbacks: dict[str, dict] = {}
        self.files: dict[str, bytes] = {}
        self.profile: dict = {"name": "Bench"}
        self.next_id = 100
        self.next_update = 1
        self.changes = 0

    # ── what the bot calls ───────────────────────────────────────────────────
    def call(self, method: str, p: dict, files: dict) -> object:
        fn = getattr(self, "do_" + method.lower(), None)
        if fn is None:
            raise Refused(f"Not Found: method {method} not in the stand-in")
        if "chat_id" in p and str(p["chat_id"]) != str(OWNER):
            raise Refused("Bad Request: chat not found")
        return fn(p, files)

    def _markup(self, p: dict):
        raw = p.get("reply_markup")
        return json.loads(raw) if isinstance(raw, str) and raw else (raw or None)

    def _text(self, p: dict, key: str = "text", limit: int = 4096, empty_ok: bool = False) -> str:
        text = str(p.get(key) or "")
        plain = shown(text, p.get("parse_mode", ""))
        if not plain.strip() and not empty_ok:
            raise Refused("Bad Request: message text is empty")
        if len(plain.encode("utf-16-le")) // 2 > limit:
            raise Refused("Bad Request: message is too long" if key == "text" else "Bad Request: message caption is too long")
        return text

    def _new(self, p: dict, **fields) -> dict:
        markup = self._markup(p)
        check_markup(markup)
        with self.lock:
            self.next_id += 1
            m = {"message_id": self.next_id, "date": int(time.time()), "chat": {"id": OWNER, "type": "private"},
                 "from": BOT, "reply_markup": markup, "parse_mode": p.get("parse_mode", ""), **fields}
            self.messages[self.next_id] = m
            self.changes += 1
            self.lock.notify_all()
        return self._public(m)

    @staticmethod
    def _public(m: dict) -> dict:
        out = {k: v for k, v in m.items() if k not in ("parse_mode", "html") and v is not None}
        if not (m.get("reply_markup") or {}).get("inline_keyboard"):
            out.pop("reply_markup", None)
        return out

    def _get(self, p: dict, why: str) -> dict:
        m = self.messages.get(int(p.get("message_id") or 0))
        if not m:
            raise Refused(f"Bad Request: message to {why} not found")
        return m

    def do_getme(self, p, f):
        return {**BOT, **dict.fromkeys((
            "can_join_groups", "can_read_all_group_messages", "supports_guest_queries", "supports_inline_queries",
            "can_connect_to_business", "has_main_web_app", "has_topics_enabled", "allows_users_to_create_topics",
            "has_topic_sidebar", "can_manage_bots", "supports_join_request_queries", "needs_inline_query_location"), False)}

    def do_getupdates(self, p, f):
        offset, end = int(p.get("offset") or 0), time.time() + min(float(p.get("timeout") or 0), 20)
        with self.lock:
            while True:
                self.updates = [u for u in self.updates if u["update_id"] >= offset]
                if self.updates or time.time() >= end:
                    return self.updates[:100]
                self.lock.wait(max(0.05, end - time.time()))

    def do_sendmessage(self, p, f):
        text = self._text(p)
        if p.get("reply_to_message_id") and int(p["reply_to_message_id"]) not in self.messages:
            raise Refused("Bad Request: message to be replied not found")
        return self._new(p, text=shown(text, p.get("parse_mode", "")), html=text)

    def do_editmessagetext(self, p, f):
        m = self._get(p, "edit")
        text, markup = self._text(p), self._markup(p)
        check_markup(markup)
        if (text, markup) == (m.get("html"), m.get("reply_markup")):
            raise Refused("Bad Request: message is not modified: specified new message content and reply markup are exactly the same as a current content and reply markup of the message")
        with self.lock:
            m.update(html=text, text=shown(text, p.get("parse_mode", "")), reply_markup=markup)
            self.changes += 1
        return self._public(m)

    def do_editmessagereplymarkup(self, p, f):
        m, markup = self._get(p, "edit"), self._markup(p)
        check_markup(markup)
        if (markup or None) == (m.get("reply_markup") or None):
            raise Refused("Bad Request: message is not modified")
        with self.lock:
            m["reply_markup"] = markup
            self.changes += 1
        return self._public(m)

    def do_editmessagecaption(self, p, f):
        m = self._get(p, "edit")
        m["html"] = self._text(p, "caption", 1024, True)
        return self._public(m)

    def do_deletemessage(self, p, f):
        self._get(p, "delete")
        with self.lock:
            del self.messages[int(p["message_id"])]
            self.changes += 1
        return True

    def _media(self, p, f, kind):
        if kind not in p and kind not in f:
            raise Refused(f"Bad Request: there is no {kind} in the request")
        if kind in f and not f[kind]:
            raise Refused("Bad Request: file must be non-empty")
        caption = self._text(p, "caption", 1024, True)
        file = {"file_id": f"{kind}-{self.next_id}", "file_unique_id": "x", "file_size": len(f.get(kind) or b""), "width": 1,
                "height": 1, "duration": 1}
        return self._new(p, caption=caption, html=caption, kind=kind, **{kind: [file] if kind == "photo" else file})

    def do_sendphoto(self, p, f):
        return self._media(p, f, "photo")

    def do_senddocument(self, p, f):
        return self._media(p, f, "document")

    def do_sendvoice(self, p, f):
        return self._media(p, f, "voice")

    def do_sendmediagroup(self, p, f):
        media = json.loads(p["media"])
        if not 2 <= len(media) <= 10:
            raise Refused("Bad Request: media group must have 2-10 items")
        return [self._new({"chat_id": OWNER}, kind="photo", photo=[{"file_id": "g", "file_unique_id": "g", "width": 1, "height": 1}])
                for _ in media]

    def do_answercallbackquery(self, p, f):
        cb = self.callbacks.get(str(p.get("callback_query_id")))
        if not cb:
            raise Refused("Bad Request: query is too old and response timeout expired or query ID is invalid")
        if len(str(p.get("text") or "")) > 200:
            raise Refused("Bad Request: MESSAGE_TOO_LONG")
        cb.update(answered=True, text=p.get("text") or cb.get("text"))
        return True

    def do_sendchataction(self, p, f):
        return True

    def do_setmessagereaction(self, p, f):
        self._get(p, "react")["reaction"] = p.get("reaction")
        return True

    def do_getfile(self, p, f):
        if p.get("file_id") not in self.files:
            raise Refused("Bad Request: invalid file_id")
        return {"file_id": p["file_id"], "file_unique_id": "x", "file_path": p["file_id"], "file_size": len(self.files[p["file_id"]])}

    def do_setmycommands(self, p, f):
        commands = json.loads(p["commands"])
        for c in commands:
            if not re.fullmatch(r"[a-z0-9_]{1,32}", c["command"]) or not 1 <= len(c["description"]) <= 256:
                raise Refused(f"Bad Request: BOT_COMMAND_INVALID {c}")
        self.profile["commands"] = commands
        return True

    def do_getmyname(self, p, f):
        return {"name": self.profile["name"]}

    def _set(self, key, value, limit):
        if len(str(value or "")) > limit:
            raise Refused(f"Bad Request: {key} is too long")
        self.profile[key] = value
        return True

    def do_setmyname(self, p, f):
        return self._set("name", p.get("name"), 64)

    def do_setmydescription(self, p, f):
        return self._set("description", p.get("description"), 512)

    def do_setmyshortdescription(self, p, f):
        return self._set("short_description", p.get("short_description"), 120)

    def do_setchatmenubutton(self, p, f):
        button = json.loads(p.get("menu_button") or "{}")
        if button.get("type") == "web_app" and not button["web_app"]["url"].startswith("https://"):
            raise Refused("Bad Request: menu button Web App URL is invalid: Only HTTPS links are allowed")
        self.profile["menu_button"] = button
        return True

    def do_deletewebhook(self, p, f):
        return True

    do_logout = do_close = do_deletewebhook

    # ── what the owner does ──────────────────────────────────────────────────
    def _push(self, **update) -> int:
        with self.lock:
            uid = self.next_update
            self.next_update += 1
            self.updates.append({"update_id": uid, **update})
            self.lock.notify_all()
        return uid

    def owner_message(self, **fields) -> int:
        with self.lock:
            self.next_id += 1
            m = {"message_id": self.next_id, "date": int(time.time()), "chat": {"id": OWNER, "type": "private"}, "mine": True,
                 "from": {"id": OWNER, "is_bot": False, "first_name": "Owner"}, **fields}
            self.messages[self.next_id] = m
        self._push(message=self._public(m))
        return m["message_id"]

    def text(self, body: dict) -> dict:
        extra = {}
        if body.get("reply_to") in self.messages:
            extra["reply_to_message"] = self._public(self.messages[body["reply_to"]])
        if str(body["text"]).startswith("/"):
            extra["entities"] = [{"type": "bot_command", "offset": 0, "length": len(body["text"].split()[0])}]
        return {"message_id": self.owner_message(text=body["text"], **extra)}

    def file(self, body: dict) -> dict:
        fid = f"up-{self.next_id}"
        self.files[fid] = base64.b64decode(body["b64"])
        kind = body.get("kind", "photo")
        f = {"file_id": fid, "file_unique_id": fid, "file_size": len(self.files[fid]), "width": 64, "height": 64, "duration": 2,
             "mime_type": body.get("mime", "image/png"), "file_name": body.get("name", "file.png")}
        return {"message_id": self.owner_message(**{kind: [f] if kind == "photo" else f}, caption=body.get("caption"))}

    def thing(self, body: dict) -> dict:
        """Anything else a person sends, as Telegram writes it: ``{"location": {"latitude": …}}``, ``{"contact": …}``."""
        return {"message_id": self.owner_message(**body)}

    def press(self, body: dict) -> dict:
        m = self.messages.get(int(body["message_id"]))
        if not m:
            return {"error": "that message is gone"}
        data = [b.get("callback_data") for r in (m.get("reply_markup") or {}).get("inline_keyboard") or [] for b in r]
        if body["data"] not in data and not body.get("old"):
            return {"error": "that button is not there"}
        cid = f"cb{self.next_update}"
        self.callbacks[cid] = {"data": body["data"], "answered": False, "text": None}
        self._push(callback_query={"id": cid, "from": {"id": OWNER, "is_bot": False, "first_name": "Owner"},
                                   "message": self._public(m), "chat_instance": "x", "data": body["data"]})
        return {"id": cid}


TG = Telegram()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def _send(self, status: int, body: object, raw: bytes | None = None):
        data = raw if raw is not None else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json" if raw is None else "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _params(self) -> tuple[dict, dict]:
        url = urllib.parse.urlparse(self.path)
        params = dict(urllib.parse.parse_qsl(url.query, keep_blank_values=True))
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        ctype, files = self.headers.get("Content-Type") or "", {}
        if "json" in ctype and body:
            params.update(json.loads(body))
        elif "multipart" in ctype:
            msg = BytesParser(policy=policy.HTTP).parsebytes(b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + body)
            for part in msg.iter_parts():
                name = part.get_param("name", header="content-disposition")
                if part.get_filename():
                    files[name] = part.get_payload(decode=True)
                else:
                    params[name] = part.get_payload(decode=True).decode()
        elif body:
            params.update(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        return params, files

    def _any(self):
        path = urllib.parse.urlparse(self.path).path
        params, files = self._params()
        if path.startswith("/_test/"):
            what = path.split("/")[2]
            if what in ("text", "press", "file", "thing"):
                return self._send(200, getattr(TG, what)(params))
            return self._send(200, {"chat": lambda: {"changes": TG.changes, "messages": list(TG.messages.values())},
                                    "refused": lambda: TG.refused, "callbacks": lambda: TG.callbacks,
                                    "profile": lambda: TG.profile}[what]())
        if path.startswith("/file/"):
            return self._send(200, None, TG.files.get(path.split("/", 3)[3], b""))
        method = path.rsplit("/", 1)[-1]
        try:
            return self._send(200, {"ok": True, "result": TG.call(method, params, files)})
        except Refused as exc:
            TG.refused.append({"method": method, "why": str(exc), "text": str(params.get("text") or "")[:600]})
            return self._send(400, {"ok": False, "error_code": 400, "description": str(exc)})

    do_GET = do_POST = _any


if __name__ == "__main__":
    print(f"event=fake_telegram_ready port={PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
