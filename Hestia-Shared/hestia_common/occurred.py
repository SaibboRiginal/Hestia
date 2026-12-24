"""When a thing really happened (docs/work/2026-12-24-app-on-phone-and-tablet §3.3).

What the owner marks on the phone without network arrives later: the site sends it with ``X-Hestia-At``, the moment of
the tap. A module that calls ``occurred.accept(app)`` and takes «now» and «today» from here writes the day it happened,
not the day the network came back. Every other call: the present, as always.
"""
from __future__ import annotations

from contextvars import ContextVar
from datetime import datetime, timedelta, timezone, tzinfo

HEADER = b"x-hestia-at"
MAX_AGE = timedelta(days=60)
_at: ContextVar[datetime | None] = ContextVar("hestia_occurred_at", default=None)


def now(tz: tzinfo | None = timezone.utc) -> datetime:
    at = _at.get()
    return at.astimezone(tz) if at else datetime.now(tz)


def read(value: str) -> datetime | None:
    """The moment written in the header; none when it is not a moment of the recent past."""
    try:
        at = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    present = datetime.now(timezone.utc)
    if at.tzinfo is None or not present - MAX_AGE < at <= present + timedelta(minutes=5):
        return None
    return min(at, present)


class _Middleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        sent = next((v for k, v in scope.get("headers", []) if k.lower() == HEADER), b"") if scope["type"] == "http" else b""
        at = read(sent.decode("latin-1")) if sent else None
        if at is None:
            return await self.app(scope, receive, send)
        mark = _at.set(at)
        try:
            return await self.app(scope, receive, send)
        finally:
            _at.reset(mark)


def accept(app) -> None:
    app.add_middleware(_Middleware)
