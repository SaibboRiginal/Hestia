"""Scout extraction pipeline.

Orchestrates:
    - Email sanitization -> LLM extraction
    - Listing enrichment via Atlas (web fetch) + per-site handlers
    - Geocoding enrichment via Nominatim
"""

import copy
import json
import math
import os
import re
import logging
import time
from typing import Optional
from urllib.parse import parse_qs, unquote, urlparse

from bs4 import BeautifulSoup

from core.atlas_client import AtlasClient, FetchResult
from domain.listing_url import normalize_listing_url  # noqa: F401  (also imported from here by the pipeline)
from evaluators.oracle_evaluator import OracleEvaluator
from domain.places import city_of
from tools.geocoding import GeocodingService
from worker.sites.registry import SiteHandlerRegistry
from hestia_common.typed_numbers import typed_number
from hestia_common.i18n import word_regex, words  # fixed texts in the owner's language


logger = logging.getLogger("hestia_scout.extractor")


# ─────────────────────────────────────────────────────────────────────
#  Email sanitization
# ─────────────────────────────────────────────────────────────────────

# Path pieces that make a portal link a listing (not a search, a newsletter or the unsubscribe page).
_LISTING_PATHS = {
    "idealista.it": ("immobile", "prodotto", "rapprochement"),  # external-name: the site's own address
    "immobiliare.it": ("/annunci/",),                              # external-name: the site's own address
}
_REDIRECT_PARAMS = ("url", "u", "target", "redirect", "dest", "destination", "link")


