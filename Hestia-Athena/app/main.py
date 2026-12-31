import os
import threading
from typing import Any

from fastapi import Body, FastAPI, HTTPException

from .core.runtime import AthenaRuntime
from .core.schemas import CommitmentResolveRequest, TriggerRequest
from .core.service_contract import HestiaServiceBase, ServiceDescriptor
from .core.shared_imports import import_shared_symbol
from .core.athena_settings import settings as athena_settings
from hestia_common.web_origin import accept_home_pages
from hestia_common import input_errors
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

setup_service_logging = import_shared_symbol(
    "hestia_common.logging_utils", "setup_service_logging"
)
create_log_control_router = import_shared_symbol(
    "hestia_common.logging_utils", "create_log_control_router"
)
logger, log_buffer = setup_service_logging("hestia_athena")
plugin_client = import_shared_symbol("hestia_common.plugin_client", "PluginClient")
llm_usecase = import_shared_symbol("hestia_common.oracle_usecases", "usecase")
llm_capabilities = import_shared_symbol("hestia_common.oracle_usecases", "capabilities")

# What Athena asks Oracle for (chains chosen by the owner in the page Models). All of it is work done on her own, so it takes
# the list of the background: on «strong» it used up, every day, the best free model the owner talks with (2026-12-31).
LLM_USECASES = [
    llm_usecase("athena.strategy", "Thoughts · strategy and memory", chain="fast",
                help="The assistant's reasoning (proposals, putting the memories in order)."),
    llm_usecase("athena.review", "Thoughts · answer review", chain="fast",
                help="Rates the quality of the assistant's answers."),
    llm_usecase("athena.recap", "Thoughts · daily recap", chain="fast",
                help="Writes the evening or morning recap from the facts of the areas (training, expenses, agenda…)."),
    llm_usecase("athena.today", "Thoughts · sentence of the day", chain="fast",
                help="Writes the sentence at the top of «Today» from the facts of the day; only when the day changes."),
    llm_usecase("athena.reflection", "Thoughts · reflection on your life", chain="fast",
                help="Reads the signals of the areas and the links across weeks and writes the observations of the evening recap."),
]
plugin_on_device = import_shared_symbol("hestia_common.plugin_client", "on_device")
plugin_page = import_shared_symbol("hestia_common.plugin_client", "page")
plugin_widget = import_shared_symbol("hestia_common.plugin_client", "widget")
plugin_quick_action = import_shared_symbol("hestia_common.plugin_client", "quick_action")


class AthenaService(HestiaServiceBase):
    def build_capabilities(self) -> dict[str, Any]:
        return {
            "when_to_use": "the owner's day as a whole and the evening recap; the assistant's own diary, thoughts and "
                           "commitments; what it learned about them, cleaning up the memory",
            "mcp_endpoint": f"{SERVICE_BASE_URL.rstrip('/')}/mcp",
            "manual": "day_view = the owner's day; recap_today = recap of the day; athena_diary = what the assistant did "
                      "and why; memory_learning/memory_review = what it knows about them. athena_thinking/athena_signals read observations; athena_commitments lists what the assistant "
                      "promised, athena_commitment_resolve closes one.",
            "title": "Thoughts",
            "focus_brief_loop": True,
            "relevance_gate_fields": [
                "urgency",
                "usefulness",
                "novelty",
                "interruption_cost",
                "confidence",
            ],
            "retrospective_inputs": [
                "recent_outcomes",
                "repeated_failures",
                "unresolved_commitments",
            ],
            "observation_sources": [
                "hub_registry",
                "argus_health",
                "archive_entities",
                "self_state",
            ],
            "thinking_modules": [
                "observer",
                "strategist",
                "reflection",
            ],
            "event_emit_endpoint": "/api/events/ingest",
            "oracle_hint_route": "/api/athena/hints",
            "status_endpoint": "/api/athena/status",
            "manual_trigger_endpoint": "/api/athena/trigger",
            "commitments_endpoint": "/api/athena/commitments",
            "thinking_endpoint": "/api/athena/thinking",
            "thinking_summary_endpoint": "/api/athena/thinking/summary",
            "think_now_endpoint": "/api/athena/think",
            "observation_endpoint": "/api/athena/observation",
            "recap_compose_endpoint": "/api/athena/recap",
            "signals_endpoint": "/api/athena/signals",
            # Athena's own piece of the daily recap («Keep an eye on»), discovered like any module's.
            "recap_endpoint": "/api/module/recap",
            **ui.capabilities(SERVICE_BASE_URL),
            **llm_capabilities(LLM_USECASES),
        }


