"""An item from the page of a shop (docs/work/2027-01-01-wardrobe-items-and-links §3.2).

The page is opened by Atlas in the owner's browser, through the Hub; here it is read: first what the page declares and the
rules below (materials with their percentages, washing degrees), then Oracle for what needs understanding (which category,
which colours of the owner's lists). Oracle away = the words of the page matched with the labels of the lists.
"""
from __future__ import annotations

import base64
import io
import logging
import re
from typing import Any

from hestia_common import product_page
from hestia_common.i18n import alt, catalog, current, t as tr, word_regex
from .domain import Invalid
from .hub import Hub, HubError

logger = logging.getLogger("hestia_wardrobe.shop")

MATERIALS = ("merino", "cotton", "wool", "cashmere", "linen", "silk", "hemp", "viscose", "lyocell", "modal", "cupro",
             "polyester", "polyamide", "elastane", "acrylic", "acetate", "polyurethane", "mohair", "alpaca", "suede",
             "leather", "rubber", "down")
# A composition ends there or goes on with a number: «100% recycled polyester laces sourced from…» is a sentence.
_ENDS = r"(?=(?:[ \t]+[^\W\d_]+){{0,2}}[ \t]*(?:$|[\n\d,.;:/()+–-]))"
_PERCENT = r"(\d{1,3}(?:[.,]\d+)?)\s*%"


class PageUnread(RuntimeError):
    """The page was not read. ``later`` = worth trying again by itself (the computer that opens pages was off)."""

    def __init__(self, text: str, *, later: bool):
        super().__init__(text)
        self.later = later


def address(value: Any) -> str:
    """The link as it is kept, also out of a shared text («Look at this https://…»); ``""`` when there is none."""
    text = str(value or "").strip()
    if not text:
        return ""
    found = re.search(r"https?://[^\s<>\"']+", text)
    url = (found.group(0) if found else f"https://{text}" if re.match(r"^[\w-]+(\.[\w-]+)+(/|$)", text) else "").rstrip(".,;)")
    if not product_page.is_public(url) or len(url) > 2000:
        raise Invalid(tr("this is not the link of a web page: {0}", text[:80]))
    return url


def fetch(hub: Hub, url: str, *, pictures: int = 1, seconds: int = 25) -> tuple[dict, list[dict]]:
    """The facts of the page and its pictures. ``PageUnread`` says in words why not."""
    try:
        status, page = hub.call("atlas", "POST", "api/fetch/html", timeout=seconds + 20, body={
            "url": url, "timeout_seconds": seconds, "wait_ms": 1500, "pictures": pictures})
    except Exception as exc:
        logger.warning("[🔄] event=wardrobe_shop_page_unreachable error=%s fallback=read_later", exc)
        status, page = 0, None
    page = page if isinstance(page, dict) else {}
    if status >= 400 or not page.get("html"):
        logger.info("event=wardrobe_shop_page_unread status=%s", status)
        raise PageUnread(tr("I can't open web pages now: the computer that opens them is off, or the page took too long."), later=True)
    code = int(page.get("http_status") or 200)
    if code in (404, 410):
        raise PageUnread(tr("This page is no longer in the shop."), later=False)
    if page.get("blocked") or code >= 400:
        raise PageUnread(tr("The shop did not let me read this page."), later=False)
    facts = product_page.read(page["html"], page.get("final_url") or url)
    if not facts["name"] or not (facts["is_product"] or materials(facts["text"])):
        raise PageUnread(tr("I find no product on this page: check that the link opens the item itself."), later=False)
    return {**facts, "raw": page["html"]}, [lighter(p) for p in page.get("pictures") or [] if p.get("data_b64")]


