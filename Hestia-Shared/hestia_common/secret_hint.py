"""What a page may know of a saved secret: that it is there and, for a long key, its last four characters, so the owner
recognises which one it is (Marko 2026-12-25). Passwords and short secrets tell nothing of themselves."""
from __future__ import annotations

SAVED = "•"            # saved, and nothing more is told
LONG_ENOUGH = 20       # four characters of a shorter secret would give too much of it away


def saved_hint(value: object) -> str:
    """«» = nothing saved · ``•`` = saved · else the last four characters."""
    text = str(value or "").strip()
    return "" if not text else text[-4:] if len(text) >= LONG_ENOUGH else SAVED
