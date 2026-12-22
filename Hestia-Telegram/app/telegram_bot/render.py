"""Results without the model (docs/work/2026-10-23-telegram-from-scratch §6): a tool's JSON → one card, same layout
every time.

1. The module's optional ``display`` block (``hestia_common.display``): title, subtitle, lines, items, actions.
2. Otherwise a generic renderer: lists become items, scalar fields «Label: value», technical keys omitted,
   dates and numbers in Italian, empty values never shown («n/d» never appears).
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from telegram_bot import ui
from telegram_bot.inputs import human_datetime
from hestia_common.i18n import t as tr, t_once  # fixed texts in the owner's language

logger = logging.getLogger(__name__)

MAX_CHARS = 3600
MAX_ITEMS = 15
MAX_FIELDS = 10

TITLE_KEYS = ("title", "name", "label", "summary", "subject", "display_name", "text", "fact", "description", "message")
META_KEYS = ("when", "start", "start_at", "start_datetime", "date", "time", "due", "at", "amount", "price", "total",
             "category", "status", "location", "place", "address", "from", "sender", "score", "count", "value",
             "brand", "kind", "type", "state")
URL_KEYS = ("url", "link", "href", "web_link", "html_link")
LIST_KEYS = ("items", "results", "events", "rows", "data", "list", "entries", "tasks", "listings", "messages",
             "products", "routines", "pieces", "outfits", "transactions", "sessions", "activities", "tools",
             "documents", "notifications", "memories", "facts", "logs", "services", "settings", "suggestions")
SKIP_KEYS = {"status", "ok", "tool", "params", "trace_id", "session_id", "notify_target", "raw", "debug", "schema",
             "display", "_meta", "meta", "version", "revision", "etag", "hash", "embedding", "html", "body_html"}

FIELD_LABELS = {
    "total": "Total", "count": "How many", "amount": "Amount", "spent": "Spent", "budget": "Budget",
    "remaining": "Left", "date": "Date", "when": "When", "start": "Start", "end": "End", "next": "Next",
    "status": "Status", "state": "Status", "location": "Place", "place": "Place", "note": "Note", "notes": "Notes",
    "category": "Category", "temperature": "Temperature", "temp_c": "Temperature", "weather": "Weather",
    "updated_at": "Updated", "created_at": "Created", "last": "Last", "goal": "Goal", "streak": "Streak",
    "week": "Week", "month": "Month", "score": "Score", "message": "Message", "detail": "Detail",
    "summary": "Summary", "reason": "Reason", "description": "Description", "price": "Price", "size": "Size",
    "enabled": "Active", "active": "Active", "paused": "Paused", "mode": "alt::Mode", "level": "Level",
    "name": "Name", "title": "Title", "value": "Value", "unit": "Unit", "kind": "Type", "type": "Type", "text": "Text",
    "minutes": "Minutes", "days": "Days", "times": "How many times", "per": "Every", "steps": "Steps", "slot": "When",
    "cadence": "How often", "reminder": "Reminder", "history": "History", "stats": "Statistics", "total_uses": "Uses",
    "uses": "Uses", "opened_at": "Opened on", "expiry": "Expires on", "due": "Due date", "category_label": "Category",
    "label": "Name", "code": "Code", "url": "Web address", "address": "Address", "provider": "Provider",
    "color": "Colour", "brand": "Brand", "theme": "Theme", "percent": "Percentage", "window": "Time window",
    "months": "Months", "categories": "Categories", "currency": "Currency", "by": "Who", "author": "Who",
    "minutes_before": "Minutes before", "minutes_after": "Minutes after", "trace": "What changes", "warnings": "Notices",
}
# Answers of a write: what they say is «done», in the title, not a line «Saved: Yes».
DONE_KEYS = ("saved", "logged", "deleted", "updated", "created", "removed", "sent", "done", "restored", "cancelled")
# Fields whose one-word value is a state or a kind: shown only when the catalog has its people word.
ENUM_KEYS = {"status", "state", "kind", "type", "slot", "level", "mode", "phase", "scope", "per", "category", "source",
             "priority", "severity", "today"}
_ENUM = re.compile(r"[a-z][a-z0-9_.]*")

_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?$")
_ISO_INSIDE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?\b")
_ID_KEY = re.compile(r"(^|_)(id|uuid|ref|key|hash|token)$")


@dataclass
class Action:
    label: str
    tool: str
    args: dict = field(default_factory=dict)
    style: str = ""


@dataclass
class Rendered:
    html: str
    actions: list[Action] = field(default_factory=list)
    image: str = ""
    images: list[str] = field(default_factory=list)
    rows: list = field(default_factory=list)        # extra ready-made button rows (copy, url) from local actions
    document: tuple | None = None                   # (filename, bytes) sent as a file under the card
    files: list[dict] = field(default_factory=list)  # Archive blobs {blob_id, name, mime} (photo or document)


def _label_of(key: str) -> str:
    """The people name of a field, or nothing: a field without one («repo_path») is for the machines, not shown."""
    label = FIELD_LABELS.get(key)
    return tr(label) if label else ""


def _word(value: str) -> str:
    """«in_use» → the label in the owner's language; a word no catalog knows is a code: nothing."""
    from hestia_common import i18n
    plain = value.replace("_", " ").strip()
    if i18n.current() == i18n.SOURCE:
        return plain
    return next((shown for w in (value, plain, plain.capitalize()) if (shown := tr(w)) != w), "")


