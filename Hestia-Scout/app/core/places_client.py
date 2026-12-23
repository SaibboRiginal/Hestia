"""The owner's places (Home, Work…) with their position: the setting ``themis.personal.places``, resolved on the map
by the module that owns the maps and the weather (Hecate), through Hub. Kept for half an hour; nothing answers = no
distances, never an error."""
from __future__ import annotations

import logging
import os
import threading
import time

import requests

from core import scout_settings

logger = logging.getLogger("hestia_scout.places")

_KEEP_SECONDS = 1800
_RETRY_SECONDS = 60
_lock = threading.Lock()
_cache: dict = {"for": None, "until": 0.0, "rows": []}


def places() -> list[dict]:
    """``[{name, kind, lat, lon}]``; the last answer is kept when the next one fails."""
    saved = scout_settings.settings.get(scout_settings.PLACES) or []
    if not saved:
        return []
    with _lock:
        same = _cache["for"] == saved
        if same and time.time() < _cache["until"]:
            return _cache["rows"]
        _cache.update({"for": saved, "until": time.time() + _RETRY_SECONDS})      # one asks, the others go on
        old = _cache["rows"] if same else []
    rows = _ask()
    with _lock:
        if rows is not None:
            _cache.update({"rows": rows, "until": time.time() + _KEEP_SECONDS})
            return rows
        _cache["rows"] = old
    return old


def _ask() -> list[dict] | None:
    hub = os.getenv("HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
    try:
        answer = requests.post(f"{hub}/route/hecate/api/gateway/weather/places", timeout=8, json={
            "method": "GET", "headers": {}, "query": {}, "body": None, "timeout_seconds": 7}).json()
        rows = (answer.get("payload") or {}).get("places")
        if int(answer.get("status_code") or 500) >= 400 or not isinstance(rows, list):
            raise ValueError(f"status {answer.get('status_code')}")
        return [{"name": r["name"], "kind": r.get("kind") or "other", "lat": float(r["lat"]), "lon": float(r["lon"])}
                for r in rows if r.get("lat") is not None and r.get("lon") is not None]
    except Exception as exc:  # noqa: BLE001 — distances are a help, not a condition
        logger.warning("[🔄] event=scout_places_failed error=%s fallback=no_distances", exc)
        return None
