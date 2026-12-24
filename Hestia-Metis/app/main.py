"""Hestia-Metis — Continuous Improvement Organ.

Single responsibility: turn graded interactions into better models,
measure the improvement, and tell you when to switch.

Operates on the system's trajectory over time — unlike Argus (now),
Athena (next), Oracle (execute), Hephaestus (fix).
"""
import json
import logging
import os
import threading
import time
from pathlib import Path
import sys

import requests
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .core.hub_client import HubClient
from .core import dataset_builder
from .core.insights import build_insights
from .core.metis_settings import review_auto_accept, review_batch, settings as metis_settings, traces_keep_days
from .core.export import Exporter
from .core.review import USE_CASE as REVIEW_USE, Review
from .core.traces import Traces
from .core.usage import CLIENTS, IDEAS_USE, Usage
from hestia_common import input_errors
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

# ── Shared imports ────────────────────────────────────────────────────────────
try:
    from hestia_common.logging_utils import create_log_control_router, setup_service_logging
except ModuleNotFoundError:
    _workspace_root = Path(__file__).resolve().parents[2]
    _shared_pkg = _workspace_root / "Hestia-Shared"
    if str(_shared_pkg) not in sys.path:
        sys.path.insert(0, str(_shared_pkg))
    from hestia_common.logging_utils import create_log_control_router, setup_service_logging
from hestia_common.agenda_client import AgendaClient, daily_window, job_rule
from hestia_common.display import action, display, file, item
from hestia_common.module_kit import Hub as RoutedHub, Invalid, Store, StoreUnavailable
from hestia_common.oracle_usecases import capabilities as llm_capabilities, usecase
from hestia_common.presence_client import PresenceClient
from hestia_common.plugin_client import PluginClient, page

logger, log_buffer = setup_service_logging("hestia_metis")

# ── Config ────────────────────────────────────────────────────────────────────
SERVICE_NAME = os.getenv("SERVICE_NAME", "metis")
SERVICE_BASE_URL = os.getenv(
    "SERVICE_BASE_URL", "http://hestia_metis:19014")
SERVICE_VERSION = os.getenv("SERVICE_VERSION", "1.0.0")
SERVICE_TYPE = os.getenv("SERVICE_TYPE", "core")
SERVICE_TAGS = [
    t.strip().lower()
    for t in os.getenv("SERVICE_TAGS", SERVICE_TYPE).split(",")
    if t.strip()
]
SERVICE_TOPOLOGY_TAGS = [
    t.strip().lower()
    for t in os.getenv(
        "SERVICE_TOPOLOGY_TAGS",
        "layer:cognition,domain:improvement,status:alpha",
    ).split(",")
    if t.strip()
]
_HUB_API_URL = os.getenv(
    "HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")

hub = HubClient(_HUB_API_URL)

# ── WebUI plugin (core module, «System» section): Improvement ─────────────
# SPEC docs/work/2026-10-18-core-modules-and-external-mcp §A2/A3. Bundle Hestia-Metis/ui → <dist>/webui/metis.js,
# built in the image and copied outside /code (the compose dev mount of app/ would hide it). Read only:
# insights, datasets and LoRA jobs through the existing /api/metis/ reads; training stays a chat/agenda action.
UI_DIST = os.getenv("METIS_UI_DIST", "/ui/dist")
ui = PluginClient("metis", title="Improvement", icon="flask", color="purple", kind="core", dist=UI_DIST,
                  description="Continuous improvement: where {assistant} gets it wrong, datasets and model training.",
                  version=SERVICE_VERSION)
ui.webui(entry="metis.js", api_prefix="/api/metis/",
         pages=[page("improvement", "Improvement", element="metis-improvement", icon="chart", order=180,
                     help="Where {assistant} answers worst according to your ratings, the collected datasets and the LoRA trainings (planned in the agenda's night window, running, finished).")])

# ── Assistant agenda (Chronos) ────────────────────────────────────────────────
# Training is heavy (GPU/CPU for hours): non-user requests are planned as agenda
# tasks inside the "metis.training" window (default night). The user sees them
# in Hestia's agenda and can move/skip/cancel; user requests start immediately.
WINDOW_TRAINING = "metis.training"
agenda = AgendaClient("metis", _HUB_API_URL)
presence = PresenceClient("metis", _HUB_API_URL)

# ── Usage log, «Now», «Discover» (dossier docs/work/2026-10-24-whole-cindy-brainstorm W6) ─────────────────────
# Taps live in Archive ``metis-store`` (Hub-routed mirror); the suggestion engine is core/usage.py.
usage_store = Store(RoutedHub(_HUB_API_URL), "metis-store", name="metis")
usage = Usage(usage_store, usage_store.hub, tz_name=os.getenv("TZ") or "Europe/Rome", agenda=agenda)
# Training dataset (docs/work/2026-10-30-training-dataset): chat turn traces in Archive ``dataset-store``.
traces = Traces(usage_store.hub, keep_days=traces_keep_days)
# Nightly correction by the teacher model (cloud, personal data masked) + «To review» (D2).
review = Review(usage_store.hub, llm=usage_store.hub.llm, auto_accept=review_auto_accept, batch=review_batch)
exporter = Exporter(usage_store.hub, people=review.people)
REVIEW_AT = "02:30"
# Hours the assistant writes fresh «Now» ideas: only the seed of agenda jobs, the user moves them in the agenda.
IDEAS_AT = ("07:00", "12:30", "18:00")
_DATA_DIR = Path(os.getenv("METIS_DATA_DIR", "/code/data"))
_JOBS_FILE = _DATA_DIR / "lora_jobs.json"
_jobs_lock = threading.Lock()


