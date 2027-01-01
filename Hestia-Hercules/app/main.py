"""Hestia-Hercules — gym coach: workout tracking, records, progression and adaptation (domain ``fitness``).

SPEC docs/work/2026-10-17-coach-module. Data in Archive (``/api/hercules-store``), settings in Themis, reminders
through the agenda (Chronos) and Hermes, UI as a plugin bundle (``ui/``), assistant tools over MCP.
"""
from __future__ import annotations

import os
import sys
import threading
from datetime import date
from pathlib import Path
from typing import Any

import requests
from fastapi import Body, FastAPI, Request
from fastapi.responses import JSONResponse, Response
from hestia_common import failures, input_errors
from hestia_common.i18n import is_yes, t as tr  # fixed texts in the owner's language

try:
    from hestia_common.logging_utils import create_log_control_router, setup_service_logging
except ModuleNotFoundError:
    _shared = Path(__file__).resolve().parents[2] / "Hestia-Shared"
    if str(_shared) not in sys.path:
        sys.path.insert(0, str(_shared))
    from hestia_common.logging_utils import create_log_control_router, setup_service_logging

from hestia_common import recap
from hestia_common.agenda_client import AgendaClient, job_rule, tells
from hestia_common.typed_numbers import typed_number
from hestia_common.display import action, display, item, localized
from hestia_common.coach import CoachClient, CoachRouter
from hestia_common.day_steps import capabilities as day_capabilities, day_router
from hestia_common.i18n import words
from hestia_common.oracle_usecases import capabilities as llm_capabilities, usecase as llm_usecase
from hestia_common.photos import PhotoError
from hestia_common import search as finder
from hestia_common.plugin_client import PluginClient, each_of, on_device, page, quick_action, search, widget
from hestia_common.reminders import reminder_event, reminder_settings, voice_setting
from hestia_common.transfer import StoreSection, Transfer
from hestia_common.settings_client import SettingsClient, setting
from hestia_common.signals_client import Signals, signals_rule
from hestia_common.feeds import capabilities as feed_capabilities

from .core import catalog, domain
from .core.adapt import muscle_key
from .core.after import PLAN_PHOTO_USE, After
from .core.activities import Activities, kind_of, label as activity_label, pace as activity_pace
from .core.coach import HerculesCoach
from .core.hub import Hub, HubError
from .core.service import Conflict, Hercules, NotFound
from .core.store import Store, StoreUnavailable, now_iso

logger, log_buffer = setup_service_logging("hestia_hercules")

SERVICE_NAME = os.getenv("SERVICE_NAME", "hercules")
SERVICE_BASE_URL = os.getenv("SERVICE_BASE_URL", "http://hestia_hercules:19019")
SERVICE_VERSION = os.getenv("SERVICE_VERSION", "1.0.0")
SERVICE_TYPE = os.getenv("SERVICE_TYPE", "module")
SERVICE_TAGS = [t.strip().lower() for t in os.getenv("SERVICE_TAGS", "module,fitness,context,coach").split(",") if t.strip()]
SERVICE_TOPOLOGY_TAGS = [t.strip().lower() for t in os.getenv(
    "SERVICE_TOPOLOGY_TAGS", "layer:domain,domain:fitness,status:alpha").split(",") if t.strip()]