_HUB_KEEPALIVE_SECONDS = max(60, int(os.getenv("HUB_KEEPALIVE_SECONDS", "60")))
_hub_keepalive_stop = threading.Event()
_hub_keepalive_thread: threading.Thread | None = None


def _register_on_hub() -> None:
    try:
        service.register_to_hub(timeout_seconds=4)
        logger.info(
            "event=registered_hub_name_base_url Registered on Hub | name=%s base_url=%s",
            SERVICE_NAME,
            SERVICE_BASE_URL,
        )
    except Exception as error:
        logger.warning(
            "event=hub_registration_failed_non_fatal Hub registration failed (non-fatal): %s",
            error,
        )


def _hub_keepalive_loop() -> None:
    while not _hub_keepalive_stop.wait(_HUB_KEEPALIVE_SECONDS):
        _register_on_hub()


def _start_hub_keepalive() -> None:
    global _hub_keepalive_thread
    if _hub_keepalive_thread and _hub_keepalive_thread.is_alive():
        return
    _hub_keepalive_stop.clear()
    _hub_keepalive_thread = threading.Thread(
        target=_hub_keepalive_loop,
        daemon=True,
        name="athena-hub-keepalive",
    )
    _hub_keepalive_thread.start()


def _stop_hub_keepalive() -> None:
    _hub_keepalive_stop.set()


SERVICE_NAME = os.getenv("SERVICE_NAME", "athena")
SERVICE_BASE_URL = os.getenv("SERVICE_BASE_URL", "http://hestia_athena:19009")
SERVICE_VERSION = os.getenv("SERVICE_VERSION", "1.0.0")
SERVICE_TYPE = os.getenv("SERVICE_TYPE", "core")
SERVICE_TAGS = [
    tag.strip().lower()
    for tag in os.getenv("SERVICE_TAGS", SERVICE_TYPE).split(",")
    if tag.strip()
]
SERVICE_TOPOLOGY_TAGS = [
    tag.strip().lower()
    for tag in os.getenv(
        "SERVICE_TOPOLOGY_TAGS",
        "layer:cognition,domain:strategy,status:beta",
    ).split(",")
    if tag.strip()
]

service = AthenaService(
    ServiceDescriptor(
        name=SERVICE_NAME,
        base_url=SERVICE_BASE_URL,
        service_type=SERVICE_TYPE,
        service_version=SERVICE_VERSION,
        tags=SERVICE_TAGS,
        topology_tags=SERVICE_TOPOLOGY_TAGS,
    )
)
runtime = AthenaRuntime()

# ── WebUI plugin (core module, System section): Thoughts ────────────────────
# Inside view (SPEC docs/work/2026-10-18-core-modules-and-external-mcp §A2): every cycle observe → think → gate → act.
UI_DIST = os.getenv("ATHENA_UI_DIST", "/ui/dist")   # outside /code/app: the compose dev mount must not hide it
API = "/api/athena"
ui = plugin_client("athena", title="Thoughts", icon="zap", color="amber", kind="core", dist=UI_DIST,
                   description="What {assistant} thinks on {g:her|his} own: observes, proposes, filters with the score, acts.",
                   version=SERVICE_VERSION)
