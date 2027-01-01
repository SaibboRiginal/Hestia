"""Hestia-Wardrobe — the wardrobe: pieces, accessories, outfits, "Worn" marks, suggestions (domain ``wardrobe``).

SPEC docs/work/2026-10-17-wardrobe-module. Data in Archive (``/api/wardrobe-store`` + photos in ``/api/blobs``),
settings in Themis, reminders through the agenda (Chronos) and Hermes, UI as a plugin bundle (``ui/``),
assistant tools over MCP, AI photo description through Oracle only.
"""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

import requests
from fastapi import Body, FastAPI, Request
from fastapi.responses import JSONResponse
from hestia_common import failures, input_errors
from hestia_common.i18n import is_yes, t as tr, words  # fixed texts in the owner's language

try:
    from hestia_common.logging_utils import create_log_control_router, setup_service_logging
except ModuleNotFoundError:
    _shared = Path(__file__).resolve().parents[2] / "Hestia-Shared"
    if str(_shared) not in sys.path:
        sys.path.insert(0, str(_shared))
    from hestia_common.logging_utils import create_log_control_router, setup_service_logging

from hestia_common import recap
from hestia_common.display import action, display, item, page as place
from hestia_common.agenda_client import AgendaClient, job_rule, tells
from hestia_common.oracle_usecases import capabilities as llm_capabilities, usecase as llm_usecase
from hestia_common import search as finder
from hestia_common.plugin_client import PluginClient, each_of, on_device, page, quick_action, search, widget
from hestia_common.reminders import reminder_event, reminder_settings, voice_setting
from hestia_common.transfer import StoreSection, Transfer
from hestia_common.settings_client import SettingsClient, setting
from hestia_common.signals_client import Signals, signals_rule

from .core import domain
from .core.day import WardrobeDay
from .core.hub import Hub, HubError
from hestia_common.photos import PhotoError
from hestia_common.day_steps import capabilities as day_capabilities, day_router
from .core.service import NotFound, Wardrobe
from .core.shop import PageUnread
from .core.store import Store, StoreUnavailable

logger, log_buffer = setup_service_logging("hestia_wardrobe")

SERVICE_NAME = os.getenv("SERVICE_NAME", "wardrobe")
SERVICE_BASE_URL = os.getenv("SERVICE_BASE_URL", "http://hestia_wardrobe:19017")
SERVICE_VERSION = os.getenv("SERVICE_VERSION", "1.0.0")
SERVICE_TYPE = os.getenv("SERVICE_TYPE", "module")
SERVICE_TAGS = [t.strip().lower() for t in os.getenv("SERVICE_TAGS", "module,wardrobe,context").split(",") if t.strip()]
SERVICE_TOPOLOGY_TAGS = [t.strip().lower() for t in os.getenv(
    "SERVICE_TOPOLOGY_TAGS", "layer:domain,domain:wardrobe,status:alpha").split(",") if t.strip()]
