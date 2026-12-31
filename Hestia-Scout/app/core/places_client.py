"""The owner's places on the map (Home, Work, the gym…), their pins: the setting ``themis.personal.places``, the same
list as Settings. A pin has a name, an icon and a position. Hecate owns the maps: it finds an address, and says how long
the real way to a pin takes (``around``), through Hub. A place saved with a town only is shown in the middle of the town
and is not ``exact``: no distance is told from it.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
import unicodedata

import requests

from core import scout_settings

logger = logging.getLogger("hestia_scout.places")

_KEEP_SECONDS = 1800
_RETRY_SECONDS = 60
_WRITTEN_SECONDS = 20
ICONS = {"home": "🏠", "work": "💼"}
PICKS = ["📍", "🏠", "💼", "👪", "🏋️", "🏊", "🎓", "🚉", "🛒", "🏥", "🌳", "⚽", "🍽️", "❤️"]        # offered on the page; any other can be typed
SERVICE_ICONS = {"supermarket": "🛒", "pharmacy": "💊", "station": "🚉", "gym": "🏋️", "hospital": "🏥"}
MOST = 40
_lock = threading.Lock()
_cache: dict = {"for": None, "until": 0.0, "rows": {}}
_written: dict = {"rows": None, "until": 0.0}      # just saved here: the settings come back a moment later


class PinError(Exception):
    """In words for the owner is up to who catches it: ``code`` = name | place | full | saved | unknown."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _saved() -> list[dict]:
    if _written["rows"] is not None and time.time() < _written["until"]:
        return _written["rows"]
    rows = scout_settings.settings.get(scout_settings.PLACES)
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _exact(row: dict) -> bool:
    return isinstance(row.get("lat"), (int, float)) and isinstance(row.get("lon"), (int, float))


def places() -> list[dict]:
    """``[{id, name, icon, kind, address, lat, lon, exact}]``; one that nobody can find is not on the map."""
    saved = _saved()
    towns = _towns(saved) if any(not _exact(r) for r in saved) else {}
    out = []
    for r in saved:
        key = str(r.get("id") or r.get("name") or "")
        at = (r["lat"], r["lon"]) if _exact(r) else towns.get(key)
        if at:
            kind = r.get("kind") or "other"
            out.append({"id": key, "name": r.get("name") or r.get("address") or "", "icon": r.get("icon") or ICONS.get(kind, "📍"),
                        "kind": kind, "address": r.get("address") or "", "lat": float(at[0]), "lon": float(at[1]), "exact": _exact(r)})
    return out


def _towns(saved: list[dict]) -> dict[str, tuple]:
    """The middle of the town of the places without a position; the last answer is kept when the next one fails."""
    with _lock:
        same = _cache["for"] == saved
        if same and time.time() < _cache["until"]:
            return _cache["rows"]
        _cache.update({"for": list(saved), "until": time.time() + _RETRY_SECONDS})      # one asks, the others go on
        old = _cache["rows"] if same else {}
    payload = hecate("GET", "weather/places", timeout=7)
    rows = payload.get("places") if payload else None
    with _lock:
        if isinstance(rows, list):
            old = {str(r.get("id") or r.get("name")): (r["lat"], r["lon"]) for r in rows if r.get("lat") is not None and r.get("lon") is not None}
            _cache["until"] = time.time() + _KEEP_SECONDS
        _cache["rows"] = old
    return old