def human_text(text: Any) -> str:
    """A module's sentence with its dates said to a person («Next: 2026-12-24» → «Next: Thu 24 Dec»); a name the
    catalog knows (the «Training» a module gives to a workout without one) in the owner's language."""
    text = str(text or "")
    return _ISO_INSIDE.sub(lambda m: human_datetime(m.group(0)), t_once(text))


def value_text(value: Any, key: str = "") -> str:
    if value is None or value == "" or value == [] or value == {}:
        return ""
    if isinstance(value, bool):
        return tr("Yes") if value else tr("No")
    if isinstance(value, float):
        text = f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        text = text.rstrip("0").rstrip(",")
        return f"{text} €" if key in ("amount", "price", "total", "spent", "budget", "remaining") else text
    if isinstance(value, int):
        return f"{value:,}".replace(",", ".") if abs(value) >= 10000 else str(value)
    if isinstance(value, str):
        s = value.strip()
        if _ISO.match(s):
            return human_datetime(s)
        if key in ENUM_KEYS and _ENUM.fullmatch(s):
            return _word(s)
        return _ISO_INSIDE.sub(lambda m: human_datetime(m.group(0)), s)
    if isinstance(value, list):
        parts = [value_text(v) for v in value if not isinstance(v, (dict, list))]
        return ", ".join(p for p in parts if p)[:200]
    if isinstance(value, dict):
        title = _title_of(value)
        return title or ""
    return str(value)


def _title_of(obj: dict) -> str:
    for k in TITLE_KEYS:
        v = obj.get(k)
        if isinstance(v, str) and v.strip():
            return ui.strip_emoji(v.strip())[:120]
    return ""


def _url_of(obj: dict) -> str:
    for k in URL_KEYS:
        v = obj.get(k)
        if isinstance(v, str) and v.startswith("http"):
            return v
    return ""


def _item_line(obj: Any) -> str:
    if not isinstance(obj, dict):
        return ui.item(human_text(value_text(obj) or obj))
    title = _title_of(obj) or next((value_text(v, k) for k, v in obj.items()
                                    if k not in SKIP_KEYS and not _ID_KEY.search(k) and value_text(v, k)), "—")
    used = next((k for k in TITLE_KEYS if obj.get(k) and ui.strip_emoji(str(obj.get(k)))[:120] == title), None)
    meta: list[str] = []
    for k in META_KEYS:
        if k == used or k not in obj:
            continue
        text = value_text(obj[k], k)
        if text and len(text) <= 40 and text != title:
            meta.append(text)
        if len(meta) == 2:
            break
    return ui.item(title, meta, _url_of(obj))


