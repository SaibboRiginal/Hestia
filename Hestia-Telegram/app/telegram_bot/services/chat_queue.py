"""Chat queue — messages written while Oracle is offline.

SPEC docs/work/2026-10-19-oracle-offline §3. A message Oracle did not accept is stored in Archive
(``/api/chat-queue``, client ``telegram``) and the user gets a fixed reply. When Oracle is back, Chronos calls
``POST /api/chat-queue/drain`` (capability ``chat_queue_drain``); the same drain runs at startup. Chat by chat,
all of a chat's messages in one turn where the assistant decides how to answer (v3 C), as a reply to the last one.
"""
from __future__ import annotations

import logging
import threading
from html import escape
from typing import Any

import requests

from telegram_bot import core
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_telegram.chat_queue")

CLIENT = "telegram"
DRAIN_PATH = "/api/chat-queue/drain"
FILE_OFFLINE_TEXT = "🟠 <b>Not available</b>\nI can't read the file right now: send it to me again later."
_drain_lock = threading.Lock()


def _archive(method: str, path: str, body: Any = None, query: dict | None = None,
             timeout: float = 8) -> tuple[int, Any]:
    try:
        resp = requests.post(f"{core.HUB_API_URL}/route/archive/{path.lstrip('/')}",
                             json={"method": method, "headers": {}, "query": query or {}, "body": body,
                                   "timeout_seconds": timeout}, timeout=timeout + 4)
        if resp.status_code != 200:
            return resp.status_code, None
        routed = resp.json() or {}
        return int(routed.get("status_code", 500)), routed.get("payload")
    except Exception as exc:
        logger.warning("[🔄] event=chat_queue_archive_failed path=%s error=%s", path, exc)
        return 0, None


def enqueue(chat_id, session_id: str, text: str, message_id: int | None, error: Exception | str = "") -> dict | None:
    """Store a message Oracle did not accept. ``None`` when Archive is unreachable too (caller shows the error)."""
    if not str(text or "").strip():
        return None
    status, item = _archive("POST", "api/chat-queue", {
        "client": CLIENT, "session_id": session_id, "target": str(chat_id), "text": text,
        "client_ref": str(message_id) if message_id is not None else None,
        "meta": {"error": str(error)[:300]}})
    if status >= 400 or not isinstance(item, dict):
        logger.warning("[🔄] event=chat_queue_enqueue_failed chat=%s status=%s", chat_id, status)
        return None
    logger.info("[🔄] event=chat_queued id=%s position=%s error=%s", item.get("id"), item.get("position"),
                str(error)[:120])
    return item


def queued_text(item: dict) -> str:
    position = int(item.get("position") or 1)
    where = f" (n° {position})" if position > 1 else ""
    return tr("🟠 <b>Not available</b>\n<i>Message queued{0}: I'll answer as soon as I can.</i>", where)


def drain_async(reason: str = "") -> bool:
    """Start a drain in the background; False when one is already running."""
    if _drain_lock.locked():
        return False
    threading.Thread(target=drain, args=(reason,), daemon=True, name="telegram-chat-drain").start()
    return True