def listing_link(href: str, _depth: int = 0) -> str:
    """The listing URL behind an email link, or ``""``: a direct portal link, or one wrapped in a tracking
    redirect (``...?url=https%3A%2F%2Fwww.immobiliare.it%2Fannunci%2F...``). Before 2026-11-27 only Idealista
    links survived, so the Immobiliare alerts gave no house at all."""
    url = str(href or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        return ""
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    for site, pieces in _LISTING_PATHS.items():
        if (host == site or host.endswith("." + site)) and any(p in url.lower() for p in pieces):
            return url
    if _depth < 2:
        for key, values in parse_qs(parsed.query).items():
            if key.lower() in _REDIRECT_PARAMS:
                for value in values:
                    found = listing_link(unquote(value), _depth + 1)
                    if found:
                        return found
    return ""


def sanitize_email_for_ai(raw_html: str) -> str:
    """Strip email HTML down to clean text with ``[PROPERTY_LINK: url]`` markers."""
    if not raw_html or "Could not extract text body" in raw_html:
        return ""

    soup = BeautifulSoup(raw_html, "html.parser")

    for element in soup(["style", "script", "head", "title", "meta", "[document]"]):
        element.extract()

    for a_tag in soup.find_all("a", href=True):
        url = listing_link(a_tag["href"])
        if url:
            clean_text = a_tag.get_text(strip=True)
            a_tag.replace_with(f" {clean_text} [PROPERTY_LINK: {url}] ")
        else:                       # not a listing link, but its words may be the price or the rooms of the card
            a_tag.replace_with(f" {a_tag.get_text(' ', strip=True)} ")

    text = soup.get_text(separator="\n")
    return re.sub(r"\n\s*\n", "\n\n", text).strip()


# ─────────────────────────────────────────────────────────────────────
#  LLM brain
# ─────────────────────────────────────────────────────────────────────

_EXTRACTION_SYSTEM_PROMPT = """\
You extract real estate data.
Extract ALL property details into a STRICT JSON ARRAY.

CRITICAL:
1. Each house in the text has a link marked as [PROPERTY_LINK: URL].
2. You MUST extract this URL and use it as the "entity_id".
3. You MUST also include the URL inside the payload as "url".
4. If an address or city is present, preserve it clearly in payload.address.
5. If a property has no link, skip it.
6. For summary: extract the FULL description text from the email. \
DO NOT truncate or summarize. Include ALL details provided.
7. For listing_status: infer from the email text. Use ONLY one of:
   "available" | "in_negotiation" | "investment_occupied" | "sold" | "unknown"
   - "in_negotiation" if the email mentions "under offer" or similar (scout.status.negotiation).
   - "investment_occupied" if the listing is rented out or sold as investment with tenants.
   - "sold" if the property is already sold.
   - "available" if explicitly stated as free/available.
   - "unknown" if you cannot determine the status with confidence.

[
    {
        "entity_id": "Listing URL",
        "status": "active",
        "payload": {
            "url": "Listing URL",
            "title": "string",
            "price": 150000,
            "address": "string (full address with city/area if available)",
            "listing_status": "available | in_negotiation | investment_occupied | sold | unknown",
            "specs": {
                "surface_m2": 97,
                "rooms": 3,
                "bedrooms": 2,
                "bathrooms": 1,
                "floor": "string",
                "elevator": true,
                "balcony_or_terrace": true,
                "garage_or_parking": true,
                "heating": "string"
            },
            "summary": "FULL property description - DO NOT truncate"
        }
    }
]
"""


def get_extractor_brain() -> OracleEvaluator:
    # LLM access goes through Oracle (it owns provider keys); see oracle_evaluator.
    return OracleEvaluator(system_prompt=_EXTRACTION_SYSTEM_PROMPT)


# ─────────────────────────────────────────────────────────────────────
#  AI response parsing
# ─────────────────────────────────────────────────────────────────────

def parse_ai_entities(raw_text: str) -> list[dict]:
    """The houses of an answer, also when the model writes words or a code fence around its JSON."""
    cleaned = raw_text.strip()
    starts = [i for i in (cleaned.find("["), cleaned.find("{")) if i >= 0]
    if starts:
        cleaned = cleaned[min(starts):]
        cleaned = cleaned[:cleaned.rfind("]" if cleaned[0] == "[" else "}") + 1] or cleaned
    parsed = json.loads(cleaned)
    if isinstance(parsed, dict):
        return [parsed]
    if isinstance(parsed, list):
        return parsed
    return []


# ─────────────────────────────────────────────────────────────────────
#  Geocoding enrichment
# ─────────────────────────────────────────────────────────────────────

_NO_VALUE = {"", "none", "null", "n/a", "unknown", "undefined"}


def _said(value) -> str:
    """A field of the listing as text; what means «nothing» is empty. A missing address used to become the word
    «None», which the map knows: a town near Turin, 120 km from the real house."""
    text = str(value or "").strip()
    return "" if text.lower() in _NO_VALUE else text


def has_position(payload: dict) -> bool:
    """The house has coordinates that come from its own address (not from the word «None»)."""
    location = payload.get("location") if isinstance(payload.get("location"), dict) else {}
    if location.get("lat") is None or location.get("lon") is None:
        return False
    return "query" not in location or bool(_said(str(location["query"] or "").removesuffix(", Italy")))


def enrich_payload_geolocation(payload: dict, geocoder: GeocodingService) -> dict:
    """Add lat/lon to payload via Nominatim geocoding."""
    if not isinstance(payload, dict) or has_position(payload):
        return payload
    if payload.get("location"):
        payload = {k: v for k, v in payload.items() if k != "location"}

    candidates = _build_geocoding_candidates(payload)
    for query in candidates:
        if not query or len(query) < 3:
            continue
        try:
            geo = geocoder.geocode(query)
            if geo and len(geo) >= 2:
                payload = dict(payload)
                payload["location"] = {
                    "lat": geo[0],
                    "lon": geo[1],
                    "source": "nominatim",
                    "query": query,
                }
                return payload
        except Exception:
            continue

    address = _said(payload.get("address"))
    title = _said(payload.get("title"))
    logger.warning("event=geolocation_result_query No geolocation result | query=%s", address or title)
    return payload


def _build_geocoding_candidates(payload: dict) -> list[str]:
    candidates: list[str] = []
    address = _said(payload.get("address"))
    title = _said(payload.get("title"))

    # First the street and the town alone, and without the initials («Via A. Name»): the map does not know the lake
    # districts the sites write after the town, nor the short names.
    town, parts = city_of(payload), [p.strip() for p in address.split(",")]
    if town in parts[1:]:
        near = ", ".join([*parts[:1], *[p for p in parts[1:parts.index(town, 1)] if p[:1].isdigit()], town])
        candidates += list(dict.fromkeys([near, re.sub(r"\b[^\W\d_]\.\s*", "", near)]))
    if address:
        candidates.append(address)
    if title and title not in candidates:
        candidates.append(title)
    if title and "," in title:
        city_part = title.split(",")[-1].strip()
        if city_part and city_part not in candidates:
            candidates.append(city_part)

    expanded: list[str] = []
    for c in candidates:
        if not c:
            continue
        expanded.append(c)
        if "italia" not in c.lower() and "italy" not in c.lower():   # the listing sites are Italian
            expanded.append(f"{c}, Italy")
    return expanded


# ─────────────────────────────────────────────────────────────────────
#  Price
# ─────────────────────────────────────────────────────────────────────

PRICE_RANGE = (0.5, 2.0)        # a new price outside this ratio of the old one is some other amount
# The thousands are split by dots or by spaces of the same line: the «120 m²» of the next line is not part of the price.
_AMOUNT = r"\d{1,3}(?:\.\d{3}){1,4}|\d{1,3}(?:[ \u00a0\u202f]\d{3}){1,4}|\d{3,}"
AMOUNT_RE = re.compile(rf"(?:€|\beuro?\b)\s*({_AMOUNT})(?!\d)"
                        rf"|(?<![\d.])({_AMOUNT})(?:,\d{2})?\s*(?:€|\beuro?\b)(?!\s*/?\s*(?:m\s*[²2q]|mq))",
                        re.IGNORECASE)


def to_price(value) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value) or None if math.isfinite(value) else None
    first = re.search(rf"{_AMOUNT}|\d+", str(value))        # «250.000 - 280.000» is not one number
    return int(re.sub(r"\D", "", first.group(0))) or None if first else None


