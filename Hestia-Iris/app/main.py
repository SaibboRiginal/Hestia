from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
import sys
from datetime import datetime, timezone
from typing import Any

import requests
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from uuid import uuid4
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

try:
    from hestia_common.logging_utils import create_log_control_router, setup_service_logging
    from hestia_common.startup_utils import hub_health_url, wait_for_http_ready
except ModuleNotFoundError:
    _workspace_root = Path(__file__).resolve().parents[2]
    _shared_pkg = _workspace_root / "Hestia-Shared"
    if str(_shared_pkg) not in sys.path:
        sys.path.insert(0, str(_shared_pkg))
    from hestia_common.logging_utils import create_log_control_router, setup_service_logging
    from hestia_common.startup_utils import hub_health_url, wait_for_http_ready

from dispatch import Dispatcher
from letters import REPLY, SORT, Letters, StoreUnavailable, person
from hestia_common import search as finder
from hestia_common.display import action, display, item
from hestia_common.module_kit import Hub, HubError, Store
from hestia_common.oracle_usecases import capabilities as llm_capabilities, usecase as llm_usecase
from hestia_common.plugin_client import PluginClient, page, quick_action, search
from hestia_common.settings_client import SettingsClient

logger, log_buffer = setup_service_logging("hestia_iris")
# «Language» (themis.personal.language): the fixed texts of this module follow the owner's language
settings = SettingsClient("iris").follow_personal()

app = FastAPI(title="Hestia-Iris", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=[
                   "*"], allow_methods=["*"], allow_headers=["*"])

# ─────────────────────────────────────────────────────────────────────
#  MCP tools
# ─────────────────────────────────────────────────────────────────────