def lighter(picture: dict, side: int = 1600) -> dict:
    """A shop picture as big as it is useful here: some are 4000 pixels wide, and it goes to the form and back."""
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(base64.b64decode(picture["data_b64"])))
        if max(img.size) <= side:
            return picture
        clear = img.mode in ("RGBA", "LA", "P")
        img = img.convert("RGBA" if clear else "RGB")
        img.thumbnail((side, side))
        out = io.BytesIO()
        img.save(out, "WEBP" if clear else "JPEG", quality=88)
        return {**picture, "mime": "image/webp" if clear else "image/jpeg", "data_b64": base64.b64encode(out.getvalue()).decode()}
    except Exception as exc:  # noqa: BLE001 — what can't be read is refused when it is saved, in words
        logger.info("event=wardrobe_shop_picture_not_resized error=%s", exc)
        return picture


# ── rules ───────────────────────────────────────────────────────────────────
def _shown(key: str) -> str:
    """The name of a fibre in the owner's language."""
    own = catalog("words", current()).get(f"wardrobe.material.{key}") or catalog("words", "en").get(f"wardrobe.material.{key}")
    return own[0] if own else key


def _fibre(word: str) -> str:
    low = re.sub(r"\s+", " ", word.lower())
    return next((k for k in MATERIALS if low in re.split(r"\|", alt(f"wardrobe.material.{k}").lower())), "")


def materials(text: str) -> list[dict]:
    """``[{name, percent}]`` from «95% cotton, 5% elastane» or «Cotton 95%…»: the first composition that makes a whole
    (the main fabric comes before the lining). A percentage without a fibre (a discount) is nothing."""
    keys = [f"wardrobe.material.{k}" for k in MATERIALS]
    fibres = "|".join("{%d}" % i for i in range(len(keys)))
    before = word_regex(_PERCENT.replace("{1,3}", "{{1,3}}") + r"[ \t]*(?:[-–:][ \t]*)?\n?\s*(?:[^\W\d_]+[ -]){{0,2}}?\b(" + fibres + r")\b" + _ENDS, *keys)
    after = word_regex(r"\b(" + fibres + r")\b[^\d%\n]{{0,25}}?" + _PERCENT.replace("{1,3}", "{{1,3}}"), *keys)
    best: list[dict] = []
    for found in ([(m.group(2), m.group(1)) for m in before.finditer(text)], [(m.group(1), m.group(2)) for m in after.finditer(text)]):
        parts: list[dict] = []
        total = 0.0
        for word, amount in found:
            n, key = float(amount.replace(",", ".")), _fibre(word)
            if not key or not 0 < n <= 100:
                continue
            if total + n > 100.5:
                parts, total = [], 0.0
            parts.append({"name": _shown(key), "percent": round(n)})
            total += n
            if total >= 99.5:
                return parts[:6]
        if sum(p["percent"] for p in parts) > sum(p["percent"] for p in best):
            best = parts
    return best[:6] if sum(p["percent"] for p in best) >= 50 else []      # «5%» alone says nothing of the item


def care(text: str) -> dict:
    """Degrees, by hand, dry cleaning and dryer, as the page writes them."""
    out: dict[str, Any] = {}
    wash = word_regex(r"\b(?:{0})\s*(?:\w+\s+){{0,3}}?(\d{{2}})\s*(?:°|º|{1})", "wardrobe.care.wash", "wardrobe.care.degrees").search(text) \
        or re.search(r"\b([3469][05])\s*(?:°|º)\s*C?\b", text)
    if wash and 20 <= int(wash.group(1)) <= 95:
        out["wash_c"] = int(wash.group(1))
    notes = []
    def said(key: str) -> bool:                 # «non lavare a secco» forbids it
        return any(not word_regex(r"\b(?:{0})\s+(?:\w+\s+)?$", "wardrobe.care.not").search(text[max(0, m.start() - 25): m.start()])
                   for m in word_regex(r"\b(?:{0})\b", key).finditer(text))
    if said("wardrobe.care.hand"):
        notes.append(tr("wash by hand"))
    if said("wardrobe.care.dry"):
        out["dry_clean"] = True
        notes.append(tr("dry clean"))
    if word_regex(r"\b(?:{0})\b", "wardrobe.care.tumble").search(text):
        notes.append(tr("no dryer"))
    if notes:
        out["notes"] = ", ".join(notes)
    return out


