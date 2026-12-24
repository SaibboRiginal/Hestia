"""Iris test suite conftest."""
from __future__ import annotations

import os
import sys

_IRIS_APP = os.path.join(os.path.dirname(__file__), "..", "app")
_SHARED = os.path.join(os.path.dirname(__file__), "..", "..", "Hestia-Shared")
for _p in [_IRIS_APP, _SHARED]:
    _abs = os.path.abspath(_p)
    if _abs not in sys.path:
        sys.path.insert(0, _abs)

os.environ.setdefault("LOG_LEVEL", "WARNING")
os.environ.setdefault("HUB_API_URL", "http://localhost:19001/api")
os.environ.setdefault("STARTUP_WAIT_TIMEOUT_SECONDS", "0")


import pytest


class FakeHecateMailbox:
    """Stands in for Hecate's /api/gateway/email/* + mail/status (Iris now delegates mail to Hecate)."""

    def __init__(self) -> None:
        self.messages: list[dict] = []
        self.calls: list[tuple] = []

    def __call__(self, method, path, *, query=None, body=None, timeout=30):
        self.calls.append((method, path, query, body))
        query = query or {}
        if path.endswith("/send"):
            import app.main as iris_main
            body = iris_main.outbox.release(body["id"], body["code"])   # as Hecate does: only an approved text
            row = {"id": f"m{len(self.messages)}", "to": body["to"], "subject": body["subject"],
                   "body": body["body"], "from": "me@example.com",
                   "thread_id": body["subject"].lower().removeprefix("re: ").strip(),
                   "created_at": f"2026-10-02T10:{len(self.messages):02d}:00+00:00"}
            self.messages.append(row)
            return {"status": "ok", "sent": dict(row)}
        if path.endswith("mail/status"):
            return {"status": "ok", "configured": True}
        if "/threads/" in path:
            from fastapi import HTTPException
            rows = [m for m in self.messages if m["thread_id"] == path.rsplit("/", 1)[1]]
            if not rows:
                raise HTTPException(status_code=404, detail="thread not found")
            return {"status": "ok", "count": len(rows), "messages": rows}
        q = str(query.get("q") or "").lower()
        if q.startswith("subject "):
            q = q.split(" ", 1)[1].strip('"')
        rows = [m for m in self.messages if not q or q in m["subject"].lower() or q in m["body"].lower()]
        rows = sorted(rows, key=lambda m: m["created_at"], reverse=True)[: int(query.get("limit", 50))]
        return {"status": "ok", "count": len(rows), "messages": rows}


@pytest.fixture(autouse=True)
def fake_hecate(monkeypatch):
    import app.main as iris_main

    box = FakeHecateMailbox()
    monkeypatch.setattr(iris_main, "_hecate", box)
    return box


class FakeHub:
    """Archive's iris-store and Hermes, for the outbox. ``cards`` = what the owner sees, codes included."""

    def __init__(self) -> None:
        self.store: dict[str, dict] = {}
        self.cards: list[dict] = []
        self.down: set[str] = set()
        self.on_card = None

    def __call__(self, service, method, path, *, body=None, query=None, timeout=15):
        if service in self.down:
            return 0, "down"
        if service == "archive" and method == "PUT":
            for r in body["rows"]:
                self.store[r["id"]] = {**r, "data": dict(r["data"])}
            return 200, {"status": "ok"}
        if service == "archive":
            return 200, {"rows": list(self.store.values())}
        if service == "hermes":
            self.cards.append(body["payload"])
            if self.on_card:
                self.on_card(body["payload"])
            return 200, {"result": {"deliveries": 1}}
        return 404, None

    @staticmethod
    def tap(client, card: dict, action: str):
        """The owner taps a button of the card: Hermes posts that button's own body."""
        button = next(a for a in card["_actions"] if a["id"] == action)
        return client.post(button["path"], json=button["body"])


@pytest.fixture(autouse=True)
def fake_hub(monkeypatch):
    import app.main as iris_main

    hub = FakeHub()
    monkeypatch.setattr(iris_main.outbox, "hub", hub)
    monkeypatch.setattr(iris_main.outbox, "rows", {})
    return hub


@pytest.fixture()
def owner_sends_all(fake_hub):
    """The owner taps «Send» on every card, so a test can fill the mailbox through the real path."""
    from fastapi.testclient import TestClient
    import app.main as iris_main

    client = TestClient(iris_main.app)
    fake_hub.on_card = lambda card: fake_hub.tap(client, card, "send")
