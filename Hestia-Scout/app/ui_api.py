"""Scout's WebUI plugin: the data API under ``/api/ui/`` and the plugin manifest.

Contract: ``docs/work/2026-10-17-client-plugins/SPEC.md`` §4–5. The browser bundle (``Hestia-Scout/ui``) calls
only these endpoints, through the WebUI proxy and Hub. Listings live in Archive (domain ``real_estate``); this
module reads them (short cache) and writes only what the owner says of a listing: ``user_flag`` (favorite /
discarded), ``listing_status`` (when corrected) and ``visit_at`` (when they go and see it, also in their calendar).
Every listing comes compared with what the owner looks for (``domain.wish``, settings ``scout.wish.*``).

A listing is addressed by a short stable key (``listing_key``: 12 hex of the URL's sha1) because entity ids are
URLs, which do not travel well inside a path.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from core import scout_settings
from core.archive_client import ArchiveClient
from core import places_client
from domain.listing_key import listing_key
from evaluators.oracle_evaluator import OracleEvaluator
from domain.listing_status import ListingStatus
from domain.places import city_of
from domain import opinion as opinions
from domain.kinds import alike, at_auction, kind_of, not_shown_yet, type_in
from domain.house_facts import complete, from_text, rows_left, says_no, things_of
from domain.wish import MUSTS, Wish, ground_floor, judge, money, no_lift
from worker.sites.labels import has
from worker.text_facts import text_to_read
from hestia_common import failures, identity
from hestia_common.i18n import identity_now, t as tr  # fixed texts in the owner's language

try:
    from hestia_common import tiles
    from hestia_common.day_steps import step
    from hestia_common.plugin_client import PluginClient, each_of, on_device, page, quick_action, widget
except ModuleNotFoundError:  # local run outside Docker
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Hestia-Shared"))
    from hestia_common import tiles
    from hestia_common.day_steps import step
    from hestia_common.plugin_client import PluginClient, each_of, on_device, page, quick_action, widget

logger = logging.getLogger("hestia_scout.ui")

USER_FLAGS = ("favorite", "discarded")
STATUS_LABELS = {
    "available": "Available", "in_negotiation": "Under negotiation", "investment_occupied": "Taken (investment)",
    "sold": "Sold", "unknown": "To check",
}
CACHE_SECONDS = 30
NEW_DAYS = 7
TOO_CHEAP = 35        # per cent under similar homes: a question, not a bargain
AREA_MIN = 3          # fewer houses than this in a town say nothing about its prices


# ── plugin manifest ────────────────────────────────────────────────────────
def _dist_dir() -> Path:
    here = Path(__file__).resolve().parent
    env = os.getenv("SCOUT_UI_DIST", "")                                     # Docker: /ui/dist (baked in the image)
    for candidate in ((Path(env),) if env else ()) + (here / "ui" / "dist", here.parent / "ui" / "dist"):   # repo: Hestia-Scout/ui/dist
        if candidate.is_dir():
            return candidate
    return here / "ui" / "dist"


plugin = PluginClient("scout", title="House hunting", icon="home", color="amber",
                      description="Houses found in the listing emails: list, favourites, statistics.",
                      dist=_dist_dir(), version=os.getenv("SCOUT_SERVICE_VERSION", "1.0.0"))
plugin.webui(
    offline=on_device(ready=[
        "/api/ui/listings?sort=best&offset=0&limit=60",
        "/api/ui/listings?sort=best&offset=0&limit=60&flag=favorite",
        "/api/ui/listings?sort=best&offset=0&limit=60&flag=discarded",
        "/api/ui/overview",
        "/api/ui/stats"], each=[each_of("/api/ui/listings?sort=best&offset=0&limit=60", "/api/ui/listings/{id}"),
                                each_of("/api/ui/listings?sort=best&offset=0&limit=60&flag=favorite", "/api/ui/listings/{id}")], prices=True),
    entry="scout.js", api_prefix="/api/ui/",
    pages=[
        page("houses", "House hunting", element="scout-listings", icon="map-pin", order=20, tile={"source": "/api/ui/tile", "rank": 60},
             help="The houses that look like the one you want, as pictures or on the map, with favourites and visits."),
        page("houses/:id", "Listing", element="scout-listing", parent="houses", detail=True),
        page("stats", "Prices of the area", element="scout-stats", icon="chart", order=21, parent="houses", detail=True,
             help="Prices per city, new houses per week, state of the listings."),
    ],
    widgets=[
        widget("numbers", "Houses in numbers", element="scout-kpi-widget", sizes=["m", "xl"], size="m", auto=True,
               open_page="houses", icon="home"),
        widget("new", "alt::New houses", element="scout-new-widget", sizes=["m", "l", "xl"], size="l", auto=True,
               open_page="houses", icon="home",
               params={"city": {"type": "string", "label": "City (empty = all)"},
                       "days": {"type": "int", "label": "Last days", "default": NEW_DAYS}}),
        widget("favorites", "Favourite houses", element="scout-favorites-widget", sizes=["m", "l"], size="l",
               open_page="houses", icon="star"),
        widget("prices", "Prices per city", element="scout-prices-widget", sizes=["l", "xl"], size="l",
               open_page="stats", icon="chart"),
    ],
    quick_actions=[
        quick_action("check", "Check listing emails", "POST", "/api/ui/cycle", icon="refresh",
                     group="Houses", order=21),
        quick_action("favorite", "f::Favourite", "POST", "/api/ui/listings/{id}/favorite", icon="star",
                     group="alt::New houses", source="/api/ui/quick/new", order=20,
                     undo={"method": "DELETE", "path": "/api/ui/listings/{id}/favorite"}),
    ],
)


# ── listings cache ─────────────────────────────────────────────────────────
def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = re.sub(r"[^\d,.]", "", str(value))
    if not text:
        return None
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".")
    elif text.count(".") >= 1 and len(text.split(".")[-1]) == 3:
        text = text.replace(".", "")
    else:
        text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def _ts(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def to_view(record: dict) -> dict:
    """One Archive record → the listing shape the plugin draws."""
    p = record.get("payload") if isinstance(record.get("payload"), dict) else {}
    specs = p.get("specs") if isinstance(p.get("specs"), dict) else {}
    pricing = p.get("pricing") if isinstance(p.get("pricing"), dict) else {}
    media = p.get("media") if isinstance(p.get("media"), dict) else {}
    images = [i for i in (media.get("images") or []) if isinstance(i, str) and i.startswith("http")]
    image = p.get("image") if str(p.get("image") or "").startswith("http") else (images[0] if images else "")
    price = _num(p.get("price"))
    surface = _num(specs.get("surface_m2"))
    ppm2 = _num(pricing.get("price_per_m2")) or (round(price / surface) if price and surface else None)
    status = str(p.get("listing_status") or "unknown").strip().lower()
    status = status if status in STATUS_LABELS else "unknown"
    flag = str(p.get("user_flag") or "").strip().lower()
    entity_id = str(record.get("entity_id") or p.get("url") or "")
    loc = p.get("location") if isinstance(p.get("location"), dict) else {}
    visit = str(p.get("visit_at") or "")
    lines = [str(f) for f in (p.get("additional_features") or [])]
    energy = p.get("energy") if isinstance(p.get("energy"), dict) else {}
    title = str(p.get("title") or "")
    text, things = from_text(p), things_of(p)
    lift = True if specs.get("elevator") else False if no_lift(specs.get("floor")) or any(no_lift(f) for f in lines) or says_no(p, "elevator") else None
    read = {"lift": text["lift"]["quote"]} if lift is None and "lift" in text else {}
    lift = text["lift"]["value"] if read else lift
    return {
        "id": listing_key(entity_id),
        "url": str(p.get("url") or entity_id),
        "title": p.get("title") or p.get("address") or tr("Listing"),
        "address": p.get("address") or "",
        "city": city_of(p),
        "price": int(price) if price else None,
        "price_per_m2": int(ppm2) if ppm2 else None,
        "surface_m2": surface,
        "rooms": specs.get("rooms"),
        "bedrooms": specs.get("bedrooms"),
        "bathrooms": specs.get("bathrooms"),
        "floor": specs.get("floor"),
        "elevator": lift is True,
        "lift": lift, "read": read,
        "kind": kind_of(title, specs.get("property_type")),
        "balcony": things["balcony"] is True, "parking": things["parking"] is True,
        "without": [name for name, there in things.items() if there is False],       # the listing says there is none
        "image": image,
        "status": status,
        "status_label": tr(STATUS_LABELS[status]),     # shown as is on the badge: owner's language
        "flag": flag if flag in USER_FLAGS else "",
        "source": p.get("source_site") or "", "from_mail": p.get("from_mail") or "",
        "created_at": record.get("created_at"),
        "updated_at": record.get("updated_at"),
        "lat": _coord(loc.get("lat")), "lon": _coord(loc.get("lon")),
        "visit_at": visit if _ts(visit) else "",
        "_noted": bool(owner_note(p)),          # the owner wrote of it: it stays in the list also when it is gone
        "was": _last_price(p, price),
        "page_read": (p.get("pending_steps") or {}).get("listing_content_enrichment") is False,
        "_auction": at_auction(title),
        "_works": has("to_renovate", " ".join([str(energy.get("property_state") or ""), *lines]).lower()),
        "_placed": _placed(loc, city_of(p)),
        "_entity_id": entity_id,
        "_payload": p,
    }


def _placed(loc: dict, town: str) -> bool:
    """The position is the house's, not the middle of its town (all the map found): no way is measured from there."""
    query = str(loc.get("query") or "").removesuffix(", Italy").strip().casefold()
    return _coord(loc.get("lat")) is not None and _coord(loc.get("lon")) is not None and (not query or query != town.casefold())


