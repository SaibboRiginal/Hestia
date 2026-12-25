import logging
import os
from pathlib import Path
import sys
import threading
import time
from typing import Any
import requests

from fastapi import FastAPI, HTTPException

try:
    from hestia_common.logging_utils import create_log_control_router, log_event, setup_service_logging
    from hestia_common.startup_utils import hub_health_url, wait_for_http_ready
except ModuleNotFoundError:
    _workspace_root = Path(__file__).resolve().parents[2]
    _shared_pkg = _workspace_root / "Hestia-Shared"
    if str(_shared_pkg) not in sys.path:
        sys.path.insert(0, str(_shared_pkg))
    from hestia_common.logging_utils import create_log_control_router, log_event, setup_service_logging
    from hestia_common.startup_utils import hub_health_url, wait_for_http_ready

from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .modules.schemas import (
    DispatchSendRequest,
    EventIngestRequest,
    NotificationAnswerRequest,
    NotificationClientRequest,
    NotificationOutcomeRequest,
    NotificationReplyRequest,
    NotificationSeenAllRequest,
    OutboundEventStateUpdateRequest,
)
from .modules.hermes_settings import DELIVERY_RETRY_INTERVAL, settings as hermes_settings
from .modules.service import HermesService, StorageUnavailable
from .modules import ui_view, webpush
from .modules.notifications import public_voice as notifications_public_voice
from hestia_common import input_errors
from hestia_common.plugin_client import PluginClient, on_device, page, widget
from hestia_common.voice_usecases import capabilities as voice_capabilities
from .modules.notifications import VOICE_USECASES
from hestia_common import recap
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger, log_buffer = setup_service_logging("hestia_hermes")

SERVICE_VERSION = os.getenv("HERMES_SERVICE_VERSION", "1.0.0")
UI_DIST = os.getenv("HERMES_UI_DIST", "/ui/dist")   # outside /code: the compose dev mount of src/ must not hide it

app = FastAPI(title="Hestia Hermes", version="1.0.0")
input_errors.accept(app)   # a wrong date or number from the caller = 422, never a crash
from hestia_common.web_origin import accept_home_pages  # noqa: E402 - after the path of the shared package
accept_home_pages(app)


@app.exception_handler(StorageUnavailable)
async def _storage_down(_request, exc: StorageUnavailable):
    """The notifications could not be read: an empty list would say there are none."""
    logger.warning("[🔄] event=hermes_storage_unavailable reading=%s", exc)
    return JSONResponse(status_code=503, content={"detail": tr("I can't read the notifications right now: try again in a moment.")})


app.include_router(hermes_settings.router())
service = HermesService()

# ── WebUI plugin (core module, System section): Notifications (inbox) + Deliveries ────────────────────
# Routes of Hermes are spread over /api/notifications, /api/events…: the plugin reads /api/ui/* only.
ui = PluginClient("hermes", title="Notifications", icon="bell", color="teal", kind="core", dist=UI_DIST,
                  description="Notifications and where they arrived: held back, silent, withdrawn, answered.",
                  version=SERVICE_VERSION)
ui.webui(offline=on_device(ready=[
        "/api/ui/inbox?filter=unread&limit=40",
        "/api/ui/inbox/counts"]), entry="hermes.js", api_prefix="/api/ui/",
         pages=[page("notifications", "Notifications", element="hermes-inbox", icon="bell", order=140, place="notifications",
                     badge={"source": "/api/ui/inbox/counts", "field": "unread"},
                     help="The list of notifications, the same on every client (read here = read on Telegram): to read, to answer, all; the buttons answer the module that asked."),
                page("deliveries", "Deliveries", element="hermes-deliveries", icon="send", order=141, parent="notifications",
                     help="Every notification and which clients it reached (Telegram, WebUI…): held back by presence, silent, withdrawn from the chat, answered. The list to read is in Notifications.")],
         widgets=[widget("today", "Deliveries today", element="hermes-today-widget", sizes=["s", "m"], auto=True,
                         open_page="deliveries", icon="bell",
                         help="Today's notifications: delivered, held back, failed, waiting for an answer.")])
