"""The Hub's two doors (docs/work/2026-12-24-app-on-phone-and-tablet §3.6).

The Hub routes to every module without asking who calls: whoever reaches it reads and changes everything. So its port
19001 is published on this computer only (compose), for the containers and the programs beside them. The home network
sees :data:`LAN_PORT`, where nothing answers without a key:

- central: joining with a pairing code, and everything else only with the token of a linked machine;
- satellite: only the modules of that machine, at an address that contains a key nobody can guess (``relay.host_key``).
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any, Callable

logger = logging.getLogger(f"hestia_hub.{__name__}")

# Other numbers only for a relay beside a whole Hestia on the same computer (``Hestia-Atlas/link.py``).
PORT = int(os.getenv("HUB_PORT") or 19001)
LAN_PORT = int(os.getenv("HUB_LAN_PORT") or 19031)


class LanDoor:
    """ASGI middleware, the outermost one. ``check(token)`` = that machine, or nothing."""

    def __init__(self, app, check: Callable[[str], Any], header: str, key: str = ""):
        self.app, self.check, self.header, self.key = app, check, header.lower().encode(), key

    async def __call__(self, scope, receive, send):
        # The port the socket is bound to, never the Host header: it cannot be forged.
        if scope["type"] == "lifespan" or (scope.get("server") or ("", 0))[1] != LAN_PORT or self._may(scope):
            return await self.app(scope, receive, send)
        logger.warning("event=hub_lan_refused path=%s", scope.get("path", "")[:80].replace("\n", " "))
        if scope["type"] != "http":
            return await send({"type": "websocket.close", "code": 1008})
        await send({"type": "http.response.start", "status": 403, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": json.dumps({"detail": "not a linked machine"}).encode()})

    def _may(self, scope) -> bool:
        if scope["type"] != "http":
            return False
        path = scope.get("path", "")
        if path == "/health":
            return True
        if self.key:
            return path.startswith(f"/host/{self.key}/")
        if path == "/api/nodes/join":
            return True
        token = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k.lower() == self.header), "")
        # A linked machine uses the modules; who is linked is decided at the central one.
        return path.startswith("/api/") and not path.startswith("/api/nodes") and bool(self.check(token))
