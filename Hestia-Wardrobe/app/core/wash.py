"""Clean, worn, to wash (docs/work/2027-01-01-wardrobe-items-and-links §3.3).

An item is used once for every «Worn» mark after its last wash; at its limit it is to be washed. Nothing is guessed from the
calendar: an item never marked stays clean.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Callable

# How many times an item is worn before it is washed (0 = never asked). The owner changes it for a category or for one item.
TIMES = {"tshirt": 1, "shirt": 1, "polo": 1, "tank": 1, "longsleeve": 1, "top": 1, "sweater": 3, "hoodie": 3, "cardigan": 4,
         "bottom": 3, "jeans": 6, "trousers": 3, "chinos": 3, "shorts": 2, "joggers": 2, "skirt": 3, "onepiece": 1, "suit": 5,
         "underwear": 1, "socks": 1, "sport": 1, "sleepwear": 4, "swimwear": 1}
# Without a wash on record, older marks say nothing: nobody knows when it was washed.
UNKNOWN_DAYS = 30


def limit(piece: dict, categories: dict[str, dict]) -> int:
    """The item's own number, else its subcategory's, else its category's."""
    if piece.get("wash_after") is not None:
        return int(piece["wash_after"])
    keys = [k for k in (piece.get("subcategory"), piece.get("category")) if k]
    own = next((categories[k]["wash_after"] for k in keys if (categories.get(k) or {}).get("wash_after") is not None), None)
    return int(own if own is not None else next((TIMES[k] for k in keys if k in TIMES), 0))


def states(pieces: list[dict], wears: list[dict], categories: dict[str, dict], today: date,
           local_day: Callable[[Any], str]) -> dict[str, dict]:
    """``id → {state: clean|worn|to_wash|laundry, uses, limit}``; a wear of a day before the wash does not count, told late or not."""
    used: dict[str, int] = {}
    washed = {p["id"]: (local_day(p["washed_at"]), p["washed_at"]) for p in pieces if p.get("washed_at")}
    unknown = (today - timedelta(days=UNKNOWN_DAYS)).isoformat()
    for w in wears:
        for pid in w.get("piece_ids") or []:
            day, at = washed.get(pid, (unknown, ""))
            if w["date"] > day or (at and w["date"] == day and str(w.get("created_at") or "") > at):
                used[pid] = used.get(pid, 0) + 1
    out = {}
    for p in pieces:
        n, top = used.get(p["id"], 0), limit(p, categories)
        state = "laundry" if p.get("status") == "laundry" else "clean" if not top or not n else "to_wash" if n >= top else "worn"
        out[p["id"]] = {"state": state, "uses": n, "limit": top}
    return out
