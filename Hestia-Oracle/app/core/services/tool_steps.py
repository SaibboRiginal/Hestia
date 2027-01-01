"""What the assistant does while it answers, as frames a person can open (dossier ``2027-01-01-usable-chat``).

One frame when a tool starts, one when it ends. The second says what came out of it at every depth the chat can show:
the outcome, what was asked, what was found in plain words (``shows``, the ``display`` block modules already write for
Telegram's cards) and the answer as the model read it. ``shows`` is also the button under the answer that opens the
things found. The frames are saved with the answer (``live_turns.steps``), so they are there when it is opened again.
"""
from __future__ import annotations

import json
from typing import Any

from hestia_common.display import strip

MAX_ITEMS = 12          # of a list: the page where they live has them all
MAX_VALUE = 200         # characters of one thing asked
MAX_RESULT = 1500       # characters of the raw answer
# Who he talks from, ids of the conversation: nothing he asked for.
_PLUMBING = frozenset({"session_id", "notify_target", "trace_id", "client", "chat_id"})


def take(result: Any) -> tuple[dict | None, Any]:
    """The ``display`` block of a tool's answer and the answer without it: the model never reads it."""
    if isinstance(result, list):
        return _rows(result), result
    block = result.get("display") if isinstance(result, dict) else None
    return (block, strip(result)) if isinstance(block, dict) and block.get("title") else (None, strip(result))


def _rows(result: list) -> dict | None:
    """Records found by a module's plain search, as a ``display`` block: their titles, with the link when they have one."""
    from hestia_common.display import display, item
    from hestia_common.i18n import t as tr
    rows = [item(r.get("title") or r.get("name"), [r.get("address") or r.get("due") or ""],
                 url=str(r.get("url") or "") if str(r.get("url") or "").startswith("http") else "")
            for r in result if isinstance(r, dict) and (r.get("title") or r.get("name"))]
    return display(tr("What I found"), items=rows) if rows else None


def _asked(params: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in (params or {}).items() if isinstance(params, dict) else ():
        if key in _PLUMBING or value in (None, "", [], {}):
            continue
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
        out[str(key)] = text if len(text) <= MAX_VALUE else text[:MAX_VALUE] + "…"
    return out


def shows(block: dict | None, service: str = "") -> dict | None:
    """The part of a ``display`` block the chat draws: title, lines, things, pictures and the page to open. None when
    there is nothing to look at."""
    if not block:
        return None
    items = [i for i in block.get("items") or [] if isinstance(i, dict)]
    out = {k: block[k] for k in ("title", "subtitle", "footer", "image", "images", "files", "open") if block.get(k)}
    if items:
        out.update(items=items[:MAX_ITEMS], count=len(items))
    if block.get("lines"):
        out["lines"] = [str(x) for x in block["lines"]][:MAX_ITEMS]
    if not any(out.get(k) for k in ("items", "lines", "image", "images", "files")):
        return None
    if service:
        out["service"] = service
    return out


def started(name: str, title: str, turn: int, params: Any = None) -> str:
    from core.services.stream_emitter import emit_thinking
    asked = _asked(params)
    return emit_thinking(action="tool_call", content=f"Calling {name or '?'}...", turn=turn, tool_name=name, title=title,
                         metadata={"asked": asked} if asked else None)


def ended(name: str, title: str, turn: int, *, ok: bool, ms: int, text: str, count: int = 1, params: Any = None,
          block: dict | None = None, service: str = "", writes: bool = False) -> str:
    from core.services.stream_emitter import emit_thinking
    meta: dict[str, Any] = {"ok": bool(ok), "duration_ms": int(ms), "result_count": count, "asked": _asked(params),
                            "result": text if len(text) <= MAX_RESULT else text[:MAX_RESULT] + "…"}
    if writes:
        meta["writes"] = True
    seen = shows(block, service) if ok else None
    if seen:
        meta["shows"] = seen
    return emit_thinking(action="tool_result", content=text if len(text) <= 300 else text[:300] + "...", turn=turn,
                         tool_name=name, title=title, metadata=meta)