ui.webui(
    offline=plugin_on_device(ready=[
        "/api/athena/today"], paths=["/api/athena/today"], hide=["headline"], writes=[f"POST {API}/day/skip"]),
    entry="athena.js", api_prefix=f"{API}/",
    pages=[plugin_page("diary", "Diary", element="athena-diary", icon="note", order=100, place="assistant",
                       help="What the assistant did, told you, learned and noticed, day by day, with the reason. Her questions wait on top: you answer there."),
           plugin_page("known", "What I know about you", element="athena-known", icon="bookmark", order=101, place="assistant",
                       help="Everything the assistant remembers about you, by area: correct it, remove it, add something. On top what she is not sure of."),
           plugin_page("noticed", "What I noticed", element="athena-noticed", icon="eye", order=102, place="assistant",
                       help="What the assistant noticed in your weeks: habits, things that move together, what is worth a look."),
           plugin_page("recap", "Recap", element="athena-recaps", icon="note", order=132, parent="diary",
                       help="Daily recaps: the text you received and, below, the facts of each area it was written from. The time moves in the calendar."),
           plugin_page("learned", "What I learned", element="athena-learning", icon="memory", order=133, parent="known",
                       help="Everything the assistant learned, changed or let go about your memory, with your own sentence it comes from. «Undo» removes it; «Review what you know about me» proposes to fix duplicates and contradictions."),
           plugin_page("thoughts", "Thoughts", element="athena-thoughts", icon="zap", order=130, place="system",
                       help="Every Athena cycle, in two tracks: Life (signals of the areas, links across weeks, observations for the recap) and System ({assistant}'s health). What it observed, the score (5 factors) and what it did or discarded, with the reason. «Think now» for a cycle right away. In System also the evidence it is collecting before proposing; in «Writes to you» when and why she writes to you first."),
           plugin_page("signals", "Signals", element="athena-signals", icon="pulse", order=131, parent="thoughts",
                       help="The short signals each area publishes about its data and the weekly numbers the reflection compares. The observations they produce arrive in the evening recap.")],
    widgets=[plugin_widget("latest", "Latest thought", element="athena-last-widget", sizes=["m", "l"], auto=True,
                           open_page="thoughts", icon="zap", help="Athena's latest cycle and what came out of it.")],
    quick_actions=[plugin_quick_action("pensa", "Think now", "POST", f"{API}/think", icon="zap",
                                       group="System"),
                   plugin_quick_action("recap", "Recap now", "POST", f"{API}/recap/now", icon="note",
                                       group="System")],
)

app = FastAPI(title="Hestia Athena", version=SERVICE_VERSION)
input_errors.accept(app)   # a wrong date or number from the caller = 422, never a crash
accept_home_pages(app)   # scripts of other sites open in the same browser are refused
from .core import memory_api  # noqa: E402 — learning log, memory review, docs check (Cindy 8, 18, 29)
app.include_router(memory_api.router)


@app.exception_handler(memory_api.StoreDown)
async def _memory_store_down(_request, exc):
    from fastapi.responses import JSONResponse
    from hestia_common.i18n import t as tr
    logger.warning("[🔄] event=athena_memory_store_down error=%s", exc)
    return JSONResponse(status_code=502, content={"detail": tr("Memory not reachable")})

from .core.diary import Diary, build_router as diary_router, telegram_card as diary_card  # noqa: E402
diary = Diary(runtime, memory_api.learning)
app.include_router(diary_router(diary))
app.include_router(ui.router())


@app.on_event("startup")
def startup() -> None:
    logger.info(
        "event=service_startup service=%s version=%s",
        SERVICE_NAME,
        SERVICE_VERSION,
    )
    _register_on_hub()
    _start_hub_keepalive()
    athena_settings.start()
    runtime.start()


@app.on_event("shutdown")
def shutdown() -> None:
    logger.info("event=service_shutdown service=%s", SERVICE_NAME)
    runtime.stop()
    _stop_hub_keepalive()


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": SERVICE_NAME,
        "version": SERVICE_VERSION,
        "service_type": service.descriptor.service_type,
        "tags": service.descriptor.tags,
    }


@app.get("/api/logs")
def get_logs(limit: int = 200, level: str | None = None, contains: str | None = None):
    rows = log_buffer.query(limit=limit, level=level, contains=contains)
    return {
        "service": "hestia_athena",
        "count": len(rows),
        "logs": rows,
    }


@app.get("/api/athena/status")
def athena_status() -> dict[str, Any]:
    return {"status": "ok", "runtime": runtime.status()}


@app.post("/api/athena/trigger")
def athena_trigger(request: TriggerRequest) -> dict[str, Any]:
    return runtime.trigger(request)