try:
    from hestia_common.mcp_helpers import MCPTool, create_mcp_router

    _iris_mcp_tools = [
        MCPTool(
            name="email_search",
            description="Search email messages by text",
            parameters={
                "type": "object",
                "properties": {
                    "q": {"type": "string", "description": "Text to search"},
                    "limit": {"type": "integer", "description": "Max results (max 200)"},
                },
            },
            handler=lambda **kw: {"status": "ok", "tool": "email_search", "params": kw},
            title="Search messages", method="GET", path="/api/email/messages",
            clients=["telegram", "ui"], response_mode="oracle_natural",
            telegram_visible=True, telegram_group="mail",
                telegram={"section": "Messages"}),
        MCPTool(
            name="email_waiting",
            description="The owner's mail now: who waits for an answer (id, who, what they want), then what arrived since yesterday by group",
            parameters={"type": "object", "properties": {}},
            handler=lambda **kw: {"status": "ok", "tool": "email_waiting", "params": kw},
            title="Who waits for an answer", method="GET", path="/api/email/waiting",
            clients=["telegram", "ui"], response_mode="oracle_natural",
            telegram_visible=True, telegram_group="mail",
                telegram={"section": "Messages", "primary": 1, "label": "Who waits"}),
        MCPTool(
            name="email_answer",
            description="Answer a mail (id from email_waiting or email_search). text = the whole answer; without it one is prepared. "
                        "It does NOT leave: the owner sees it and confirms",
            parameters={
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "Mail id"},
                    "text": {"type": "string", "description": "The answer, first person, as the owner would write it"},
                },
                "required": ["id"],
            },
            handler=lambda **kw: {"status": "ok", "tool": "email_answer", "params": kw},
            title="Answer an email", method="POST", path="/api/email/drafts/answer",
            clients=["telegram", "ui"], response_mode="oracle_natural",
            telegram_visible=True, telegram_group="mail",
                telegram={"section": "Messages"}),
        MCPTool(
            name="email_done",
            description="A mail needs no answer any more: take it off who waits (done=false puts it back)",
            parameters={
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "Mail id"},
                    "done": {"type": "boolean", "description": "false = it waits again"},
                },
                "required": ["id"],
            },
            handler=lambda **kw: {"status": "ok", "tool": "email_done", "params": kw},
            title="No answer needed", method="POST", path="/api/email/letters/done",
            clients=["telegram", "ui"], response_mode="oracle_natural",
            telegram_visible=True, telegram_group="mail",
                telegram={"section": "Messages"}),
        MCPTool(
            name="email_send",
            description="Write a new email. It does NOT leave: the owner sees it and confirms. To answer one use email_answer",
            parameters={
                "type": "object",
                "properties": {
                    "to": {"type": "string", "description": "Recipient address"},
                    "subject": {"type": "string", "description": "Subject"},
                    "body": {"type": "string", "description": "Message body"},
                },
                "required": ["to", "subject", "body"],
            },
            handler=lambda **kw: {"status": "ok", "tool": "email_send", "params": kw},
            title="Write a message", method="POST", path="/api/email/drafts",
            clients=["telegram", "ui"], response_mode="oracle_natural",
            telegram_visible=True, telegram_group="mail",
                telegram={"section": "Messages", "primary": 2, "label": "Write"}),
        MCPTool(
            name="email_thread",
            description="Show an email thread",
            parameters={
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "Thread ID"},
                },
                "required": ["id"],
            },
            handler=lambda **kw: {"status": "ok", "tool": "email_thread", "params": kw},
            title="Open conversation", method="GET", path="/api/email/threads/$arg.id",
            clients=["telegram", "ui"], response_mode="oracle_natural",
            telegram_visible=True, telegram_group="mail",
                telegram={"section": "Messages"}),
        MCPTool(
            name="email_subscriptions",
            description="Show which modules receive which emails (subscriptions to Iris) and the last deliveries",
            parameters={"type": "object", "properties": {}},
            handler=lambda **kw: {"status": "ok", "tool": "email_subscriptions", "params": kw},
            title="Email subscriptions", method="GET", path="/api/email/dispatch",
            clients=["telegram", "ui"], response_mode="oracle_natural",
            telegram_visible=True, telegram_group="mail",
                telegram={"section": "alt::Subscriptions", "primary": 3, "label": "alt::Subscriptions"}),
        MCPTool(
            name="iris_reconcile",
            description="Run reconciliation maintenance in the Iris module",
            parameters={
                "type": "object",
                "properties": {
                    "dry_run": {"type": "boolean", "description": "If true only simulates, without changes"},
                },
            },
            handler=lambda **kw: {"status": "ok", "tool": "iris_reconcile", "params": kw},
            title="Reconcile mail", method="POST", path="/api/module/maintenance/reconcile",
            clients=["telegram", "ui"], response_mode="oracle_natural",
            response_prompt="Summarise the Iris reconciliation result: the state of the email module.",
            telegram_visible=True, telegram_group="mail",
                telegram={"section": "Advanced"}),
    ]
    app.include_router(create_mcp_router(_iris_mcp_tools, service_name="iris"))
    logger.info("event=mcp_router_mounted service=iris")
except ModuleNotFoundError:
    logger.info("event=mcp_router_skipped service=iris reason=hestia_common_not_available")

app.include_router(create_log_control_router("hestia_iris"))

# ── WebUI plugin «Email» (core): subscriptions, last deliveries, watcher state — no need to read logs ──
UI_DIST = os.getenv("IRIS_UI_DIST", "/ui/dist")   # outside /code: a dev mount of app/ must not hide it
ui = PluginClient("iris", title="Email", icon="mail", color="blue", kind="core", dist=UI_DIST,
                  description="Your emails that reached {assistant}: who gets what, the latest deliveries, the mailbox check.",
                  version=os.getenv("IRIS_SERVICE_VERSION", "1.0.0"))
ui.webui(entry="iris.js", api_prefix="/api/email/",
         pages=[page("email", "Email", element="iris-email", icon="mail", order=145, place="space",
                     badge={"source": "/api/email/count", "field": "waiting"},
                     help="Who waits for an answer first, with an answer already prepared; then the other emails by group, and what {assistant} already took care of."),
                # listed in the side bar that the plugin draws (ui/src/util.ts)
                *(page(id_, title, element=element, detail=True, parent="email") for id_, title, element in (
                    ("all", "All the emails", "iris-box"), ("sent", "Sent emails", "iris-box"), ("rules", "What I check for you", "iris-rules")))],
         quick_actions=[quick_action("check", "Check emails", "POST", "/api/email/check", icon="refresh",
                                     group="System", order=145)],
         searches=[search("mail", "Email", "/api/email/search", icon="mail", order=100)])
