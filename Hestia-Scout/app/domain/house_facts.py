"""One set of facts for every site (docs/work/2026-12-31-all-listing-data §9): the data of the listing first, then its
lines, then what a model read in its text (marked, with the words it comes from), last what nobody says."""
from __future__ import annotations

import re

from hestia_common.i18n import words
from worker.sites.labels import has

# field of the page → the word list of the sites' own lines
LINES = {"balconies": "balcony", "terrace": "terrace", "garden": "garden", "cellar": "cellar", "garage": "parking",
         "climatization": "air_conditioning", "ownership": "ownership", "occupancy": "occupancy"}
WANTED = ("ownership", "occupancy", "availability", "floor", "total_floors", "lift", "bathrooms", "balconies", "terrace", "garden",
          "garage", "cellar", "kitchen", "furnished", "heating", "climatization", "surfaces")
NOT_FOR_A_HOUSE = {"floor", "total_floors", "lift"}      # a farmhouse has no landing


def _empty(value) -> bool:
    return value in (None, "", [], {})


def from_text(payload: dict) -> dict:
    """``{field: {value, quote}}`` read in the text, ``{}`` when it was not read yet."""
    read = payload.get("text_facts")
    facts = read.get("facts") if isinstance(read, dict) else None
    return {k: v for k, v in facts.items() if isinstance(v, dict) and not _empty(v.get("value"))} if isinstance(facts, dict) else {}


def complete(view: dict, payload: dict) -> dict:
    """``view`` with every field that some part of the listing says, ``read`` = {field: words of the text it comes from},
    ``missing`` = the fields nobody says."""
    out, extras = dict(view), payload.get("extras") if isinstance(payload.get("extras"), dict) else {}
    for name in ("contract", "kitchen", "furnished", "property_type"):
        out[name] = out.get(name) or extras.get(name) or None
    out["garage"] = extras.get("parking_details") or None
    out["ownership"] = out["occupancy"] = None
    parts = [p.strip() for p in re.split(r"[|,·]", str(out["contract"] or "")) if p.strip()]
    for name in ("ownership", "occupancy"):              # «Sale, bare ownership, free»: each thing in its own place
        out[name] = next((p for p in parts if has(name, p.lower())), None)
    out["contract"] = ", ".join(p for p in parts if p not in (out["ownership"], out["occupancy"])) or None

    left = list(out.get("features") or [])
    for name, label in LINES.items():
        mine = [line for line in left if has(label, line.lower())]
        left = [line for line in left if line not in mine]
        if mine and _empty(out.get(name)):
            out[name] = True if [m.lower() for m in mine] == [m for m in map(str.lower, mine) if m in words(f"scout.label.{label}")] else ", ".join(mine)
    out["features"] = left

    out["read"] = dict(view.get("read") or {})
    for name, found in from_text(payload).items():
        if _empty(out.get(name)):
            out[name], out["read"][name] = found["value"], found.get("quote") or ""
    if not out.get("surfaces"):
        read = payload.get("text_facts") if isinstance(payload.get("text_facts"), dict) else {}
        out["surfaces"] = [s for s in read.get("surfaces") or [] if isinstance(s, dict) and s.get("name")]
        if out["surfaces"]:
            out["read"]["surfaces"] = " · ".join(str(s.get("quote") or "") for s in out["surfaces"])
    skip = NOT_FOR_A_HOUSE if out.get("kind") == "house" else set()
    out["missing"] = [name for name in WANTED if name not in skip and _empty(out.get(name))
                      and not (name == "balconies" and out.get("balcony") and _empty(out.get("terrace")))
                      and not (name == "garage" and out.get("parking"))]
    return out


__all__ = ["complete", "from_text"]
