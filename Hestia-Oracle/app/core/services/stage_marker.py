"""Orders to the characters on the owner's screen (docs/work/2026-12-22-mascot-game §3.3).

A client with the assistant's figure or the pet on screen says so with the turn (``ChatRequest.stage`` =
``{"who": ["assistant", "pet"], "places": ["Expenses", …]}``). The model may then write ``[[m:pet go nav:expenses]]``
anywhere in its answer: Oracle takes the marker out of the stream and of the saved text, and sends one frame
``{"type":"signal","event":"mascot.stage","data":{"who","act","where"}}``. The client's game engine does the rest; an
order it cannot do is ignored. Nothing here moves anything. A client that shows them as pictures (``stickers``: Telegram)
gets the same frames, without a place.
"""
from __future__ import annotations

import json
import re
from typing import Iterator

from hestia_common.stage import EVENT, MAX_ORDERS, grammar, parse

_MARKER = re.compile(r"(?<![ \t])[ \t]*\[\[\s*m\s*:\s*([^\]\n]{1,90})\]\]")
_OPEN = re.compile(r"(?<![ \t])[ \t]*(?:\[(?:\[\s*(?:m\s*(?::[^\]\n]*\]?)?)?)?)?$")
_MAX_HELD = 100           # longer than any marker: past this it is normal text
DONE = "\N{OK HAND SIGN}"  # the whole answer was an order: something is still written


def instruction(stage: dict) -> str:
    """The prompt lines of this turn."""
    bodies = {"assistant": "your own figure (assistant)", "pet": "a lively pet (pet), yours to order around"}
    if stage.get("stickers"):
        return "\n".join([
            f"STICKERS: here you can send a little picture of {' or of '.join(bodies[w] for w in stage['who'])}, with a hidden "
            "marker at the end of the answer: [[m:WHO ACT]].",
            grammar(stage),
            "Only when the moment is really funny or warm, or they ask for one: most answers have none, one at most, and there is "
            "always some text too. Never talk about the marker. Examples: [[m:assistant facepalm]] [[m:pet sleep]]"])
    return "\n".join([
        f"ON THEIR SCREEN now, as moving characters: {' and '.join(bodies[w] for w in stage['who'])}.",
        "You may give them an order with a hidden marker anywhere in the answer: [[m:WHO ACT WHERE]].",
        grammar(stage),
        "Use it to show where something is, or when the moment is funny or warm. Most answers have none, two at most, and "
        "there is always some text too. Never talk about the marker. If they ask you to move, or to send the pet "
        "somewhere, do it with the marker. Examples: [[m:assistant point nav:expenses]] [[m:pet play assistant]]"])


def strip(text: str, stickers: bool = False) -> tuple[list[dict], str]:
    """``(orders, text without any marker)``; an unknown order is taken out too."""
    raw = str(text or "")
    if "[[" not in raw:
        return [], raw
    orders = [o for o in (parse(m.group(1), stickers=stickers) for m in _MARKER.finditer(raw)) if o]
    return orders, _MARKER.sub("", raw)


def _dump(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


def _open_at(text: str) -> int:
    """Where a marker still being written may start (with the space before it), ``len(text)`` when none."""
    m = _OPEN.search(text)
    return m.start() if len(text) - m.start() < _MAX_HELD else len(text)


def filter_stream(stream: Iterator[str], stickers: bool = False) -> Iterator[str]:
    """Pass a chat NDJSON stream through, turning the markers into ``signal`` frames (at most ``MAX_ORDERS``, one sticker)."""
    most = 1 if stickers else MAX_ORDERS
    held = ""
    done: list[dict] = []

    def orders(found: list[dict]) -> Iterator[str]:
        for o in found:
            if o not in done and len(done) < most:
                done.append(o)
                yield _dump({"type": "signal", "event": EVENT, "content": "", "data": o})

    def tokens(text: str) -> Iterator[str]:
        found, clean = strip(text, stickers)
        if clean:
            yield _dump({"type": "token", "text": clean})
        yield from orders(found)

    for chunk in stream:
        for line in str(chunk).splitlines():
            if not line.strip():
                continue
            try:
                frame = json.loads(line)
            except ValueError:
                frame = None
            kind = frame.get("type") if isinstance(frame, dict) else None
            if kind == "token":
                text = held + str(frame.get("text") or "")
                cut = _open_at(text)
                held = text[cut:]
                if cut:
                    yield from tokens(text[:cut])
                continue
            if held and kind not in ("status", "thinking", "signal", "notice"):
                text, held = held, ""
                yield from tokens(text)
            if kind == "final" and "[[" in str(frame.get("reply") or ""):
                found, clean = strip(frame["reply"], stickers)
                yield from orders(found)
                yield _dump({**frame, "reply": clean.strip() or ("" if frame.get("reaction") else DONE)})
                continue
            yield line + "\n"
    if held:
        yield from tokens(held)