# Model of Oracle's default «fast» chain: used only when Oracle does not answer.
_ORACLE_GENERIC_DEFAULT = "gemma4:e4b"


def _oracle_generic_model() -> str:
    """Model choice belongs to Oracle: ask it (via Hub) which generic model is in use."""
    model = hub.oracle_model("oracle.general")
    if model:
        return model
    logger.warning("[🔄] event=metis_oracle_model_unknown fallback=%s", _ORACLE_GENERIC_DEFAULT)
    return _ORACLE_GENERIC_DEFAULT


def _agenda_rules() -> list[dict]:
    # 01–06 is only the seed of the agenda window: the user moves/skips it in Hestia's agenda
    # (Chronos owns scheduling; user edits win), so it is neither env nor a Themis setting.
    tz = os.getenv("TZ") or "Europe/Rome"
    return [daily_window(
        WINDOW_TRAINING, "Window to train the models", 1, 6,
        description="Planned LoRA trainings (not requested by you) start here. Move/skip the window to postpone them.")] + [
        job_rule(f"metis.now.{at.replace(':', '')}", "Ideas for «Now»", service="metis",
                 path="/api/metis/now/refresh", recurrence="FREQ=DAILY", start_at=f"2026-01-01T{at}:00", tz=tz,
                 description="The assistant thinks of three useful things for the next hours (and cleans old taps).")
        for at in IDEAS_AT] + [
        job_rule("metis.dataset.review", "Review of the answers for training", service="metis",
                 path="/api/metis/review/run", recurrence="FREQ=DAILY", start_at=f"2026-01-01T{REVIEW_AT}:00", tz=tz,
                 description="A stronger model rereads the day's answers (with your data hidden) and fixes the wrong ones; doubtful cases wait for you in «To review».")]


def _load_jobs() -> dict:
    try:
        return json.loads(_JOBS_FILE.read_text(encoding="utf-8")) if _JOBS_FILE.exists() else {}
    except Exception:
        return {}


