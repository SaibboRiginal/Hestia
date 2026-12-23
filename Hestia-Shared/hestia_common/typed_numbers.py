"""A number as a person writes it: «82,5» · «82.5» · «1.250» · «1.250,50 €» · «1,250.50».

A dot followed by exactly three digits separates the thousands («350.000»); any other single dot or comma is
the decimal one. ``typed_number(text)`` → float, or ``None`` when it is not a number.
"""
from __future__ import annotations

import re

_THOUSANDS_DOT = re.compile(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?")
_THOUSANDS_COMMA = re.compile(r"[1-9]\d{0,2}(?:,\d{3})+\.\d+")
_PLAIN = re.compile(r"\d+(?:[.,]\d+)?")


def typed_number(text: object) -> float | None:
    if isinstance(text, bool) or text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    raw = re.sub(r"[\s'’€$]", "", str(text)).replace("−", "-")
    sign = -1.0 if raw.startswith("-") else 1.0
    raw = raw[1:] if raw[:1] in ("-", "+") else raw
    if _THOUSANDS_DOT.fullmatch(raw):
        raw = raw.replace(".", "").replace(",", ".")
    elif _THOUSANDS_COMMA.fullmatch(raw):
        raw = raw.replace(",", "")
    elif _PLAIN.fullmatch(raw):
        raw = raw.replace(",", ".")
    else:
        return None
    return sign * float(raw)
