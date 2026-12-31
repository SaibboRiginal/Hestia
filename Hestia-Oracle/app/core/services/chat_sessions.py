"""Conversations: list, search, coloured tags, pinned (Cindy 26, dossier docs/work/2026-10-24-whole-cindy-brainstorm W7).

Archive keeps the messages (``chat_history``) and what the owner sets on a conversation (``chat_session_meta``);
Oracle only passes through (WebUI history sidebar via ``/api/ui/chats*``, tools ``chat_tag`` / ``chat_list`` for
the assistant and Telegram). The session a tool means is the one written last when none is given: the tool runs
inside the turn of that conversation.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Callable

from hestia_common import failures
from hestia_common.display import display, item
from hestia_common.mcp_helpers import undo
from hestia_common.i18n import is_yes, t as tr  # fixed texts in the owner's language

logger = logging.getLogger(__name__)

Route = Callable[..., Any]   # MemoryService._route_archive(method, endpoint, body=None, query=None)


# Tool schemas, shared by the MCP tools (main.py: Telegram, Hestia-MCP) and the chat's own tool set (oracle_engine).
TAG_DESCRIPTION = ("Put coloured tags on this conversation (e.g. work, health, travel) so the owner finds it later; also remove tags, give it a title or pin it. Without session_id: the conversation you are in.")
TAG_PARAMETERS = {
    "type": "object",
    "properties": {
        "tags": {"type": "string", "description": "Tags to add, comma separated (max 6 per conversation)"},
        "remove": {"type": "string", "description": "Tags to remove, comma separated"},
        "title": {"type": "string", "description": "Short title of the conversation"},
        "pinned": {"type": "boolean", "description": "Pin it on top of the list"},
        "training_off": {"type": "boolean", "description": "true = never use this conversation to train Hestia "
                                                             "(its saved turns are dropped); false = use it again"},
        "color": {"type": "string", "enum": ["gray", "red", "orange", "yellow", "green", "teal", "blue",
                                          "purple", "pink"], "description": "Colour of new tags"},
        "session_id": {"type": "string", "description": "Conversation id (empty = this one)"},
    },
}
LIST_DESCRIPTION = "The owner's conversations, newest first, with their tags; filter by one tag and/or words."
LIST_PARAMETERS = {
    "type": "object",
    "properties": {
        "tag": {"type": "string", "description": "Only conversations with this tag"},
        "query": {"type": "string", "description": "Words in the title or messages"},
        "limit": {"type": "integer", "description": "Max conversations (default 10, max 30)"},
    },
}


class ChatSessionsError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def local_time(at: Any) -> str:
    """«2026-12-24 09:30» on the owner's clock (Archive keeps UTC); what is no date stays as it is."""
    text = str(at or "").strip()
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text[:16].replace("T", " ")
    return (when.astimezone() if when.tzinfo else when).strftime("%Y-%m-%d %H:%M")


def _need(out: Any) -> Any:
    if out is None:
        raise ChatSessionsError(502, failures.say("off", archive=True))
    return out


def list_chats(route: Route, q: str = "", tag: str = "", since: str = "", until: str = "", pinned: bool | None = None,
               limit: int = 30, offset: int = 0) -> dict:
    query = {"q": q, "tag": tag, "since": since, "until": until, "limit": max(1, min(int(limit), 100)),
             "offset": max(0, int(offset))}
    if pinned is not None:
        query["pinned"] = str(bool(pinned)).lower()
    return _need(route("GET", "/chat/sessions/list", query={k: v for k, v in query.items() if v not in ("", None)}))


def tags(route: Route) -> dict:
    return _need(route("GET", "/chat/sessions/tags"))


def messages(route: Route, session_id: str, limit: int = 200) -> dict:
    rows = _need(route("GET", f"/chat/history/{session_id}", query={"limit": max(1, min(int(limit), 500)),
                                                                          "full": "true"}))
    return {"session_id": session_id, "items": [
        {"role": r.get("role"), "content": r.get("content"), "at": r.get("timestamp"), "model": r.get("model") or "",
         **({"steps": r["steps"]} if r.get("steps") else {})}   # the reasoning shown while it answered
        for r in rows or []]}