def _save_job(job: dict) -> None:
    with _jobs_lock:
        jobs = _load_jobs()
        jobs[job["job_id"]] = {**jobs.get(job["job_id"], {}), **job}
        for old in sorted(jobs, key=lambda k: jobs[k].get("updated_at", ""))[:-200]:
            jobs.pop(old, None)
        try:
            _DATA_DIR.mkdir(parents=True, exist_ok=True)
            _JOBS_FILE.write_text(json.dumps(jobs, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("event=metis_jobs_save_failed error=%s", exc)


def _pid_alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False

# ── Application ───────────────────────────────────────────────────────────────
app = FastAPI(title="Hestia-Metis", version=SERVICE_VERSION)
input_errors.accept(app)   # a wrong date or number from the caller = 422, never a crash
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok", "service": "hestia_metis"}


@app.get("/api/metis/insights")
def metis_insights(limit: int = 500, since: str | None = None):
    """Weak spots from graded feedback (consumed by Athena → Forge proposals)."""
    records = hub.fetch_feedback(limit=limit, since=since)
    if isinstance(records, dict):
        records = records.get("records") or records.get("items") or []
    return {"status": "ok", **build_insights(records if isinstance(records, list) else [])}


@app.get("/api/metis/lora/jobs")
def metis_lora_jobs():
    """Training jobs (scheduled in the agenda, running, finished)."""
    jobs = _load_jobs()
    for job in jobs.values():
        if job.get("status") == "running" and job.get("pid") and not _pid_alive(job["pid"]):
            job["status"] = "finished"
    return {"status": "ok", "window": WINDOW_TRAINING, "count": len(jobs),
            "jobs": sorted(jobs.values(), key=lambda j: j.get("updated_at", ""), reverse=True)}


@app.get("/api/logs")
def get_logs(limit: int = 200, level: str | None = None, contains: str | None = None):
    return {
        "service": "hestia_metis",
        "count": len(log_buffer.query(limit=limit, level=level, contains=contains)),
        "logs": log_buffer.query(limit=limit, level=level, contains=contains),
    }


@app.exception_handler(Invalid)
async def _invalid(_, exc: Invalid):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(StoreUnavailable)
async def _store_down(_, exc: StoreUnavailable):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=503, content={"detail": tr("log not reachable, try again")})


@app.post("/api/metis/usage")
def metis_usage(body: dict):
    """Clients push taps: ``{taps: [{client, kind: tool|page|action, ref, label?, at?}]}`` or one tap."""
    taps = body.get("taps") if isinstance(body.get("taps"), list) else [body]
    return usage.record([t for t in taps if isinstance(t, dict)])


@app.get("/api/metis/usage/stats")
def metis_usage_stats(days: int = 30):
    return usage.stats(max(1, min(days, 365)))


@app.get("/api/metis/usage/recent")
def metis_usage_recent(limit: int = 5, hours: int = 12):
    """The owner's last taps, newest first: ``{items: [{client, kind, ref, label, at}]}``."""
    return usage.recent(limit=limit, hours=max(1, min(hours, 72)))


@app.get("/api/metis/now")
def metis_now(client: str = "telegram", limit: int = 6):
    """What fits now: agenda, habits, recents and the assistant's ideas, each with its reason."""
    return usage.right_now(client, limit=max(1, min(limit, 12)))


@app.post("/api/metis/now/refresh")
def metis_now_refresh(body: dict | None = None):
    """Agenda job ``metis.now.*``: fresh ideas for each client + prune of old taps."""
    clients = [str((body or {}).get("client"))] if (body or {}).get("client") else ["telegram", "webui"]
    out = {c: usage.refresh_ideas(c) for c in clients if c in CLIENTS}
    out["pruned"] = usage.prune()
    try:
        out["pruned_traces"] = traces.prune()
    except Exception as exc:  # noqa: BLE001 — the next run retries
        logger.warning("[🔄] event=traces_prune_failed error=%s", exc)
    logger.info("event=metis_now_refresh clients=%s pruned=%s", ",".join(clients), out["pruned"])
    return out


def _traces_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Invalid:
        raise
    except Exception as exc:  # noqa: BLE001 — Archive away
        from fastapi import HTTPException
        logger.warning("[🔄] event=traces_archive_failed fn=%s error=%s", fn.__name__, str(exc)[:200])
        raise HTTPException(status_code=503, detail=tr("archive not reachable, try again"))


@app.post("/api/metis/traces")
def metis_traces_add(body: dict):
    """Oracle pushes one finished chat turn (what the model saw and did) for the training dataset."""
    return _traces_call(traces.receive, body)


@app.delete("/api/metis/traces")
def metis_traces_forget(session_id: str = ""):
    """The owner deleted a conversation or excluded it from training: its traces and signals go."""
    return _traces_call(traces.forget_session, session_id)


@app.get("/api/metis/traces/status")
def metis_traces_status():
    """How many turns are saved for the dataset (total, last 7 days), signals, last one."""
    return _traces_call(traces.status)


@app.get("/api/metis/traces/recent")
def metis_traces_recent(limit: int = 20):
    """Newest saved turns, short (no prompts, no tool results)."""
    return {"items": _traces_call(traces.recent, limit)}


@app.post("/api/metis/review/run")
def metis_review_run():
    """Agenda job ``metis.dataset.review``: the teacher re-reads the next batch of saved turns."""
    return _traces_call(review.run)


@app.get("/api/metis/review/pending")
def metis_review_pending(limit: int = 10):
    """«To review»: corrections waiting for the owner (original vs corrected)."""
    return _traces_call(review.pending, limit)


@app.post("/api/metis/review/{trace_id}")
def metis_review_decide(trace_id: str, body: dict):
    """The owner decides: ``{decision: accept | reject | edit, answer?}``."""
    return _traces_call(review.decide, trace_id, str(body.get("decision") or ""), str(body.get("answer") or ""))


def _review_card(limit: int = 1) -> dict:
    out = review.pending(limit)
    items = out["items"]
    if not items:
        return {**out, "display": display(tr("To review"), lines=[tr("Nothing to review: the night's corrections are all safe or there are none.")])}
    i = items[0]
    lines = [tr("You: {0}", i['user'][:300]), tr("Answer: {0}", i['answer'][:400])]
    if i["fixed"]:
        lines.append(tr("Correction: {0}", i['fixed'][:400]))
    if i["remove"]:
        lines.append(tr("To remove: ") + ", ".join(t for t in i["remove"] if t))
    if i["needs_owner"]:
        lines.append(tr("The reviewer can't fix it by itself: write the right answer yourself."))
    acts = [action(tr("Discard"), "metis_review_decide", {"trace_id": i["trace_id"], "decision": "reject"}),
            action(tr("I'll fix it"), "metis_review_decide", {"trace_id": i["trace_id"], "decision": "edit"})]
    if not i["needs_owner"]:
        acts.insert(0, action(tr("Accept"), "metis_review_decide", {"trace_id": i["trace_id"], "decision": "accept"},
                              style="primary"))
    return {**out, "display": display(tr("To review"), subtitle=tr("reasons: {0}", ', '.join(i['reasons']) or '—'),
                                      lines=lines, actions=acts)}


@app.post("/api/metis/export")
def metis_export(body: dict | None = None):
    """«Export»: JSONL zip (sft, dpo, eval, card). ``{plain: false}`` = names and contacts hidden (default)."""
    b = body or {}
    return _traces_call(exporter.build, masked=not bool(b.get("plain")),
                        include_unreviewed=bool(b.get("include_unreviewed")))


@app.get("/api/metis/export")
def metis_export_list(limit: int = 10):
    """Recent exports (name, counts, masked or not)."""
    return {"items": _traces_call(exporter.list, limit)}


@app.get("/api/metis/export/{export_id}/b64")
def metis_export_b64(export_id: str):
    """The zip as base64 for the WebUI plugin (its calls go through Hub as JSON)."""
    try:
        return _traces_call(exporter.file_b64, export_id)
    except KeyError:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail=tr("export not found"))


