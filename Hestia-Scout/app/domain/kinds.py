"""What kind of home a listing is, and which of its lines already have a named place on the page (docs/work/
2026-12-31-all-listing-data §8). The sites write their own labels: they are read with the word lists ``scout.*``."""
from __future__ import annotations

from hestia_common.i18n import words
from worker.sites.labels import has, label_is


def _starts(key: str, text: str) -> bool:
    return any(text.strip().lower().startswith(w) for w in words(key))


def kind_of(title: str, property_type: str = "") -> str:
    """``flat`` · ``house`` · empty when neither says it (a street as title)."""
    for text in (str(property_type or ""), str(title or "")):
        for kind in ("flat", "house"):
            if _starts(f"scout.kind.{kind}", text):
                return kind
    return ""


def type_in(title: str) -> str:
    """«Trilocale», «Villa»: the kind a title starts with, for the site that gives it only there."""
    low = str(title or "").strip().lower()
    found = [w for kind in ("flat", "house") for w in words(f"scout.kind.{kind}") if low.startswith(w)]
    return max(found, key=len).capitalize() if found else ""


def at_auction(title: str) -> bool:
    """The starting price of an auction is not a price to compare."""
    return any(w in str(title or "").lower() for w in words("scout.kind.auction"))


LEAST_SALE_PRICE = 5000        # euro: nobody sells a home for less, it is a monthly rent
MOST_RENT = 20000              # euro a month: above it «rent» in a title speaks of the tenant of a home for sale


def for_rent(payload: dict) -> bool:
    """A home to rent: Scout follows the ones to buy, and a rent among them would spoil the average prices. The contract
    decides; without one, the price and the title."""
    price, rows = payload.get("price") or 0, payload.get("characteristics") or {}

    def says(kind: str, text: str) -> bool:
        return any(w in text.lower() for w in words(f"scout.kind.{kind}"))
    contract = " · ".join(str(v) for v in ((payload.get("extras") or {}).get("contract"),
                                           *(v for k, v in rows.items() if has("contract", str(k).lower()))) if v)
    if says("sale", contract) or says("rental", contract):
        return not says("sale", contract)
    title = str(payload.get("title") or "")
    return 0 < price < LEAST_SALE_PRICE or price < MOST_RENT and says("rental", title) and not says("sale", title)


def alike(a: dict, b: dict) -> bool:
    """Two homes whose price per m² can be compared: same kind, both sold in the ordinary way, neither (or both) to
    renovate, and of a similar size: a ruin of 500 m² says nothing about a flat of 60."""
    if not a["surface_m2"] or not b["surface_m2"] or a["_auction"] or b["_auction"]:
        return False
    return bool(a["kind"] and a["kind"] == b["kind"] and a["_works"] == b["_works"]
                and 0.6 <= a["surface_m2"] / b["surface_m2"] <= 1.67)


def not_shown_yet(lines: list[str], view: dict) -> list[str]:
    """The lines of the listing that no named field of the page says already: a cellar, a fireplace, a terrace."""
    fields = {"land": "land_m2", "usable_surface": "usable_surface_m2", "total_floors": "total_floors", "exposure": "exposure",
              "furnished": "furnished", "rooms": "rooms", "bathrooms": "bathrooms", "bedrooms": "bedrooms", "heating": "heating",
              "built_in": "year_built", "energy_class": "energy_class"}
    same = {str(view.get(k) or "").strip().lower() for k in ("property_type", "property_state", "floor", "kitchen", "availability", "heating")}
    out = []
    for line in lines:
        low = line.strip().lower()
        told = (low in same or _starts("scout.kind.flat", low) and not label_is("attic", low) or _starts("scout.kind.house", low)
                or any(has(label, low) and view.get(field) not in (None, "") for label, field in fields.items())
                or "m²" in low and bool(view.get("surface_m2")) and not has("land", low)
                or has("elevator", low) and view.get("lift") is not None
                or has("floor", low) and bool(view.get("floor")))
        if not told and line not in out:
            out.append(line)
    return out
