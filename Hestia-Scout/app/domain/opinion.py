"""What the assistant thinks of one house (docs/work/2026-12-31-all-listing-data §8): the reasons for and against, after
the facts. The facts go to the model as they are; the answer is kept on the house until one of them changes."""
from __future__ import annotations

import hashlib
import json
import re

from core.oracle_answer import json_object
from hestia_common.i18n import word_regex

SYSTEM = """You judge one house for the person who wants to buy it. Use ONLY the facts given.
Weigh: what they look for, running costs, state and works, floor and lift, minutes to their places, to shops and services.
Reasons: one short sentence each, its number or name inside, said to a friend. Never explain that «it matters». None twice,
none invented. A missing fact is no reason, neither for nor against.
- Energy class E, F or G, no heating, works to do, high floor without lift: always against, never for.
- Price: a reason only when price_against_similar_homes is given (minus = cheaper). Else no word on it being high or low.
- Listings flatter. When state_in_the_data says «good» and the text says rustic, to rebuild or to transform: one doubt that
quotes both. Also heating or rooms told in two ways. Land areas are already compared: leave them out of the doubts.
- their_tastes (when given) wins over every rule here: what is under «a_plus» goes in «for», under «a_minus» in «against»,
under «does_not_count» is never a reason and has no weight in the opinion.
- they_said_of_this_house (when given): their own words on it. Take a stand on them in «opinion»: agree or not, and why. Their
words are no fact of the house: never a reason by themselves.
- about: what the reason is on, in general, 1 to 3 words, good for any other house («afternoon sun», «big garden»,
«old boiler»), no number, no name. A topic of their_tastes fits: copy it as it is.
- Never write the name of a field, nor «field». Say «the data of the listing» and «the text».
- Numbers as people write them: 105.000 €, 10.200 m².
JSON: {"short": "the home in two plain sentences, no praise, no price", "for": [up to 4 {"text": "the reason", "about": "its topic"}],
"against": [up to 4 of the same],
"doubts": [up to 3 strings, only real contradictions],
"ask": [up to 4 things the seller knows, each a noun with its article, 2 to 6 words, lower case, no verb, no question mark
(«the state of the roof»), not answered by the facts, right for this kind of home: no lift or shared fees for a farmhouse],
"opinion": "two sentences at most: what you would do and why"}
Write in """

TOPIC = 40         # letters of a topic, also of a taste
PARTS = ("short", "for", "against", "doubts", "ask", "opinion")
_KEYS = ("title", "address", "price", "price_per_m2", "surface_m2", "usable_surface_m2", "land_m2", "rooms", "bedrooms", "bathrooms", "floor",
         "total_floors", "lift", "balcony", "parking", "property_type", "energy_class", "consumption_kwh_m2", "heating",
         "climatization", "condo_fees", "heating_expenses", "year_built", "availability", "furnished", "exposure",
         "contract", "ownership", "occupancy", "balconies", "terrace", "garden", "garage", "cellar", "kitchen", "surfaces",
         "features", "characteristics", "summary")


def _way(row: dict) -> str:
    return ", ".join(f"{row[mode]['min']} min {words}" for mode, words in (("car", "by car"), ("foot", "on foot")) if row.get(mode))


def facts(view: dict, wish: dict, roads: dict | None, tastes: dict | None = None) -> dict:
    known = {k: v for k, v in view.items() if k not in (view.get("read") or {})}       # the whole text is there anyway: not told twice
    out = {k: known.get(k) for k in _KEYS if known.get(k) not in (None, "", [], {}) and (known.get(k) is not False or k == "lift")}
    out = {k: int(v) if isinstance(v, float) and v.is_integer() else v for k, v in out.items()}      # «200», not «200.0»
    if known.get("property_state"):
        out["state_in_the_data"] = known["property_state"]
    out["text_of_the_listing"] = str(out.pop("summary", "") or "")[:2500]
    if view.get("area"):            # rounded: every new listing moves the average a little, and the opinion stays
        out["price_against_similar_homes"] = f"{round((view['price_per_m2'] / view['area']['ppm2'] - 1) * 20) * 5:+d}%"
    out["they_look_for"] = {k: v for k, v in wish.items() if v}
    if tastes and any(tastes.values()):
        out["their_tastes"] = {name: tastes[k] for k, name in (("plus", "a_plus"), ("minus", "a_minus"), ("neutral", "does_not_count")) if tastes.get(k)}
    if view.get("note_mine"):
        out["they_said_of_this_house"] = view["note_mine"]
    if roads:
        out["ways"] = {**{p["name"]: _way(p) for p in roads["places"] if _way(p)},
                       **{f"nearest {s['kind']}": _way(s) for s in roads["services"] if _way(s)}}
    return out


def mark_of(data: dict, language: str) -> str:
    return hashlib.sha1(json.dumps([data, language], sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def land_doubt(view: dict) -> tuple[int, int] | None:
    """The land of the fields and the one of the text, in m², when the listing gives two (a model does not always see it)."""
    land = view.get("land_m2")
    for sentence in re.split(r"(?<=[.!?])\s", str(view.get("summary") or "")) if land else []:
        said = [int(re.sub(r"\D", "", n)) for n in re.findall(r"(\d[\d.' ]*)\s*(?:mq|m²|m2)\b", sentence.lower())]
        if word_regex(r"\b(?:{0})\b", "scout.word.land").search(sentence) and said and all(abs(n - land) > land * 0.1 for n in said):
            return int(land), said[0]
    return None


def reasons(rows) -> list[dict]:
    """``[{text, about}]``; a model that writes only the sentence is fine, that reason just has no topic."""
    out = []
    for row in rows if isinstance(rows, list) else []:
        row = {"text": row} if isinstance(row, str) else row if isinstance(row, dict) else {}
        if isinstance(row.get("text"), str) and row["text"].strip():
            about = row.get("about") if isinstance(row.get("about"), str) else ""
            out.append({"text": row["text"].strip()[:300], "about": " ".join(about.split())[:TOPIC]})
    return out[:4]


def settled(said: dict, tastes: dict) -> dict:
    """The kept opinion with the reasons where the owner's tastes put them. What is kept stays as the model wrote it, so
    taking a taste back brings the reason back."""
    side = {topic.casefold(): k for k, topics in tastes.items() for topic in topics}
    out = {**said, "for": [], "against": []}
    for home in ("for", "against"):
        for row in reasons(said.get(home)):
            now = {"plus": "for", "minus": "against", "neutral": ""}.get(side.get(row["about"].casefold(), ""), home)
            if now:
                out[now].append(row)
    return out


def parse(text: str) -> dict | None:
    """The model's answer, also inside words or a code fence; None when it is not one."""
    data = json_object(text)
    if data is None:
        return None
    rows = lambda k: [str(x).strip()[:300] for x in data.get(k) or [] if isinstance(x, str) and x.strip()][:4] if isinstance(data.get(k), list) else []  # noqa: E731
    say = lambda k: str(data.get(k) or "").strip()[:600]  # noqa: E731
    out = {"short": say("short"), "for": reasons(data.get("for")), "against": reasons(data.get("against")), "doubts": rows("doubts"), "ask": [a.rstrip(" ?.") for a in rows("ask")], "opinion": say("opinion")}
    return out if out["for"] or out["against"] or out["opinion"] else None
