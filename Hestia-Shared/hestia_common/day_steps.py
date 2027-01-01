"""The path of the day — the steps each module puts on it (dossier ``docs/work/2026-12-24-day-in-one-tap`` §3.3).

A module that has something to do on a day exposes ``GET /api/module/day?day=YYYY-MM-DD`` and advertises it in its Hub
registration (``capabilities.day_endpoint``). Athena puts the steps of every module and the calendar on one line. Facts only,
fast, never an LLM call.

    from hestia_common.day_steps import day_router, step, call, capabilities as day_capabilities

    app.include_router(day_router("hygieia", lambda day: [step("routine:face", "Face, morning", detail="4 steps",
        icon="droplet", slot="morning", rank=10, page="today", do=call("POST", f"{API}/quick/routine/face"))]))
    caps.update(day_capabilities())

- ``slot`` = part of the day when there is no hour (``at``); ``rank`` = minutes after its beginning (morning 7:00, midday 12:30, afternoon 16:00,
  evening 18:00, any 9:00), so the order inside it too: 10 the face, 20 the clothes, 30 breakfast, 40 the workout, in the evening 120 dinner,
  210 the face. An open step never stands in the past: late, it comes now.
- ``state`` ``done`` (with ``at`` = when it was really done) or ``open``. There is no «missed»: an open step whose time went
  by leaves the path, the past holds only what was done.
- ``do`` / ``undo`` / ``skip`` = calls of the module itself (``{method, path, body}``); ``skip`` missing = Athena remembers «not today».
- ``need`` = id of the same thing in the weekly plan (``hestia_common.coach``): the step takes the hour the plan gave it.
- ``title`` is already in the owner's language and never names a module.
"""
from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any, Callable, Iterable

logger = logging.getLogger("hestia_common.day_steps")

PATH = "/api/module/day"
CAPABILITY = "day_endpoint"
SLOTS = ("morning", "midday", "afternoon", "evening", "any")


def capabilities(path: str = PATH) -> dict[str, str]:
    """Hub capability that puts the module on the path of the day."""
    return {CAPABILITY: path}


def call(method: str, path: str, body: dict | None = None, *, back: dict | None = None) -> dict[str, Any]:
    """A call of the module: the client sends it to the module of the step. ``back`` = the call that takes it back."""
    return {"method": method.upper(), "path": path, "body": body or {}, **({"back": back} if back else {})}


def step(id: str, title: str, *, detail: str = "", icon: str = "", page: str = "", at: str = "", slot: str = "any",
         rank: int = 50, state: str = "open", do: dict | None = None, undo: dict | None = None, skip: dict | None = None,
         need: str = "", label: str = "") -> dict[str, Any]:
    """One step. ``label`` = words of its button when «Done» does not say it («I'm wearing this»)."""
    if slot not in SLOTS:
        raise ValueError(f"step {id}: slot {slot!r} not in {SLOTS}")
    if state not in ("open", "done"):
        raise ValueError(f"step {id}: state {state!r} is open or done")
    out: dict[str, Any] = {"id": str(id), "title": str(title or "").strip(), "detail": str(detail or "").strip(), "icon": icon,
                           "page": page, "at": str(at or ""), "slot": slot, "rank": int(rank), "state": state}
    out.update({k: v for k, v in (("do", do), ("undo", undo), ("skip", skip), ("need", need), ("label", label)) if v})
    return out


def day_router(module: str, builder: Callable[[date], Iterable[dict]], path: str = PATH, today: Callable[[], date] | None = None):
    """``GET path?day=`` from ``builder(day)``. A failing builder answers no step (logged): the path goes on without it."""
    from fastapi import APIRouter, HTTPException

    router = APIRouter()

    @router.get(path)
    def module_day(day: str = "") -> dict:
        try:
            d = date.fromisoformat(day) if day else today() if today else datetime.now().date()
        except ValueError:
            raise HTTPException(status_code=400, detail="day must be YYYY-MM-DD")
        try:
            steps = [s for s in builder(d) or [] if s.get("title")]
        except Exception as exc:  # noqa: BLE001
            logger.warning("[🔄] event=day_steps_failed module=%s day=%s error=%s fallback=none", module, d, exc)
            return {"module": module, "date": d.isoformat(), "steps": [], "failed": True}
        return {"module": module, "date": d.isoformat(), "steps": steps}

    return router