def _coord(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _last_price(payload: dict, price: float | None) -> dict | None:
    """The price before the one of now, ``{price, at}``; None when it never changed."""
    for past in reversed(payload.get("price_history") or []):
        if isinstance(past, dict) and past.get("price") and price and past["price"] != price:
            return {"price": int(past["price"]), "at": past.get("at") or ""}
    return None


def _web(links: Any) -> list[str]:
    return [i for i in (links or []) if isinstance(i, str) and i.startswith("http")][:60]


NOTE = 1500        # letters of what the owner says of one house


def owner_note(payload: dict) -> str:
    """What the owner said of this house, in their own words."""
    kept = payload.get("owner_note")
    return str(kept.get("text") or "") if isinstance(kept, dict) else ""


def note_fields(text: str) -> dict:
    """For Archive, that keeps the old value when the new one is empty: so a taken back note is a note without words."""
    return {"owner_note": {"text": text.strip()[:NOTE], "at": datetime.now(timezone.utc).isoformat()}}


def detail_view(record: dict) -> dict:
    view = to_view(record)
    p = record.get("payload") if isinstance(record.get("payload"), dict) else {}
    media = p.get("media") if isinstance(p.get("media"), dict) else {}
    energy = p.get("energy") if isinstance(p.get("energy"), dict) else {}
    pricing = p.get("pricing") if isinstance(p.get("pricing"), dict) else {}
    contact = p.get("contact") if isinstance(p.get("contact"), dict) else {}
    specs = p.get("specs") if isinstance(p.get("specs"), dict) else {}
    rows = p.get("characteristics") if isinstance(p.get("characteristics"), dict) else {}
    # Said in rows of their own: the site's sentence on the class, and «Other», the list of ``features`` in one lump.
    rows = {k: v for k, v in rows.items() if k != "Other" and not (has("energy_class", str(k).lower()) and (energy.get("energy_class") or energy.get("consumption_kwh_m2")))}
    view.update({
        "summary": p.get("summary") or "",
        "images": _web(media.get("images")),
        "characteristics": {str(k): str(v) for k, v in rows.items()},
        "heating": specs.get("heating"),
        "year_built": energy.get("year_built"), "property_state": energy.get("property_state"),
        "condo_fees": pricing.get("condo_fees_monthly_eur") or pricing.get("condo_fees"),
        "agency": contact.get("agency_name") or "", "agent": contact.get("agent_name") or "", "phone": contact.get("phone") or "",
        "reference": contact.get("reference_id") or "", "updated_text": contact.get("updated_text") or "",
        **{k: energy.get(k) for k in ("energy_class", "consumption_kwh_m2", "certificate", "climatization")},
        **{k: specs.get(k) for k in ("property_type", "total_floors", "kitchen", "furnished", "exposure", "availability",
                                     "usable_surface_m2", "land_m2")},
        "price_max": pricing.get("price_max"), "heating_expenses": pricing.get("heating_expenses"),
        "plans": _web(media.get("plans")), "videos": _web(media.get("videos")),
        "surfaces": [s for s in (p.get("surfaces") or []) if isinstance(s, dict) and s.get("name")],
        "note_mine": owner_note(p),
    })
    view["features"] = not_shown_yet([str(f) for f in (p.get("additional_features") or [])][:40], view)
    view["text_read"] = not text_to_read(p)
    view = complete(view, p)
    view["property_type"] = view["property_type"] or type_in(view["title"]) or None
    return {**view, "characteristics": rows_left(view["characteristics"], view)}


# ── next to what the owner looks for ───────────────────────────────────────
def compare(views: list[dict], wish: Wish) -> list[dict]:
    """Adds to every view what decides its place on the page: ``fits``, ``checks``, the average €/m² of
    the homes like it in its town, ``just_right`` (everything asked for is there) and ``note``, the one line of its card."""
    by_city: dict[str, list[dict]] = defaultdict(list)
    for v in views:
        if v["city"] and v["price_per_m2"] and v["status"] != "sold":
            by_city[v["city"]].append(v)
    for v in views:
        verdict = judge(v, v["_payload"], wish)
        v["fits"], v["checks"] = verdict["fits"], verdict["checks"]
        v["just_right"] = bool(v["checks"]) and all(c["state"] == "yes" for c in v["checks"])
        others = [o["price_per_m2"] for o in by_city.get(v["city"], []) if alike(v, o)]
        v["area"] = ({"city": v["city"], "count": len(others), "ppm2": round(sum(others) / len(others))}
                     if len(others) >= AREA_MIN and v["price_per_m2"] else None)
        v["note"] = _note(v)
    return views


def _off(v: dict) -> int:
    """How much under the average of its town, in per cent (negative = above)."""
    return round((1 - v["price_per_m2"] / v["area"]["ppm2"]) * 100) if v["area"] else 0


def _note(v: dict) -> dict | None:
    """The line of the card: what is wrong with a house kept apart, else the news, the doubt, the good side."""
    wrong = next((c for c in v["checks"] if c["state"] == "no"), None)
    if wrong and not v["fits"]:
        return {"tone": "danger", "text": next(c["text"] for c in v["checks"] if c["hard"] and c["state"] == "no")}
    if v["was"] and v["was"]["price"] > v["price"]:
        return {"tone": "success", "text": tr("The price went down by {0}", money(v["was"]["price"] - v["price"]))}
    doubt = wrong or next((c for c in v["checks"] if c["state"] == "ask"), None)
    if doubt:
        return {"tone": "warning", "text": doubt["text"]}
    if 5 <= _off(v) < TOO_CHEAP:
        return {"tone": "success", "text": tr("It costs {0}% less than similar homes in {1}", _off(v), v["city"])}
    return None


def advice(v: dict) -> dict:
    """What the page of one house says besides the checks: price, position, what to ask the agency."""
    points = [dict(c) for c in v["checks"]]
    if abs(_off(v)) >= 3:
        cheap = _off(v) > 0
        points.append({"state": "yes" if cheap and _off(v) < TOO_CHEAP else "ask", "text":
                       tr("It costs {0}% less than similar homes in {1}: ask why", _off(v), v["city"]) if _off(v) >= TOO_CHEAP
                       else tr("It costs {0}% less than similar homes in {1}", _off(v), v["city"]) if cheap
                       else tr("It costs {0}% more than similar homes in {1}", -_off(v), v["city"])})
    if v["status"] in ("in_negotiation", "investment_occupied", "sold"):
        points.append({"state": "no" if v["status"] == "sold" else "ask", "text": {
            "in_negotiation": tr("Someone is already negotiating"), "sold": tr("It has been sold"),
            "investment_occupied": tr("Someone lives there: it is sold as an investment")}[v["status"]]})
    if two := opinions.land_doubt(v):
        points.append({"state": "ask", "text": tr("The land is {0} m² in the listing's data and {1} m² in its text", *(f"{n:,}".replace(",", ".") for n in two))})
    house = v["kind"] == "house"            # no neighbours to share a lift or fees with: other things decide
    questions = [text for missing, text in (
        (house, tr("the state of the roof and of the structure")), (house, tr("water, electricity, gas and drains connected")),
        (house, tr("building papers in order and what can be built")), (house and v.get("land_m2"), tr("the exact land included")),
        (not house and not v.get("condo_fees"), tr("condominium fees")), (not house, tr("works already decided")),
        (not v.get("heating"), tr("heating")), (not v["parking"] and "parking" not in v["without"], tr("parking space")),
        (not house and v["lift"] is None and ground_floor(v["floor"]) is not True, tr("lift")), (not v.get("year_built"), tr("year of the building")),
    ) if missing]
    return {"points": points, "ask": questions[:4],
            "message": _message(v, questions[:4])}


def _message(v: dict, questions: list[str]) -> str:
    """The message for the agency, ready to be sent by the owner (nothing is sent from here)."""
    return tr("Good morning, I am interested in «{0}» ({1}). Can I come and see it? I would also like to know: {2}. Thank you.",
              v["title"], money(v["price"]) if v["price"] else v["url"], ", ".join(questions))


class ListingStore:
    """Short cache of the domain's active records (Archive is the owner; Scout only reads + patches two fields)."""

    def __init__(self, archive: ArchiveClient, domain: str):
        self.archive = archive
        self.domain = domain
        self._lock = threading.Lock()
        self._at = 0.0
        self._records: list[dict] = []

    def records(self, fresh: bool = False) -> list[dict]:
        with self._lock:
            if fresh or time.time() - self._at > CACHE_SECONDS or not self._records:
                rows = self.archive.get_entity_records(domain=self.domain, status="active", limit=2000,
                                                       include_embedding=False, strict=not self._records)
                if rows or not self._records:
                    self._records = [r for r in rows if isinstance(r, dict)]
                    self._at = time.time()
                else:
                    logger.warning("[🔄] event=scout_ui_records_empty keeping_cached=%d", len(self._records))
            return self._records

    def views(self, fresh: bool = False, wish: Wish | None = None) -> list[dict]:
        return compare([to_view(r) for r in self.records(fresh)], scout_settings.wish() if wish is None else wish)

    def find(self, key: str) -> dict | None:
        for fresh in (False, True):
            for r in self.records(fresh):
                if listing_key(str(r.get("entity_id") or "")) == key:
                    return r
        return None

    def patch(self, key: str, fields: dict) -> dict:
        record = self.find(key)
        if not record:
            raise HTTPException(status_code=404, detail=tr("listing not found"))
        known = record.get("payload") or {}
        if known.get("gone_at") and known.get("user_flag") == "discarded" and fields.get("user_flag", "discarded") != "discarded":
            # Put back by the owner, who knows better: only a new answer of the site can take it away again.
            fields = {"listing_status": "unknown", "gone_at": 0, "_unavailable_http_status": 0, "hidden_as_gone": False, **fields}
        ok = self.archive.upsert_entity({"entity_id": record["entity_id"], "domain": record.get("domain") or self.domain,
                                         "status": record.get("status") or "active", "payload": fields})
        if not ok:
            raise HTTPException(status_code=502, detail=failures.say("off", archive=True))
        with self._lock:   # local copy updated at once, so the next read shows the change
            record["payload"] = {**(record.get("payload") or {}), **fields}
        logger.info("event=scout_listing_patched key=%s fields=%s", key, ",".join(fields))
        return self.view(key)

    def view(self, key: str) -> dict:
        """One listing compared like the others (the prices of its town need them all)."""
        return next((v for v in self.views() if v["id"] == key), None) or to_view(self.find(key) or {})


def _public(view: dict) -> dict:
    return {k: v for k, v in view.items() if not k.startswith("_")}


def _merit(v: dict) -> tuple:
    """Order of «the most like what you want first»: the share of what was asked that is there, then the newest."""
    checks = v.get("checks") or []
    good = sum({"yes": 1, "ask": 0, "no": -1}[c["state"]] for c in checks) / len(checks) if checks else 0
    return round(good, 2), str(v.get("created_at") or "")


SORTS: dict[str, tuple[Callable[[dict], Any], bool]] = {
    "best": (_merit, True),
    "new": (lambda v: str(v.get("created_at") or ""), True),
    "price_asc": (lambda v: v.get("price") or 10**12, False),
    "price_desc": (lambda v: v.get("price") or 0, True),
    "ppm2": (lambda v: v.get("price_per_m2") or 10**9, False),
    "surface": (lambda v: v.get("surface_m2") or 0, True),
}


def filter_views(views: list[dict], *, q: str = "", city: str = "", status: str = "", flag: str = "",
                 price_min: float | None = None, price_max: float | None = None, rooms_min: float | None = None,
                 surface_min: float | None = None, days: int | None = None) -> list[dict]:
    q = q.strip().lower()
    city = city.strip().lower()
    since = datetime.now(timezone.utc) - timedelta(days=days) if days else None
    out = []
    for v in views:
        if flag == "favorite" and v["flag"] != "favorite":
            continue
        if flag == "discarded" and v["flag"] != "discarded":
            continue
        if flag == "visit" and not v["visit_at"]:
            continue
        if flag == "to_complete" and (v["page_read"] or v["flag"] == "discarded" or v["status"] == "sold"):
            continue
        gone = v["flag"] == "discarded" or v["status"] == "sold" and status != "sold" and not v.get("_noted")
        if flag in ("", "active") and (gone or not v.get("fits", True)):
            continue                                       # a sold favourite stays among the favourites only
        if flag == "outside" and (gone or v.get("fits", True)):
            continue
        if q and not all(word in f"{v['title']} {v['address']} {v['city']}".lower() for word in q.split()):
            continue
        if city and v["city"].lower() != city:
            continue
        if status and v["status"] != status:
            continue
        if price_min is not None and (v["price"] or 0) < price_min:
            continue
        if price_max is not None and (not v["price"] or v["price"] > price_max):
            continue
        if rooms_min is not None and (_num(v["rooms"]) or 0) < rooms_min:
            continue
        if surface_min is not None and (v["surface_m2"] or 0) < surface_min:
            continue
        if since and ((_ts(v["created_at"]) or since) < since):
            continue
        out.append(v)
    return out


def compute_stats(views: list[dict], city: str = "") -> dict:
    active = [v for v in views if v["flag"] != "discarded"]
    if city:
        active = [v for v in active if v["city"].lower() == city.strip().lower()]
    by_status = Counter(v["status"] for v in active)
    favorites = sum(1 for v in active if v["flag"] == "favorite")
    active = [v for v in active if v["status"] != "sold"]      # a sold favourite is history: not in counts and averages
    now = datetime.now().astimezone()              # the weeks of the owner's calendar
    new = [v for v in active if (_ts(v["created_at"]) or now - timedelta(days=999)) >= now - timedelta(days=NEW_DAYS)]
    prices = [v["price"] for v in active if v["price"]]
    ppm2 = [v["price_per_m2"] for v in active if v["price_per_m2"]]
    weeks: list[dict] = []
    for i in range(7, -1, -1):
        start = (now - timedelta(days=now.weekday(), weeks=i)).replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=7)
        weeks.append({"week": start.date().isoformat(), "label": f"{start.day}/{start.month}",
                      "count": sum(1 for v in active if (t := _ts(v["created_at"])) and start <= t < end)})
    by_city: dict[str, list[dict]] = defaultdict(list)
    for v in active:
        if v["city"]:
            by_city[v["city"]].append(v)
    cities = sorted(by_city.items(), key=lambda kv: -len(kv[1]))
    price_by_city = []
    for name, items in cities[:10]:
        ps = [i["price"] for i in items if i["price"]]
        pm = [i["price_per_m2"] for i in items if i["price_per_m2"]]
        price_by_city.append({"city": name, "count": len(items),
                              "avg_price": round(sum(ps) / len(ps)) if ps else None,
                              "avg_ppm2": round(sum(pm) / len(pm)) if pm else None})
    return {
        "total": len(active),
        "new": len(new),
        "favorites": favorites,
        "discarded": sum(1 for v in views if v["flag"] == "discarded"),
        "available": sum(1 for v in active if v["status"] == "available"),
        "avg_price": round(sum(prices) / len(prices)) if prices else None,
        "avg_ppm2": round(sum(ppm2) / len(ppm2)) if ppm2 else None,
        "by_status": [{"status": s, "label": tr(STATUS_LABELS[s]), "count": c}
                      for s, c in by_status.most_common()],
        "weeks": weeks,
        "price_by_city": price_by_city,
        "cities": [name for name, _ in cities],
    }