def _export_card(plain: bool = False, include_unreviewed: bool = False) -> dict:
    out = exporter.build(masked=not plain, include_unreviewed=include_unreviewed)
    lines = [tr("{0} examples for training, {1} for testing, {2} corrected/original pairs", out['sft'], out['eval'], out['dpo']),
             tr("{0} turns left out (not reviewed, discarded or waiting)", out['skipped']),
             tr("Names and contacts masked") if out["masked"] else tr("Data in clear: don't share the file")]
    return {**out, "display": display(tr("Dataset exported"), subtitle=f"{max(1, out['size'] // 1024)} KB · JSONL",
                                      lines=lines, files=[file(out["blob_id"], out["name"], "application/zip")])}


@app.get("/api/metis/discover")
def metis_discover(client: str = "webui", limit: int = 12):
    """Features never or rarely used, with what they do."""
    return usage.discover(client, limit=max(1, min(limit, 50)))


def _now_card(client: str = "telegram") -> dict:
    out = usage.right_now(client if client in CLIENTS else "telegram")
    items = out["items"]
    return {**out, "display": display(
        tr("Now"), lines=[] if items else [tr("Nothing to suggest yet: the more you use me, the more I learn what you need.")],
        items=[item(i["title"], [i["reason"]]) for i in items],
        actions=[action(i["title"], i["tool"], i["args"] or None) for i in items])}


def _discover_card(client: str = "telegram") -> dict:
    out = usage.discover(client if client in CLIENTS else "telegram", limit=8)
    items = out["items"]
    return {**out, "display": display(
        tr("Discover"), subtitle=tr("{0} little-used functions out of {1}", out['total'], out['tools']),
        lines=[] if items else [tr("You've already tried everything.")],
        items=[item(i["title"], [i["description"][:90], i["reason"]]) for i in items],
        actions=[action(i["title"], i["tool"]) for i in items[:6]])}


