"""Goal for a conversation (Cindy idea 23, dossier docs/work/2026-10-24-whole-cindy-brainstorm).

The owner fixes a goal in a chat («goal: sort out October's expense categories», or the model calls
``goal_set`` when he asks for a long job). After answering each of his messages the assistant works on the goal for a
few more rounds of the agent loop, then reports; his messages always come first (a round runs only after his
message is answered) and he can stop it at any time («stop the goal» → ``goal_stop``). The model ends it with
``goal_done``. Budget: ``oracle.goal.rounds`` rounds in all and ``oracle.goal.rounds_per_answer`` per answer.
Kept in Archive (``oracle-store``, kind ``goal``, ref = session) so a restart does not lose it. Only the owner's turns
(origin ``user``) run goal rounds.
"""
from __future__ import annotations

import logging
import re

from hestia_common.i18n import word_regex
import uuid
from datetime import datetime, timezone
from typing import Any
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_oracle.conversation_goal")

TOTAL_ROUNDS = "oracle.goal.rounds"
ROUNDS_PER_ANSWER = "oracle.goal.rounds_per_answer"
_STORE = "api/oracle-store/records"
_PREFIX = word_regex(r"^\s*(?:{0})\s*:\s*(.+)$", "goal.word", flags=re.IGNORECASE | re.DOTALL)
_STOP = word_regex(r"\b(?:{1})\b.*\b(?:{0})\b|\b(?:{0})\b.*\b(?:{1})\b", "goal.word", "goal.stop")

_cache: dict[str, dict | None] = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_prefix(message: str) -> str:
    """«goal: X» at the start of a message → X (the goal), else ""."""
    m = _PREFIX.match(message or "")
    return m.group(1).strip()[:500] if m else ""


def is_stop(message: str) -> bool:
    return bool(_STOP.search(message or ""))


# ── storage ──────────────────────────────────────────────────────────────────
def _save(hub, goal: dict, deleted: bool = False) -> None:
    row = {"kind": "goal", "id": goal["id"], "ref_id": goal["session_id"], "at": goal.get("created_at"),
           "data": goal, "updated_at": _now(), "deleted": deleted}
    try:
        ok, res = hub.route_to_service("archive", _STORE, "PUT", body={"rows": [row]}, timeout=6)
        if not ok:
            logger.warning("[🔄] event=goal_store_failed session_id=%s error=%s", goal["session_id"], str(res)[:160])
    except Exception as exc:
        logger.warning("[🔄] event=goal_store_failed session_id=%s error=%s", goal["session_id"], exc)


def active(hub, session_id: str) -> dict | None:
    if not session_id:
        return None
    if session_id in _cache:
        return _cache[session_id]
    goal = None
    try:
        ok, res = hub.route_to_service("archive", _STORE, "GET", query={"kind": "goal", "ref_id": session_id},
                                       timeout=6)
        if not ok:      # not «no goal»: ask again at the next turn
            raise RuntimeError(str(res)[:160])
        rows = (res or {}).get("rows") if isinstance(res, dict) else []
        live = [dict(r.get("data") or {}) for r in rows or [] if (r.get("data") or {}).get("state") == "active"]
        goal = live[-1] if live else None
    except Exception as exc:
        logger.warning("[🔄] event=goal_load_failed session_id=%s error=%s fallback=retry_next_turn", session_id, exc)
        return None
    _cache[session_id] = goal
    return goal


def set_goal(hub, session_id: str, text: str) -> dict:
    old = active(hub, session_id)
    if old:
        old.update(state="replaced", ended_at=_now())
        _save(hub, old)
    goal = {"id": f"goal_{uuid.uuid4().hex[:10]}", "session_id": session_id, "text": text.strip()[:500],
            "state": "active", "rounds": 0, "notes": [], "created_at": _now()}
    _save(hub, goal)
    _cache[session_id] = goal
    logger.info("event=goal_set session_id=%s goal_id=%s", session_id, goal["id"])
    return goal


def end(hub, session_id: str, state: str, summary: str = "") -> dict | None:
    goal = active(hub, session_id)
    if not goal:
        return None
    goal.update(state=state, ended_at=_now(), summary=str(summary or "")[:1000])
    _save(hub, goal)
    _cache[session_id] = None
    logger.info("event=goal_ended session_id=%s goal_id=%s state=%s rounds=%s", session_id, goal["id"], state,
                goal.get("rounds"))
    return goal


def note_round(hub, goal: dict, answer: str) -> None:
    goal["rounds"] = int(goal.get("rounds") or 0) + 1
    goal["notes"] = (list(goal.get("notes") or []) + [str(answer or "")[:400]])[-6:]
    _save(hub, goal)


def budget() -> tuple[int, int]:
    from core.services import oracle_settings as s
    return s.get_int(TOTAL_ROUNDS, 1), s.get_int(ROUNDS_PER_ANSWER, 1)


def continuation_message(goal: dict) -> str:
    notes = "\n".join(f"- {n}" for n in (goal.get("notes") or [])[-3:])
    total, _ = budget()
    return (f"[Conversation GOAL, round {int(goal.get('rounds') or 0) + 1}/{total}] {goal['text']}\n"
            + (f"Done so far:\n{notes}\n" if notes else "")
            + "Do the next step with the tools. If the goal is reached call goal_done with a summary; "
              "if you need the user ask with ask_user. Answer briefly: what you did this round.")


# ── tools for the agent loop ─────────────────────────────────────────────────
def tool_specs() -> list[dict[str, Any]]:
    return [
        {"name": "goal_set", "description": "Set a goal for this conversation when the user asks for "
                                            "long multi-step work: after each answer you keep working on it for a few "
                                            "rounds and update it.",
         "parameters": {"type": "object", "properties": {"text": {"type": "string", "description": "The goal"}},
                        "required": ["text"]}, "title": tr("Goal")},
        {"name": "goal_done", "description": "The conversation goal is reached: close it with a summary.",
         "parameters": {"type": "object", "properties": {"summary": {"type": "string"}}, "required": []},
         "title": tr("Goal reached")},
        {"name": "goal_stop", "description": "Stop the conversation goal (the user asks so).",
         "parameters": {"type": "object", "properties": {}}, "title": tr("Stop goal")},
    ]