app.include_router(ui.router())

def _hecate(method: str, path: str, *, query: dict | None = None, body: dict | None = None,
            timeout: float = 30) -> dict[str, Any]:
    """Provider mail lives in Hecate (single provider gateway): call it via Hub.
    (Iris used to keep an in-memory list: nothing was ever read or sent.)"""
    hub = os.getenv("HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
    try:
        resp = requests.post(
            f"{hub}/route/hecate/{path.lstrip('/')}",
            json={"method": method, "headers": {}, "query": query or {}, "body": body,
                  "timeout_seconds": timeout},
            timeout=timeout + 5)
        resp.raise_for_status()
        routed = resp.json() or {}
    except Exception as exc:
        logger.warning("[🔄] event=iris_hecate_unreachable path=%s error=%s", path, exc)
        raise HTTPException(status_code=503, detail=f"Hecate unreachable: {exc}")
    status = int(routed.get("status_code", 500))
    payload = routed.get("payload") or {}
    if status >= 400:
        detail = payload.get("detail") if isinstance(payload, dict) else payload
        raise HTTPException(status_code=status, detail=detail or "mail provider error")
    return payload if isinstance(payload, dict) else {}


class EmailSendRequest(BaseModel):
    to: str = ""
    subject: str = ""
    body: str
    thread_id: str | None = None
    reply_to: str = ""           # id of the mail answered: address, subject and conversation come from it


class ModuleMaintenanceRequest(BaseModel):
    source: str = "oracle"
    task_id: str | None = None
    issue: str | None = None
    requested_action: str | None = "reconcile_email"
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


HUB_API_URL = os.getenv(
    "HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")

LLM_USECASES = [
    llm_usecase(SORT, "Email · who waits for an answer", chain="fast",
                help="Sorts the new mail by its headers and first words: who waits for you, what is an appointment, a package, news."),
    llm_usecase(REPLY, "Email · prepared answers", chain="fast",
                help="When you open a mail that waits: what they want in one sentence and two answers to choose from. You send."),
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@app.on_event("startup")
def register_on_hub_startup() -> None:
    settings.start()
    service_base_url = os.getenv(
        "IRIS_SERVICE_BASE_URL", "http://hestia_iris:19012")
    startup_wait_timeout = float(
        os.getenv("STARTUP_WAIT_TIMEOUT_SECONDS", "0"))

    payload = {
        "name": "iris",
        "base_url": service_base_url,
        "health_endpoint": "/health",
        "service_type": "module",
        "service_version": os.getenv("IRIS_SERVICE_VERSION", "1.0.0"),
        "tags": ["module", "integration"],
        "topology_tags": ["layer:domain", "domain:email", "status:experimental"],
        "capabilities": {
            "when_to_use": "incoming mail routed to modules", "manual": "Routes new mail to the interested modules (push). Usually no need to call it directly.",
            "mcp_endpoint": f"{service_base_url.rstrip('/')}/mcp",
            "module_tool_domains": ["email"],
            **llm_capabilities(LLM_USECASES),
            "mail_dispatch": "/api/email/incoming",
            **ui.capabilities(service_base_url),
        },
    }

    wait_for_http_ready(
        hub_health_url(HUB_API_URL),
        timeout_seconds=startup_wait_timeout,
        logger=logger,
        description="hub",
    )

    def _register_once() -> None:
        response = requests.post(
            f"{HUB_API_URL}/registry/register", json=payload, timeout=4)
        response.raise_for_status()

    try:
        _register_once()
        logger.info(
            "event=registered_hub_name_base_url Registered on Hub | name=%s base_url=%s", "iris", service_base_url)
    except Exception as error:
        logger.warning(
            "event=hub_registration_failed_non_fatal Hub registration failed (non-fatal): %s", error)

    def _hub_keepalive() -> None:
        while True:
            time.sleep(60)
            try:
                _register_once()
            except Exception as error:
                logger.warning(
                    "event=hub_keepalive_registration_failed Hub keepalive registration failed: %s", error)

    threading.Thread(target=_hub_keepalive, daemon=True,
                     name="hub-keepalive").start()

    def _load_subscriptions() -> None:
        while not dispatcher.load():
            time.sleep(30)
    threading.Thread(target=_load_subscriptions, daemon=True, name="iris-subscriptions-load").start()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "hestia_iris"}


@app.get("/api/logs")
def get_logs(limit: int = 200, level: str | None = None, contains: str | None = None) -> dict[str, Any]:
    rows = log_buffer.query(limit=limit, level=level, contains=contains)
    return {
        "service": "hestia_iris",
        "count": len(rows),
        "logs": rows,
    }


@app.get("/api/email/inbox")
def email_inbox(limit: int = Query(default=20, ge=1, le=200)) -> dict[str, Any]:
    data = _hecate("GET", "api/gateway/email/messages", query={"limit": limit})
    messages = data.get("messages") or []
    return {"status": "ok", "count": len(messages), "messages": messages}


@app.get("/api/email/messages")
def email_messages(q: str = "", since: str | None = None,
                   limit: int = Query(default=20, ge=1, le=200)) -> dict[str, Any]:
    """Search mail. ``q`` = free text or raw IMAP criteria ('FROM "x"'); ``since`` = ISO date."""
    t0 = time.perf_counter()
    query: dict[str, Any] = {"q": q, "limit": limit}
    if since:
        query["since"] = since
    try:
        data = _hecate("GET", "api/gateway/email/messages", query=query)
    except HTTPException as exc:
        # Soft error: chat/tools get a readable reason instead of a 5xx.
        logger.warning("[🔄] event=hecate_email_gateway_failed status=%s detail=%s",
                       exc.status_code, str(exc.detail)[:300])
        return {"status": "error", "query": q, "count": 0, "messages": [],
                "error": f"Hecate: {str(exc.detail)[:300]}"}
    rows = data.get("messages") or []
    logger.info(
        "event=email_search_done ms=%d query_len=%d results=%d backend=%s",
        int((time.perf_counter() - t0) * 1000), len(q), len(rows), data.get("backend"),
    )
    if data.get("status") == "error":
        return {"status": "error", "query": q, "count": 0, "messages": [],
                "error": data.get("error"), "action_required": data.get("action_required")}
    return {"status": "ok", "query": q, "backend": data.get("backend"), "count": len(rows), "messages": rows}


@app.get("/api/email/search")
def email_search_box(q: str = "", limit: int = Query(default=5, ge=1, le=20)) -> dict[str, Any]:
    """«Search everything» (dossier docs/work/2026-11-27-webui-rethink piece 3): the mailbox, searched by the
    provider; short timeout, since the box never waits for a slow source."""
    if not finder.words(q):
        return {"items": []}
    try:
        data = _hecate("GET", "api/gateway/email/messages", query={"q": q, "limit": limit}, timeout=4)
    except HTTPException as exc:
        logger.info("[🔄] event=email_search_box_failed status=%s", exc.status_code)
        return {"items": []}
    return {"items": [finder.hit(m.get("subject") or m.get("snippet"), icon="mail", link="email",
                                 hint=" · ".join(x for x in (str(m.get("from") or ""), str(m.get("date") or "")[:16]) if x))
                      for m in (data.get("messages") or [])[:limit]]}


def _send(req: EmailSendRequest) -> dict[str, Any]:
    t0 = time.perf_counter()
    body: dict[str, Any] = {"to": req.to, "subject": req.subject, "body": req.body}
    if req.reply_to:
        body = {**letters.target(req.reply_to), "body": req.body}
    elif req.thread_id and not req.subject.lower().startswith("re:"):
        body["subject"] = f"Re: {req.subject}"
    if "@" not in body["to"]:
        raise HTTPException(status_code=422, detail=tr("Who is it for? I need an email address."))
    sent = _hecate("POST", "api/gateway/email/send", body=body).get("sent") or {}
    sent["thread_id"] = body.get("thread_id") or req.thread_id or body["subject"].lower()
    if req.reply_to:
        letters.answered(req.reply_to)
    logger.info("event=email_send_done ms=%d reply=%s", int((time.perf_counter() - t0) * 1000), bool(req.reply_to))
    return {"status": "ok", "sent": sent}


@app.post("/api/email/send")
def email_send(req: EmailSendRequest) -> dict[str, Any]:
    """The owner pressed «Send» on the page. The assistant never comes here: its mails are drafts to confirm."""
    return _send(req)


# ─────────────────────────────────────────────────────────────────────
#  Mail dispatch (PUSH): modules subscribe, Hecate's watcher hands new mail, Iris delivers
# ─────────────────────────────────────────────────────────────────────

def _hub_call(service: str, method: str, path: str, *, body: Any = None, query: dict | None = None,
              timeout: float = 15) -> tuple[int, Any]:
    """Any service via Hub (the only door). Transport failure → ``(0, error)``, never raises."""
    try:
        resp = requests.post(
            f"{HUB_API_URL}/route/{service}/{path.lstrip('/')}",
            json={"method": method, "headers": {}, "query": {k: v for k, v in (query or {}).items() if v is not None},
                  "body": body, "timeout_seconds": timeout},
            timeout=timeout + 5)
        resp.raise_for_status()
        routed = resp.json() or {}
        return int(routed.get("status_code", 500)), routed.get("payload")
    except Exception as exc:
        logger.warning("[🔄] event=iris_hub_call_failed service=%s path=%s error=%s", service, path, exc)
        return 0, str(exc)


dispatcher = Dispatcher(_hub_call)
letters = Letters(Store(Hub(HUB_API_URL), "iris-store", name="iris"), Hub(HUB_API_URL), dispatcher.list)


class SubscriptionsRequest(BaseModel):
    owner: str
    rules: list[dict[str, Any]] = Field(default_factory=list)


class IncomingRequest(BaseModel):
    messages: list[dict[str, Any]] = Field(default_factory=list)
    source: str = "watch"


class BackfillRequest(BaseModel):
    days: int | None = None


@app.post("/api/email/subscriptions")
def email_subscribe(req: SubscriptionsRequest) -> dict[str, Any]:
    """A module declares its full rule set (``hestia_common.mail_client``); new/changed rules get a backfill."""
    try:
        return dispatcher.register(req.owner, req.rules)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.get("/api/email/subscriptions")
def email_subscriptions(owner: str | None = None) -> dict[str, Any]:
    subs = dispatcher.list(owner)
    return {"status": "ok", "count": len(subs), "subscriptions": subs}


@app.delete("/api/email/subscriptions/{owner}/{key}")
def email_unsubscribe(owner: str, key: str) -> dict[str, Any]:
    if not dispatcher.remove(owner, key):
        raise HTTPException(status_code=404, detail="subscription not found")
    return {"status": "ok"}


@app.post("/api/email/subscriptions/{owner}/{key}/backfill")
def email_backfill(owner: str, key: str, req: BackfillRequest | None = None) -> dict[str, Any]:
    """Deliver the matching mails of the last days again (the module's «check now»; Archive dedupes)."""
    return dispatcher.backfill(f"{owner}:{key}", (req or BackfillRequest()).days)


@app.post("/api/email/incoming")
def email_incoming(req: IncomingRequest):
    """New mail headers from Hecate's watcher. 503 when a matched mail could not be stored, so Hecate keeps its
    cursor and offers the batch again (Archive dedupes what was already stored)."""
    out = dispatcher.incoming(req.messages, req.source)
    matched = out.pop("matched", {})
    threading.Thread(target=_new_letters, args=(req.messages, matched), daemon=True, name="iris-letters").start()
    if not out["ok"]:
        raise HTTPException(status_code=503, detail=out)
    return out


def _new_letters(messages: list[dict], matched: dict[str, str]) -> None:
    try:
        letters.store.refresh()
        if letters.take(messages, matched):
            letters.sort()
    except StoreUnavailable as exc:                  # the next look at the mailbox takes them
        logger.warning("[🔄] event=letters_take_failed count=%d error=%s", len(messages), exc)


# ── the owner's mail: who waits, groups, one mail, answers (letters.py) ───────────────────────────────
@app.exception_handler(StoreUnavailable)
def _store_down(_req, exc: StoreUnavailable):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=503, content={"detail": tr("Not available right now, try again")})