def drain(reason: str = "") -> dict:
    """Answer the queued messages chat by chat (oldest chat first). Stops at the first Oracle failure (still offline).
    All messages of one chat go to the assistant in one turn (``queued``): it decides whether to answer each, merge
    them, or ask which old ones still matter (oracle-offline v3 C)."""
    if not _drain_lock.acquire(blocking=False):
        return {"status": "busy"}
    answered = failed = 0
    try:
        # At startup nobody else is answering: what the previous run took and never finished is taken again at once.
        stale = {"stale_seconds": 0} if reason == "startup" else {}
        status, payload = _archive("GET", "api/chat-queue", query={"client": CLIENT, "state": "queued", **stale})
        items = (payload or {}).get("items") if isinstance(payload, dict) else None
        if status >= 400 or not items:
            return {"status": "ok", "answered": 0}
        logger.info("event=chat_queue_drain_start items=%d reason=%s", len(items), reason or "-")
        chats: dict[tuple[str, str], list[dict]] = {}
        for item in items:                     # oldest first: dict order = first message of each chat
            if str(item.get("target") or ""):
                chats.setdefault((str(item["target"]), str(item.get("session_id") or "")), []).append(item)
        for chat_items in chats.values():
            claimed = []
            for item in chat_items:
                code, got = _archive("POST", f"api/chat-queue/{item['id']}/claim", query=stale)
                if code < 400 and isinstance(got, dict):
                    claimed.append(item)      # else another drain holds it
            if not claimed:
                continue
            ok, detail = _answer(claimed)
            for item in claimed:
                _code, closed = _archive("POST", f"api/chat-queue/{item['id']}/done", {"ok": ok, "detail": detail})
                if isinstance(closed, dict) and closed.get("state") == "failed":
                    notify_given_up(item)
            if ok:
                answered += len(claimed)
                continue
            failed += len(claimed)
            break
        logger.info("event=chat_queue_drain_done answered=%d failed=%d", answered, failed)
        return {"status": "ok", "answered": answered, "failed": failed}
    finally:
        _drain_lock.release()


def notify_given_up(item: dict) -> None:
    """Archive gave up on a queued message (too many drains): tell the owner instead of dropping it silently.

    One notice per message through Hermes (the only messenger to the owner), with the text so it can be written
    again. Core review 2026-11-27 §4.2."""
    from hestia_common.reminders import reminder_event

    text = str(item.get("text") or "").strip()
    quoted = text if len(text) <= 300 else text[:297].rstrip() + "…"
    body = reminder_event(
        module="telegram", domain="chat", key=f"chat_queue.failed.{CLIENT}.{item.get('id')}",
        title=tr("Message not answered"),
        text=tr("I couldn't answer this message you wrote while I was not available: «{0}». Write it to me again if it still matters.",  # noqa: E501
                escape(quoted)),
        actions=[], level="warning")
    try:
        resp = requests.post(f"{core.HUB_API_URL}/route/hermes/api/events/ingest",
                             json={"method": "POST", "headers": {}, "query": {}, "body": body,
                                   "timeout_seconds": 8}, timeout=12)
        logger.info("[🔄] event=chat_queue_given_up_notified id=%s status=%s", item.get("id"), resp.status_code)
    except Exception as exc:
        logger.warning("[🔄] event=chat_queue_given_up_notify_failed id=%s error=%s", item.get("id"), exc)


def _answer(items: list[dict]) -> tuple[bool, str]:
    from telegram_bot.services.chat_service import OracleUnavailable, ask_oracle, send_oracle_questions

    last = items[-1]
    chat_id = int(last["target"])
    ref = last.get("client_ref")
    what = tr("to the queued message") if len(items) == 1 else tr("to the {0} queued messages", len(items))
    try:
        status_msg = core.bot.send_message(
            chat_id, tr("<i>Answering {0}…</i>", what), parse_mode="HTML",
            reply_to_message_id=int(ref) if ref and str(ref).isdigit() else None,
            allow_sending_without_reply=True)
    except Exception as exc:
        return False, f"telegram: {exc}"[:300]
    queued = [{"text": str(i["text"]), "written_at": i.get("created_at")} for i in items]
    try:
        result = ask_oracle(chat_id, str(last["session_id"]), "", status_msg.message_id, queued=queued)
        send_oracle_questions(chat_id, str(last["session_id"]), result.signals, result.questions)
        return True, ""
    except OracleUnavailable as exc:
        core.bot.edit_message_text(tr("<i>I can't answer yet: it stays in the queue.</i>"),
                                   chat_id=chat_id, message_id=status_msg.message_id, parse_mode="HTML")
        return False, str(exc)[:300]
    except Exception as exc:
        logger.warning("event=chat_queue_answer_failed chat=%s error=%s", chat_id, exc)
        core.bot.edit_message_text(tr("🔴 <b>I couldn't answer</b>\nWrite to me again shortly."),
                                   chat_id=chat_id, message_id=status_msg.message_id, parse_mode="HTML")
        return False, str(exc)[:300]
