"""Wardrobe data model (SPEC §4): validation and normalisation of pieces, outfits, wears, collections, vocabularies.

Archive stores rows as JSON; everything about their meaning lives here. Labels are English source texts; clients show them in the owner's language.
"""
from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import date, datetime
from typing import Any
from hestia_common.typed_numbers import typed_number
from hestia_common.i18n import t as tr  # fixed texts in the owner's language


class Invalid(ValueError):
    """Bad input from a caller (422)."""


def new_id() -> str:
    return uuid.uuid4().hex


KINDS = {"garment": "Item", "shoes": "Shoes", "accessory": "Accessory"}
SEASONS = {"spring": "Spring", "summer": "Summer", "autumn": "Autumn", "winter": "Winter"}
STATUSES = {"active": "In the wardrobe", "laundry": "In the laundry", "lent": "Lent", "stored": "Put away",
            "to_repair": "To repair", "to_donate": "To donate", "donated": "Donated", "sold": "Sold", "returned": "Sent back",
            "wishlist": "Wished for", "archived": "Archived"}
WEARABLE = {"active"}                         # what suggestions may use
GONE = {"archived", "donated", "sold", "returned"}       # no longer in the house: only the history keeps them
OWNED = set(STATUSES) - GONE - {"wishlist"}
CONDITIONS = {"new": "New", "good": "alt::Good", "worn": "Worn out", "to_repair": "To repair"}
SLOTS = {"base": "Base layer", "top": "Top", "mid": "Mid layer", "outer": "Outerwear",
         "bottom": "Bottom", "onepiece": "One piece", "shoes": "Shoes", "accessory": "Accessories"}
SLOT_ORDER = list(SLOTS)
LOOK = {"elegance": "Elegance", "comfort": "alt::Comfort", "impact": "alt::Impact"}     # 1-5, given by the owner
COLLECTION_TYPES = {"capsule": "Capsule", "packing": "Suitcase", "shopping": "To buy", "custom": "alt::List"}

# ── default vocabularies (seeded once, then the user's) ─────────────────────
# category: key, label, kind, parent (subcategory), slot (default outfit slot), warmth/formality hints
_C = lambda key, label, kind, slot, parent="", warmth=None, formality=None: {  # noqa: E731
    "key": key, "label": label, "kind": kind, "slot": slot, "parent": parent,
    **({"warmth": warmth} if warmth else {}), **({"formality": formality} if formality else {})}

DEFAULT_CATEGORIES = [
    _C("top", "Top part", "garment", "top"),
    _C("tshirt", "T-shirt", "garment", "top", "top", 1, 1), _C("shirt", "Shirt", "garment", "top", "top", 2, 3),
    _C("polo", "Polo", "garment", "top", "top", 1, 2), _C("tank", "Tank top", "garment", "base", "top", 1, 1),
    _C("sweater", "Sweater", "garment", "mid", "top", 4, 3), _C("hoodie", "Hoodie", "garment", "mid", "top", 3, 1),
    _C("cardigan", "Cardigan", "garment", "mid", "top", 3, 3), _C("longsleeve", "Long-sleeve top", "garment", "top", "top", 2, 2),
    _C("bottom", "Bottom part", "garment", "bottom"),
    _C("jeans", "Jeans", "garment", "bottom", "bottom", 3, 2), _C("trousers", "Trousers", "garment", "bottom", "bottom", 3, 3),
    _C("chinos", "Chinos", "garment", "bottom", "bottom", 2, 3), _C("shorts", "Shorts", "garment", "bottom", "bottom", 1, 1),
    _C("joggers", "Joggers", "garment", "bottom", "bottom", 2, 1), _C("skirt", "Skirt", "garment", "bottom", "bottom", 2, 3),
    _C("outerwear", "Outerwear", "garment", "outer"),
    _C("jacket", "Jacket", "garment", "outer", "outerwear", 3, 3), _C("blazer", "Blazer", "garment", "outer", "outerwear", 2, 4),
    _C("coat", "Coat", "garment", "outer", "outerwear", 5, 4), _C("puffer", "Puffer jacket", "garment", "outer", "outerwear", 5, 1),
    _C("raincoat", "Raincoat", "garment", "outer", "outerwear", 2, 2), _C("vest", "Waistcoat", "garment", "mid", "outerwear", 3, 3),
    _C("onepiece", "One piece", "garment", "onepiece"),
    _C("dress", "Dress", "garment", "onepiece", "onepiece", 2, 4), _C("suit", "Suit", "garment", "onepiece", "onepiece", 3, 5),
    _C("jumpsuit", "Jumpsuit", "garment", "onepiece", "onepiece", 2, 2),
    _C("underwear", "Underwear and socks", "garment", "base"), _C("socks", "Socks", "garment", "base", "underwear", 1, 1),
    _C("sport", "Sport", "garment", "top"), _C("sleepwear", "Pyjamas", "garment", "top"), _C("swimwear", "Swimwear", "garment", "bottom"),
    _C("shoes", "Shoes", "shoes", "shoes"),
    _C("sneakers", "Sneakers", "shoes", "shoes", "shoes", 2, 1), _C("dress_shoes", "Dress shoes", "shoes", "shoes", "shoes", 2, 5),
    _C("loafers", "Loafers", "shoes", "shoes", "shoes", 2, 4), _C("boots", "Boots", "shoes", "shoes", "shoes", 4, 3),
    _C("sandals", "Sandals", "shoes", "shoes", "shoes", 1, 1), _C("running", "Trainers", "shoes", "shoes", "shoes", 2, 1),
    _C("slippers", "Slippers", "shoes", "shoes", "shoes", 1, 1),
    _C("accessory", "Accessories", "accessory", "accessory"),
    *[_C(k, label, "accessory", "accessory", "accessory") for k, label in [
        ("bag", "Bag"), ("backpack", "Backpack"), ("belt", "Belt"), ("watch", "Watch"), ("jewelry", "Jewellery"),
        ("glasses", "Glasses"), ("sunglasses", "Sunglasses"), ("hat", "Hat"), ("beanie", "Beanie"),
        ("scarf", "Scarf"), ("gloves", "Gloves"), ("tie", "Tie"), ("wallet", "Wallet"), ("other_acc", "Other")]],
]

