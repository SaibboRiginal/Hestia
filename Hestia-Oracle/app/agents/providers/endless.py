"""A model that gets stuck writes the same words for ever (a local one did it for 55 minutes): its answer is stopped
as soon as it shows, and the list passes to the next model.

``Watch.add(piece)`` raises ``Endless`` when the last stretch of the text is one short piece written over and over.
What people do ask for (a table, a divider, a song with its refrain) never repeats so long without a change.
"""
from __future__ import annotations

KEEP = 3000             # characters looked at, from the end
EVERY = 200             # new characters between two looks
LONGEST = 400           # the longest piece looked for: a couple of sentences
STRETCH = 2000          # shorter is not a loop: an empty table to fill in, a divider
TIMES = 6               # and the piece comes back at least so many times
WORDS = 1000            # letters and digits alone: «App... App App.» changes only in its marks, and is stuck all the same


class Endless(RuntimeError):
    """The model repeats itself without end."""


def repeated(text: str, stretch: int = STRETCH) -> str:
    """The piece *text* ends with over and over; "" when there is none."""
    for size in range(1, min(LONGEST, len(text) // TIMES) + 1):
        need = max(stretch, size * TIMES)
        if need > len(text):
            break
        end = text[-need:]
        if end[size:] == end[:-size]:
            return end[-size:]
    return ""


def words_repeated(text: str) -> str:
    """The same, looking only at letters and digits; a row of digits (data, zeros) is not a word."""
    piece = repeated("".join(c for c in text.casefold() if c.isalnum()), WORDS)
    return piece if any(c.isalpha() for c in piece) else ""


class Watch:
    def __init__(self) -> None:
        self._tail, self._new = "", 0

    def add(self, piece: str) -> None:
        if not piece:
            return
        self._tail = (self._tail + piece)[-KEEP:]
        self._new += len(piece)
        if self._new < EVERY:
            return
        self._new = 0
        piece = repeated(self._tail) or words_repeated(self._tail)
        if piece.strip():                    # blank space in a file's indentation is not a word
            raise Endless(f"stuck repeating itself: {piece.strip()[:60]!r}")
