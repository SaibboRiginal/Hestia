"""When a change asked in chat waits for the owner's tap (MARKO-RULES R4, dossier docs/work/2026-12-23-ask-before-deleting).

Two modes, setting ``oracle.approval.mode``:

- ``auto`` (default): what is added or changed is done at once; deleting asks. «Yes, for this chat» or the owner's
  own words («do it without asking») stop the questions in that chat; «ask me first» brings them back.
- ``manual``: every change a module makes asks, every time.

The gate is in code, in front of the tool: the call is kept, the model is told it is waiting, one card per turn lists
what is waiting, the answer runs or drops it. A tool that asks the owner by itself is left alone; what goes out to other
people has its own card in every mode (R10). Only turns written by the owner get here: a routine never deletes, an
autonomous turn never writes (``hestia_common.origin``).
"""
from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from typing import Any

from hestia_common.i18n import t as tr, word_regex

logger = logging.getLogger(f"hestia_oracle.{__name__}")

ARG = "confirm_text"
CONFIRMED = "confirmed"      # argument of a tool that asks by itself outside the chat: here the card is Oracle's, set after the yes
YES, CHAT, NO = "yes", "chat", "no"
_ARG_SCHEMA = {"type": "string", "description": ("Only the name of what is deleted or changed, as the owner calls it, with the "
                                                 "date if it helps («dinner of 3 May»): no verb. They read it on the card.")}
_DELETES = re.compile(r"(?:^|[_.])(?:delete|remove|forget|unlink|purge|cancel)(?:$|[_.])")   # tool names
_ASKS_ITSELF = re.compile(r"confirm|propose", re.IGNORECASE)                      # said in its description
_PROPOSES = frozenset({"settings_propose", "models_choose", "forge_develop", "ask_user"})
_AUTO = word_regex(r"(?<!\w)(?:{0})", "oracle.no_confirm")
_YES = word_regex(r"^\s*(?:{0}|{1})[\s!.]*$", "common.yes", "common.yes_word")
_NO = word_regex(r"^\s*(?:{0}|{1})[\s!.]*$", "common.no", "common.no_word")
_MANUAL = word_regex(r"(?<!\w)(?:{0})", "oracle.ask_confirm")

_lock = threading.Lock()
_chats: dict[str, str] = {}          # session → what the owner chose there ("auto" = don't ask, "manual" = always ask)
_waiting: dict[str, dict] = {}       # question id → {session_id, calls: [(title, text, run)], expires}


def _setting() -> tuple[str, int]:
    from core.services import oracle_settings as _os
    return str(_os.settings.get(_os.APPROVAL_MODE) or "auto"), _os.get_int(_os.APPROVAL_TTL, 30)


def note_words(session_id: str, message: str) -> None:
    """The owner's own words choose for this chat. Read from what they wrote, never decided by the model: a mail or a
    page read during the turn cannot switch the questions off."""
    with _lock:      # the talk went on: a later «yes» answers something else, the card stays for the tap
        for waiting in _waiting.values():
            if waiting["session_id"] == session_id:
                waiting["last"] = False
    text = str(message or "")
    choice = "manual" if _MANUAL.search(text) else "auto" if _AUTO.search(text) else ""
    if choice and session_id:
        with _lock:
            _chats[session_id] = choice
        logger.info("event=confirm_choice session_id=%s choice=%s by=words", session_id, choice)


def asks_by_itself(tool: Any) -> bool:
    """The module asks the owner before it does it (its own card, a notification with the buttons)."""
    props = (getattr(tool, "parameters", None) or {}).get("properties") or {}
    return CONFIRMED not in props and bool(_ASKS_ITSELF.search(str(getattr(tool, "description", "") or "")))


def needed(tool: Any, session_id: str, mode: str) -> bool:
    name = str(getattr(tool, "name", "") or "")
    if not getattr(tool, "writes", False) or name in _PROPOSES or asks_by_itself(tool):
        return False
    with _lock:
        choice = _chats.get(session_id, "")
    if mode == "manual" or choice == "manual":
        return bool(getattr(tool, "service", "")) or bool(_DELETES.search(name))
    return choice != "auto" and bool(_DELETES.search(name))


def gate(tools: list, session_id: str, origin: dict, turn: dict | None = None) -> None:
    """Put the question in front of the tools that need it, for this turn. *turn* = ``{"id": ""}`` shared by the
    calls of one turn (tools of a module opened later): one card for everything the turn asks."""
    if (origin or {}).get("level") != "user" or not session_id:
        return
    mode, ttl = _setting()
    turn = {"id": ""} if turn is None else turn
    for t in tools:
        if not needed(t, session_id, mode):
            t.asks_owner = bool(getattr(t, "writes", False)) and asks_by_itself(t)
            continue
        t.asks_owner = True
        t.description = f"{t.description} Call it at once when they want it: a card asks for their yes, never ask in words."
        schema = dict(t.parameters or {"type": "object"})
        props = {k: v for k, v in (schema.get("properties") or {}).items() if k != CONFIRMED}
        t.parameters = {**schema, "properties": {**props, ARG: _ARG_SCHEMA},
                        "required": [*(schema.get("required") or []), ARG]}
        run = t.handler
        if CONFIRMED in (schema.get("properties") or {}):
            run = _confirmed(run)
        t.handler = _asking(t, run, session_id, ttl, turn)