def _list_in(payload: dict) -> tuple[str, list] | None:
    for k in LIST_KEYS:
        if isinstance(payload.get(k), list):
            return k, payload[k]
    lists = [(k, v) for k, v in payload.items() if isinstance(v, list) and v and isinstance(v[0], dict)]
    return lists[0] if len(lists) == 1 else None


def _items(rows: list, limit: int = MAX_ITEMS) -> list[str]:
    lines = [_item_line(r) for r in rows[:limit]]
    if len(rows) > limit:
        lines.append(ui.note(tr("and {0} more", len(rows) - limit)))
    return lines


def _fields(obj: dict, skip: set[str] = frozenset()) -> list[str]:
    lines: list[str] = []
    for k, v in obj.items():
        if k in SKIP_KEYS or k in skip or k.startswith("_") or _ID_KEY.search(k):
            continue
        if isinstance(v, dict):
            inner = _title_of(v)
            if not _label_of(k):
                continue
            if inner:
                lines.append(f"{ui.esc(_label_of(k))}: {ui.esc(inner)}")
            else:
                sub = [f"{_label_of(sk)} {value_text(sv, sk)}" for sk, sv in v.items()
                       if _label_of(sk) and not isinstance(sv, (dict, list)) and value_text(sv, sk) and not _ID_KEY.search(sk)][:3]
                if sub:
                    lines.append(f"{ui.esc(_label_of(k))}: {ui.esc(' · '.join(sub))}")
            continue
        if not _label_of(k):
            continue
        if isinstance(v, list) and v and isinstance(v[0], dict):
            lines.append(f"{ui.esc(_label_of(k))}:")
            lines.extend(_items(v, 5))
            continue
        text = value_text(v, k)
        if text:
            if len(text) > 300:
                text = text[:300].rsplit(" ", 1)[0] + "…"
            lines.append(f"{ui.esc(_label_of(k))}: {ui.esc(text)}")
        if len(lines) >= MAX_FIELDS * 2:
            break
    return lines


def _display(block: dict, title: str, marker: str) -> Rendered:
    lines = [ui.esc(human_text(x)) for x in block.get("lines") or [] if str(x or "").strip()]
    for it in block.get("items") or []:
        if isinstance(it, dict):
            line = ui.item(human_text(it.get("title")), [human_text(m) for m in it.get("meta") or []], str(it.get("url") or ""))
            dot = ui.tone_dot(it.get("tone"))
            lines.append(line.replace("• ", f"{dot} ", 1) if dot else line)
        else:
            lines.append(ui.item(human_text(it)))
    html = ui.card(str(block.get("title") or title), lines, subtitle=human_text(block.get("subtitle")),
                   marker="" if block.get("tone") else marker, tone=block.get("tone"),
                   footer=human_text(block.get("footer")))
    actions = [Action(label=str(a.get("label") or ""), tool=str(a.get("tool") or ""),
                      args=a.get("args") if isinstance(a.get("args"), dict) else {}, style=str(a.get("style") or ""))
               for a in block.get("actions") or [] if isinstance(a, dict) and a.get("label") and a.get("tool")]
    images = [str(i) for i in block.get("images") or [] if str(i).startswith("http")]
    files = [f for f in block.get("files") or [] if isinstance(f, dict) and f.get("blob_id")][:10]
    return Rendered(_cap(html), actions, image=str(block.get("image") or ""), images=images, files=files)


def _cap(html: str) -> str:
    return ui.fit(html, MAX_CHARS)


def _sentence(text: str) -> str:
    text = ui.strip_emoji(text.strip()) or text.strip()
    return text[:1].upper() + text[1:] + ("" if text[-1:] in ".!?…:" else ".")


def _problem(payload: dict, title: str) -> Rendered:
    """A module that says «no» with a sentence (``error``) and maybe the way out (``hint``)."""
    lines = [ui.esc(_sentence(tr(str(payload["error"]).strip())))]
    hint = payload.get("hint")
    if isinstance(hint, str) and hint.strip():
        lines.append(ui.note(_sentence(hint)))
    return Rendered(_cap(ui.card(title, lines, tone="warning")))