# ── MCP tools ─────────────────────────────────────────────────────────────────
try:
    from hestia_common.mcp_helpers import MCPTool, create_mcp_router

    # ── Handlers ────────────────────────────────────────────────────────────

    def _metis_dataset_build_handler(
        name: str = "",
        quality_labels: list = None,
        min_score: int = None,
        since: str = "",
        max_examples: int = 500,
        deduplicate: bool | None = None,
    ) -> dict:
        """Build a cleaned dataset from graded feedback records."""
        result = dataset_builder.build_dataset(
            hub=hub,
            name=str(name or "").strip() or "default",
            quality_labels=list(quality_labels or []) if quality_labels else None,
            min_score=int(min_score) if min_score else None,
            since=str(since or "").strip() or None,
            max_examples=int(max_examples) if max_examples else 500,
            deduplicate=None if deduplicate is None else bool(deduplicate),
        )
        return result

    def _metis_dataset_export_handler(
        name: str = "",
        format: str = "chatml",
    ) -> dict:
        """Export a built dataset as JSONL text."""
        t_de = time.perf_counter()
        examples = dataset_builder.get_dataset_examples(
            str(name or "").strip()
        )
        if not examples:
            logger.info(
                "event=dataset_export_done ms=%d format=%s count=0",
                int((time.perf_counter() - t_de) * 1000),
                format,
            )
            return {"status": "not_found", "name": name, "examples": 0}

        lines: list[str] = []
        for ex in examples:
            if format == "alpaca":
                record = {
                    "instruction": ex["user"],
                    "output": ex["assistant"],
                }
            elif format == "sharegpt":
                record = {
                    "conversations": [
                        {"from": "human", "value": ex["user"]},
                        {"from": "gpt", "value": ex["assistant"]},
                    ],
                }
            else:  # chatml
                record = {
                    "messages": [
                        {"role": "system", "content": (
                            "You are the user's personal assistant. Answer directly and concretely, in the "
                            "user's language. No pushy closings, no unrequested offers of help. "
                            "Get to the point and stop."
                        )},
                        {"role": "user", "content": ex["user"]},
                        {"role": "assistant", "content": ex["assistant"]},
                    ],
                }
            lines.append(json.dumps(record, ensure_ascii=False))

        logger.info(
            "event=dataset_export_done ms=%d format=%s count=%d",
            int((time.perf_counter() - t_de) * 1000),
            format,
            len(lines),
        )
        return {
            "status": "ok",
            "name": name,
            "format": format,
            "examples": len(lines),
            "jsonl": "\n".join(lines),
        }

    def _metis_dataset_status_handler(name: str = "") -> dict:
        """Show dataset statistics."""
        return dataset_builder.get_dataset_status(
            str(name or "").strip() or None
        )

    def _metis_benchmark_run_handler(
        candidate_model: str = "",
        dataset_name: str = "",
        baseline_model: str = "",
    ) -> dict:
        """Run a benchmark eval comparing candidate vs baseline on a held-out set."""
        tb = time.perf_counter()
        examples = dataset_builder.get_dataset_examples(
            str(dataset_name or "").strip()
        )
        if not examples:
            logger.info(
                "event=benchmark_run_done ms=%d dataset=%s status=no_dataset",
                int((time.perf_counter() - tb) * 1000),
                dataset_name,
            )
            return {
                "status": "no_dataset",
                "dataset_name": dataset_name,
                "message": tr("There is no dataset with this name: build it first."),
            }

        # Honest placeholder: live candidate inference is not implemented yet
        # (TODO.md). It used to call the LLM just to echo a JSON and report
        # "completed", which wasted tokens and misled the caller.
        logger.info(
            "event=benchmark_run_done ms=%d candidate=%s dataset=%s status=not_implemented",
            int((time.perf_counter() - tb) * 1000), candidate_model, dataset_name,
        )
        return {
            "status": "not_implemented",
            "candidate_model": candidate_model,
            "baseline_model": baseline_model or _oracle_generic_model(),
            "dataset_name": dataset_name,
            "available_examples": len(examples),
            "message": "Benchmark runner needs live candidate inference (see Hestia-Metis/TODO.md).",
        }

    def _metis_loRA_train_handler(
        dataset_name: str = "",
        base_model: str = "",
        adapter_name: str = "",
        schedule: str = "auto",
        requested_by: str = "user",
        job_id: str = "",
    ) -> dict:
        """Orchestrate a LoRA fine-tuning run (triggers external script).

        ``schedule``: ``now`` | ``window`` | ``auto`` (user → now, modules → window).
        A deferred run becomes an agenda task in the ``metis.training`` window.
        """
        import uuid

        job_id = str(job_id or "").strip() or f"lora-{uuid.uuid4().hex[:12]}"
        ds_name = str(dataset_name or "").strip()
        mode = str(schedule or "auto").strip().lower()
        if mode == "auto":
            mode = "now" if str(requested_by or "user").lower() == "user" else "window"
        if mode == "window":
            win = agenda.window(WINDOW_TRAINING)
            window_open = bool(win and win.get("active"))
            # Assistant presence: a training holds the GPU for a long time → only when heavy local
            # work is allowed (e.g. "Deep sleep", "Nap"); otherwise retry in 30 min.
            held_by_presence = window_open and not presence.allows("work.heavy", "allow", "local")
            if not window_open or held_by_presence:
                from datetime import datetime, timedelta, timezone
                start_at = (win or {}).get("next_open") if not window_open else None
                if held_by_presence:
                    start_at = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
                    logger.info("event=lora_train_held_by_presence job_id=%s retry_at=%s", job_id, start_at)
                if not start_at:
                    # Window missing/cancelled: plan in one hour (user can move it).
                    start_at = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
                # Each plan is a new one-off agenda task (a re-plan from a firing task must not reuse
                # the key that is completing); it fires with schedule=window so the checks run again.
                agenda_key = f"metis.train.{job_id}.{int(time.time())}"
                planned = agenda.plan(
                    agenda_key, tr("Train the model: {0}", ds_name or '?'), start_at,
                    action={"service": "metis", "path": "/api/metis/lora/train", "method": "POST",
                            "body": {"dataset_name": ds_name, "base_model": base_model,
                                     "adapter_name": adapter_name, "schedule": "window",
                                     "requested_by": requested_by, "job_id": job_id},
                            "timeout_seconds": 60},
                    description=tr("Requested by {0}. Cancel or move it from {assistant}'s agenda.", requested_by),
                    params={"dataset_name": ds_name, "job_id": job_id})
                _save_job({"job_id": job_id, "status": "scheduled", "dataset_name": ds_name,
                           "requested_by": requested_by, "start_at": start_at,
                           "agenda_key": agenda_key if planned else None,
                           "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S")})
                return {"status": "scheduled" if planned else "schedule_failed", "job_id": job_id,
                        "start_at": start_at, "agenda_key": agenda_key,
                        "message": tr("Training scheduled in the night window of {assistant}'s agenda.")
                        if planned else tr("Agenda not reachable: try again or use schedule=now.")}
        examples = dataset_builder.get_dataset_examples(ds_name)

        if not examples:
            return {
                "status": "no_dataset",
                "job_id": job_id,
                "message": (
                    f"Dataset '{ds_name}' not found. "
                    "Build it first with metis_dataset_build."
                ),
            }

        resolved_base = str(base_model or "").strip() or _oracle_generic_model()
        resolved_adapter = str(adapter_name or "").strip() or f"metis-{ds_name}"

        # Export to JSONL for the training script
        export_result = _metis_dataset_export_handler(ds_name, "chatml")
        jsonl_content = export_result.get("jsonl", "")

        training_script = os.getenv(
            "METIS_TRAINING_SCRIPT",
            str(_DATA_DIR / "train_lora.py"),
        )
        script_exists = os.path.exists(training_script) if training_script else False
        pid = None
        dataset_path = ""
        if script_exists:
            # Actually launch the external trainer (it used to report
            # "triggered" without starting anything).
            import subprocess
            data_dir = _DATA_DIR
            data_dir.mkdir(parents=True, exist_ok=True)
            dataset_path = str(data_dir / f"{job_id}.jsonl")
            Path(dataset_path).write_text(jsonl_content, encoding="utf-8")
            log_file = open(data_dir / f"{job_id}.log", "w", encoding="utf-8")
            proc = subprocess.Popen(
                [sys.executable, training_script, "--dataset", dataset_path,
                 "--base_model", resolved_base, "--adapter_name", resolved_adapter],
                stdout=log_file, stderr=subprocess.STDOUT)
            pid = proc.pid
            # "Busy: training" while the trainer runs (GPU busy for the local model).
            presence.activity_start(f"metis.training.{job_id}", label="training_data", load="heavy",
                                    resource="gpu", ttl_seconds=12 * 3600)

            def _wait_trainer(p=proc, log=log_file, key=f"metis.training.{job_id}"):
                try:
                    code = p.wait()
                    _save_job({"job_id": job_id, "status": "failed" if code else "finished",
                               "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S")})
                finally:
                    log.close()
                    presence.activity_stop(key)
            threading.Thread(target=_wait_trainer, daemon=True, name=f"metis-train-{job_id}").start()
        logger.info(
            "event=lora_train_triggered job_id=%s dataset=%s base=%s adapter=%s "
            "examples=%s script_exists=%s pid=%s",
            job_id, ds_name, resolved_base, resolved_adapter,
            len(examples), script_exists, pid,
        )
        _save_job({"job_id": job_id, "status": "running" if pid else "no_training_script",
                   "pid": pid, "dataset_name": ds_name, "adapter_name": resolved_adapter,
                   "base_model": resolved_base, "requested_by": requested_by,
                   "log": str(_DATA_DIR / f"{job_id}.log") if pid else None,
                   "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S")})
        return {
            "status": "started" if pid else "no_training_script",
            "job_id": job_id,
            "pid": pid,
            "dataset_name": ds_name,
            "dataset_path": dataset_path,
            "base_model": resolved_base,
            "adapter_name": resolved_adapter,
            "examples": len(examples),
            "training_script": training_script,
            "note": (
                f"Training running; log: {_DATA_DIR}/{job_id}.log" if pid
                else f"Training script not found at {training_script}. "
                "Set METIS_TRAINING_SCRIPT to your Unsloth/QLoRA script."
            ),
        }

    _metis_mcp_tools = [
        MCPTool(
            name="metis_dataset_build",
            description=(
                "Build a cleaned, deduplicated, balanced dataset from graded "
                "feedback records. Pulls from Archive via Hub routing, applies "
                "quality filters, removes near-duplicates."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Dataset name/version label"},
                    "quality_labels": {
                        "type": "array", "items": {"type": "string"},
                        "description": "Quality labels to include. Default: excellent, good",
                    },
                    "min_score": {"type": "integer", "minimum": 1, "maximum": 5},
                    "since": {"type": "string", "description": "ISO date filter"},
                    "max_examples": {
                        "type": "integer", "minimum": 1, "maximum": 10000,
                        "description": "Cap total examples",
                    },
                    "deduplicate": {
                        "type": "boolean",
                        "description": "Remove near-duplicate user messages",
                    },
                },
                "required": ["name"],
            },
            handler=_metis_dataset_build_handler,
            title="Create dataset",
            method="POST",
            path="/api/metis/dataset/build",
            clients=["telegram", "ui"],
            response_mode="oracle_natural",
            response_prompt=(
                ("Report the number of examples collected, distribution by domain and quality, any examples "
                 "dropped. Brief.")
            ),
            telegram_visible=True,
            telegram_group="development",
                telegram={"section": "Dataset and training"}),
        MCPTool(
            name="metis_dataset_export",
            description=(
                "Export a built dataset as JSONL for LoRA fine-tuning. "
                "Supports ChatML, Alpaca, and ShareGPT formats."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Dataset name to export"},
                    "format": {
                        "type": "string",
                        "enum": ["chatml", "alpaca", "sharegpt"],
                        "description": "Output format",
                    },
                },
                "required": ["name"],
            },
            handler=_metis_dataset_export_handler,
            title="Export dataset",
            method="GET",
            path="/api/metis/dataset/export",
            clients=["telegram", "ui"],
            response_mode="raw_json",
            telegram_visible=True,
            telegram_group="development",
                telegram={"section": "Dataset and training"}),
        MCPTool(
            name="metis_dataset_status",
            description=(
                "Show statistics for built datasets: example count, quality "
                "distribution, domain coverage, last build date."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Dataset name. Omit to list all."},
                },
                "required": [],
            },
            handler=_metis_dataset_status_handler,
            title="Dataset status",
            method="GET",
            path="/api/metis/dataset/status",
            clients=["telegram", "ui"],
            response_mode="oracle_natural",
            response_prompt=(
                ("List the available datasets with number of examples, quality distribution, domains covered. "
                 "Tabular and brief.")
            ),
            telegram_visible=True,
            telegram_group="development",
                telegram={"section": "Dataset and training"}),
        MCPTool(
            name="metis_benchmark_run",
            description=(
                "Run a benchmark evaluation comparing a candidate model "
                "against the current baseline on a held-out test set."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "candidate_model": {
                        "type": "string", "description": "Model name to evaluate",
                    },
                    "dataset_name": {
                        "type": "string", "description": "Held-out dataset for evaluation",
                    },
                    "baseline_model": {
                        "type": "string",
                        "description": "Current production model to compare against",
                    },
                },
                "required": ["candidate_model", "dataset_name"],
            },
            handler=_metis_benchmark_run_handler,
            title="Run benchmark",
            method="POST",
            path="/api/metis/benchmark/run",
            clients=["telegram", "ui"],
            response_mode="oracle_natural",
            response_prompt=(
                "Report the benchmark results: scores on style, accuracy, brevity. Say the winner or a tie."
            ),
            telegram_visible=True,
            telegram_group="development",
                telegram={"section": "Dataset and training"}),
        MCPTool(
            name="metis_loRA_train",
            description=(
                "Orchestrate a LoRA fine-tuning run on the built dataset. "
                "Triggers an external training script. Returns a job ID."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "dataset_name": {
                        "type": "string", "description": "Dataset to train on",
                    },
                    "base_model": {
                        "type": "string",
                        "description": "Base model to fine-tune",
                    },
                    "adapter_name": {
                        "type": "string",
                        "description": "Name for the output LoRA adapter",
                    },
                    "schedule": {
                        "type": "string", "enum": ["auto", "now", "window"],
                        "description": "now = at once; window = in the agenda's night window; auto = at once if the user asks",
                    },
                    "requested_by": {"type": "string", "description": "user | athena | ..."},
                },
                "required": ["dataset_name", "adapter_name"],
            },
            handler=_metis_loRA_train_handler,
            title="Start LoRA training",
            method="POST",
            path="/api/metis/lora/train",
            clients=["telegram", "ui"],
            response_mode="oracle_natural",
            response_prompt=(
                ("Confirm the training started: dataset, base model, adapter name. Give the job ID. Training is "
                 "asynchronous.")
            ),
            telegram_visible=True,
            telegram_group="development",
                telegram={"section": "Dataset and training"}),
        MCPTool(
            name="metis_review",
            description=("The nightly corrections of answers waiting for the user before entering the training dataset: original answer, correction, Accept / Discard / I correct it."),
            parameters={"type": "object", "properties": {}, "required": []},
            handler=lambda: _traces_call(_review_card),
            title="To review", method="GET", path="/api/metis/tools/review", clients=["telegram", "ui"],
            response_mode="raw_json", telegram_visible=True, telegram_group="development",
            telegram={"section": "Dataset and training"}),
        MCPTool(
            name="metis_review_decide",
            description=("Decide a correction of the training dataset: accept (fine), reject (drop the turn), edit (you "
                         "write the right answer in answer)."),
            parameters={"type": "object", "properties": {
                "trace_id": {"type": "string", "description": "Turn to decide"},
                "decision": {"type": "string", "enum": ["accept", "reject", "edit"]},
                "answer": {"type": "string", "description": "With edit: the right answer"}},
                "required": ["trace_id", "decision"]},
            handler=lambda trace_id="", decision="", answer="": {
                **_traces_call(review.decide, trace_id, decision, answer),
                "next": _traces_call(_review_card).get("display")},
            title="Decide a fix", method="POST", path="/api/metis/tools/review_decide",
            clients=["telegram", "ui"], response_mode="raw_json", telegram_group="development",
            telegram={"section": "Dataset and training"}),
        MCPTool(
            name="metis_training_export",
            description=("Export the training dataset (zipped JSONL files: sft, dpo, eval, card) to download. "
                         "plain=false (default) masks people's names, e-mails, phones, IBAN and addresses; "
                         "plain=true keeps the real data."),
            parameters={"type": "object", "properties": {
                "plain": {"type": "boolean", "description": "true = real data, false = masked (default)"},
                "include_unreviewed": {"type": "boolean",
                                       "description": "true = also the turns not yet re-read"}},
                "required": []},
            handler=lambda plain=False, include_unreviewed=False: _traces_call(
                _export_card, bool(plain), bool(include_unreviewed)),
            title="Export the dataset", method="POST", path="/api/metis/tools/dataset_export",
            clients=["telegram", "ui"], response_mode="raw_json", telegram_visible=True, telegram_group="development",
            telegram={"section": "Dataset and training", "label": "Export"}),
        MCPTool(
            name="metis_now",
            description=("What the user needs now: actions they usually use at this hour, those in the agenda in the next "
                         "hours and a few ideas of the assistant, each with the reason."),
            parameters={"type": "object", "properties": {
                "client": {"type": "string", "enum": list(CLIENTS), "description": "Where it is shown"}},
                "required": []},
            handler=lambda client="telegram": _now_card(client),
            title="Now", method="GET", path="/api/metis/tools/now", clients=["telegram", "ui"],
            response_mode="raw_json", telegram_visible=True, telegram_group="day",
            telegram={"section": "Now", "primary": 1}),
        MCPTool(
            name="metis_discover",
            description=("Functions of the assistant the user never or hardly used, with what they do and a button to try "
                         "them."),
            parameters={"type": "object", "properties": {
                "client": {"type": "string", "enum": list(CLIENTS), "description": "Where it is shown"}},
                "required": []},
            handler=lambda client="telegram": _discover_card(client),
            title="Discover", method="GET", path="/api/metis/tools/discover", clients=["telegram", "ui"],
            response_mode="raw_json", telegram_visible=True, telegram_group="day",
            telegram={"section": "Discover"}),
    ]

    app.include_router(
        create_mcp_router(_metis_mcp_tools, service_name="metis")
    )
    logger.info(
        "event=mcp_router_mounted service=metis tools=%d",
        len(_metis_mcp_tools),
    )