def _plain(raw: str) -> str:
    """The text inside the data of a page that draws itself (the composition is often only there)."""
    s = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), raw)
    return re.sub(r"<[^>]+>|[\"{}\[\]\\]+", "\n", s)


def _own_brand(facts: dict) -> str:
    """A maker that sells on its own site seldom writes the brand: its title does («Polo | Gutteridge | Uomo»)."""
    title = re.split(r"\s+[-–|·]\s+", facts.get("page_title") or "")
    hosts = set(re.split(r"[^a-z0-9]+", facts.get("host", "")))
    return next((p.strip() for p in title[1:] if re.sub(r"[^a-z0-9]", "", p.lower()) in hosts), "")


def rules(facts: dict) -> dict:
    """What the page says by itself, in the fields of an item."""
    text = "\n".join(x for x in (facts["material"], facts["description"], facts["text"]) if x)
    return {"name": tidy_name(facts["name"], facts["brand"]), "brand": (facts["brand"] or _own_brand(facts))[:60],
            "materials": materials(text) or materials(_plain(facts["raw"])) or ([{"name": facts["material"][:40]}] if facts["material"] else []),
            "care": care(text) or care(_plain(facts["raw"])), "store": facts["site"][:60]}


def tidy_name(name: str, brand: str) -> str:
    """The name without the brand around it («Felix Hardy - Polo Collar Pullover» → «Polo Collar Pullover»)."""
    b = re.escape(brand.strip())
    out = re.sub(rf"(?i)^\s*{b}\s*[-–|:·]?\s+|\s*[-–|:·]\s*{b}\s*$", "", name).strip() if b else name.strip()
    return (out or name)[:120]


def digest(facts: dict, limit: int = 3500) -> str:
    """The few words of a long page that speak of the product: what it declares, then the part that starts at its name."""
    text, name = facts["text"], facts["name"]
    at = text.lower().find(name.lower()[:40]) if name else -1
    useful = [line for line in text.splitlines() if "%" in line or "°" in line][:12]
    head = [f"{k}: {facts[k]}" for k in ("name", "title", "brand", "color", "material", "category", "site", "description") if facts.get(k)]
    return "\n".join([*head, *useful, text[max(0, at): max(0, at) + 2000]])[:limit]


def by_words(facts: dict, vocabulary: list[dict], *, many: bool = False) -> list[str]:
    """Entries of a list of the owner named by the page, in any language: the longest label first («light blue» before «blue»)."""
    from hestia_common.i18n import languages
    keys = ("color", "name", "title") if many else ("name", "title", "category")
    where = " ".join(facts[k] for k in keys).lower()
    labels = sorted({(tr(v["label"], lang=code).lower(), v["key"]) for v in vocabulary for code in languages() if v.get("label")}
                    | {(w.lower(), v["key"]) for v in vocabulary for code in languages()
                       for w in catalog("words", code).get(f"wardrobe.also.{v['key']}", [])},
                    key=lambda x: -len(x[0]))
    out: list[str] = []
    for label, key in labels:
        if len(label) < 3:
            continue
        # «sneakers» also finds «sneaker», «nero» also «nera»: the last letter of a longer word is free.
        stem = re.escape(label if len(label) < 4 else label[:-1]) + (r"\w{0,2}" if len(label) >= 4 else "")
        if re.search(rf"\b{stem}\b", where):
            where = re.sub(rf"\b{stem}\b", " ", where)
            if key not in out:
                out.append(key)
    if not out and not many and facts["description"]:            # «Tree Runner»: only its description says it is a shoe
        return by_words({**facts, "name": facts["description"][:400], "title": "", "category": "", "description": ""}, vocabulary)
    return out[:3] if many else out[:1]


__all__ = ["PageUnread", "HubError", "address", "fetch", "rules", "digest", "by_words", "materials", "care", "tidy_name"]