def overview(views: list[dict], wish: Wish) -> dict:
    """The numbers of the side bar and of the sentence on top."""
    todo = filter_views(views)
    today = [v for v in views if (t := _ts(v["created_at"])) and t.astimezone().date() == datetime.now().astimezone().date()]
    return {"todo": len(todo), "just_right": sum(1 for v in todo if v["just_right"]),
            "favorite": len(filter_views(views, flag="favorite")), "visit": len(filter_views(views, flag="visit")),
            "outside": len(filter_views(views, flag="outside")), "discarded": len(filter_views(views, flag="discarded")),
            "to_complete": len(filter_views(views, flag="to_complete")),
            "keep_days": scout_settings.get_int(scout_settings.DISCARDED_DAYS, 0),
            "today": len(today), "today_kept": sum(1 for v in today if v["fits"]), "wish": wish.as_dict()}


class WishBody(BaseModel):
    towns: list[str] | None = None
    price_max: int | None = Field(default=None, ge=0, le=100_000_000)
    rooms_min: int | None = Field(default=None, ge=0, le=20)
    surface_min: int | None = Field(default=None, ge=0, le=5000)
    must: list[str] | None = None


class PinBody(BaseModel):
    id: str = ""                    # empty = a new one
    name: str = Field(default="", max_length=60)
    icon: str = Field(default="", max_length=16)
    address: str = Field(default="", max_length=200)
    kind: str = "other"             # home | work | other: only for a new one (Undo puts Home back as Home)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)