@app.get("/api/athena/tasks")
def athena_tasks(
    limit: int = 100,
    task_type: str | None = None,
    lifecycle_state: str | None = None,
) -> dict[str, Any]:
    rows = runtime.list_tasks(
        limit=limit,
        task_type=task_type,
        lifecycle_state=lifecycle_state,
    )
    return {
        "status": "ok",
        "count": len(rows),
        "tasks": rows,
    }


@app.get("/api/athena/tasks/{task_id}")
def athena_task(task_id: str) -> dict[str, Any]:
    row = runtime.get_task(task_id)
    if not row:
        raise HTTPException(
            status_code=404, detail=f"task '{task_id}' not found")
    return {
        "status": "ok",
        "task": row,
    }


@app.get("/api/athena/commitments")
def athena_commitments(
    limit: int = 100,
    include_resolved: bool = False,
) -> dict[str, Any]:
    rows = runtime.list_commitments(
        limit=limit,
        include_resolved=include_resolved,
    )
    return {
        "status": "ok",
        "count": len(rows),
        "commitments": rows,
    }


@app.post("/api/athena/commitments/{brief_id}/resolve")
def resolve_athena_commitment(brief_id: str, request: CommitmentResolveRequest) -> dict[str, Any]:
    row = runtime.resolve_commitment(
        brief_id=brief_id,
        status=request.status,
        note=request.note,
    )
    if not row:
        raise HTTPException(
            status_code=404, detail=tr("This one is no longer open."))
    return {
        "status": "ok",
        "commitment": row,
    }


@app.get("/api/athena/thinking")
def athena_thinking(
    limit: int = 20,
) -> dict[str, Any]:
    """Return recent thinking records — observation → candidates → decisions.

    Each record shows what Athena observed, what it considered doing,
    and what it actually emitted. This is the audit trail for proactive
    cognition that a client can display to show "what Athena is thinking."
    """
    rows = runtime.list_thinking_records(limit=limit)
    return {
        "status": "ok",
        "count": len(rows),
        "thinking": rows,
    }


@app.get("/api/athena/thinking/summary")
def athena_thinking_summary(limit: int = 10, track: str | None = None) -> dict[str, Any]:
    """Compact cycles (newest first) for the Thoughts page and the MCP tool ``athena_thinking``: observation
    counts, every candidate with its 5 gate factors, score, accepted/discarded and why, and the outcome.
    ``track`` = ``life`` | ``system`` (both when omitted)."""
    return runtime.thinking_summary(limit=limit, track=track or None)


@app.post("/api/athena/think")
def athena_think_now(track: str = "system") -> dict[str, Any]:
    """«Pensa ora»: start one full thinking cycle now (background; past the idle gate and the agenda window).
    ``track`` = ``system`` (default) or ``life``. ``started`` or ``busy`` (a cycle is already running); the
    record appears in /api/athena/thinking."""
    if track == "talk":       # «Write to me now»: she writes first now (docs/work/2026-11-12-identity-and-proactivity)
        return runtime.talk_now()
    if track not in ("system", "life"):
        raise HTTPException(status_code=422, detail="track: system | life | talk")
    return runtime.think_now(track=track)


@app.get("/api/athena/talk")
def athena_talk(days: int = 7) -> dict[str, Any]:
    """What she wrote first in the last days (newest first), with the reasons and the drive she had and whether
    the owner answered; ``state`` = her drive to write now against the bar of ``athena.talk.eagerness``."""
    from .core.talk import shown
    rows = runtime.talk.recent(days=max(1, min(int(days), 30)))
    try:
        full = runtime.talk.weigh()
        # For the owner: no hidden text (the lines for the model stay inside Athena).
        state = {k: full.get(k) for k in ("drive", "bar", "wants", "idle_seconds", "known_days", "unanswered")}
        state["reasons"] = [shown(r) for r in full.get("reasons") or []]
    except Exception as exc:  # noqa: BLE001 - the list is still useful without the state
        logger.warning("[🔄] event=talk_state_failed error=%s fallback=no_state", exc)
        state = None
    items = [{**{k: r.get(k) for k in ("id", "day", "at", "text", "trigger", "drive", "answered")},
              "reasons": [shown(x) for x in r.get("reasons") or []]} for r in rows]
    return {"items": items, "state": state}