DEFAULT_VOCABULARIES: dict[str, list[dict]] = {
    "category": DEFAULT_CATEGORIES,
    "style": [{"key": k, "label": v} for k, v in [
        ("casual", "Casual"), ("smart_casual", "Smart casual"), ("formal", "alt::Formal"), ("business", "Business"),
        ("sport", "Sporty"), ("streetwear", "Streetwear"), ("minimal", "Minimal"), ("vintage", "Vintage"),
        ("outdoor", "Outdoor"), ("home", "Homewear")]],
    "occasion": [{"key": k, "label": v} for k, v in [
        ("work", "Work"), ("office", "Office"), ("evening", "Evening"), ("date", "alt::Date"), ("travel", "Travel"),
        ("home", "Home"), ("sport", "Sport"), ("ceremony", "Ceremony"), ("weekend", "Weekend"), ("party", "Party")]],
    "pattern": [{"key": k, "label": v} for k, v in [
        ("plain", "alt::Plain"), ("striped", "Striped"), ("checked", "Checked"), ("printed", "Printed"),
        ("floral", "Floral"), ("dotted", "Polka dot"), ("camo", "Camouflage"), ("logo", "With logo"), ("textured", "Textured")]],
    "fit": [{"key": k, "label": v} for k, v in [
        ("slim", "Slim"), ("regular", "Regular"), ("relaxed", "Relaxed"), ("oversize", "Oversize"), ("tailored", "Tailored")]],
    "location": [{"key": k, "label": v} for k, v in [
        ("wardrobe", "alt::Wardrobe"), ("drawer", "Drawer"), ("shoe_rack", "Shoe rack"), ("storage", "Box / cellar"),
        ("other_house", "Other house"), ("suitcase", "In the suitcase")]],
    "color": [{"key": k, "label": v, "hex": h} for k, v, h in [
        ("black", "Black", "#111111"), ("white", "White", "#f5f5f5"), ("grey", "Grey", "#8a8a8a"),
        ("navy", "Navy", "#1f2a44"), ("blue", "Blue", "#2f5fb3"), ("light_blue", "Light blue", "#8fb8e8"),
        ("beige", "Beige", "#d8c3a0"), ("brown", "Brown", "#6b4423"), ("camel", "Camel", "#b8875a"),
        ("green", "Green", "#3c7a3c"), ("olive", "Olive", "#6b6b2f"), ("red", "Red", "#c0392b"),
        ("burgundy", "Bordeaux", "#6d1f2c"), ("pink", "Pink", "#e8a0b4"), ("orange", "Orange", "#e67e22"),
        ("yellow", "Yellow", "#f1c40f"), ("purple", "Purple", "#7d3c98"), ("denim", "Denim", "#4a6a8a"),
        ("cream", "Cream", "#efe6d0"), ("gold", "Gold", "#c9a227"), ("silver", "Silver", "#c0c0c0")]],
}

