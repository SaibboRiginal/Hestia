"""Which web pages may call a module from the browser.

The ports are published on the owner's PC and answer without a password on the home network, so a page of any other
site open in the same browser could read and change everything. A browser always says which site a script runs on
(``Origin``): only pages served at home (this PC, a private address, a name without a domain) or by the same host are
accepted. Calls between services, programs and phones' apps carry no ``Origin`` and are not touched.
"""
from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

_HOME_SUFFIXES = (".local", ".lan", ".home", ".internal", ".localhost", ".home.arpa")
_TAILNET = ipaddress.ip_network("100.64.0.0/10")


def is_home_host(host: str | None) -> bool:
    """``localhost``, a private address, a name without dots (``my-pc``, ``hestia_hub``) or a home domain (``.local``…)."""
    name = (host or "").strip().strip("[]").rstrip(".").lower()
    if not name:
        return False
    try:
        ip = ipaddress.ip_address(name.split("%", 1)[0])
    except ValueError:
        return "." not in name or name.endswith(_HOME_SUFFIXES)
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_loopback or ip.is_private or ip.is_link_local or (ip.version == 4 and ip in _TAILNET)


def allowed(origin: str | None, host: str | None) -> bool:
    """True without an ``Origin`` (not a script of a page), from home, or from the very host that is answering."""
    if not origin:
        return True
    try:
        parts = urlsplit(origin)
        name = parts.hostname
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not name:
        return False                      # «null»: a sandboxed frame, a file
    return is_home_host(name) or parts.netloc.lower() == (host or "").strip().lower()


class HomePagesOnly:
    """ASGI middleware: 403 for scripts of other sites, CORS answers for the pages of home."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = {k.lower(): v for k, v in scope.get("headers") or []}
        origin = headers.get(b"origin", b"").decode("latin-1")
        if not origin:
            return await self.app(scope, receive, send)
        ok = allowed(origin, headers.get(b"host", b"").decode("latin-1"))
        if scope["type"] == "websocket":
            if ok:
                return await self.app(scope, receive, send)
            await receive()
            return await send({"type": "websocket.close", "code": 1008})
        cors = [(b"access-control-allow-origin", origin.encode("latin-1")), (b"vary", b"Origin")]
        if not ok:
            return await _answer(send, 403, b'{"detail":"this page may not call here"}', [(b"content-type", b"application/json")])
        if scope["method"] == "OPTIONS" and b"access-control-request-method" in headers:
            return await _answer(send, 200, b"", cors + [
                (b"access-control-allow-methods", b"GET, POST, PUT, PATCH, DELETE, OPTIONS"),
                (b"access-control-allow-headers", headers.get(b"access-control-request-headers", b"*")),
                (b"access-control-max-age", b"600")])

        async def with_cors(message):
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message.get("headers", []), *cors]}
            await send(message)

        await self.app(scope, receive, with_cors)


async def _answer(send, status: int, body: bytes, headers: list) -> None:
    await send({"type": "http.response.start", "status": status,
                "headers": [*headers, (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


def accept_home_pages(app) -> None:
    """For a FastAPI/Starlette app, in the place of ``CORSMiddleware(allow_origins=["*"])``."""
    app.add_middleware(HomePagesOnly)
