"""Central settings client — every module declares its settings to Themis and reads them back.

Themis (``/api/settings*``, via Hub) is the one place where Hestia's settings live:
modules **declare** what they accept (type, default, options, ranges…), the user and
the assistant change values from any client, Archive stores them.

    from hestia_common.settings_client import SettingsClient, setting, preset

    settings = SettingsClient("argus")
    settings.declare([
        setting("argus.poll.interval", "Check interval", "int", 30, group="Checks",
                help="How often (seconds) module health is checked.", min=5, max=600, unit="s"),
        setting("argus.remediate.enabled", "Automatic remedy", "bool", False, group="Remedy"),
        setting("argus.remediate.dry_run", "Simulation only", "bool", True, group="Remedy",
                depends_on={"key": "argus.remediate.enabled", "equals": True}),
    ], presets=[preset("calm", "Calm", group="Checks", values={"argus.poll.interval": 120})])
    app.include_router(settings.router())          # GET /api/settings/effective, POST /api/settings/reload
    settings.start()                               # on startup: background load + hourly re-assert
    settings.get("argus.poll.interval")            # effective value (stored → default)
    settings.on_change(lambda changed: ...)        # live settings changed by the user

Semantics
- ``apply="live"``: a new value is used at once (``get`` returns it, ``on_change`` fires).
- ``apply="restart"``: the value loaded at startup stays effective until the module restarts;
  Themis compares stored vs effective and shows "restart needed" to every client.
- Themis unreachable → defaults, ``[🔄]`` log; registration retried in background, values applied
  when it answers (restart settings then wait for a restart, honestly reported).
- Secrets and infrastructure (URLs, ports, paths, tokens) are NOT settings: they stay in env.

Definition scopes: ``system`` (one value for Hestia) or ``user`` (layered values:
profile → client → session, e.g. chat tone). Modules read ``system`` values with ``get``;
``user`` values are resolved by the clients through Themis.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any, Callable

import requests

from hestia_common import identity

logger = logging.getLogger("hestia_common.settings")

TYPES = {"enum", "bool", "int", "float", "string", "text", "model", "time", "duration", "list", "object"}
APPLY = {"live", "restart"}
SCOPES = {"system", "user"}
ORACLE_ACCESS = {"propose", "read", "none"}


def _hub_default() -> str:
    return os.getenv("HUB_API_URL", "http://hestia_hub:19001/api")


def setting(key: str, label: str, type: str, default: Any, *, group: str = "General", help: str = "",
            options: list | None = None, min: float | None = None, max: float | None = None,
            unit: str = "", apply: str = "live", scope: str = "system", depends_on: dict | None = None,
            oracle: str = "propose", advanced: bool = False, order: int = 0,
            options_source: str = "", fields: dict | None = None, row: str = "", column: str = "",
            editor: str = "", ends: tuple[str, str] | None = None, technical: bool = False) -> dict:
    """Build one setting definition (validated by Themis against its type).

    ``options``: for ``enum`` a list of values or ``(value, label)`` pairs.
    ``options_source``: GET path on the owning module (or ``<module>:/path`` on another one) returning dynamic options
    (e.g. models of a provider) as ``{"options": [{"value", "label"}]}``.
    ``fields``: for ``object`` the sub-fields (each a ``setting``-like dict without key).
    ``row``/``column``: optional table layout hint — settings of one group sharing rows and columns are
    shown by clients as a grid (e.g. row "Code", column "Model"); ``label`` stays the full name.
    ``editor``: optional name of a dedicated client editor for an ``object`` value (e.g. ``llm_chains``), or a
    finer control for a plain type (``date`` = a date picker for a ``string`` stored as YYYY-MM-DD); clients without
    it show the generic editor.
    ``ends``: for a ``float`` between ``min`` and ``max``, the words at the two ends of its slider (e.g. «More
    messages», «Only the most useful»): clients show a slider instead of a bare number.
    ``technical``: a knob for whoever develops or debugs Hestia (timeouts, caches, buffers, internal thresholds, log
    level): not on the Settings page, listed in System › Technical settings and still open to the assistant. Implies
    ``advanced`` for clients that do not know the level.
    ``oracle``: what the assistant may do — ``propose`` (default, always confirmed by the user),
    ``read``, or ``none`` for safety switches.
    """
    if type not in TYPES:
        raise ValueError(f"unknown setting type {type!r}")
    if apply not in APPLY or scope not in SCOPES or oracle not in ORACLE_ACCESS:
        raise ValueError(f"bad apply/scope/oracle for {key}")
    if (want := {"list": list, "object": dict}.get(type)) and default is not None and not isinstance(default, want):
        raise ValueError(f"the default of {key} is not a {type}: no value of its kind could ever be saved")
    opts = None
    if options is not None:
        opts = [{"value": o[0], "label": o[1]} if isinstance(o, (tuple, list)) else
                (o if isinstance(o, dict) else {"value": o, "label": str(o)}) for o in options]
    out = {"key": key, "label": label, "type": type, "default": default, "group": group, "help": help,
           "apply": apply, "scope": scope, "oracle": oracle, "advanced": bool(advanced or technical), "order": int(order)}
    if technical:
        out["technical"] = True
    for name, value in (("options", opts), ("min", min), ("max", max), ("unit", unit or None),
                        ("depends_on", depends_on), ("options_source", options_source or None),
                        ("fields", fields), ("row", row or None), ("column", column or None),
                        ("editor", editor or None), ("ends", list(ends) if ends else None)):
        if value is not None:
            out[name] = value
    return out


def translated(definition: dict, lang: str) -> dict:
    """A copy of a declared setting (or preset) with the texts people read in ``lang`` (``hestia_common.i18n``):
    label, help, group, unit and the labels of static options. Keys and values never change."""
    from hestia_common import i18n
    out = dict(definition)
    if out.get("unit"):
        out["unit_id"] = out["unit"]      # the declared unit, untranslated: clients convert durations with it
    for name in ("label", "help", "group", "unit"):
        if isinstance(out.get(name), str) and out[name]:
            out[name] = i18n.t(out[name], lang=lang)
    if isinstance(out.get("ends"), list):
        out["ends"] = [i18n.t(e, lang=lang) if isinstance(e, str) else e for e in out["ends"]]
    if isinstance(out.get("options"), list):
        out["options"] = [dict(o, label=i18n.t(o["label"], lang=lang)) if isinstance(o, dict) and
                          isinstance(o.get("label"), str) else o for o in out["options"]]
    return out


def preset(id: str, label: str, *, group: str, values: dict, help: str = "") -> dict:
    """A named bundle of values for one group (e.g. Cheap / Quality)."""
    return {"id": id, "label": label, "group": group, "values": dict(values), "help": help}


# Personal settings shared by every module: Themis owns them, modules read them with ``follow_personal()``.
# A module never declares its own copy (no ``<module>.week_start`` / ``<module>.currency``).
PERSONAL: dict[str, dict] = {d["key"]: d for d in (
    setting("themis.personal.week_start", "Week start", "enum", "monday", group="Personal",
            options=[("monday", "Monday"), ("sunday", "Sunday")],
            help="For all «N times a week» goals and weekly statistics."),
    setting("themis.personal.currency", "Currency", "enum", "EUR", group="Personal",
            options=[("EUR", "Euro (€)"), ("CHF", "Swiss franc"), ("USD", "Dollar"), ("GBP", "Pound sterling")],
            help="Prices and expenses in every module."),
    setting("themis.personal.places", "alt::Places", "list", [], group="Personal", editor="places",
            options_source="hecate:/api/gateway/weather/places",
            help="Your places (Home, Work, Gym…): one is Home, the default place for the weather; the agenda and the workouts recognise events at these places. The city is enough, or the address with the city."),
    setting("themis.personal.birth_date", "Date of birth", "string", "", group="Personal", editor="date",
            help="Your birthday goes into the special events (you can change it there too)."),
    # Who you are and who the assistant is (docs/work/2026-11-12-identity-and-proactivity): read by every prompt
    # that speaks to the owner through ``hestia_common.identity``.
    setting("themis.personal.owner_name", "Your name", "string", "", group="You and the assistant", order=1,
            help="Your name. The assistant knows it is yours and calls you by name."),
    setting("themis.personal.owner_call", "What you want to be called", "string", "", group="You and the assistant",
            order=2, help="A nickname or short name. Empty = your name."),
    setting("themis.personal.assistant_name", "Assistant's name", "string", "Hestia",
            group="You and the assistant", order=3,
            help="The name it introduces itself with and answers to in chat, by voice and in notifications."),
    setting("themis.personal.assistant_gender", "The assistant is", "enum", "she", group="You and the assistant",
            order=4, options=[("she", "A woman"), ("he", "A man")],
            help="Changes how it talks about itself (as a woman or a man)."),
    setting("themis.personal.language", "Language", "enum", identity.DEFAULT_LANGUAGE, group="You and the assistant",
            order=5, options=list(identity.NATIVE_NAMES.items()),
            help="The language of notifications, recaps and the messages the assistant writes to you on its own. In chat it answers in the language you write in."),
)}
PERSONAL["themis.personal.places"]["item"] = {
    "type": "object", "label": "Place",
    "fields": {"id": {"type": "string", "label": "Id"}, "name": {"type": "string", "label": "Name"},
               "address": {"type": "string", "label": "Address or city"},
               "icon": {"type": "string", "label": "Icon"},
               "kind": {"type": "enum", "label": "Type", "options": [{"value": "home", "label": "Home"},
                                                                    {"value": "work", "label": "Work"},
                                                                    {"value": "other", "label": "Other"}]},
               "lat": {"type": "float", "label": "Latitude", "min": -90, "max": 90},
               "lon": {"type": "float", "label": "Longitude", "min": -180, "max": 180}},
}


def week_start_index(value: Any) -> int:
    """``themis.personal.week_start`` → Python weekday of the first day (0 = Monday, 6 = Sunday)."""
    return 6 if str(value or "").lower() == "sunday" else 0


class SettingsClient:
    """Declares one module's settings to Themis and keeps their effective values."""

    def __init__(self, owner: str, hub_api_url: str | None = None):
        self.owner = owner
        self.hub = (hub_api_url or _hub_default()).rstrip("/")
        self._defs: dict[str, dict] = {}
        self._presets: list[dict] = []
        self._effective: dict[str, Any] = {}     # what the module really uses now
        self._stored: dict[str, Any] = {}        # last values received from Themis
        self._orphans: dict[str, Any] = {}       # stored values of keys no longer declared (for migrations)
        self._callbacks: list[Callable[[dict], None]] = []
        self._lock = threading.Lock()
        self._loaded = False
        self._started = False
        self._user_cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
        self._follows: dict[str, Any] = {}       # other owners' keys this module reads (key → default)
        self._shared: dict[str, Any] = {}
        self.first_load = False                  # True while ``on_change`` tells the values read at start, not a change

    # ── declaration ─────────────────────────────────────────────────────────
    def follow(self, defaults: dict[str, Any]) -> "SettingsClient":
        """Read settings owned by someone else (``{key: default}``), e.g. the personal ones
        (:data:`PERSONAL`). Themis answers them on register and pushes their changes; ``get`` reads them."""
        for key, default in (defaults or {}).items():
            self._follows[key] = default
            self._shared.setdefault(key, default)
        return self

    def follow_personal(self) -> "SettingsClient":
        """The personal settings every module shares (week start, currency…), owned by Themis."""
        from hestia_common import i18n
        i18n.use(self.get)       # fixed texts of this process follow the owner's language (i18n.t)
        return self.follow({k: d["default"] for k, d in PERSONAL.items()})

    def _shared_changed(self, shared: dict | None) -> dict[str, Any]:
        """Take followed values from Themis (missing → default); ``on_change`` gets the changed ones."""
        if not self._follows:
            return {}
        changed: dict[str, Any] = {}
        with self._lock:
            for key, default in self._follows.items():
                value = (shared or {}).get(key, default)
                if self._shared.get(key) != value:
                    self._shared[key] = value
                    changed[key] = value
        if changed:
            logger.info("event=settings_shared_applied owner=%s keys=%s", self.owner, ",".join(sorted(changed)))
            for cb in list(self._callbacks):
                try:
                    cb(dict(changed))
                except Exception as exc:
                    logger.warning("event=settings_callback_failed owner=%s error=%s", self.owner, exc)
        return changed

    def declare(self, definitions: list[dict], presets: list[dict] | None = None) -> "SettingsClient":
        for d in definitions:
            if not str(d.get("key", "")).startswith(f"{self.owner}."):
                raise ValueError(f"setting {d.get('key')!r} must start with '{self.owner}.'")
            self._defs[d["key"]] = d
            self._effective.setdefault(d["key"], d.get("default"))
        self._presets.extend(presets or [])
        return self

    def declare_log_level(self) -> "SettingsClient":
        """Standard ``<owner>.log.level`` setting (live): replaces the LOG_LEVEL env var."""
        key = f"{self.owner}.log.level"
        boot = str(os.getenv("LOG_LEVEL", "INFO")).upper()   # level the service starts with (default)
        self.declare([setting(key, "Log level", "enum", boot if boot in {"TRACE", "DEBUG", "INFO", "WARNING",
                                                                                "ERROR"} else "INFO",
                              group="Diagnostics", technical=True,
                              options=[("TRACE", "Trace (most detail)"), ("DEBUG", "Debug (everything)"),
                                       ("INFO", "Normal"),
                                       ("WARNING", "Warnings only"), ("ERROR", "Errors only")],
                              help="How much detail the module writes in the logs.", order=900)])

        def _apply(changed: dict) -> None:
            if key in changed:
                from .logging_utils import set_log_level
                set_log_level(str(changed[key]))
        self.on_change(_apply)
        return self

    def on_change(self, callback: Callable[[dict], None]) -> None:
        """``callback({key: value})`` after live settings changed."""
        self._callbacks.append(callback)

    # ── reading ─────────────────────────────────────────────────────────────
    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            if key in self._effective:
                return self._effective[key]
            if key in self._shared:
                return self._shared[key]
        d = self._defs.get(key)
        return d.get("default") if d else default

    def values(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._effective)

    def stored(self) -> dict[str, Any]:
        """Values the user actually stored (declared keys only; missing = default)."""
        with self._lock:
            return dict(self._stored)

    def orphans(self) -> dict[str, Any]:
        """Stored values of keys this module no longer declares — read by one-time migrations."""
        with self._lock:
            return dict(self._orphans)

    def pending_restart(self) -> list[str]:
        with self._lock:
            return sorted(k for k, v in self._stored.items()
                          if k in self._defs and self._defs[k].get("apply") == "restart"
                          and self._effective.get(k) != v)

    # ── transport ───────────────────────────────────────────────────────────
    def _call(self, method: str, path: str, body: dict | None = None, query: dict | None = None,
              timeout: float = 6) -> tuple[int, Any]:
        resp = requests.post(
            f"{self.hub}/route/themis/{path.lstrip('/')}",
            json={"method": method, "headers": {}, "query": query or {}, "body": body,
                  "timeout_seconds": timeout},
            timeout=timeout + 3)
        resp.raise_for_status()
        routed = resp.json() or {}
        return int(routed.get("status_code", 500)), routed.get("payload")

    # ── applying values ─────────────────────────────────────────────────────
    def apply(self, stored: dict[str, Any], *, initial: bool = False) -> dict[str, Any]:
        """Take stored values from Themis. Keys missing from ``stored`` fall back to their default.
        Returns the live changes applied (also passed to ``on_change``)."""
        changed: dict[str, Any] = {}
        with self._lock:
            self._stored = {k: v for k, v in (stored or {}).items() if k in self._defs}
            self._orphans = {k: v for k, v in (stored or {}).items() if k not in self._defs}
            for key, d in self._defs.items():
                value = self._stored.get(key, d.get("default"))
                if self._effective.get(key) == value:
                    continue
                if initial or d.get("apply") == "live":
                    self._effective[key] = value
                    changed[key] = value
            self._loaded = True
        self.first_load = initial
        if changed and not initial:
            logger.info("event=settings_applied owner=%s keys=%s", self.owner, ",".join(sorted(changed)))
        for cb in list(self._callbacks):   # also on the initial load: modules apply what they read
            if changed:
                try:
                    cb(dict(changed))
                except Exception as exc:
                    logger.warning("event=settings_callback_failed owner=%s error=%s", self.owner, exc)
        self.first_load = False
        return changed

    def register(self) -> bool:
        """Declare definitions + presets; Themis answers with the stored values."""
        try:
            status, payload = self._call("POST", "api/settings/register", body={
                "owner": self.owner, "definitions": list(self._defs.values()), "presets": self._presets,
                "effective": self.values(), "follows": sorted(self._follows)})
        except Exception as exc:
            logger.warning("[🔄] event=settings_register_failed owner=%s error=%s fallback=defaults",
                           self.owner, exc)
            return False
        if not status or status >= 400 or not isinstance(payload, dict):
            logger.warning("[🔄] event=settings_register_rejected owner=%s status=%s", self.owner, status)
            return False
        self.apply(payload.get("values") or {}, initial=not self._loaded)
        self._shared_changed(payload.get("shared"))
        logger.info("event=settings_registered owner=%s definitions=%d", self.owner, len(self._defs))
        return True

    def start(self, *, retry_seconds: float = 60, refresh_seconds: float = 3600,
              blocking: bool = False) -> threading.Thread | None:
        """Register in background (first load, then hourly re-assert: Themis keeps the schema in
        memory, so this also restores it after a Themis restart). ``blocking`` does the first
        attempt inline (use it only when values are needed before serving)."""
        if self._started:
            return None
        self._started = True
        first = self.register() if blocking else None

        def _loop():
            ok = first if first is not None else self.register()
            wait = 2.0      # when everything starts together Themis is a few seconds late: until then a module uses defaults
            while True:
                time.sleep(refresh_seconds if ok else min(wait, retry_seconds))
                wait = 2.0 if ok else wait * 2
                ok = self.register()

        thread = threading.Thread(target=_loop, daemon=True, name=f"settings-register-{self.owner}")
        thread.start()
        return thread

    def user_values(self, *, client: str = "", session: str = "", ttl: float = 20) -> dict[str, Any]:
        """This module's ``scope="user"`` settings resolved for a conversation (session → client →
        profile → default). Short cache; Themis down → defaults with a ``[🔄]`` log."""
        defaults = {k: d.get("default") for k, d in self._defs.items() if d.get("scope") == "user"}
        if not defaults:
            return {}
        cache_key = (client or "", session or "")
        hit = self._user_cache.get(cache_key)
        if hit and time.monotonic() - hit[0] < ttl:
            return dict(hit[1])
        try:
            status, payload = self._call("GET", "api/settings", query={
                "module": self.owner, "client": client or "", "session": session or "", "status": "false"}, timeout=3)
            if status >= 400 or not isinstance(payload, dict):
                raise RuntimeError(f"status {status}")
            values = dict(defaults)
            values.update({i["key"]: i.get("value") for i in payload.get("items") or []
                           if isinstance(i, dict) and i.get("key") in defaults})
        except Exception as exc:
            logger.warning("[🔄] event=settings_user_values_failed owner=%s error=%s fallback=defaults",
                           self.owner, exc)
            self._user_cache[cache_key] = (time.monotonic(), defaults)   # don't retry on every message
            return dict(defaults)
        if len(self._user_cache) > 500:
            self._user_cache.clear()
        self._user_cache[cache_key] = (time.monotonic(), values)
        return dict(values)

    def catalog(self) -> dict[str, dict]:
        """Every setting of every module as Themis shows it (label, type, options, value), by key. For a page that puts
        other modules' settings in a sentence; raises when Themis does not answer."""
        status, payload = self._call("GET", "api/settings", query={"status": "false"})
        if status >= 400 or not isinstance(payload, dict):
            raise RuntimeError(f"status {status}")
        return {i["key"]: i for i in payload.get("items") or [] if isinstance(i, dict) and i.get("key")}

    def forget_user_values(self, *, client: str = "", session: str = "") -> None:
        """Drop the cached values of a conversation (after the user changed them here)."""
        self._user_cache.pop((client or "", session or ""), None)

    def put(self, key: str, value: Any, *, actor: str = "user", reason: str = "",
            scope: str | None = None, scope_id: str | None = None) -> bool:
        """Persist a change the USER made through this module's own UI/command (e.g. a Telegram
        command): Themis validates, stores and pushes it back. Never for the module's own choices.
        ``scope``/``scope_id`` for user settings: ``profile`` · ``client``/<client> · ``session``/<id>.
        False = not saved, and ``refusal`` holds why when Themis answered («» = it did not answer)."""
        self.refusal = ""
        try:
            status, payload = self._call("PUT", f"api/settings/key/{key}",
                                         body={"value": value, "actor": actor, "reason": reason,
                                               "scope": scope, "scope_id": scope_id})
        except Exception as exc:
            logger.warning("[🔄] event=settings_put_failed owner=%s key=%s error=%s", self.owner, key, exc)
            return False
        self._user_cache.clear()
        if status >= 400:
            logger.warning("event=settings_put_rejected owner=%s key=%s status=%s detail=%s",
                           self.owner, key, status, str(payload)[:200])
            detail = payload.get("detail") if isinstance(payload, dict) else ""
            self.refusal = detail if isinstance(detail, str) and status < 500 else ""
            return False
        return True

    def took(self, key: str, value: Any) -> None:
        """A value just accepted by Themis (``put``), used at once: who saves and reads again must not see the old one
        while the push is on its way."""
        with self._lock:
            if key in self._defs and self._defs[key].get("apply") == "live":
                self._stored[key] = value
                self._effective[key] = value

    # ── standard endpoints ──────────────────────────────────────────────────
    def router(self):
        """``GET /api/settings/effective`` and ``POST /api/settings/reload`` for Themis."""
        from fastapi import APIRouter

        router = APIRouter()

        @router.get("/api/settings/effective")
        def settings_effective():
            return {"owner": self.owner, "loaded": self._loaded, "values": self.values(),
                    "shared": dict(self._shared), "pending_restart": self.pending_restart()}

        @router.post("/api/settings/reload")
        def settings_reload(body: dict | None = None):
            values = (body or {}).get("values")
            if isinstance(values, dict):
                changed = self.apply(values, initial=not self._loaded)
                if isinstance((body or {}).get("shared"), dict):
                    changed = {**changed, **self._shared_changed(body["shared"])}
            else:  # no values given: fetch them (register answers with the stored values)
                before = self.values()
                self.register()
                changed = {k: v for k, v in self.values().items() if before.get(k) != v}
            return {"owner": self.owner, "applied": sorted(changed), "pending_restart": self.pending_restart()}

        return router