class TasteBody(BaseModel):
    about: str = Field(min_length=1, max_length=opinions.TOPIC)
    side: Literal["plus", "minus", "neutral", ""] = ""        # empty = forget it


class RoadsBody(BaseModel):
    on: bool


class OpinionWriter(OracleEvaluator):
    """The model that reasons takes a minute or two: it works beside the page, which asks again until the answer is there."""
    USE_CASE = "scout.opinion"
    _lock = threading.Lock()
    @property
    def timeout(self) -> float:
        return super().timeout * 3          # nobody waits for it, and the free models that reason are slow

    _state: dict[str, str] = {}             # house → «thinking» or «error»; nothing once the opinion is kept

    @classmethod
    def think(cls, key: str, data: dict, language: str, keep) -> str:
        """Start on this house, or say how it is going. A failure is told once: the next visit tries again."""
        with cls._lock:
            state = cls._state.get(key)
            if state == "error":
                return cls._state.pop(key)
            if not state:
                cls._state[key] = "thinking"
                threading.Thread(target=cls._work, args=(key, data, language, keep), daemon=True).start()
            return "thinking"

    @classmethod
    def _work(cls, key: str, data: dict, language: str, keep) -> None:
        failed = "not_json"
        try:
            answer = cls(opinions.SYSTEM + language).evaluate(json.dumps(data, ensure_ascii=False, default=str))
            said = None if answer.get("error") else opinions.parse(answer["raw_response"])
            failed = "" if said else str(answer.get("error") or failed)
            if said:
                keep(said)
        except Exception as exc:  # noqa: BLE001 - a thread of its own: said in the log and on the page
            failed = str(exc) or type(exc).__name__
        if failed:
            logger.warning("[🔄] event=scout_opinion_failed key=%s error=%s", key, failed[:200])
        with cls._lock:
            if failed:
                cls._state[key] = "error"
            else:
                cls._state.pop(key, None)