def amounts_in(text: str) -> list[int]:
    """Euro amounts written in a text, in order (prices per m² left out)."""
    found = []
    for match in AMOUNT_RE.finditer(str(text or "")):
        value = int(re.sub(r"\D", "", match.group(1) or match.group(2)))
        if value not in found:
            found.append(value)
    return found


def pick_price(amounts: list[int], known: int | None = None) -> Optional[int]:
    """The price among the amounts written for one house. «€ 250.000 € 235.000» (old and new) gives the lower one,
    a service charge gives nothing; with the ``known`` price only a plausible change counts, else it stays."""
    if not amounts:
        return known
    near = [a for a in amounts if PRICE_RANGE[0] <= a / (known or max(amounts)) <= PRICE_RANGE[1]]
    others = [a for a in near if a != known]
    if not others:
        return known
    return min(others)


def payload_from_text(url: str, text: str, amounts: list[int]) -> dict:
    """A house made of the email's words only, when the model did not return it: the listing page completes it."""
    words_of = re.sub(r"\[PROPERTY_LINK:[^\]]*\]", "\n", str(text or ""))
    lines = [" ".join(line.split()) for line in words_of.splitlines()]
    lines = [line for line in lines if line]
    title = next((line for line in lines if len(line) > 8 and not amounts_in(line)), "")
    surface = re.search(r"(?<![\d.,])(\d{1,2}\.\d{3}|\d{2,4})(?:[.,]\d{1,2})?\s?(?:m\s?[²2q]|mq)(?!\w)", words_of, re.IGNORECASE)
    rooms = word_regex(r"(\d{{1,2}})\s+(?:{0})\b", "scout.label.rooms").search(words_of)
    return {"url": url, "title": title[:160] or None, "price": pick_price(amounts), "summary": " ".join(lines)[:2000],
            "address": title.split(" in ", 1)[1][:160] if " in " in title and "," in title else None,
            "specs": {"surface_m2": int(surface.group(1).replace(".", "")) if surface else None,
                      "rooms": int(rooms.group(1)) if rooms else None}}


def with_price(payload: dict, price: int | None, before: int | None = None) -> dict:
    """``payload`` with this price everywhere it is kept; the price per m² follows when the price changed."""
    updated = dict(payload)
    updated["price"] = price
    pricing = dict(updated.get("pricing") or {})
    if price and (pricing or before != price):
        pricing["price"] = price
        surface = typed_number((updated.get("specs") or {}).get("surface_m2"))
        if before and before != price and surface:
            pricing["price_per_m2"] = round(price / surface)
        updated["pricing"] = pricing
    return updated


