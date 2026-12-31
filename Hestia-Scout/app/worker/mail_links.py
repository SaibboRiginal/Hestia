"""What an alert email carries besides its words: the photo of each house, and the real link behind the ones that only
count the clicks.

Immobiliare.it writes no listing address in its emails, only ``clicks.immobiliare.it/f/a/<token>``: the site answers with
the address of the listing, and only that answer is read (the page is not opened). Other links of the same email switch
off the alert, so a link is asked only when it is the one around a house's photo.
"""
from __future__ import annotations

import logging
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from domain.listing_url import normalize_listing_url
from worker.extractor import listing_link

logger = logging.getLogger("hestia_scout.mail_links")

# The portal hangs up on a program that does not say its name (the library's default one).
_NAME = {"User-Agent": "listing-alert-reader/1.0"}
CLICK_HOSTS = ("clicks.immobiliare.it",)                    # external-name: the site's own address
# host ending, part of the path: a photo of a house and not a logo or a map
_PHOTOS = (("idealista.it", "/id.pro.it.image"), ("im-cdn.it", "/image/"))    # external-name: the sites' own addresses


class LinksUnreadable(RuntimeError):
    """The portal did not answer now: the email waits, or its houses would be lost."""


def _house_photo(a_tag) -> str:
    for img in a_tag.find_all("img", src=True):
        parsed = urlparse(img["src"])
        host = parsed.netloc.lower()
        if parsed.scheme == "https" and any((host == end or host.endswith("." + end)) and part in parsed.path for end, part in _PHOTOS):
            return img["src"].replace("/xxs-c.jpg", "/xxl.jpg")     # the email has the thumbnail, the site the photo
    return ""


def _behind(url: str) -> str:
    try:
        answer = requests.get(url, allow_redirects=False, timeout=10, stream=True, headers=_NAME)
        answer.close()
    except requests.RequestException as exc:
        raise LinksUnreadable(type(exc).__name__) from exc
    if answer.status_code >= 500 or answer.status_code == 429:
        raise LinksUnreadable(f"status {answer.status_code}")
    found = listing_link(answer.headers.get("location") or "")
    if not found:
        logger.warning("[🔄] event=scout_mail_link_not_a_listing status=%s", answer.status_code)
    return found


def open_links(raw_html: str) -> tuple[str, dict[str, str]]:
    """``(html with the real listing links, {listing url: photo})``. ``LinksUnreadable`` = try this email later."""
    soup = BeautifulSoup(raw_html or "", "html.parser")
    links = soup.find_all("a", href=True)
    clicks = {a["href"] for a in links if urlparse(a["href"]).netloc.lower() in CLICK_HOSTS and _house_photo(a)}
    real = {href: _behind(href) for href in clicks}
    photos: dict[str, str] = {}
    for a in links:
        a["href"] = real.get(a["href"]) or a["href"]
        photo, url = _house_photo(a), listing_link(a["href"])
        if photo and url:
            photos.setdefault(normalize_listing_url(url), photo)
    return (str(soup) if any(real.values()) else raw_html), photos