def _undo(payload: dict) -> list[Action]:
    """«Undo» offered by the answer of a write."""
    undo = payload.get("undo")
    if not isinstance(undo, dict) or not undo.get("tool"):
        return []
    return [Action(str(undo.get("label") or tr("Undo")), str(undo["tool"]),
                   undo["args"] if isinstance(undo.get("args"), dict) else {})]


def _view(tool: str, payload: Any) -> dict | None:
    """The card written for this tool (``views``); a payload it does not expect goes to the generic one."""
    from telegram_bot.views import VIEWS
    fn = VIEWS.get(tool)
    if not fn or not isinstance(payload, (dict, list)) or (isinstance(payload, dict) and payload.get("error")):
        return None
    try:
        return fn(payload)
    except Exception as exc:  # noqa: BLE001 — the generic card is always there
        logger.warning("[🔄] event=telegram_view_failed tool=%s error=%s fallback=generic_card", tool, exc)
        return None


def render(payload: Any, title: str = "", marker: str = "", tool: str = "", wrote: bool = False) -> Rendered:
    """Any tool answer → a card. ``title``: the action's name; ``marker``: its area emoji; ``tool``: its name, for the
    card made for it; ``wrote``: the action changed something, so an empty answer means «done», not «nothing»."""
    empty = tr("Done.") if wrote else tr("Nothing to show.")
    if tool and not (isinstance(payload, dict) and isinstance(payload.get("display"), dict)):
        block = _view(tool, payload)
        if block:
            shown = _display(block, title, marker)
            shown.actions += [a for a in _undo(payload) if a.tool not in {x.tool for x in shown.actions}] if isinstance(payload, dict) else []
            return shown
    if isinstance(payload, str):
        s = payload.strip()
        if s[:1] in "{[":
            try:
                return render(json.loads(s), title, marker, tool, wrote)
            except ValueError:
                pass
        body = ui.esc(s[:MAX_CHARS]) if s else ui.note(empty)
        return Rendered(ui.card(title, [body], marker=marker))
    if isinstance(payload, list):
        if not payload:
            return Rendered(ui.card(title, [ui.note(tr("Nothing to show."))], marker=marker))
        return Rendered(_cap(ui.card(title, _items(payload), marker=marker)))
    if not isinstance(payload, dict):
        return Rendered(ui.card(title, [ui.esc(value_text(payload) or empty)], marker=marker))
    if isinstance(payload.get("display"), dict):
        shown = _display(payload["display"], title, marker)
        shown.actions += [a for a in _undo(payload) if a.tool not in {x.tool for x in shown.actions}]
        return shown
    if isinstance(payload.get("error"), str) and payload["error"].strip():
        return _problem(payload, title)
    if isinstance(payload.get("result"), (dict, list)) and len(payload) <= 3:
        return render(payload["result"], title, marker, tool, wrote)
    found = _list_in(payload)
    lines: list[str] = []
    subtitle = ""
    message = payload.get("message") or payload.get("detail") or payload.get("text")
    if isinstance(message, str) and message.strip() and len(message) < 600:
        lines.append(ui.esc(ui.strip_emoji(message.strip()) or message.strip()))
    skip = {"message", "detail", "text", "undo"}
    done = any(payload.get(k) is True for k in DONE_KEYS)
    if found:
        key, rows = found
        skip.add(key)
        scalar = _fields(payload, skip)
        lines.extend(scalar[:6])
        lines.extend(_items(rows) if rows else [ui.note(tr("Nothing to show."))])
    else:
        lines.extend(_fields(payload, skip))
    if not lines:
        lines = [ui.note(empty)]
    if payload.get("ok") is False or str(payload.get("status") or "").lower() in ("error", "failed"):
        return Rendered(_cap(ui.card(title, lines, tone="danger")))
    return Rendered(_cap(ui.card(title, lines, subtitle=subtitle, marker="" if done else marker, tone="success" if done else None)),
                    _undo(payload))
