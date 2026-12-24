"""Satellite mode — this Hub is a relay to the central one (docs/work/2026-10-30-one-click-setup §4.0).

On a satellite the modules keep their usual ``HUB_API_URL`` (``http://hestia_hub:19001/api``) and know nothing
about machines. This Hub, started with ``HUB_UPSTREAM_URL`` (the central's Hub API), ``HUB_NODE_TOKEN`` (from
pairing) and ``HUB_NODE_ADDRESS`` (this machine's LAN address):

- forwards each registration to the central with the token and a new address for the module:
  ``http://hestia_echo:19021`` → ``http://<HUB_NODE_ADDRESS>:19031/host/<key>/echo``. The central reaches it through this
  Hub: no port of a module opens on the home network, and the key (made from the token) is known only to the two Hubs;
- the same way opens the programs that run on this computer outside Docker (``HUB_HOST_MODULES``, today Atlas with the
  owner's Edge). Only the names and ports listed there: never another program of the computer;
- forwards everything else (routes, streams, discovery, long polls) to the central as it is, with the token: it decides,
  including the way back to this machine's own modules.

The central down → the satellite's calls fail as they would with Hub down (the existing «Unavailable» path).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
from typing import Any
from urllib.parse import quote, urlsplit

import requests

from .door import LAN_PORT

HOST = "host.docker.internal"
OUTSIDE = (HOST, "localhost", "127.0.0.1")   # the computer itself: only the programs of HUB_HOST_MODULES
HOST_PATH = "/host/"

logger = logging.getLogger(f"hestia_hub.{__name__}")

NODE_HEADER = "X-Hestia-Node-Token"
HOP_HEADERS = {"host", "content-length", "connection", "keep-alive", "transfer-encoding", "te", "upgrade",
               "proxy-authorization", "proxy-authenticate", "trailer"}


def config() -> dict[str, str] | None:
    upstream = os.getenv("HUB_UPSTREAM_URL", "").strip().rstrip("/")
    if not upstream:
        return None
    return {"upstream": upstream, "token": os.getenv("HUB_NODE_TOKEN", "").strip(),
            "address": os.getenv("HUB_NODE_ADDRESS", "").strip(),
            "host_modules": host_modules(os.getenv("HUB_HOST_MODULES", ""))}


def host_modules(text: str) -> dict[str, int]:
    """``atlas:19030,other:19031`` → name → port of the programs reached outside Docker."""
    pairs = (item.strip().partition(":") for item in text.split(","))
    return {name: int(port) for name, _, port in pairs if name and port.isdigit()}


def host_key(token: str) -> str:
    """The part of the address that opens a satellite's modules: who does not have the token cannot make it."""
    return hmac.new(token.encode(), b"hestia-host", hashlib.sha256).hexdigest()[:40]


def without_key(url: str) -> str:
    """For the logs."""
    return re.sub(r"(/host/)[0-9a-f]{40}/", r"\1…/", url)


