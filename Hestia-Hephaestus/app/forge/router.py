"""HTTP surface of Forge: /api/hephaestus/forge/*"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from .export import MAX_EXPORT, export_markdown
from .inspector import TaskInspector
from .repo_browser import RepoBrowser, RepoError
from .service import BRANCH_SUBMIT_STATES, USER_SOURCES, Forge, ForgeError
from hestia_common.display import action, display, item
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_hephaestus.forge")


class ForgeTaskRequest(BaseModel):
    request: str = Field(..., description="What to build or fix, in natural language")
    title: str = Field("", description="Short title for the owner, in his language (empty = the request)")
    origin: dict[str, Any] = Field(default_factory=dict, description="Where a proposal comes from (Argus: what, "
                                   "where, how often, when, redacted sample): shown as «Where it comes from»")
    services: list[str] = Field(default_factory=list)
    engine: str = ""
    source: str = "user"
    requested_by: str = "user"
    auto_start: bool | None = Field(None, description="None = user→start, Athena/Argus→permission mode")
    auto_merge: bool | None = None
    context: str = ""
    notify_target: str = ""
    workdoc: str = Field("", description="continue docs/work/<workdoc>/ of an earlier task")
    parent_task: str = Field("", description="follow-up of this task: inherits workdoc + services + context")
    agenda_parent: str = Field("", description="agenda key this task serves: cancelling it rejects the task; "
                                               "a failed task marks it")


class ForgeNote(BaseModel):
    text: str = Field(..., description="Analysis or hint for this task")
    by: str = "user"


class ForgeBranchSubmit(BaseModel):
    branch: str = Field(..., description="Branch on the repo remote (origin) with the fix")
    summary: str = Field("", description="What the branch changes and why")
    by: str = "user"


class ForgeEngineChoice(BaseModel):
    engine: str = Field(..., description="local | cloud | claude")


class ForgeModeChoice(BaseModel):
    mode: str = Field(..., description="ask | auto | full_auto")
    group: str = Field("", description="local | cloud (empty = both)")


class ForgePause(BaseModel):
    paused: bool = Field(..., description="true = nothing starts on its own, false = back to normal")
    by: str = "user"


class ForgeDecision(BaseModel):
    by: str = "user"
    reason: str = ""
    now: bool = False   # approve: skip the Claude budget window (user asked to run it now)
    engine: str = ""    # approve: who develops it (local | cloud | claude), empty = as proposed


class ClaudeScheduleChange(BaseModel):
    reset_day: str | None = Field(None, description="mon..sun")
    reset_time: str | None = Field(None, description="HH:MM local")
    tz: str | None = None
    window_hours: int | None = None
    night: str | None = Field(None, description="HH:MM-HH:MM")
    night_max_tasks: int | None = None
    final_hours: int | None = None


def create_forge_router(forge: Forge) -> APIRouter:
    router = APIRouter(prefix="/api/hephaestus/forge", tags=["forge"])

    def _guard(fn, *args, **kwargs) -> Any:
        try:
            return fn(*args, **kwargs)
        except ForgeError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc))

    @router.get("/status")
    def forge_status() -> dict[str, Any]:
        return forge.status()

    @router.post("/pause")
    def forge_pause(body: ForgePause) -> dict[str, Any]:
        return {"status": "ok", **_guard(forge.set_paused, body.paused, body.by)}

    @router.get("/engine")
    def forge_engine_get() -> dict[str, Any]:
        st = forge.status()
        return {"status": "ok", "default_engine": st["engine_default"],
                "fallback": st["engine_fallback"], "engines": st["engines"]}

    @router.post("/engine")
    def forge_engine_set(body: ForgeEngineChoice) -> dict[str, Any]:
        return {"status": "ok", **_guard(forge.set_default_engine, body.engine)}

    @router.get("/settings")
    def forge_settings_get() -> dict[str, Any]:
        return {"status": "ok", **forge.settings()}

    @router.post("/settings/mode")
    def forge_mode_set(body: ForgeModeChoice) -> dict[str, Any]:
        return {"status": "ok", **_guard(forge.set_mode, body.mode, body.group)}

    @router.get("/claude-budget")
    def forge_claude_budget() -> dict[str, Any]:
        return {"status": "ok", **forge.claude_budget.status()}

    @router.post("/settings/claude-schedule")
    def forge_claude_schedule(body: ClaudeScheduleChange) -> dict[str, Any]:
        return {"status": "ok", **_guard(forge.set_claude_schedule, **body.model_dump())}

    @router.post("/tasks")
    def forge_submit(req: ForgeTaskRequest, x_hestia_access: str = Header(default="")) -> dict[str, Any]:
        data = req.model_dump()
        if x_hestia_access:   # an external AI (Hestia-MCP door): a proposal like a module's, never "the user typed it"
            data.update(source="external", requested_by=x_hestia_access, auto_start=None, auto_merge=None)
        task = _guard(forge.submit, **data)
        return {"status": "ok", "task": _public(task)}

    @router.get("/tasks")
    def forge_list(state: str | None = None, limit: int = 20) -> dict[str, Any]:
        rows = forge.list(state=state, limit=limit)
        return {"status": "ok", "count": len(rows), "tasks": [_public(t) for t in rows]}

    @router.get("/tasks/brief")
    def forge_brief(state: str | None = None, limit: int = 50) -> dict[str, Any]:
        """Every task in one short line each (chat tool forge_tasks): fits Oracle's tool-result cap."""
        rows = forge.list(state=state, limit=limit)
        return {"status": "ok", **brief(rows), "display": jobs_card(rows)}

    @router.get("/counts")
    def forge_counts() -> dict[str, Any]:
        """Tasks per state + what waits for the owner (Development page badge: ``review``)."""
        return {"status": "ok", **counts(forge.list(limit=200))}

    @router.get("/tasks/export")
    def forge_export(ids: str = "") -> dict[str, Any]:
        """«Copy for AI» (Development page): markdown of the chosen tasks from the forge_task / forge_tasks views.
        Returned only, never written anywhere."""
        wanted = [i.strip() for i in ids.split(",") if i.strip()][:MAX_EXPORT]
        if not wanted:
            raise HTTPException(status_code=400, detail="ids required (comma separated task ids)")
        found, missing, seen = [], [], set()
        for tid in wanted:
            task = forge.get(tid)
            if not task:
                missing.append(tid)
            elif task["id"] not in seen:
                seen.add(task["id"])
                found.append(task)
        if not found:
            raise HTTPException(status_code=404, detail=f"Task not found: {', '.join(missing)}")
        views = [overview(t) for t in found]
        markdown = export_markdown(views, brief(found)["tasks"], BRANCH_SUBMIT_STATES, USER_SOURCES, missing)
        logger.info("event=forge_export tasks=%d missing=%d chars=%d", len(found), len(missing), len(markdown))
        return {"status": "ok", "count": len(found), "missing": missing, "markdown": markdown,
                "filename": f"hestia-forge-{'-'.join(t['id'][:6] for t in found[:3])}.md"}

    @router.get("/tasks/{task_id}")
    def forge_get(task_id: str) -> dict[str, Any]:
        task = forge.get(task_id)
        if not task:
            raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found")
        return {"status": "ok", "task": task}

    @router.get("/tasks/{task_id}/overview")
    def forge_overview(task_id: str) -> dict[str, Any]:
        """One task for an external AI or a card: compact fields + notes + recent history + submitted branch."""
        task = _guard(forge._require, task_id)
        return {"status": "ok", "task": overview(task)}

    @router.post("/tasks/{task_id}/notes")
    def forge_note(task_id: str, body: ForgeNote, x_hestia_access: str = Header(default="")) -> dict[str, Any]:
        task = _guard(forge.add_note, task_id, body.text, x_hestia_access or body.by)
        return {"status": "ok", "task_id": task["id"], "notes": len(task.get("notes") or [])}

    @router.post("/tasks/{task_id}/submit-branch")
    def forge_submit_branch(task_id: str, body: ForgeBranchSubmit,
                            x_hestia_access: str = Header(default="")) -> dict[str, Any]:
        task = _guard(forge.submit_branch, task_id, body.branch, body.summary, x_hestia_access or body.by)
        return {"status": "ok", "task": _public(task),
                "next": tr("Forge downloads the branch, runs the tests and asks the owner for approval.")}

    @router.get("/tasks/{task_id}/diff", response_class=PlainTextResponse)
    def forge_diff(task_id: str) -> str:
        return _guard(forge.diff, task_id)

    # ── Development page: task detail ─────────────────────────────────────────
    inspector = TaskInspector(forge)

    def _inspect(fn, task_id: str, *args) -> Any:
        try:
            return {"status": "ok", **fn(task_id, *args)}
        except ForgeError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.get("/tasks/{task_id}/transcript")
    def forge_transcript(task_id: str, offset: int = 0, limit: int = 500) -> dict[str, Any]:
        task = _guard(forge._require, task_id)
        try:
            data = forge.artifacts.transcript(task["id"], offset, limit)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"status": "ok", "task_id": task["id"], "state": task.get("state"), **data}

    @router.get("/tasks/{task_id}/files")
    def forge_files(task_id: str, diff: bool = True) -> dict[str, Any]:
        return _inspect(inspector.files, task_id, diff)

    @router.get("/tasks/{task_id}/workdoc")
    def forge_workdoc(task_id: str) -> dict[str, Any]:
        return _inspect(inspector.workdoc, task_id)

    @router.get("/tasks/{task_id}/tests")
    def forge_tests(task_id: str) -> dict[str, Any]:
        return _inspect(inspector.tests, task_id)

    @router.get("/tasks/{task_id}/logs")
    def forge_logs(task_id: str) -> dict[str, Any]:
        return _inspect(inspector.logs, task_id)

    @router.get("/tasks/{task_id}/events")
    def forge_events(task_id: str) -> dict[str, Any]:
        return _inspect(inspector.events, task_id)

    @router.post("/tasks/{task_id}/retry")
    def forge_retry(task_id: str, body: ForgeDecision | None = None) -> dict[str, Any]:
        b = body or ForgeDecision()
        task = _guard(forge.retry, task_id, b.by)
        return {"status": "ok", "task": _public(task)}

    @router.post("/tasks/{task_id}/resume")
    def forge_resume(task_id: str, body: ForgeDecision | None = None) -> dict[str, Any]:
        """One-off agenda task at the Claude reset: a task waiting for the limit starts again (Cindy 15)."""
        b = body or ForgeDecision()
        task = _guard(forge.resume, task_id, b.by)
        return {"status": "ok", "task": _public(task)}

    @router.post("/tasks/{task_id}/approve")
    def forge_approve(task_id: str, body: ForgeDecision | None = None) -> dict[str, Any]:
        b = body or ForgeDecision()
        task = _guard(forge.approve, task_id, b.by, b.now, b.engine)
        return {"status": "ok", "task": _public(task)}

    @router.post("/tasks/{task_id}/reject")
    def forge_reject(task_id: str, body: ForgeDecision | None = None) -> dict[str, Any]:
        b = body or ForgeDecision()
        task = _guard(forge.reject, task_id, b.reason, b.by)
        return {"status": "ok", "task": _public(task)}

    @router.post("/tasks/{task_id}/rollback")
    def forge_rollback(task_id: str, body: ForgeDecision | None = None) -> dict[str, Any]:
        b = body or ForgeDecision()
        task = _guard(forge.rollback, task_id, b.reason, b.by)
        return {"status": "ok", "task": _public(task)}

    return router