HUB_API_URL = os.getenv("HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
UI_DIST = os.getenv("WARDROBE_UI_DIST", "/code/ui/dist")
TZ = os.getenv("TZ") or "Europe/Rome"
API = "/api/wardrobe"

# ── settings (Themis) ────────────────────────────────────────────────────────
settings = SettingsClient("wardrobe")
settings.declare([
    setting("wardrobe.forgotten_days", "Item forgotten after", "int", 180, group="General", min=14, max=1095, unit="days",
            help="Items not worn for more days than this end up among the «forgotten» ones."),
    setting("wardrobe.photo.max_mb", "Largest photo size", "int", 10, group="General", min=1, max=15, unit="MB",
            help="Bigger photos are refused: shrink them first."),
    setting("wardrobe.suggest.count", "Suggested outfits", "int", 3, group="Suggestions", min=1, max=10,
            help="How many outfits I propose when you ask what to wear."),
    setting("wardrobe.suggest.exclude_recent_days", "Don't propose again for", "int", 4, group="Suggestions", min=0, max=30,
            unit="days", help="An item or outfit marked «Worn» is not proposed again for these days."),
    setting("wardrobe.tracking.goal_times", "«Worn» goal", "int", 0, group="Worn", min=0, max=31,
            help="How many times you want to record what you wear in the period. 0 = no goal (you record only when you feel like it)."),
    setting("wardrobe.tracking.goal_per", "Goal period", "enum", "week", group="Worn",
            options=[("day", "Per day"), ("week", "Per week"), ("month", "Per month")],
            help="The period the «Worn» goal counts in.",
            depends_on={"key": "wardrobe.tracking.goal_times", "not_equals": 0}),
    *reminder_settings("wardrobe", help="Only with a goal, only if you are behind and you haven't recorded anything today. One at a time; the time is changed in the agenda (Wardrobe reminder)."),
    voice_setting("wardrobe", True),
    setting("wardrobe.review.enabled", "Monthly review", "bool", False, group="Notifications",
            help="Once a month: forgotten items, to repair, in the laundry for long, outfits to review."),
]).follow_personal()                                       # week start, currency: personal settings shared by every module

hub = Hub(HUB_API_URL)
store = Store(hub)
wardrobe = Wardrobe(store, hub, settings.get, TZ)
agenda = AgendaClient("wardrobe", HUB_API_URL)
# Reflection signals (forgotten pieces, laundry backlog, to repair + weekly worn count) → Archive signals-store.
# evaluate goes through the module global so tests can swap ``wardrobe``.
signals = Signals("wardrobe", "wardrobe", evaluate=lambda: wardrobe.signals(), hub_api_url=HUB_API_URL)

app = FastAPI(title="Hestia-Wardrobe", version=SERVICE_VERSION)
input_errors.accept(app)   # a wrong date or number from the caller = 422, never a crash
from hestia_common.web_origin import accept_home_pages  # noqa: E402 - after the path of the shared package
accept_home_pages(app)
from hestia_common import occurred  # noqa: E402 - after the path of the shared package
occurred.accept(app)   # a thing marked without network keeps its own time


@app.exception_handler(domain.Invalid)
async def _invalid(_: Request, exc: domain.Invalid):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(PhotoError)
async def _photo(_: Request, exc: PhotoError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(NotFound)
async def _not_found(_: Request, exc: NotFound):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(StoreUnavailable)
async def _store_down(_: Request, exc: StoreUnavailable):
    return failures.answer(exc, archive=True)


@app.exception_handler(HubError)
async def _hub_error(_: Request, exc: HubError):
    logger.warning("[🔄] event=wardrobe_hub_call_failed status=%s", exc.status)
    return failures.answer(exc, status=502)


def _refresh() -> None:
    store.refresh()


@app.get("/health")
def health():
    return {"status": "ok", "service": "hestia_wardrobe", "version": SERVICE_VERSION, "mirror_loaded": store.loaded,
            "rows": len(store.rows), "cursor": store.cursor}


@app.get("/api/logs")
def get_logs(limit: int = 200, level: str | None = None, contains: str | None = None):
    logs = log_buffer.query(limit=limit, level=level, contains=contains)
    return {"service": "hestia_wardrobe", "count": len(logs), "logs": logs}


# ── meta & vocabularies ──────────────────────────────────────────────────────
@app.get(f"{API}/meta")
def meta():
    _refresh()
    return wardrobe.meta()


@app.get(f"{API}/vocabularies")
def vocabularies():
    return wardrobe.vocabularies()


@app.put(f"{API}/vocabularies/{{name}}")
def vocabulary_save(name: str, body: dict = Body(...)):
    return {"name": name, "values": wardrobe.set_vocabulary(name, body.get("values") or [])}


# ── pieces ───────────────────────────────────────────────────────────────────
@app.get(f"{API}/pieces")
def pieces(kind: str = "", category: str = "", status: str = "", season: str = "", style: str = "", occasion: str = "",
           color: str = "", q: str = "", favorite: bool | None = None, not_worn_days: int | None = None,
           sort: str = "recent", include_archived: bool = False, limit: int = 500, offset: int = 0):
    _refresh()
    return wardrobe.pieces(kind=kind, category=category, status=status, season=season, style=style, occasion=occasion,
                           color=color, q=q, favorite=favorite, not_worn_days=not_worn_days, sort=sort,
                           include_archived=include_archived, limit=limit, offset=offset)


@app.post(f"{API}/pieces")
def piece_create(body: dict = Body(...)):
    upload = body.pop("photo", None)
    created = wardrobe.save_piece(body)
    if upload:
        created = wardrobe.add_photo("piece", created["id"], upload, cover=True)["item"]
    return created


@app.post(f"{API}/pieces/bulk")
def pieces_bulk(body: dict = Body(...)):
    out = wardrobe.bulk([str(i) for i in body.get("ids") or []], body.get("changes") or {})
    signals.changed()
    return out


@app.post(f"{API}/pieces/washed")
def pieces_washed(body: dict = Body(...)):
    """``{ids}`` are clean again, and back from the laundry; ``{undo}`` (what the answer gave) puts back what there was."""
    out = wardrobe.unwashed(body["undo"]) if isinstance(body.get("undo"), list) else wardrobe.washed([str(i) for i in body.get("ids") or []])
    signals.changed()
    return out


# ── the page of a shop (docs/work/2027-01-01-wardrobe-items-and-links §3.2) ──
@app.exception_handler(PageUnread)
async def _page_unread(_: Request, exc: PageUnread):
    return JSONResponse(status_code=503 if exc.later else 422, content={"detail": str(exc), "later": exc.later})


@app.post(f"{API}/from-link")
def piece_from_link(body: dict = Body(...)):
    """``{link}`` → the fields of a new item and its picture, to check in the form. Saves nothing."""
    return wardrobe.from_link(str(body.get("link") or ""))


@app.post(f"{API}/pieces/{{id}}/read-link")
def piece_read_link(id: str, body: dict = Body(default={})):
    """Reads the shop page of an item (``link`` = a new one) and fills only what is empty."""
    return wardrobe.fill_from_link(id, str((body or {}).get("link") or ""))


@app.get(f"{API}/links")
def links_state():
    """«Read the shop pages»: what it is doing (``<hxk-job>``) and how many pages wait."""
    return {**wardrobe.links_job.view(), "waiting": len(wardrobe.links_to_read())}


@app.post(f"{API}/links/read")
def links_read():
    """Asked by the owner, or by the agenda job ``wardrobe.links``: goes on behind."""
    _refresh()
    waiting = len(wardrobe.links_to_read())
    if waiting and not wardrobe.links_job.running:
        threading.Thread(target=_read_links, daemon=True, name="wardrobe-links").start()
    return {"started": bool(waiting), "waiting": waiting}


def _read_links() -> None:
    try:
        wardrobe.read_links()
        signals.changed()
    except Exception as exc:                          # the job already says it in words
        logger.warning("[🔄] event=wardrobe_links_failed error=%s fallback=next_night", exc)


@app.get(f"{API}/pieces/{{id}}")
def piece_get(id: str):
    _refresh()
    return wardrobe.piece_detail(id)


@app.patch(f"{API}/pieces/{{id}}")
def piece_update(id: str, body: dict = Body(...)):
    out = wardrobe.save_piece(body, id, partial=True)
    signals.changed()
    return out


@app.delete(f"{API}/pieces/{{id}}")
def piece_delete(id: str, hard: bool = False):
    out = wardrobe.delete_piece(id, hard=hard)
    signals.changed()
    return out


@app.post(f"{API}/pieces/{{id}}/photos")
def piece_photo_add(id: str, body: dict = Body(...)):
    return wardrobe.add_photo("piece", id, body.get("photo") or body, cover=bool(body.get("cover")))


@app.delete(f"{API}/pieces/{{id}}/photos/{{photo_id}}")
def piece_photo_remove(id: str, photo_id: str):
    return wardrobe.remove_photo("piece", id, photo_id)


@app.post(f"{API}/pieces/{{id}}/photos/{{photo_id}}/cover")
def piece_photo_cover(id: str, photo_id: str):
    return wardrobe.set_cover("piece", id, photo_id)


@app.get(f"{API}/files/{{photo_id}}")
def photo_file(photo_id: str, size: str = "thumb"):
    """Image as ``{mime, data_b64}`` (plugin contract: the WebUI serves the bytes, cached by immutable id)."""
    return wardrobe.photo_file(photo_id, size)


# ── outfits ──────────────────────────────────────────────────────────────────
@app.get(f"{API}/search/clothes")
def search_clothes(q: str = "", limit: int = 5):
    """«Search everything» (dossier docs/work/2026-11-27-webui-rethink piece 3): items (the wardrobe's own search:
    name, brand, colours, materials, tags) and then outfits."""
    if not finder.words(q):
        return {"items": []}
    _refresh()
    cap = max(1, min(int(limit or 5), finder.MAX_LIMIT))
    hits = [finder.hit(p.get("name"), hint=p.get("brand") or "", icon="shirt", link=f"items/{p['id']}")
            for p in wardrobe.pieces(q=q, limit=cap)["items"]]
    hits += [finder.hit(o.get("name"), hint=tr("Outfit"), icon="grid", link=f"outfit/{o['id']}")
             for o in wardrobe.outfits(q=q, limit=cap)["items"]]
    return {"items": hits[:cap]}


@app.get(f"{API}/outfits")
def outfits(q: str = "", piece: str = "", season: str = "", occasion: str = "", style: str = "",
            favorite: bool | None = None, include_archived: bool = False, sort: str = "recent", limit: int = 300, offset: int = 0):
    _refresh()
    return wardrobe.outfits(q=q, piece=piece, season=season, occasion=occasion, style=style, favorite=favorite,
                            include_archived=include_archived, sort=sort, limit=limit, offset=offset)


@app.post(f"{API}/outfits")
def outfit_create(body: dict = Body(...)):
    return wardrobe.save_outfit(body)


@app.get(f"{API}/outfits/{{id}}")
def outfit_get(id: str):
    _refresh()
    return wardrobe.outfit_detail(id)


@app.patch(f"{API}/outfits/{{id}}")
def outfit_update(id: str, body: dict = Body(...)):
    return wardrobe.save_outfit(body, id, partial=True)


@app.delete(f"{API}/outfits/{{id}}")
def outfit_delete(id: str, hard: bool = False):
    return wardrobe.delete_outfit(id, hard=hard)


@app.post(f"{API}/outfits/{{id}}/photos")
def outfit_photo_add(id: str, body: dict = Body(...)):
    return wardrobe.add_photo("outfit", id, body.get("photo") or body, cover=bool(body.get("cover")))


@app.delete(f"{API}/outfits/{{id}}/photos/{{photo_id}}")
def outfit_photo_remove(id: str, photo_id: str):
    return wardrobe.remove_photo("outfit", id, photo_id)


@app.post(f"{API}/outfits/{{id}}/alternatives")
def outfit_alternative(id: str, body: dict = Body(...)):
    """``{for, piece_id, remove?}``: an item that can be worn in the place of one of the outfit."""
    return wardrobe.alternative(id, str(body.get("for") or ""), str(body.get("piece_id") or ""), remove=bool(body.get("remove")))


@app.post(f"{API}/outfits/{{id}}/worn")
def outfit_worn(id: str, body: dict = Body(default={})):
    out = wardrobe.mark_worn({**(body or {}), "outfit_id": id})
    signals.changed()
    return out


@app.delete(f"{API}/outfits/{{id}}/worn/today")
def outfit_unworn(id: str, date: str = ""):
    out = wardrobe.unmark_outfit(id, date)
    signals.changed()
    return out


# ── "Worn" marks ────────────────────────────────────────────────────────────
@app.get(f"{API}/wears")
def wears(date_from: str = "", date_to: str = "", limit: int = 200):
    _refresh()
    return wardrobe.wears(date_from=date_from, date_to=date_to, limit=limit)


@app.post(f"{API}/wears")
def wear_create(body: dict = Body(...)):
    out = wardrobe.mark_worn(body)
    signals.changed()
    return out


@app.delete(f"{API}/wears/{{id}}")
def wear_delete(id: str):
    out = wardrobe.delete_wear(id)
    signals.changed()
    return out


# ── suggestions & stats ──────────────────────────────────────────────────────
@app.post(f"{API}/suggest")
def suggest(body: dict = Body(default={})):
    _refresh()
    b = body or {}
    temp = b.get("temp_c")
    return wardrobe.suggest(day=b.get("date") or "", occasion=b.get("occasion") or "", styles=b.get("styles"),
                            temp_c=float(temp) if temp not in (None, "") else None, rain=_opt_bool(b.get("rain")),
                            count=b.get("count"), exclude_recent_days=b.get("exclude_recent_days"),
                            place=b.get("place") or "")


def _opt_bool(value) -> bool | None:
    """Missing/empty = «use the forecast»; anything else is the user's own answer."""
    if value in (None, ""):
        return None
    return is_yes(value)


@app.post(f"{API}/suggest/save")
def suggest_save(body: dict = Body(...)):
    return wardrobe.save_suggestion(body.get("slots") or [], body.get("name") or "", body.get("source") or "user")


@app.get(f"{API}/stats")
def stats():
    _refresh()
    return wardrobe.stats()


@app.get(f"{API}/summary")
def summary():
    _refresh()
    return wardrobe.summary()


def _recap_piece(day, nxt) -> dict:
    """Daily recap piece (docs/work/2026-10-20-daily-recap)."""
    return recap.piece("wardrobe", tr("Wardrobe"), icon="shirt", emoji="👕", order=50, **wardrobe.recap(day, nxt))


app.include_router(recap.recap_router("wardrobe", _recap_piece, today=lambda: wardrobe.today()))


# ── the owner's day: card on the home, step on the path (docs/work/2026-12-24-day-in-one-tap) ──
day = WardrobeDay(wardrobe, API)


def _day_steps(d):
    _refresh()
    return day.steps(d)


app.include_router(day_router("wardrobe", _day_steps, today=lambda: wardrobe.today()))


@app.get(f"{API}/tile")
def tile():
    _refresh()
    return day.tile()


@app.get(f"{API}/dress")
def dress():
    """The page «Get dressed»: what is on today, or the ideas for the weather with a picture each."""
    _refresh()
    ideas, on = day.ideas(), day.worn(wardrobe.today())
    return {**ideas, "worn": on, "degrees": day.degrees(ideas.get("weather"))}


@app.get("/api/module/context")
def module_context(budget: int = 400, topic: str = ""):
    """Assistant context contract (SPEC §6.2): a short caveman line Oracle may include. ``topic`` = a signal key
    (``forgotten``, ``laundry_backlog``, ``to_repair``) → the detail behind it; unknown topic → the normal line."""
    _refresh()
    return wardrobe.context(budget, topic)


@app.post(f"{API}/signals/run")
def signals_run():
    """Agenda job ``wardrobe.signals``: re-evaluate the reflection signals and the weekly worn count, sync to Archive."""
    _refresh()
    return signals.run()


# ── collections (capsule, packing lists, shopping) ───────────────────────────
@app.get(f"{API}/collections")
def collections(type: str = "", include_archived: bool = False):
    _refresh()
    return wardrobe.collections(type=type, include_archived=include_archived)


@app.post(f"{API}/collections")
def collection_create(body: dict = Body(...)):
    return wardrobe.save_collection(body)


@app.post(f"{API}/collections/packing")
def collection_packing(body: dict = Body(default={})):
    b = body or {}
    temp = b.get("temp_c")
    return wardrobe.packing(name=b.get("name") or "", date_from=b.get("from") or b.get("date_from") or "",
                            date_to=b.get("to") or b.get("date_to") or "", place=b.get("place") or "",
                            occasion=b.get("occasion") or "", temp_c=float(temp) if temp not in (None, "") else None,
                            rain=_opt_bool(b.get("rain")))


@app.get(f"{API}/collections/{{id}}")
def collection_get(id: str):
    return wardrobe.collection_detail(id)


@app.patch(f"{API}/collections/{{id}}")
def collection_update(id: str, body: dict = Body(...)):
    return wardrobe.save_collection(body, id, partial=True)


@app.post(f"{API}/collections/{{id}}/check")
def collection_check(id: str, body: dict = Body(...)):
    return wardrobe.toggle_check(id, str(body.get("item_id") or ""), body.get("checked"))


@app.delete(f"{API}/collections/{{id}}")
def collection_delete(id: str):
    return wardrobe.delete_collection(id)


# ── AI help, export / import ─────────────────────────────────────────────────
# A photo sent in chat comes here (Oracle attachment hand-off, Telegram and WebUI): with these words in its caption, or
# without words when Oracle sees that it shows what ``about`` says.
ATTACHMENT_HANDLERS = [{"mime": ["image/jpeg", "image/png", "image/webp"], "label": "Wardrobe item",
                        "path": f"{API}/attachments", "match": list(words("wardrobe.attachment_hint")),
                        "about": "one garment, shoe, bag or accessory shown to be kept: laid flat, hanging, worn in front of a mirror, or in a shop picture"}]


@app.post(f"{API}/attachments")
def attachment(body: dict = Body(...)):
    return wardrobe.from_chat_photo(str(body.get("blob_id") or ""))


@app.post(f"{API}/describe-photo")
def describe_photo(body: dict = Body(...)):
    return wardrobe.describe_photo(body.get("photo") or body)


@app.get(f"{API}/export")
def export():
    return wardrobe.export()


@app.post(f"{API}/import")
def import_json(body: dict = Body(...)):
    out = wardrobe.import_json(str(body.get("text") or ""))
    signals.changed()
    return out


# ── quick actions (WebUI Home) ───────────────────────────────────────────────
@app.get(f"{API}/quick/outfits")
def quick_outfits():
    _refresh()
    return wardrobe.quick_chips()


@app.post(f"{API}/quick/{{id}}")
def quick_mark(id: str, body: dict = Body(default={})):
    b = body or {}
    out = wardrobe.quick_mark(id, b.get("date"), b.get("note") or "", b.get("source") or "webui")
    signals.changed()
    return out


@app.delete(f"{API}/quick/{{id}}")
def quick_undo(id: str, date: str = ""):
    out = wardrobe.quick_undo(id, date)
    signals.changed()
    return out


# ── notifications through Hermes (agenda jobs; both off by default) ──────────
def _notify(key: str, title: str, text: str, actions: list[dict], *, replaces: bool, page: str = "") -> None:
    body = reminder_event(module="wardrobe", domain="wardrobe", key=key, title=title, text=text, actions=actions,
                          page=page, voice=bool(settings.get("wardrobe.notifications.voice", True)))
    if not replaces:                                   # a one-off question (delete), not a reminder thread
        body["payload"].pop("replaces", None)
    hub.ok("hermes", "POST", "api/events/ingest", body=body, timeout=8)


@app.post(f"{API}/reminder/check")
def reminder_check():
    _refresh()
    decision = wardrobe.reminder_decision()
    if not decision.get("send"):
        logger.info("event=wardrobe_reminder_skipped why=%s", decision.get("why"))
        return decision
    goal = decision["goal"]
    actions = [{"id": f"wear-{i}", "label": c["label"], "text": f"👕 {c['label']}", "style": "primary" if i == 0 else None,
                "service": "wardrobe", "method": "POST", "path": f"{API}/quick/{c['id']}", "body": {"source": "reminder"},
                "resolves": True} for i, c in enumerate(decision.get("chips") or [])]
    actions.append({"id": "skip", "label": tr("Skip"), "text": "⏭ Skip", "service": "wardrobe", "method": "POST",
                    "path": f"{API}/reminder/skip", "body": {}})
    try:
        _notify("wardrobe.reminder", tr("Wardrobe"), tr("👕 What are you wearing today? · {0}", goal['hint']), actions, replaces=True,
                page="outfit")
        wardrobe.mark_reminder_sent()
    except Exception as exc:
        logger.warning("[🔄] event=wardrobe_reminder_emit_failed error=%s fallback=next_check", exc)
        return {"send": False, "why": "hermes_unreachable"}
    logger.info("event=wardrobe_reminder_sent hint=%s", goal["hint"])
    return {"send": True}


@app.post(f"{API}/reminder/skip")
def reminder_skip(body: dict = Body(default={})):
    """«Not today» on the reminder, «Keep» on a delete question: nothing to do, Hermes closes the card."""
    return {"ok": True, "message": str((body or {}).get("message") or tr("Ok, nothing for today"))[:120]}


@app.post(f"{API}/review/run")
def review_run():
    if not settings.get("wardrobe.review.enabled", False):
        return {"send": False, "why": "disabled"}
    _refresh()
    s = wardrobe.stats()
    repair = [domain.called(p) for p in wardrobe.pieces(status="to_repair")["items"]]
    laundry = [domain.called(p) for p in wardrobe.pieces(status="laundry")["items"]
               if str(p.get("updated_at") or "")[:10] < (wardrobe.today().isoformat()[:8] + "01")]
    review = [o["name"] for o in wardrobe.outfits(limit=500)["items"] if not o["complete"]]
    lines = []
    if s["forgotten"]:
        lines.append(tr("• Forgotten: {0} (e.g. {1})", len(s['forgotten']), ', '.join(f['name'] for f in s['forgotten'][:3])))
    if repair:
        lines.append(tr("• To repair: {0}", ', '.join(repair[:5])))
    if laundry:
        lines.append(tr("• In the laundry for long: {0}", ', '.join(laundry[:5])))
    if review:
        lines.append(tr("• Outfits to review: {0}", ', '.join(review[:5])))
    if not lines:
        return {"send": False, "why": "nothing_to_say"}
    try:
        _notify("wardrobe.review", tr("Wardrobe of the month"), tr("👕 Wardrobe review\n") + "\n".join(lines), [],
                replaces=True, page="stats")
    except Exception as exc:
        logger.warning("[🔄] event=wardrobe_review_emit_failed error=%s fallback=next_month", exc)
        return {"send": False, "why": "hermes_unreachable"}
    return {"send": True, "lines": lines}


def _agenda_rules() -> list[dict]:
    return [job_rule("wardrobe.reminder", "Wardrobe reminder", service="wardrobe", path=f"{API}/reminder/check",
                     recurrence="FREQ=DAILY", start_at="2026-01-01T08:30:00", tz=TZ,
                     tells=tells("{days} at {time} I ask you what you are wearing, at most {wardrobe.reminder.max_per_week} times a week.",
                                 on="wardrobe.reminder.enabled", page="wardrobe:start"),
                     description="Asks what you are wearing only if you have a «Worn» goal, you are behind and you haven't recorded anything today. Off in the settings = it sends nothing (default)."),
            job_rule("wardrobe.review", "Monthly wardrobe review", service="wardrobe", path=f"{API}/review/run",
                     recurrence="FREQ=MONTHLY;BYDAY=1SU", start_at="2026-01-04T10:00:00", tz=TZ,
                     tells=tells("{days} at {time} I show you the clothes you forgot and the ones to repair.",
                                 on="wardrobe.review.enabled", page="wardrobe:start"),
                     description="Forgotten items, to repair, in the laundry for long, outfits to review. Only if the monthly review is on in the settings."),
            job_rule("wardrobe.links", "Shop pages of the clothes", service="wardrobe", path=f"{API}/links/read",
                     recurrence="FREQ=DAILY", start_at="2026-01-01T12:30:00", tz=TZ,
                     tells=tells("{days} at {time} I read the shop pages I have not read yet, and once a week the price of what you wish for.",
                                 page="wardrobe:start"),
                     description="Fills brand, materials, washing and picture of the items with a shop link not read yet. It needs the computer that opens web pages."),
            signals_rule("wardrobe", "Wardrobe", path=f"{API}/signals/run", tz=TZ)]


# ── plugin (UI bundle) ───────────────────────────────────────────────────────
ui = PluginClient("wardrobe", title="Wardrobe", icon="shirt", color="purple",
                  description="Items, accessories, outfits and what to wear.", dist=UI_DIST, version=SERVICE_VERSION)
ui.webui(
    offline=on_device(ready=[
        f"{API}/dress",
        f"{API}/meta",
        f"{API}/pieces?status=active,laundry,lent,stored,to_repair&limit=1000&sort=name",
        f"{API}/pieces?limit=600&sort=recent&kind=garment,shoes",
        f"{API}/pieces?limit=600&sort=recent&kind=accessory",
        f"{API}/outfits?limit=1000&sort=favorites",
        f"{API}/outfits?sort=favorites&limit=400",
        f"{API}/collections",
        f"{API}/stats", f"{API}/summary", f"{API}/wears?limit=8"], each=[
            each_of(f"{API}/pieces?status=active,laundry,lent,stored,to_repair&limit=1000&sort=name", f"{API}/pieces/{{id}}",
                    pictures=[f"{API}/files/{{photos}}?size=thumb", f"{API}/files/{{photos}}?size=medium"]),
            each_of(f"{API}/outfits?limit=1000&sort=favorites", f"{API}/outfits/{{id}}", pictures=[f"{API}/files/{{photos}}?size=medium"]),
            each_of(f"{API}/collections", f"{API}/collections/{{id}}")], hide=["price", "cost_per_wear", "budget"], writes=[
            f"POST {API}/outfits/*/worn", f"DELETE {API}/outfits/*/worn/today", f"POST {API}/wears",
            f"DELETE {API}/wears/*", f"POST {API}/pieces/washed", f"POST {API}/quick/*", f"DELETE {API}/quick/*",
            f"POST {API}/collections/*/check"]),
    entry="wardrobe.js", api_prefix=f"{API}/",
    searches=[search("clothes", "Clothes", f"{API}/search/clothes", icon="shirt", order=70)],
    pages=[page("start", "Wardrobe", element="wardrobe-start", icon="shirt", order=50, inside="Start from an item",
                tile={"source": f"{API}/tile", "rank": 10},
                help="Touch an item and see every outfit that uses it."),
           page("today", "Get dressed", element="wardrobe-dress", icon="sparkle", order=49, parent="start",
                help="Three ideas for the weather of today: scroll, and say which one you wear."),
           page("outfit", "My outfits", element="wardrobe-outfits", icon="grid", order=51, parent="start"),
           page("pieces", "All items", element="wardrobe-pieces", icon="shirt", order=52, parent="start",
                help="All your items with photos, filters and search."),
           page("items/:id", "Item", element="wardrobe-piece", detail=True, parent="pieces"),
           page("accessories", "Accessories", element="wardrobe-accessories", icon="tag", order=53, parent="start"),
           page("outfit/:id", "Outfit", element="wardrobe-outfit", detail=True, parent="outfit"),
           page("what-to-wear", "What should I wear", element="wardrobe-suggest", icon="sparkle", order=54, parent="start"),
           page("stats", "Statistics", element="wardrobe-stats", icon="chart", order=55, parent="start"),
           page("lists", "Suitcases and lists", element="wardrobe-collections", icon="list", order=56, parent="start"),
           page("lists/:id", "alt::List", element="wardrobe-collection", detail=True, parent="lists"),
           page("vocabularies", "Categories, colours and more", element="wardrobe-vocab", detail=True, parent="pieces")],
    widgets=[widget("today", "Wearing today", element="wardrobe-today-widget", sizes=["m", "l"], auto=True,
                    open_page="outfit", icon="shirt",
                    params={"occasion": {"type": "string", "label": "Occasion (e.g. office)"}}),
             widget("suggested", "Today's outfit", element="wardrobe-suggest-widget", sizes=["m", "l"],
                    open_page="what-to-wear", icon="sparkle",
                    params={"occasion": {"type": "string", "label": "Occasion"}}),
             widget("laundry", "To wash", element="wardrobe-laundry-widget", sizes=["s", "m"], open_page="pieces",
                    icon="refresh"),
             widget("forgotten", "Forgotten clothes", element="wardrobe-forgotten-widget", sizes=["m", "l"], auto=True,
                    open_page="stats", icon="clock"),
             widget("numbers", "Wardrobe in numbers", element="wardrobe-kpi-widget", sizes=["s", "m"], auto=True,
                    open_page="stats", icon="chart"),
             widget("latest", "Latest outfits", element="wardrobe-recent-widget", sizes=["m", "l"], open_page="outfit",
                    icon="clock")],
    quick_actions=[
        quick_action("worn", "Outfit worn", "POST", f"{API}/quick/{{id}}", icon="shirt", group="Wardrobe",
                     source=f"{API}/quick/outfits", undo={"method": "DELETE", "path": f"{API}/quick/{{id}}"},
                     favorite=True, order=50),
    ],
)
app.include_router(ui.router())
app.include_router(settings.router())

# ── export / import (hestia_common.transfer; reminder/alert rows are runtime state) ─────────────────────
transfer = Transfer("wardrobe", hub, sections=[
    StoreSection("pieces", "Items", store, ["piece"], icon="shirt",
                 subtitle=lambda r: " · ".join(x for x in (r["data"].get("category"), r["data"].get("brand")) if x),
                 depends_on=["vocabularies", "photos"]),
    StoreSection("outfit", "Outfit", store, ["outfit"], icon="sparkle", depends_on=["pieces", "photos"]),
    StoreSection("worn", "alt::Worn", store, ["wear"], icon="history",
                 title=lambda r: tr("Worn on {0}", r['data'].get('date')), depends_on=["pieces", "outfit"]),
    StoreSection("lists", "Lists", store, ["collection"], icon="list", depends_on=["pieces", "outfit"]),
    StoreSection("vocabularies", "Categories, colours and more", store, ["taxonomy"], icon="tag", title=lambda r: r["id"]),
    StoreSection("photos", "Photo", store, ["photo"], icon="camera", file_fields=["original", "medium", "thumb"],
                 title=lambda r: r["data"].get("name") or tr("Photo"), subtitle=lambda r: r["data"].get("owner") or ""),
])
app.include_router(transfer.router())


# ── MCP tools (domain wardrobe; Oracle calls them, the logic stays here) ─────
def _t(fn):
    def run(**kw):
        try:
            store.refresh()
            return fn(**{k: v for k, v in kw.items() if v is not None})
        except (domain.Invalid, NotFound, PhotoError) as exc:
            return {"error": str(exc)}
    return run


def _brief_piece(p: dict) -> dict:
    return {"id": p["id"], "brand": p.get("brand") or None, "name": p["name"], "kind": p["kind"], "category": p.get("subcategory_label") or p.get("category_label"),
            "colors": [c["name"] for c in p.get("colors") or []], "seasons": p.get("seasons"), "styles": p.get("styles"),
            "status": p.get("status_label"), "clean": {"to_wash": "to wash", "worn": f"worn {p['wash']['uses']} of {p['wash']['limit']} times before a wash"}
            .get(p["wash"]["state"]) if p.get("wash") else None, "last_worn": p.get("last_worn"), "favorite": p.get("favorite") or None}


# ── display blocks: how Telegram shows a result without the model (hestia_common.display) ──
def summary_display(s: dict) -> dict:
    lines = [x for x in str(s.get("text") or "").split(" · ") if x]
    if s.get("laundry"):
        lines.append(tr("In the laundry: ") + ", ".join(s["laundry"][:5]))
    if s.get("to_wash"):
        lines.append(tr("To wash: ") + ", ".join(s["to_wash"][:5]))
    if s.get("forgotten"):
        lines.append(tr("To pick up: ") + ", ".join(s["forgotten"][:4]))
    return display(tr("Wardrobe"), lines=[x for x in lines if not x.startswith((tr("in the laundry {0}", "").strip() + " ", tr("to wash {0}", "").strip() + " "))],
                   actions=[action(tr("What should I wear"), "wardrobe_suggest", style="primary"), action(tr("Search"), "wardrobe_search"),
                            action(tr("Add item"), "wardrobe_add")])


def suggest_display(r: dict) -> dict:
    w = r.get("weather") or {}
    sub = " · ".join(str(x) for x in (r.get("hint"), f"{w['temp_c']:.0f}°" if isinstance(w.get("temp_c"), (int, float)) else "")
                     if x)
    rows = [item(o["name"] or tr("Idea {0}", n), [", ".join(o["pieces"]), (o.get("why") or [""])[0]])
            for n, o in enumerate(r.get("items") or [], 1)]
    acts = [action(tr("I'll wear {0}", o['name'] or f'idea {n}')[:24], "wardrobe_log_worn",
                   {"outfit": o["name"]} if o.get("saved") else {"pieces": o["piece_ids"]}, style="primary" if n == 1 else "")
            for n, o in enumerate((r.get("items") or [])[:3], 1)]
    return display(tr("What should I wear"), subtitle=sub, items=rows, open=place("what-to-wear"),
                   lines=[] if rows else [tr("I can't find a suitable combination among the available items.")],
                   actions=acts + [action(tr("More ideas"), "wardrobe_suggest")])


try:
    from hestia_common.mcp_helpers import MCPTool, create_mcp_router, mount_missing_rest_routes

    def _search(query: str = "", kind: str = "", category: str = "", season: str = "", status: str = "",
                color: str = "", not_worn_days: int | None = None, limit: int = 15) -> dict:
        r = wardrobe.pieces(q=query, kind=kind, category=category, season=season, status=status, color=color,
                            not_worn_days=not_worn_days, limit=max(1, min(int(limit), 40)))
        return {"total": r["total"], "items": [_brief_piece(p) for p in r["items"]]}

    def _piece(piece: str = "") -> dict:
        p = wardrobe.find_piece(piece)
        if not p:
            return {"error": tr("item '{0}' not found", piece)}
        d = wardrobe.piece_detail(p["id"])
        return {**_brief_piece(d), "model": d.get("model") or None, "size": d.get("size"), "materials": d.get("materials"),
                "measures": d.get("measures") or None, "care": d.get("care") or None, "purchase": d.get("purchase"),
                "shop_prices": d.get("prices") or None, "replaces": (d.get("replaces_piece") or {}).get("name"),
                "replaced_by": [domain.called(x) for x in d["replaced_by"]] or None, "wear_count": d.get("wear_count"), "cost_per_wear": d.get("cost_per_wear"),
                "outfits": [o["name"] for o in d["outfits"]],
                "same_model_outfits": [o["name"] for t in d["twins"] for o in t["outfits"]] if not d["outfits"] else None, "notes": d.get("notes")}

    def _add(name: str = "", category: str = "", colors: list | None = None, brand: str = "", size: str = "",
             seasons: list | None = None, styles: list | None = None, materials: list | None = None, price: float | None = None,
             purchase_date: str = "", store_name: str = "", notes: str = "", status: str = "active",
             warmth: int | None = None, formality: int | None = None, link: str = "") -> dict:
        given = {k: v for k, v in {"name": name, "category": category, "colors": colors, "brand": brand, "size": size,
                                   "seasons": seasons, "styles": styles, "materials": materials, "notes": notes, "status": status,
                                   "warmth": warmth, "formality": formality}.items() if v not in (None, "", [])}
        read, unread = {}, ""
        if link:
            try:                                       # the chat waits 30 seconds for a tool
                read = wardrobe.read_link(link, seconds=12, think=10)
            except PageUnread as exc:
                unread = str(exc)
                if not (name and category):
                    return {"error": unread, "tell": "Ask what item it is: with a name and a category it is saved with its link"
                                                     + (", and the page is read later." if exc.later else ".")}
        found = dict(read.get("fields") or {})
        shop = found.pop("store", "")
        if category:
            found.pop("subcategory", None)
            found.pop("kind", None)
        price_now = read.get("price") or {}
        p = wardrobe.save_piece({**found, **given, "prices": [{"date": wardrobe.today().isoformat(), **price_now}] if price_now else [],
                                 "link_read": read.get("link_read") or "",
                                 "purchase": {"price": price, "date": purchase_date or None, "store": store_name or shop, "link": link}})
        if read.get("pictures"):
            try:
                p = wardrobe.add_photo("piece", p["id"], read["pictures"][0], cover=True)["item"]
            except (domain.Invalid, PhotoError) as exc:
                logger.info("event=wardrobe_shop_picture_refused error=%s", exc)
        return {"saved": True, **_brief_piece(p), "materials": p.get("materials") or None, "shop_price": price_now or None,
                **({"page_not_read": unread} if unread else {})}

    def _edit(piece: str = "", changes: dict | None = None, status: str = "", favorite: bool | None = None,
              location: str = "") -> dict:
        p = wardrobe.find_piece(piece)
        if not p:
            return {"error": tr("item '{0}' not found", piece)}
        upd = {k: v for k, v in (changes or {}).items() if k not in ("id", "photos")}
        if status:
            upd["status"] = status
        if favorite is not None:
            upd["favorite"] = favorite
        if location:
            upd["location"] = location
        d = wardrobe.save_piece(upd, p["id"], partial=True)
        signals.changed()
        return {"saved": True, **_brief_piece(d)}

    def _outfits(query: str = "", piece: str = "", season: str = "", occasion: str = "", favorite: bool | None = None,
                 limit: int = 15) -> dict:
        start = wardrobe.find_piece(piece) if piece else None
        if piece and not start:
            return {"error": tr("item '{0}' not found", piece)}
        r = wardrobe.outfits(q=query, piece=(start or {}).get("id", ""), season=season, occasion=occasion, favorite=favorite, limit=max(1, min(int(limit), 40)))
        return {"total": r["total"], "items": [{"id": o["id"], "name": o["name"], "pieces": [" / ".join(domain.called(y) for y in (x, *x["alternatives"])) for x in o["pieces"]],
                                                "occasions": o.get("occasions"), "seasons": o.get("seasons"),
                                                "favorite": o.get("favorite") or None, "last_worn": o.get("last_worn"),
                                                "weather": o.get("weather") or None, "look": o.get("look") or None,
                                                "available": o["available"], "complete": o["complete"]} for o in r["items"]]}

    def _create_outfit(name: str = "", pieces: list | None = None, occasions: list | None = None,
                       styles: list | None = None, favorite: bool = False) -> dict:
        ids, missing = [], []
        for text in pieces or []:
            p = wardrobe.find_piece(str(text))
            (ids.append(p["id"]) if p else missing.append(text))
        if missing:
            return {"error": tr("items not found: {0}", ', '.join(map(str, missing)))}
        o = wardrobe.save_outfit({"name": name, "piece_ids": ids, "occasions": occasions, "styles": styles,
                                  "favorite": favorite, "source": "assistant"})
        return {"saved": True, "id": o["id"], "name": o["name"], "pieces": [domain.called(x) for x in o["pieces"]]}

    def _suggest(occasion: str = "", temp_c: float | None = None, rain: bool | None = None, date: str = "",
                 styles: list | None = None, count: int | None = None, place: str = "") -> dict:
        r = wardrobe.suggest(day=date, occasion=occasion, temp_c=temp_c, rain=rain, styles=styles, count=count,
                             place=place)
        out = {"date": r["date"], "season": r["season"], "hint": r.get("hint"), "weather": r.get("weather"),
               "items": [{"outfit_id": i.get("outfit_id"), "saved": i["saved"], "name": i["name"],
                          "pieces": [f"{domain.called(x)} ({domain.SLOTS[x['slot']].lower()})" for x in i["pieces"]],
                          "piece_ids": [x["id"] for x in i["pieces"]], "why": i["reasons"]} for i in r["items"]]}
        return {**out, "display": suggest_display(out)}

    def _worn(outfit: str = "", pieces: list | None = None, date: str = "", note: str = "") -> dict:
        body = {"date": date or None, "note": note, "source": "assistant"}
        if outfit:
            o = wardrobe.find_outfit(outfit)
            if not o:
                return {"error": tr("outfit '{0}' not found", outfit)}
            body["outfit_id"] = o["id"]
        ids = []
        for text in pieces or []:
            p = wardrobe.find_piece(str(text))
            if not p:
                return {"error": tr("item '{0}' not found", text)}
            ids.append(p["id"])
        if ids:
            body["piece_ids"] = ids
        w = wardrobe.mark_worn(body)
        signals.changed()
        return {"saved": True, "date": w["date"], "label": w["label"], "goal": wardrobe.goal_progress()}

    def _washed(pieces: list | None = None, all: bool = False) -> dict:
        ids = [p["id"] for p in wardrobe.to_wash()] if all else []
        for text in pieces or []:
            p = wardrobe.find_piece(str(text))
            if not p:
                return {"error": tr("item '{0}' not found", text)}
            ids.append(p["id"])
        if not ids:
            return {"saved": False, "to_wash": [domain.called(p) for p in wardrobe.to_wash()],
                    "tell": "Nothing was marked: ask which items, or there is nothing to wash."}
        done = wardrobe.washed(ids)["ids"]
        signals.changed()
        return {"saved": True, "clean_again": [domain.called(wardrobe.get("piece", i)) for i in done]}

    def _stats() -> dict:
        s = wardrobe.stats()
        return {"totals": s["totals"], "by_category": s["by_category"][:10], "by_color": s["by_color"][:8],
                "by_season": s["by_season"], "forgotten": [domain.called(f) for f in s["forgotten"][:15]], "gaps": s["gaps"],
                "usage": {k: s["usage"][k] for k in ("has_marks", "most_worn", "never_marked", "cost_per_wear")}}

    def _summary() -> dict:
        out = wardrobe.summary()
        return {**out, "display": summary_display(out)}

    def _packing(place: str = "", date_from: str = "", date_to: str = "", occasion: str = "", temp_c: float | None = None,
                 rain: bool | None = None) -> dict:
        c = wardrobe.packing(place=place, date_from=date_from, date_to=date_to, occasion=occasion, temp_c=temp_c, rain=rain)
        out = {"saved": True, "id": c["id"], "name": c["name"], "days": c["days"], "pieces": [domain.called(p) for p in c["pieces"]],
               "outfit_per_day": c["plan"], "weather": (c.get("trip") or {}).get("weather")}
        if len(c["plan"]) < min(7, c["days"]):     # said, not guessed: the model filled the missing days by itself
            out["note"] = f"The wardrobe gives outfits for {len(c['plan'])} days only: say it, do not invent the others."
        return out

    def _delete(piece: str = "", outfit: str = "", confirmed: bool = False) -> dict:
        """Without *confirmed* it asks the user through Hermes (button), the button does the delete. In the chat Oracle
        asks on its own card and sets *confirmed* after the yes."""
        target = wardrobe.find_piece(piece) if piece else wardrobe.find_outfit(outfit) if outfit else None
        if not target:
            return {"error": tr("give the item or the outfit to delete")}
        kind = "pieces" if piece else "outfits"
        if confirmed:
            (wardrobe.delete_piece if piece else wardrobe.delete_outfit)(target["id"], hard=True)
            signals.changed()
            return {"deleted": True, "name": target["name"]}
        label = tr("the item") if piece else tr("the outfit")
        try:
            _notify(f"wardrobe.delete.{target['id']}", tr("Wardrobe"), tr("🗑 Delete {0} «{1}»?", label, target['name']),
                    [{"id": "delete", "label": tr("Delete"), "text": "🗑 Delete", "style": "danger", "service": "wardrobe",
                      "method": "DELETE", "path": f"{API}/{kind}/{target['id']}?hard=true", "body": {}, "resolves": True},
                     {"id": "archive", "label": tr("f::Archive"), "text": tr("📦 Archive only"), "service": "wardrobe",
                      "method": "DELETE", "path": f"{API}/{kind}/{target['id']}", "body": {}, "resolves": True},
                     {"id": "keep", "label": tr("alt::Keep"), "text": tr("alt::Keep"), "service": "wardrobe", "method": "POST",
                      "path": f"{API}/reminder/skip", "body": {"message": tr("Kept")}, "resolves": True}], replaces=False)
        except Exception as exc:
            return {"error": tr("I can't ask for confirmation now ({0}); use the Wardrobe page", exc)}
        return {"asked": True, "message": tr("I asked for confirmation to delete {0} «{1}»", label, target['name'])}

    S = {"type": "string"}
    I = {"type": "integer"}
    N = {"type": "number"}
    B = {"type": "boolean"}
    L = {"type": "array", "items": {"type": "string"}}
    G = "wardrobe"
    _tools = [
        MCPTool(name="wardrobe_summary", description=("Wardrobe at a glance: how many garments/outfits, style, in the laundry, forgotten, last outfit "
                                                      "worn, goal. Use it first for questions about the wardrobe or clothes."), parameters={"type": "object", "properties": {}}, handler=_t(_summary),
                title="Wardrobe summary", clients=["telegram", "ui"], telegram_group="wardrobe",
                telegram={"section": "Items", "summary": True}),
        MCPTool(name="wardrobe_search", description=("Search the garments, shoes and accessories the user owns (free text: name, color, material, "
                                                     "brand; filters kind garment|shoes|accessory, season spring|summer|autumn|winter, status "
                                                     "active|laundry|to_wash (worn to its limit)|lent|to_repair|to_donate|wishlist, not_worn_days)."),
                parameters={"type": "object", "properties": {"query": S, "kind": S, "category": S, "season": S, "status": S,
                                                             "color": S, "not_worn_days": I, "limit": I}},
                handler=_t(_search), title="Search the wardrobe", clients=["telegram", "ui"], telegram_group="wardrobe",
                telegram={"section": "Items", "primary": 3, "label": "Search"}),
        MCPTool(name="wardrobe_piece", description=("Detail of a garment (by name or id): size, materials, purchase, outfits it is in, how many "
                                                    "times marked worn."), parameters={"type": "object", "properties": {"piece": S},
                                                                                "required": ["piece"]},
                handler=_t(_piece), title="Item detail", clients=["ui"], telegram_visible=False, telegram_group="wardrobe",
                telegram={"section": "Items"}),
        MCPTool(name="wardrobe_add", description=("Add a garment the user says they have/bought. category: key or name (shirt, jeans, sneakers, "
                                                  "jacket, watch…). colors: names (navy blue, white). warmth/formality 1-5 if known. link: the page "
                                                  "of a shop (any shop): alone it is enough, name, brand, materials and picture come from there; price "
                                                  "= only what the user says they paid."),
                parameters={"type": "object", "properties": {"name": S, "category": S, "colors": L, "brand": S, "size": S,
                                                             "seasons": L, "styles": L, "materials": L, "price": N,
                                                             "purchase_date": S, "store_name": S, "notes": S, "status": S,
                                                             "warmth": I, "formality": I, "link": S}},
                handler=_t(_add), title="Add item", method="POST", clients=["telegram", "ui"], telegram_group="wardrobe",
                telegram={"section": "Items", "primary": 4}),
        MCPTool(name="wardrobe_update", description=("Edit a garment: status (laundry = in the laundry, active = back in the wardrobe, lent, "
                                                     "to_repair, to_donate, donated, returned = sent back to the shop), favorite, location or other "
                                                     "fields in changes (size, brand, materials [{name, percent}], measures [{name, cm}], replaces = id of "
                                                     "the item it takes the place of, purchase {price, date, store, link}…)."),
                parameters={"type": "object", "properties": {"piece": S, "status": S, "favorite": B, "location": S,
                                                             "changes": {"type": "object"}}, "required": ["piece"]},
                handler=_t(_edit), title="Edit item", method="PATCH", clients=["ui"], telegram_visible=False,
                telegram_group="wardrobe",
                telegram={"section": "Items"}),
        MCPTool(name="wardrobe_outfits", description=("The user's saved outfits. piece = start from an item (name or id): every outfit that uses it. Other "
                                                       "filters: text, season, occasion, favourites. An occasion is a hint: if few match, say the others too."),
                parameters={"type": "object", "properties": {"query": S, "piece": S, "season": S, "occasion": S, "favorite": B,
                                                             "limit": I}},
                handler=_t(_outfits), title="Outfit", clients=["telegram", "ui"], telegram_group="wardrobe",
                telegram={"section": "Outfit", "primary": 5}),
        MCPTool(name="wardrobe_create_outfit", description=("Save an outfit from garments (names or ids). Use it when the user asks to save a combination or "
                                                            "approves a suggested one."),
                parameters={"type": "object", "properties": {"name": S, "pieces": L, "occasions": L, "styles": L,
                                                             "favorite": B}, "required": ["pieces"]},
                handler=_t(_create_outfit), title="Create outfit", method="POST", clients=["ui"], telegram_visible=False,
                telegram_group="wardrobe",
                telegram={"section": "Outfit"}),
        MCPTool(name="wardrobe_suggest", description=("«What do I wear»: outfits from the available garments (not in the laundry, right season and temperature, not worn recently) with the reasons. occasion: work, office, evening, date, travel, home, sport, ceremony, weekend, party. temp_c/rain: leave them empty to use the day's forecast (place = place, empty = home); set them only if the user says them. Add your own taste and explanation."),
                parameters={"type": "object", "properties": {"occasion": S, "temp_c": N, "rain": B, "date": S,
                                                             "styles": L, "count": I, "place": S}},
                handler=_t(_suggest), title="What should I wear", method="POST", clients=["telegram", "ui"], telegram_group="wardrobe",
                telegram={"section": "Outfit", "primary": 1}),
        MCPTool(name="wardrobe_log_worn", description=("Mark what the user wore (outfit by name, or garments), default today. Optional: the user does "
                                                       "it only when they want."),
                parameters={"type": "object", "properties": {"outfit": S, "pieces": L, "date": S, "note": S}},
                handler=_t(_worn), title="Worn", method="POST", clients=["telegram", "ui"], telegram_group="wardrobe",
                telegram={"section": "Outfit", "primary": 2}),
        MCPTool(name="wardrobe_washed", description=("The user washed some garments, or took them out of the laundry: they are clean again. pieces = names; "
                                                     "all = everything that was to wash or in the laundry."),
                parameters={"type": "object", "properties": {"pieces": L, "all": B}},
                handler=_t(_washed), title="Washed", method="POST", clients=["telegram", "ui"], telegram_group="wardrobe",
                telegram={"section": "Items"}),
        MCPTool(name="wardrobe_stats", description=("Statistics: composition by category/color/season, value, forgotten garments, gaps; use (most "
                                                    "worn, cost per wear) only as an indication."),
                parameters={"type": "object", "properties": {}}, handler=_t(_stats), title="Wardrobe statistics",
                clients=["telegram", "ui"], telegram_group="wardrobe",
                telegram={"section": "Statistics", "label": "Statistics"}),
        MCPTool(name="wardrobe_packing", description=("Prepare a packing list for a trip (dates YYYY-MM-DD, place, occasion): one outfit a day from "
                                                      "the available garments. temp_c/rain empty = the place's forecast for those days (within 16 "
                                                      "days)."),
                parameters={"type": "object", "properties": {"place": S, "date_from": S, "date_to": S, "occasion": S,
                                                             "temp_c": N, "rain": B}, "required": ["date_from"]},
                handler=_t(_packing), title="Suitcase", method="POST", read_only=True, clients=["ui"], telegram_visible=False,
                telegram_group="wardrobe",
                telegram={"section": "Travel"}),
        MCPTool(name="wardrobe_delete", description=("Delete a garment or an outfit (by name or id). To put a garment away without losing it: wardrobe_update, "
                                                     "status archived."),
                parameters={"type": "object", "properties": {"piece": S, "outfit": S, "confirmed": B}},
                handler=_t(_delete), title="Delete item or outfit", method="POST", clients=["ui"], telegram_visible=False,
                telegram_group="wardrobe",
                telegram={"section": "Items"}),
    ]

    def _coerced(t: MCPTool):
        """REST callers (Telegram, gateway) send strings: coerce by the tool's schema before the handler."""
        props = (t.parameters or {}).get("properties") or {}
        inner = t.handler

        def run(**kw):
            for k, v in list(kw.items()):
                typ = (props.get(k) or {}).get("type")
                if not isinstance(v, str):
                    continue
                if typ == "integer" and v.strip().lstrip("-").isdigit():
                    kw[k] = int(v)
                elif typ == "number":
                    try:
                        kw[k] = float(v.replace(",", "."))
                    except ValueError:
                        kw.pop(k)
                elif typ == "boolean":
                    kw[k] = is_yes(v)
                elif typ == "array":
                    kw[k] = [x.strip() for x in v.split(",") if x.strip()]
            return inner(**{k: v for k, v in kw.items() if k in props})
        return run

    for _tool in _tools:
        _tool.path = f"{API}/tools/{_tool.name.removeprefix('wardrobe_')}"
        _tool.method = "POST" if _tool.method != "GET" else "GET"
        _tool.handler = _coerced(_tool)
    app.include_router(create_mcp_router(_tools, service_name="wardrobe"))
except ModuleNotFoundError:
    logger.info("event=mcp_router_skipped service=wardrobe reason=hestia_common_not_available")

app.include_router(create_log_control_router("hestia_wardrobe"))
try:
    mount_missing_rest_routes(app, _tools, service_name="wardrobe")
except NameError:
    pass


# ── Hub registration ─────────────────────────────────────────────────────────
# LLM use cases: the chain (it must see images) is chosen in the page Models.
LLM_USECASES = [llm_usecase("wardrobe.photo", "Wardrobe · item photos", chain="vision",
                            help="Describes the photo of a new item (name, category, colours, style)."),
               llm_usecase("wardrobe.link", "Wardrobe · items from a shop link",
                            help="Understands the shop page of an item (name, category, colours, style).")]


def _registration() -> dict:
    caps = {"when_to_use": "clothes, wardrobe, outfits, what to wear", "manual": "Wardrobe items with photos, outfits, suggestions based on weather and plans.",
            "mcp_endpoint": f"{SERVICE_BASE_URL.rstrip('/')}/mcp", "module_tool_domains": ["wardrobe"],
            "context_endpoint": "/api/module/context", "attachment_handlers": ATTACHMENT_HANDLERS, **recap.capabilities(), **day_capabilities(), **llm_capabilities(LLM_USECASES)}
    try:
        caps.update(ui.capabilities(SERVICE_BASE_URL))
        caps.update(transfer.capabilities())
    except Exception as exc:
        logger.warning("[🔄] event=wardrobe_ui_manifest_failed error=%s fallback=no_ui", exc)
    return {"name": SERVICE_NAME, "base_url": SERVICE_BASE_URL, "health_endpoint": "/health",
            "service_type": SERVICE_TYPE, "service_version": SERVICE_VERSION, "tags": SERVICE_TAGS,
            "topology_tags": SERVICE_TOPOLOGY_TAGS, "capabilities": caps}


def _register() -> None:
    resp = requests.post(f"{HUB_API_URL}/registry/register", json=_registration(), timeout=4)
    if resp.status_code >= 400:
        logger.warning("event=hub_registration_non_success status=%s body=%s", resp.status_code, resp.text[:200])
    else:
        logger.info("event=registered_on_hub hub=%s base_url=%s", HUB_API_URL, SERVICE_BASE_URL)


def _warm_up() -> None:
    """Load the mirror and seed the vocabularies in the background (never block startup on Archive)."""
    import time
    for attempt in range(1, 1000):
        try:
            if store.refresh(force=True):
                wardrobe.ensure_vocabularies()
                signals.changed()
                return
        except Exception as exc:
            logger.warning("[🔄] event=wardrobe_warmup_failed attempt=%d error=%s", attempt, exc)
        time.sleep(min(60, 5 * attempt))


@app.on_event("startup")
def startup():
    try:
        _register()
    except Exception as exc:
        logger.warning("[🔄] event=hub_registration_failed_non_fatal error=%s", exc)
    from hestia_common.startup_utils import start_hub_keepalive
    start_hub_keepalive(_register, logger=logger, name="wardrobe-hub-keepalive")
    settings.start()
    agenda.register_async(_agenda_rules)
    threading.Thread(target=_warm_up, daemon=True, name="wardrobe-warmup").start()