@app.exception_handler(requests.RequestException)
def _hub_down(_req, exc: requests.RequestException):
    from fastapi.responses import JSONResponse
    logger.warning("[🔄] event=iris_hub_unreachable error=%s", exc)
    return JSONResponse(status_code=503, content={"detail": tr("Not available right now, try again")})


@app.exception_handler(HubError)
def _hub_error(_req, exc: HubError):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=exc.status if exc.status in (404, 422) else 503, content={"detail": tr("I can't read this email right now")})


@app.get("/api/email/today")
def email_today() -> dict[str, Any]:
    """The «Email» page. It answers at once with what is known and looks at the mailbox in the background."""
    out = letters.today()
    stale = time.monotonic() - letters._last >= 300 or not letters.synced_at
    if stale:
        threading.Thread(target=letters.sync, daemon=True, name="iris-letters-sync").start()
    return {**out, "looking": stale}


@app.get("/api/email/count")
def email_count() -> dict[str, int]:
    letters.store.refresh()
    return {"waiting": len(letters.waiting())}


@app.get("/api/email/waiting")
def email_waiting() -> dict[str, Any]:
    """The same for the assistant and Telegram, short."""
    if not letters.synced_at:
        letters.sync()
    d = letters.today()
    if d["problem"] == "not_linked":
        return {"status": "error", "error": tr("I can't read the mailbox: check in Connections that Google is linked")}
    if d["problem"] and not d["arrived"]:
        return {"status": "error", "error": tr("Email not reachable right now")}
    rows = d["waiting"]
    return {"status": "ok", "waiting": [{k: x[k] for k in ("id", "who", "address", "subject", "line", "at")} for x in rows],
            "since_yesterday": [{"group": g["label"], "count": len(g["items"]), "done": g["done"]} for g in d["groups"]],
            "display": display(tr("Who waits for an answer"), items=[item(x["who"], [x["line"] or x["subject"]]) for x in rows[:10]],
                               lines=[f"{g['label']}: {len(g['items'])}" + (f", {g['done']}" if g["done"] else "") for g in d["groups"]]
                               if rows else [tr("Nobody waits for you.")],
                               actions=[action(tr("Answer {0}", x["who"][:24]), "email_answer", {"id": x["id"]}) for x in rows[:4]])}