_PUBLIC_KEYS = ("id", "state", "request", "title", "origin", "services", "engine", "engine_requested", "source", "requested_by",
                "summary", "diff_stat", "workdoc", "deploy_plan", "changed_files", "touched_services", "tests",
                "merge_sha", "branch", "error", "created_at", "updated_at", "cost_usd", "turns", "parent_task", "agenda_parent", "duplicate",
                "review", "team", "limit_restarts")


def _public(task: dict) -> dict:
    """Compact view for chat/LLM consumption (full record via GET /tasks/{id})."""
    out = {k: task.get(k) for k in _PUBLIC_KEYS if task.get(k) not in (None, "", [])}
    if isinstance(out.get("tests"), dict):
        out["tests"] = {"ok": out["tests"].get("ok"), "tail": str(out["tests"].get("output_tail", ""))[-500:]}
    return out


def overview(task: dict) -> dict:
    out = _public(task)
    out["notes"] = list(task.get("notes") or [])
    out["history"] = list(task.get("history") or [])[-20:]
    if task.get("external"):
        out["external_branch"] = {k: v for k, v in task["external"].items() if k != "pending"}
    if task.get("context"):
        out["context"] = str(task["context"])[:1500]
    return out


_ACTIVE_STATES = {"queued", "running", "reviewing", "waiting_limit", "approved", "merging"}