# Other spellings of a colour of the list (a photo read by a model, an import).
COLOR_ALIASES = {"gray": "grey", "navy_blue": "navy", "dark_blue": "navy", "sky_blue": "light_blue", "bordeaux": "burgundy",
                 "violet": "purple", "tan": "camel", "khaki": "olive"}
NEUTRAL_COLORS = {"black", "white", "grey", "navy", "beige", "brown", "camel", "cream", "denim", "silver", "gold"}

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


# ── helpers ─────────────────────────────────────────────────────────────────
def _text(value: Any, limit: int = 200) -> str:
    return str(value or "").strip()[:limit]


def _keys(value: Any, allowed: dict | set | None = None, limit: int = 30) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [v for v in re.split(r"[,;]", value)]
    out: list[str] = []
    for v in value:
        k = slug(v)
        if not k or k in out:
            continue
        if allowed is not None and k not in allowed:
            raise Invalid(tr("invalid value '{0}' (allowed: {1})", v, ', '.join(sorted(allowed))))
        out.append(k)
    return out[:limit]


def slug(value: Any) -> str:
    """A key from a label: accents fall, letters of every alphabet stay (a label in Greek keeps a key of its own)."""
    s = unicodedata.normalize("NFD", str(value or "").strip().lower())
    s = unicodedata.normalize("NFC", "".join(c for c in s if not unicodedata.combining(c)))
    return re.sub(r"[\W_]+", "_", s).strip("_")[:40]


def _int(value: Any, lo: int, hi: int, default: int | None = None) -> int | None:
    if value in (None, ""):
        return default
    try:
        n = int(round(float(str(value).replace(",", "."))))
    except (ValueError, OverflowError):
        raise Invalid(tr("invalid number: {0!r}", value))
    return max(lo, min(hi, n))


def _float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    number = typed_number(value)
    if number is None:
        raise Invalid(tr("invalid number: {0!r}", value))
    return round(number, 2)


def iso_date(value: Any, *, required: bool = False) -> str | None:
    if value in (None, ""):
        if required:
            raise Invalid(tr("missing date"))
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    s = str(value).strip()[:10]
    if not _DATE.match(s):
        raise Invalid(tr("invalid date: {0!r} (format YYYY-MM-DD)", value))
    try:
        date.fromisoformat(s)
    except ValueError:
        raise Invalid(tr("invalid date: {0!r}", value))
    return s


def _weather(value: Any) -> dict:
    v = value if isinstance(value, dict) else {}
    out: dict[str, Any] = {}
    for k in ("min_c", "max_c"):
        if v.get(k) not in (None, ""):
            out[k] = _int(v[k], -40, 50)
    if "rain_ok" in v:
        out["rain_ok"] = bool(v["rain_ok"])
    return out


def web_link(value: Any) -> str:
    """The address of a page, only http and https (it becomes a link to press)."""
    url = _text(value, 2000)
    if url and not re.match(r"(?i)^https?://[^\s]+$", url):
        raise Invalid(tr("this is not the link of a web page: {0}", url[:80]))
    return url


def _look(value: Any) -> dict:
    v = value if isinstance(value, dict) else {}
    return {k: _int(v[k], 1, 5) for k in LOOK if v.get(k) not in (None, "", 0)}


def colors(value: Any, vocab: dict[str, dict] | None = None) -> list[dict]:
    """``["navy", "white"]`` or ``[{name, hex, share}]`` → ``[{key, name, hex, share}]`` (primary first)."""
    if not value:
        return []
    if isinstance(value, str):
        value = [c for c in re.split(r"[,;/]| e ", value) if c.strip()]
    vocab = vocab or {}
    by_label = {slug(v.get("label")): k for k, v in vocab.items()}
    out = []
    for c in ([value] if isinstance(value, dict) else list(value))[:6]:
        if isinstance(c, dict):
            name, hexv, share = c.get("name") or c.get("key") or c.get("label"), c.get("hex"), c.get("share")
        else:
            name, hexv, share = c, None, None
        key = slug(name)
        key = COLOR_ALIASES.get(key, key)
        key = key if key in vocab else by_label.get(key, key)
        if not key:
            continue
        hexv = hexv if hexv and _HEX.match(str(hexv)) else (vocab.get(key) or {}).get("hex")
        out.append({"key": key, "name": (vocab.get(key) or {}).get("label") or _text(name, 40),
                    **({"hex": hexv} if hexv else {}), **({"share": _int(share, 0, 100)} if share not in (None, "") else {})})
    return out


