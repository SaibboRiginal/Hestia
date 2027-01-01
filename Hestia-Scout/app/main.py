import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from typing import Any
from uuid import uuid4
import requests

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from tools.geocoding import GeocodingService
from tools.retrieval import ScoutRetrievalService
from tools.schemas import ModuleToolQueryRequest, RealEstateSearchRequest
from worker.extractor import GONE_HTTP, page_to_read, site_refuses
from worker.runner import ScoutWorker
from core import scout_settings
from core.atlas_client import FetchResult
from domain.listing_key import listing_key
from domain.listing_url import is_listing, normalize_listing_url
from core.scout_settings import settings as scout_central_settings
from hestia_common import failures, input_errors
from hestia_common.errors import why
from hestia_common.long_job import LongJob
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

try:
    from hestia_common.logging_utils import create_log_control_router, setup_service_logging
    from hestia_common.startup_utils import (
        hub_health_url,
        wait_for_http_ready,
        wait_for_hub_services,
    )
    from hestia_common.agenda_client import AgendaClient, job_rule, notice_rule, tells
    from hestia_common.mail_client import MailClient, mail_rule
    from hestia_common.oracle_usecases import capabilities as llm_capabilities, usecase as llm_usecase
    from hestia_common import recap
    from hestia_common.day_steps import capabilities as day_capabilities, day_router
except ModuleNotFoundError:
    _workspace_root = Path(__file__).resolve().parents[2]
    _shared_pkg = _workspace_root / "Hestia-Shared"
    if str(_shared_pkg) not in sys.path:
        sys.path.insert(0, str(_shared_pkg))
    from hestia_common.logging_utils import create_log_control_router, setup_service_logging
    from hestia_common.startup_utils import (
        hub_health_url,
        wait_for_http_ready,
        wait_for_hub_services,
    )
    from hestia_common.agenda_client import AgendaClient, job_rule, notice_rule, tells
    from hestia_common.mail_client import MailClient, mail_rule
    from hestia_common.oracle_usecases import capabilities as llm_capabilities, usecase as llm_usecase
    from hestia_common import recap
    from hestia_common.day_steps import capabilities as day_capabilities, day_router

logger, log_buffer = setup_service_logging("hestia_scout")

# What Scout asks Oracle for (the chain is chosen by the owner in the page Models).
LLM_USECASES = [llm_usecase("scout.listings", "House hunting · reading listings", chain="fast",
                            help="Reads the data of the listings from the emails of the portals."),
                llm_usecase("scout.listing_text", "House hunting · facts in the text", chain="fast",
                            help="Finds in the text of a listing what its data do not say, with the words it comes from."),
                llm_usecase("scout.opinion", "House hunting · opinion on a house", chain="strong",
                            help="Says the reasons for and against a house, from its facts, when you open it.")]

TARGET_DOMAIN = "real_estate"




class ModuleMaintenanceRequest(BaseModel):
    source: str = "oracle"
    task_id: str | None = None
    issue: str | None = None
    requested_action: str | None = "reconcile_entities"
    environment: str = "dev"
    dry_run: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class ModuleMaintenanceResponse(BaseModel):
    status: str
    service: str
    dry_run: bool
    task_id: str
    executed_at: datetime
    retriable: bool
    summary: str
    mutation_count: int
    details: dict[str, Any]


api_app = FastAPI(title="Hestia Scout Tools", version="2.0.0")
input_errors.accept(api_app)   # a wrong date or number from the caller = 422, never a crash
from hestia_common.web_origin import accept_home_pages  # noqa: E402 - after the path of the shared package
accept_home_pages(api_app)

# ── MCP endpoint ──────────────────────────────────────────────────────────
try:
    from hestia_common.mcp_helpers import MCPTool, create_mcp_router
    _HAS_MCP = True
except ModuleNotFoundError:
    _HAS_MCP = False


def _build_retrieval_service() -> ScoutRetrievalService:
    archive_api_url = os.getenv(
        "ARCHIVE_API_URL", "http://hestia_archive:19002/api/archive")
    hub_api_url = os.getenv("HUB_API_URL", "http://hestia_hub:19001/api")
    geocoder = GeocodingService(user_agent="hestia-scout-tools/1.0")
    return ScoutRetrievalService(
        archive_api_url=archive_api_url,
        target_domain=TARGET_DOMAIN,
        geocoder=geocoder,
        hub_api_url=hub_api_url,
    )


retrieval_service = _build_retrieval_service()
worker = ScoutWorker(target_domain=TARGET_DOMAIN)


# ── Email by PUSH (SPEC docs/work/2026-10-19-email-push-expenses) ─────────────
# Scout no longer polls: it subscribes to Iris with its mail rules (scout.mail.*). Iris stores each matching
# mail in Archive (domain real_estate) and calls POST /api/scout/mail; the cycle processes the pending records.
# The old agenda job "scout.email_cycle" is retired on existing installs.
MAIL_KEY = "listings"
RETIRED_AGENDA_JOBS = ["scout.email_cycle"]
mail = MailClient("scout")
worker.mail_read = mail.read
agenda = AgendaClient("scout")