HUB_API_URL = os.getenv("HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
UI_DIST = os.getenv("HERCULES_UI_DIST", "/code/ui/dist")
API = "/api/hercules"
TZ = os.getenv("TZ") or "Europe/Rome"

# ── settings (Themis) ────────────────────────────────────────────────────────
settings = SettingsClient("hercules")
settings.declare([
    setting("hercules.units", "Weight unit", "enum", "kg", group="General", options=[("kg", "kg"), ("lb", "lb")],
            help="How I show weights. In the database they are always in kg."),
    setting("hercules.rest.default_seconds", "Default recovery", "int", 90, group="Training", min=15, max=600,
            unit="s", help="Rest timer when the exercise has none of its own."),
    setting("hercules.bar_weight", "Barbell weight", "float", 20, group="Training", min=0, max=50, unit="kg",
            help="The empty bar, counted in every barbell weight and in the plate calculator."),
    setting("hercules.plates", "Available disks", "list", [25, 20, 15, 10, 5, 2.5, 1.25], group="Training",
            help="For the plate calculator (kg per plate)."),
    setting("hercules.warmup.scheme", "Warm-up", "string", "40x8,60x5,80x3", group="Training",
            help="Percentage × repetitions of the working weight, separated by commas."),
    setting("hercules.increment.barbell", "Barbell increment", "float", 2.5, group="Progression", min=0, max=20, unit="kg",
            help="How much I add to a barbell exercise when you progress."),
    setting("hercules.increment.dumbbell", "Dumbbell increment", "float", 2.0, group="Progression", min=0, max=20, unit="kg",
            help="How much I add to a dumbbell exercise when you progress."),
    setting("hercules.increment.machine", "Machine increment", "float", 5.0, group="Progression", min=0, max=20, unit="kg",
            help="How much I add to a machine exercise when you progress."),
    setting("hercules.increment.cable", "Cable increment", "float", 2.5, group="Progression", min=0, max=20, unit="kg",
            help="How much I add to a cable exercise when you progress."),
    setting("hercules.e1rm_formula", "Estimated max formula", "enum", "epley", group="Progression",
            options=[("epley", "Epley"), ("brzycki", "Brzycki")],
            help="How I estimate your one-rep max from a set: Epley fits sets of many reps, Brzycki sets of few (up to 10)."),
    setting("hercules.stall.exposures", "Sessions for a plateau", "int", 3, group="Progression", min=2, max=10,
            help="After how many sessions without improvement I report a plateau."),
    setting("hercules.adapt.low_energy", "Low energy threshold", "int", 2, group="Adaptation", min=1, max=4,
            help="Energy (1–5) at which I lighten the workout."),
    setting("hercules.adapt.weight_cut_pct", "Load reduction", "int", 10, group="Adaptation", min=0, max=40, unit="%",
            help="How much lighter the weights are on a low-energy day."),
    setting("hercules.skip_mode", "Skipped day", "enum", "shift", group="Program",
            options=[("shift", "The rotation slips"), ("keep", "Move to the next plan")],
            help="Applies to rotating programs; weekly ones follow the calendar."),
    setting("hercules.coach.time_of_day", "When to train in the plan", "enum", "evening", group="Weekly plan",
            options=[("morning", "Morning"), ("midday", "Lunch break"), ("afternoon", "Afternoon"),
                     ("evening", "Evening"), ("any", "When there is time")],
            help="Part of the day in which the weekly plan puts the workouts."),
    setting("hercules.coach.min_minutes", "Shortest acceptable workout", "int", 30, group="Weekly plan",
            min=10, max=120, unit="min",
            help="If a day has little free time the plan uses a short version, but never shorter than this."),
    *reminder_settings("hercules", help="Only if you are behind your goal and haven't trained today. One at a time."),
    voice_setting("hercules", True),
]).follow_personal()                                       # week start: personal setting shared by every module

hub = Hub(HUB_API_URL)
store = Store(hub)
hercules = Hercules(store, settings.get)
agenda = AgendaClient("hercules", HUB_API_URL)
activities = Activities(hercules, hub.call, agenda, api=API)
# reflection signals (Archive signals-store): re-evaluated after the natural writes and by the daily agenda job
signals = Signals("hercules", "fitness", evaluate=hercules.signals, hub_api_url=HUB_API_URL)
coach = HerculesCoach(hercules)
coach_client = CoachClient("hercules", HUB_API_URL)


def _coach_event(event: str, data: dict) -> None:
    """Tell the weekly plan (Chronos) in the background: a workout never waits on the network."""
    def _send():
        if event == "removed":
            activities.session_removed(data["id"])
            coach_client.changed()
        elif event == "done":
            coach_client.done("workout", data.get("at"))
        elif event == "skipped":
            coach_client.skipped("workout", data.get("at"), data.get("reason") or "")
        else:
            coach_client.changed()
    threading.Thread(target=_send, daemon=True, name=f"hercules-coach-{event}").start()
    if event == "done":                     # from the page, the phone that was offline, the quick button or the chat
        _sync_history()


hercules.on_event = _coach_event

app = FastAPI(title="Hestia-Hercules", version=SERVICE_VERSION)
input_errors.accept(app)   # a wrong date or number from the caller = 422, never a crash
from hestia_common.web_origin import accept_home_pages  # noqa: E402 - after the path of the shared package
accept_home_pages(app)
def _needs(start, end) -> dict:
    """Gym needs + open outdoor intentions (tag ``outdoor``: the weekly plan avoids rain for them)."""
    out = coach.needs(start, end)
    try:
        out["needs"] = [*out["needs"], *activities.coach_needs(start, end)]
    except Exception as exc:
        logger.warning("[🔄] event=hercules_activity_needs_failed error=%s fallback=gym_only", exc)
    return out


def _activity_event(event: str, need_id: str, at: str | None) -> None:
    def _send():
        if event == "done":
            coach_client.done(need_id, at)
        else:
            coach_client.changed()
    threading.Thread(target=_send, daemon=True, name=f"hercules-activity-{event}").start()


activities.on_event = _activity_event
app.include_router(CoachRouter("hercules", "fitness", "Training", needs=_needs, fit=coach.fit,
                               placed=coach.on_placed, review=coach.review).router)


@app.exception_handler(domain.Invalid)
async def _invalid(_: Request, exc: domain.Invalid):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(NotFound)
async def _not_found(_: Request, exc: NotFound):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(Conflict)
async def _conflict(_: Request, exc: Conflict):
    return JSONResponse(status_code=409, content={"detail": str(exc), **exc.detail})


@app.exception_handler(StoreUnavailable)
async def _store_down(_: Request, exc: StoreUnavailable):
    return failures.answer(exc, archive=True, note=tr("What you do without network stays on the phone."))


@app.exception_handler(HubError)
async def _hub_error(_: Request, exc: HubError):
    logger.warning("[🔄] event=hercules_hub_call_failed status=%s", exc.status)
    return failures.answer(exc, status=502)


@app.get("/health")
def health():
    return {"status": "ok", "service": "hestia_hercules", "version": SERVICE_VERSION, "mirror_loaded": store.loaded,
            "rows": len(store.rows), "cursor": store.cursor}


@app.get("/api/logs")
def get_logs(limit: int = 200, level: str | None = None, contains: str | None = None):
    logs = log_buffer.query(limit=limit, level=level, contains=contains)
    return {"service": "hestia_hercules", "count": len(logs), "logs": logs}


# ── offline sync ─────────────────────────────────────────────────────────────
@app.get(f"{API}/bootstrap")
def bootstrap(days: int = 120):
    return hercules.bootstrap(days)


@app.post(f"{API}/sync")
def sync(body: dict = Body(...)):
    out = hercules.sync(str(body.get("device_id") or ""), int(body.get("cursor") or 0), body.get("ops") or [])
    if body.get("ops"):
        signals.changed()
    return out


@app.get(f"{API}/meta")
def meta():
    """Labels for the UI (muscles, groups, joints, equipment, kinds, patterns)."""
    return {"muscles": catalog.MUSCLES, "groups": catalog.MUSCLE_GROUPS, "joints": catalog.JOINTS,
            "equipment": catalog.EQUIPMENT, "kinds": catalog.KINDS, "patterns": catalog.PATTERNS,
            "measurements": domain.MEASUREMENTS, "feedback_tags": list(domain.FEEDBACK_TAGS)}


# ── exercises ────────────────────────────────────────────────────────────────
@app.get(f"{API}/exercises")
def exercises(q: str = "", muscle: str = "", equipment: str = "", archived: bool = False, limit: int = 300):
    items = hercules.exercises(q, muscle, equipment, archived)
    return {"count": len(items), "items": items[: max(1, min(limit, 1000))]}


@app.post(f"{API}/exercises")
def exercise_create(body: dict = Body(...)):
    return hercules.save("exercise", {**body, "is_custom": body.get("is_custom", True)})


@app.get(f"{API}/exercises/{{id}}")
def exercise_get(id: str):
    return hercules.exercise_detail(id)


@app.put(f"{API}/exercises/{{id}}")
def exercise_update(id: str, body: dict = Body(...)):
    current = hercules.get("exercise", id)
    return hercules.save("exercise", {**current, **body}, id=id)


@app.delete(f"{API}/exercises/{{id}}")
def exercise_archive(id: str):
    current = hercules.get("exercise", id)
    return hercules.save("exercise", {**current, "archived": True}, id=id)


# ── templates & programs ─────────────────────────────────────────────────────
@app.get(f"{API}/search/workouts")
def search_workouts(q: str = "", limit: int = 5):
    """«Search everything» (dossier docs/work/2026-11-27-webui-rethink piece 3): plans first, then past workouts."""
    if not finder.words(q):
        return {"items": []}
    rows = [{"kind": "plan", **t} for t in hercules.templates()] + \
           [{"kind": "done", **s} for s in hercules.history(days=730, limit=500)]
    return finder.results(q, rows, limit=limit, title=lambda r: r.get("name"), icon="dumbbell",
                          more=lambda r: [r.get("exercise_names"), r.get("muscles"), r.get("notes")],
                          hint=lambda r: tr("Workout plan") if r["kind"] == "plan" else str(r.get("started_at") or "")[:10],
                          link=lambda r: f"plans/{r['id']}" if r["kind"] == "plan" else f"history/{r['id']}")


@app.get(f"{API}/templates")
def templates():
    return {"items": hercules.templates()}


@app.post(f"{API}/templates")
def template_create(body: dict = Body(...)):
    return hercules.save_template(body)


@app.get(f"{API}/templates/{{id}}")
def template_get(id: str):
    return hercules.template_detail(id)


@app.put(f"{API}/templates/{{id}}")
def template_update(id: str, body: dict = Body(...)):
    return hercules.save_template({**hercules.get("template", id), **body, "id": id},
                                  by_assistant=bool(body.get("by_assistant")))


@app.delete(f"{API}/templates/{{id}}")
def template_delete(id: str):
    return hercules.save_template({**hercules.get("template", id), "archived": True, "id": id})


@app.post(f"{API}/templates/{{id}}/undo")
def template_undo(id: str):
    return hercules.undo_template(id)


@app.get(f"{API}/programs")
def programs():
    return {"items": hercules.store.items("program"), "active": hercules.active_program()}


@app.post(f"{API}/programs")
def program_create(body: dict = Body(...)):
    return _save_program(body)


@app.put(f"{API}/programs/{{id}}")
def program_update(id: str, body: dict = Body(...)):
    return _save_program({**hercules.get("program", id), **body, "id": id})


@app.delete(f"{API}/programs/{{id}}")
def program_delete(id: str):
    return hercules.delete("program", id)


def _save_program(body: dict) -> dict:
    saved = hercules.save("program", body, id=body.get("id"))
    if saved.get("active"):     # one active program at a time
        for p in hercules.store.items("program"):
            if p["id"] != saved["id"] and p.get("active"):
                hercules.save("program", {**p, "active": False}, id=p["id"])
    return saved


def _next_with_plan(slim: bool = False, wish: str = "") -> dict:
    """Next workout with exercises and suggested weights (REST, MCP tool and its Telegram display)."""
    n = hercules.next_workout(wish=wish)
    t = n.get("template")
    if t:
        detail = hercules.template_detail(t["id"])
        n["plan"] = [{"exercise": i["exercise"].get("name"), "sets": len(i.get("sets") or []),
                      "target": [(s.get("weight_kg"), s.get("reps")) for s in i["suggestion"]["sets"]],
                      "why": i["suggestion"]["reason"]} for i in detail["items"]]
        if slim:    # the model needs only the name (the plugin reads the whole template)
            n["template"] = {"id": t["id"], "name": t["name"]}
    n["display"] = _next_display(n)
    return n


@app.get(f"{API}/next")
def next_workout(wish: str = ""):
    return _next_with_plan(wish=wish)


# ── sessions ─────────────────────────────────────────────────────────────────
@app.get(f"{API}/sessions")
def sessions(days: int = 90, exercise_id: str = "", template_id: str = "", limit: int = 100, before: str = ""):
    return {"items": hercules.history(days=days, exercise_id=exercise_id, template_id=template_id, limit=limit,
                                      before=before or None)}


@app.get(f"{API}/sessions/active")
def session_active():
    act = hercules.active_session()
    return {"session": hercules.session_detail(act["id"]) if act else None}


@app.post(f"{API}/sessions")
def session_start(body: dict = Body(default={})):
    return hercules.start_session(body.get("template_id"), name=body.get("name") or "",
                                  started_at=body.get("started_at"), plan=body.get("exercises"))


@app.post(f"{API}/sessions/start-next")
def session_start_next(body: dict = Body(default={})):
    nxt = hercules.next_workout()
    act = hercules.active_session()
    if act:
        return {"session_id": act["id"], "resumed": True, "label": tr("Resumed {0}", act.get('name'))}
    sess = hercules.start_session((nxt.get("template") or {}).get("id"))
    return {"session_id": sess["id"], "label": tr("Started {0}", sess.get('name'))}


@app.post(f"{API}/sessions/log-text")
def session_log_text(body: dict = Body(...)):
    if body.get("date"):
        return after.sets_done(str(body.get("text") or ""), str(body["date"]))
    return hercules.log_sets_text(body.get("session_id"), str(body.get("text") or ""))


@app.post(f"{API}/sessions/fix-set")
def session_fix_set(body: dict = Body(...)):
    out = hercules.fix_set(str(body.get("exercise") or ""), body.get("number"), weight=body.get("weight"), reps=body.get("reps"),
                           remove=bool(body.get("remove")))
    signals.changed()
    return out


@app.get(f"{API}/sessions/{{id}}")
def session_get(id: str):
    return hercules.session_detail(id)


@app.patch(f"{API}/sessions/{{id}}")
def session_patch(id: str, body: dict = Body(...)):
    return hercules.update_session(id, body)


@app.delete(f"{API}/sessions/{{id}}")
def session_delete(id: str):
    out = hercules.delete("session", id)
    signals.changed()
    return out


@app.post(f"{API}/sessions/{{id}}/finish")
def session_finish(id: str, body: dict = Body(default={})):
    out = hercules.finish_session(id, notes=body.get("notes"), perceived_effort=body.get("perceived_effort"),
                                  ended_at=body.get("ended_at"), update_template=bool(body.get("update_template")))
    signals.changed()
    return out


def _sync_history() -> None:
    """Finished gym sessions → «Workouts» calendar (history), off the request thread."""
    def run():
        try:
            activities.sync_sessions(3)
        except Exception as exc:
            logger.warning("[🔄] event=hercules_history_sync_failed error=%s fallback=next_finish", exc)
    threading.Thread(target=run, daemon=True, name="hercules-history-sync").start()


@app.post(f"{API}/sessions/{{id}}/discard")
def session_discard(id: str):
    return hercules.discard_session(id)


@app.post(f"{API}/sessions/{{id}}/exercises")
def session_add_exercise(id: str, body: dict = Body(...)):
    return hercules.add_exercise(id, str(body.get("exercise_id") or ""), replace=body.get("replace"),
                                 sets=int(body.get("sets") or 3), reason=str(body.get("reason") or ""))


@app.post(f"{API}/sessions/{{id}}/sets")
def session_log_set(id: str, body: dict = Body(...)):
    return hercules.log_set(id, body)


@app.delete(f"{API}/sets/{{id}}")
def set_delete(id: str):
    out = hercules.delete("set", id)
    signals.changed()
    return out


# ── days, how I feel, adaptation ─────────────────────────────────────────────
@app.get(f"{API}/plans")
def plans(days: int = 21):
    return {"items": hercules.plans(days=days)}


# ── what his body cannot do (docs/work/2027-01-01-day-food-training §3.5) ─────────
@app.get(f"{API}/limits")
def limits():
    return {"items": hercules.limits(all=True), "areas": [{"value": k, "label": tr(v)} for k, v in catalog.JOINTS.items()] +
            [{"value": k, "label": tr(v)} for k, v in catalog.MUSCLES.items()], "levels": {k: tr(v) for k, v in domain.LIMIT_LEVELS.items()}}


@app.post(f"{API}/limits")
def limit_add(body: dict = Body(...)):
    return hercules.save_limit(body)


@app.put(f"{API}/limits/{{id}}")
def limit_edit(id: str, body: dict = Body(...)):
    return hercules.save_limit(body, id)


@app.delete(f"{API}/limits/{{id}}")
def limit_delete(id: str):
    return hercules.delete("limit", id)


@app.get(f"{API}/week")
def week(start: str = ""):
    """The «Training» page: seven days with workouts and outdoor activities, the loads of the main exercises."""
    first = date.fromisoformat(start) if start else None
    acts: dict[str, list[dict]] = {}
    for p in activities.plans():
        for s in p.get("slots") or []:
            if p.get("status") == "confirmed" and s.get("status") == "planned" and str(s["start"])[:10] >= hercules.today().isoformat():
                acts.setdefault(str(s["start"])[:10], []).append({"kind": p["kind"], "name": activity_label(p["kind"]), "at": s["start"],
                                                                  "status": s["status"], "plan_id": p["id"], "slot_id": s["id"]})
    for a in activities.logs():
        acts.setdefault(str(a.get("date"))[:10], []).append({"kind": a["kind"], "name": activity_label(a["kind"]), "status": "done", "id": a["id"],
                                                             "km": a.get("km"), "minutes": a.get("minutes"), "pace": activity_pace(a),
                                                             "hr_avg": a.get("hr_avg"), "hr_max": a.get("hr_max")})
    return hercules.week_view(first, coach.placed.get("items"), acts)


@app.post(f"{API}/days/skip")
def day_skip(body: dict = Body(default={})):
    hercules.skip_day(body.get("date"), body.get("note") or "")
    return {"label": tr("Skipped today"), "date": body.get("date") or hercules.today().isoformat()}


@app.delete(f"{API}/days/skip")
def day_unskip(date: str = ""):
    return hercules.unskip_day(date or None)


@app.post(f"{API}/days/postpone")
def day_postpone(body: dict = Body(...)):
    return hercules.postpone(str(body.get("to") or ""), body.get("from"), body.get("template_id"))


@app.post(f"{API}/checkin")
def checkin(body: dict = Body(...)):
    out = hercules.checkin(body)
    signals.changed()
    return out


@app.post(f"{API}/wearable")
def wearable(body: dict = Body(...)):
    """Feed ``wearable.daily`` from Hecate (Garmin, W4 B10): activities + morning readiness."""
    logged = activities.from_wearable(body)
    checkin_row = hercules.checkin_from_wearable(body)
    if logged or checkin_row:
        signals.changed()
    return {"status": "ok", "activities": len(logged), "checkin": bool(checkin_row)}


@app.post(f"{API}/feedback")
def feedback(body: dict = Body(...)):
    return hercules.feedback(body)


@app.post(f"{API}/adapt")
def adapt_today(body: dict = Body(default={})):
    return hercules.adapt_today(body.get("readiness") or {k: body.get(k) for k in (
        "energy", "sleep", "soreness", "stress", "pain_areas", "time_minutes", "free_text") if body.get(k) is not None},
        intent=body.get("intent") or "", equipment_missing=body.get("equipment_missing"),
        template_id=body.get("template_id"))


@app.post(f"{API}/adapt/{{id}}/apply")
def adapt_apply(id: str):
    return hercules.apply_adaptation(id)


@app.post(f"{API}/restore")
def adapt_restore(body: dict = Body(default={})):
    return hercules.restore_today(body.get("session_id"))


# ── body, stats, goals ───────────────────────────────────────────────────────
@app.get(f"{API}/measurements")
def measurements(kind: str = "", days: int = 365):
    return {"items": hercules.measurements(kind, days)}


@app.post(f"{API}/measurements")
def measurement_add(body: dict = Body(...)):
    return hercules.save("measurement", {**body, "taken_at": body.get("taken_at") or now_iso()})


@app.delete(f"{API}/measurements/{{id}}")
def measurement_delete(id: str):
    return hercules.delete("measurement", id)


@app.get(f"{API}/stats")
def stats(per: str = "week", count: int = 12):
    return hercules.stats(per if per in domain.PERIODS else "week", count)


@app.get(f"{API}/records")
def records_list(exercise_id: str = "", days: int = 30):
    from .core import records as rec
    data = hercules.data()
    if exercise_id:
        return rec.exercise_records(data, exercise_id, hercules.formula())
    return {"items": rec.recent_prs(data, days, hercules.formula(), limit=50)}


@app.get(f"{API}/goals")
def goals():
    return {"items": hercules.goals()}


@app.post(f"{API}/goals")
def goal_save(body: dict = Body(...)):
    return hercules.save("goal", body, id=body.get("id"))


@app.delete(f"{API}/goals/{{id}}")
def goal_delete(id: str):
    return hercules.delete("goal", id)


def _summary_with_plan() -> dict:
    s = hercules.summary()
    planned = coach.next_planned()
    if planned:
        s["planned"] = planned
        s["text"] = tr("{0} · In the plan: {1}", s['text'], planned['label'])
    return s


@app.get(f"{API}/summary")
def summary():
    s = _summary_with_plan()
    return {**s, "activities": _activity_hints(), "display": _summary_display(s)}


def _activity_hints() -> list[dict]:
    """«Running 1/2» for every open outdoor intention of this week (summary, widget, context)."""
    try:
        return [{"kind": i["kind"], "label": i["label"], "done": i["done"], "times": i["times"], "hint": i["hint"]}
                for i in activities.week()["intentions"]]
    except Exception as exc:
        logger.warning("[🔄] event=hercules_activity_hints_failed error=%s", exc)
        return []


def _recap_piece(day, nxt) -> dict:
    """Daily recap piece (docs/work/2026-10-20-daily-recap)."""
    facts = hercules.recap(day, nxt)
    try:
        outdoor = activities.recap(day, nxt)
        for k in ("done", "next"):
            facts[k] = [*facts.get(k, []), *outdoor[k]]
    except Exception as exc:
        logger.warning("[🔄] event=hercules_activity_recap_failed error=%s fallback=gym_only", exc)
    return recap.piece("hercules", tr("Training"), icon="dumbbell", emoji="🏋️", order=30, **facts)


app.include_router(recap.recap_router("hercules", _recap_piece, today=lambda: hercules.today()))


# ── «how did it go?», the card on the home, the steps on the path (docs/work/2026-12-24-day-in-one-tap) ──
LLM_USECASES = [llm_usecase(PLAN_PHOTO_USE, "Reading a workout plan from a picture", chain="vision",
                            help="Exercises, sets and weights on a screenshot of the gym's app.")]
# A picture sent in chat with these words becomes a plan; without words when Oracle sees that it shows what ``about`` says.
ATTACHMENT_HANDLERS = [{"mime": ["image/jpeg", "image/png", "image/webp"], "label": "Workout plan", "path": f"{API}/attachments",
                        "match": list(words("hercules.attachment_hint")),
                        "about": "a workout plan of a gym app or on paper: a list of exercises with sets, repetitions and weights"}]
after = After(hercules, activities, API, hub)
app.include_router(day_router("hercules", after.steps, today=lambda: hercules.today()))


@app.get(f"{API}/tile")
def tile():
    return after.tile()


@app.get(f"{API}/done")
def done_view(template_id: str = "", date: str = ""):
    """The page «How did it go?»: workouts and activities to choose from, the numbers of the last time."""
    return after.view(template_id, date)


@app.post(f"{API}/done")
def done_save(body: dict = Body(...)):
    """A workout done with another app; ``id`` comes from the device, so sent twice it is saved once."""
    out = after.save(body)
    signals.changed()
    return out


@app.put(f"{API}/done/{{id}}")
def done_effort(id: str, body: dict = Body(...)):
    return after.effort(id, str(body.get("effort") or ""))


@app.delete(f"{API}/done/{{id}}")
def done_undo(id: str):
    out = after.undo(id)
    signals.changed()
    return out


@app.post(f"{API}/plan-photo")
def plan_photo(body: dict = Body(...)):
    """Read a plan from a picture (``{name, mime, data_b64}``). Nothing is saved: the owner looks at it first."""
    try:
        return after.read_plan(body)
    except PhotoError as exc:
        raise domain.Invalid(str(exc))


@app.post(f"{API}/plan-photo/save")
def plan_photo_save(body: dict = Body(...)):
    t = after.save_plan(body)
    return {**t, "label": tr("Plan saved: {0}", t["name"])}


@app.post(f"{API}/attachments")
def attachment(body: dict = Body(...)):
    """A screenshot sent in chat: the plan is saved right away, and can be put in the bin from its page."""
    blob = hub.ok("archive", "GET", f"api/blobs/{body.get('blob_id') or ''}/base64", timeout=30) or {}
    got = after.read_plan({"mime": blob.get("mime") or "image/jpeg", "data_b64": blob.get("data_b64") or ""})
    t = after.save_plan(got)
    return {"text": tr("I saved the plan {0}: {1}.", t["name"], ", ".join(e["name"] for e in got["exercises"][:12])), "template_id": t["id"]}


@app.get("/api/module/context")
def module_context(budget: int = 400, topic: str = ""):
    """Shared contract (SPEC §9): a short caveman line the assistant may include. ``topic`` = a signal key
    (``stall:<exercise>``, ``deload``…): the facts behind that signal; unknown topic → the normal line."""
    detail = hercules.signal_detail(topic) if topic else None
    if detail:
        if len(detail) > budget:
            detail = detail[: max(40, budget - 1)].rsplit("; ", 1)[0] + "…"
        return {"module": "hercules", "domain": "fitness", "updated_at": now_iso(), "text": detail}
    text = tr("Workout: ") + _summary_with_plan()["text"]
    hints = [a["hint"] for a in _activity_hints()]
    if hints:
        text += tr(" · Outdoors: ") + ", ".join(hints)
    if len(text) > budget:
        text = text[: max(40, budget - 1)].rsplit(" · ", 1)[0] + "…"
    return {"module": "hercules", "domain": "fitness", "updated_at": now_iso(), "text": text}


# ── quick actions (WebUI Home) ───────────────────────────────────────────────
@app.get(f"{API}/quick/templates")
def quick_templates():
    return hercules.quick_chips()


@app.post(f"{API}/quick/{{id}}")
def quick_done(id: str, body: dict = Body(default={})):
    if id.startswith("resume:"):        # chip of the live session: nothing to log, the WebUI opens the page
        act = hercules.active_session()
        return {"session_id": act["id"] if act else None, "resumed": bool(act),
                "label": tr("Resumed {0}", act.get('name')) if act else tr("No workout in progress")}
    out = hercules.quick_done(id, day=body.get("date"))
    signals.changed()
    return {**out, "label": tr("{0} marked done", out['name'])}


@app.delete(f"{API}/quick/{{id}}")
def quick_undo(id: str, date: str = ""):
    """Undo of 'Mark done': removes the last quick session of that template (today or ``date``)."""
    from .core import records as rec
    day = date or hercules.today().isoformat()
    rows = [s for s in hercules.store.items("session") if s.get("template_id") == id and s.get("source") == "quick"
            and str(rec.local_date(s.get("started_at"), hercules.tz)) == day]
    if not rows:
        raise NotFound(tr("nothing to undo"))
    rows.sort(key=lambda s: s.get("started_at") or "")
    out = hercules.delete("session", rows[-1]["id"])
    signals.changed()
    return out


@app.post(f"{API}/quick-bodyweight")
def quick_bodyweight(body: dict = Body(...)):
    value = body.get("weight")
    taken = f"{body['date']}T08:00:00+00:00" if body.get("date") else None
    m = hercules.log_measurement("bodyweight", domain._num(value, lo=20, hi=400), taken)
    return {**m, "label": tr("Weight {0} kg", m['value'])}


# ── import / export ──────────────────────────────────────────────────────────
@app.post(f"{API}/import/preview")
def import_preview(body: dict = Body(...)):
    return hercules.import_preview(str(body.get("text") or ""), body.get("unit") or "kg")


@app.post(f"{API}/import/commit")
def import_commit(body: dict = Body(...)):
    out = hercules.import_commit(str(body.get("text") or ""), body.get("mapping") or {}, body.get("unit") or "kg")
    signals.changed()
    return out


@app.get(f"{API}/export")
def export(format: str = "csv"):
    text, mime = hercules.export("json" if format == "json" else "csv")
    return {"filename": f"hercules-{hercules.today().isoformat()}.{'json' if format == 'json' else 'csv'}",
            "mime": mime, "text": text}


# ── reminder (agenda job; off by default) ────────────────────────────────────
@app.post(f"{API}/reminder/check")
def reminder_check():
    decision = hercules.reminder_decision()
    if not decision.get("send"):
        logger.info("event=hercules_reminder_skipped why=%s", decision.get("why"))
        return decision
    goal, nxt = decision["goal"], decision.get("next") or {}
    tpl = nxt.get("template") or {}
    planned = coach.next_planned()
    text = tr("🏋️ Today: {0}", tr(tpl.get('name') or "workout"))
    if planned and planned["today"]:
        text += tr(" at {0}", planned["time"])
    if nxt.get("estimated_minutes"):
        text += f" · {nxt['estimated_minutes']} min"
    text += f" · {goal['hint']}"
    actions = []
    if tpl:
        actions.append({"id": "done", "label": tr("Mark done"), "text": tr("✅ Mark done"), "style": "primary",
                        "service": "hercules", "method": "POST", "path": f"{API}/quick/{tpl['id']}", "body": {},
                        "resolves": True})
    actions.append({"id": "skip", "label": tr("Skip today"), "text": tr("⏭ Skip today"), "service": "hercules",
                    "method": "POST", "path": f"{API}/days/skip", "body": {}})
    try:
        hub.ok("hermes", "POST", "api/events/ingest", body=reminder_event(
            module="hercules", domain="fitness", key="hercules.reminder", title=tr("Training"), text=text,
            actions=actions, page="training", voice=bool(settings.get("hercules.notifications.voice", True))),
            timeout=8)
        hercules.mark_reminder_sent()
        logger.info("event=hercules_reminder_sent template=%s hint=%s", tpl.get("id"), goal["hint"])
    except Exception as exc:
        logger.warning("[🔄] event=hercules_reminder_emit_failed error=%s fallback=next_check", exc)
        return {"send": False, "why": "hermes_unreachable"}
    return {"send": True, "text": text}


# ── outdoor activities (dossier 2026-10-20-weather-hecate §3.8) ─────────────────
def _notify(msg: dict, title: str) -> bool:
    try:
        hub.ok("hermes", "POST", "api/events/ingest", body=reminder_event(
            module="hercules", domain="fitness", key=msg["key"], title=title, text=msg["text"],
            actions=msg["actions"], page="training"), timeout=8)
        return True
    except Exception as exc:
        logger.warning("[🔄] event=hercules_activity_notify_failed key=%s error=%s fallback=none", msg.get("key"), exc)
        return False


@app.get(f"{API}/activities")
def activities_week():
    return activities.week()


@app.post(f"{API}/activities/propose")
def activities_propose(body: dict = Body(default={})):
    return activities.propose(body.get("kind") or "run", int(body.get("times") or 1), str(body.get("place") or ""),
                              int(body.get("minutes") or 45), str(body.get("week") or ""))


@app.post(f"{API}/activities/log")
def activities_log(body: dict = Body(default={})):
    return activities.log(body.get("kind") or "run", str(body.get("date") or ""), domain._num(body.get("minutes"), integer=True),
                          domain._num(body.get("km")), str(body.get("note") or ""), hr_avg=body.get("hr_avg"), hr_max=body.get("hr_max"))


@app.post(f"{API}/activities/quick-run")
def activities_quick_run(body: dict = Body(default={})):
    """Home quick action «I ran» (``km`` optional, ``date`` for another day)."""
    return activities.log("run", str(body.get("date") or ""), None, domain._num(body.get("km")))


@app.delete(f"{API}/activities/quick-run")
def activities_quick_run_undo(date: str = ""):
    last = [a for a in activities.logs() if a.get("kind") == "run" and a.get("source") in ("log", "slot")
            and a["date"] == (date or hercules.today().isoformat())]
    if not last:
        return {"undone": False}
    return activities.unlog(last[-1]["id"])


@app.delete(f"{API}/activities/log/{{id}}")
def activities_unlog(id: str):
    return activities.unlog(id)


@app.post(f"{API}/activities/morning")
def activities_morning():
    """Agenda job (07:30): the coach line «Great day for…» or «rain, shall we move it?», at most once a day."""
    msg = activities.morning()
    if not msg or msg.get("skip"):
        return {"send": False, "why": (msg or {}).get("skip") or "nothing_to_say"}
    if not _notify(msg, tr("Outdoor workout")):
        return {"send": False, "why": "hermes_unreachable"}
    activities.mark_nudge()
    logger.info("event=hercules_activity_morning_sent key=%s", msg["key"])
    return {"send": True, "text": msg["text"]}


@app.post(f"{API}/activities/sync-calendar")
def activities_sync_calendar(body: dict = Body(default={})):
    return {"created": activities.sync_sessions(int(body.get("days") or 14))}


@app.post(f"{API}/activities/{{plan_id}}/confirm")
def activities_confirm(plan_id: str, body: dict = Body(default={})):
    slots = body.get("slots")
    return activities.confirm(plan_id, slots if isinstance(slots, list) and slots else None)


@app.post(f"{API}/activities/{{plan_id}}/slots")
def activities_add_slot(plan_id: str, body: dict = Body(default={})):
    return activities.add_slot(plan_id, str(body.get("start") or ""))


@app.post(f"{API}/activities/{{plan_id}}/keep")
def activities_keep(plan_id: str):
    """«Keep» / «Not today» from the morning message: nothing changes."""
    return {"ok": True, "plan_id": plan_id}


@app.delete(f"{API}/activities/{{plan_id}}")
def activities_cancel(plan_id: str):
    return activities.cancel(plan_id)


@app.post(f"{API}/activities/{{plan_id}}/slots/{{slot_id}}/done")
def activities_slot_done(plan_id: str, slot_id: str, body: dict = Body(default={})):
    return activities.slot_done(plan_id, slot_id, domain._num(body.get("minutes"), integer=True), domain._num(body.get("km")))


@app.post(f"{API}/activities/{{plan_id}}/slots/{{slot_id}}/missed")
def activities_slot_missed(plan_id: str, slot_id: str):
    return activities.slot_missed(plan_id, slot_id)


@app.post(f"{API}/activities/{{plan_id}}/slots/{{slot_id}}/moved")
def activities_slot_moved(plan_id: str, slot_id: str, body: dict = Body(default={})):
    return activities.slot_moved(plan_id, slot_id, str(body.get("to") or ""))


@app.post(f"{API}/activities/{{plan_id}}/slots/{{slot_id}}/ask")
def activities_slot_ask(plan_id: str, slot_id: str):
    """Agenda task after the slot: «Did you do the 18:00 run?» (Done / Not done / Moved)."""
    msg = activities.ask(plan_id, slot_id)
    if not msg:
        return {"send": False, "why": "already_answered"}
    return {"send": _notify(msg, tr("Outdoor workout"))}


# ── reflection signals (agenda job hercules.signals) ─────────────────────────
@app.post(f"{API}/signals/run")
def signals_run():
    """Agenda job ``hercules.signals``: re-evaluate the training signals and weekly metrics, sync to Archive."""
    return signals.run()


def _agenda_rules() -> list[dict]:
    return [signals_rule("hercules", "Training", path=f"{API}/signals/run", tz=TZ),
            job_rule("hercules.reminder", "Workout reminder (Hercules)", service="hercules",
                     path=f"{API}/reminder/check", recurrence="FREQ=DAILY", start_at="2026-01-01T18:30:00",
                     tells=tells("{days} at {time} I remind you to train if you are behind, at most {hercules.reminder.max_per_week} times a week.",
                                 on="hercules.reminder.enabled", page="hercules:training"),
                     description="Checks whether you are behind your training goal. It sends nothing if the reminder is off in the settings (default) or if you already trained today.",
                     tz=TZ),
            job_rule("hercules.activity_morning", "Outdoor activity coach (Hercules)", service="hercules",
                     path=f"{API}/activities/morning", recurrence="FREQ=DAILY", start_at="2026-01-01T07:30:00",
                     tells=tells("When you have a workout outdoors in mind, I tell you at {time} whether the weather is right.", page="hercules:training"),
                     description="Only while you have an open intention (e.g. run twice this week): «Great day for…» when the weather is good, or it proposes to move if it rains.",
                     tz=TZ)]


# ── plugin (UI bundle) ───────────────────────────────────────────────────────
ui = PluginClient("hercules", title="Training", icon="dumbbell", color="red",
                  description="Programs, live workout even offline, records and progress.", dist=UI_DIST,
                  version=SERVICE_VERSION)
ui.webui(
    offline=on_device(ready=[
        f"{API}/done?date={{day}}",
        f"{API}/bootstrap",
        f"{API}/week",
        f"{API}/goals",
        f"{API}/next", f"{API}/summary",
        f"{API}/stats?per=week&count=4",
        f"{API}/stats?per=month&count=12",
        f"{API}/stats?per=week&count=12"], each=[
        # the exercises he really does, not the whole catalog
        each_of(f"{API}/bootstrap", f"{API}/exercises/{{exercise_id}}", rows="rows.data.exercises"),
        each_of(f"{API}/bootstrap", f"{API}/templates/{{id}}", rows="rows", where={"kind": "template"}),
        each_of(f"{API}/bootstrap", f"{API}/sessions/{{id}}", rows="rows", where={"kind": "session"})], writes=[
        f"POST {API}/done", f"PUT {API}/done/*", f"DELETE {API}/done/*", f"POST {API}/days/skip", f"DELETE {API}/days/skip",
        f"POST {API}/activities/*/slots/*/done", f"POST {API}/activities/*/slots/*/missed"]),
    entry="hercules.js", api_prefix=f"{API}/",
    searches=[search("workouts", "Workouts", f"{API}/search/workouts", icon="dumbbell", order=50)],
    pages=[page("training", "Training", element="hercules-week", icon="dumbbell", order=30, tile={"source": f"{API}/tile", "rank": 30},
                inside="This week",
                help="The week day by day, today's workout ready to start, move or shorten, and how your loads go."),
           # listed in the side bar that the plugin draws (ui/src/util.ts)
           page("done", "How did it go?", element="hercules-done", detail=True, parent="training"),
           page("live", "Workout in progress", element="hercules-live", detail=True, parent="training"),
           page("plans", "Workout plans", element="hercules-templates", detail=True, parent="training"),
           page("plans/:id", "Workout plan", element="hercules-template", detail=True, parent="training"),
           page("exercises", "Exercises", element="hercules-exercises", detail=True, parent="training"),
           page("exercises/:id", "Exercise", element="hercules-exercise", detail=True, parent="training"),
           page("history", "History", element="hercules-history", detail=True, parent="training"),
           page("history/:id", "Training", element="hercules-session", detail=True, parent="training"),
           page("progress", "Progress", element="hercules-progress", detail=True, parent="training"),
           page("body", "Body", element="hercules-body", detail=True, parent="training")],
    widgets=[widget("next", "Next workout", element="hercules-next-widget", sizes=["m", "l"], auto=True,
                    open_page="training", icon="dumbbell"),
             widget("week", "Training week", element="hercules-week-widget", sizes=["s", "m", "l"],
                    auto=True, open_page="progress", icon="calendar"),
             widget("done", "Done today", element="hercules-quick-widget", sizes=["m", "l"], open_page="plans",
                    icon="check"),
             widget("record", "Recent records", element="hercules-prs-widget", sizes=["m", "l"], open_page="progress",
                    icon="trophy"),
             widget("exercise", "Exercise progress", element="hercules-exercise-widget", sizes=["m", "l", "xl"],
                    params={"exercise": {"type": "string", "label": "Exercise (name)"}}, open_page="exercises",
                    icon="chart"),
             widget("muscles", "Volume per muscle", element="hercules-volume-widget", sizes=["m", "l"],
                    params={"weeks": {"type": "int", "label": "Weeks", "default": 4}}, open_page="progress",
                    icon="chart"),
             widget("weight", "Body weight", element="hercules-weight-widget", sizes=["s", "m", "l"], open_page="body",
                    icon="scale"),
             widget("live", "Workout in progress", element="hercules-live-widget", sizes=["m", "l"],
                    open_page="live", icon="timer")],
    quick_actions=[
        quick_action("done", "Mark done", "POST", f"{API}/quick/{{id}}", icon="check", group="Training",
                     source=f"{API}/quick/templates", undo={"method": "DELETE", "path": f"{API}/quick/{{id}}"},
                     favorite=True, order=30),
        quick_action("start", "Start today's workout", "POST", f"{API}/sessions/start-next", icon="play",
                     group="Training", order=31),
        quick_action("weight", "Log body weight", "POST", f"{API}/quick-bodyweight", icon="scale",
                     group="Training", params={"weight": {"type": "float", "label": "Weight (kg)"}}, order=32),
        quick_action("run", "I went running", "POST", f"{API}/activities/quick-run", icon="run", group="Training",
                     params={"km": {"type": "float", "label": "Km (optional)"}},
                     undo={"method": "DELETE", "path": f"{API}/activities/quick-run"}, order=34),
        quick_action("skip", "Skip today", "POST", f"{API}/days/skip", icon="skip", group="Training",
                     undo={"method": "DELETE", "path": f"{API}/days/skip"}, order=33),
    ],
)
app.include_router(ui.router())
app.include_router(settings.router())

# ── export / import (hestia_common.transfer; reminder and adaptation rows are runtime state) ────────────────
transfer = Transfer("hercules", hub, sections=[
    StoreSection("exercises", "Exercises", store, ["exercise"], icon="dumbbell"),
    StoreSection("plans", "Workouts and programs", store, ["template", "program"], icon="list",
                 depends_on=["exercises"]),
    StoreSection("sessions", "Sessions", store, ["session", "set"], item_kinds=["session"], icon="history",
                 title=lambda r: r["data"].get("name") or tr("Session"),
                 subtitle=lambda r: str(r["data"].get("started_at") or r.get("at") or "")[:10],
                 depends_on=["exercises", "plans"]),
    StoreSection("activities", "Activities", store, ["activity", "activity_plan"], icon="play",
                 title=lambda r: activity_label(str(r["data"].get("kind") or "")),
                 subtitle=lambda r: str(r["data"].get("date") or r["data"].get("week_from") or "")[:10]),
    StoreSection("measures", "Measurements", store, ["measurement"], icon="scale",
                 title=lambda r: f"{r['data'].get('kind')}: {r['data'].get('value')} {r['data'].get('unit') or ''}"),
    StoreSection("goals", "Goals and plans", store, ["goal", "plan"], icon="target",
                 title=lambda r: r["data"].get("label") or r["data"].get("note") or r["data"].get("date") or r["id"],
                 depends_on=["exercises", "plans"]),
    StoreSection("limits", "My limits", store, ["limit"], icon="alert", title=lambda r: tr(catalog.JOINTS.get(r["data"].get("area")) or catalog.MUSCLES.get(r["data"].get("area")) or "Limit")),
    StoreSection("feedback", "Check-ins and notes", store, ["checkin", "feedback"], icon="note",
                 title=lambda r: r["data"].get("text") or r["data"].get("free_text") or "Check-in",
                 depends_on=["exercises", "sessions"]),
])
app.include_router(transfer.router())


# ── display blocks: how Telegram shows a result without the model (hestia_common.display) ──
def _summary_display(s: dict) -> dict:
    act = s.get("active_session")
    acts = ([action(tr("Log set"), "fitness_log_sets", style="primary"), action(tr("Finish"), "fitness_finish_session")]
            if act else [action(tr("f::Start"), "fitness_start_session", style="primary"), action(tr("How I feel"), "fitness_checkin")])
    lines = s.get("lines") or [x for x in str(s.get("text") or "").split(" · ") if x]
    return display(tr("Training"), subtitle=tr("In progress: {0}", tr(str(act['name'] or "Training"))) if act else "",
                   lines=[x for x in lines if not (act and x.startswith(tr("In progress: {0}").split("{0}")[0]))],
                   actions=acts + [action(tr("History"), "fitness_history")],
                   tone="warning" if "deload_suggested" in (s.get("flags") or []) else "")


def _next_display(n: dict) -> dict:
    t = n.get("template")
    if not t:
        return display(tr("Today's workout"), lines=[n.get("reason") or tr("No workout scheduled.")],
                       actions=[action(tr("My plans"), "fitness_templates")])
    def _target(pairs: list) -> str:
        kg = [w for w, _ in pairs if w]
        reps = [r for _, r in pairs if r]
        return " · ".join(x for x in (f"{_kg(max(kg))}" if kg else "", tr("{0} reps", reps[0]) if reps else "") if x)
    items = [item(tr(p["exercise"] or "Exercise"), [tr("{0} sets", p['sets']), _target(p.get("target") or [])])
             for p in n.get("plan") or []]
    minutes = n.get("estimated_minutes")
    subtitle = " · ".join(x for x in (n.get("reason") or "", f"{minutes} min" if minutes else "") if x)
    acts = [] if n.get("rest_day") else [action(tr("f::Start"), "fitness_start_session", {"template": t["name"]}, style="primary"),
                                         action(tr("Adapt to how I am"), "fitness_adapt_today")]
    return display(t["name"], subtitle=subtitle, items=items,
                   actions=acts + [action(tr("Move"), "fitness_postpone"), action(tr("Skip today"), "fitness_skip_day")])


def _kg(value) -> str:
    try:
        return localized(f"{float(value):g} kg")
    except (TypeError, ValueError):
        return ""


# ── MCP tools (domain fitness; Oracle calls them, the logic stays here) ─────
def _t(fn):
    def run(**kw):
        try:
            return fn(**{k: v for k, v in kw.items() if v is not None})
        except (domain.Invalid, NotFound, Conflict) as exc:
            return {"error": str(exc), **(getattr(exc, "detail", {}) or {})}
    return run


try:
    from hestia_common.mcp_helpers import MCPTool, create_mcp_router, mount_missing_rest_routes, undo

    def _summary() -> dict:
        s = _summary_with_plan()
        return {"text": s["text"], "planned": s.get("planned"), "goals": s["goals"], "flags": s["flags"], "stalls": s["stalls"],
                "recent_prs": s["recent_prs"], "active_session": s["active_session"],
                "display": _summary_display(s)}

    def _next(wish: str = "") -> dict:
        return _next_with_plan(slim=True, wish=wish)

    def _history(days: int = 30, exercise: str = "", limit: int = 20) -> dict:
        ex_id = ""
        if exercise:
            ex = hercules._find_exercise(exercise, hercules.store.items("exercise"))
            if not ex:
                return {"error": tr("exercise '{0}' not found", exercise)}
            ex_id = ex["id"]
        return {"sessions": hercules.history(days=days, exercise_id=ex_id, limit=limit)}

    def _exercise_stats(exercise: str = "") -> dict:
        ex = hercules._find_exercise(exercise, hercules.store.items("exercise"))
        if not ex:
            return {"error": tr("exercise '{0}' not found", exercise)}
        d = hercules.exercise_detail(ex["id"])
        return {"exercise": ex["name"], "records": d["records"], "stall": d["stall"],
                "last_sessions": [{k: h[k] for k in ("date", "top_weight", "top_reps", "best_e1rm", "sets", "volume")}
                                  for h in d["history"][:8]]}

    def _search(query: str = "", muscle: str = "") -> dict:
        return {"items": [{"id": e["id"], "name": e["name"], "equipment": e["equipment"],
                           "muscles": e["primary_muscles"]} for e in hercules.exercises(query, muscle)[:15]]}

    def _templates() -> dict:
        return {"items": [{"id": t["id"], "name": t["name"], "exercises": t["exercise_names"],
                           "minutes": t["estimated_minutes"], "last_done": t["last_done"]} for t in hercules.templates()]}

    def _start(template: str = "") -> dict:
        tid = None
        if template:
            match = hercules.find_template(template)
            if not match:
                return {"error": tr("plan '{0}' not found", template)}
            tid = match["id"]
        else:
            tid = (hercules.next_workout().get("template") or {}).get("id")
        s = hercules.start_session(tid)
        return {"session_id": s["id"], "name": s["name"], "exercises": [b["exercise"].get("name") for b in s["blocks"]]}

    def _log(text: str = "", date: str = "") -> dict:
        if date:
            out = after.sets_done(text, date)
            signals.changed()
            return out
        r = hercules.log_sets_text(None, text)
        return {"logged": r["logged"], "unknown": r["unknown"], "session_id": r["session_id"], "sets_now": r.get("sets_now") or []}

    def _fix_set(exercise: str = "", number: int | None = None, weight: float | None = None, reps: int | None = None, remove: bool = False) -> dict:
        out = hercules.fix_set(exercise, number, weight=weight, reps=reps, remove=remove)
        signals.changed()
        return out

    def _finish(notes: str = "", effort: int | None = None) -> dict:
        act = hercules.active_session()
        if not act:
            return {"error": tr("no workout in progress")}
        d = hercules.finish_session(act["id"], notes=notes or None, perceived_effort=effort)
        signals.changed()
        return {"summary": d.get("summary"), "prs": d.get("prs")}

    def _checkin(energy: int | None = None, sleep: int | None = None, soreness: list | None = None,
                 pain_areas: list | None = None, time_minutes: int | None = None, free_text: str = "") -> dict:
        row = hercules.checkin({"energy": energy, "sleep": sleep, "soreness": soreness or [], "pain_areas": pain_areas or [],
                                "time_minutes": time_minutes, "free_text": free_text})
        signals.changed()
        return {"saved": True, "checkin": row}

    def _adapt(energy: int | None = None, time_minutes: int | None = None, pain_areas: list | None = None,
               soreness: list | None = None, equipment_missing: list | None = None, intent: str = "",
               free_text: str = "") -> dict:
        readiness = {k: v for k, v in {"energy": energy, "time_minutes": time_minutes, "pain_areas": pain_areas,
                                       "soreness": soreness, "free_text": free_text}.items() if v}
        r = hercules.adapt_today(readiness, intent=intent, equipment_missing=equipment_missing)
        return {k: r[k] for k in ("adaptation_id", "name", "trace", "warnings", "minutes_before", "minutes_after",
                                  "plan_text")}

    def _apply(adaptation_id: str = "") -> dict:
        d = hercules.apply_adaptation(adaptation_id)
        return {"session_id": d["id"], "name": d["name"], "exercises": [b["exercise"].get("name") for b in d["blocks"]]}

    def _restore() -> dict:
        d = hercules.restore_today()
        return {"session_id": d["id"], "exercises": [b["exercise"].get("name") for b in d["blocks"]]}

    def _skip(date: str = "", note: str = "") -> dict:
        return hercules.skip_day(date or None, note)

    def _postpone(to: str = "", date_from: str = "") -> dict:
        return hercules.postpone(to, date_from or None)

    def _feedback(text: str = "", tags: list | None = None, exercise: str = "") -> dict:
        ex = hercules._find_exercise(exercise, hercules.store.items("exercise")) if exercise else None
        act = hercules.active_session()
        last = (hercules.data().sessions or [None])[-1]
        sid = (act or last or {}).get("id")
        return hercules.feedback({"text": text, "tags": tags or [], "exercise_id": ex["id"] if ex else None,
                                  "session_id": sid, "source": "assistant"})

    def _edit_template(template: str = "", changes: dict | None = None, remove_exercise: str = "",
                       add_exercise: str = "", sets: int | None = None, reps_min: int | None = None,
                       reps_max: int | None = None, per_side: bool | None = None, tempo: str = "", hold_s: int | None = None) -> dict:
        match = hercules.find_template(template)
        if not match:
            return {"error": tr("plan '{0}' not found", template)}
        t = dict(match)
        exs = hercules.store.items("exercise")
        items = list(t.get("items") or [])
        if remove_exercise:
            ex = hercules._find_exercise(remove_exercise, exs)
            if not ex or not any(i["exercise_id"] == ex["id"] for i in items):
                return {"error": tr("exercise '{0}' not found", remove_exercise)}
            items = [i for i in items if i["exercise_id"] != ex["id"]]
        if add_exercise:
            ex = hercules._find_exercise(add_exercise, exs)
            if not ex:
                return {"error": tr("exercise '{0}' not found", add_exercise)}
            n = sets or 3
            new = {"exercise_id": ex["id"], "sets": [{"reps_min": reps_min or 8, "reps_max": reps_max or 12, "per_side": per_side, "tempo": tempo, "hold_s": hold_s}
                                                     for _ in range(n)]}
            old = next((i for i in items if i["exercise_id"] == ex["id"]), None)
            if old:                             # already in the plan: it gets the new sets, never a second copy
                items[items.index(old)] = {**old, **new}
            else:
                items.append(new)
        t["items"] = items
        if changes:
            t.update({k: v for k, v in changes.items() if k in ("name", "notes", "folder", "favorite")})
        saved = hercules.save_template(t, by_assistant=True)
        return {"saved": True, "template": saved["name"], "revision": saved.get("revision"),
                "exercises": [next((e["name"] for e in exs if e["id"] == i["exercise_id"]), "?") for i in saved["items"]],
                "undo": "fitness_undo_template"}

    def _undo_template(template: str = "") -> dict:
        match = hercules.find_template(template)
        if not match:
            return {"error": tr("plan '{0}' not found", template)}
        return {"restored": hercules.undo_template(match["id"])["name"]}

    def _measure(value: float = 0, kind: str = "bodyweight") -> dict:
        return hercules.log_measurement(kind, value)

    def _goal(times: int = 3, per: str = "week", scope: str = "any", target: str = "", active: bool = True) -> dict:
        target_id = None
        if scope == "template":
            target_id = (hercules.find_template(target) or {}).get("id")
        elif scope == "muscle":
            target_id = muscle_key(target)
            if not target_id:
                return {"error": tr("I don't know the muscle «{0}».", target)}
        existing = next((g for g in hercules.store.items("goal") if g.get("scope") == scope and g.get("target_id") == target_id), None)
        return hercules.save("goal", {"times": times, "per": per, "scope": scope, "target_id": target_id, "active": active},
                             id=existing["id"] if existing else None)

    def _plan_activity(kind: str = "run", times: int = 1, place: str = "", minutes: int = 45, week: str = "") -> dict:
        return activities.propose(kind, times, place, minutes, week)

    def _confirm_activity(plan_id: str = "", slots: list | None = None) -> dict:
        return activities.confirm(plan_id, slots or None)

    def _log_activity(kind: str = "run", date: str = "", minutes: int | None = None, km: float | None = None,
                      note: str = "", hr_avg: int | None = None, hr_max: int | None = None) -> dict:
        return activities.log(kind, date, minutes, km, note, hr_avg=hr_avg, hr_max=hr_max)

    def _limits(area: str = "", level: str = "", note: str = "", until: str = "", remove: bool = False) -> dict:
        """What he cannot do: with no words it shows them, with a part of the body it writes or takes away that one."""
        undone = None
        if area and remove:
            old = hercules.find_limit(area)
            hercules.delete("limit", old["id"])
            undone = undo("fitness_limits", area=old["area"], level=old["level"], note=old["note"], until=old.get("until") or "")
        elif area:
            new = hercules.save_limit({k: v for k, v in {"area": area, "level": level, "note": note, "until": until}.items() if v})
            undone = undo("fitness_limits", area=new["area"], remove=True)
        rows = hercules.limits()
        return {"items": rows, **({"saved": True, "undo": undone} if undone else {}), "display": display(tr("My limits"), items=[
            item(x["name"], [x["level_name"], x["note"]]) for x in rows], lines=[] if rows else [tr("None: tell me what hurts or what you must not do.")],
            actions=[action(tr("Add"), "fitness_limits", style="primary")])}

    def _activities_week() -> dict:
        return activities.week()

    def _activity_outcome(plan_id: str = "", slot_id: str = "", outcome: str = "done", to: str = "") -> dict:
        if outcome == "missed":
            return activities.slot_missed(plan_id, slot_id)
        if outcome == "moved":
            return activities.slot_moved(plan_id, slot_id, to)
        return activities.slot_done(plan_id, slot_id)

    def _done(workout: str = "", same: bool = False, changes: str = "", effort: str = "", minutes: int | None = None, km: float | None = None,
              date: str = "") -> dict:
        t = hercules.find_template(workout) if workout else None
        kind = kind_of(workout) if workout and not t else ""
        if kind == "other":
            return {"error": tr("I don't know the workout «{0}».", workout), "workouts": [x["name"] for x in hercules.templates()],
                    "hint": "exercises done without one of these plans: fitness_log_sets with their sets and the date"}
        if not kind and not (same or changes):
            v = after.view((t or {}).get("id") or "")
            return {"saved": False, "ask": "was it this workout? all the same as last time, or what changed? easy, right or hard?", "workout": v["name"],
                    "last_time": [{"exercise": e["name"], "sets": e["sets"]} for e in v["exercises"]], "other_workouts": [w["name"] for w in v["workouts"]]}
        tid = (t or {}).get("id") or (after.view()["chosen"] if not kind else "")
        out = after.save({"template_id": tid, "kind": kind, "changes": changes, "effort": effort, "minutes": minutes, "km": km, "date": date})
        signals.changed()
        return out

    def _cancel_activity(plan_id: str = "") -> dict:
        return activities.cancel(plan_id)

    S = {"type": "string"}
    I = {"type": "integer"}
    L = {"type": "array", "items": {"type": "string"}}
    _tools = [
        MCPTool(name="fitness_summary", description=("Training at a glance: next workout, goal (e.g. 2/3 this week), recent records, plateaus, "
                                                     "low-energy signals. Use it first for any question about gym/training."), parameters={"type": "object", "properties": {}},
                handler=_t(_summary), title="Workout summary", path=f"{API}/summary", clients=["telegram", "ui"],
                telegram_group="training",
                telegram={"section": "Today", "summary": True}),
        MCPTool(name="fitness_next_workout", description=("What to train today («what do I train?»): the workout with exercises, suggested weights and the reason. Without a fixed programme it is "
                "advice from the last days: what rested, what is still tired, his limits; rest_day = better to rest; choices = his other workouts and why. "
                "wish = the muscles he wants today («legs»)."), parameters={"type": "object", "properties": {"wish": S}},
                handler=_t(_next), title="Today's workout", path=f"{API}/next", clients=["telegram", "ui"],
                telegram_group="training",
                telegram={"section": "Today", "primary": 2}),
        MCPTool(name="fitness_history", description="Past workouts (days back, exercise filter).",
                parameters={"type": "object", "properties": {"days": I, "exercise": S, "limit": I}},
                handler=_t(_history), title="Workout history", path=f"{API}/sessions", clients=["ui"],
                telegram_visible=False, telegram_group="training",
                telegram={"section": "History and statistics", "label": "History"}),
        MCPTool(name="fitness_exercise_stats", description="Records and trend of an exercise (estimated max, top weight, last sessions, plateau).", parameters={"type": "object", "properties": {"exercise": S},
                                                                       "required": ["exercise"]},
                handler=_t(_exercise_stats), title="Exercise statistics", path=f"{API}/records", clients=["ui"],
                telegram_visible=False, telegram_group="training",
                telegram={"section": "History and statistics"}),
        MCPTool(name="fitness_search_exercises", description="Search exercises in the catalogue (name or muscle: chest, shoulders, arms, back, core, legs).", parameters={"type": "object", "properties": {"query": S, "muscle": S}},
                handler=_t(_search), title="Search exercises", path=f"{API}/exercises", clients=["ui"],
                telegram_visible=False, telegram_group="training",
                telegram={"section": "Workout plans"}),
        MCPTool(name="fitness_templates", description="The user's workout templates with exercises and duration.",
                parameters={"type": "object", "properties": {}}, handler=_t(_templates), title="Workout plans",
                path=f"{API}/templates", clients=["telegram", "ui"], telegram_group="training",
                telegram={"section": "Workout plans", "primary": 5}),
        MCPTool(name="fitness_start_session", description="Start a workout (template by name, empty = today's).",
                parameters={"type": "object", "properties": {"template": S}}, handler=_t(_start),
                title="Start workout", method="POST", path=f"{API}/sessions", clients=["telegram", "ui"],
                telegram_group="training",
                telegram={"section": "Today", "primary": 1}),
        MCPTool(name="fitness_log_sets", description=("Log sets in the workout in progress from text: 'bench 80x8, 80x8, 77.5x7; pull up 8, 7, 6'. "
                                                      "Weight x reps (x sets), optional @RPE: 4 sets of 8 with 60 kg = 'bench 60x8x4'. They tell it afterwards («yesterday I did bench 4x8 with 60»): "
                                                      "`date` = the day they did it, and it is saved as a finished workout of that day."),
                parameters={"type": "object", "properties": {"text": S, "date": S}, "required": ["text"]}, handler=_t(_log),
                title="Log set", method="POST", path=f"{API}/sessions/log-text", clients=["telegram", "ui"],
                telegram_group="training",
                telegram={"section": "Today"}),
        MCPTool(name="fitness_fix_set", description=("Correct a set already logged, or take it away («the second one was 7 reps», «remove the last "
                                                     "one»): number from 1, empty = the last. Never log it again with fitness_log_sets: that adds one."),
                parameters={"type": "object", "properties": {"exercise": S, "number": I, "weight": {"type": "number"}, "reps": I,
                                                             "remove": {"type": "boolean"}}}, handler=_t(_fix_set),
                title="Correct a set", method="POST", path=f"{API}/sessions/fix-set", clients=["telegram", "ui"],
                telegram_group="training", telegram={"section": "Today"}),
        MCPTool(name="fitness_finish_session", description="Finish the workout in progress: summary and new records.",
                parameters={"type": "object", "properties": {"notes": S, "effort": I}}, handler=_t(_finish),
                title="End workout", method="POST", path=f"{API}/sessions/{{id}}/finish",
                clients=["telegram", "ui"], telegram_group="training",
                telegram={"section": "Today"}),
        MCPTool(name="fitness_log_done", description=("The owner trained with the gym's app and tells how it went. Call it first with only the workout "
                                                      "(name of a plan, or run, bike, walk, swim, stretch; empty = the likely one): it gives last time's "
                                                      "weights to ask about, in one short question. Then save: same=true if nothing changed, or changes in "
                                                      "his words ('bench 62.5, row 4x10'), effort easy|right|hard. Also for another day (date)."),
                parameters={"type": "object", "properties": {"workout": S, "same": {"type": "boolean"}, "changes": S,
                                                             "effort": {"type": "string", "enum": ["easy", "right", "hard"]},
                                                             "minutes": I, "km": {"type": "number"}, "date": S}},
                handler=_t(_done), title="I trained", method="POST", path=f"{API}/done", clients=["telegram", "ui"],
                telegram_group="training", telegram={"section": "Today", "primary": 3}),
        MCPTool(name="fitness_checkin", description=("Save how the user feels today: energy 1-5, sleep 1-5, soreness, pain (shoulder, knee, back…), minutes available."),
                parameters={"type": "object", "properties": {"energy": I, "sleep": I, "soreness": L, "pain_areas": L,
                                                             "time_minutes": I, "free_text": S}},
                handler=_t(_checkin), title="How are you today", method="POST", path=f"{API}/checkin", clients=["ui"],
                telegram_visible=False, telegram_group="training",
                telegram={"section": "Today", "label": "Check-in"}),
        MCPTool(name="fitness_adapt_today", description=("Propose today's workout adapted to how the user feels (energy 1-5, minutes, pain, soreness, "
                                                         "missing equipment, intent lighter|shorter|harder). It does NOT apply it: show the user 'trace' "
                                                         "and ask if it is fine; on yes call fitness_apply_adaptation. Never advise training through "
                                                         "pain."),
                parameters={"type": "object", "properties": {"energy": I, "time_minutes": I, "pain_areas": L,
                                                             "soreness": L, "equipment_missing": L, "intent": S,
                                                             "free_text": S}},
                handler=_t(_adapt), title="Adapt workout", method="POST", read_only=True, path=f"{API}/adapt", clients=["ui"],
                telegram_visible=False, telegram_group="training",
                telegram={"section": "Today"}),
        MCPTool(name="fitness_apply_adaptation", description="Apply the proposed adaptation (only after the user's yes); without adaptation_id the latest one of today.",
                parameters={"type": "object", "properties": {"adaptation_id": S}},
                handler=_t(_apply), title="Apply adaptation", method="POST", path=f"{API}/adapt/apply",
                clients=["ui"], telegram_visible=False, telegram_group="training",
                telegram={"section": "Today"}),
        MCPTool(name="fitness_restore_today", description="Restore today's original workout template (undo the adaptation).",
                parameters={"type": "object", "properties": {}}, handler=_t(_restore), title="Restore today's plan",
                method="POST", path=f"{API}/restore", clients=["ui"], telegram_visible=False, telegram_group="training",
                telegram={"section": "Today"}),
        MCPTool(name="fitness_skip_day", description="Mark a day's workout as skipped (default today).",
                parameters={"type": "object", "properties": {"date": S, "note": S}}, handler=_t(_skip),
                title="Skip workout", method="POST", path=f"{API}/days/skip", clients=["telegram", "ui"],
                telegram_group="training",
                telegram={"section": "Today", "primary": 6, "label": "Skip today"}),
        MCPTool(name="fitness_postpone", description="Move today's workout (or date_from's) to the day 'to' (YYYY-MM-DD).",
                parameters={"type": "object", "properties": {"to": S, "date_from": S}, "required": ["to"]},
                handler=_t(_postpone), title="Move workout", method="POST", path=f"{API}/days/postpone",
                clients=["ui"], telegram_visible=False, telegram_group="training",
                telegram={"section": "Today"}),
        MCPTool(name="fitness_feedback", description=("Save feedback on the workout or an exercise. tags: too_heavy, too_light, pain, great, tired, "
                                                      "bored, short_time, technique. The rules use it next time."),
                parameters={"type": "object", "properties": {"text": S, "tags": L, "exercise": S}}, handler=_t(_feedback),
                title="How the workout went", method="POST", path=f"{API}/feedback", clients=["ui"],
                telegram_visible=False, telegram_group="training",
                telegram={"section": "Today", "label": "Feedback"}),
        MCPTool(name="fitness_edit_template", description=("Edit a workout template: remove/add an exercise, sets and reps (add_exercise with one already there changes its sets and reps; per_side, tempo like 3-1-1-0, hold_s = seconds held). Only after the user said yes in "
                                                           "chat. Undoable with fitness_undo_template."),
                parameters={"type": "object", "properties": {"template": S, "remove_exercise": S, "add_exercise": S,
                                                             "sets": I, "reps_min": I, "reps_max": I, "per_side": {"type": "boolean"}, "tempo": S, "hold_s": I,
                                                             "changes": {"type": "object"}}, "required": ["template"]},
                handler=_t(_edit_template), title="Edit plan", method="PUT", path=f"{API}/templates/{{id}}",
                clients=["ui"], telegram_visible=False, telegram_group="training",
                telegram={"section": "Workout plans"}),
        MCPTool(name="fitness_undo_template", description="Undo the last change to a workout template.",
                parameters={"type": "object", "properties": {"template": S}, "required": ["template"]},
                handler=_t(_undo_template), title="Undo plan change", method="POST",
                path=f"{API}/templates/{{id}}/undo", clients=["ui"], telegram_visible=False, telegram_group="training",
                telegram={"section": "Workout plans"}),
        MCPTool(name="fitness_limits", description=("The user's physical limits (what hurts or must not be done), respected by every suggestion. No arguments = show "
                                                    "them. area = joint or muscle (shoulder, lower_back, knee…), level avoid|careful, note, until = last day if it "
                                                    "is only for a while; remove=true takes it away. For a pain of today only: fitness_checkin."),
                parameters={"type": "object", "properties": {"area": S, "level": {"type": "string", "enum": ["careful", "avoid"]}, "note": S, "until": S,
                                                             "remove": {"type": "boolean"}}},
                handler=_t(_limits), title="My limits", method="POST", path=f"{API}/limits", clients=["telegram", "ui"], telegram_group="training",
                telegram={"section": "Goals and body"}),
        MCPTool(name="fitness_log_measurement", description="Log body weight (kg) or a measurement (kind: waist, chest, arm, thigh, body_fat…).", parameters={"type": "object", "properties": {
                    "value": {"type": "number"}, "kind": S}, "required": ["value"]},
                handler=_t(_measure), title="Log weight", method="POST", path=f"{API}/measurements",
                clients=["telegram", "ui"], telegram_group="training",
                telegram={"section": "Goals and body", "primary": 3}),
        MCPTool(name="fitness_set_goal", description=("Set a training goal: times per day|week|month; scope any, template (target = template name) or "
                                                      "muscle (chest, shoulders, arms, back, core, legs)."),
                parameters={"type": "object", "properties": {"times": I, "per": S, "scope": S, "target": S,
                                                             "active": {"type": "boolean"}}, "required": ["times"]},
                handler=_t(_goal), title="Workout goal", method="POST", path=f"{API}/goals", clients=["ui"],
                telegram_visible=False, telegram_group="training",
                telegram={"section": "Goals and body"}),
        MCPTool(name="fitness_plan_activity", description=("Intention of an outdoor activity («I feel like running twice this week»): kind "
                                                           "run|bike|walk|swim|other, times, place (name of a saved place or a city; empty = Home), "
                                                           "minutes, week (empty = this one, 'next' = next). Proposes the best moments from weather and "
                                                           "commitments; does NOT write the calendar: show the moments and ask for confirmation."),
                parameters={"type": "object", "properties": {"kind": S, "times": I, "place": S, "minutes": I, "week": S}},
                handler=_t(_plan_activity), title="Schedule task", method="POST",
                path=f"{API}/activities/propose", clients=["telegram", "ui"], telegram_group="training",
                telegram={"section": "Activity"}),
        MCPTool(name="fitness_confirm_activity", description=("Confirm the proposed intention (after the user's yes): slots = numbers of the moments to keep "
                                                              "or ISO times the user chose (empty = all). Creates the events in the «Workouts» calendar and "
                                                              "asks after each outing whether it was done."),
                parameters={"type": "object", "properties": {"plan_id": S, "slots": L}, "required": ["plan_id"]},
                handler=_t(_confirm_activity), title="Confirm task", method="POST",
                path=f"{API}/activities/{{plan_id}}/confirm", clients=["ui"], telegram_visible=False,
                telegram_group="training",
                telegram={"section": "Activity"}),
        MCPTool(name="fitness_log_activity", description=("Log an activity done («I ran 5 km»): kind, date (empty = today), minutes, km, note, hr_avg and hr_max (beats per minute). The pace is computed. Closes the planned moment of that day if there is one."),
                parameters={"type": "object", "properties": {"kind": S, "date": S, "minutes": I,
                                                             "km": {"type": "number"}, "note": S, "hr_avg": I, "hr_max": I}},
                handler=_t(_log_activity), title="Log activity", method="POST", path=f"{API}/activities/log",
                clients=["telegram", "ui"], telegram_group="training",
                telegram={"section": "Activity", "primary": 4}),
        MCPTool(name="fitness_activities", description=("Outdoor activities of this week: intentions with progress (e.g. Running 1/2), planned moments and "
                                                        "activities done."),
                parameters={"type": "object", "properties": {}}, handler=_t(_activities_week),
                title="This week's tasks", path=f"{API}/activities", clients=["telegram", "ui"],
                telegram_group="training",
                telegram={"section": "Activity"}),
        MCPTool(name="fitness_activity_outcome", description=("Outcome of a planned moment: outcome done|missed|moved (to = new ISO time; empty = the best one "
                                                              "left in the week)."),
                parameters={"type": "object", "properties": {"plan_id": S, "slot_id": S, "outcome": S, "to": S},
                            "required": ["plan_id", "slot_id"]},
                handler=_t(_activity_outcome), title="Task outcome", method="POST",
                path=f"{API}/activities/{{plan_id}}/slots/{{slot_id}}/done", clients=["ui"], telegram_visible=False,
                telegram_group="training",
                telegram={"section": "Activity"}),
        MCPTool(name="fitness_cancel_activity", description="Cancel an intention (removes its future events from the calendar).",
                parameters={"type": "object", "properties": {"plan_id": S}, "required": ["plan_id"]},
                handler=_t(_cancel_activity), title="Cancel task", method="DELETE",
                path=f"{API}/activities/{{plan_id}}", clients=["ui"], telegram_visible=False,
                telegram_group="training",
                telegram={"section": "Activity"}),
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
                    n = typed_number(v)
                    kw[k] = v if n is None else n
                elif typ == "boolean":
                    kw[k] = is_yes(v)
                elif typ == "array":
                    kw[k] = [x.strip() for x in v.split(",") if x.strip()]
            return inner(**{k: v for k, v in kw.items() if k in props})
        return run

    for _tool in _tools:
        # one REST path per tool whose arguments are exactly the tool's (served by mount_missing_rest_routes)
        _tool.path = f"{API}/tools/{_tool.name.removeprefix('hercules_')}"
        _tool.handler = _coerced(_tool)
    app.include_router(create_mcp_router(_tools, service_name="hercules"))
except ModuleNotFoundError:
    logger.info("event=mcp_router_skipped service=hercules reason=hestia_common_not_available")

app.include_router(create_log_control_router("hestia_hercules"))
try:
    mount_missing_rest_routes(app, _tools, service_name="hercules")
except NameError:
    pass


# ── Hub registration ─────────────────────────────────────────────────────────
def _registration() -> dict:
    caps = {"when_to_use": "gym, workouts, plans, exercises and outdoor activities", "manual": "Workout plans and sessions, exercise progress, outdoor activities with weather. The weekly plan comes from the coach.",
            "mcp_endpoint": f"{SERVICE_BASE_URL.rstrip('/')}/mcp", "module_tool_domains": ["fitness"],
            "context_endpoint": "/api/module/context", **recap.capabilities(), **day_capabilities(),
            **llm_capabilities(LLM_USECASES), "attachment_handlers": ATTACHMENT_HANDLERS,
            **feed_capabilities({"wearable.daily": f"{API}/wearable"})}
    try:
        caps.update(ui.capabilities(SERVICE_BASE_URL))
        caps.update(transfer.capabilities())
    except Exception as exc:
        logger.warning("[🔄] event=hercules_ui_manifest_failed error=%s fallback=no_ui", exc)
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
    """Load the mirror and seed the catalog in the background (never block startup on Archive)."""
    import time
    for attempt in range(1, 1000):
        try:
            if store.refresh(force=True):
                hercules.ensure_catalog()
                signals.changed()           # time-based facts may have moved while the service was down
                return
        except Exception as exc:
            logger.warning("[🔄] event=hercules_warmup_failed attempt=%d error=%s", attempt, exc)
        time.sleep(min(60, 5 * attempt))


@app.on_event("startup")
def startup():
    try:
        _register()
    except Exception as exc:
        logger.warning("[🔄] event=hub_registration_failed_non_fatal error=%s", exc)
    from hestia_common.startup_utils import start_hub_keepalive
    start_hub_keepalive(_register, logger=logger, name="hercules-hub-keepalive")
    settings.start()
    agenda.register_async(_agenda_rules)
    threading.Thread(target=_warm_up, daemon=True, name="hercules-warmup").start()