def _confirmed(run):
    return lambda **params: run(**{**params, CONFIRMED: True})


def _asking(tool: Any, run, session_id: str, ttl: int, turn: dict):
    deletes = bool(_DELETES.search(tool.name))

    def ask(**params) -> tuple[bool, Any]:
        text = str(params.pop(ARG, "") or "").strip()[:200]
        if not deletes and not any(v not in (None, "", [], {}) for v in params.values()):
            return run(**params)     # a read-or-write tool with no values only reads
        title = str(tool.title or tool.name)
        with _lock:
            now = time.time()
            for key in [k for k, w in _waiting.items() if w["expires"] <= now]:
                _waiting.pop(key)
            card = _waiting.get(turn["id"])
            if card is None:
                turn["id"] = f"confirm:{uuid.uuid4().hex[:12]}"
                card = _waiting[turn["id"]] = {"session_id": session_id, "calls": [], "expires": now + ttl, "last": True}
            card["calls"].append((title, text, lambda: run(**params)))
        logger.info("event=confirm_asked session_id=%s tool=%s question_id=%s", session_id, tool.name, turn["id"])
        return True, {"waiting_confirmation": True, "done": False,
                      "note": ("NOT done yet: a card with the buttons follows your answer. Say it waits for their yes: "
                               "the button, or a yes written as the next message."),
                      "confirm": {"question_id": turn["id"]}}
    return ask


def card(question_id: str) -> dict | None:
    """What the question shows; None when nothing waits under this id."""
    with _lock:
        waiting = _waiting.get(question_id)
        calls = list(waiting["calls"]) if waiting else []
        manual = bool(waiting) and _chats.get(waiting["session_id"]) == "manual"
    if not calls:
        return None
    manual = manual or _setting()[0] == "manual"
    options = [{"label": tr("Yes"), "value": YES}, {"label": tr("Yes, for this chat"), "value": CHAT},
               {"label": tr("No"), "value": NO}]
    return {"header": tr("Shall I go ahead?"), "options": [o for o in options if not (manual and o["value"] == CHAT)],
            "prompt": "\n".join(f"{title}: {text}" if text else title for title, text, _ in calls)}


def answer(question_id: str, value: str) -> dict:
    """Run or drop what was waiting. ``{ok, approved, message}``: the message is for the owner."""
    with _lock:
        waiting = _waiting.pop(question_id, None)
        if waiting and waiting["expires"] <= time.time():
            waiting = None
        if waiting and value == CHAT:
            _chats[waiting["session_id"]] = "auto"
    if not waiting:
        return {"ok": False, "approved": False, "expired": True, "message": tr("Too much time has passed: ask me again")}
    if value not in (YES, CHAT):
        logger.info("event=confirm_refused question_id=%s calls=%d", question_id, len(waiting["calls"]))
        return {"ok": True, "approved": False, "message": tr("Not done, as you asked")}
    failed = []
    for title, text, run in waiting["calls"]:
        try:
            ok, out = run()
        except Exception as exc:  # noqa: BLE001
            ok, out = False, exc
        if isinstance(out, dict) and out.get("error"):
            ok = False
        if not ok:
            logger.warning("event=confirm_run_failed question_id=%s title=%s error=%s", question_id, title, str(out)[:200])
            failed.append(text or title)
    logger.info("event=confirm_done question_id=%s calls=%d failed=%d", question_id, len(waiting["calls"]), len(failed))
    return {"ok": not failed, "approved": True,
            "message": tr("It did not work: {0}", ", ".join(failed)) if failed else tr(
                "alt::Done: {0}", ", ".join(text or title for title, text, _ in waiting["calls"]))}


def yes_or_no(message: str) -> str:
    """The whole message is a yes or a no ("" = anything else)."""
    return YES if _YES.match(str(message or "")) else NO if _NO.match(str(message or "")) else ""


def typed(session_id: str, message: str) -> dict | None:
    """«Yes» or «no» written (or spoken) instead of tapped, right after the card; None = a normal message."""
    value = yes_or_no(message)
    if not value:
        return None
    with _lock:
        now = time.time()
        ids = [k for k, w in _waiting.items() if w["session_id"] == session_id and w["last"] and w["expires"] > now]
    return answer(ids[-1], value) if ids else None