_cycle_lock = threading.Lock()
_again = threading.Event()          # someone asked for a cycle (also while one was running)
job = LongJob(next_at=lambda: _retry.get("at"))       # what the check does now, for the page (<hxk-job>)
worker.job = job
_cycle_state: dict[str, Any] = {"running": False, "last_started": None, "last_finished": None,
                                "last_trigger": None, "last_error": None, "last_ts": 0.0}


def _mail_rules() -> list[dict]:
    senders, queries = scout_settings.mail_rule_parts()
    return [mail_rule(MAIL_KEY, "Real estate listings", path="/api/scout/mail", domain=TARGET_DOMAIN,
                      senders=senders, queries=queries,
                      description="Emails from property portals: Scout extracts and updates the houses.",
                      group="Houses", icon="home", color="blue", done="put among the houses", page="scout:houses", html=True)]


def _on_settings_change(changed: dict) -> None:
    """New senders / searches → the subscription in Iris follows at once."""
    if changed.keys() & {scout_settings.MAIL_SENDERS, scout_settings.MAIL_FILTER_QUERIES}:
        logger.info("event=scout_mail_rules_changed keys=%s", ",".join(sorted(changed)))
        mail.refresh()
    if changed.keys() & set(scout_settings.WISH_KEYS.values()) and not scout_central_settings.first_load:
        alert.follow(ui_store.archive, TARGET_DOMAIN, scout_settings.wish())


scout_central_settings.on_change(_on_settings_change)


def run_cycle_guarded(trigger: str) -> dict:
    """One cycle at a time. A call while one runs is remembered and the cycle runs once more at the end: it had
    already read the list of waiting emails, so one that arrived meanwhile stayed unread until the next alert."""
    _again.set()
    if not _cycle_lock.acquire(blocking=False):
        return {"status": "busy", "started_at": _cycle_state["last_started"]}
    try:
        result: dict = {}
        while _again.is_set():
            _again.clear()
            result = _run_one_cycle(trigger)
    finally:
        _cycle_lock.release()
    if _again.is_set():                 # rang between the last check and the release of the lock
        return run_cycle_guarded(trigger)
    return result


def _run_one_cycle(trigger: str) -> dict:
    try:
        _cycle_state.update(running=True, last_trigger=trigger, last_error=None,
                            last_started=datetime.now(timezone.utc).isoformat(), last_ts=time.time())
        worker.reopen_old_mails()
        with job.run():
            before = worker.new_houses
            job.step(tr("I look for new emails"))
            waiting = worker.run_cycle() or 0
            found = worker.new_houses - before
            told = tr("1 new house.") if found == 1 else tr("{0} new houses.", found) if found else tr("No new house.")
            if waiting:
                told += " " + (tr("1 email is still to be read: no model could read it now.") if waiting == 1
                               else tr("{0} emails are still to be read: no model could read them now.", waiting))
            _plan_retry(waiting)
            job.result(told)
        return {"status": "ok", "trigger": trigger, "waiting": waiting}
    except Exception as error:
        _cycle_state["last_error"] = why(error)[:300]
        logger.error("[🔄] event=scout_cycle_failed trigger=%s error=%s", trigger, error)
        _plan_retry(max(1, _retry.get("waiting", 0)))          # the emails are still there: another try is planned
        return {"status": "error", "trigger": trigger, "error": why(error)[:300]}
    finally:
        _cycle_state.update(running=False, last_finished=datetime.now(timezone.utc).isoformat())


RETRY_KEY = "scout.retry_waiting"
_retry: dict[str, Any] = {"attempt": 0, "at": None}


def _plan_retry(waiting: int) -> None:
    """Emails the model did not answer for stay unread in Archive: a one-off agenda task reads them again
    (first after ``scout.retry.first`` minutes, then doubling up to ``scout.retry.max``), so they are not left
    until the next listing email arrives. Nothing waiting any more → the planned try is closed."""
    _retry["waiting"] = max(0, waiting)
    if waiting <= 0:
        _retry["at"] = None
        if _retry["attempt"]:
            _retry["attempt"] = 0
            agenda.done(RETRY_KEY)
        return
    _retry["attempt"] += 1
    first = scout_settings.get_int(scout_settings.RETRY_FIRST, 5)
    cap = max(first, scout_settings.get_int(scout_settings.RETRY_MAX, 5))
    minutes = min(cap, first * 2 ** min(_retry["attempt"] - 1, 10))
    at = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    _retry["at"] = at.isoformat()
    agenda.plan(RETRY_KEY, tr("Read the listing emails again ({0} waiting)", waiting), at,
                action={"service": "scout", "method": "POST", "path": "/api/scout/cycle",
                        "body": {"trigger": "retry"}, "timeout_seconds": 30},
                description="Emails the model could not read yet: Scout reads them again.",
                params={"waiting": waiting, "attempt": _retry["attempt"]})
    logger.info("[🔄] event=scout_retry_planned waiting=%d attempt=%d minutes=%d", waiting, _retry["attempt"], minutes)


class CycleRequest(BaseModel):
    trigger: str = "api"
    wait: bool = False