def _materials(value: Any) -> list[dict]:
    """``["cotton 95%", {name, percent}]`` or «cotton 95%, elastane 5%» → ``[{name, percent}]``."""
    out: list[dict] = []
    for m in (re.split(r"[,;]", value) if isinstance(value, str) else value or [])[:6]:
        if isinstance(m, dict):
            name, percent = _text(m.get("name"), 40), m.get("percent")
        else:
            found = re.search(r"(\d{1,3})\s*%", str(m))
            name, percent = _text(re.sub(r"\d{1,3}\s*%", " ", str(m)), 40), found.group(1) if found else None
        if name:
            out.append({"name": re.sub(r"\s+", " ", name.lower()),
                        **({"percent": _int(percent, 0, 100)} if percent not in (None, "") else {})})
    return out


def _measures(value: Any) -> list[dict]:
    """Measures of the item itself in centimetres: ``[{name: "Chest", cm: 54}]``."""
    out: list[dict] = []
    for m in (value if isinstance(value, list) else [])[:12]:
        name, cm = (_text(m.get("name"), 40), _float(m.get("cm"))) if isinstance(m, dict) else ("", None)
        if name and cm and 0 < cm < 1000:
            out.append({"name": name, "cm": cm})
    return out


def _prices(value: Any) -> list[dict]:
    """The prices seen on the shop page, oldest first."""
    out = []
    for x in (value if isinstance(value, list) else []):
        price = _float(x.get("price")) if isinstance(x, dict) else None
        if price:
            out.append({"date": iso_date(x.get("date"), required=True), "price": price, "currency": _text(x.get("currency"), 3).upper()})
    return sorted(out, key=lambda x: x["date"])[-60:]


def called(p: dict | None) -> str:
    """«Felix Hardy Polo nero»: the brand is how the owner knows the clothes, so it comes first."""
    brand, name = str((p or {}).get("brand") or "").strip(), str((p or {}).get("name") or "?")
    return f"{brand} {name}" if brand and brand.lower() not in name.lower() else name


# ── pieces ──────────────────────────────────────────────────────────────────
def piece(data: dict, categories: dict[str, dict], color_vocab: dict[str, dict] | None = None) -> dict:
    """Normalise a piece (garment, shoes or accessory). Only ``name`` and ``category`` are required."""
    name = _text(data.get("name"), 120)
    if not name:
        raise Invalid(tr("the name of the item is required"))
    cat_key = slug(data.get("category") or data.get("subcategory"))
    cat = categories.get(cat_key)
    if not cat:
        by_label = {slug(c["label"]): c for c in categories.values()}
        cat = by_label.get(cat_key)
    if not cat:
        raise Invalid(tr("unknown category '{0}'", data.get('category')))
    sub_key = slug(data.get("subcategory")) if data.get("subcategory") else ""
    if cat.get("parent"):                     # a subcategory was given as category
        sub_key, cat = cat["key"], categories.get(cat["parent"], cat)
    sub = categories.get(sub_key) if sub_key else None
    if sub and sub.get("parent") != cat["key"]:      # left from another category
        sub = None
    kind = slug(data.get("kind")) or (sub or cat).get("kind") or "garment"
    if kind not in KINDS:
        raise Invalid(tr("invalid type '{0}'", kind))
    hint = sub or cat
    status = slug(data.get("status")) or "active"
    if status not in STATUSES:
        raise Invalid(tr("invalid state '{0}'", status))
    condition = slug(data.get("condition")) or "good"
    if condition not in CONDITIONS:
        condition = "good"
    purchase = data.get("purchase") if isinstance(data.get("purchase"), dict) else {}
    care = data.get("care") if isinstance(data.get("care"), dict) else {}
    return {
        "kind": kind, "name": name, "category": cat["key"], "subcategory": sub["key"] if sub else "",
        "brand": _text(data.get("brand"), 60), "model": _text(data.get("model"), 80),
        "colors": colors(data.get("colors"), color_vocab), "pattern": slug(data.get("pattern")) or "",
        "materials": _materials(data.get("materials")), "measures": _measures(data.get("measures")), "size": _text(data.get("size"), 20), "fit": slug(data.get("fit")) or "",
        "seasons": _keys(data.get("seasons"), SEASONS) or list(SEASONS),
        "styles": _keys(data.get("styles")), "occasions": _keys(data.get("occasions")),
        "warmth": _int(data.get("warmth"), 1, 5, hint.get("warmth") or 3),
        "formality": _int(data.get("formality"), 1, 5, hint.get("formality") or 3),
        "weather": _weather(data.get("weather")),
        "condition": condition, "status": status, "location": slug(data.get("location")) or "",
        "care": {k: care[k] for k in ("wash_c", "machine", "dry_clean", "iron", "notes") if k in care},
        "purchase": {"date": iso_date(purchase.get("date")), "price": _float(purchase.get("price")),
                     "currency": _text(purchase.get("currency"), 3).upper() or None, "store": _text(purchase.get("store"), 60),
                     "gift": bool(purchase.get("gift")), "link": web_link(purchase.get("link")),
                     "returned_at": iso_date(purchase.get("returned_at")) if status == "returned" else None},
        "prices": _prices(data.get("prices")), "link_read": _text(data.get("link_read"), 40),
        "replaces": _text(data.get("replaces"), 40),
        "wash_after": _int(data.get("wash_after"), 0, 99), "washed_at": _text(data.get("washed_at"), 40),
        "photos": [str(p) for p in (data.get("photos") or []) if p][:12],
        "favorite": bool(data.get("favorite")), "tags": _keys(data.get("tags")),
        "notes": _text(data.get("notes"), 2000),
        "last_worn_manual": iso_date(data.get("last_worn_manual")),
    }


