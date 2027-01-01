"""What the page of a shop says about its product, read without a model (docs/work/2027-01-01-wardrobe-items-and-links).

Every shop writes its products for the search engines: schema.org data (JSON-LD) and the ``og:`` tags. No list of shops here:
a page without either still gives its title and its words.

    facts = read(html, url)   # {name, brand, color, material, price, currency, category, description, site, pictures, text}
"""
from __future__ import annotations

import html as entities
import ipaddress
import json
import re
from typing import Any, Iterator
from urllib.parse import urljoin, urlsplit

PRODUCTS = {"Product", "ProductGroup", "IndividualProduct", "ProductModel"}
_TAG = re.compile(r"(?s)<[^>]+>")
_BLOCK = re.compile(r"(?i)</?(?:p|div|li|ul|ol|br|dt|dd|dl|tr|td|th|h\d|section|article|table|option|button)\b[^>]*>")


def is_public(url: str) -> bool:
    """A web page of the internet, never an address of the owner's home."""
    try:
        parts = urlsplit(str(url or "").strip())
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or "." not in host or host.endswith((".local", ".lan", ".internal", ".home")):
        return False
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return not re.fullmatch(r"[\d.x]+", host)        # 127.1, 0x7f.1: a number written to look like a name


def _walk(node: Any) -> Iterator[dict]:
    if isinstance(node, list):
        for x in node:
            yield from _walk(x)
    elif isinstance(node, dict):
        yield node
        for key in ("@graph", "mainEntity", "hasVariant"):
            yield from _walk(node.get(key))


def _kinds(node: dict) -> set[str]:
    t = node.get("@type")
    return {str(x).rsplit("/", 1)[-1] for x in (t if isinstance(t, list) else [t]) if x}


def _word(value: Any) -> str:
    """The text of a schema.org value: a string, ``{name}`` or a list of them (the first)."""
    if isinstance(value, list):
        return next((w for w in map(_word, value) if w), "")
    if isinstance(value, dict):
        return _word(value.get("name") or value.get("value") or value.get("@value"))
    return re.sub(r"\s+", " ", _TAG.sub(" ", entities.unescape(str(value or "")))).strip()


def _images(value: Any) -> Iterator[str]:
    for x in value if isinstance(value, list) else [value]:
        if isinstance(x, dict):
            yield from _images(x.get("contentUrl") or x.get("url"))
        elif isinstance(x, str) and x.strip():
            yield x.strip()


def _price(value: Any) -> float | None:
    s = re.sub(r"[^\d.,]", "", str(value if value is not None else ""))
    if "," in s and "." in s:                                # the last mark is the one of the cents
        s = s.replace("." if s.rfind(",") > s.rfind(".") else ",", "")
    s = s.replace(",", ".")
    try:
        n = round(float(s), 2)
    except ValueError:
        return None
    return n if 0 < n < 1_000_000 else None


def _offer(node: dict) -> tuple[float | None, str]:
    for o in _walk(node.get("offers")):
        inner = o.get("priceSpecification")
        for x in (o, *(inner if isinstance(inner, list) else [inner])):
            if isinstance(x, dict) and (price := _price(x.get("price") or x.get("lowPrice"))) is not None:
                return price, _word(x.get("priceCurrency") or o.get("priceCurrency"))[:3].upper()
    return None, ""


def _metas(html: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for tag in re.findall(r"(?is)<meta\b[^>]*>", html):
        attrs = {k.lower(): a or b for k, a, b in re.findall(r"""(?s)([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""", tag)}
        key = (attrs.get("property") or attrs.get("name") or attrs.get("itemprop") or "").lower()
        if key and attrs.get("content"):
            out.setdefault(key, _word(attrs["content"]))
    return out


def visible_text(html: str) -> str:
    """The words of a page, one block per line, scripts and styles out."""
    body = re.sub(r"(?is)<(script|style|noscript|svg|head|template)\b.*?</\1\s*>", " ", html or "")
    text = entities.unescape(_TAG.sub(" ", _BLOCK.sub("\n", body)))
    lines = (re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def _products(html: str) -> list[dict]:
    found = []
    for raw in re.findall(r"(?is)<script[^>]*application/ld\+json[^>]*>(.*?)</script>", html):
        try:
            data = json.loads(raw.strip(), strict=False)
        except ValueError:
            continue
        found += [n for n in _walk(data) if _kinds(n) & PRODUCTS]
    return found


def read(html: str, url: str) -> dict[str, Any]:
    """The facts of the product of a page; an unknown one is ``""``, ``None`` or ``[]``."""
    html = str(html or "")
    products, meta = _products(html), _metas(html)
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", html)

    def first(key: str) -> str:
        return next((w for p in products if (w := _word(p.get(key)))), "")

    price, currency = next((o for p in products if (o := _offer(p))[0] is not None), (None, ""))
    if price is None:
        price = _price(meta.get("product:price:amount") or meta.get("og:price:amount") or meta.get("price"))
        currency = (meta.get("product:price:currency") or meta.get("og:price:currency") or meta.get("pricecurrency") or "")[:3].upper()
    shown: dict[str, tuple[float, str]] = {}            # one picture in many widths: the widest
    declared = [x for p in products[:3] for x in _images(p.get("image"))]
    for src in (*declared, *(meta.get(k) or "" for k in ("og:image:secure_url", "og:image", "twitter:image"))):
        full = urljoin(url, entities.unescape(src))
        if src and is_public(full):
            parts = urlsplit(full)
            sized = re.search(r"(?i)(?:^|&)(?:im)?w(?:idth|id)?=(\d+)", parts.query)
            width, key = float(sized.group(1)) if sized else float("inf"), parts.path.rsplit("/", 1)[-1]
            if key not in shown or width > shown[key][0]:
                shown[key] = (width, full)
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    return {"name": first("name") or meta.get("og:title") or _word(title.group(1) if title else ""),
            "title": meta.get("og:title") or _word(title.group(1) if title else ""),
            "page_title": _word(title.group(1) if title else ""), "host": host,
            "brand": first("brand") or meta.get("product:brand") or meta.get("og:brand") or "",
            "color": first("color") or meta.get("product:color") or "", "material": first("material"),
            "category": first("category") or meta.get("product:category") or "",
            "description": (first("description") or meta.get("og:description") or "")[:2000],
            "price": price, "currency": currency if price is not None else "",
            "site": meta.get("og:site_name") or host, "pictures": [u for _, u in shown.values()][:12], "text": visible_text(html),
            "is_product": bool(products) or "product" in (meta.get("og:type") or "") or price is not None}
