"""Lares — the house on Home Assistant («Home», dossier docs/work/2026-10-24-whole-cindy-brainstorm W5 A3).

A live mirror of the entities Marko cares about (lights, switches, covers, climate, sensors, scenes, the person),
fed by the Home Assistant websocket (push; a full read only on connect). Commands go to HA services. Favourites
(quick actions with a label and a room) live in Archive (``home-store``). The person entity chosen in the settings
(``lares.person``) becomes the presence signal ``home.present``: Chronos shows «Away from home» from it.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

from hestia_common.search import named
from hestia_common.module_kit import Invalid, NotFound, new_id, now_iso, number

from .ha import HAError
from hestia_common.errors import why
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_lares.service")

DOMAINS = ("light", "switch", "cover", "climate", "fan", "media_player", "lock", "scene", "script", "sensor",
           "binary_sensor", "person")
CONTROLS = ("light", "switch", "cover", "climate", "fan", "media_player", "lock", "scene", "script")
COMMANDS = {"on": "turn_on", "off": "turn_off", "toggle": "toggle", "open": "open_cover", "close": "close_cover",
            "lock": "lock", "unlock": "unlock"}
SERVICES = {"cover": {"on": "open_cover", "off": "close_cover", "open": "open_cover", "close": "close_cover", "toggle": "toggle"},
            "lock": {"on": "lock", "off": "unlock", "lock": "lock", "unlock": "unlock", "close": "lock", "open": "unlock"}}
RELOAD_SECONDS = 30            # while the push stream is down the house is read again, at most this often
PRESENCE_SECONDS = 6 * 3600    # «at home» is said again: the signal lasts a day and nobody may move for longer
LABELS = {"light": "Lights", "switch": "Sockets", "cover": "Shutters", "climate": "Climate", "fan": "Fans",
          "media_player": "Media", "lock": "Locks", "scene": "Scene", "script": "Actions", "sensor": "Sensors",
          "binary_sensor": "Sensors", "person": "People"}
STATE_WORDS = {"on": "on", "off": "off", "open": "f::open", "closed": "f::closed", "locked": "f::closed",
               "unlocked": "f::open", "home": "at home", "not_home": "away", "unavailable": "unreachable"}   # through tr


def slim(s: dict) -> dict:
    a = s.get("attributes") or {}
    eid = s.get("entity_id", "")
    return {"id": eid, "domain": eid.split(".")[0], "name": a.get("friendly_name") or eid, "state": s.get("state"),
            "unit": a.get("unit_of_measurement") or "", "device_class": a.get("device_class") or "",
            "brightness": a.get("brightness"), "temperature": a.get("current_temperature"),
            "changed_at": s.get("last_changed")}


class Home:
    def __init__(self, store, ha, get: Callable[[str, Any], Any], *, presence=None):
        self.store = store
        self.ha = ha
        self.get = get
        self.presence = presence
        self.entities: dict[str, dict] = {}
        self.connected = False
        self.live = False              # the push stream is up: the mirror is current by itself
        self._loaded = self._told = float("-inf")
        self._lock = threading.Lock()

    # ── mirror (websocket push) ─────────────────────────────────────────────
    def listening(self) -> None:
        """The push stream is up: one full read, then every change arrives by itself."""
        self.load()
        self.live = True

    def lost(self) -> None:
        self.live = self.connected = False

    def load(self) -> int:
        rows = [slim(s) for s in self.ha.states() if s.get("entity_id", "").split(".")[0] in DOMAINS]
        with self._lock:
            self.entities = {e["id"]: e for e in rows}
        self.connected, self._loaded = True, time.monotonic()
        self._presence(self.entities.get(self.get("lares.person", "") or ""))
        logger.info("event=lares_loaded entities=%d", len(rows))
        return len(rows)

    def changed(self, new_state: dict) -> None:
        e = slim(new_state)
        if e["domain"] not in DOMAINS:
            return
        if new_state.get("removed"):
            with self._lock:
                self.entities.pop(e["id"], None)
            return
        with self._lock:
            self.entities[e["id"]] = e
        me = self.get("lares.person", "") or ""
        if e["id"] == me:
            self._presence(e)
        elif me and time.monotonic() - self._told > PRESENCE_SECONDS:
            self._presence(self.entities.get(me))

    def _presence(self, person: dict | None) -> None:
        if self.presence and person and person["state"] not in (None, "unknown", "unavailable"):
            self._told = time.monotonic()
            self.presence.signal("home.present", person["state"] == "home",
                                 meta={"module": "lares", "source": "home"}, ttl_seconds=24 * 3600)

    def _ensure(self) -> None:
        if not self.ha.configured:
            raise Invalid(tr("the home is not linked: link Home Assistant in Connections"))
        if not self.entities or (not self.live and time.monotonic() - self._loaded > RELOAD_SECONDS):
            try:
                self.load()
            except HAError as exc:
                self.connected = False
                raise Invalid(str(exc)) from None

    # ── reading ─────────────────────────────────────────────────────────────
    def list(self, domain: str = "", query: str = "") -> list[dict]:
        self._ensure()
        q = query.strip().casefold()
        with self._lock:
            every = list(self.entities.values())
        rows = [e for e in every if (not domain or e["domain"] == domain)
                and (not q or q in e["name"].casefold() or q in e["id"])]
        return sorted(rows, key=lambda e: (e["domain"], e["name"].casefold()))

    def find(self, ref: str, domains: tuple[str, ...] = ()) -> dict:
        self._ensure()
        if ref in self.entities:
            if domains and self.entities[ref]["domain"] not in domains:
                raise Invalid(tr("{0} can only be looked at", self.entities[ref]["name"]))
            return self.entities[ref]
        hits = named(ref, (e for e in list(self.entities.values()) if not domains or e["domain"] in domains))
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise NotFound(tr("at home I can't find «{0}»", ref))
        raise Invalid(tr("several devices match: ") + ", ".join(h["name"] for h in hits[:6]))

    def status(self) -> dict:
        if not self.ha.configured:
            return {"configured": False, "connected": False}
        try:
            self._ensure()
        except Invalid as exc:
            return {"configured": True, "connected": False, "error": why(exc)}
        with self._lock:
            ents = list(self.entities.values())
        lights_on = [e["name"] for e in ents if e["domain"] == "light" and e["state"] == "on"]
        temps = [f"{e['name']} {e['state']}{e['unit']}" for e in ents
                 if e["domain"] == "sensor" and e["device_class"] == "temperature"][:6]
        open_ = [e["name"] for e in ents if e["domain"] == "binary_sensor" and e["device_class"] in
                 ("door", "window", "opening") and e["state"] == "on"]
        person = self.entities.get(self.get("lares.person", "") or "")
        return {"configured": True, "connected": self.connected, "entities": len(ents), "lights_on": lights_on,
                "temperatures": temps, "open": open_, "person": person["state"] if person else None,
                "favorites": self.favorites()}

    # ── commands ────────────────────────────────────────────────────────────
    def command(self, ref: str, command: str, value: Any = None) -> dict:
        if command not in COMMANDS:
            raise Invalid(tr("command: ") + ", ".join(COMMANDS))
        e = self.find(ref, CONTROLS)
        domain, service = e["domain"], COMMANDS[command]
        data: dict[str, Any] = {"entity_id": e["id"]}
        if domain in ("scene", "script"):
            service = "turn_on"
        elif domain == "lock" and command == "toggle":
            service = "unlock" if e["state"] == "locked" else "lock"
        elif domain in SERVICES:
            service = SERVICES[domain].get(command, "")
            if not service:
                raise Invalid(tr("{0}: use on, off or toggle", e['name']))
        elif domain == "light" and value not in (None, "") and command == "on":
            data["brightness_pct"] = max(1, min(100, number(value, tr("brightness"), whole=True)))
        elif domain == "climate" and value not in (None, ""):
            service, data["temperature"] = "set_temperature", number(value, tr("temperature"), low=5, high=95)
        elif command in ("open", "close", "lock", "unlock"):
            raise Invalid(tr("{0}: use on, off or toggle", e['name']))
        try:
            self.ha.call(domain, service, data)
        except HAError as exc:
            raise Invalid(str(exc)) from None
        logger.info("event=lares_command domain=%s service=%s", domain, service)
        back = domain not in ("scene", "script") and "temperature" not in data        # what the opposite command takes back
        return {"ok": True, "name": e["name"], "command": command, "reversible": back}

    def scene(self, ref: str) -> dict:
        e = self.find(ref, ("scene", "script"))
        return self.command(e["id"], "on")

    # ── favourites (quick actions) ──────────────────────────────────────────
    def favorites(self) -> list[dict]:
        self.store.refresh()
        return sorted(self.store.items("favorite"), key=lambda f: (f.get("room") or "", f.get("label") or ""))

    def add_favorite(self, entity: str, label: str = "", room: str = "", command: str = "toggle") -> dict:
        e = self.find(entity, CONTROLS)
        if command not in COMMANDS:
            raise Invalid(tr("command: ") + ", ".join(COMMANDS))
        fid = new_id("f")
        data = {"entity_id": e["id"], "label": (label or e["name"])[:60], "room": room[:40], "command": command,
                "at": now_iso()}
        self.store.upsert("favorite", fid, data, ref_id=e["id"])
        return {**data, "id": fid}

    def run_favorite(self, fid: str) -> dict:
        self.store.refresh()
        f = self.store.data("favorite", fid)
        if not f:
            raise NotFound(tr("quick action not found"))
        return self.command(f["entity_id"], f.get("command") or "toggle")

    def delete_favorite(self, fid: str) -> dict:
        if not self.store.delete("favorite", fid):
            raise NotFound(tr("quick action not found"))
        return {"deleted": True}

    @staticmethod
    def say(e: dict) -> str:
        if e["domain"] == "sensor":
            return f"{e['state']}{e['unit']}"
        return tr(STATE_WORDS.get(str(e["state"]), str(e["state"])))