except ModuleNotFoundError:
    logger.info(
        "event=mcp_router_skipped service=metis "
        "reason=hestia_common_not_available"
    )

app.include_router(create_log_control_router("hestia_metis"))
app.include_router(ui.router())   # GET /api/ui/manifest · GET /ui/webui/<file>
app.include_router(metis_settings.router())   # GET /api/settings/effective, POST /api/settings/reload

# ── Hub registration ──────────────────────────────────────────────────────────
_HUB_REGISTRATION_PAYLOAD = {
    "name": SERVICE_NAME,
    "base_url": SERVICE_BASE_URL,
    "health_endpoint": "/health",
    "service_type": SERVICE_TYPE,
    "service_version": SERVICE_VERSION,
    "tags": SERVICE_TAGS,
    "topology_tags": SERVICE_TOPOLOGY_TAGS,
    "capabilities": {
        "when_to_use": "what to do now, features to discover, how the assistant improves (ratings, dataset, training)",
        "manual": "Now: metis_now (habits, agenda, ideas). Discover: metis_discover (features never used). Improvement: dataset from ratings, benchmark and LoRA training.",
        "usage": "/api/metis/usage",
        "now": "/api/metis/now",
        "discover": "/api/metis/discover",
        "mcp_endpoint": f"{SERVICE_BASE_URL.rstrip('/')}/mcp",
        "dataset_build": "/api/metis/dataset/build",
        "dataset_export": "/api/metis/dataset/export",
        "dataset_status": "/api/metis/dataset/status",
        "benchmark_run": "/api/metis/benchmark/run",
        "loRA_train": "/api/metis/lora/train",
        "lora_jobs": "/api/metis/lora/jobs",
        "agenda_windows": [WINDOW_TRAINING],
        **ui.capabilities(SERVICE_BASE_URL),   # WebUI plugin manifest (System)
        **llm_capabilities([usecase(IDEAS_USE, "Now · ideas", chain="fast",
                                    help="Three useful actions for the next hours, different from the habits."),
                            usecase(REVIEW_USE, "Dataset review", chain="cloud", thinking="true",
                                    help="At night it rereads the answers and fixes the wrong ones. Choose a model stronger than the local one: your personal data is hidden.")]),
    },
}


