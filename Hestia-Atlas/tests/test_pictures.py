"""The pictures a page declares come with it, and never one of the owner's home (docs/work/2027-01-01-wardrobe-items-and-links)."""
import asyncio
import base64

import pytest

from fetcher import _pictures

HTML = ('<meta property="og:image" content="http://192.168.1.1/router.jpg"><meta name="twitter:image" content="https://cdn.example.com/b.jpg">'
        '<script type="application/ld+json">{"@type": "Product", "name": "x", "image": ["https://cdn.example.com/a.jpg", "/c.jpg"]}</script>')


class _Answer:
    def __init__(self, status=200, mime="image/jpeg", body=b"jpeg", location=""):
        self.status, self._body = status, body
        self.headers = {"content-type": mime, "location": location}

    async def body(self):
        return self._body


class _Page:
    url = "https://www.shop.example.com/item"

    def __init__(self, answers):
        self.asked, self._answers = [], answers
        self.context = self
        self.request = self

    async def get(self, url, **kw):
        self.asked.append(url)
        return self._answers.get(url) or _Answer(404, "text/html")


def _run(answers, limit=1):
    page = _Page(answers)
    return asyncio.run(_pictures(page, HTML, limit)), page.asked


@pytest.mark.unit
def test_the_product_picture_comes_with_the_page():
    out, asked = _run({"https://cdn.example.com/a.jpg": _Answer()})
    assert [base64.b64decode(p["data_b64"]) for p in out] == [b"jpeg"] and asked == ["https://cdn.example.com/a.jpg"]
    assert _run({}, 0) == ([], [])


@pytest.mark.unit
def test_an_address_of_the_home_is_never_asked_not_even_by_a_redirect():
    out, asked = _run({"https://cdn.example.com/a.jpg": _Answer(302, location="http://192.168.1.1/secret.jpg"),
                       "https://www.shop.example.com/c.jpg": _Answer(302, location="/d.jpg"),
                       "https://www.shop.example.com/d.jpg": _Answer()}, 2)
    assert [p["url"] for p in out] == ["https://www.shop.example.com/d.jpg"]
    assert not any("192.168" in a for a in asked)


@pytest.mark.unit
def test_what_is_no_picture_is_left_out():
    assert _run({"https://cdn.example.com/a.jpg": _Answer(mime="text/html")})[0] == []