# ─────────────────────────────────────────────────────────────────────
#  Listing enrichment  (Atlas fetch + site handler)
# ─────────────────────────────────────────────────────────────────────

_atlas: Optional[AtlasClient] = None
_site_registry: Optional[SiteHandlerRegistry] = None


def _set_pending_step(payload: dict, step_name: str, pending: bool) -> dict:
    """Set or clear a generic pending step marker on a payload."""
    enriched = dict(payload)
    pending_steps = (
        dict(enriched.get("pending_steps"))
        if isinstance(enriched.get("pending_steps"), dict)
        else {}
    )
    pending_steps[step_name] = bool(pending)
    enriched["pending_steps"] = pending_steps
    return enriched


def _get_atlas() -> AtlasClient:
    global _atlas
    if _atlas is None:
        _atlas = AtlasClient()
    return _atlas


def _get_site_registry() -> SiteHandlerRegistry:
    global _site_registry
    if _site_registry is None:
        _site_registry = SiteHandlerRegistry()
    return _site_registry


# How well the pages are read. Raise it when a change finds more in them: the houses already read are read again once.
PAGE_READER = 2


def page_to_read(payload: dict) -> bool:
    """The page of this house was never opened, or an older reader took less out of it (and the house is still there)."""
    if (payload.get("pending_steps") or {}).get("listing_content_enrichment") is True or payload.get("atlas_enriched") is False:
        return True
    return payload.get("page_reader") != PAGE_READER and payload.get("listing_status") != "sold" and bool(_said(payload.get("url")))


def _enrich_from_page(handler, soup: BeautifulSoup, payload: dict) -> dict:
    """The site handler on what is really missing. A field the model left ``null`` counts as missing (the handlers
    test «key not in specs», so the page never filled it), and the price is read from the page every time: the stored
    one used to win, so a price drop was never seen."""
    known = to_price(payload.get("price"))
    draft = copy.deepcopy(payload)      # the handlers write inside its blocks: the stored house must stay to compare with
    # «No» was the entity's word for «not written»: the page may say yes. The heating and the address it says are right.
    draft["specs"] = {k: v for k, v in (payload.get("specs") or {}).items() if v not in (None, False) and k not in ("heating", "bedrooms")}
    draft["energy"] = {k: v for k, v in (payload.get("energy") or {}).items() if k != "heating"}
    draft["price"], draft["address"], draft["summary"] = None, "", ""
    result = handler.enrich(soup, draft)
    for field in ("address", "summary"):
        result[field] = _said(result.get(field)) or _said(payload.get(field))
    if result["address"] != _said(payload.get("address")) and (payload.get("location") or {}).get("source") == "nominatim" and result.get("location") == payload["location"]:
        result.pop("location")          # it was searched with the old address
    page = to_price(result.get("price"))
    # Another amount of the page (service charge, a suggested house) is not this house's price.
    if known and (not page or not PRICE_RANGE[0] <= page / known <= PRICE_RANGE[1]):
        page = known
    return with_price(result, page, known)


# A site that answered with its check is left alone for some hours: knocking every half hour gets nothing, and could make
# it refuse the owner's own browser too. The houses stay planned.
REFUSED_SECONDS = 6 * 3600
_refused: dict[str, float] = {}


def site_refuses(url: str) -> bool:
    handler = _get_site_registry().get_handler(_said(url))
    return bool(handler) and time.monotonic() < _refused.get(handler.site_name, 0)


GONE_HTTP = (404, 410)         # the site says: this page is not there


