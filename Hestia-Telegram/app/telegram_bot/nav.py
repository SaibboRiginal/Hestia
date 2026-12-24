"""Navigation cards (docs/work/2026-10-23-telegram-from-scratch §5.1–5.4): Home, Today, Areas, area card, all actions,
Notifications, Settings. One live navigation message per chat, edited in place; opening a new one collapses the old.

Callback data (≤ 64 bytes, short ids from ``store``):
``n:today`` · ``n:areas`` · ``n:a:<area>`` · ``n:all:<area>:<page>`` · ``n:s:<area>:<section>:<page>`` · ``n:ntf`` ·
``n:nd:<id>`` · ``n:imp`` · ``n:voice`` · ``t:<tool id>`` (run an action, ``actions``) · ``x:noop``.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone
from typing import Any

from telebot.types import KeyboardButton, ReplyKeyboardMarkup

from message_format import html_to_plain_text, normalize_telegram_html, sanitize_telegram_html
from telegram_bot import catalog, core, store, ui, usage
from hestia_common.i18n import month_name, weekday_name
from telegram_bot.menu import model
from telegram_bot.render import render
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_telegram.nav")

CARD_DELETE_WINDOW = 47 * 3600     # Telegram refuses deleting bot messages older than 48 h


# ── placing messages ─────────────────────────────────────────────────────────

def place(chat_id, html: str, markup=None, message_id: int | None = None, *, live: bool = True,
          preview: bool = False) -> int | None:
    """Edit ``message_id`` in place, or send a new live card (collapsing the previous one)."""
    html = ui.fit(html)
    if message_id:
        try:
            core.bot.edit_message_text(html, chat_id=chat_id, message_id=message_id, parse_mode="HTML",
                                       reply_markup=markup, disable_web_page_preview=not preview)
            _keep_or_follow(chat_id, message_id, live)
            return message_id
        except Exception as exc:
            err = str(exc).lower()
            if "not modified" in err:
                _keep_or_follow(chat_id, message_id, live)
                return message_id
            if "parse entities" in err:
                try:
                    core.bot.edit_message_text(ui.plain(html), chat_id=chat_id, message_id=message_id,
                                               reply_markup=markup)
                    return message_id
                except Exception:  # noqa: BLE001
                    pass
            logger.info("event=card_edit_failed chat_id=%s error=%s fallback=new_message", chat_id, exc)
    if live:
        collapse(chat_id)
    try:
        sent = core.bot.send_message(chat_id, html, parse_mode="HTML", reply_markup=markup,
                                     disable_web_page_preview=not preview)
    except Exception as exc:
        if "parse entities" not in str(exc).lower():
            raise
        sent = core.bot.send_message(chat_id, ui.plain(html), reply_markup=markup)
    mid = getattr(sent, "message_id", None)
    if live and mid:
        store.set_card(chat_id, mid)
    return mid


def _keep_or_follow(chat_id, message_id: int, live: bool) -> None:
    """A result written where the navigation card was is no longer that card: the next one opened must not delete it."""
    if live:
        store.set_card(chat_id, message_id)
    elif (store.get_card(chat_id) or {}).get("message_id") == message_id:
        store.drop_card(chat_id)


def drop_buttons(chat_id, message_id: int) -> None:
    try:
        core.bot.edit_message_reply_markup(chat_id, message_id, reply_markup=None)
    except Exception:  # noqa: BLE001
        pass


def collapse(chat_id) -> None:
    """The previous navigation card goes away (deleted when Telegram allows, else its buttons are removed)."""
    card = store.get_card(chat_id)
    if not card:
        return
    store.drop_card(chat_id)
    try:
        if time.time() - float(card.get("at", 0)) < CARD_DELETE_WINDOW:
            core.bot.delete_message(chat_id, card["message_id"])
            return
    except Exception:  # noqa: BLE001
        pass
    try:
        core.bot.edit_message_reply_markup(chat_id, card["message_id"], reply_markup=None)
    except Exception:  # noqa: BLE001
        pass


def reply_keyboard(menu: model.Menu) -> ReplyKeyboardMarkup:
    kb = ReplyKeyboardMarkup(resize_keyboard=True, is_persistent=True,
                             input_field_placeholder=tr("Write to me or tap a button"))
    for row in menu.keyboard:
        kb.row(*[KeyboardButton(tr(menu.doors.get(k, k))) for k in row if menu.doors.get(k, k)])
    return kb


def back_row(*buttons) -> list:
    return [b for b in buttons if b is not None]


# ── Home ─────────────────────────────────────────────────────────────────────

def _today_words(d: date | None = None) -> str:
    d = d or date.today()
    return f"{weekday_name(d.weekday()).capitalize()} {d.day} {month_name(d.month)}"


def _counts() -> dict:
    ok, payload = catalog.route("hermes", "api/notifications/counts", query={"client": "telegram"}, timeout=6)
    return payload if ok and isinstance(payload, dict) else {}


def _next_event(chat_id) -> str:
    tool = catalog.get("agenda_today")
    if not tool:
        return ""
    ok, payload = catalog.run(tool, chat_id, {}, timeout=8)
    rows = payload.get("events") or payload.get("items") if isinstance(payload, dict) else payload
    if not ok or not isinstance(rows, list):
        return ""
    from telegram_bot.render import _item_line
    now = datetime.now(timezone.utc)
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            at = datetime.fromisoformat(str(row.get("start_at") or "").replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError:
            at = None
        if at and at < now and not row.get("all_day"):
            continue               # begun already: «Next» is what comes
        return _item_line(row)[2:]
    return ""


def home(chat_id) -> None:
    """``/start``: greeting + what is next, with the bottom keyboard (the four doors)."""
    menu = model.current()
    lines = []
    nxt = _next_event(chat_id)
    if nxt:
        lines.append(tr("• Next: {0}", nxt))
    counts = _counts()
    waiting = int(counts.get("pending") or 0) or int(counts.get("unread") or 0)
    if waiting:
        lines.append((tr("• 1 notification to see") if waiting == 1 else tr("• {0} notifications to see", waiting)))
    lines.append(ui.note(tr("Write what you need, or use the buttons below.")))
    from hestia_common.i18n import identity_now
    owner = identity_now().get("owner") or ""          # how he asked to be called (docs/work/2026-11-17-client-names)
    html = ui.card(tr("Hi, {0}", owner) if owner else tr("Hi"), lines, subtitle=_today_words())
    core.bot.send_message(chat_id, html, parse_mode="HTML", reply_markup=reply_keyboard(menu),
                          disable_web_page_preview=True)


# ── Today ────────────────────────────────────────────────────────────────────

def show_today(chat_id, message_id: int | None = None) -> None:
    menu = model.current()
    parts: list[str] = [ui.title_line(tr("Today — {0}", _today_words().lower()), marker=_emoji(menu, "day"))]
    unread = False
    for name in menu.today.get("tools") or []:
        tool = catalog.get(name)
        if not tool:
            continue
        ok, payload = catalog.run(tool, chat_id, {}, timeout=12)
        if not ok:
            unread = True
            continue
        body = render(payload, "", tool=tool.name).html.strip()
        if body:
            parts.append(body)
    if len(parts) == 1:
        parts.append(ui.note(tr("I can't read your day right now. Try again shortly.") if unread else tr("Nothing planned.")))
    # «Now» (Metis: habits, agenda, ideas, each with its reason); the fixed Today actions when it has nothing.
    now = [i for i in usage.now_items() if catalog.get(i["tool"])]
    if now:
        parts.append("\n".join([ui.note(tr("Now"))] + [f"• {ui.esc(menu.label(i['tool']))} — {ui.esc(i['reason'])}"
                                                       for i in now]))
        buttons = [ui.button(menu.label(i["tool"]), f"t:{store.sid(i['tool'])}") for i in now]
    else:
        buttons = [ui.button(menu.label(n), f"t:{store.sid(n)}") for n in menu.today.get("actions") or []
                   if catalog.get(n)]
    rows = ui.grid(buttons) + [[ui.button(tr("Refresh"), "n:today")]]
    place(chat_id, "\n\n".join(parts), ui.keyboard(rows), message_id)


def _emoji(menu: model.Menu, key: str) -> str:
    area = menu.area(key)
    return area.emoji if area else ""


# ── Areas ────────────────────────────────────────────────────────────────────

def show_areas(chat_id, message_id: int | None = None) -> None:
    menu = model.current()
    rows: list = []
    frequent = store.most_used(4, set(menu.tool_area))
    lines = []
    if frequent:
        lines.append(ui.note(tr("Often used")))
        rows += ui.grid([ui.button(menu.label(n), f"t:{store.sid(n)}") for n in frequent])
    rows += ui.grid([ui.button(a.button_text, f"n:a:{a.key}", icon=a.icon) for a in menu.areas
                     if a.key != "other" or a.sections])
    place(chat_id, ui.card(tr("Areas"), lines), ui.keyboard(rows), message_id)


def area(chat_id, key: str, message_id: int | None = None) -> None:
    menu = model.current()
    a = menu.area(key)
    if not a:
        return show_areas(chat_id, message_id)
    lines: list[str] = []
    if a.header and (tool := catalog.get(a.header)):
        ok, payload = catalog.run(tool, chat_id, {}, timeout=12)
        if ok:
            body = render(payload, "", tool=tool.name).html.strip()
            if body:
                lines.append(body)
    primary = [ui.button(menu.label(n), f"t:{store.sid(n)}", style="primary" if i == 0 else "")
               for i, n in enumerate(a.primary) if catalog.get(n)]
    rows = ui.grid(primary)
    if len(a.names) > len(primary):
        rows.append([ui.button(tr("All actions ›"), f"n:all:{a.key}:0")])
    rows.append([ui.button(tr("‹ Areas"), "n:areas")])
    place(chat_id, ui.card(a.label, lines, marker=a.emoji), ui.keyboard(rows), message_id)


def all_actions(chat_id, key: str, page: int = 0, message_id: int | None = None) -> None:
    menu = model.current()
    a = menu.area(key)
    if not a:
        return show_areas(chat_id, message_id)
    sections = list(a.sections)
    if len(sections) > 1:
        rows = [[ui.button(f"{tr(name)} ({len(a.sections[name])})", f"n:s:{a.key}:{i}:0", limit=32)]
                for i, name in enumerate(sections)]
        rows.append([ui.button(f"‹ {a.title}", f"n:a:{a.key}")])
        place(chat_id, ui.card(tr("All actions"), [], marker=a.emoji, crumbs=[a.label]), ui.keyboard(rows),
              message_id)
        return
    section(chat_id, key, 0, page, message_id)


def section(chat_id, key: str, index: int, page: int = 0, message_id: int | None = None) -> None:
    menu = model.current()
    a = menu.area(key)
    if not a or not a.sections:
        return show_areas(chat_id, message_id)
    names = list(a.sections.values())[min(index, len(a.sections) - 1)]
    title = list(a.sections)[min(index, len(a.sections) - 1)]
    start = page * ui.LIST_PAGE
    chunk = names[start:start + ui.LIST_PAGE]
    rows = [[ui.button(menu.label(n), f"t:{store.sid(n)}", limit=40)] for n in chunk]
    nav_row = []
    if page > 0:
        nav_row.append(ui.button(tr("‹ Previous"), f"n:s:{a.key}:{index}:{page - 1}"))
    if start + ui.LIST_PAGE < len(names):
        nav_row.append(ui.button(ui.MORE, f"n:s:{a.key}:{index}:{page + 1}"))
    if nav_row:
        rows.append(nav_row)
    back = f"n:all:{a.key}:0" if len(a.sections) > 1 else f"n:a:{a.key}"
    rows.append([ui.button(tr(ui.BACK), back)])
    place(chat_id, ui.card(title if len(a.sections) > 1 else tr("All actions"), [], marker=a.emoji,
                           crumbs=[a.label]), ui.keyboard(rows), message_id)


# ── Notifications ───────────────────────────────────────────────────────────────

def show_notifications(chat_id, message_id: int | None = None) -> None:
    ok, payload = catalog.route("hermes", "api/notifications",
                                query={"filter": "unread", "limit": 8, "client": "telegram"}, timeout=8)
    items = payload.get("items") if ok and isinstance(payload, dict) else []
    if not ok:
        place(chat_id, ui.error(tr("I can't read the notifications right now")),
              ui.keyboard([[ui.button(tr("Try again"), "n:ntf")]]), message_id)
        return
    lines: list[str] = []
    rows: list = []
    for n in items or []:
        if not isinstance(n, dict):
            continue
        title = n.get("title") or html_to_plain_text(str(n.get("message") or ""))[:60] or tr("Notification")
        dot = ui.tone_dot(ui.LEVEL_TONE.get(str(n.get("level") or "info")))
        when = render_when(n.get("created_at"))
        lines.append(f"{dot} {ui.esc(ui.strip_emoji(title))}" + (f" · <i>{ui.esc(when)}</i>" if when else ""))
        if n.get("pending"):
            rows.append([ui.button(tr("Reply: {0}", ui.strip_emoji(title)), f"n:nd:{store.sid(str(n.get('id')))}",
                                   limit=40)])
    if not lines:
        lines.append(ui.note(tr("Nothing new.")))
    menu = model.current()
    if menu.area("notifications"):
        rows.append([ui.button(tr("Automatic alerts ›"), "n:a:notifications")])
    rows.append([ui.button(tr("Refresh"), "n:ntf")])
    place(chat_id, ui.card(tr("Notifications"), lines, marker=_emoji(menu, "notifications")), ui.keyboard(rows), message_id)


def render_when(value: Any) -> str:
    from telegram_bot.inputs import human_datetime
    return human_datetime(str(value)) if value else ""


def notification_detail(chat_id, short: str, message_id: int | None = None) -> None:
    nid = store.resolve(short)
    ok, payload = catalog.route("hermes", "api/notifications", query={"filter": "pending", "limit": 50,
                                                                         "client": "telegram"}, timeout=8)
    item = next((n for n in (payload or {}).get("items", []) if str(n.get("id")) == nid), None) \
        if ok and isinstance(payload, dict) else None
    if not item:
        place(chat_id, ui.card(tr("Notifications"), [ui.note(tr("This notification no longer waits for an answer."))]),
              ui.keyboard([[ui.button(tr(ui.BACK), "n:ntf")]]), message_id)
        return
    from telegram_bot.services.notifications import action_buttons
    lines = [normalize_telegram_html(sanitize_telegram_html(str(item.get("message") or "")))]
    rows = action_buttons(str(item.get("id")), item.get("actions") or [])
    if isinstance(item.get("question"), dict):
        from telegram_bot.services import assistant_questions
        asked, hint = assistant_questions.notification_rows(chat_id, str(item.get("id")), item["question"])
        rows.extend(asked)
        if hint:
            lines.append(ui.note(hint))
    if isinstance(item.get("secret"), dict):
        from telegram_bot import webapp
        button = webapp.open_button(tr("Insert"), f"/p/hermes/notifications?secret={item.get('id')}")
        if button:
            rows.append([button])
        else:
            lines.append(tr("\n<i>To enter it open the WebUI, Notifications page: don't write it here in the chat.</i>").strip())
    html = ui.card(item.get("title") or tr("Notification"), lines,
                   tone=ui.LEVEL_TONE.get(str(item.get("level") or "info")))
    rows.append([ui.button(tr(ui.BACK), "n:ntf")])
    place(chat_id, html, ui.keyboard(rows), message_id)


# ── Settings ─────────────────────────────────────────────────────────────

def show_settings(chat_id, message_id: int | None = None) -> None:
    from telegram_bot.services import voice_service
    voice = tr("yes") if voice_service.is_live(chat_id) else tr("no")
    rows = [
        [ui.button(tr("Chat"), "set:menu"), ui.button(tr("Menu"), "m:root")],
        [ui.button(tr("Voice replies: {0}", voice), "n:voice")],
    ]
    if catalog.get("settings_search"):
        rows.append([ui.button(tr("All settings"), f"t:{store.sid('settings_search')}")])
    lines = [ui.note(tr("Chat: tone, mode, reasoning. Menu: how buttons and areas are laid out."))]
    place(chat_id, ui.card(tr("Settings"), lines), ui.keyboard(rows), message_id)


def toggle_voice(chat_id, message_id: int | None = None) -> None:
    from telegram_bot.services import voice_service
    voice_service.set_live(chat_id, not voice_service.is_live(chat_id))
    show_settings(chat_id, message_id)


# ── How to use it ────────────────────────────────────────────────────────────

SHORTCUTS_PAGE = 40


def help_card(chat_id, page: int = 0, message_id: int | None = None) -> None:
    """The guide with every `/shortcut`, a page at a time: all together they pass Telegram's message limit."""
    html, rows = help_page(page)
    place(chat_id, html, ui.keyboard(rows), message_id)