app.include_router(ui.router())


def _bootstrap_system_subscription(hub_api_url: str) -> bool:
    """Ensure a permanent subscription exists for service.action_required events.
    Idempotent — if it already exists, Archive handles the duplicate gracefully."""
    # Notices go to the user ("owner") on every client (SPEC hermes-global-notifications).
    notify_target = "owner"
    try:
        resp = requests.post(
            f"{hub_api_url}/route/archive/api/subscriptions",
            json={
                "method": "POST",
                "headers": {},
                "query": {},
                "body": {
                    "subscription_id": f"sys-action-required-{notify_target}",
                    "domain": "system",
                    "event_type": "service.action_required",
                    "filters": {},
                    "channels": [{"type": "all", "target": notify_target}],
                    "owner": str(notify_target),
                    "is_active": True,
                },
                "timeout_seconds": 8,
            },
            timeout=10,
        )
        if resp.status_code < 400 and int((resp.json() or {}).get("status_code") or 500) < 400:
            logger.info("event=system_subscription_bootstrapped")
            _deactivate_legacy_system_subscriptions(
                hub_api_url, f"sys-action-required-{notify_target}")
            return True
        else:
            logger.warning(
                "event=system_subscription_bootstrap_failed "
                "status=%s body=%s",
                resp.status_code,
                resp.text[:300],
            )
    except Exception as exc:
        logger.warning("event=system_subscription_bootstrap_failed error=%s", exc)
    return False


def _bootstrap_until_done(hub_api_url: str) -> None:
    """Without this subscription no module could ever ask for the owner's attention: tried until it is there
    (Archive may take minutes at the first start of an installation)."""
    delay = 5.0
    while not _bootstrap_system_subscription(hub_api_url):
        time.sleep(delay)
        delay = min(120.0, delay * 2)


def _deactivate_legacy_system_subscriptions(hub_api_url: str, keep_id: str) -> None:
    """Older installs keyed the system subscription by a hardcoded chat id
    (sys-action-required-<id>). Turn those off so alerts are not sent twice."""
    def _route(method: str, path: str, query: dict | None = None, body: dict | None = None):
        return requests.post(
            f"{hub_api_url}/route/archive/{path}",
            json={"method": method, "headers": {}, "query": query or {},
                  "body": body or {}, "timeout_seconds": 8},
            timeout=10,
        )
    try:
        resp = _route("GET", "api/subscriptions/active",
                      query={"domain": "system", "event_type": "service.action_required"})
        envelope = resp.json() if resp.status_code < 400 else {}
        rows = envelope.get("payload") if isinstance(envelope, dict) else None
        for row in rows if isinstance(rows, list) else []:
            sub_id = str((row or {}).get("subscription_id") or "")
            if sub_id.startswith("sys-action-required-") and sub_id != keep_id:
                _route("PATCH", f"api/subscriptions/{sub_id}/active", body={"is_active": False})
                logger.info("event=legacy_system_subscription_deactivated subscription_id=%s", sub_id)
    except Exception as exc:
        logger.warning("[🔄] event=legacy_system_subscription_cleanup_failed error=%s", exc)


def _register_agenda() -> None:
    """Periodic work is an agenda job (Chronos), not a Hermes loop."""
    try:
        from hestia_common.agenda_client import AgendaClient, job_rule, tells
    except ModuleNotFoundError:
        return
    AgendaClient("hermes").register_async([job_rule(
        "hermes.notifications.retract",
        "Clean the notifications already handled",
        service="hermes", path="/api/notifications/retract-stale",
        recurrence="FREQ=HOURLY",
        description="Removes from the Telegram chat the notifications already seen or handled (they stay in the WebUI list).",
        timeout_seconds=60,
    ), job_rule(
        "hermes.notifications.remind_pending",
        "Reminder of the things to decide",
        service="hermes", path="/api/notifications/remind-pending",
        recurrence="FREQ=HOURLY",
        description="If a notification has been waiting for your answer for a few hours I send you a single reminder with all those waiting.",
        tells=tells("When something waits for your answer, I remind you after {hermes.wait.recall_hours} hours."),
        timeout_seconds=60,
    )])


