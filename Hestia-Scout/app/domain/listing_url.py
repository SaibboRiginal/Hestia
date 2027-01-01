"""One identity per listing: the same house arrives as ``http`` or ``https``, with or without ``www``, with a language
prefix (``/en/…``) or a page behind it (``…/123/contact``). Each spelling used to be another house."""
from __future__ import annotations

import re
from urllib.parse import urlparse, urlunparse

# site → the part of the path that names the listing (its number; new builds have ``p-<number>``)
LISTING_PATHS: dict[str, re.Pattern] = {
    "idealista.it": re.compile(r"/(immobile/(?:p-)?\d+)", re.IGNORECASE),          # external-name: the site's own address
    "immobiliare.it": re.compile(r"/(annunci/(?:p-)?\d+)", re.IGNORECASE),         # external-name: the site's own address
}


def site_of(host: str) -> str:
    """The known portal of a host name, or ``""``."""
    host = str(host or "").lower()
    return next((site for site in LISTING_PATHS if host == site or host.endswith("." + site)), "")


def is_listing(url: str) -> bool:
    """The page of one listing of a known portal (not a search, not another site)."""
    try:
        parsed = urlparse(str(url or "").strip())
    except ValueError:
        return False
    site = site_of(parsed.hostname or "")
    return parsed.scheme == "https" and bool(site and LISTING_PATHS[site].search(parsed.path))


def normalize_listing_url(url: str) -> str:
    """Canonical link: ``https://www.<portal>/<listing path>`` for the known portals, else the link without query,
    fragment and trailing slash."""
    if not url:
        return ""
    text = str(url).strip()
    try:
        parsed = urlparse(text)
    except ValueError:
        return text
    site = site_of(parsed.netloc)
    match = LISTING_PATHS[site].search(parsed.path) if site else None
    if match:
        return f"https://www.{site}/{match.group(1).lower()}"
    return urlunparse((parsed.scheme, parsed.netloc.lower(), parsed.path.rstrip("/"), "", "", ""))
