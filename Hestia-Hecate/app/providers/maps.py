"""Maps (docs/work/2026-12-31-all-listing-data §8): where an address is, the services near a point, and the real way
to go there, along the streets. Free services on OpenStreetMap data, no key and no card, so nothing can ever be charged:

* addresses: Nominatim · services nearby: Overpass · roads: OSRM of FOSSGIS (routing.openstreetmap.de)

They are run by volunteers: one request at a time, at least a second apart, and every answer is kept on disk. They keep
a log of the requests, so positions leave from here, never a name, and the owner's own places are rounded to about a
hundred metres. The address of a pin leaves too, once, when the owner saves it (the window says so there). Whoever calls has the owner's permission (Scout: ``scout.roads.enabled``).
"""
from __future__ import annotations

import json
import logging
import math
import threading
import time
from pathlib import Path
from typing import Any, Callable

import requests

from hestia_common import safe_file

logger = logging.getLogger("hestia_hecate.maps")

FIND_URL = "https://nominatim.openstreetmap.org/search"
AROUND_URL = "https://overpass-api.de/api/interpreter"
ROAD_URL = "https://routing.openstreetmap.de/routed-{0}/table/v1/driving/{1}"
HEADERS = {"User-Agent": "house-search-maps/1.0"}
PAUSE = 1.1
KEEP_ROADS, KEEP_SERVICES = 180 * 86400, 30 * 86400
MOST_PLACES = 40
# kind: (tag, value, how far to look in metres)
SERVICES = {"supermarket": ("shop", "supermarket", 3000), "pharmacy": ("amenity", "pharmacy", 3000),
            "station": ("railway", "station", 6000), "gym": ("leisure", "fitness_centre", 4000),
            "hospital": ("amenity", "hospital", 12000)}


class MapsError(Exception):
    pass