def help_page(page: int = 0) -> tuple[str, list]:
    menu = model.current()
    tools = sorted((t for t in catalog.all_tools() if t.name in menu.tool_area), key=lambda t: t.command)
    last = max(0, (len(tools) - 1) // SHORTCUTS_PAGE)
    page = min(page, last)
    chunk = tools[page * SHORTCUTS_PAGE:(page + 1) * SHORTCUTS_PAGE]
    lines = [
        tr("Write to me like to a person: I understand sentences, voice messages, photos and files."),
        tr("• <b>Today</b>: your day"),
        tr("• <b>Areas</b>: everything I can do, by topic"),
        tr("• <b>Notifications</b>: what waits for an answer"),
        tr("• <b>Settings</b>: chat, menu, voice"),
        ui.note(tr("Reply to one of my messages to talk about exactly that.")),
    ]
    shortcuts = "\n".join(f"/{t.command} — {ui.esc(menu.label(t.name))}" for t in chunk)
    turn = []
    if page > 0:
        turn.append(ui.button(tr("‹ Previous"), f"n:help:{page - 1}"))
    if page < last:
        turn.append(ui.button(tr(ui.MORE), f"n:help:{page + 1}"))
    rows = ([turn] if turn else []) + [[ui.button(tr("Areas"), "n:areas"), ui.button(tr("Settings"), "n:imp")]]
    return ui.card(tr("How to use it"), lines, detail=tr("<b>Shortcuts to type</b>\n{0}", shortcuts)), rows


# ── callbacks ────────────────────────────────────────────────────────────────

def handle(call) -> None:
    """``n:…`` buttons."""
    chat_id, mid = call.message.chat.id, call.message.message_id
    parts = str(call.data or "").split(":")
    try:
        core.bot.answer_callback_query(call.id)
    except Exception:  # noqa: BLE001
        pass
    what = parts[1] if len(parts) > 1 else ""
    if what == "today":
        show_today(chat_id, mid)
    elif what == "areas":
        show_areas(chat_id, mid)
    elif what == "a" and len(parts) > 2:
        area(chat_id, parts[2], mid)
    elif what == "all" and len(parts) > 2:
        all_actions(chat_id, parts[2], _int(parts, 3), mid)
    elif what == "s" and len(parts) > 3:
        section(chat_id, parts[2], _int(parts, 3), _int(parts, 4), mid)
    elif what == "ntf":
        show_notifications(chat_id, mid)
    elif what == "nd" and len(parts) > 2:
        notification_detail(chat_id, parts[2], mid)
    elif what == "imp":
        show_settings(chat_id, mid)
    elif what == "help":
        help_card(chat_id, _int(parts, 2), mid)
    elif what == "voice":
        toggle_voice(chat_id, mid)
    else:
        show_areas(chat_id, mid)


def _int(parts: list[str], i: int) -> int:
    try:
        return max(0, int(parts[i]))
    except (IndexError, ValueError):
        return 0


def stale(chat_id, message_id: int | None = None) -> None:
    """An old or unknown button: its menu loses the buttons, the current Areas card takes its place."""
    if message_id:
        drop_buttons(chat_id, message_id)
    show_areas(chat_id)


def open_door(chat_id, door: str) -> bool:
    """A bottom keyboard button or its `/` command."""
    if door == "today":
        show_today(chat_id)
    elif door == "areas":
        show_areas(chat_id)
    elif door == "notifications":
        show_notifications(chat_id)
    elif door == "settings":
        show_settings(chat_id)
    else:
        return False
    return True