@api_app.post("/api/scout/cycle")
def scout_cycle(req: CycleRequest | None = None):
    """Run the email→listing cycle. Default async (the agenda/Hub call returns at once)."""
    req = req or CycleRequest()
    if req.wait:
        return run_cycle_guarded(req.trigger)
    if _cycle_state["running"]:
        _again.set()
        return {"status": "busy", "started_at": _cycle_state["last_started"]}
    threading.Thread(target=run_cycle_guarded, args=(req.trigger,), daemon=True,
                     name="scout-cycle").start()
    return {"status": "started", "trigger": req.trigger}


@api_app.get("/api/scout/cycle")
def scout_cycle_status():
    return {"status": "ok", "mail": "push", "subscription": f"scout:{MAIL_KEY}",
            **{k: v for k, v in _cycle_state.items() if k != "last_ts"}, **job.view()}


class MailDelivery(BaseModel):
    owner: str = "scout"
    key: str = MAIL_KEY
    domain: str = TARGET_DOMAIN
    count: int = 0
    reference_ids: list[str] = Field(default_factory=list)
    source: str = "watch"


@api_app.post("/api/scout/mail")
def scout_mail(req: MailDelivery | None = None):
    """Iris rang: new listing mails are waiting in Archive → run the cycle on them (async)."""
    req = req or MailDelivery()
    logger.info("event=scout_mail_delivered count=%d source=%s", req.count, req.source)
    return scout_cycle(CycleRequest(trigger=f"mail:{req.source}"))


def _atlas_answers() -> bool:
    try:
        answer = requests.post(f"{os.getenv('HUB_API_URL', 'http://hestia_hub:19001/api').rstrip('/')}/route/atlas/health", timeout=8,
                               json={"method": "GET", "headers": {}, "query": {}, "body": None, "timeout_seconds": 6}).json()
        return int(answer.get("status_code") or 500) < 400
    except (requests.RequestException, ValueError, AttributeError):
        return False                    # normal: the computer with Atlas is off


@api_app.post("/api/scout/unread-pages")
def scout_unread_pages():
    """Agenda, every half hour: listings whose page nobody could open are read as soon as Atlas answers again (it runs on
    a computer that is not always on)."""
    if not scout_settings.settings.get(scout_settings.ENRICHMENT_ENABLED):
        return {"status": "off", "waiting": 0}
    waiting = sum(page_to_read(p) and not site_refuses(p.get("url")) for p in (r.get("payload") or {} for r in ui_store.records()))
    if not waiting:
        return {"status": "nothing", "waiting": 0}
    if not _atlas_answers():
        return {"status": "atlas_away", "waiting": waiting}
    logger.info("event=scout_unread_pages waiting=%d", waiting)
    return {**scout_cycle(CycleRequest(trigger="unread_pages")), "waiting": waiting}


