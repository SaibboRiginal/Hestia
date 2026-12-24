"""Living cards — what a page says about itself on the home of the clients (dossier ``docs/work/2026-12-24-day-in-one-tap``).

A module declares the card on its page (``plugin_client.page(..., tile={"source": f"{API}/tile", "rank": 20})``) and answers
one small object, fast, never with a call to a model:

    @app.get(f"{API}/tile")
    def card():
        return tiles.tile("steps", value="2 of 4", figure=tiles.ring(2, 4), done=False)

``value`` is the big part, ``text`` the words after it. ``figure`` is one of ``ring``, ``fill``, ``dots``; ``photo`` is a path of
the module's image door and takes the whole card. ``done`` = today it is done (green tick). ``rows`` = up to three
``{value, text}`` for a wide card. ``keep`` false = never kept on a device (money). The client draws it: a module sends no look.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable


def ring(at: float, of: float) -> dict[str, Any]:
    """Part of a whole, on a circle."""
    return {"kind": "ring", "at": max(0, at), "of": max(1, of)}


def fill(at: float, of: float) -> dict[str, Any]:
    """The same, as a level that rises from the bottom of the card."""
    return {"kind": "fill", "at": max(0, at), "of": max(1, of)}


def dots(done: int, of: int) -> dict[str, Any]:
    """A few single things: the workouts of the week."""
    of = max(int(of), int(done), 1)
    return {"kind": "dots", "at": max(0, int(done)), "of": of} if of <= 7 else ring(done, of)


def tile(text: str = "", *, value: str = "", figure: dict | None = None, photo: str = "", done: bool = False,
         rows: Iterable[dict] | None = None, keep: bool = True) -> dict[str, Any]:
    out: dict[str, Any] = {"value": str(value or ""), "text": str(text or ""), "done": bool(done), "keep": bool(keep),
                           "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if figure:
        out["figure"] = figure
    if photo:
        out["photo"] = photo
    if rows:
        out["rows"] = [{"value": str(r.get("value") or ""), "text": str(r.get("text") or "")} for r in rows][:3]
    return out
