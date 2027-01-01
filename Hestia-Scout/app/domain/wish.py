"""What the owner looks for (settings ``scout.wish.*``) and how a listing compares with it.

``judge`` answers with facts, never with a guess: each check is ``yes`` (written in the listing), ``no`` (the listing
says something else) or ``ask`` (the listing does not say: a thing to ask, not a fault). Town, price, rooms and surface
decide if the house is one to look at; the rest only orders the houses. No model is called.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from domain.house_facts import specs_of, things_of
from domain.places import city_of, in_place
from hestia_common import display
from hestia_common.i18n import t as tr, word_regex, words

MUSTS = ("balcony", "lift", "parking", "upstairs")
_GROUND_CODES = {"t", "0", "r", "s", "-1"}        # how the portals shorten ground, raised and basement floors


@dataclass(frozen=True)
class Wish:
    towns: tuple[str, ...] = ()
    price_max: int = 0
    rooms_min: int = 0
    surface_min: int = 0
    must: tuple[str, ...] = field(default_factory=tuple)

    def __bool__(self) -> bool:
        return bool(self.towns or self.price_max or self.rooms_min or self.surface_min or self.must)

    def as_dict(self) -> dict:
        return {"towns": list(self.towns), "price_max": self.price_max, "rooms_min": self.rooms_min,
                "surface_min": self.surface_min, "must": list(self.must)}


def ground_floor(floor: Any) -> bool | None:
    """True on the ground, raised or basement floor; None when the listing does not say the floor."""
    text = str(floor or "").strip().lower()
    if not text:
        return None
    return text in _GROUND_CODES or bool(word_regex(r"\b(?:{0})\b", "scout.floor.ground").search(text))


def no_lift(floor: Any) -> bool:
    """The listing says there is none («2nd floor without lift»); a lift that is just not written stays a question."""
    return any(w in str(floor or "").lower() for w in words("scout.label.no_elevator"))


def money(value: float) -> str:
    """«250.000 €» · «€250,000»: no cents, as the price of a house is said, the way of the owner's language."""
    whole = display.money(int(value))
    return re.sub(r"[.,]00(?=\D|$)", "", whole)


def _check(state: str, text: str, hard: bool = False) -> dict:
    return {"state": state, "text": text, "hard": hard}


def _at_least(value: float | None, wanted: int, yes: str, no: str, ask: str) -> dict:
    if value is None:
        return _check("ask", ask, True)
    return _check("yes", yes, True) if value >= wanted else _check("no", no, True)


def judge(view: dict, payload: dict, wish: Wish) -> dict:
    """``{fits, checks, asked}``: ``fits`` = nothing important says no; ``asked`` = how many things he asked for."""
    checks: list[dict] = []
    if wish.towns:
        inside = any(in_place(payload, town) for town in wish.towns)
        where = view.get("city") or tr("another town")
        checks.append(_check("yes", tr("It is in {0}", where), True) if inside
                      else _check("no", tr("It is in {0}, not where you look", where), True) if view.get("city")
                      else _check("ask", tr("The listing does not say the town"), True))
    if wish.price_max:
        price = view.get("price")
        if not price:
            checks.append(_check("ask", tr("The price is not written"), True))
        elif price <= wish.price_max:
            left = wish.price_max - price
            checks.append(_check("yes", tr("It costs {0} less than your limit", money(left)) if left else tr("It costs just what you set"), True))
        else:
            checks.append(_check("no", tr("It costs {0} more than your limit", money(price - wish.price_max)), True))
    if wish.rooms_min:
        rooms = _number(view.get("rooms"))
        n = f"{rooms:g}" if rooms else ""
        checks.append(_at_least(rooms, wish.rooms_min, tr("It has {0} rooms", n), tr("Rooms: {0}, you want at least {1}", n, wish.rooms_min), tr("How many rooms it has is not written")))
    if wish.surface_min:
        m2 = _number(view.get("surface_m2"))
        n = f"{m2:g}" if m2 else ""
        checks.append(_at_least(m2, wish.surface_min, tr("It is {0} m² large", n), tr("It is {0} m², you want at least {1}", n, wish.surface_min), tr("The surface is not written")))
    for name in wish.must:
        checks.append(_must(name, view))
    checks = [c for c in checks if c]
    return {"fits": not any(c["hard"] and c["state"] == "no" for c in checks), "checks": checks, "asked": len(checks)}


def _must(name: str, view: dict) -> dict:
    if name in (view.get("without") or ()):
        return _check("no", tr("No balcony in the listing") if name == "balcony" else tr("No parking in the listing"))
    if name == "balcony":
        return _check("yes", tr("It has the balcony you want")) if view.get("balcony") else _check("ask", tr("No balcony in the listing"))
    if name == "lift" and (view.get("lift") is False or no_lift(view.get("floor"))):
        return _check("no", tr("There is no lift"))
    if name == "lift":
        return _check("yes", tr("There is a lift")) if view.get("elevator") else _check("ask", tr("No lift in the listing"))
    if name == "parking":
        return _check("yes", tr("There is a place for the car")) if view.get("parking") else _check("ask", tr("No parking in the listing"))
    if name == "upstairs":
        ground = ground_floor(view.get("floor"))
        return (_check("ask", tr("The floor is not written")) if ground is None
                else _check("no", tr("It is on the ground floor")) if ground else _check("yes", tr("It is not on the ground floor")))
    return {}


def facts_of(payload: dict) -> dict:
    """The fields ``judge`` compares, read from a stored payload."""
    specs = specs_of(payload)
    return {"city": city_of(payload), "price": payload.get("price"), "rooms": specs.get("rooms"),
            "surface_m2": specs.get("surface_m2"), **_things(specs),
            "without": [name for name, there in things_of(payload).items() if there is False]}


def _things(specs: dict) -> dict:
    return {"floor": specs.get("floor"), "elevator": specs.get("elevator"), "balcony": specs.get("balcony_or_terrace"),
            "parking": specs.get("garage_or_parking")}


def has_all(specs: dict, must: list[str]) -> bool:
    """The listing says it has every thing of ``must`` (unknown names are ignored)."""
    return all(_must(name, _things(specs)).get("state") == "yes" for name in must if name in MUSTS)


def has_words(specs: dict) -> list[str]:
    """What the listing says it has, in words: the ones a search can ask for (``must``)."""
    names = {"balcony": tr("Balcony or terrace"), "lift": tr("Lift"), "parking": tr("Garage or parking space"),
             "upstairs": tr("Not on the ground floor")}
    return [text for name, text in names.items() if has_all(specs, [name])]


def _number(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


__all__ = ["MUSTS", "Wish", "facts_of", "ground_floor", "has_all", "has_words", "judge", "money"]