class OpenedPage(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    html: str = Field("", max_length=8_000_000)
    status: int = 200                 # what the site answered: 404 and 410 = the listing is gone


@api_app.post("/api/scout/opened-page")
def scout_opened_page(req: OpenedPage):
    """A listing the owner opened in their own browser, handed over by Atlas: read as it is, nothing is opened."""
    url = normalize_listing_url(req.url)
    if not is_listing(req.url):
        raise HTTPException(status_code=422, detail="not a listing of a known site")
    if req.status in GONE_HTTP:
        try:
            done = worker.gone_opened(url)
        except Exception as exc:  # noqa: BLE001: Archive down; it is asked again the next time they open it
            logger.warning("[🔄] event=scout_gone_opened_failed url=%s error=%s", url, why(exc)[:200])
            raise HTTPException(status_code=503, detail=tr("archive not reachable")) from exc
        ui_store.records(fresh=True)
        return {"status": "left_out", "why": "gone", "message": tr("This listing is gone: I deleted the house") if done == "deleted"
                else tr("This listing is gone: I hid the house, you find it among the hidden ones") if done == "hidden"
                else tr("This listing is gone: I keep the house because you like it, or you have a visit or a note") if done == "kept" else tr("This listing is gone")}
    if len(req.html) < 100:
        raise HTTPException(status_code=422, detail="no page")
    page = FetchResult(html=req.html, url=url, final_url=url, fetch_method="opened_by_owner", content_length=len(req.html))
    try:
        why_not = worker.left_out(url, page)
    except Exception as exc:  # noqa: BLE001: Archive down; the page is read the next time they open it
        logger.warning("[🔄] event=scout_opened_page_failed url=%s error=%s", url, why(exc)[:200])
        raise HTTPException(status_code=503, detail=tr("archive not reachable")) from exc
    if why_not:
        logger.info("event=scout_opened_page_left_out url=%s why=%s", url, why_not)
        return {"status": "left_out", "why": why_not, "message": tr("Left out: it is a home to rent, I follow the ones for sale")
                if why_not == "rental" else tr("Left out: I found no house on this page")}

    def _read():
        try:
            worker.read_opened(url, page)
            ui_store.records(fresh=True)
        except Exception as exc:  # noqa: BLE001: Archive down; the page is read the next time they open it
            logger.warning("[🔄] event=scout_opened_page_failed url=%s error=%s", url, why(exc)[:200])
    threading.Thread(target=_read, daemon=True, name="scout-opened-page").start()
    return {"status": "started", "house": listing_key(url)}


def check_now(days: int = 1) -> dict:
    """«Check now»: ask Iris to pass again the listing mails of the last days, then run the cycle."""
    def _run():
        with job.run():
            job.step(tr("I ask for the emails of the property sites"))
            asked = mail.backfill(MAIL_KEY, days)       # delivered mails ring /api/scout/mail
            run_cycle_guarded("user")           # pending records even when nothing new arrived
            if asked.get("status") == "error":
                job.fail(str(asked.get("error") or failures.say("off")))
    threading.Thread(target=_run, daemon=True, name="scout-check-now").start()
    return {"status": "started", "trigger": "user"}


@api_app.get("/health")
def health():
    return {"status": "ok", "service": "hestia_scout_tools"}


@api_app.get("/api/logs")
def get_logs(limit: int = 200, level: str | None = None, contains: str | None = None):
    rows = log_buffer.query(limit=limit, level=level, contains=contains)
    return {
        "service": "hestia_scout",
        "count": len(rows),
        "logs": rows,
    }

api_app.include_router(create_log_control_router("hestia_scout"))
api_app.include_router(scout_central_settings.router())  # Themis: /api/settings/effective|reload

# ── WebUI plugin (client plugins SPEC §5): /api/ui/* data + manifest + bundle files ──
from core import alert
from core.archive_client import ArchiveClient, ArchiveDown
from domain import opinion as opinions
from domain.opinion import TOPIC
from domain.wish import money as wish_money
from core import places_client
from ui_api import ListingStore, build_router as build_ui_router, day_steps, detail_view, note_fields, owner_note, pin_error, plugin as ui_plugin, recap_facts, set_visit

@api_app.exception_handler(ArchiveDown)
def _archive_down(_request, _error):
    return failures.answer(_error, archive=True, status=502)


ui_store = ListingStore(ArchiveClient(api_url="", hub_api_url=os.getenv("HUB_API_URL", "http://hestia_hub:19001/api")),
                        TARGET_DOMAIN)
api_app.include_router(ui_plugin.router())
api_app.include_router(build_ui_router(
    ui_store, run_cycle=check_now, cycle_status=scout_cycle_status, agenda=agenda))
api_app.include_router(recap.recap_router(
    "scout", lambda day, nxt: recap.piece("scout", tr("Houses"), icon="home", emoji="🏠", order=20,
                                         **recap_facts(ui_store.views(), day))))
api_app.include_router(day_router("scout", lambda day: day_steps(ui_store.views(), day, datetime.now().date())))

# ── export / import (hestia_common.transfer): the listings with the user's own marks ─────────────────────
from hestia_common.transfer import Section, Transfer
from ui_api import to_view as _listing_view


class ListingsSection(Section):
    """Archive entities of Scout's domain. Import upserts (Archive merges the payload); Replace never
    deletes: listings come back from the mail cycle anyway."""

    def __init__(self, store: ListingStore):
        super().__init__("listings", "Listings", icon="home", deletes=False)
        self.store = store

    def records(self, *, deleted: bool = False) -> list[dict]:
        return [{"key": str(r.get("entity_id")), "status": r.get("status") or "active",
                 "payload": r.get("payload") or {}, "updated_at": r.get("updated_at")}
                for r in self.store.records(fresh=True) if r.get("entity_id")]

    def title(self, rec: dict) -> str:
        return _listing_view({"entity_id": rec["key"], "payload": rec.get("payload") or {}})["title"]

    def subtitle(self, rec: dict) -> str:
        v = _listing_view({"entity_id": rec["key"], "payload": rec.get("payload") or {}})
        return " · ".join(str(x) for x in (v.get("city"), v.get("price") and wish_money(v["price"])) if x)

    def same(self, a: dict, b: dict) -> bool:
        return a.get("payload") == b.get("payload") and a.get("status") == b.get("status")

    def write(self, records: list[dict], deletes: list[dict], *, mode: str) -> None:
        for r in records:
            if not self.store.archive.upsert_entity({"entity_id": r["key"], "domain": self.store.domain,
                                                     "status": r.get("status") or "active",
                                                     "payload": r.get("payload") or {}}):
                raise RuntimeError(failures.say("off", archive=True))
        self.store.records(fresh=True)


transfer = Transfer("scout", sections=[ListingsSection(ui_store)])
api_app.include_router(transfer.router())


@api_app.post("/api/scout/check")
def scout_check():
    """«Check email»: Iris backfill (last day) + cycle."""
    return check_now()

@api_app.get("/api/module-tools/domains")
def list_module_domains():
    return {"domains": [TARGET_DOMAIN]}


@api_app.post("/api/module-tools/query")
def module_query(req: ModuleToolQueryRequest):
    if req.domain != TARGET_DOMAIN:
        return {"items": []}

    specialized_request = retrieval_service.from_module_query(req)
    items = retrieval_service.search(specialized_request)
    return {"domain": req.domain, "items": [{k: v for k, v in i.items() if k not in ("id", "image")} for i in items]}


@api_app.get("/api/tools")
def list_tools():
    return {
        "tools": [
            {
                "name": "scout_search",
                "path": "/api/tools/real_estate/search",
                "description": "Domain retrieval using stored entity geo coordinates and preference constraints",
            }
        ]
    }


@api_app.post("/api/tools/real_estate/search")
def search_real_estate(req: RealEstateSearchRequest):
    found = retrieval_service.search_all(req)
    items, total = found[: req.limit], len(found)
    text = retrieval_service.search_formatted(req, items, total)
    return {"text": text, "domain": TARGET_DOMAIN, "count": len(items), "total": total,
            "display": retrieval_service.display_of(items, total)}


@api_app.post("/api/module/maintenance/reconcile", response_model=ModuleMaintenanceResponse)
def module_maintenance_reconcile(req: ModuleMaintenanceRequest):
    task_id = str(req.task_id or uuid4())
    if req.dry_run:
        return ModuleMaintenanceResponse(
            status="ok",
            service="scout",
            dry_run=True,
            task_id=task_id,
            executed_at=datetime.now(timezone.utc),
            retriable=True,
            summary="Scout maintenance dry-run accepted: no mutations executed.",
            mutation_count=0,
            details={
                "requested_action": req.requested_action,
                "note": "Set dry_run=false to execute reconciliation.",
            },
        )

    worker.reconcile_entities()
    return ModuleMaintenanceResponse(
        status="ok",
        service="scout",
        dry_run=False,
        task_id=task_id,
        executed_at=datetime.now(timezone.utc),
        retriable=True,
        summary="Scout maintenance reconcile completed.",
        mutation_count=0,
        details={
            "requested_action": req.requested_action,
            "note": "Reconciliation executed; check Scout logs for detailed mutation counts.",
        },
    )


@api_app.post("/api/maintenance/reconcile", response_model=ModuleMaintenanceResponse)
def maintenance_reconcile_alias(req: ModuleMaintenanceRequest):
    return module_maintenance_reconcile(req)


def _start_tools_api():
    # SCOUT_TOOLS_PORT: HTTP port for the tools API
    port = int(os.getenv("SCOUT_TOOLS_PORT", "19006"))

    def run_server():
        uvicorn.run(
            api_app,
            host="0.0.0.0",
            port=port,
            log_level=os.getenv("LOG_LEVEL", "INFO").lower(),
        )

    server_thread = threading.Thread(target=run_server, daemon=True)
    server_thread.start()
    logger.info(
        "event=scout_tools_api_online Scout tools API online at 0.0.0.0:%d", port)


# ── MCP Tools ──────────────────────────────────────────────────────────────
if _HAS_MCP:
    from tools.schemas import RealEstateSearchRequest

    def _mcp_scout_search(**arguments) -> dict:
        # Same body as POST /api/tools/real_estate/search (the filters used to be dropped on the way).
        return search_real_estate(RealEstateSearchRequest(**arguments))

    def _house_key(house: str) -> str:
        from domain.listing_key import listing_key
        from domain.listing_url import normalize_listing_url
        return listing_key(normalize_listing_url(house)) if "/" in house else house.strip()

    def _mcp_scout_house(house: str) -> dict:
        key = _house_key(house)
        record = ui_store.find(key)
        if not record:
            return {"status": "error", "message": tr("listing not found")}
        view = {**ui_store.view(key), **detail_view(record)}
        kept = (record.get("payload") or {}).get("opinion") or {}
        return {"status": "ok", "house": view["title"], "link": view["url"], "mark": view["flag"], "visit_at": view["visit_at"],
                "facts": opinions.facts(view, scout_settings.wish().as_dict(), None, scout_settings.tastes()),
                "what_you_think": {k: v for k, v in opinions.settled(kept, scout_settings.tastes()).items() if k in opinions.PARTS and v} if kept else {}}

    def _mcp_scout_mark(house: str, mark: str = "", visit_at: str = "", note: str | None = None) -> dict:
        key = _house_key(house)
        if not ui_store.find(key):
            return {"status": "error", "message": tr("listing not found")}
        if mark and mark not in ("favorite", "discarded", "none"):
            return {"status": "error", "message": "mark: favorite | discarded | none"}
        if not mark and not visit_at and note is None:
            return {"status": "error", "message": tr("nothing to change")}
        try:
            when = datetime.fromisoformat(visit_at.replace("Z", "+00:00")) if visit_at and visit_at != "none" else None
        except ValueError:
            return {"status": "error", "message": tr("I did not understand the day of the visit")}
        fields = {**({"user_flag": mark, "flagged_at": datetime.now(timezone.utc).isoformat()} if mark else {}), **(note_fields(note) if note is not None else {})}
        if fields:
            ui_store.patch(key, fields)
        if visit_at:
            set_visit(ui_store, agenda, key, when)
        view = ui_store.view(key)
        return {"status": "ok", "house": view["title"], "mark": view["flag"], "visit_at": view["visit_at"],
                **({"note": owner_note(ui_store.find(key).get("payload") or {})} if note is not None else {})}

    def _mcp_scout_pin_set(name: str, address: str = "", icon: str = "", new_name: str = "") -> dict:
        try:
            known = any(p["name"].casefold() == name.strip().casefold() for p in places_client.places())
            pin = places_client.set_pin(new_name or name, which=name if known else "", icon=icon, address=address, reason="asked in chat")
        except places_client.PinError as exc:
            return {"status": "error", "message": pin_error(exc)}
        return {"status": "ok", "pin": pin["name"], "icon": pin.get("icon") or "", "address": pin.get("address") or "", "new": not known}

    def _mcp_scout_pin_remove(name: str) -> dict:
        try:
            return {"status": "ok", "removed": places_client.remove_pin(name, reason="asked in chat")["name"]}
        except places_client.PinError as exc:
            return {"status": "error", "message": pin_error(exc), "pins": [p["name"] for p in places_client.places()]}

    def _mcp_scout_taste(about: str = "", side: str = "") -> dict:
        if side not in ("plus", "minus", "neutral", "forget", ""):
            return {"status": "error", "message": "side: plus | minus | neutral | forget"}
        if side and not about.strip():
            return {"status": "error", "message": tr("nothing to change")}
        if side and not scout_settings.set_taste(about[:TOPIC], "" if side == "forget" else side, "asked in chat"):
            return {"status": "error", "message": tr("I couldn't save it, try again")}
        return {"status": "ok", "tastes": scout_settings.tastes()}

    def _mcp_scout_reconcile(dry_run: bool = False) -> dict:
        if dry_run:
            return {"status": "dry_run", "message": "Dry run requested — no changes made."}
        worker.reconcile_entities()
        return {"status": "ok", "message": "Reconcile completed. Check logs for details."}

    def _mcp_scout_fetch() -> dict:
        """Trigger a full email fetch + parse + extract cycle on demand."""
        check_now()
        return {"status": "ok", "message": tr("Check started: the listing emails of the last day are gone through and read.")}

    def _mcp_scout_stats() -> dict:
        """Return real_estate domain summary: counts, statuses, date ranges."""
        # Every active listing (it used to count at most the 100 newest), without the discarded ones.
        views = [v for v in ui_store.views() if v["flag"] != "discarded"]
        # A sold favourite stays among the states but is not a house to look at: same number as the page.
        total = sum(1 for v in views if v["status"] != "sold")
        status_counts: dict[str, int] = {}
        for v in views:
            status_counts[v["status"]] = status_counts.get(v["status"], 0) + 1
        dates = sorted(str(v["created_at"]) for v in views if v.get("created_at"))
        oldest, newest = (dates[0], dates[-1]) if dates else (None, None)
        return {
            "domain": TARGET_DOMAIN,
            "total_entities": total,
            "by_status": status_counts,
            "oldest_created": str(oldest) if oldest else None,
            "newest_created": str(newest) if newest else None,
            "display": stats_display(total, status_counts, newest),
        }

    def stats_display(total: int, by_status: dict, newest) -> dict:
        from hestia_common.display import action, display, item
        from ui_api import STATUS_LABELS
        when = str(newest or "")[:10]
        return display(tr("Houses"), subtitle=tr("{0} listings", total), footer=tr("Latest arrived on {0}/{1}", when[8:10], when[5:7]) if when else "",
                       items=[item(tr(STATUS_LABELS.get(k, "To check")), [str(v)]) for k, v in sorted(by_status.items(),
                                                                                         key=lambda kv: -kv[1])],
                       actions=[action(tr("Search houses"), "scout_search", style="primary")])

    mcp_tools = [
        MCPTool(name="scout_search",
                description=("The houses found in the listings' emails. «The list of the houses», «all of them», «how many are "
                             "there» = call it with NO filter and give the whole list. City, price, surface, rooms and `must` "
                             "only when the LATEST message asks for them, never carried over from an earlier question. "
                             "`total` = how many match. It also says which ones are among their favourites and when they "
                             "go and see one."),
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Free words (e.g. terrace, garden)"},
                        "city": {"type": "string", "description": "City or area"},
                        "nearby": {"type": "boolean", "description": "Also the places around the city"},
                        "radius_km": {"type": "number", "description": "Distance for nearby (default 20)"},
                        "price_min": {"type": "number", "description": "Lowest price in euro"},
                        "price_max": {"type": "number", "description": "Highest price in euro"},
                        "rooms_min": {"type": "number", "description": "At least these rooms"},
                        "surface_min": {"type": "number", "description": "At least these m²"},
                        "must": {"type": "array", "items": {"type": "string", "enum": ["balcony", "lift", "parking", "upstairs"]},
                                 "description": "Only houses whose listing says they have these (upstairs = not on the ground floor)"},
                        "limit": {"type": "integer", "description": "Max results (default 50, the most it gives)"},
                    },
                }, handler=_mcp_scout_search,
                title="Search houses", method="POST", path="/api/tools/real_estate/search",
                clients=["*"], response_mode="oracle_natural", response_prompt="",
                telegram_visible=True, telegram_group="houses",
                telegram={"section": "Houses", "primary": 2}),
        MCPTool(name="scout_house",
                description="Everything known of ONE house: its facts, the text of the listing, what they said of it and what you "
                            "think of it. Call it before you talk about a house with them.",
                parameters={"type": "object", "properties": {"house": {"type": "string", "description": "Link of the listing"}}, "required": ["house"]},
                handler=_mcp_scout_house,
                title="Everything on a house", method="POST", read_only=True, path="/api/scout/house",
                clients=["*"], response_mode="oracle_natural",
                response_prompt="Say what matters of this house in a few lines: the main facts, what speaks for and against it.",
                telegram_visible=True, telegram_group="houses",
                telegram={"section": "Houses"}),
        MCPTool(name="scout_mark",
                description="Mark one house for the user: they like it, hide it (discarded), go and see it on a day (the visit "
                            "also goes in their calendar), or write down what they say of it. `house` = its link from scout_search. What the user looks "
                            "for (towns, price, rooms, features) are settings scout.wish.*, not this tool.",
                parameters={
                    "type": "object",
                    "properties": {
                        "house": {"type": "string", "description": "Link of the listing"},
                        "mark": {"type": "string", "enum": ["favorite", "discarded", "none"], "description": "What they think of it (none = take the mark away)"},
                        "visit_at": {"type": "string", "description": "Day and hour of the visit, ISO 8601; «none» removes the visit"},
                        "note": {"type": "string", "description": "What they think of this house, in their own words, tidy and short. It replaces the one of before: keep what still holds. Empty = take it away"},
                    },
                    "required": ["house"],
                }, handler=_mcp_scout_mark,
                title="Mark a house", method="POST", path="/api/scout/mark",
                clients=["*"], response_mode="oracle_natural", response_prompt="Confirm in one line what changed on the house.",
                telegram_visible=True, telegram_group="houses",
                telegram={"section": "Houses"}),
        MCPTool(name="scout_pin_set",
                description="Put a pin of the user on the map of the houses, or change it (their work, the gym, their parents). "
                            "An existing name = that pin changes. A new pin needs the address, with the town.",
                parameters={
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "Name of the pin"},
                        "address": {"type": "string", "description": "Street, number and town"},
                        "icon": {"type": "string", "description": "One emoji that fits the place"},
                        "new_name": {"type": "string", "description": "Only to rename it"},
                    },
                    "required": ["name"],
                }, handler=_mcp_scout_pin_set,
                title="Put a pin on the map", method="POST", path="/api/scout/pins",
                clients=["*"], response_mode="oracle_natural", response_prompt="Confirm the pin and its address in one line.",
                telegram_visible=True, telegram_group="houses",
                telegram={"section": "Houses"}),
        MCPTool(name="scout_pin_remove",
                description="Take a pin of the user off the map of the houses, by its name.",
                parameters={"type": "object", "properties": {"name": {"type": "string", "description": "Name of the pin"}}, "required": ["name"]},
                handler=_mcp_scout_pin_remove,
                title="Take a pin off the map", method="POST", path="/api/scout/pins/remove",
                clients=["*"], response_mode="oracle_natural", response_prompt="Confirm in one line which pin is gone.",
                telegram_visible=True, telegram_group="houses",
                telegram={"section": "Houses"}),
        MCPTool(name="scout_taste",
                description="What counts for the user in a house: a plus, a minus, or nothing (neutral). The opinion on every house "
                            "follows it. No side = only read what they said so far.",
                parameters={
                    "type": "object",
                    "properties": {
                        "about": {"type": "string", "description": "The topic, 1 to 3 words («afternoon sun»); one already there = its exact words"},
                        "side": {"type": "string", "enum": ["plus", "minus", "neutral", "forget"], "description": "forget = it is no longer a taste"},
                    },
                }, handler=_mcp_scout_taste,
                title="What you like in a house", method="POST", path="/api/scout/tastes",
                clients=["*"], response_mode="oracle_natural", response_prompt="Say in one line what now counts for them in a house.",
                telegram_visible=True, telegram_group="houses",
                telegram={"section": "Houses"}),
        MCPTool(name="scout_reconcile",
                description="Run Scout data reconciliation maintenance.",
                parameters={
                    "type": "object",
                    "properties": {
                        "dry_run": {"type": "boolean", "description": "Simulate without changes"},
                    },
                }, handler=_mcp_scout_reconcile,
                title="Reconcile houses", method="POST", path="/api/module/maintenance/reconcile",
                clients=["telegram", "ui"], response_mode="oracle_natural",
                response_prompt="Summarise the Scout reconciliation result: whether it was a dry run and what was checked.",
                telegram_visible=True, telegram_group="houses",
                telegram={"section": "Advanced"}),
        MCPTool(name="scout_fetch",
                description="Check listing emails NOW: Iris passes the last day's listing mails again and Scout "
                            "parses and extracts them (new mails normally arrive by themselves). "
                            "Use when the user wants to check for new house listings NOW.",
                parameters={"type": "object", "properties": {}, "required": []},
                handler=_mcp_scout_fetch,
                title="Check house emails", method="POST", read_only=True, path="/api/scout/check",
                clients=["telegram", "ui"], response_mode="oracle_natural",
                response_prompt="Confirm the fetch cycle started and that the logs show the result.",
                telegram_visible=True, telegram_group="houses",
                telegram={"section": "Houses", "primary": 3, "label": "Check emails"}),
        MCPTool(name="scout_stats",
                description="Return real_estate domain statistics: total entities, "
                            "breakdown by listing status (available/sold/etc), "
                            "and date range of when listings were added.",
                parameters={"type": "object", "properties": {}, "required": []},
                handler=_mcp_scout_stats,
                title="House statistics", method="GET", path="/api/scout/stats",
                clients=["telegram", "ui"], response_mode="oracle_natural",
                response_prompt="Show the real estate statistics readably.",
                telegram_visible=True, telegram_group="houses",
                telegram={"section": "Houses", "summary": True}),
    ]
    api_app.include_router(create_mcp_router(mcp_tools, service_name="scout"))
    # REST paths of MCP-only tools (scout_stats → GET /api/scout/stats); Hub/Telegram call by path.
    from hestia_common.mcp_helpers import mount_missing_rest_routes
    mount_missing_rest_routes(api_app, mcp_tools, service_name="scout")
    logger.info("event=mcp_router_mounted service=scout tools=%d", len(mcp_tools))