def counts(rows: list[dict]) -> dict[str, Any]:
    """``review`` = waiting for the owner (diff to review + proposals to start), as the old page subtitle."""
    by_state: dict[str, int] = {}
    for t in rows:
        st = str(t.get("state") or "?")
        by_state[st] = by_state.get(st, 0) + 1
    n = by_state.get
    return {"total": len(rows), "by_state": by_state,
            "awaiting_review": n("awaiting_review", 0), "proposed": n("proposed", 0),
            "review": n("awaiting_review", 0) + n("proposed", 0),
            "running": sum(n(s, 0) for s in _ACTIVE_STATES),
            "open": sum(n(s, 0) for s in _ACTIVE_STATES | {"proposed", "scheduled", "awaiting_review"})}


_CLOSED_STATES = {"deployed", "merged", "rejected", "rolled_back", "no_changes"}
BRIEF_CHARS = 1600   # Oracle cuts tool results at ~2000 chars: the whole list must fit below that


# State of a job for a person: (tone, words).
JOB_WORDS = {"proposed": ("info", "To approve"), "queued": ("info", "In the queue"), "awaiting_review": ("warning", "To check"), "scheduled": ("info", "Waiting for its time"),
        "waiting_limit": ("info", "Waiting for its time"), "no_changes": ("", "No changes needed"),
             "failed": ("danger", "Failed"), "rejected": ("", "Rejected"), "rolled_back": ("warning", "Taken back"),
             "cancelled": ("", "Cancelled"), "merged": ("success", "Released"), "deployed": ("success", "Released"),
             "done": ("success", "Done")}


