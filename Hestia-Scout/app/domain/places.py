"""Which town a listing is in: the portals write the address in every order (street, quarter, town, province, region)."""
from __future__ import annotations

import re

from hestia_common.i18n import word_regex, word_set

_POSTCODE_RE = re.compile(r"\b\d{5}\b")
_PROVINCE_RE = re.compile(r"\(\s*\w{2}\s*\)")


def is_street(text: str) -> bool:
    return bool(word_regex(r"^(?:{0})(?:\s|$)", "address.street_word").match(str(text or "").strip()))


def is_area(text: str) -> bool:
    """A quarter or district, not a town."""
    return bool(word_regex(r"^(?:{0})(?:\s|$)", "address.area_word").match(str(text or "").strip()))


def _clean(part: str) -> str:
    return _PROVINCE_RE.sub("", _POSTCODE_RE.sub("", part)).strip(" -()")


def _is_town(text: str) -> bool:
    return (len(text) > 2 and not any(ch.isdigit() for ch in text) and not is_street(text) and not is_area(text)
            and text.lower() not in word_set("address.region"))


def city_of(payload: dict) -> str:
    """Best-effort town: the one read on the page, else the last part of the address that is a town (not a
    postcode, province, region, country, street or quarter), else the one the map search used."""
    extras = payload.get("extras") if isinstance(payload.get("extras"), dict) else {}
    named = _clean(str(extras.get("city") or ""))
    if named and _is_town(named):
        return _title(named)
    for part in reversed(str(payload.get("address") or "").split(",")):
        cleaned = _clean(part)
        if _is_town(cleaned):
            return _title(cleaned)
    loc = payload.get("location") if isinstance(payload.get("location"), dict) else {}
    for part in reversed(str(loc.get("query") or "").split(",")):
        cleaned = _clean(part)
        if _is_town(cleaned):
            return _title(cleaned)
    return ""


def _title(name: str) -> str:
    """«SESTO SAN GIOVANNI» → «Sesto San Giovanni»; a name with small words inside stays as written."""
    return name.title() if name.isupper() or name.islower() else name


def in_place(payload: dict, wanted: str) -> bool:
    """The listing is in the town, quarter or region ``wanted``. A flat in «Via Roma, Milano» is not in Roma, one «20
    minutes from Milano» is not in Milano, and what follows the town in the address is only its province."""
    wanted = " ".join(str(wanted or "").lower().split())
    if not wanted:
        return True
    town = city_of(payload).lower()
    if town == wanted:
        return True
    address = [p.strip() for p in str(payload.get("address") or "").split(",")]
    if wanted in word_set("address.region"):
        return any(p.lower() == wanted for p in address)
    pattern = re.compile(rf"(?<!\w){re.escape(wanted)}(?!\w)", re.IGNORECASE)
    parts: list[str] = []
    for text in (address, str(payload.get("title") or "").split(",")):
        for part in text:
            if town and _clean(part).lower() == town:
                break
            parts.append(part)
    return any(pattern.search(part) and not word_regex(r"(?:^|\s)(?:{0})\s", "address.street_word").search(part)
               for part in parts)


__all__ = ["city_of", "in_place", "is_area", "is_street"]