class RelayMiddleware:
    """ASGI middleware: in satellite mode every ``/api/*`` request goes to the central Hub."""

    def __init__(self, app, cfg: dict[str, Any]):
        self.app = app
        self.cfg = cfg
        self.session = requests.Session()
        self.key = host_key(cfg.get("token", ""))
        self.modules: dict[str, str] = {}    # name → its address inside this machine (registered again every minute)

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        to_host = path.startswith(HOST_PATH)
        if scope["type"] != "http" or path.startswith("/api/logs") or not (to_host or path.startswith("/api/")):
            return await self.app(scope, receive, send)
        body = b""
        while True:
            message = await receive()
            body += message.get("body", b"")
            if not message.get("more_body"):
                break
        from starlette.concurrency import iterate_in_threadpool, run_in_threadpool
        status, headers, chunks = await run_in_threadpool(self._to_host if to_host else self._forward, scope, body)
        await send({"type": "http.response.start", "status": status, "headers": headers})
        async for chunk in iterate_in_threadpool(iter(chunks)):   # streams (chat NDJSON) flow as they come
            await send({"type": "http.response.body", "body": chunk, "more_body": True})
        await send({"type": "http.response.body", "body": b"", "more_body": False})

    def _forward(self, scope, body: bytes) -> tuple[int, list[tuple[bytes, bytes]], Any]:
        path = scope["path"][len("/api"):]
        # The address as it was written: the decoded one would turn an encoded «?» of a name into a query.
        raw = (scope.get("raw_path") or b"").decode("latin-1").split("?", 1)[0]
        sent = raw[len("/api"):] if raw.startswith("/api/") else quote(path, safe="/:@!$&'()*+,;=~")
        headers = _headers(scope)
        if path in ("/registry/register", "/registry/deregister"):
            body = self._registration(body)
        headers[NODE_HEADER] = self.cfg["token"]
        try:
            resp = self._send(scope, self.cfg["upstream"] + sent, body, headers)
        except requests.RequestException as exc:
            logger.warning("[🔄] event=hub_relay_upstream_unreachable path=%s error=%s", path, str(exc)[:200])
            return _error(502, "central Hub unreachable")
        if path == "/registry/register" and resp.status_code >= 400:
            logger.warning("event=hub_relay_register_refused status=%s", resp.status_code)
        return _answer(resp)

    def _to_host(self, scope, body: bytes) -> tuple[int, list[tuple[bytes, bytes]], Any]:
        """``/host/<key>/<name>/<path>`` → that module of this machine, or a listed program outside Docker."""
        raw = (scope.get("raw_path") or b"").decode("latin-1").split("?", 1)[0] or quote(scope["path"])
        key, _, rest = raw[len(HOST_PATH):].partition("/")
        name, _, rest = rest.partition("/")
        base = self.modules.get(name)
        if not hmac.compare_digest(key.encode(), self.key.encode()) or not base:
            return _error(404, "no such module on this machine")
        try:
            return _answer(self._send(scope, f"{base}/{rest}", body, _headers(scope)))
        except requests.RequestException as exc:
            logger.warning("[🔄] event=hub_relay_host_module_unreachable name=%s error=%s", name, str(exc)[:200])
            return _error(502, f"{name} is not running on this machine")

    def _send(self, scope, url: str, body: bytes, headers: dict[str, str]):
        query = scope.get("query_string", b"").decode()
        return self.session.request(scope["method"], url + (f"?{query}" if query else ""), data=body or None,
                                    headers=headers, stream=True, timeout=(5, 900))

    def _registration(self, body: bytes) -> bytes:
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            return body
        if isinstance(data, dict) and data.get("base_url"):
            old = str(data["base_url"]).rstrip("/")
            name = str(data.get("name") or "")
            parts = urlsplit(old)
            outside = parts.hostname in OUTSIDE and parts.port != self.cfg.get("host_modules", {}).get(name)
            if not self.cfg["address"] or not re.fullmatch(r"[\w-]{1,60}", name) or outside:
                return json.dumps(data).encode()         # not a module of this machine: the central refuses the address
            self.modules[name] = old
            new = f"http://{self.cfg['address']}:{LAN_PORT}{HOST_PATH}{self.key}/{name}"
            data = _replace_prefix(data, old, new)      # base_url and absolute URLs in capabilities (mcp, ui)
        return json.dumps(data).encode()


def _headers(scope) -> dict[str, str]:
    return {k.decode(): v.decode() for k, v in scope.get("headers", []) if k.decode().lower() not in HOP_HEADERS}


def _error(status: int, detail: str) -> tuple[int, list[tuple[bytes, bytes]], list[bytes]]:
    return status, [(b"content-type", b"application/json")], [json.dumps({"detail": detail}).encode()]


def _answer(resp) -> tuple[int, list[tuple[bytes, bytes]], Any]:
    out_headers = [(k.lower().encode(), v.encode()) for k, v in resp.headers.items()
                   if k.lower() not in HOP_HEADERS and k.lower() != "content-encoding"]

    def chunks():
        try:
            yield from (c for c in resp.iter_content(8192) if c)
        finally:
            resp.close()
    return resp.status_code, out_headers, chunks()


def _replace_prefix(value, old: str, new: str):
    if isinstance(value, str):
        return new + value[len(old):] if value.startswith(old) else value
    if isinstance(value, dict):
        return {k: _replace_prefix(v, old, new) for k, v in value.items()}
    if isinstance(value, list):
        return [_replace_prefix(v, old, new) for v in value]
    return value