def _register_with_hub(port: int):
    hub_api_url = os.getenv(
        "HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
    service_base_url = os.getenv(
        "SCOUT_SERVICE_BASE_URL", f"http://hestia_scout:{port}")
    payload = {
        "name": "scout",
        "base_url": service_base_url,
        "health_endpoint": "/health",
        "service_type": "module",
        "service_version": os.getenv("SCOUT_SERVICE_VERSION", "1.0.0"),
        "tags": ["module", "real_estate"],
        "topology_tags": ["layer:domain", "domain:real_estate", "status:stable"],
        "capabilities": {
            "when_to_use": "house hunting: real estate listings, filters, favourites", "manual": "Search real estate listings with the user's filters, favourites, alerts on new listings.",
            "module_tool_domains": [TARGET_DOMAIN],
            "module_tool_endpoint": f"{service_base_url.rstrip('/')}/api/module-tools",
            "mcp_endpoint": f"{service_base_url.rstrip('/')}/mcp",
            **ui_plugin.capabilities(service_base_url),
            **llm_capabilities(LLM_USECASES),
            **recap.capabilities(),
            **day_capabilities(),
            **transfer.capabilities(),
        },
    }
    try:
        requests.post(f"{hub_api_url}/registry/register",
                      json=payload, timeout=4)
        logger.debug("event=registered_hub_hub_base_url Registered on Hub | hub=%s base_url=%s",
                     hub_api_url, service_base_url)
    except Exception as error:
        logger.warning(
            "event=hub_registration_failed_non_fatal Hub registration failed (non-fatal): %s", error)


if __name__ == "__main__":
    load_dotenv()
    tools_port = int(os.getenv("SCOUT_TOOLS_PORT", "19006"))
    hub_api_url = os.getenv(
        "HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
    startup_wait_timeout = float(
        os.getenv("STARTUP_WAIT_TIMEOUT_SECONDS", "0"))

    wait_for_http_ready(
        hub_health_url(hub_api_url),
        timeout_seconds=startup_wait_timeout,
        logger=logger,
        description="hub",
    )
    wait_for_hub_services(
        hub_api_url,
        ["archive", "hecate"],
        timeout_seconds=startup_wait_timeout,
        logger=logger,
    )

    _start_tools_api()
    scout_central_settings.start()
    _register_with_hub(tools_port)
    # Periodically re-register with Hub so a Hub restart doesn't lose this service.

    def _hub_keepalive():
        while True:
            time.sleep(60)
            try:
                _register_with_hub(tools_port)
            except Exception as error:
                logger.warning(
                    "event=hub_keepalive_registration_failed Hub keepalive registration failed: %s", error)
    threading.Thread(target=_hub_keepalive, daemon=True,
                     name="hub-keepalive").start()

    mail.subscribe_async(_mail_rules)
    threading.Thread(target=lambda: agenda.retire(RETIRED_AGENDA_JOBS), daemon=True,
                     name="scout-agenda-retire").start()
    agenda.register_async([job_rule(
        "scout.unread_pages", "Pages of the houses still to read", service="scout", path="/api/scout/unread-pages",
        recurrence="FREQ=MINUTELY;INTERVAL=30",
        description="When the computer that opens the listings is on again, I read the ones left behind."), notice_rule(
        "scout.notices", "New houses", tells("When a house like the ones you look for comes out, I tell you right away.",
                                             on=scout_settings.NOTIFY_ENABLED, page="scout:houses"))])

    # Mails that arrived while Scout was down wait in Archive: process them once at boot, then Iris rings.
    run_cycle_guarded("startup")
    while True:
        time.sleep(3600)