@app.on_event("startup")
def start_settings():
    hermes_settings.start()


@app.on_event("startup")
def restore_entity_batches():
    """Entities queued in a batch when Hermes stopped go back in their batch (once Archive answers)."""
    def _run():
        for attempt in range(10):
            time.sleep(20 if attempt else 10)
            try:
                service.restore_batches()
                return
            except Exception as exc:  # noqa: BLE001 — Archive/Hub still starting
                logger.warning("[🔄] event=batch_restore_retry attempt=%d error=%s", attempt + 1, exc)

    threading.Thread(target=_run, daemon=True, name="hermes-batch-restore").start()


_ENV_FILE = Path(__file__).resolve().parent / ".env"


def _save_hermes_keys(values: dict) -> bool:
    """Hephaestus writes Hermes' own keys (the Web Push pair) into its .env (hestia_common.connections)."""
    import requests as _rq
    hub = os.getenv("HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
    resp = _rq.post(f"{hub}/route/hephaestus/api/setup/connection-secret",
                    json={"method": "POST", "headers": {}, "query": {}, "timeout_seconds": 40,
                          "body": {"module": "hermes", "values": values}}, timeout=45)
    resp.raise_for_status()
    routed = resp.json() or {}
    return int(routed.get("status_code", 500)) < 400 and bool((routed.get("payload") or {}).get("applied"))


@app.on_event("startup")
def start_webpush_keys():
    """Web Push needs a VAPID pair: made here at the first start, nothing for the owner to do. The saved pair is read
    from the file first: after a restart the container does not have it, and a new pair would silence every browser."""
    from hestia_common import env_keys
    env_keys.reload(_ENV_FILE, "HERMES_KEY_")
    webpush.ensure_keys(_save_hermes_keys)


@app.post("/api/connections/reload-keys")
def reload_keys():
    """Internal (Hephaestus after writing a key): re-read ``HERMES_KEY_*`` from Hermes' own .env."""
    from hestia_common import env_keys
    return {"status": "ok", "keys": env_keys.reload(_ENV_FILE, "HERMES_KEY_")}


@app.on_event("startup")
def register_on_hub_startup():
    hub_api_url = os.getenv(
        "HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
    service_base_url = os.getenv(
        "HERMES_SERVICE_BASE_URL", "http://hestia_hermes:19005")
    payload = {
        "name": "hermes",
        "base_url": service_base_url,
        "health_endpoint": "/health",
        "service_type": "core",
        "service_version": SERVICE_VERSION,
        "tags": ["core", "dispatch"],
        "topology_tags": ["layer:foundation", "domain:dispatch", "status:stable"],
        "capabilities": {
            "when_to_use": "notifications to the owner: what was sent, delivery, quiet hours",
            "manual": "Reads and manages the owner's notifications and their delivery. Never send a message the "
                      "owner did not ask for.",
            "title": "Notifications",
            "event_ingest": "/api/events/ingest",
            "notifications": "/api/notifications",
            **recap.capabilities(),
            **ui.capabilities(service_base_url),
            **voice_capabilities(VOICE_USECASES),
        },
    }
    max_attempts = int(os.getenv("HERMES_HUB_REGISTER_RETRIES", "8"))
    retry_delay = float(os.getenv("HERMES_HUB_REGISTER_RETRY_DELAY", "2"))
    startup_wait_timeout = float(
        os.getenv("STARTUP_WAIT_TIMEOUT_SECONDS", "0"))

    wait_for_http_ready(
        hub_health_url(hub_api_url),
        timeout_seconds=startup_wait_timeout,
        logger=logger,
        description="hub",
    )

    # Regardless of the initial result, keep re-registering so a Hub restart doesn't lose this service.
    # Started first: the success path returns early (it used to skip this, so the Hub saw Hermes offline
    # after 3 minutes and lost it on restart — found by the cloud test bench, 2026-10-19).
    def _hub_keepalive():
        while True:
            time.sleep(60)
            try:
                requests.post(f"{hub_api_url}/registry/register",
                              json=payload, timeout=4)
            except Exception as error:
                log_event(
                    logger,
                    logging.WARNING,
                    "hub_keepalive_exception",
                    service="hermes",
                    hub=hub_api_url,
                    error=str(error),
                )
    threading.Thread(target=_hub_keepalive, daemon=True,
                     name="hub-keepalive").start()

    for attempt in range(1, max_attempts + 1):
        try:
            response = requests.post(
                f"{hub_api_url}/registry/register", json=payload, timeout=4)
            if response.status_code < 400:
                log_event(
                    logger,
                    logging.INFO,
                    "hub_register_success",
                    service="hermes",
                    attempt=attempt,
                    hub=hub_api_url,
                    base_url=service_base_url,
                    status_code=response.status_code,
                )
                threading.Thread(target=_bootstrap_until_done, args=(hub_api_url,), daemon=True,
                                 name="hermes-subscription").start()
                _register_agenda()
                return

            log_event(
                logger,
                logging.WARNING,
                "hub_register_non_success",
                service="hermes",
                attempt=attempt,
                hub=hub_api_url,
                status_code=response.status_code,
                body_preview=response.text[:250],
            )
        except Exception as error:
            log_event(
                logger,
                logging.WARNING,
                "hub_register_exception",
                service="hermes",
                attempt=attempt,
                hub=hub_api_url,
                error=str(error),
            )

        if attempt < max_attempts:
            time.sleep(max(0.0, retry_delay))

    log_event(
        logger,
        logging.ERROR,
        "hub_register_exhausted",
        service="hermes",
        attempts=max_attempts,
        hub=hub_api_url,
    )



@app.on_event("startup")
def start_delivery_retry_loop():
    """Background pass retrying failed deliveries (resilience rule 7)."""
    def _loop():
        while True:
            # Read at every pass: a change of hermes.delivery.retry_interval applies live.
            time.sleep(max(15.0, float(hermes_settings.get(DELIVERY_RETRY_INTERVAL))))
            try:
                service.retry_failed_deliveries()
            except Exception as exc:
                logger.warning("[🔄] event=hermes_retry_loop_error error=%s", exc)

    threading.Thread(target=_loop, daemon=True, name="hermes-retry").start()


@app.get("/health")
def health():
    return {"status": "ok", "service": "hestia_hermes"}

app.include_router(create_log_control_router("hestia_hermes"))

# Daily recap piece (docs/work/2026-10-20-daily-recap): notifications of the day, answers still awaited.
app.include_router(recap.recap_router(
    "hermes", lambda day, nxt: recap.piece("hermes", "Notifications", icon="bell", emoji="🔔", order=800,
                                         **service.notifications.recap(day.isoformat()))))

@app.get("/api/logs")
def get_logs(limit: int = 200, level: str | None = None, contains: str | None = None):
    rows = log_buffer.query(limit=limit, level=level, contains=contains)
    return {
        "service": "hestia_hermes",
        "count": len(rows),
        "logs": rows,
    }


@app.post("/api/events/ingest")
def ingest_event(req: EventIngestRequest):
    trace_id = ""
    if isinstance(req.payload, dict):
        trace_id = str(req.payload.get("trace_id")
                       or req.payload.get("x_trace_id") or "").strip()
    log_event(
        logger,
        logging.INFO,
        "event_received",
        service="hermes",
        event_type=req.event_type,
        domain=req.domain,
        entity_id=req.entity_id,
        trace_id=trace_id,
        payload_keys=sorted(list(req.payload.keys())) if isinstance(
            req.payload, dict) else [],
    )
    try:
        result = service.process_event(
            event_type=req.event_type,
            domain=req.domain,
            entity_id=req.entity_id,
            payload=req.payload,
        )
    except StorageUnavailable:
        logger.warning("[🔄] event=event_not_processed reason=storage_unavailable event_type=%s domain=%s entity_id=%s",
                       req.event_type, req.domain, req.entity_id)
        raise HTTPException(status_code=503, detail="storage unavailable, send it again")
    log_event(
        logger,
        logging.INFO,
        "event_processed",
        service="hermes",
        event_type=req.event_type,
        domain=req.domain,
        entity_id=req.entity_id,
        trace_id=trace_id,
        subscriptions_matched=result["subscriptions_matched"],
        deliveries=result["deliveries"],
    )
    return {"status": "ok", "result": result}


@app.post("/api/dispatch/send")
def send_dispatch(req: DispatchSendRequest):
    ok, detail = service.send_direct(
        channel=req.channel,
        target=req.target,
        message=req.message,
        metadata=req.metadata,
        actions=req.actions,
    )
    return {"success": ok, "detail": detail}


# ── Notifications (global, every client) ─────────────────────────────────────

@app.get("/api/notifications")
def list_notifications(filter: str = "all", source: str = "", before: str = "",
                       limit: int = 50, client: str = ""):
    """Inbox: ``filter`` all | unread | pending (waiting for an answer)."""
    return service.notifications.inbox(filter_=filter, source=source, before=before,
                                       limit=limit, client=client)


@app.get("/api/notifications/counts")
def notification_counts(client: str = ""):
    return service.notifications.counts(client)


@app.get("/api/notifications/clients")
def notification_clients():
    return {"clients": [c.name for c in service.notifications.clients.clients(force=True)]}


@app.post("/api/notifications/seen-all")
def notifications_seen_all(req: NotificationSeenAllRequest):
    return service.notifications.mark_all_seen(req.client, req.delivered_to)


class ReleaseHeldRequest(BaseModel):
    level: str = ""


@app.post("/api/notifications/release-held")
def notifications_release_held(req: ReleaseHeldRequest | None = None):
    """Chronos presence: the notification level opened again → one digest of what was held."""
    return service.notifications.release_held((req or ReleaseHeldRequest()).level)


@app.post("/api/notifications/retract-stale")
def notifications_retract_stale():
    """Agenda job: drop handled messages from transient client surfaces (Telegram chat)."""
    return service.notifications.retract_stale()


@app.post("/api/notifications/remind-pending")
def notifications_remind_pending():
    """Agenda job: one grouped reminder of the notifications still waiting for an answer (Cindy 5)."""
    return service.notifications.remind_pending()


class SecretSubmitRequest(BaseModel):
    client: str = "webui"
    values: dict[str, Any] = {}

    def __repr__(self) -> str:          # never print the values
        return f"SecretSubmitRequest(client={self.client!r}, fields={sorted(self.values)})"

    __str__ = __repr__


@app.post("/api/notifications/{notification_id}/secret")
def notification_secret(notification_id: str, req: SecretSubmitRequest):
    """Secret form (Cindy 4): the values go to the module that asked, never stored nor logged by Hermes."""
    status, body = service.notifications.submit_secret(notification_id, req.values, req.client)
    req.values.clear()
    return JSONResponse(status_code=status, content=body)


# ── Web Push (WebUI browsers, C15) ───────────────────────────────────────────

class PushSubscribeRequest(BaseModel):
    subscription: dict[str, Any]
    device: str = ""


class PushUnsubscribeRequest(BaseModel):
    endpoint: str


@app.get("/api/push/key")
def push_key():
    """VAPID public key for the browser's ``pushManager.subscribe`` (empty = Web Push not set up)."""
    return {"enabled": webpush.configured(), "public_key": webpush.public_key()}


class PushSendRequest(BaseModel):
    title: str
    message: str
    link: dict[str, Any] | None = None


@app.post("/api/push/send")
def push_send(req: PushSendRequest):
    """One push to every subscribed device, outside the list of notifications: only for what a device must get by
    itself (the new address of the way from outside home). ``sent`` = how many took it."""
    return {"sent": webpush.send_all(service.archive, {"title": req.title, "message": req.message, "link": req.link})}


@app.post("/api/push/subscribe")
def push_subscribe(req: PushSubscribeRequest):
    try:
        return webpush.subscribe(service.archive, req.subscription, req.device)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.delete("/api/push/subscribe")
def push_unsubscribe(req: PushUnsubscribeRequest):
    return webpush.unsubscribe(service.archive, req.endpoint)


@app.post("/api/notifications/{notification_id}/seen")
def notification_seen(notification_id: str, req: NotificationClientRequest):
    return service.notifications.mark_seen(notification_id, req.client)


@app.post("/api/notifications/{notification_id}/answer")
def notification_answer(notification_id: str, req: NotificationAnswerRequest):
    """First answer wins (409 already_handled for the others); the action is
    routed to the module that asked."""
    status, body = service.notifications.answer(notification_id, req.action_id, req.client)
    return JSONResponse(status_code=status, content=body)


@app.post("/api/notifications/{notification_id}/reply")
def notification_reply(notification_id: str, req: NotificationReplyRequest):
    """Answer to a notification question (``_question``): first answer wins, forwarded to the module that asked."""
    status, body = service.notifications.reply(notification_id, req.answer, req.client)
    return JSONResponse(status_code=status, content=body)


@app.post("/api/notifications/{notification_id}/answer/outcome")
def notification_answer_outcome(notification_id: str, req: NotificationOutcomeRequest):
    """Outcome of a legacy command action executed by the answering client."""
    return service.notifications.report_outcome(notification_id, req.client, req.ok, req.text)


@app.post("/api/outbound-events/state")
def update_outbound_event_state(req: OutboundEventStateUpdateRequest):
    updated = service.update_outbound_event_state(
        outbound_event_id=req.outbound_event_id,
        lifecycle_state=req.lifecycle_state,
        detail=req.detail,
        superseded_by=req.superseded_by,
    )
    return {"status": "ok", "updated": bool(updated)}


# ── Inside view (WebUI plugin «Deliveries»): read-only ─────────────────────────

def _ui_guard(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ui_view.ArchiveUnavailable:
        logger.warning("[🔄] event=hermes_ui_archive_unavailable")
        raise HTTPException(status_code=502, detail="archive not available")


@app.get("/api/ui/deliveries")
def ui_deliveries(since: str = "", before: str = "", limit: int = 50, flag: str = "", client: str = "",
                  source: str = ""):
    """Delivery log: per notification, the state on every client + held/quiet/retracted/answer.
    ``flag`` held | quiet | retracted | failed | answered | superseded | pending; ``before`` = page cursor."""
    return _ui_guard(ui_view.deliveries, service.archive, since=since, before=before, limit=limit,
                     flag=flag, client=client, source=source)


@app.post("/api/ui/deliveries/retry")
def ui_deliveries_retry():
    """«Try again now» on the Deliveries page: the failed deliveries are sent again right away."""
    try:
        return {"status": "ok", **(service.retry_failed_deliveries() or {})}
    except Exception as exc:
        logger.warning("[🔄] event=hermes_ui_retry_failed error=%s", exc)
        raise HTTPException(status_code=502, detail="retry failed")


@app.get("/api/ui/subscriptions")
def ui_subscriptions():
    """Active subscriptions (what makes an event become a notification)."""
    return _ui_guard(ui_view.subscriptions, service.archive)


@app.get("/api/ui/clients")
def ui_clients():
    """Clients Hermes delivers to right now (Hub topology ``layer:client`` + notify_endpoint)."""
    return notification_clients()


# ── Inbox (WebUI plugin «Notifications»): thin /api/ui/ doors on the routes above ──
# The WebUI proxy only lets a plugin call its api_prefix (/api/ui/), so the inbox page reaches the same logic
# here. The plugin is a WebUI surface: the client is "webui" unless told otherwise (read on WebUI = read everywhere).

UI_CLIENT = "webui"


class UiClientRequest(BaseModel):
    client: str = UI_CLIENT


class UiAnswerRequest(BaseModel):
    action_id: str
    client: str = UI_CLIENT


@app.get("/api/ui/inbox")
def ui_inbox(filter: str = "all", source: str = "", before: str = "", limit: int = 40, client: str = UI_CLIENT):
    """Inbox page: same as ``GET /api/notifications`` for the WebUI client."""
    return list_notifications(filter=filter, source=source, before=before, limit=limit, client=client or UI_CLIENT)


@app.get("/api/ui/inbox/counts")
def ui_inbox_counts(client: str = UI_CLIENT):
    """``{unread, pending}`` — also the sidebar badge source of the Notifications page."""
    return notification_counts(client or UI_CLIENT)


@app.post("/api/ui/inbox/seen-all")
def ui_inbox_seen_all(req: UiClientRequest | None = None):
    return notifications_seen_all(NotificationSeenAllRequest(client=(req or UiClientRequest()).client or UI_CLIENT))


@app.post("/api/ui/inbox/{notification_id}/seen")
def ui_inbox_seen(notification_id: str, req: UiClientRequest | None = None):
    return notification_seen(notification_id, NotificationClientRequest(client=(req or UiClientRequest()).client or UI_CLIENT))


@app.post("/api/ui/inbox/{notification_id}/answer")
def ui_inbox_answer(notification_id: str, req: UiAnswerRequest):
    """First answer wins (409 ``already_handled`` with the winning ``answer``)."""
    return notification_answer(notification_id, NotificationAnswerRequest(action_id=req.action_id,
                                                                          client=req.client or UI_CLIENT))


class UiReplyRequest(BaseModel):
    answer: str | list[str] = ""
    client: str = UI_CLIENT


@app.post("/api/ui/inbox/{notification_id}/reply")
def ui_inbox_reply(notification_id: str, req: UiReplyRequest):
    """Question in the inbox page: same as ``POST /api/notifications/{id}/reply``."""
    return notification_reply(notification_id, NotificationReplyRequest(answer=req.answer,
                                                                        client=req.client or UI_CLIENT))


class UiSecretRequest(BaseModel):
    values: dict[str, Any] = {}
    client: str = UI_CLIENT

    def __repr__(self) -> str:          # never print the values
        return f"UiSecretRequest(client={self.client!r}, fields={sorted(self.values)})"

    __str__ = __repr__


@app.post("/api/ui/inbox/{notification_id}/secret")
def ui_inbox_secret(notification_id: str, req: UiSecretRequest):
    """Secret form in the inbox page (Cindy 4): same as ``POST /api/notifications/{id}/secret``."""
    return notification_secret(notification_id, SecretSubmitRequest(client=req.client or UI_CLIENT, values=req.values))


@app.get("/api/ui/push/key")
def ui_push_key():
    """Web Push for the WebUI shell (C15): same as ``GET /api/push/key``."""
    return push_key()


@app.post("/api/ui/push/subscribe")
def ui_push_subscribe(req: PushSubscribeRequest):
    return push_subscribe(req)


@app.delete("/api/ui/push/subscribe")
def ui_push_unsubscribe(req: PushUnsubscribeRequest):
    return push_unsubscribe(req)


@app.get("/api/ui/inbox/{notification_id}/voice")
def ui_inbox_voice(notification_id: str, format: str = "mp3"):
    """Play button of a notification sent also as voice: the kept audio, from the voice module."""
    row = service.archive.get_outbound_event(notification_id) or {}
    voice = notifications_public_voice(((row.get("payload") or {}) if isinstance(row.get("payload"), dict) else {}).get("voice"))
    if not voice:
        raise HTTPException(status_code=404, detail=tr("this notification has no voice"))
    try:
        status, payload = service.notifications.voice.call("GET", f"api/voice/audio/{voice['blob_id']}",
                                                           query={"format": format}, timeout=60)
    except Exception as exc:
        logger.warning("[🔄] event=notification_voice_read_failed notification_id=%s error=%s", notification_id, exc)
        status, payload = 502, None
    if status != 200 or not isinstance(payload, dict):
        raise HTTPException(status_code=502 if status in (0, 502) else status, detail=tr("audio not available"))
    return {"mime_type": payload.get("mime_type"), "audio_b64": payload.get("audio_b64"), **voice}