def _air(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Only to choose which services to measure; never shown."""
    return math.hypot(a[0] - b[0], (a[1] - b[1]) * math.cos(math.radians(a[0])))


class MapsService:
    def __init__(self, file: str | Path, *, http: Any = requests, clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep):
        self.file, self.http, self.clock, self.sleep = Path(file), http, clock, sleep
        self._lock = threading.Lock()       # one request at a time, whoever asks
        self._last = 0.0
        self._kept: dict[str, list] | None = None

    # ── one request, kept answers ────────────────────────────────────────────
    def _ask(self, method: str, url: str, **kw) -> Any:
        wait = PAUSE - (self.clock() - self._last)
        if wait > 0:
            self.sleep(min(wait, PAUSE))
        try:
            answer = self.http.request(method, url, headers=HEADERS, timeout=25, **kw)
            if answer.status_code >= 400:
                raise MapsError(f"http_{answer.status_code}")
            return answer.json()
        except (requests.RequestException, ValueError) as exc:
            raise MapsError(type(exc).__name__) from exc
        finally:
            self._last = self.clock()

    def _store(self) -> dict[str, list]:
        if self._kept is None:
            try:
                self._kept = json.loads(self.file.read_text(encoding="utf-8"))
            except FileNotFoundError:
                self._kept = {}
            except (OSError, ValueError) as exc:
                logger.warning("[🔄] event=maps_store_unreadable error=%s fallback=empty", type(exc).__name__)
                self._kept = {}
        return self._kept

    def _get(self, key: str) -> Any:
        """``[value]`` when it is known and still good, else None (a known «nothing» is ``[None]``)."""
        hit = self._store().get(key)
        return [hit[1]] if hit and hit[0] > self.clock() else None

    def _keep(self, new: dict[str, Any], seconds: int) -> None:
        now = self.clock()
        self._kept = {k: v for k, v in self._store().items() if v[0] > now}
        self._kept.update({k: [now + seconds, v] for k, v in new.items()})
        try:
            safe_file.write_json(self.file, self._kept)
        except OSError as exc:
            logger.warning("[🔄] event=maps_store_not_written error=%s", type(exc).__name__)

    # ── what the others ask ──────────────────────────────────────────────────
    def find(self, query: str) -> dict | None:
        """The position of an address, to the street number when the map knows it."""
        q = " ".join(str(query or "").split())
        if not q:
            return None
        with self._lock:
            rows = self._ask("GET", FIND_URL, params={"q": q, "format": "json", "limit": 1})
        if not rows:
            return None
        return {"lat": float(rows[0]["lat"]), "lon": float(rows[0]["lon"]), "label": str(rows[0].get("display_name") or q)}

    def around(self, lat: float, lon: float, places: list[dict]) -> dict:
        """From one point: every place and the nearest important services, with the way by car and on foot
        (``{km, min}``, None = no road known). ``complete`` is False when one of the services did not answer."""
        here = (round(float(lat), 5), round(float(lon), 5))
        there = [{**p, "at": (round(float(p["lat"]), 3), round(float(p["lon"]), 3))} for p in places[:MOST_PLACES]]
        complete = True
        with self._lock:
            try:
                near = [{**s, "at": (s["lat"], s["lon"])} for s in self._services(here)]
            except MapsError as exc:
                logger.warning("[🔄] event=maps_services_failed error=%s fallback=without", exc)
                near, complete = [], False
            for mode in ("car", "foot"):
                try:
                    ways = self._roads(mode, here, [x["at"] for x in there + near])
                except MapsError as exc:
                    logger.warning("[🔄] event=maps_roads_failed mode=%s error=%s fallback=without", mode, exc)
                    ways, complete = {}, False
                for x in there + near:
                    x[mode] = ways.get(x["at"])
        best: dict[str, dict] = {}
        for s in sorted(near, key=lambda s: (s["foot"] or s["car"] or {"min": 10 ** 6})["min"]):
            best.setdefault(s["kind"], s)
        out = lambda rows: [{k: v for k, v in r.items() if k != "at"} for r in rows]      # noqa: E731
        return {"status": "ok", "complete": complete, "places": out(there),
                "services": out(best[k] for k in SERVICES if k in best)}

    def _services(self, here: tuple[float, float]) -> list[dict]:
        """The two nearest of each kind: which one is really nearer is decided along the streets."""
        key = f"near|{here[0]},{here[1]}"
        known = self._get(key)
        if known:
            return known[0]
        asked = "".join(f"nwr(around:{far},{here[0]},{here[1]})[{tag}={value}];" for tag, value, far in SERVICES.values())
        data = self._ask("POST", AROUND_URL, data={"data": f"[out:json][timeout:20];({asked});out center tags;"})
        if data.get("remark"):              # ran out of time half way: not the whole answer
            raise MapsError("overpass_incomplete")
        found: dict[str, list[dict]] = {k: [] for k in SERVICES}
        for e in data.get("elements") or []:
            tags, at = e.get("tags") or {}, e.get("center") or e
            kind = next((k for k, (tag, value, _far) in SERVICES.items() if tags.get(tag) == value), "")
            if kind and at.get("lat") is not None:
                found[kind].append({"kind": kind, "name": str(tags.get("name") or ""), "lat": round(at["lat"], 5), "lon": round(at["lon"], 5)})
        rows = [r for k in SERVICES for r in sorted(found[k], key=lambda r: _air(here, (r["lat"], r["lon"])))[:2]]
        self._keep({key: rows}, KEEP_SERVICES)
        return rows

    def _roads(self, mode: str, here: tuple, there: list[tuple]) -> dict[tuple, dict | None]:
        name = lambda to: f"{mode}|{here[0]},{here[1]}|{to[0]},{to[1]}"                    # noqa: E731
        out, missing = {}, []
        for to in dict.fromkeys(there):
            known = self._get(name(to))
            if known:
                out[to] = known[0]
            else:
                missing.append(to)
        if not missing:
            return out
        points = ";".join(f"{lon},{lat}" for lat, lon in [here, *missing])
        data = self._ask("GET", ROAD_URL.format(mode, points), params={"sources": "0", "annotations": "duration,distance"})
        if data.get("code") != "Ok":
            raise MapsError(str(data.get("code"))[:40])
        times, metres = data["durations"][0][1:], data["distances"][0][1:]
        new = {to: {"km": round(m / 1000, 1), "min": max(1, round(t / 60))} if t is not None and m is not None else None
               for to, t, m in zip(missing, times, metres)}
        self._keep({name(to): way for to, way in new.items()}, KEEP_ROADS)
        return {**out, **new}