def set_meta(route: Route, session_id: str, body: dict) -> dict:
    if not str(session_id or "").strip():
        raise ChatSessionsError(422, tr("missing conversation"))
    allowed = {k: body[k] for k in ("title", "tags", "add_tags", "remove_tags", "pinned", "training_off", "client")
               if k in body}
    return _need(route("PUT", f"/chat/sessions/{session_id}/meta", body=allowed))


def delete(route: Route, session_id: str) -> dict:
    """The owner deletes a conversation: messages and its title, tags, pin."""
    if not str(session_id or "").strip():
        raise ChatSessionsError(422, tr("missing conversation"))
    out = _need(route("DELETE", f"/chat/sessions/{session_id}"))
    logger.info("event=chat_deleted session_id=%s messages=%s", session_id, (out or {}).get("deleted_messages"))
    return out


def _current(route: Route) -> str:
    out = list_chats(route, limit=1)
    items = (out or {}).get("items") or []
    # pinned conversations sort first: take the one with the newest message instead
    if items and items[0].get("pinned"):
        everything = list_chats(route, limit=100).get("items") or []
        items = sorted(everything, key=lambda i: i.get("last_at") or "", reverse=True)
    return items[0]["session_id"] if items else ""


def _words(v: Any) -> list[str]:
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    return [w.strip() for w in str(v or "").replace(";", ",").split(",") if w.strip()]


# ── tools ──────────────────────────────────────────────────────────────────────

def tool_tag(route: Route, tags: Any = "", remove: Any = "", title: str | None = None, pinned: Any = None,
             session_id: str = "", color: str = "", replace: Any = None, training_off: Any = None) -> dict:
    """``chat_tag``: tags (and maybe a title / pinned) on this conversation; ``replace`` (list) sets the tags
    exactly (used by «Undo»); returns ``undo`` back to the previous ones."""
    sid = str(session_id or "").strip() or _current(route)
    if not sid:
        raise ChatSessionsError(404, tr("no conversation to label"))
    body: dict[str, Any] = {"client": "assistant"}
    add = _words(tags)
    if add:
        body["add_tags"] = [{"name": t, "color": color} for t in add]
    if isinstance(replace, list):
        body["tags"] = replace
    if _words(remove):
        body["remove_tags"] = _words(remove)
    if str(title or "").strip() or (title is not None and isinstance(replace, list)):     # «Undo» gives back also «no title of its own»
        body["title"] = str(title or "").strip()
    if pinned not in (None, ""):
        body["pinned"] = is_yes(pinned)
    if training_off not in (None, ""):
        body["training_off"] = is_yes(training_off)
    out = set_meta(route, sid, body)
    names = ", ".join(t["name"] for t in out.get("tags") or []) or tr("f::none")
    logger.info("event=chat_tagged session_id=%s tags=%d", sid, len(out.get("tags") or []))
    before = out.get("before") or {}
    text = tr("Conversation labels: {0}.", names)
    if "training_off" in body:
        text += (tr(" I won't use it to train.") if body["training_off"] else tr(" I'll use it again to train."))
    return {**out, "text": text,
            "undo": undo("chat_tag", session_id=sid, replace=before.get("tags") or [],
                         title=before.get("title") or "", pinned=bool(before.get("pinned")))}


def tool_list(route: Route, tag: str = "", query: str = "", limit: int = 10) -> dict:
    """``chat_list``: the conversations (newest first), filtered by tag and words, as a card."""
    out = list_chats(route, q=str(query or ""), tag=str(tag or ""), limit=max(1, min(int(limit or 10), 30)))
    items = out.get("items") or []
    sub = tr("{0} conversations", out.get('total', len(items))) + (tr(" with «{0}»", tag) if tag else "")
    return {**out, "display": display(
        tr("Conversations"), subtitle=sub, lines=[] if items else [tr("No conversations.")],
        items=[item(i["title"], [", ".join(t["name"] for t in i.get("tags") or []) or tr("without labels"),
                                 local_time(i.get("last_at"))]) for i in items])}