def hecate(method: str, path: str, *, query: dict | None = None, body: dict | None = None, timeout: float = 10) -> dict | None:
    """One call to Hecate through Hub; None (and a line in the log) when it does not answer."""
    hub = os.getenv("HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
    try:
        answer = requests.post(f"{hub}/route/hecate/api/gateway/{path}", timeout=timeout + 1, json={
            "method": method, "headers": {}, "query": query or {}, "body": body, "timeout_seconds": timeout}).json()
        payload = answer.get("payload")
        if int(answer.get("status_code") or 500) >= 400 or not isinstance(payload, dict):
            raise ValueError(f"status {answer.get('status_code')}")
        return payload
    except (requests.RequestException, ValueError, AttributeError) as exc:
        logger.warning("[🔄] event=scout_maps_call_failed path=%s error=%s fallback=without", path, type(exc).__name__)
        return None


# ── the owner (on the map) and the assistant (in chat) change them the same way ────────────────────────────────────
def _slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-") or "place"


def _find(rows: list[dict], which: str) -> dict | None:
    w = which.strip().casefold()
    return next((r for r in rows if w and w in (str(r.get("id") or "").casefold(), str(r.get("name") or "").casefold())), None)


def _write(rows: list[dict], reason: str) -> None:
    if not scout_settings.settings.put(scout_settings.PLACES, rows, reason=reason):
        raise PinError("saved")
    _written.update({"rows": rows, "until": time.time() + _WRITTEN_SECONDS})


def set_pin(name: str = "", *, which: str = "", icon: str = "", address: str = "", lat: float | None = None,
            lon: float | None = None, kind: str = "other", reason: str = "house hunting map") -> dict:
    """Add a pin, or change the one called ``which`` (default: the one with this name). A new address is looked up on
    the map; a point (``lat``, ``lon``) is taken as it is."""
    rows = [dict(r) for r in _saved()]
    name, address = " ".join(name.split())[:40], " ".join(address.split())[:200]
    old = _find(rows, which or name)
    if which and not old:
        raise PinError("unknown")
    if not old and not name:
        raise PinError("name")
    same_name = _find(rows, name) if name else None
    if same_name and old and same_name is not old:
        raise PinError("name")
    moved = lat is not None and lon is not None
    if not moved and address and (not old or address != old.get("address") or not _exact(old)):
        found = hecate("GET", "maps/find", query={"q": address}, timeout=30)
        if not found or found.get("lat") is None:
            raise PinError("place")
        lat, lon, moved = found["lat"], found["lon"], True
    if not old:
        if not moved:
            raise PinError("place")
        if len(rows) >= MOST:
            raise PinError("full")
        used, new_id, n = {str(r.get("id")) for r in rows}, _slug(name), 2
        while new_id in used:
            new_id, n = f"{_slug(name)}-{n}", n + 1
        old = {"id": new_id, "address": "", "kind": kind if kind in ICONS else "other"}
        rows.append(old)
    if name:
        old["name"] = name
    if icon.strip():
        old["icon"] = icon.strip()[:8]
    if moved:
        old.update({"lat": round(float(lat), 6), "lon": round(float(lon), 6), "address": address})
    _write(rows, reason)
    logger.info("event=scout_pin_saved pins=%d", len(rows))
    return old


def remove_pin(which: str, reason: str = "house hunting map") -> dict:
    rows = _saved()
    gone = _find(rows, which)
    if not gone:
        raise PinError("unknown")
    _write([r for r in rows if r is not gone], reason)
    logger.info("event=scout_pin_removed pins=%d", len(rows) - 1)
    return gone


def around(lat: float, lon: float) -> dict | None:
    """The real way from a house to the exact pins and to the services nearby; None when the maps do not answer."""
    pins = [p for p in places() if p["exact"]]
    answer = hecate("POST", "maps/around", timeout=100, body={
        "lat": lat, "lon": lon, "places": [{"id": p["id"], "lat": p["lat"], "lon": p["lon"]} for p in pins]})
    if not answer:
        return None
    by_id = {p["id"]: p for p in pins}
    return {"complete": bool(answer.get("complete")), "services": [{**s, "icon": SERVICE_ICONS.get(s.get("kind"), "📍")} for s in answer.get("services") or []],
            "places": [{**by_id[r["id"]], "car": r.get("car"), "foot": r.get("foot")} for r in answer.get("places") or [] if r.get("id") in by_id]}