@app.get("/api/athena/evidence")
def athena_evidence() -> dict[str, Any]:
    """First observe, then propose (docs/work/2026-11-13-observe-first-then-propose): the findings she is still
    collecting proof for, the days she has been observing and what she needs before proposing."""
    from .core import athena_settings as AS
    return {"known_days": runtime.evidence.known_days(),
            "min_days": AS.get_int(AS.EVIDENCE_MIN_DAYS), "seen_days": AS.get_int(AS.EVIDENCE_SEEN_DAYS),
            "window_days": AS.get_int(AS.EVIDENCE_WINDOW_DAYS), "items": runtime.evidence.list()}


@app.get("/api/athena/signals")
def athena_signals(domain: str | None = None, limit: int = 50, weeks: int = 12) -> dict[str, Any]:
    """What the reflection reads: active signals of the modules (worst first), the weekly series, the links found
    and the observations of the last 14 days (page Signals, MCP ``athena_signals``)."""
    from .core.reflection import correlate
    from .core import athena_settings as AS
    try:
        signals = runtime.reflection.reader.signals(domain=domain)
        series = runtime.reflection.reader.series(weeks=max(4, min(int(weeks), 52)))
    except Exception as exc:
        logger.warning("[🔄] event=athena_signals_read_failed error=%s fallback=503", exc)
        raise HTTPException(status_code=503, detail=tr("signals not available"))
    if domain:
        series = {k: v for k, v in series.items() if v.get("domain") == domain}
    links = correlate(series, min_weeks=AS.get_int(AS.REFLECTION_MIN_WEEKS),
                      min_r=AS.get_float(AS.REFLECTION_MIN_CORRELATION))
    observations = runtime.reflection.observations(since_days=14)
    observations.sort(key=lambda o: str(o.get("at") or ""), reverse=True)
    return {"status": "ok", "signals": signals[:max(1, min(int(limit), 200))], "series": series,
            "links": links[:10], "observations": observations[:20]}


@app.get("/api/module/recap")
def module_recap(day: str | None = None, next: str | None = None) -> dict[str, Any]:  # noqa: A002 — contract name
    """Athena's piece of the daily recap (contract docs/work/2026-10-20-daily-recap §3.2): the life
    observations of ``day`` under «Keep an eye on», or ``{empty: true}``. Deterministic, no model call."""
    from .core.reflection import local_day
    return runtime.reflection.recap_piece(day or local_day())


@app.get("/api/athena/observation")
def athena_observation() -> dict[str, Any]:
    """Return the most recent observation snapshot.

    Shows live system state as last seen by Athena: registered services,
    unhealthy services, domain entity summaries, and self-state.
    """
    snapshot = runtime._observe()
    return {
        "status": "ok",
        "observation": snapshot.model_dump(),
    }


# ── Daily recap (docs/work/2026-10-20-daily-recap) ─────────────────────
@app.post("/api/athena/recap")
def athena_recap(body: dict = Body(default={})) -> dict[str, Any]:
    """Compose the recap (agenda job, template, quick action). ``deliver`` false = return the text only."""
    moment = str((body or {}).get("moment") or "evening")
    day = str((body or {}).get("day") or "").strip() or None
    try:
        return runtime.recap.compose(moment=moment, day=day, deliver=bool((body or {}).get("deliver", True)),
                                     trigger=str((body or {}).get("trigger") or "manual"))
    except ValueError:
        raise HTTPException(status_code=400, detail="day must be YYYY-MM-DD")


@app.post("/api/athena/recap/now")
def athena_recap_now() -> dict[str, Any]:
    """Quick action «Recap now»: evening recap now, delivered like the scheduled one."""
    out = runtime.recap.compose(moment="evening", trigger="quick")
    label = (tr("Nothing to tell today") if out.get("status") == "empty"
             else tr("Recap sent") if out.get("delivered") else tr("Recap ready (late delivery)"))
    return {**out, "label": label}


@app.get("/api/athena/recaps")
def athena_recaps(limit: int = 20) -> dict[str, Any]:
    rows = runtime.recap.history(limit)
    return {"count": len(rows), "recaps": rows}


# ── «Today» (docs/work/2026-12-22-today-page) ─────────────────────────
@app.get("/api/athena/today")
def athena_today() -> dict[str, Any]:
    """The day on one page: times, what has none, what is done, what the assistant did, the sentence on top."""
    return runtime.today.view()