def _said(view: dict, kept: dict) -> dict:
    kept = opinions.settled(kept, scout_settings.tastes())
    return {"state": "ok", **{k: kept.get(k) for k in opinions.PARTS},
            "message": _message(view, kept["ask"]) if kept.get("ask") else ""}


def pin_error(exc: places_client.PinError) -> str:
    return {"name": tr("Give it a name that no other pin has"), "place": tr("I can't find this address: write it with the town, or touch the point on the map"),
            "full": tr("There are too many pins: take one away first"), "unknown": tr("There is no pin with this name")
            }.get(exc.code) or tr("I couldn't save it, try again")


class VisitBody(BaseModel):
    at: datetime


class ListingPatch(BaseModel):
    flag: str | None = None          # favorite | discarded | "" (clear)
    status: str | None = None        # ListingStatus value
    note: str | None = Field(default=None, max_length=NOTE)      # what the owner says of this house; "" takes it away


def to_look_at(views: list[dict]) -> list[dict]:
    """The new houses he has not marked yet, the newest first."""
    return sorted((v for v in filter_views(views, days=NEW_DAYS) if not v["flag"]), key=SORTS["new"][0], reverse=True)


def day_steps(views: list[dict], day, today) -> list[dict]:
    """The path of the day (docs/work/2026-12-24-day-in-one-tap): the new houses to look at. Visits are in the calendar."""
    new = to_look_at(views) if day == today else []
    if not new:
        return []
    return [step("new", tr("Look at the new houses"), detail=tr("one new house") if len(new) == 1 else tr("{0} new houses", len(new)), icon="map-pin",
                 page="houses", slot="any", rank=70)]


