"""One set of facts for every site (docs/work/2026-12-31-all-listing-data §9): the data of the listing first, then its
lines, then what a model read in its text (marked, with the words it comes from), last what nobody says."""
from __future__ import annotations

import re

from hestia_common.i18n import words
from worker.sites.labels import has, none_value, yes_value

# field of the page → the word list of the sites' own lines
LINES = {"balconies": "balcony", "terrace": "terrace", "garden": "garden", "cellar": "cellar", "garage": "parking",
         "climatization": "air_conditioning", "ownership": "ownership", "occupancy": "occupancy"}
WANTED = ("ownership", "occupancy", "availability", "floor", "total_floors", "lift", "bathrooms", "balconies", "terrace", "garden",
          "garage", "cellar", "kitchen", "furnished", "heating", "climatization", "surfaces")
# the word list of a row's label → the field of the page that says the same
ROWS = {"property_type": "property_type", "contract": "contract", "total_floors": "total_floors", "floor": "floor", "elevator": "lift", "surface": "surface_m2",
        "rooms": "rooms", "bedrooms": "bedrooms", "kitchen": "kitchen", "bathrooms": "bathrooms", "furnished": "furnished", "heating": "heating",
        "price_per_m2": "price_per_m2", "price": "price", "condo_fees": "condo_fees", "year_built": "year_built", **{label: name for name, label in LINES.items()}}
NOT_FOR_A_HOUSE = {"floor", "total_floors", "lift"}      # a farmhouse has no landing


def _empty(value) -> bool:
    return value in (None, "", [], {})


def from_text(payload: dict) -> dict:
    """``{field: {value, quote}}`` read in the text, ``{}`` when it was not read yet."""
    read = payload.get("text_facts")
    facts = read.get("facts") if isinstance(read, dict) else None
    return {k: v for k, v in facts.items() if isinstance(v, dict) and not _empty(v.get("value"))} if isinstance(facts, dict) else {}


def rows_of(payload: dict) -> dict[str, str]:
    rows = payload.get("characteristics")
    return {str(k): str(v) for k, v in rows.items()} if isinstance(rows, dict) else {}


def _no(value) -> bool:
    return value is False or isinstance(value, str) and none_value(value)


# what the owner can ask for → (field of the stored specs, fields of the page that say it)
THINGS = {"balcony": ("balcony_or_terrace", ("balconies", "terrace")), "parking": ("garage_or_parking", ("garage",))}


def things_of(payload: dict) -> dict[str, bool | None]:
    """{balcony, parking}: True = some part of the listing says it is there, False = it says there is none, None = nobody says."""
    specs, extras = (payload.get(k) if isinstance(payload.get(k), dict) else {} for k in ("specs", "extras"))
    rows, text, out = rows_of(payload), from_text(payload), {}
    for thing, (flag, fields) in THINGS.items():
        said = {name: [v for k, v in rows.items() if has(LINES[name], k.lower())] + ([text[name]["value"]] if name in text else []) for name in fields}
        if thing == "parking" and extras.get("parking_details"):
            said["garage"].append(extras["parking_details"])
        there = bool(specs.get(flag)) or any(not _no(v) for values in said.values() for v in values)
        out[thing] = True if there else False if all(said.values()) else None
    return out


def specs_of(payload: dict) -> dict:
    """The stored specs, with what only the rows or the text of the listing say: search, comparison and page read the same."""
    specs = payload.get("specs") if isinstance(payload.get("specs"), dict) else {}
    found = {THINGS[name][0]: True for name, there in things_of(payload).items() if there}
    return {**specs, **found}


def says_no(payload: dict, label: str) -> bool:
    return any(has(label, k.lower()) and none_value(v) for k, v in rows_of(payload).items())


def rows_left(rows: dict[str, str], view: dict) -> dict[str, str]:
    """The rows of the listing that no field of the page says already."""
    def same(row: str, field) -> bool:
        if _empty(field) or isinstance(field, bool):
            return not _empty(field)
        said = f"{field:g}" if isinstance(field, (int, float)) else str(field).lower()
        return said in row or row in said
    return {k: v for k, v in rows.items() if not any(has(word, k.lower()) and same(v.lower(), view.get(name)) for word, name in ROWS.items())}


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
    said = {str(out.get(name) or "").lower() for name in ("kitchen", "furnished")}
    out["features"] = [line for line in left if line.lower() not in said]
    for label, value in rows_of(payload).items():        # «Terrace: No» is an answer, not a silence
        name = next((n for n, word in LINES.items() if has(word, label.lower())), None)
        if name and _empty(out.get(name)):
            out[name] = True if yes_value(value) else value

    for name in ("balconies", "terrace", "garden", "garage", "cellar"):
        out[name] = False if _no(out.get(name)) else out.get(name)          # a word for «no» is not a thing it has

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


__all__ = ["complete", "from_text", "rows_left", "says_no", "specs_of", "things_of"]