# ── outfits ─────────────────────────────────────────────────────────────────
def outfit(data: dict, pieces: dict[str, dict]) -> dict:
    name = _text(data.get("name"), 120)
    slots = []
    for s in data.get("slots") or []:
        pid = str((s or {}).get("piece_id") or "")
        if not pid:
            continue
        if pid not in pieces:
            raise Invalid(tr("item {0} not found", pid))
        slot = slug(s.get("slot")) or "top"
        if slot not in SLOTS:
            raise Invalid(tr("invalid position '{0}'", slot))
        slots.append({"slot": slot, "piece_id": pid})
    for pid in data.get("piece_ids") or []:          # shortcut: pieces without slot → their category's slot
        if pid in pieces and pid not in {s["piece_id"] for s in slots}:
            slots.append({"slot": pieces[pid].get("_slot") or "top", "piece_id": pid})
    if not slots:
        raise Invalid(tr("an outfit needs at least one item"))
    slots.sort(key=lambda s: SLOT_ORDER.index(s["slot"]))
    if not name:
        name = " + ".join(pieces[s["piece_id"]]["name"] for s in slots[:3])[:120]
    seasons = _keys(data.get("seasons"), SEASONS)
    if not seasons:                                   # default: seasons every piece supports
        common = set(SEASONS)
        for s in slots:
            common &= set(pieces[s["piece_id"]].get("seasons") or SEASONS)
        seasons = [k for k in SEASONS if k in common] or list(SEASONS)
    used, alternatives = {s["piece_id"] for s in slots}, []          # «or»: an item worn in the place of one of the outfit
    for a in data.get("alternatives") or []:
        place, pid = str((a or {}).get("for") or ""), str((a or {}).get("piece_id") or "")
        if pid not in pieces:
            raise Invalid(tr("item {0} not found", pid))
        if place in used and pid not in used and not any(x["for"] == place and x["piece_id"] == pid for x in alternatives):
            alternatives.append({"for": place, "piece_id": pid})
    return {"name": name, "slots": slots, "alternatives": alternatives[:40], "styles": _keys(data.get("styles")), "occasions": _keys(data.get("occasions")),
            "seasons": seasons, "weather": _weather(data.get("weather")), "look": _look(data.get("look")),
            "rating": _int(data.get("rating"), 1, 5), "favorite": bool(data.get("favorite")),
            "photos": [str(p) for p in (data.get("photos") or []) if p][:12],
            "board": data.get("board") if isinstance(data.get("board"), dict) else {},
            "source": "assistant" if data.get("source") == "assistant" else "user",
            "status": "archived" if data.get("status") == "archived" else "active",
            "notes": _text(data.get("notes"), 2000)}


