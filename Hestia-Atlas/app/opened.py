"""Pages the owner opened in their own browser, handed over by the extension of this folder (``extension/``).

Atlas opens nothing here: it takes a page only from that extension on this computer, only of the sites below, and gives it
to the module of this home that reads it, through the Hub."""
from __future__ import annotations

import logging
import os
import re
from urllib.parse import urlsplit

import requests
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .fetcher import _is_blocked

logger = logging.getLogger(__name__)

# The id comes from the ``key`` of the manifest, the same on every computer. A web page cannot send this origin.
EXTENSION = "chrome-extension://kllaocfdlmkeedddlkbbdmfngkodkafk"
# site → the path of the pages read, and who reads them (Hub path)
READERS = {
    "www.idealista.it": (r"/(?:[a-z]{2}/)?immobile/(?:p-)?\d+(?:/|$)", "scout/api/scout/opened-page"),     # external-name: the site's own address
    "www.immobiliare.it": (r"/(?:[a-z]{2}/)?annunci/(?:p-)?\d+(?:/|$)", "scout/api/scout/opened-page"),    # external-name: the site's own address
}
THIS_COMPUTER = ("127.0.0.1", "::1")

router = APIRouter()


class OpenedPage(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    html: str = Field("", max_length=8_000_000)
    status: int = 200          # what the site answered to the browser


@router.post("/api/fetch/opened")
def opened_page(req: OpenedPage, request: Request):
    """→ ``{status, message?}``: started | left_out (``message`` says why) | check (the site is asking the owner something: not a page yet)."""
    # A program of another computer could write any origin (on Linux Atlas listens on the home network too).
    if request.headers.get("origin") != EXTENSION or not request.client or request.client.host not in THIS_COMPUTER:
        logger.warning("event=opened_page_refused origin=%s", str(request.headers.get("origin"))[:100])
        raise HTTPException(status_code=403, detail="only the extension of this computer")
    parts = urlsplit(req.url)
    path, reader = READERS.get(parts.hostname or "", ("", ""))
    if not reader or parts.scheme != "https" or not re.match(path, parts.path):
        raise HTTPException(status_code=422, detail="not a page Hestia reads")
    if len(req.html) < 100 and req.status not in (404, 410):
        raise HTTPException(status_code=422, detail="no page")
    if _is_blocked(req.html):
        return {"status": "check"}
    hub = os.getenv("HUB_API_URL", "http://localhost:19001/api").rstrip("/")
    try:
        answer = requests.post(f"{hub}/route/{reader}", timeout=22, json={
            "method": "POST", "headers": {}, "query": {}, "body": req.model_dump(exclude_defaults=True), "timeout_seconds": 20})
        said = answer.json() if answer.ok else {}
    except (requests.RequestException, ValueError) as exc:
        logger.warning("event=opened_page_not_delivered url=%s error=%s", req.url[:200], str(exc)[:200])
        said = {}
    status = int(said.get("status_code") or 502)
    if status >= 400:
        logger.warning("event=opened_page_not_taken url=%s status=%s", req.url[:200], status)
        raise HTTPException(status_code=502, detail="Hestia did not take the page")
    logger.info("event=opened_page_delivered url=%s", req.url[:200])
    payload = said.get("payload") or {}
    return {"status": str(payload.get("status") or "started"), **({"message": str(payload["message"])[:200]} if payload.get("message") else {})}
