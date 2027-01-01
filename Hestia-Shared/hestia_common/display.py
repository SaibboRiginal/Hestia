"""Optional ``display`` block next to a tool's data: how a client without a model shows the result
(docs/work/2026-10-23-telegram-from-scratch §6).

A module returns its usual JSON plus ``"display": display(...)``. Telegram draws it as one card (title, subtitle,
lines, items, next-step buttons); the chat of the site shows it among the steps and behind the button under the answer
(Oracle ``tool_steps``); Hestia-MCP keeps it apart for every other caller, so models and external AIs see only the data. No emoji, no ids, no module names: plain Italian.

    return {"items": rows, "display": display("Today's workout", subtitle="Push A · 5 exercises",
                                              items=[item(r["name"], [f"{r['sets']}×{r['reps']}"]) for r in rows],
                                              actions=[action("Start", "fitness_start", style="primary")])}
"""
from __future__ import annotations

from typing import Any, Iterable

TONES = ("danger", "warning", "success", "info")
STYLES = ("primary", "success", "danger")


def page(page_id: str, params: dict | None = None, module: str = "") -> dict:
    """The page of the site where a thing lives (``houses/<id>``, ``documents`` with a folder): what the button under
    the answer opens. *module* only when it is not the page's own module."""
    out: dict[str, Any] = {"page": str(page_id)}
    if params:
        out["params"] = {str(k): str(v) for k, v in params.items() if v not in (None, "")}
    if module:
        out["module"] = str(module)
    return out


def item(title: str, meta: Iterable[Any] = (), *, url: str = "", tone: str = "", image: str = "",
         open: dict | None = None) -> dict:
    """One line ``• title · meta · meta`` (``tone`` → a coloured dot instead of the bullet). *image*: a picture's https
    address and *open*: its page (:func:`page`), both for the site only."""
    out: dict[str, Any] = {"title": str(title or "").strip(),
                           "meta": [str(m) for m in meta if m not in (None, "") and str(m).strip()]}
    if url:
        out["url"] = str(url)
    if tone in TONES:
        out["tone"] = tone
    if str(image).startswith("http"):
        out["image"] = str(image)
    if open:
        out["open"] = open
    return out


def action(label: str, tool: str, args: dict | None = None, *, style: str = "") -> dict:
    """A button for the next step: runs ``tool`` with ``args`` preset (missing values are asked)."""
    out: dict[str, Any] = {"label": str(label), "tool": str(tool)}
    if args:
        out["args"] = dict(args)
    if style in STYLES:
        out["style"] = style
    return out


def display(title: str, *, subtitle: str = "", lines: Iterable[str] = (), items: Iterable[dict] = (),
            actions: Iterable[dict] = (), footer: str = "", tone: str = "", image: str = "",
            images: Iterable[str] = (), files: Iterable[dict] = (), open: dict | None = None) -> dict:
    """The block. ``lines``: plain sentences; ``items``: :func:`item`; ``actions``: :func:`action` (max 6 drawn);
    ``image``/``images``: public https URLs shown as photo / album; ``files``: :func:`file` (Archive blobs the
    client fetches through Hub and shows as photo or document, max 10); ``open``: the page of the site that shows all of it (:func:`page`)."""
    out: dict[str, Any] = {"title": str(title or "").strip()}
    if subtitle:
        out["subtitle"] = str(subtitle)
    lines = [str(x) for x in lines if str(x or "").strip()]
    if lines:
        out["lines"] = lines
    items = [i for i in items if isinstance(i, dict) and i.get("title")]
    if items:
        out["items"] = items
    actions = [a for a in actions if isinstance(a, dict) and a.get("label") and a.get("tool")][:6]
    if actions:
        out["actions"] = actions
    if footer:
        out["footer"] = str(footer)
    if tone in TONES:
        out["tone"] = tone
    if image:
        out["image"] = str(image)
    images = [str(i) for i in images if str(i).startswith("http")]
    if images:
        out["images"] = images
    files = [f for f in files if isinstance(f, dict) and f.get("blob_id")][:10]
    if files:
        out["files"] = files
    if open:
        out["open"] = open
    return out


def file(blob_id: str, name: str, mime: str = "application/octet-stream") -> dict:
    """A file kept in Archive blobs (a generated document, an image): the client downloads it through Hub."""
    return {"blob_id": str(blob_id), "name": str(name or "file")[:120], "mime": str(mime or "application/octet-stream")}


def strip(payload: Any) -> Any:
    """The same answer without the ``display`` block (for models and external AIs)."""
    if isinstance(payload, dict) and "display" in payload:
        return {k: v for k, v in payload.items() if k != "display"}
    return payload


def localized(text: str, lang: str | None = None) -> str:
    """A number already written the English way («1,234.50») with the owner's separators («1.234,50» in Italian)."""
    from . import i18n
    if str(lang or i18n.current())[:2] == "en":
        return text
    return text.translate(str.maketrans(",.", ".,"))


def number(value: Any, digits: int = 1, lang: str | None = None) -> str:
    """``4.0`` → «4» · ``4.25`` → «4,3» (Italian) · «4.3» (English)."""
    try:
        text = f"{float(value):.{digits}f}".rstrip("0").rstrip(".") if digits else f"{float(value):.0f}"
    except (TypeError, ValueError):
        return ""
    return localized(text, lang)


SYMBOLS = {"EUR": "€", "USD": "$", "GBP": "£"}


def money(value: Any, lang: str | None = None, currency: str = "EUR") -> str:
    """``1234.5`` → «1.234,50 €» (Italian) · «€1,234.50» (English): the owner's language. A currency with no sign of
    its own is written with its code («1.234,50 CHF»)."""
    from . import i18n
    try:
        n = float(value)
    except (TypeError, ValueError):
        return ""
    if str(lang or i18n.current())[:2] == "en":
        sign = SYMBOLS.get(currency, f"{currency} ")
        return f"-{sign}{abs(n):,.2f}" if n < 0 else f"{sign}{n:,.2f}"
    return localized(f"{n:,.2f}", lang) + f" {SYMBOLS.get(currency, currency)}"