@app.get("/api/email/letters/{id}")
def email_letter(id: str) -> dict[str, Any]:
    return letters.open(id)


class HelpRequest(BaseModel):
    wish: str = ""


@app.post("/api/email/letters/{id}/help")
def email_letter_help(id: str, req: HelpRequest | None = None) -> dict[str, Any]:
    """What they want, and answers to choose from; ``wish`` = what the owner wants to say."""
    try:
        return letters.help(id, (req or HelpRequest()).wish)
    except (ValueError, KeyError) as exc:
        logger.warning("[🔄] event=reply_not_prepared id=%s error=%s", id, exc)
        raise HTTPException(status_code=503, detail=tr("I couldn't prepare an answer, write it yourself"))


class DoneRequest(BaseModel):
    id: str
    done: bool = True


@app.post("/api/email/letters/done")
def email_letter_done(req: DoneRequest) -> dict[str, Any]:
    try:
        return letters.settle(req.id, req.done)
    except KeyError:
        raise HTTPException(status_code=404, detail=tr("I don't find this email"))


class DraftRequest(BaseModel):
    to: str
    subject: str = ""
    body: str


class AnswerRequest(BaseModel):
    id: str
    text: str = ""


def _to_confirm(d: dict, in_chat: bool) -> dict[str, Any]:
    """The owner reads the mail and presses Send: in the chat that wrote it, or with a notice (Telegram's own menu)."""
    actions = [{"id": "send", "label": tr("Send"), "text": "✅ " + tr("Send"), "style": "primary", "service": "iris", "method": "POST",
                "path": f"/api/email/drafts/{d['id']}/send", "body": {}},
               {"id": "drop", "label": tr("Leave it"), "text": "❌ " + tr("Leave it"), "style": "danger", "service": "iris", "method": "POST",
                "path": f"/api/email/drafts/{d['id']}/drop", "body": {}}]
    text = tr("To: {0}\nSubject: {1}\n\n{2}", d["to"], d["subject"], d["body"])
    out = {"status": "waiting", "note": "Not sent: the owner confirms with a button.", "to": d["to"], "subject": d["subject"]}
    if in_chat:
        return out | {"confirm": {"question_id": f"iris:{d['id']}", "header": tr("Shall I send it?"), "prompt": text,
                                  "options": [{"label": a["label"], "value": a["id"]} for a in actions],
                                  "actions": {a["id"]: {k: a[k] for k in ("service", "method", "path", "body")} for a in actions}}}
    letters.hub.notify({"event_type": "service.action_required", "domain": "email", "entity_id": f"iris.draft:{d['id']}",
                        "payload": {"kind": "email.draft", "service": "iris", "source": "iris", "_source": "iris", "domain": "email",
                                    "_title": tr("Shall I send it?"), "_message": text, "_actions": actions, "target": "owner",
                                    "dedupe_key": f"iris.draft:{d['id']}"}})
    return out


