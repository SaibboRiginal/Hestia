"""What a thing cost over time and where it is sold: the same rows for every module that keeps things bought.

``prices`` = ``[{date, price, currency, shop}]`` oldest first; it grows only when the price or the shop really changes, so saving
a card twice adds nothing. ``links`` = ``[{url, shop}]``: the other places that sell it (the main one is the field ``url``).
"""
from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import urlsplit

from .typed_numbers import typed_number

MAX_PRICES, MAX_LINKS = 60, 12


def _day(value: Any, fallback: str) -> str:
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return fallback


def clean_prices(rows: Any, *, today: date, currency: str = "EUR") -> list[dict]:
    """A list written by hand or imported → the canonical one; a row without a real price is left out."""
    out = []
    for r in rows if isinstance(rows, list) else []:
        price = typed_number(r.get("price")) if isinstance(r, dict) and r.get("price") not in (None, "") else None
        if price is not None and 0 <= price < 1e7:
            out.append({"date": _day(r.get("date"), today.isoformat()), "price": round(price, 2),
                        "currency": str(r.get("currency") or currency)[:8], "shop": str(r.get("shop") or "").strip()[:80]})
    return sorted(out, key=lambda r: r["date"])[-MAX_PRICES:]


def add_price(rows: list[dict] | None, price: float | None, *, day: date | str, currency: str = "EUR", shop: str = "") -> list[dict]:
    """The history with the price of ``day``: unchanged when it says the same as the last row, corrected when it is the same day."""
    rows = list(rows or [])
    if price is None:
        return rows
    new = {"date": str(day)[:10], "price": round(float(price), 2), "currency": currency, "shop": str(shop or "").strip()[:80]}
    last = rows[-1] if rows else None
    if last and all(last.get(k) == new[k] for k in ("price", "currency", "shop")):
        return rows
    if last and last["date"] == new["date"] and last.get("shop") == new["shop"]:
        rows = rows[:-1]
    return sorted([*rows, new], key=lambda r: r["date"])[-MAX_PRICES:]


def is_link(url: Any) -> bool:
    parts = urlsplit(str(url or "").strip())
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def clean_links(rows: Any) -> list[dict]:
    """``["https://…"]`` or ``[{url, shop}]`` → the canonical list, once each; what is not a web address is left out."""
    out: dict[str, dict] = {}
    for r in [rows] if isinstance(rows, (str, dict)) else rows or []:
        url = str(r.get("url") if isinstance(r, dict) else r or "").strip()[:1000]
        if is_link(url):
            out.setdefault(url, {"url": url, "shop": (str(r.get("shop") or "") if isinstance(r, dict) else "").strip()[:80]
                                 or (urlsplit(url).hostname or "").removeprefix("www.")})
    return list(out.values())[:MAX_LINKS]
