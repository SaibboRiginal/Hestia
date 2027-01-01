"""By hand, on a computer with Edge: what the extension lets out of a listing page (nothing of the real sites is opened).

    python tests/opened_page_check.py [page.html address]    without arguments: a made-up page with an account in it
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
LISTING = "https://www.immobiliare.it/annunci/1/"           # external-name: the site's own address
SECRETS = ("Mario Prova", "mario@example.test", "session-secret")
DATA = {"props": {"pageProps": {"user": {"name": SECRETS[0], "email": SECRETS[1]}, "detailData": {
    "realEstate": {"id": 1, "title": "Flat", "price": {"value": 150000}, "properties": [{"rooms": "3"}], "token": SECRETS[2]}}}}}
PAGE = f"""<html><head><meta property="og:title" content="Flat"><script>var s="{SECRETS[2]}"</script></head><body data-user="{SECRETS[1]}">
<header>{SECRETS[0]}</header><div class="ListingDetail_divider"><h1 class="Title_title__x">Flat</h1><div class="ReadAll_readAll"><div>Nice flat
<form>{SECRETS[1]}<input value="{SECRETS[0]}"></form></div></div></div><script id="__NEXT_DATA__" type="application/json">{json.dumps(DATA)}</script></body></html>"""


def handed_over(html: str, url: str, then: str = "", status: int = 200) -> list[dict]:
    """The messages ``page.js`` sends for this page; ``then``: the site changes page in the same tab before it looks."""
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page()
        page.route("**/*", lambda r: r.fulfill(status=status, content_type="text/html; charset=utf-8", body=html) if r.request.is_navigation_request() else r.abort())
        page.goto(url)
        page.evaluate("() => { window.sent = []; window.chrome = { runtime: { sendMessage: async (m) => { window.sent.push(m); } } }; }")
        page.evaluate("(code) => { (0, eval)(code); }", (ROOT / "extension" / "page.js").read_text(encoding="utf-8"))
        if then:
            page.evaluate("(path) => history.pushState({}, '', path)", then)
        page.wait_for_timeout(3500)
        sent = page.evaluate("() => window.sent")
        browser.close()
    return sent


if __name__ == "__main__":
    if len(sys.argv) == 3:
        out = Path(tempfile.gettempdir()) / "opened_page.html"
        out.write_text(handed_over(Path(sys.argv[1]).read_text(encoding="utf-8"), sys.argv[2])[0]["html"], encoding="utf-8")
        print(out, out.stat().st_size)
        sys.exit()
    sent = handed_over(PAGE, LISTING)
    assert len(sent) == 1 and sent[0]["url"] == LISTING, sent
    assert "Nice flat" in sent[0]["html"] and '"rooms":"3"' in sent[0]["html"], sent
    assert not [s for s in SECRETS if s in sent[0]["html"]], sent
    assert handed_over(PAGE, LISTING, then="/utente/messaggi/") == [] == handed_over(PAGE, LISTING, then="/annunci/2/")
    assert handed_over("<html><body><p>Are you a person?</p></body></html>", LISTING) == []
    assert handed_over(PAGE, LISTING, status=410) == [{"url": LISTING, "status": 410}]        # gone: nothing of the page leaves
    assert handed_over("<html><body><script src='https://geo.captcha-delivery.com/c.js'></script></body></html>", LISTING, status=404) == []      # a check: it says nothing of the listing
    print("ok")