@app.post("/api/email/drafts")
def email_draft(req: DraftRequest, x_session_id: str = Header(default="")) -> dict[str, Any]:
    if "@" not in req.to:
        raise HTTPException(status_code=422, detail=tr("Who is it for? I need an email address."))
    return _to_confirm(letters.draft(req.to.strip(), req.subject.strip(), req.body.strip()), bool(x_session_id))


@app.post("/api/email/drafts/answer")
def email_draft_answer(req: AnswerRequest, x_session_id: str = Header(default="")) -> dict[str, Any]:
    text = req.text.strip()
    if not text:
        text = next((r["text"] for r in email_letter_help(req.id)["replies"]), "")
        if not text:
            raise HTTPException(status_code=503, detail=tr("I couldn't prepare an answer, write it yourself"))
    to = letters.target(req.id)
    return _to_confirm(letters.draft(to["to"], to["subject"], text, req.id), bool(x_session_id))


@app.post("/api/email/drafts/{id}/send")
def email_draft_send(id: str) -> dict[str, Any]:
    """«Send» on a confirmation. Closed before leaving: pressing twice never sends twice."""
    try:
        d = letters.close_draft(id, "sent")
    except KeyError:
        raise HTTPException(status_code=409, detail=tr("This email was already handled"))
    try:
        _send(EmailSendRequest(to=d["to"], subject=d["subject"], body=d["body"], reply_to=d.get("reply_to") or ""))
    except Exception:
        letters.store.upsert("draft", id, {**{k: v for k, v in d.items() if k != "id"}, "status": "waiting"})
        raise
    return {"status": "ok", "message": tr("Sent to {0}.", d["to"])}


