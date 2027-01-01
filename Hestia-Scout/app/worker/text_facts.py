"""What the text of a listing says and its data do not (docs/work/2026-12-31-all-listing-data §9): a model reads it once,
and every value must come with the words it was read from. Words that are not in the text = the value is thrown away, so
nothing can be made up."""
from __future__ import annotations

import hashlib
import logging
import re

from core.oracle_answer import json_object
from evaluators.oracle_evaluator import OracleEvaluator

logger = logging.getLogger("hestia_scout.text_facts")

# field → what to look for. The same names as in the view of a house (``ui_api.detail_view``).
FIELDS = {
    "ownership": "full ownership, bare ownership, usufruct, share, leasehold",
    "occupancy": "free at once, free at the deed, rented (until when), lived in by the owner",
    "availability": "when it can be had",
    "floor": "its floor, or how many levels it has inside", "total_floors": "floors of the building (number)", "lift": "yes or no",
    "bedrooms": "how many (number)", "bathrooms": "how many (number)", "kitchen": "separate, open, cooking corner",
    "balconies": "balcony: how many or how large", "terrace": "how many or how large", "garden": "private or shared, how large",
    "garage": "garage, box or parking space: how many, how large", "cellar": "a cellar or storage room of its own, not the garage",
    "furnished": "yes, no, partly, only the kitchen", "heating": "own or central, how it works", "climatization": "air conditioning",
    "exposure": "north, south, east, west", "year_built": "year (number)", "property_state": "its state, works to do",
    "works_done": "what was renewed and when", "windows": "frames and glass", "condo_fees": "fees of the building",
}
NUMBERS = {"total_floors", "bedrooms", "bathrooms", "year_built"}
SYSTEM = """You read the text of a house listing. For each field asked, find what the TEXT says about it.
Answer JSON: {"facts": {"<field>": {"value": "short, in the language of the text, at most 8 words", "quote": "the exact words
of the text it comes from"}}, "surfaces": [{"name": "terrace", "m2": 20, "quote": "the exact words"}]}
- The text does not say it, or it is only a guess: leave the field out. Never deduce.
- lift: value «yes» or «no». Another field that is only there or not there: the value «yes» or «no» too. Number fields: only the number, and only when the text writes how many («three bedrooms»): «top floor»
or «a bathroom with window» counts nothing.
- surfaces: each part whose own size is written (garage, cellar, terrace, garden, land, a floor), not the whole home. Its name in the
language of the text. Else [].
Fields asked:
"""


def text_mark(payload: dict) -> str:
    text = str(payload.get("summary") or "").strip()
    return hashlib.sha1(text.encode()).hexdigest()[:16] if len(text) > 80 else ""


def text_to_read(payload: dict) -> bool:
    mark = text_mark(payload)
    return bool(mark) and payload.get("text_of") != mark and payload.get("listing_status") != "sold"


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w²]+", " ", str(text).casefold()).split())


def checked(answer: dict, text: str) -> dict:
    """Only what the text really says: known fields, short values, words that are there."""
    whole = f" {_plain(text)} "

    def said(quote) -> bool:
        words = _plain(quote) if isinstance(quote, str) else ""
        return len(words) > 2 and f" {words} " in whole

    facts: dict = {}
    for name, found in (answer.get("facts") if isinstance(answer.get("facts"), dict) else {}).items():
        if name not in FIELDS or not isinstance(found, dict) or not said(found.get("quote")):
            continue
        value = str(found.get("value") or "").strip()[:80]
        if name in NUMBERS:
            number = re.search(r"\d{1,4}", value)
            value = int(number.group(0)) if number else None
        elif name == "lift":
            value = {"yes": True, "no": False}.get(value.lower())
        elif value.lower() == "yes":            # there is one, nothing else is said of it
            value = True
        elif value.lower() == "no":
            continue
        if value not in (None, ""):
            facts[name] = {"value": value, "quote": str(found["quote"]).strip()[:300]}
    parts = []
    for part in answer.get("surfaces") if isinstance(answer.get("surfaces"), list) else []:
        size = part.get("m2") if isinstance(part, dict) else None
        name = str(part.get("name") or "").strip()[:60] if isinstance(part, dict) else ""
        if name and isinstance(size, (int, float)) and not isinstance(size, bool) and size > 0 and said(part.get("quote")) \
                and str(int(size)) in re.sub(r"(?<=\d)[.\s](?=\d{3})", "", str(part["quote"])):
            parts.append({"name": name, "surface_m2": float(size), "quote": str(part["quote"]).strip()[:300]})
    return {"facts": facts, "surfaces": parts[:12]}


class TextReader(OracleEvaluator):
    USE_CASE = "scout.listing_text"


def read_text(payload: dict) -> dict | None:
    """``payload`` with ``text_facts`` of its text; None when the model did not answer (it stays to be read)."""
    text = str(payload.get("summary") or "")
    asked = "\n".join(f"- {name}: {what}" for name, what in FIELDS.items())
    answer = TextReader(SYSTEM + asked).evaluate(text[:8000])
    data = None if answer.get("error") else json_object(answer["raw_response"])
    if data is None:
        logger.warning("[🔄] event=scout_text_not_read url=%s error=%s", payload.get("url"), str(answer.get("error") or "not_json")[:200])
        return None
    return {**payload, "text_facts": checked(data, text), "text_of": text_mark(payload)}


__all__ = ["FIELDS", "checked", "read_text", "text_mark", "text_to_read"]