def recap_facts(views: list[dict], day) -> dict:
    """Facts for the daily recap (docs/work/2026-10-20-daily-recap): listings that arrived on ``day``
    (local date), the first ones named. Viewings live in the calendar, so they come from the agenda piece."""
    new = []
    for v in views:
        ts = _ts(v.get("created_at"))
        if v.get("fits", True) and ts and (ts.astimezone() if ts.tzinfo else ts).date() == day:
            new.append(v)
    if not new:
        return {"handled": []}
    new.sort(key=lambda v: (v.get("price") is None, v.get("price") or 0))
    names = []
    for v in new[:2]:
        bits = [str(v.get("title") or tr("Listing"))[:48], v.get("city") or "",
                money(v["price"]) if v.get("price") else ""]
        names.append(", ".join(b for b in bits if b))
    text = (tr("1 new listing: ") if len(new) == 1 else tr("{0} new listings: ", len(new))) + "; ".join(names)
    if len(new) > 2:
        text += tr("alt:: and {0} more", len(new) - 2)
    return {"handled": [{"text": text, "at": str(max(new, key=lambda v: str(v.get("created_at") or "")).get("created_at") or ""),
                         "page": "houses", "why": tr("They match what you are looking for.")}]}   # found by the assistant, not something the owner did


def set_visit(store: ListingStore, agenda: Any, key: str, at: datetime | None) -> dict:
    """Page and chat: the day of the visit on the listing and in the calendar; ``None`` takes it away."""
    if at is None:
        view = store.patch(key, {"visit_at": "none"})      # Archive keeps old values on "", so clear = "none"
        if agenda:
            agenda.cancel(f"scout.visit.{key}")
        return view
    at = at if at.tzinfo else at.astimezone()
    view = store.patch(key, {"visit_at": at.isoformat()})
    if agenda and not agenda.show(
            f"scout.visit.{key}", tr("Visit: {0}", view["title"]), at, end_at=at + timedelta(hours=1), description=view["address"],
            params={"calendar": {"layer": "commitments", "timed": True, "detail": view["address"], "page": f"houses/{key}"}}):
        raise HTTPException(status_code=502, detail=tr("The visit is on the house, but not in the calendar, which does not answer: press «Save» again and I write it there too."))
    return view