def jobs_card(rows: list[dict]) -> dict:
    """The same list as a card for a person (Telegram): what was asked and how far it is, no ids."""
    def words(t: dict, limit: int) -> str:
        text = " ".join(str(t.get("title") or t.get("request") or "").split())
        return text[:limit - 1] + "…" if len(text) > limit else text
    items = []
    for t in rows[:15]:
        tone, state = JOB_WORDS.get(str(t.get("state") or ""), ("info", "In progress"))
        items.append(item(words(t, 120), [tr(state), t.get("updated_at") or t.get("created_at")], tone=tone))
    return display(tr("Development jobs"), items=items, lines=[] if rows else [tr("No job.")],
                   actions=[action(words(t, 40), "forge_task", {"task_id": t["id"]}) for t in rows[:6]])


def brief(rows: list[dict]) -> dict[str, Any]:
    """One line per task (short id · state · services · proposer if a module · request), newest first. The request is
    clipped evenly so every task fits in BRIEF_CHARS instead of the list being cut after a few."""
    by_state: dict[str, int] = {}
    for t in rows:
        by_state[str(t.get("state") or "?")] = by_state.get(str(t.get("state") or "?"), 0) + 1
    heads = []
    for t in rows:
        services = ",".join(t.get("services") or t.get("touched_services") or [])
        head = f"{str(t.get('id') or '')[:6]} · {t.get('state') or '?'}" + (f" · {services}" if services else "")
        if t.get("source") and t.get("source") not in USER_SOURCES:   # proposed by a module, not by you
            head += tr(" · from {0}", t['source'])
        if t.get("state") == "failed" and t.get("error"):
            head += f" · err: {' '.join(str(t['error']).split())[:60]}"
        heads.append(head)
    fixed = sum(len(h) + 7 for h in heads)  # " · " before the request + the 4 per line counted below
    room = max(40, (BRIEF_CHARS - fixed) // max(1, len(rows)))
    lines = []
    for t, head in zip(rows, heads):
        req = " ".join(str(t.get("request") or "").split())
        lines.append((t.get("state"), f"{head} · {req[:room - 1] + '…' if len(req) > room else req}"))
    # Too many tasks even at minimum width: drop the oldest closed ones first, then the oldest.
    omitted = 0
    while len(lines) > 1 and sum(len(line) + 4 for _, line in lines) > BRIEF_CHARS:
        closed = [i for i, (st, _) in enumerate(lines) if st in _CLOSED_STATES]
        lines.pop(closed[-1] if closed else -1)
        omitted += 1
    out: dict[str, Any] = {"total": len(rows), "by_state": by_state, "tasks": [line for _, line in lines]}
    if omitted:
        out["omitted"] = tr("{0} older tasks not listed (count in by_state)", omitted)
    return out


def create_repo_router(forge: Forge) -> APIRouter:
    """Read-only git browser of the Hestia checkout: /api/hephaestus/repo/*"""
    router = APIRouter(prefix="/api/hephaestus/repo", tags=["repo"])
    repo = RepoBrowser(forge.cfg.repo_path, forge._base_branch)

    def _guard(fn, *args) -> dict[str, Any]:
        try:
            return {"status": "ok", **fn(*args)}
        except RepoError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc))

    @router.get("/branches")
    def repo_branches() -> dict[str, Any]:
        return _guard(repo.branches)

    @router.get("/tags")
    def repo_tags() -> dict[str, Any]:
        return _guard(repo.tags)

    @router.get("/log")
    def repo_log(ref: str = "", path: str = "", limit: int = 100, skip: int = 0, all: bool = False) -> dict[str, Any]:
        return _guard(repo.log, ref, path, limit, skip, all)

    @router.get("/commits/{sha}")
    def repo_commit(sha: str) -> dict[str, Any]:
        return _guard(repo.commit, sha)

    @router.get("/compare")
    def repo_compare(base: str = "", head: str = "HEAD") -> dict[str, Any]:
        return _guard(repo.compare, base, head)

    @router.get("/tree")
    def repo_tree(ref: str = "", path: str = "") -> dict[str, Any]:
        return _guard(repo.tree, ref, path)

    @router.get("/file")
    def repo_file(ref: str = "", path: str = "") -> dict[str, Any]:
        return _guard(repo.file, ref, path)

    @router.get("/dossiers")
    def repo_dossiers(ref: str = "") -> dict[str, Any]:
        return _guard(repo.dossiers, ref)

    @router.get("/dossiers/{name}")
    def repo_dossier(name: str, ref: str = "") -> dict[str, Any]:
        return _guard(repo.dossier, name, ref)

    return router