@app.on_event("startup")
def register_on_hub_startup():
    """Register with Hub on startup (best-effort)."""
    try:
        resp = requests.post(
            f"{_HUB_API_URL}/registry/register",
            json=_HUB_REGISTRATION_PAYLOAD,
            timeout=4,
        )
        if resp.status_code < 400:
            logger.info(
                "event=registered_on_hub hub=%s base_url=%s",
                _HUB_API_URL, SERVICE_BASE_URL,
            )
        else:
            logger.warning(
                "event=hub_registration_non_success status=%s body=%s",
                resp.status_code, resp.text[:200],
            )
    except Exception as exc:
        logger.warning(
            "event=hub_registration_failed_non_fatal error=%s", exc
        )

    # Periodic keepalive
    def _hub_keepalive():
        import time
        while True:
            time.sleep(60)
            try:
                requests.post(
                    f"{_HUB_API_URL}/registry/register",
                    json=_HUB_REGISTRATION_PAYLOAD,
                    timeout=4,
                )
            except Exception:
                pass

    threading.Thread(
        target=_hub_keepalive, daemon=True, name="metis-hub-keepalive",
    ).start()
    agenda.register_async(_agenda_rules)
    metis_settings.start()
    threading.Thread(target=usage_store.refresh, kwargs={"force": True}, daemon=True,
                     name="metis-usage-warm").start()


# Serve declared REST paths of MCP-only tools (Hub/Telegram/MCP gateway call
# tools by path; without this they got 404). Must stay at the end of the file.
try:
    from hestia_common.mcp_helpers import mount_missing_rest_routes
    mount_missing_rest_routes(app, _metis_mcp_tools, service_name="metis")
except (ModuleNotFoundError, NameError):
    pass
