"""Actions that belong to the Telegram client itself (docs/work/2026-10-23-telegram-from-scratch §5.2): new conversation,
voice answers, help, WebUI access, saved documents, quick reminder/task, a new automatic alert.

They are ``catalog.Tool`` like every module tool (same flow, same confirm, same result card), with a ``handler``
instead of an MCP call. A handler returns a payload (rendered by ``render``) or a ready ``Rendered``.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime

import requests

from telegram_bot import catalog, core, ui
from telegram_bot.render import Action, Rendered
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_telegram.local_actions")

S = {"type": "string"}


class ActionError(Exception):
    """A local action failed: the message is already a sentence for the user."""
    user_facing = True


def _schema(props: dict | None = None, required: list | None = None) -> dict:
    return {"type": "object", "properties": props or {}, "required": required or []}


# ── chat ─────────────────────────────────────────────────────────────────────

def _new_chat(chat_id, args):
    core.reset_session(str(chat_id))   # the chat before stays in the history: only «Delete» deletes it
    return Rendered(ui.outcome(tr("New conversation")) + "\n" + ui.note(tr("Let's start from scratch: write to me.")))


def _voice(chat_id, args, on: bool | None = None):
    from telegram_bot.services import voice_service
    value = (not voice_service.is_live(chat_id)) if on is None else on
    voice_service.set_live(chat_id, value)
    text = (tr("I also answer your voice messages aloud.") if value
            else tr("I answer only in text; under each answer there is «Listen»."))
    return Rendered(ui.card(tr("Voice replies: ") + (tr("yes") if value else tr("no")), [ui.esc(text)]),
                    rows=[[ui.button(tr("Turn off") if value else tr("Turn on"), "n:voice")]])


def _help(chat_id, args):
    from telegram_bot import nav
    html, rows = nav.help_page()
    return Rendered(html, rows=rows)


# ── WebUI access (Telegram → WebUI admin API: the one guarded exception to Hub-only) ──

def _webui_url() -> str:
    return os.getenv("WEBUI_API_URL", "http://hestia_webui:19015").rstrip("/")


def _webui_headers() -> dict:
    secret = os.getenv("WEBUI_ADMIN_SECRET", "").strip()
    return {"X-WebUI-Admin-Secret": secret} if secret else {}


def _webui(method: str, path: str, timeout: float = 10) -> dict:
    try:
        resp = requests.request(method, f"{_webui_url()}/api/webui/admin/{path}", headers=_webui_headers(),
                                timeout=timeout)
        resp.raise_for_status()
        return resp.json() if resp.content else {}
    except Exception as exc:  # noqa: BLE001
        logger.warning("event=webui_admin_failed path=%s error=%s", path, exc)
        raise ActionError(tr("The web page does not answer, try again shortly.")) from exc


def public_webui_url() -> str:
    url = os.getenv("WEBUI_PUBLIC_URL", "").rstrip("/")
    if url:
        return url
    try:
        return str(_webui("GET", "public-url").get("public_url") or "").rstrip("/")
    except ActionError:
        return ""


def _connect(chat_id, args):
    """«Connect me»: opens the way from outside home; the app takes the address by itself (push) or from the button."""
    core.bot.send_chat_action(chat_id, "typing")
    data = _webui("POST", "connect", timeout=90)
    if not data.get("ready"):
        return Rendered(ui.card(tr("I am opening the way from outside home"), [
            ui.esc(tr("The first time it takes a couple of minutes: tap again shortly."))]),
            actions=[Action(tr("Try again"), "connect")])
    text = (tr("Open the app of {assistant}: it connects by itself.") if data.get("told")
            else tr("Tap here from the phone or tablet where the app is."))
    logger.info("event=way_from_outside_sent told=%s", bool(data.get("told")))
    return Rendered(ui.card(tr("You are connected"), [ui.esc(text)]),
                    rows=[[ui.button(tr("Open the app"), url=str(data.get("link") or ""), style="primary")]])


def _webui_token(chat_id, args):
    data = _webui("POST", "generate-token")
    if data.get("closed"):      # devices are recognised one by one: a code would open nothing, the app does
        return _connect(chat_id, args)
    token = str(data.get("token") or "")
    try:
        hours = int(float(data.get("lifetime_hours") or 72))
    except (TypeError, ValueError):
        hours = 72
    base = os.getenv("WEBUI_PUBLIC_URL", "").rstrip("/") or str(data.get("public_url") or "").rstrip("/") \
        or public_webui_url()
    lines = [tr("Valid {0} hours; the previous code no longer works.", hours)]
    rows = []
    if base:
        rows.append([ui.button(tr("Open the web page"), url=f"{base}?token={token}")])
    else:
        lines.append(ui.note(tr("Public address not active: open the page from your home computer.")))
    rows.append([ui.button(tr("Copy the code"), copy=token)])
    logger.info("event=webui_token_generated chat_id=%s", chat_id)
    return Rendered(ui.card(tr("Access to the web page"), [ui.esc(lines[0]), *lines[1:]]), rows=rows)


def _webui_revoke(chat_id, args):
    _webui("POST", "revoke-token")
    logger.info("event=webui_token_revoked chat_id=%s", chat_id)
    return Rendered(ui.outcome(tr("Access revoked")) + "\n" + ui.note(tr("To get in again you need a new code.")))


def _webui_status(chat_id, args):
    data = _webui("GET", "token-status")
    active = bool(data.get("active"))
    lines = [f"{ui.tone_dot('success' if active else 'warning')} {tr('Active') if active else tr('No active access')}"]
    if active and data.get("remaining_hours") is not None:
        lines.append(tr("Expires in {0} hours", ui.esc(data.get('remaining_hours'))))
    return Rendered(ui.card(tr("Access to the web page"), lines),
                    actions=[Action(tr("New code"), "webui_token")] + ([Action(tr("Revoke"), "webui_revoke",
                                                                              style="danger")] if active else []))


# ── documents saved in memory ────────────────────────────────────────────────

def _documents(chat_id, args):
    ok, docs = catalog.route("archive", "api/documents", query={"chat_id": str(chat_id), "limit": 20}, timeout=10)
    if not ok:
        raise ActionError(tr("I can't read the documents right now."))
    docs = docs if isinstance(docs, list) else (docs or {}).get("items", []) if isinstance(docs, dict) else []
    if not docs:
        return Rendered(ui.card(tr("Saved documents"), [ui.note(tr("No documents: send me a file to save it."))]))
    from telegram_bot.inputs import human_datetime
    lines, actions = [], []
    for d in docs[:12]:
        title = d.get("title") or d.get("filename") or tr("Document")
        meta = [tr("kept forever") if d.get("is_permanent") else "", human_datetime(str(d.get("created_at") or "")[:10])]
        lines.append(ui.item(title, [m for m in meta if m]))
        actions.append(Action(tr("Delete {0}", ui.label(title, 14)), "document_created_delete",
                              {"document_id": str(d.get("document_id"))}))
        if not d.get("is_permanent"):
            actions.append(Action(tr("Keep {0}", ui.label(title, 14)), "document_pin",
                                  {"document_id": str(d.get("document_id"))}))
    return Rendered(ui.card(tr("Saved documents"), lines, subtitle=tr("{0} in memory", len(docs))), actions=actions[:12])


def _document_pin(chat_id, args):
    doc_id = str(args.get("document_id") or "")
    ok, _ = catalog.route("archive", f"api/documents/{doc_id}/permanent", "PATCH", body={"is_permanent": True})
    if not ok:
        raise ActionError(tr("I couldn't keep it."))
    return Rendered(ui.outcome(tr("I keep it forever")), actions=[Action(tr("Documents"), "documents")])


def _document_delete(chat_id, args):
    doc_id = str(args.get("document_id") or "")
    ok, _ = catalog.route("archive", f"api/documents/{doc_id}", "DELETE")
    if not ok:
        raise ActionError(tr("I couldn't delete it."))
    return Rendered(ui.outcome(tr("Document deleted")), actions=[Action(tr("Documents"), "documents")])


# ── quick reminder / task / alert ────────────────────────────────────────────

def _remind(args: dict) -> None:
    """In the owner's calendar (Chronos), like the ones written on the site: told at its time, or in the morning of the
    day when there is no time."""
    when = str(args.get("start_at") or args.get("due") or "") or datetime.now().date().isoformat()
    ok, _ = catalog.route("chronos", "api/agenda/calendar/reminder", "POST", body={
        "title": str(args.get("title") or "").strip(), "note": str(args.get("note") or "").strip() or None, "start": when,
        "all_day": "T" not in when})
    if not ok:
        raise ActionError(tr("I couldn't save it, try again shortly."))


def _new_reminder(chat_id, args):
    _remind(args)
    from telegram_bot.inputs import human_datetime
    return Rendered(ui.outcome(tr("Reminder saved")) + "\n" + ui.item(
        str(args.get("title") or ""), [human_datetime(str(args.get("start_at") or ""))]))


def _new_task(chat_id, args):
    _remind(args)
    return Rendered(ui.outcome(tr("Task saved")) + "\n" + ui.item(str(args.get("title") or "")))


def _new_alert(chat_id, args):
    ok, payload = catalog.route("oracle", "api/subscriptions/compile", "POST", body={
        "message": str(args.get("request") or ""), "session_id": core.get_session(str(chat_id)),
        "notify_target": str(chat_id)}, timeout=30)
    if not ok:
        raise ActionError(tr("I couldn't create the alert, try again shortly."))
    text = str((payload or {}).get("message") or tr("Alert created.")) if isinstance(payload, dict) else tr("Alert created.")
    return Rendered(ui.outcome(tr("Automatic alert")) + "\n" + ui.esc(ui.strip_emoji(text)),
                    actions=[Action(tr("Active alerts"), "notifications_active")])


def _pause_vote(chat_id, args):
    until = core.snooze_feedback(str(chat_id))
    if not until:
        raise ActionError(tr("I couldn't, try again shortly."))
    from telegram_bot.inputs import human_datetime
    return Rendered(ui.outcome(tr("No rating requests")) + "\n" + ui.note(tr("Until {0}.", human_datetime(until[:10]))))


def tools() -> list[catalog.Tool]:
    T = catalog.Tool
    dt = {"type": "string", "format": "date-time", "title": "When"}
    return [
        T("new", "New conversation", "Starts from scratch: the previous chat stays in the history", group="system",
          hints={"section": "Chat"}, writes=True, handler=_new_chat),
        T("voice", "Voice replies", "Turns voice replies to voice messages on or off", group="system",
          hints={"section": "Chat"}, handler=_voice),
        T("voice_on", "Turn on voice replies", "", group="system", hints={"section": "internal"},
          handler=lambda c, a: _voice(c, a, on=True)),
        T("voice_off", "Turn off voice replies", "", group="system", hints={"section": "internal"},
          handler=lambda c, a: _voice(c, a, on=False)),
        T("help", "How to use it", "Quick guide and shortcuts", group="system", hints={"section": "Chat"},
          handler=_help),
        T("connect", "Connect me", "Opens the way from outside home for the app on phone and tablet", group="system",
          hints={"section": "Web page", "primary": 2, "label": "Connect me"}, writes=False, handler=_connect),
        T("webui_token", "Access to the web page", "A code to enter the web page", group="system",
          hints={"section": "Web page", "primary": 3, "label": "Web access"}, writes=False,
          handler=_webui_token),
        T("webui_status", "Web access status", "", group="system", hints={"section": "Web page"},
          handler=_webui_status),
        T("webui_revoke", "Revoke web access", "Closes access to the web page", group="system",
          hints={"section": "Web page"}, writes=True, destructive=True, handler=_webui_revoke),
        T("documents", "Saved documents", "The files you sent me that I remember", group="memory",
          hints={"section": "Documents", "primary": 4}, handler=_documents),
        T("document_pin", "Keep a document", "", group="memory", hints={"section": "Documents"},
          schema=_schema({"document_id": {**S, "title": "Document"}}, ["document_id"]), writes=True,
          handler=_document_pin),
        T("document_created_delete", "Delete a document", "", group="memory", hints={"section": "Documents"},
          schema=_schema({"document_id": {**S, "title": "Document"}}, ["document_id"]), writes=True,
          destructive=True, handler=_document_delete),
        T("new_reminder", "New reminder", "I'll remind you at the right time", group="day",
          hints={"section": "Reminders and tasks", "primary": 5},
          schema=_schema({"title": {**S, "title": "About what"}, "start_at": dt,
                          "note": {**S, "title": "Note"}}, ["title", "start_at"]),
          writes=True, handler=_new_reminder),
        T("new_activity", "New task", "Something to do, with or without a deadline", group="day",
          hints={"section": "Reminders and tasks"},
          schema=_schema({"title": {**S, "title": "What"}, "due": {"type": "string", "format": "date",
                                                                   "title": "By when"},
                          "note": {**S, "title": "Note"}}, ["title"]),
          writes=True, handler=_new_task),
        T("new_alert", "New automatic alert", "Tell me what to keep an eye on and when to alert you",
          group="notifications", hints={"section": "Automatic alerts", "primary": 1},
          schema=_schema({"request": {**S, "title": "What should I keep an eye on?",
                                      "examples": ["houses in Udine under €150,000"]}}, ["request"]),
          writes=True, handler=_new_alert),
        T("rating_paused", "No more rating requests", "For a few days I won't ask you to rate answers",
          group="system", hints={"section": "Chat"}, writes=True, handler=_pause_vote),
        *transfer_tools(),
    ]


def transfer_tools() -> list[catalog.Tool]:
    from telegram_bot import transfer_actions
    return transfer_actions.tools()
