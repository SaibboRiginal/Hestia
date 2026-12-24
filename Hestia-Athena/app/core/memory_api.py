"""Learning log, memory review and docs check endpoints + MCP tools (dossier
docs/work/2026-10-24-whole-cindy-brainstorm W3: Cindy 8, 18, 29)."""
from __future__ import annotations

import logging
import os
from typing import Any

import requests
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from . import docs_check
from .learning import Learning, StoreDown
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_athena.memory_api")

_HUB = os.getenv("HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
learning = Learning(_HUB)
router = APIRouter()
DOCS_JOB = "athena.docs_check"


def _publish(event_type: str, entity_id: str, payload: dict) -> None:
    try:
        requests.post(f"{_HUB}/route/hermes/api/events/ingest",
                      json={"method": "POST", "headers": {}, "query": {}, "timeout_seconds": 6,
                            "body": {"event_type": event_type, "domain": "assistant", "entity_id": entity_id,
                                     "payload": payload}}, timeout=8)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[🔄] event=athena_publish_failed entity=%s error=%s", entity_id, exc)


def _list_tools() -> list[dict]:
    from hestia_common.mcp_client import MCPClient
    return MCPClient(_HUB, "athena", timeout=20).list_tools(refresh=True)


@router.get("/api/athena/learning")
def learning_log(limit: int = 50) -> dict[str, Any]:
    rows = learning.log(max(1, min(int(limit), 200)))
    return {"count": len(rows), "items": rows}


@router.post("/api/athena/learning/{entry_id}/undo")
def learning_undo(entry_id: str, body: dict | None = None):
    status, out = learning.undo(entry_id, by=str((body or {}).get("by") or "user"))
    return JSONResponse(status_code=status, content=out)


@router.post("/api/athena/memory/review")
def memory_review() -> dict[str, Any]:
    return learning.review(_publish)


@router.get("/api/athena/memory/proposals")
def memory_proposals() -> dict[str, Any]:
    """Clean-up proposals still waiting for the owner (page «What I learned»)."""
    rows = learning.pending_proposals()
    return {"count": len(rows), "items": rows}


@router.post("/api/athena/memory/proposals/{pid}/apply")
def memory_proposal_apply(pid: str, body: dict | None = None):
    status, out = learning.apply(pid, by=str((body or {}).get("by") or "user"))
    return JSONResponse(status_code=status, content=out)


@router.post("/api/athena/memory/proposals/{pid}/dismiss")
def memory_proposal_dismiss(pid: str, body: dict | None = None):
    status, out = learning.dismiss(pid, by=str((body or {}).get("by") or "user"))
    return JSONResponse(status_code=status, content=out)


@router.post("/api/athena/docs/check")
def docs_check_run(propose: bool = True) -> dict[str, Any]:
    """Agenda job ``athena.docs_check`` (monthly) and tool ``docs_check``: proposals to Forge, never edits."""
    found = docs_check.findings(learning._route, _list_tools)
    sent = 0
    if propose:
        for f in found:
            status, _ = learning._route("hephaestus", "POST", "api/hephaestus/forge/tasks", {
                "request": docs_check.request_text(f), "source": "athena", "requested_by": "athena.docs_check",
                "services": [f["module"]], "context": "Monthly docs ↔ code check (Cindy 29)."})
            sent += int(bool(status) and status < 400)
    logger.info("event=athena_docs_check modules=%d proposals=%d", len(found), sent)
    return {"findings": found, "proposals": sent}


def agenda_rules() -> list[dict]:
    from hestia_common.agenda_client import job_rule
    return [job_rule(DOCS_JOB, "Documents aligned with the code", service="athena", path="/api/athena/docs/check",
                     recurrence="FREQ=MONTHLY;BYMONTHDAY=1;BYHOUR=4;BYMINUTE=30", timeout_seconds=180,
                     description="Once a month I compare the documentation with what the modules really do and propose fixes to development (you approve them).")]


def mcp_tools() -> list:
    from hestia_common.mcp_helpers import MCPTool

    def tool(name, description, method, path, title, *, params=None, required=None, label="", section="Memory",
             group="memory", prompt="", read_only=False):
        schema = {"type": "object", "properties": params or {}}
        if required:
            schema["required"] = required
        return MCPTool(name=name, description=description, parameters=schema,
                       handler=lambda **kw: {"status": "ok", "tool": name, "params": kw}, title=title,
                       method=method, path=path, clients=["telegram", "ui", "external"], response_prompt=prompt,
                       telegram_group=group, telegram={"section": section, **({"label": label} if label else {})},
                       read_only=read_only)

    return [
        tool("memory_review", ("«Review what you know about me»: look for duplicates, contradictions and old things in the memory and propose them (the user confirms each). It deletes nothing by itself."), "POST",
             "/api/athena/memory/review", "Review what you know about me", label="Review memory", read_only=True),
        tool("memory_learning", ("What the assistant learned recently (memories added, removed, reinforced), with the user's "
                                 "exact words each one comes from."), "GET", "/api/athena/learning",
             "What I learned", params={"limit": {"type": "integer"}}, label="What I learned",
             prompt="Short list: what, when, the sentence it comes from. No ids."),
        tool("memory_learning_undo", "Undo something learned (id from memory_learning).", "POST",
             "/api/athena/learning/{entry_id}/undo", "Undo what was learned", params={"entry_id": {"type": "string"}},
             required=["entry_id"]),
        tool("memory_proposals", ("The memory cleanups proposed by «Review what you know about me» still waiting for an answer (duplicates, contradictions, old things)."), "GET", "/api/athena/memory/proposals",
             "Clean-ups to decide", label="Clean-ups to decide",
             prompt="Short list: what it proposes and why. No ids."),
        tool("memory_proposal_apply", "Apply a proposed cleanup (id from memory_proposals): only if the user says yes.",
             "POST", "/api/athena/memory/proposals/{pid}/apply", "Apply cleanup", params={"pid": {"type": "string"}},
             required=["pid"]),
        tool("memory_proposal_dismiss", "Drop a proposed cleanup (id from memory_proposals).", "POST",
             "/api/athena/memory/proposals/{pid}/dismiss", "Discard cleanup", params={"pid": {"type": "string"}},
             required=["pid"]),
        tool("docs_check", "Check whether the repo docs follow the code and propose the fixes to development.", "POST", "/api/athena/docs/check", "Check the documents", section="Development",
             group="development", label="Check documents", read_only=True),
    ]