def enrich_payload_from_listing(payload: dict, timeout_seconds: int = 30, page: FetchResult | None = None) -> dict:
    """Enrich using a site-specific handler, from the listing page: fetched via Atlas, or the ``page`` the owner opened."""
    if not isinstance(payload, dict):
        return payload

    url = _said(payload.get("url"))
    if not url:
        logger.warning("event=listing_enrichment_skipped_missing_url Listing enrichment skipped: missing URL")
        return payload

    registry = _get_site_registry()
    handler = registry.get_handler(url)
    if handler is None:
        logger.warning(
            "event=site_handler_listing_url_skipping No site handler for listing URL, skipping enrichment | url=%s", url)
        return payload

    normalized_url = handler.normalize_url(url)
    enriched = dict(payload)
    enriched["url"] = normalized_url
    enriched["source_site"] = handler.site_name

    if page is None and time.monotonic() < _refused.get(handler.site_name, 0):
        return _set_pending_step(enriched, "listing_content_enrichment", True)
    logger.info("event=%s url=%s site=%s", "listing_opened_by_owner" if page else "fetching_listing_atlas", normalized_url, handler.site_name)
    result = page or _get_atlas().fetch_html(normalized_url, timeout_seconds=timeout_seconds)
    if result is None or not result.html:
        logger.warning("event=html_from_atlas_url No HTML from Atlas | url=%s", normalized_url)
        return _set_pending_step(enriched, "listing_content_enrichment", True)

    logger.info("event=atlas_fetch_succeeded_url_content_length Atlas fetch succeeded | url=%s content_length=%s site=%s http_status=%s",
                normalized_url, result.content_length, handler.site_name, result.http_status)

    # ── Availability check from HTTP status ──────────────────────────
    _http = result.http_status
    if _http in GONE_HTTP and not result.blocked:
        logger.info("event=listing_unavailable_http_status Listing HTTP %s — marking inactive | url=%s",
                    _http, normalized_url)
        enriched["listing_status"] = "sold"
        before, enriched["_unavailable_http_status"] = enriched.get("_unavailable_http_status"), _http
        if before not in GONE_HTTP or not enriched.get("gone_at"):       # the first time the site answers so
            enriched["gone_at"] = time.time()
        return _set_pending_step(enriched, "listing_content_enrichment", False)
    if _http >= 500:
        logger.warning("event=listing_server_error HTTP %s — will retry later | url=%s",
                       _http, normalized_url)
        return _set_pending_step(enriched, "listing_content_enrichment", True)

    if result.blocked or _http in (401, 403, 429):
        # A bot check page instead of the listing: nothing to read (and no sign of a sale), try again later.
        _refused[handler.site_name] = time.monotonic() + REFUSED_SECONDS
        logger.warning("[🔄] event=listing_fetch_blocked url=%s next_try_hours=%d", normalized_url, REFUSED_SECONDS // 3600)
        return _set_pending_step(enriched, "listing_content_enrichment", True)

    if _http != 200:
        logger.warning("[🔄] event=listing_no_page http_status=%s url=%s", _http, normalized_url)
        return _set_pending_step(enriched, "listing_content_enrichment", True)

    soup = BeautifulSoup(result.html, "html.parser")
    result_payload = _enrich_from_page(handler, soup, enriched)

    # ── Content-based availability check ─────────────────────────────
    # On the words a person reads, not the raw HTML: scripts and menus of the portals carry words like
    # «sold» on every page, which marked live listings as sold and took them off the list.
    for tag in soup(["script", "style", "noscript", "head", "nav", "footer"]):
        tag.decompose()
    _text_lower = soup.get_text(" ", strip=True).lower()
    # Is there a house on this page, without what was known before? A page it cannot read says nothing, neither gone nor alive.
    alone = handler.enrich(BeautifulSoup(result.html, "html.parser"), {"url": normalized_url})
    read = bool(alone.get("price") and alone.get("specs"))        # a price alone may be of a «similar homes» box
    result_payload["_unavailable_http_status"] = 0
    if read:
        result_payload["house_read_at"] = time.time()
        result_payload["gone_at"] = 0
    if any(re.search(s, _text_lower) for s in words("scout.page.sold")):
        logger.info("event=listing_sold_detected_in_content Marking as sold from page content | url=%s", normalized_url)
        result_payload["listing_status"] = "sold"       # it leaves the page; only GONE_HTTP deletes a house, never words
        if not read:        # no house on it: looked at again later
            result_payload["gone_at"] = enriched.get("gone_at") or time.time()

    result_payload = _set_pending_step(
        result_payload, "listing_content_enrichment", False)
    # Backward-compatible cleanup of legacy marker when present.
    if "atlas_enriched" in result_payload:
        result_payload.pop("atlas_enriched", None)
    result_payload["page_reader"] = PAGE_READER
    return result_payload
