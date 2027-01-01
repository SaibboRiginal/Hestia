"""Gmail stand-in for the test bench: the real Hecate talks to it through ``GOOGLE_API_URL``, so searches, history, labels, bin and batch
calls are the ones Hestia really makes. The mails are the invented ones of ``mail_samples.py``.

  python tools/cloud_test/fake_gmail.py             # port 18082

Driver doors: ``GET /_test/mailbox`` (id → labels) · ``POST /_test/deliver {id}`` (keeps a mail aside until then) ·
``POST /_test/broken {id, times}`` (reading it whole fails) · ``GET /_test/calls``.
"""
from __future__ import annotations

import base64
import json
import re
import struct
import threading
import time
import urllib.parse
import zlib
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from mail_samples import MAILS

PORT = 18082
LATER = {"bakery"}                                # arrives while the flow runs: the push of a new mail is tried too


def _b64(data: str | bytes) -> str:
    return base64.urlsafe_b64encode(data.encode() if isinstance(data, str) else data).decode().rstrip("=")


def _png(w: int = 480, h: int = 270) -> bytes:
    """A landscape of two colours, so a picture inside a mail is really seen."""
    rows = b"".join(b"\0" + b"".join(bytes((120, 180, 230) if y < h * .55 + 30 * ((x // 40) % 3) else (70, 130, 80)) for x in range(w)) for y in range(h))
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


FILES = {"foto1": _png(), "bolletta": b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"}


class Mailbox:
    def __init__(self):
        self.lock, self.history, self.calls, self.broken, self.sent = threading.RLock(), 1000, [], {}, []
        self.mails: dict[str, dict] = {}
        self.events: list[tuple[int, str]] = []
        for m in MAILS:
            if m["id"] not in LATER:
                self._add(m)

    def _add(self, m: dict, now: bool = False) -> None:
        today = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        h, mi = map(int, m["at"].split(":"))
        when = today if now else min(today - timedelta(minutes=1), (today - timedelta(days=m["days"])).replace(hour=h, minute=mi))
        labels = {"INBOX", *m.get("labels", [])} | (set() if m.get("read") else {"UNREAD"})
        parts = []
        if m.get("text"):
            parts.append({"mimeType": "text/plain", "headers": [], "body": {"data": _b64(m["text"]), "size": len(m["text"])}})
        if m.get("html"):
            parts.append({"mimeType": "text/html", "headers": [], "body": {"data": _b64(m["html"]), "size": len(m["html"])}})
        if m.get("picture"):
            parts.append({"mimeType": "image/png", "filename": "sentiero.png", "headers": [{"name": "Content-ID", "value": "<foto1>"}], "body": {"attachmentId": "foto1", "size": len(FILES["foto1"])}})
        if m.get("file"):
            parts.append({"mimeType": "application/pdf", "filename": "bolletta.pdf", "headers": [{"name": "Content-Disposition", "value": "attachment"}], "body": {"attachmentId": "bolletta", "size": len(FILES["bolletta"])}})
        headers = [{"name": k, "value": v} for k, v in (("Subject", m["subject"]), ("From", m["sender"]), ("To", "io@posta.example"), ("Date", format_datetime(when)), ("Message-ID", f"<{m['id']}@bench.example>"))]
        words = re.sub(r"\s+", " ", m.get("text") or re.sub(r"(?s)<(style|script).*?</\1>|<[^>]+>", " ", m["html"]))[:180].strip()
        self.history += 1
        self.mails[m["id"]] = {"id": m["id"], "threadId": m["id"], "labelIds": labels, "snippet": words, "internalDate": str(int(when.timestamp() * 1000)),
                               "payload": {"mimeType": "multipart/mixed", "headers": headers, "parts": parts}}
        self.events.append((self.history, m["id"]))

    def deliver(self, mid: str) -> None:
        with self.lock:
            self._add(next(m for m in MAILS if m["id"] == mid), now=True)

    # Gmail's search language, as much of it as Hestia uses
    def _match(self, m: dict, q: str) -> bool:
        labels = m["labelIds"]
        if not ("in:trash" in q and "-in:trash" not in q) and "TRASH" in labels:
            return False
        head = {h["name"]: h["value"].lower() for h in m["payload"]["headers"]}
        ms = int(m["internalDate"])
        box = {"inbox": "INBOX", "sent": "SENT", "drafts": "DRAFT", "spam": "SPAM", "trash": "TRASH"}
        for minus, group in re.findall(r"(-?)from:\(([^)]*)\)", q):
            if any(w.strip().strip('"').lower() in head["From"] for w in re.split(r"\s+OR\s+|\s+", group) if w) == bool(minus):
                return False
        for minus, group in re.findall(r"(-?)subject:\(([^)]*)\)", q):
            if any(w.strip('" ').lower() in head["Subject"] for w in re.split(r"\s+OR\s+", group)) == bool(minus):
                return False
        rest = re.sub(r"-?(?:from|subject):\([^)]*\)", " ", q)
        for w in re.findall(r'"[^"]*"|\S+', rest):
            minus, word = w.startswith("-"), w.lstrip("-")
            key, _, value = word.partition(":")
            if key == "in":
                ok = box.get(value, value.upper()) in labels
            elif key == "is":
                ok = {"unread": "UNREAD" in labels, "read": "UNREAD" not in labels}.get(value, True)
            elif key == "after":
                ok = ms >= (int(value) * 1000 if value.isdigit() else datetime.strptime(value, "%Y/%m/%d").replace(tzinfo=timezone.utc).timestamp() * 1000)
            elif key == "newer_than":
                ok = ms >= (time.time() - int(value[:-1]) * {"d": 86400, "m": 2592000, "y": 31536000}[value[-1]]) * 1000
            elif key == "from":
                ok = value.lower() in head["From"]
            elif key == "subject":
                ok = value.strip('("").').lower() in head["Subject"]
            elif word in ("OR", "AND") or not word.strip('"()'):
                continue
            else:
                ok = word.strip('"()').lower() in f"{head['Subject']} {head['From']} {m['snippet'].lower()}"
            if ok == minus:
                return False
        return True

    def search(self, q: str) -> list[dict]:
        return sorted((m for m in self.mails.values() if self._match(m, q)), key=lambda m: -int(m["internalDate"]))

    @staticmethod
    def show(m: dict, form: str) -> dict:
        out = {**m, "labelIds": sorted(m["labelIds"])}
        if form == "metadata":
            out["payload"] = {"headers": m["payload"]["headers"]}
        return out

    def answer(self, method: str, path: str, query: dict, body: dict) -> tuple[int, dict]:
        one = lambda k, d="": query.get(k, [d])[0]
        path = path.removeprefix("/gmail/v1/users/me/")
        self.calls.append(f"{method} {path}{'?q=' + one('q') if 'q' in query else ''}")
        bad = lambda s, t: (s, {"error": {"code": s, "message": t}})
        if path == "profile":
            return 200, {"emailAddress": "io@posta.example", "historyId": str(self.history)}
        if path == "messages" and method == "GET":
            found, start, size = self.search(one("q")), int(one("pageToken", "0")), int(one("maxResults", "100"))
            page = {"messages": [{"id": m["id"], "threadId": m["threadId"]} for m in found[start:start + size]], "resultSizeEstimate": len(found)}
            return 200, {**page, **({"nextPageToken": str(start + size)} if start + size < len(found) else {})}
        if path == "messages/batchModify":
            for mid in body["ids"]:
                if mid in self.mails:
                    self.mails[mid]["labelIds"] = (self.mails[mid]["labelIds"] | set(body.get("addLabelIds") or [])) - set(body.get("removeLabelIds") or [])
            return 204, {}
        if path == "messages/send":
            self.sent.append(body)
            return 200, {"id": f"sent-{len(self.sent)}"}
        if path == "history":
            new = [(h, i) for h, i in self.events if h > int(one("startHistoryId"))]
            return 200, {"historyId": str(self.history), "history": [{"id": str(h), "messagesAdded": [{"message": self.show(self.mails[i], "metadata")}]} for h, i in new]}
        if m := re.fullmatch(r"messages/([^/]+)/attachments/([^/]+)", path):
            return (200, {"data": _b64(FILES[m[2]]), "size": len(FILES[m[2]])}) if m[2] in FILES else bad(404, "Not Found")
        if m := re.fullmatch(r"(messages|threads)/([^/]+)(?:/(trash|untrash))?", path):
            mail = self.mails.get(m[2])
            if not mail:
                return bad(404, "Requested entity was not found.")
            if m[3]:
                mail["labelIds"] = mail["labelIds"] - {"INBOX"} | {"TRASH"} if m[3] == "trash" else mail["labelIds"] - {"TRASH"}
                return 200, self.show(mail, "metadata")
            if one("format", "full") == "full" and self.broken.get(m[2], 0) > 0:
                self.broken[m[2]] -= 1
                return bad(500, "Backend Error")
            shown = self.show(mail, one("format", "full"))
            return 200, {"id": m[2], "messages": [shown]} if m[1] == "threads" else shown
        if "calendar" in path:
            return 200, {"items": []}
        return bad(404, f"not on the bench: {path}")


class Handler(BaseHTTPRequestHandler):
    protocol_version, box = "HTTP/1.1", None

    def log_message(self, *_args):
        pass

    def _send(self, status: int, raw: bytes, ctype: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _json(self, status: int, body) -> None:
        self._send(status, b"" if status == 204 else json.dumps(body).encode())

    def _batch(self, raw: bytes) -> None:
        mark = re.search(r'boundary="?([^";]+)', self.headers["Content-Type"])[1]
        out = []
        for part in raw.decode().split(f"--{mark}")[1:-1]:
            cid = next(line for line in part.splitlines() if line.lower().startswith("content-id:")).partition("<")[2].rstrip().removesuffix(">")
            method, url = re.search(r"^(GET|POST) (\S+)", part, re.M).groups()
            u = urllib.parse.urlsplit(url)
            status, body = self.box.answer(method, u.path, urllib.parse.parse_qs(u.query), {})
            out.append(f"--answer\r\nContent-Type: application/http\r\nContent-ID: <response-{cid}>\r\n\r\nHTTP/1.1 {status} OK\r\nContent-Type: application/json\r\n\r\n{json.dumps(body)}\r\n")
        self._send(200, ("".join(out) + "--answer--").encode(), "multipart/mixed; boundary=answer")

    def _any(self, method: str) -> None:
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        u = urllib.parse.urlsplit(self.path)
        with self.box.lock:
            if u.path.startswith("/batch"):
                return self._batch(raw)
            if u.path == "/token":
                return self._json(200, {"access_token": "bench", "expires_in": 86400, "token_type": "Bearer"})
            try:
                body = json.loads(raw or b"{}")
            except ValueError:
                body = {}
            if u.path == "/_test/mailbox":
                return self._json(200, {i: sorted(m["labelIds"]) for i, m in self.box.mails.items()})
            if u.path == "/_test/calls":
                return self._json(200, self.box.calls[-500:])
            if u.path == "/_test/sent":
                return self._json(200, self.box.sent)
            if u.path == "/_test/deliver":
                return self._json(200, {"ok": self.box.deliver(body["id"]) is None})
            if u.path == "/_test/broken":
                self.box.broken[body["id"]] = int(body.get("times", 1))
                return self._json(200, {"ok": True})
            self._json(*self.box.answer(method, u.path, urllib.parse.parse_qs(u.query), body))

    def do_GET(self):  # noqa: N802
        self._any("GET")

    def do_POST(self):  # noqa: N802
        self._any("POST")


def serve(port: int = PORT) -> ThreadingHTTPServer:
    Handler.box = Mailbox()
    return ThreadingHTTPServer(("0.0.0.0", port), Handler)


if __name__ == "__main__":
    print(f"event=fake_gmail_start port={PORT} mails={len(MAILS)}", flush=True)
    serve().serve_forever()