def build_router(store: ListingStore, run_cycle: Callable[[], dict], cycle_status: Callable[[], dict],
                 agenda: Any = None) -> APIRouter:
    router = APIRouter(prefix="/api/ui", tags=["scout-ui"])

    @router.get("/listings")
    def listings(q: str = "", city: str = "", status: str = "", flag: str = "",
                 price_min: float | None = None, price_max: float | None = None,
                 rooms_min: float | None = None, surface_min: float | None = None, days: int | None = None,
                 sort: str = "best", offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=200)):
        views = store.views()
        items = filter_views(views, q=q, city=city, status=status, flag=flag, price_min=price_min,
                             price_max=price_max, rooms_min=rooms_min, surface_min=surface_min, days=days)
        key, reverse = SORTS.get(sort, SORTS["new"])
        items.sort(key=key, reverse=reverse)
        cities = sorted({v["city"] for v in views if v["city"]})
        return {"total": len(items), "offset": offset, "items": [_public(v) for v in items[offset:offset + limit]],
                "cities": cities, "statuses": [{"value": k, "label": tr(l)} for k, l in STATUS_LABELS.items()]}

    @router.get("/listings/{key}")
    def listing(key: str):
        record = store.find(key)
        if not record:
            raise HTTPException(status_code=404, detail=tr("listing not found"))
        view = {**store.view(key), **detail_view(record)}
        return _public({**view, **advice(view), "tastes": scout_settings.tastes()})

    @router.patch("/listings/{key}")
    def patch_listing(key: str, body: ListingPatch):
        fields: dict[str, Any] = {}
        if body.flag is not None:
            if body.flag not in (*USER_FLAGS, ""):
                raise HTTPException(status_code=422, detail="flag: favorite | discarded | ''")
            fields["user_flag"] = body.flag or "none"   # Archive keeps old values on "", so clear = "none"
            fields["flagged_at"] = datetime.now(timezone.utc).isoformat()     # a discarded house leaves after a while
        if body.status is not None:
            try:
                fields["listing_status"] = ListingStatus(body.status).value
            except ValueError:
                raise HTTPException(status_code=422, detail=tr("invalid status"))
        if body.note is not None:
            fields.update(note_fields(body.note))
        if not fields:
            raise HTTPException(status_code=422, detail=tr("nothing to change"))
        return _public({**store.patch(key, fields), **({"note_mine": body.note.strip()} if body.note is not None else {})})

    @router.get("/overview")
    def houses_overview():
        """Numbers of the side bar, the sentence on top, what the owner looks for, their places for the map."""
        return {**overview(store.views(), scout_settings.wish()), "places": places_client.places(), "pin_icons": places_client.PICKS,
                "roads": bool(scout_settings.settings.get(scout_settings.ROADS_ENABLED))}

    @router.put("/wish")
    def set_wish(body: WishBody):
        """What the owner looks for, changed on the page: saved in the settings, like from Settings or in chat."""
        changes = body.model_dump(exclude_none=True)
        if "must" in changes:
            changes["must"] = [m for m in MUSTS if m in changes["must"]]
        if "towns" in changes:
            changes["towns"] = list(dict.fromkeys(t.strip() for t in changes["towns"] if t.strip()))[:20]
        before = scout_settings.wish().as_dict()
        for name, value in changes.items():
            if before[name] != value and not scout_settings.settings.put(scout_settings.WISH_KEYS[name], value, reason="house hunting page"):
                raise HTTPException(status_code=502, detail=tr("Not saved: the settings do not answer, they are starting or they stopped."))
        wish = Wish(**{k: tuple(v) if isinstance(v, list) else v for k, v in {**before, **changes}.items()})
        return overview(store.views(wish=wish), wish)      # the settings come back a moment later: answer with the new ones

    # ── the owner's pins, the real way there, the opinion ──────────────────
    @router.post("/pins")
    def set_pin(body: PinBody):
        """Add a pin on the map, or change the one of ``id``: the same list as Settings → Places."""
        try:
            places_client.set_pin(body.name, which=body.id, icon=body.icon, address=body.address, lat=body.lat, lon=body.lon, kind=body.kind)
        except places_client.PinError as exc:
            raise HTTPException(status_code=502 if exc.code == "saved" else 422, detail=pin_error(exc))
        return {"places": places_client.places()}

    @router.delete("/pins/{pin_id}")
    def remove_pin(pin_id: str):
        try:
            places_client.remove_pin(pin_id)
        except places_client.PinError as exc:
            raise HTTPException(status_code=502 if exc.code == "saved" else 404, detail=pin_error(exc))
        return {"places": places_client.places()}

    @router.put("/roads")
    def allow_roads(body: RoadsBody):
        """The owner lets the positions go to the free map services (or not any more)."""
        if not scout_settings.settings.put(scout_settings.ROADS_ENABLED, body.on, reason="house hunting page"):
            raise HTTPException(status_code=502, detail=tr("I couldn't save it, try again"))
        scout_settings.settings.took(scout_settings.ROADS_ENABLED, body.on)
        return {"on": body.on}

    def _ways(view: dict) -> dict | None:
        if not view["_placed"] or not scout_settings.settings.get(scout_settings.ROADS_ENABLED):
            return None
        return places_client.around(view["lat"], view["lon"])

    @router.get("/listings/{key}/roads")
    def roads(key: str):
        """The real way from this house to the owner's pins and to the nearest services."""
        if not store.find(key):
            raise HTTPException(status_code=404, detail=tr("listing not found"))
        view = store.view(key)
        if not view["_placed"]:
            return {"state": "no_position"}
        if not scout_settings.settings.get(scout_settings.ROADS_ENABLED):
            return {"state": "off"}
        found = _ways(view)
        return {"state": "ok", **found} if found else {"state": "error"}

    @router.get("/listings/{key}/opinion")
    def opinion(key: str):
        """What the assistant thinks of this house, reasons for and against. Kept on the house while its facts stay;
        ``thinking`` until it is ready: ask again."""
        record = store.find(key)
        if not record:
            raise HTTPException(status_code=404, detail=tr("listing not found"))
        view = {**store.view(key), **detail_view(record)}
        language = identity.language_name(identity_now())
        ways = _ways(view)
        data = opinions.facts(view, scout_settings.wish().as_dict(), ways, scout_settings.tastes())
        mark = opinions.mark_of(data, language)
        kept = (record.get("payload") or {}).get("opinion") or {}
        half = scout_settings.settings.get(scout_settings.ROADS_ENABLED) and not (ways and ways["complete"])
        if kept.get("of") == mark or kept.get("of") and half:       # the maps did not answer well: not a new fact
            return _said(view, kept)
        state = OpinionWriter.think(key, data, language, lambda said: store.patch(key, {"opinion": {**said, "of": mark}}))
        return {**(_said(view, kept) if kept.get("of") else {}), "state": state}          # the one of before, until the new one is there

    @router.put("/tastes")
    def taste(body: TasteBody):
        """«This is not a plus for me»: it counts for this house at once and for every house from now on."""
        if not scout_settings.set_taste(body.about, body.side, "house hunting page"):
            raise HTTPException(status_code=502, detail=tr("I couldn't save it, try again"))
        return scout_settings.tastes()

    @router.post("/listings/{key}/visit")
    def visit(key: str, body: VisitBody):
        """The owner goes and sees the house: the visit is on the listing and in their calendar."""
        return _public(set_visit(store, agenda, key, body.at))

    @router.delete("/listings/{key}/visit")
    def no_visit(key: str):
        return _public(set_visit(store, agenda, key, None))

    @router.post("/listings/{key}/favorite")
    def favorite(key: str):
        return _public(store.patch(key, {"user_flag": "favorite"}))

    @router.delete("/listings/{key}/favorite")
    def unfavorite(key: str):
        return _public(store.patch(key, {"user_flag": "none"}))

    @router.get("/stats")
    def stats(city: str = ""):
        return compute_stats(store.views(), city)

    @router.get("/quick/new")
    def quick_new(limit: int = Query(3, ge=1, le=10)):
        """Chips for the Home strip: newest listings not yet marked (tap = Favorite)."""
        chips = []
        for v in to_look_at(store.views())[:limit]:
            hint = " · ".join(x for x in (v["city"], money(v["price"]) if v["price"] else "",
                                          f"{v['surface_m2']:g} m²" if v["surface_m2"] else "") if x)
            chips.append({"id": v["id"], "label": str(v["title"])[:48], "icon": "home", "state": "todo", "hint": hint})
        return chips

    @router.get("/tile")
    def tile():
        """The living card on the home: how many new houses wait for a look."""
        new = to_look_at(store.views())
        if not new:
            return tiles.tile(tr("no new houses"))
        return tiles.tile(tr("new house") if len(new) == 1 else tr("new houses"), value=str(len(new)))

    @router.post("/cycle")
    def cycle():
        return run_cycle()

    @router.get("/cycle")
    def cycle_state():
        return cycle_status()

    return router
