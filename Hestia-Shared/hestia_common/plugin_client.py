"""Client plugins — a module ships its own UI and advertises it to the clients through Hub.

Contract: ``docs/work/2026-10-17-client-plugins/SPEC.md`` §4. A module with a UI builds a browser bundle
(Web Components, ``Hestia-<Name>/ui/`` → ``ui/dist/<client>/``) and declares what it contributes per client
(pages, widgets, quick actions, search providers). Hub aggregates every module's manifest into one catalog
(``GET /api/discovery/catalog``) organized by client × type; each client loads what it supports and keeps its
own configuration (visibility, dashboards) as its own Themis settings.

    from hestia_common.plugin_client import PluginClient, page, widget, quick_action

    ui = PluginClient("scout", title="Scout", icon="home", color="amber", dist="/code/app/ui/dist")
    ui.webui(
        entry="scout.js", api_prefix="/api/ui/",
        pages=[page("houses", "Houses", element="scout-listings", icon="home", order=10),
               page("houses/:id", "Listing", element="scout-listing", detail=True)],
        widgets=[widget("new", "New houses", element="scout-new-widget", sizes=["m", "l"], auto=True,
                        params={"city": {"type": "string", "label": "City"}})],
        quick_actions=[quick_action("fetch", "Check email", "POST", "/api/ui/cycle", icon="refresh")],
    )
    app.include_router(ui.router())                 # GET /api/ui/manifest · GET /ui/<client>/<file>
    payload["capabilities"].update(ui.capabilities(base_url))   # in the Hub registration

Rules
- A plugin talks only to its own module: every quick action path and every ``host.api`` call from the bundle must
  start with ``api_prefix`` (the WebUI proxy enforces it).
- Bundle files are served as text through Hub (js, mjs, css, json, svg, map). Images go through the module's
  own API as ``{mime, data_b64}`` (SDK ``host.image``).
- No secrets or personal data in manifests: they are code (the repo is public).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger("hestia_common.plugins")

SDK_VERSION = "1"
UI_KINDS = ("page", "widget", "quick_action", "settings_panel", "connection", "search")
CLIENTS = {"webui", "telegram"}
SIZES = ("s", "m", "l", "xl")
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}
KINDS = {"domain", "core"}   # core = system modules (WebUI groups them under «System»)
# Where a page lives in a client's navigation (docs/work/2026-11-27-webui-rethink §3.1). "" = from the module kind:
# domain → space, core → system. agenda / assistant / notifications are the owner's own places a core module may use.
PLACES = ("", "space", "agenda", "assistant", "notifications", "system")
PARAM_TYPES = {"string", "text", "int", "float", "bool", "enum", "date", "time", "list"}
TEXT_FILES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css",
              ".json": "application/json", ".svg": "image/svg+xml", ".map": "application/json"}

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]*(/[a-z0-9_\-:]+)*$")
_ELEMENT_RE = re.compile(r"^[a-z][a-z0-9]*-[a-z0-9\-]+$")


def _params(params: dict | None) -> dict:
    out: dict[str, dict] = {}
    for name, spec in (params or {}).items():
        spec = dict(spec or {})
        spec.setdefault("type", "string")
        if spec["type"] not in PARAM_TYPES:
            raise ValueError(f"param {name}: type {spec['type']!r} not in {sorted(PARAM_TYPES)}")
        spec.setdefault("label", name)
        out[str(name)] = spec
    return out


def page(id: str, label: str, *, element: str, icon: str = "", order: int = 100, parent: str = "",
         detail: bool = False, help: str = "", badge: dict | None = None, place: str = "",
         inside: str = "", tile: dict | None = None) -> dict:
    """A full page. Non-detail pages are always visible by default (navigation entry); ``detail`` pages open
    from an item (``case/:id``); ``parent`` makes a sub-page (listed in the
    side bar inside its parent's space). ``badge`` = ``{source, field}``:
    a GET under api_prefix whose ``field`` (a number) the client shows next to the entry (e.g. unread count).
    ``place`` = where the page lives in the navigation (``PLACES``; "" = from the module kind); a sub-page follows
    its parent. ``inside`` = the entry's name in the list of its own space, when ``label`` names the whole space
    («Wardrobe» → «Start from an item»). ``tile`` = its living card on the home: ``{source, rank}``, a GET under api_prefix
    answered with ``hestia_common.tiles.tile(...)``; ``rank`` = place among the first favourites (0 = only if the owner adds it)."""
    if not _ID_RE.match(id):
        raise ValueError(f"bad page id {id!r}")
    if place not in PLACES:
        raise ValueError(f"page {id}: place {place!r} not in {PLACES}")
    if badge is not None and (not badge.get("source") or not badge.get("field")):
        raise ValueError(f"page {id}: badge needs source and field")
    if tile is not None and not tile.get("source"):
        raise ValueError(f"page {id}: tile needs a source")
    return {"id": id, "label": label, "element": element, "icon": icon, "order": int(order),
            "tile": {"source": tile["source"], "rank": int(tile.get("rank") or 0)} if tile else None,
            "parent": parent, "detail": bool(detail or ":" in id), "help": help, "place": place,
            "inside": inside, "badge": {"source": badge["source"], "field": badge["field"]} if badge else None}


def widget(id: str, label: str, *, element: str, sizes: list[str] | None = None, size: str = "",
           auto: bool = False, params: dict | None = None, open_page: str = "", icon: str = "",
           help: str = "") -> dict:
    """A dashboard block. ``sizes`` allowed (s 1×1 · m 2×1 · l 2×2 · xl 4×2), ``size`` default,
    ``auto`` = proposed on the automatic Home, ``params`` = what the user/Oracle configures per instance."""
    sizes = list(sizes or ["m"])
    if not _ID_RE.match(id) or "/" in id:
        raise ValueError(f"bad widget id {id!r}")
    if any(s not in SIZES for s in sizes):
        raise ValueError(f"widget {id}: sizes must be in {SIZES}")
    size = size or sizes[0]
    if size not in sizes:
        raise ValueError(f"widget {id}: default size {size!r} not in sizes")
    return {"id": id, "label": label, "element": element, "sizes": sizes, "size": size, "auto": bool(auto),
            "params": _params(params), "open_page": open_page, "icon": icon, "help": help}


def settings_panel(id: str, label: str, *, element: str, icon: str = "", order: int = 100, help: str = "") -> dict:
    """A panel the client shows inside this module's own settings (WebUI: Settings → System → <module>,
    under its settings). For things that belong with the settings but are not a value: e.g. the backup history
    with «Restore»."""
    if not _ID_RE.match(id):
        raise ValueError(f"bad settings panel id {id!r}")
    return {"id": id, "label": label, "element": element, "icon": icon, "order": int(order), "help": help}


def quick_action(id: str, label: str, method: str = "POST", path: str = "", *, icon: str = "",
                 group: str = "", source: str = "", confirm: str = "", undo: dict | None = None,
                 params: dict | None = None, favorite: bool = False, order: int = 100) -> dict:
    """A one-tap action drawn by the client itself (Home strip, Ctrl+K palette).

    Static (one chip) or dynamic: ``source`` (GET under api_prefix) returns the chips of the moment
    ``[{id, label, icon?, state?: todo|done|late, hint?, favorite?}]``; ``{id}`` in ``path``/``undo`` is the chip id.
    ``undo`` = ``{method, path}`` offered in the toast. ``params`` open a tiny inline sheet (the client adds ``date``
    for "another day")."""
    method = method.upper()
    if method not in METHODS or not path:
        raise ValueError(f"quick action {id}: method/path required")
    if undo and (str(undo.get("method", "")).upper() not in METHODS or not undo.get("path")):
        raise ValueError(f"quick action {id}: bad undo")
    return {"id": id, "label": label, "method": method, "path": path, "icon": icon, "group": group,
            "source": source, "confirm": confirm or None,
            "undo": {"method": str(undo["method"]).upper(), "path": undo["path"]} if undo else None,
            "params": _params(params), "favorite": bool(favorite), "order": int(order)}


def search(id: str, label: str, path: str, *, icon: str = "", order: int = 100) -> dict:
    """A search provider for the client's «Search everything» box: ``GET path?q=&limit=`` (under api_prefix) returns
    ``{"items": [{title, hint, icon, link}]}`` (``hestia_common.search.results`` builds it). ``label`` names the group
    of results («People», «Expenses»); ``link`` is a page of this module or ``chat:<session_id>``."""
    if not _ID_RE.match(id):
        raise ValueError(f"bad search id {id!r}")
    if not path:
        raise ValueError(f"search {id}: path required")
    return {"id": id, "label": label, "path": path, "icon": icon, "order": int(order)}


def on_device(*, hide: list[str] | None = None, paths: list[str] | None = None, prices: bool = False,
              writes: list[str] | None = None, ready: list[str] | None = None, each: list[dict] | None = None) -> dict:
    """What a device may keep of this module, to open its pages without network. ``hide`` = fields never written on the
    device (money: prices, amounts); ``paths`` = only the answers under these addresses (empty = all the module's);
    ``prices`` = the sums written in its texts are not the owner's money (the price of a house) and may stay;
    ``writes`` = «POST /api/x/*/done»: what the owner may do without network (``*`` = one piece of the address). It waits
    on the device and leaves by itself, once, with the time it happened (``hestia_common.occurred``). Only things that
    are still right hours later: never a command (a light, a send) or something whose answer the page needs.
    ``ready`` = what the pages read when they open, exactly as they ask it («/api/x/today?date={day}», ``{day}`` = today
    and tomorrow, ``{day-30}`` = 30 days before, ``{month_first}``/``{month_last}`` = the weeks of a month calendar): the site and the app take it by themselves, so a page never opened, and the day after, open too.
    ``each`` = the same for what opens from a list (:func:`each_of`): without it a piece or a house never opened would be missing without network.
    Expenses, costs and bank data never stay on a device: a module that has only those declares nothing."""
    return {"hide": sorted(set(hide or [])), "paths": list(paths or []), **({"prices": True} if prices else {}),
            "writes": list(writes or []), **({"ready": list(ready)} if ready else {}), **({"each": list(each)} if each else {})}


def each_of(source: str, *take: str, rows: str = "items", pictures: list[str] | None = None,
            where: dict | None = None) -> dict:
    """One of ``on_device(each=…)``: for every row of the answer ``source`` (its list is under ``rows``, «days.items» = the
    items of every day; only the rows with the values of ``where``) the device takes the addresses ``take`` and the ``pictures``; ``{id}`` = a field of the row, a list
    of values (``{photos}``) gives one address each. ``source`` is one of ``ready``."""
    return {"source": source, "rows": rows, "take": list(take), **({"where": dict(where)} if where else {}), **({"pictures": list(pictures)} if pictures else {})}


class PluginClient:
    """Builds the module's manifest, serves it and the bundle files, and gives the Hub capabilities."""

    def __init__(self, module: str, *, title: str, icon: str = "", color: str = "", description: str = "",
                 dist: str | os.PathLike | None = None, version: str = "", kind: str = "domain"):
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {sorted(KINDS)}")
        self.module = module.strip().lower()
        self.kind = kind
        self.title = title
        self.icon = icon
        self.color = color
        self.description = description
        self.dist = Path(dist) if dist else None
        self.version = version or os.getenv("SERVICE_VERSION", "") or "1.0.0"
        self._clients: dict[str, dict] = {}
        self._connections: Any = None

    # ── declaring ──────────────────────────────────────────────────────────
    def client(self, client: str, *, entry: str = "", api_prefix: str = "/api/ui/", **contributions: list) -> "PluginClient":
        """Contributions for one client (``webui``, ``telegram``…): lists keyed by type
        (``page``/``pages``, ``widget``/``widgets``, ``quick_action``/``quick_actions``,
        ``settings_panel``/``settings_panels``)."""
        if client not in CLIENTS:
            raise ValueError(f"unknown client {client!r} (known: {sorted(CLIENTS)})")
        if not api_prefix.startswith("/api/") or not api_prefix.endswith("/"):
            raise ValueError("api_prefix must look like /api/<something>/")
        block: dict[str, Any] = {"entry": f"/ui/{client}/{entry}" if entry else "", "api_prefix": api_prefix,
                                 "sdk": SDK_VERSION}
        keep = contributions.pop("offline", None)
        if keep:
            block["offline"] = keep
        for key, items in contributions.items():
            kind = key[:-1] if key.endswith("s") else key
            if kind not in UI_KINDS:
                raise ValueError(f"unknown contribution type {key!r}")
            block[kind] = list(items or [])
        self._validate(client, block)
        self._clients[client] = block
        return self

    def webui(self, *, entry: str, api_prefix: str = "/api/ui/", pages: list | None = None,
              widgets: list | None = None, quick_actions: list | None = None,
              settings_panels: list | None = None, searches: list | None = None,
              offline: dict | None = None) -> "PluginClient":
        """``offline`` = :func:`on_device` when the owner's devices may keep this module's answers (dossier
        ``2026-12-24-app-on-phone-and-tablet``). Without it nothing of the module stays on a device."""
        extra = {"settings_panel": settings_panels} if settings_panels else {}
        if searches:
            extra["search"] = searches
        if offline:
            extra["offline"] = offline
        return self.client("webui", entry=entry, api_prefix=api_prefix, page=pages or [],
                           widget=widgets or [], quick_action=quick_actions or [], **extra)

    def connections(self, connections: Any) -> "PluginClient":
        """The module's connectors (``hestia_common.connections.Connections``) in the WebUI manifest, as the catalog
        type ``connection``: the static list (label, group, search words) is read at every manifest, the live state
        comes from ``<api_prefix>connections``. Their prefix must be the plugin ``api_prefix``."""
        block = self._clients.get("webui")
        if block is None:
            raise ValueError(f"{self.module}: declare webui() before connections()")
        if connections.prefix != block["api_prefix"]:
            raise ValueError(f"{self.module}: connections prefix {connections.prefix!r} != api_prefix {block['api_prefix']!r}")
        self._connections = connections
        return self

    def _validate(self, client: str, block: dict) -> None:
        prefix = block["api_prefix"]
        elements_needed = bool(block.get("page") or block.get("widget") or block.get("settings_panel"))
        if elements_needed and not block["entry"]:
            raise ValueError(f"{self.module}/{client}: pages/widgets need a bundle entry")
        ids: set[str] = set()
        for kind in UI_KINDS:
            for item in block.get(kind, []):
                key = f"{kind}:{item['id']}"
                if key in ids:
                    raise ValueError(f"{self.module}/{client}: duplicate {key}")
                ids.add(key)
                el = item.get("element")
                if el is not None and (not _ELEMENT_RE.match(el) or not el.startswith(f"{self.module}-")):
                    raise ValueError(f"{self.module}: element {el!r} must be a custom element named '{self.module}-…'")
                for path in (item.get("path"), item.get("source"), (item.get("undo") or {}).get("path"),
                             (item.get("badge") or {}).get("source"), (item.get("tile") or {}).get("source")):
                    if path and not path.startswith(prefix):
                        raise ValueError(f"{self.module}: {path!r} outside api_prefix {prefix!r}")
        pages = {p["id"] for p in block.get("page", [])}
        for p in block.get("page", []):
            if p["parent"] and p["parent"] not in pages:
                raise ValueError(f"{self.module}: page {p['id']} has unknown parent {p['parent']!r}")
        for w in block.get("widget", []):
            if w["open_page"] and w["open_page"] not in pages:
                raise ValueError(f"{self.module}: widget {w['id']} opens unknown page {w['open_page']!r}")

    # ── manifest ───────────────────────────────────────────────────────────
    def _bundle_hash(self) -> str:
        if not self.dist or not self.dist.is_dir():
            return ""
        h = hashlib.sha1()
        for f in sorted(self.dist.rglob("*")):
            if f.is_file() and f.suffix in TEXT_FILES:
                st = f.stat()
                h.update(f"{f.relative_to(self.dist)}:{st.st_size}:{int(st.st_mtime)}".encode())
        return h.hexdigest()[:10]

    def _with_connections(self) -> dict:
        if self._connections is None:
            return self._clients
        clients = dict(self._clients)
        block = dict(clients["webui"])
        source = f"{block['api_prefix']}connections"
        block["connection"] = [{**c, "source": source} for c in self._connections.manifest()]
        clients["webui"] = block
        return clients

    def manifest(self) -> dict:
        body = {"module": self.module, "title": self.title, "icon": self.icon, "color": self.color,
                "description": self.description, "kind": self.kind, "clients": self._with_connections()}
        digest = hashlib.sha1((json.dumps(body, sort_keys=True) + self._bundle_hash()).encode()).hexdigest()[:10]
        return {**body, "version": f"{self.version}+{digest}"}

    def capabilities(self, base_url: str) -> dict:
        """Keys to merge into ``capabilities`` of the Hub registration (next to ``mcp_endpoint``).
        ``ui_version`` changes with the manifest or the bundle, so Hub refetches at once."""
        return {"ui_manifest": f"{base_url.rstrip('/')}/api/ui/manifest",
                "ui_version": self.manifest()["version"]}

    # ── HTTP ───────────────────────────────────────────────────────────────
    def file(self, client: str, name: str) -> tuple[str, str] | None:
        """(text, content type) of a bundle file, or None. Never leaves ``dist/<client>/``."""
        if not self.dist or client not in self._clients:
            return None
        base = (self.dist / client).resolve()
        target = (base / name).resolve()
        if base not in target.parents or target.suffix not in TEXT_FILES or not target.is_file():
            return None
        return target.read_text(encoding="utf-8"), TEXT_FILES[target.suffix]

    def router(self):
        from fastapi import APIRouter, Header, HTTPException
        from fastapi.responses import Response

        router = APIRouter()

        @router.get("/api/ui/manifest")
        def ui_manifest():
            return self.manifest()

        @router.get("/ui/{client}/{name:path}")
        def ui_file(client: str, name: str, if_none_match: str = Header(default="")):
            found = self.file(client, name)
            if not found:
                logger.info("event=plugin_file_missing module=%s client=%s file=%s", self.module, client, name)
                raise HTTPException(status_code=404, detail="file not found")
            text, ctype = found
            etag = '"' + hashlib.sha1(text.encode()).hexdigest()[:16] + '"'
            if if_none_match == etag:
                return Response(status_code=304)
            return Response(text, media_type=ctype, headers={"ETag": etag, "Cache-Control": "no-cache"})

        return router