@app.post("/api/athena/today/headline")
def athena_today_headline() -> dict[str, Any]:
    """The assistant's own sentence; written by the model only when the day changed (else the kept one)."""
    return runtime.today.write()


@app.post("/api/athena/today/prepare")
def athena_today_prepare() -> dict[str, Any]:
    """Agenda job ``athena.today.prepare``: the day and its sentence are ready before he opens them. Silent."""
    return runtime.today.prepare()


@app.post("/api/athena/day/{what}")
def athena_day_step(what: str, body: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """``do`` · ``undo`` · ``skip`` a step of the path (``id``, ``day`` = the day it was tapped); answers the day as it is afterwards."""
    if what not in ("do", "undo", "skip"):
        raise HTTPException(status_code=404, detail="unknown step action")
    out = runtime.today.act(what, str(body.get("id") or ""), str(body.get("day") or ""))
    if out.get("error"):
        raise HTTPException(status_code=409, detail=out["error"])
    return out


def _day_step_handler(step: str = "", what: str = "do", **_kw) -> dict:
    """Chat and Telegram: «I'm skipping the gym today», «face done»."""
    out = runtime.today.act(what if what in ("do", "undo", "skip") else "do", step)
    view = out.pop("day", None)
    if out.get("open"):
        out["next"] = "not done: ask what he did and save it with the tool of that area"
    if view:
        from .core.path import when as path_when
        from .core.today import telegram_card
        out["display"] = telegram_card(view)
        out["left"] = [f"{path_when(i)} {i['title']}" for i in view["timeline"] if i.get("state") in ("next", "later")][:8]
    return out


def _day_view_handler(**_kw) -> dict:
    """«Today» on Telegram: the sentence already written, or the fixed one while the model writes the next."""
    from .core.today import telegram_card
    view = runtime.today.view()
    if not view["headline"]["written"]:
        threading.Thread(target=runtime.today.write, name="athena-today", daemon=True).start()
    waiting = 0
    try:
        status, inbox = runtime.recap._route("hermes", "GET", "api/notifications",
                                             query={"filter": "pending", "client": "telegram"}, timeout=4)
        if status < 400:                                  # the same notice sent again is one thing to do
            waiting = len({(n.get("source"), n.get("title"), n.get("message")) for n in (inbox or {}).get("items") or []})
    except Exception as exc:  # noqa: BLE001
        logger.warning("[🔄] event=today_waiting_failed error=%s fallback=without", exc)
    view.pop("key", None)
    return {**view, "waiting": waiting, "display": telegram_card(view, waiting)}


def _diary_handler(day: str = "", **_kw) -> dict:
    """«What did you do today» in chat and on Telegram."""
    from datetime import date as _date
    try:
        out = diary.day(_date.fromisoformat(day) if day else None)
    except ValueError:
        return {"status": "error", "detail": "day must be YYYY-MM-DD"}
    return {**out, "display": diary_card(out)}


def _recap_today_handler(moment: str = "", **_kw) -> dict:
    """Chat «give me the recap»: before 14:00 the morning view (yesterday + today), then the evening one."""
    from datetime import datetime as _dt
    moment = moment if moment in {"evening", "morning"} else ("morning" if _dt.now().hour < 14 else "evening")
    out = runtime.recap.compose(moment=moment, deliver=False, trigger="chat")
    if out.get("status") == "empty":
        return {"status": "empty", "text": tr("Nothing to tell: no area recorded anything.")}
    return {"status": "ok", "moment": moment, "day": out.get("day"), "text": out.get("text")}


# ── MCP tools ──────────────────────────────────────────────────────────────────
try:
    from hestia_common.mcp_helpers import MCPTool, create_mcp_router
    from .core.auditor import ConversationAuditor

    _ATHENA_HUB_URL = os.getenv(
        "HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")

    def _athena_audit_handler(
        session_id: str = "",
        limit: int = 0,
    ) -> dict:
        """Run a quality audit on recent conversation turns."""
        auditor = ConversationAuditor(_ATHENA_HUB_URL)
        result = auditor.audit_session(
            session_id=str(session_id or "").strip(),
            limit=int(limit) if limit else None,   # None → setting athena.audit.max_turns
        )
        return result

    _athena_mcp_tools = [
        MCPTool(
            name="day_view",
            description=("The owner's day as facts: calendar, reminders and planned training or care in time order with "
                         "their state (done, next, later), what has no time, what the assistant did by itself, how many "
                         "notices wait for an answer. For «what do I have today», «how is my day»."),
            parameters={"type": "object", "properties": {}},
            handler=_day_view_handler,
            title="Your day",
            method="POST",
            path="/api/athena/today/card",
            read_only=True,
            clients=["telegram", "ui", "external"],
            response_mode="oracle_natural",
            response_prompt="What is next and what is left of the day, in time order, short.",
            telegram_visible=True,
            telegram_group="day",
            telegram={"section": "Recap", "primary": 1, "label": "Your day"}),
        MCPTool(
            name="day_step",
            description=("One step of the owner's day (from day_view: face, get dressed, training, a meal, a supplement): what=do "
                         "marks it done, skip = not today (the day is put together again without it), undo takes it back. "
                         "step = its name or the owner's words. For «today I skip the gym», «face done»."),
            parameters={"type": "object", "properties": {
                "step": {"type": "string"}, "what": {"type": "string", "enum": ["do", "skip", "undo"]}}, "required": ["step"]},
            handler=_day_step_handler,
            title="Step of the day",
            method="POST",
            path="/api/athena/day/step/card",
            clients=["telegram", "ui"],
            telegram_visible=True,
            telegram_group="day",
            telegram={"section": "Recap", "label": "Step of the day"}),
        MCPTool(
            name="athena_diary",
            description=("The assistant's own diary of a day: what it did by itself and why, what it told the owner, learned "
                         "and noticed, the questions still waiting. For «what did you do today», «why did you do that»."),
            parameters={"type": "object", "properties": {"day": {"type": "string", "description": "YYYY-MM-DD (empty = today)"}}},
            handler=_diary_handler,
            title="Your diary",
            method="POST",
            path="/api/athena/diary/card",
            read_only=True,
            clients=["telegram", "ui", "external"],
            response_mode="oracle_natural",
            response_prompt="In first person: what waits for an answer first, then what was done and why. Short.",
            telegram_visible=True,
            telegram_group="day",
            telegram={"section": "Recap", "primary": 2, "label": "What you did"}),
        MCPTool(
            name="recap_today",
            description=(("Recap of the day: how it went (training, routines, expenses, agenda, open notifications…) and "
                          "what comes next. 'moment': evening = today + tomorrow, morning = yesterday + today (default by "
                          "the hour). Returns the ready text.")),
            parameters={"type": "object", "properties": {
                "moment": {"type": "string", "enum": ["evening", "morning"],
                            "description": "evening = today and tomorrow; morning = yesterday and today"}}},
            handler=_recap_today_handler,
            title="Daily recap",
            method="POST",
            path="/api/athena/recap/today",
            read_only=True,
            clients=["telegram", "ui", "external"],
            response_mode="direct",
            telegram_visible=True,
            telegram_group="day",
                telegram={"section": "Recap", "primary": 3, "label": "Recap"}),
        # Inside view, also for external AIs (SPEC docs/work/2026-10-18-core-modules-and-external-mcp §B4): read only.
        MCPTool(
            name="athena_thinking",
            description=(
                ("Last thinking cycles of Athena (the assistant's proactive part): what it observed, the "
                 "candidate actions with the 5 score factors (urgency, usefulness, novelty, confidence, "
                 "disturbance), threshold, accepted or dropped with the reason, and what it did with them (sent, "
                 "Forge, setting proposal).")
            ),
            parameters={
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "minimum": 1, "maximum": 50,
                              "description": "How many cycles (default 10, newest first)"},
                },
            },
            handler=lambda limit=10, **_kw: runtime.thinking_summary(limit=int(limit or 10)),
            title="Assistant's thoughts",
            method="GET",
            path="/api/athena/thinking/summary",
            clients=["telegram", "ui", "external"],
            response_mode="oracle_natural",
            telegram_visible=False,
            telegram_group="system",
                telegram={"section": "Assistant"}),
        MCPTool(
            name="athena_commitments",
            description="The commitments the assistant made (things promised or to follow up) still open.",
            parameters={"type": "object", "properties": {
                "include_resolved": {"type": "boolean", "description": "Closed ones too"}}},
            handler=lambda **kw: {"status": "ok", "tool": "athena_commitments", "params": kw},
            title="Open commitments",
            method="GET",
            path="/api/athena/commitments",
            clients=["telegram", "ui"],
            response_mode="oracle_natural",
            response_prompt="Short list: what, since when. No ids.",
            telegram_group="system",
                telegram={"section": "Assistant"}),
        MCPTool(
            name="athena_commitment_resolve",
            description="Close a commitment of the assistant (id from athena_commitments): done or no longer needed.",
            parameters={"type": "object", "properties": {
                "brief_id": {"type": "string"},
                "status": {"type": "string", "enum": ["resolved", "dismissed"]},
                "note": {"type": "string"}}, "required": ["brief_id"]},
            handler=lambda **kw: {"status": "ok", "tool": "athena_commitment_resolve", "params": kw},
            title="Close commitment",
            method="POST",
            path="/api/athena/commitments/{brief_id}/resolve",
            clients=["telegram", "ui"],
            response_mode="oracle_natural",
            telegram_group="system",
                telegram={"section": "Assistant"}),
        MCPTool(
            name="athena_signals",
            description=(
                ("Short signals each area (training, self care, expenses, wardrobe…) publishes on its data, the weekly numbers, links found across weeks and the recent observations of the reflection. Useful for «how did the week go?» or «what do you notice about me?».")
            ),
            parameters={
                "type": "object",
                "properties": {
                    "domain": {"type": "string", "description": "Only one area (e.g. fitness, finance)"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 200,
                              "description": "How many signals (default 50, most important first)"},
                },
            },
            handler=lambda domain=None, limit=50, **_kw: athena_signals(domain=domain or None,
                                                                         limit=int(limit or 50)),
            title="Area signals",
            method="GET",
            path="/api/athena/signals",
            clients=["telegram", "ui", "external"],
            response_mode="oracle_natural",
            telegram_visible=False,
            telegram_group="system",
                telegram={"section": "Assistant"}),
        MCPTool(
            name="athena_audit_conversation",
            description=(
                ("Run a quality audit on recent conversation turns with the reasoning model. Scores style "
                 "adherence, accuracy and usefulness for each assistant turn. Persists scores via Archive's "
                 "feedback_submit. On demand only — no automated loop.")
            ),
            parameters={
                "type": "object",
                "properties": {
                    "session_id": {
                        "type": "string",
                        "description": "Session identifier to audit",
                    },
                    "limit": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 100,
                        "description": "Max conversation turns to pull (default: setting athena.audit.max_turns)",
                    },
                },
                "required": ["session_id"],
            },
            handler=_athena_audit_handler,
            title="Review a conversation",
            method="POST",
            path="/api/athena/audit/conversation",
            read_only=True,
            clients=["telegram", "ui"],
            response_mode="oracle_natural",
            response_prompt=(
                ("Report the audit results clearly: number of answers graded and score distribution for style, "
                 "accuracy and usefulness. Be brief.")
            ),
            telegram_visible=True,
            telegram_group="system",
                telegram={"section": "Advanced"}),
    ]
    from .core import memory_api as _memory_api
    _athena_mcp_tools += _memory_api.mcp_tools()   # learning log, memory review, docs check (Cindy 8, 18, 29)
    app.include_router(
        create_mcp_router(_athena_mcp_tools, service_name="athena")
    )
    logger.info(
        "event=mcp_router_mounted service=athena tools=%d",
        len(_athena_mcp_tools),
    )
except ModuleNotFoundError:
    logger.info(
        "event=mcp_router_skipped service=athena "
        "reason=hestia_common_not_available"
    )

app.include_router(create_log_control_router("hestia_athena"))
app.include_router(athena_settings.router())


# Serve declared REST paths of MCP-only tools (Hub/Telegram/MCP gateway call
# tools by path; without this they got 404). Must stay at the end of the file.
try:
    from hestia_common.mcp_helpers import mount_missing_rest_routes
    mount_missing_rest_routes(app, _athena_mcp_tools, service_name="athena")
except (ModuleNotFoundError, NameError):
    pass