@app.post("/api/email/drafts/{id}/drop")
def email_draft_drop(id: str) -> dict[str, Any]:
    try:
        letters.close_draft(id, "dropped")
    except KeyError:
        raise HTTPException(status_code=409, detail=tr("This email was already handled"))
    return {"status": "ok", "message": tr("All right, I don't send it.")}


@app.get("/api/email/box")
def email_box(box: str = "all", q: str = "", limit: int = Query(default=40, ge=1, le=120)) -> dict[str, Any]:
    """The whole mailbox or the sent mail, newest first; ``q`` = words, a name."""
    where = "in:sent" if box == "sent" else "-in:sent -in:drafts -in:spam -in:trash"
    data = _hecate("GET", "api/gateway/email/messages", query={"q": f"{q} {where}".strip(), "limit": limit, "light": "true"}, timeout=60)
    if data.get("status") == "error":
        return {"items": [], "problem": "not_linked" if data.get("action_required") else "offline"}
    items = []
    for m in data.get("messages") or []:
        who, address = person(m.get("to" if box == "sent" else "from") or "")
        items.append({"id": m["id"], "who": who, "address": address, "subject": m.get("subject"), "words": str(m.get("snippet") or "")[:240],
                      "at": m.get("created_at"), "unread": "UNREAD" in (m.get("labels") or [])})
    return {"items": items, "problem": "", "more": len(items) >= limit}