# ── wears ("Worn" marks) ───────────────────────────────────────────────────
def wear(data: dict, pieces: dict[str, dict], outfits: dict[str, dict], today: date) -> dict:
    oid = str(data.get("outfit_id") or "") or None
    if oid and oid not in outfits:
        raise Invalid(tr("outfit not found"))
    pids = [str(p) for p in (data.get("piece_ids") or []) if p]
    for p in pids:
        if p not in pieces:
            raise Invalid(tr("item {0} not found", p))
    if oid and not pids:
        pids = [s["piece_id"] for s in outfits[oid].get("slots") or []]
    if not pids:
        raise Invalid(tr("give an outfit or at least one item"))
    day = iso_date(data.get("date")) or today.isoformat()
    if day > today.isoformat():
        raise Invalid(tr("a future day can't be marked"))
    w = data.get("weather") if isinstance(data.get("weather"), dict) else {}
    return {"date": day, "outfit_id": oid, "piece_ids": list(dict.fromkeys(pids)),
            "occasion": slug(data.get("occasion")) or "", "rating": _int(data.get("rating"), 1, 5),
            "weather": {k: w[k] for k in ("temp_c", "condition") if k in w},
            "notes": _text(data.get("note") or data.get("notes"), 500),
            "source": data.get("source") if data.get("source") in ("webui", "telegram", "assistant", "reminder") else "webui"}


# ── collections ─────────────────────────────────────────────────────────────
def _trip_weather(w: dict) -> dict:
    """Forecast used for a packing list (shown on the list): only the short known fields."""
    out = {k: w[k] for k in ("source", "place", "condition", "icon") if isinstance(w.get(k), str)}
    for k in ("temp_c", "min_c"):
        if isinstance(w.get(k), (int, float)):
            out[k] = w[k]
    out["rain"] = bool(w.get("rain"))
    return out


def collection(data: dict, pieces: dict[str, dict], outfits: dict[str, dict]) -> dict:
    name = _text(data.get("name"), 120)
    if not name:
        raise Invalid(tr("the name of the list is required"))
    ctype = slug(data.get("type")) or "custom"
    if ctype not in COLLECTION_TYPES:
        raise Invalid(tr("invalid list type '{0}'", ctype))
    pids = [p for p in dict.fromkeys(str(x) for x in data.get("piece_ids") or []) if p in pieces]
    oids = [o for o in dict.fromkeys(str(x) for x in data.get("outfit_ids") or []) if o in outfits]
    trip = data.get("trip") if isinstance(data.get("trip"), dict) else {}
    items = []                                  # free-text lines ("charger") for packing lists
    for it in data.get("items") or []:
        label = _text(it.get("label") if isinstance(it, dict) else it, 80)
        if label:
            items.append({"id": (it.get("id") if isinstance(it, dict) else None) or new_id()[:8], "label": label})
    valid = set(pids) | set(oids) | {i["id"] for i in items}
    return {"name": name, "type": ctype, "piece_ids": pids, "outfit_ids": oids, "items": items,
            "checked": [c for c in dict.fromkeys(str(x) for x in data.get("checked") or []) if c in valid],
            "trip": {"from": iso_date(trip.get("from")), "to": iso_date(trip.get("to")), "place": _text(trip.get("place"), 80),
                     **({"weather": _trip_weather(trip["weather"])} if isinstance(trip.get("weather"), dict) else {})},
            "notes": _text(data.get("notes"), 2000), "archived": bool(data.get("archived"))}


# ── vocabularies ────────────────────────────────────────────────────────────
def vocabulary(name: str, values: list[dict]) -> list[dict]:
    if name not in DEFAULT_VOCABULARIES:
        raise Invalid(tr("unknown vocabulary '{0}'", name))
    out, seen = [], set()
    for i, v in enumerate(values or []):
        if not isinstance(v, dict):
            v = {"label": str(v)}
        label = _text(v.get("label"), 60)
        key = slug(v.get("key") or label)
        if not key or key in seen:
            continue
        seen.add(key)
        item = {"key": key, "label": label or key, "order": _int(v.get("order"), 0, 100000, i), "hidden": bool(v.get("hidden"))}
        if name == "category":
            kind = slug(v.get("kind")) or "garment"
            item.update({"kind": kind if kind in KINDS else "garment", "slot": slug(v.get("slot")) if slug(v.get("slot")) in SLOTS else "top",
                         "parent": slug(v.get("parent"))})
            for k in ("warmth", "formality"):
                if v.get(k):
                    item[k] = _int(v[k], 1, 5)
            if v.get("wash_after") not in (None, ""):
                item["wash_after"] = _int(v["wash_after"], 0, 99)
            if v.get("picture"):                       # the item whose photo stands for the category
                item["picture"] = _text(v["picture"], 64)
        if name == "color" and v.get("hex") and _HEX.match(str(v["hex"])):
            item["hex"] = str(v["hex"]).lower()
        out.append(item)
    return out