@app.get("/api/email/dispatch")
def email_dispatch_status(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    """Everything the «Email» page shows: subscriptions, last deliveries, counters, the watcher in Hecate."""
    watch_status, watch = _hub_call("hecate", "GET", "api/gateway/mail/watch", timeout=8)
    return {"status": "ok", "subscriptions": dispatcher.list(), "deliveries": list(dispatcher.log)[:limit],
            "stats": dispatcher.stats,
            "watcher": watch if watch_status and watch_status < 400 and isinstance(watch, dict) else None}


@app.post("/api/email/check")
def email_check_now() -> dict[str, Any]:
    """«Check now»: ask Hecate's watcher for one check (same as the agenda job)."""
    status, payload = _hub_call("hecate", "POST", "api/gateway/mail/watch/run", body={"trigger": "webui"},
                                timeout=100)
    if not status or status >= 400:
        raise HTTPException(status_code=503, detail=tr("Email not reachable right now"))
    return payload if isinstance(payload, dict) else {"status": "ok"}


@app.get("/api/email/threads/{thread_id}")
def email_thread(thread_id: str) -> dict[str, Any]:
    """Thread = messages sharing the normalized subject (provider-agnostic)."""
    rows = _hecate("GET", "api/gateway/email/messages",
                   query={"q": f'SUBJECT "{thread_id}"', "limit": 100}).get("messages") or []
    rows = [r for r in rows if r.get("thread_id") == thread_id] or rows
    if not rows:
        raise HTTPException(status_code=404, detail=f"thread '{thread_id}' not found")
    rows = sorted(rows, key=lambda row: row.get("created_at") or "")
    return {"status": "ok", "thread_id": thread_id, "count": len(rows), "messages": rows}


@app.post("/api/module/maintenance/reconcile", response_model=ModuleMaintenanceResponse)
def module_maintenance_reconcile(req: ModuleMaintenanceRequest) -> ModuleMaintenanceResponse:
    task_id = str(req.task_id or uuid4())
    action = str(req.requested_action or "reconcile_email").strip().lower()

    try:
        provider = _hecate("GET", "api/gateway/mail/status", timeout=10)
    except HTTPException as exc:
        provider = {"configured": False, "error": str(exc.detail)}

    if req.dry_run:
        return ModuleMaintenanceResponse(
            status="ok",
            service="iris",
            dry_run=True,
            task_id=task_id,
            executed_at=datetime.now(timezone.utc),
            retriable=True,
            summary="Iris maintenance dry-run accepted: no state mutations executed.",
            mutation_count=0,
            details={
                "requested_action": action,
                "mail_provider": provider,
                "note": "Set dry_run=false to execute reconcile pass.",
            },
        )

    return ModuleMaintenanceResponse(
        status="ok",
        service="iris",
        dry_run=False,
        task_id=task_id,
        executed_at=datetime.now(timezone.utc),
        retriable=True,
        summary="Iris maintenance reconcile executed: mail provider checked via Hecate.",
        mutation_count=0,
        details={
            "requested_action": action,
            "mail_provider": provider,
        },
    )


@app.post("/api/maintenance/reconcile", response_model=ModuleMaintenanceResponse)
def maintenance_reconcile_alias(req: ModuleMaintenanceRequest) -> ModuleMaintenanceResponse:
    return module_maintenance_reconcile(req)
