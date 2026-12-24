"""Web search in the owner's Edge: engines in order, honest answers, pages read as text."""
from __future__ import annotations

import asyncio
import base64
from types import SimpleNamespace

import pytest

from app import recipes, search

pytestmark = pytest.mark.unit


class _Node:
    def __init__(self, title="", href="", snippet=""):
        self.parts = {"a": (title, href), "s": (snippet, "")}

    async def query_selector(self, selector):
        key = "s" if "snippet" in selector or "caption" in selector else "a"
        text, href = self.parts[key]
        return _Leaf(text, href) if text else None


class _Leaf:
    def __init__(self, text, href):
        self.text, self.href = text, href

    async def inner_text(self):
        return self.text

    async def get_attribute(self, _name):
        return self.href


class _Page:
    """A browser tab: ``engines`` = what each search engine shows, ``pages`` = text of the other addresses."""

    def __init__(self, engines, pages=None):
        self.engines, self.pages, self.url, self.context, self.opened = engines, pages or {}, "", self, []

    async def new_page(self):
        raise AssertionError("a new tab brings Edge in front of the owner's work")

    async def goto(self, url, **_kw):
        self.url = url
        self.opened.append(url)

    def _engine(self):
        return next((rows for host, rows in self.engines.items() if host in self.url), None)

    async def wait_for_selector(self, selector, **_kw):
        if self._engine() is None:
            raise TimeoutError("blocked")

    nothing_found = False

    async def query_selector_all(self, selector):
        if selector in (".no-results", ".b_no"):
            return [_Leaf("No results", "")] if self.nothing_found else []
        return self._engine() or []

    async def wait_for_timeout(self, _ms):
        return None

    async def evaluate(self, _js):
        return self.pages.get(self.url, "")

    async def title(self):
        return "Page"


def _run(page, query="scarpe da corsa", **kw):
    return search.search(query, lambda work, _t, _p: asyncio.run(work(page)), **kw)


GOOD = _Node("Le migliori scarpe da corsa", "//duckduckgo.com/l/?uddg=https%3A%2F%2Fshoes.example%2Ftop&rut=1", "Prova")


def test_results_carry_the_real_address_and_the_pages_their_text():
    page = _Page({"duckduckgo.com": [GOOD]}, {"https://shoes.example/top": "Menu\n\n  La  scelta  migliore  "})
    out = _run(page)
    assert out["status"] == "ok" and out["engine"] == "duckduckgo"
    assert out["results"] == [{"title": "Le migliori scarpe da corsa", "url": "https://shoes.example/top", "snippet": "Prova"}]
    assert out["pages"][0]["text"] == "Menu\nLa scelta migliore"


def test_pages_are_read_one_by_one_and_slow_ones_do_not_lose_the_others(monkeypatch):
    rows = [_Node(f"Scarpe da corsa {n}", f"https://shoes.example/{n}") for n in range(4)]
    texts = {f"https://shoes.example/{n}": f"text {n}" for n in range(4)}
    out = _run(_Page({"duckduckgo.com": rows}, texts), read=3)
    assert [p["text"] for p in out["pages"]] == ["text 0", "text 1", "text 2"]
    clock = iter([0, 5, 12, 20.5])
    monkeypatch.setattr(search, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    out = _run(_Page({"duckduckgo.com": rows}, texts), read=4)
    assert out["status"] == "ok" and len(out["pages"]) == 2


def test_a_blocked_engine_gives_way_to_the_next():
    coded = "a1" + base64.urlsafe_b64encode(b"https://shoes.example/x").decode().rstrip("=")
    out = _run(_Page({"bing.com": [_Node("Scarpe corsa", f"https://www.bing.com/ck/a?u={coded}&ntb=1")]}), read=0)
    assert out["engine"] == "bing" and out["results"][0]["url"] == "https://shoes.example/x"


def test_results_about_something_else_are_refused():
    """Bing answered «migliori scarpe running» with sudoku pages: real-looking and useless."""
    out = _run(_Page({"bing.com": [_Node("The Daily SuDoku", "https://sudoku.example/")]}))
    assert out["status"] == "unavailable" and "error" in out


def test_engines_that_only_know_something_else_found_nothing():
    other = [_Node("The Daily SuDoku", "https://sudoku.example/")]
    assert _run(_Page({"duckduckgo.com": other, "bing.com": other}), "zxqvbnmtrw")["status"] == "empty"


def test_nothing_found_is_not_the_same_as_not_working():
    nothing = _Page({"duckduckgo.com": [], "bing.com": []})
    assert _run(nothing)["status"] == "unavailable"         # an engine page nobody can read any more
    nothing.nothing_found = True
    assert _run(nothing)["status"] == "empty"
    assert _run(_Page({}))["status"] == "unavailable"

    def broken(*_a):
        raise RuntimeError("Edge is missing")
    assert search.search("x", broken)["status"] == "unavailable"


@pytest.mark.parametrize("url", ["http://192.168.1.1/", "http://localhost:19001/api", "file:///c:/x", "http://nas.local/",
                                 "http://127.0.0.1/", "javascript:alert(1)"])
def test_a_result_never_leads_into_the_home_network(url):
    assert search.real_url(url) == ""


def test_only_the_engine_itself_is_unwrapped():
    lookalike = "https://notduckduckgo.com/l/?uddg=https%3A%2F%2Fother.example%2F"
    assert search.real_url(lookalike) == lookalike
    assert search.real_url("https://duckduckgo.com/y.js?ad_domain=shop.example") == ""


def test_the_routes_say_when_the_search_does_not_work(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    client = TestClient(main.app)
    monkeypatch.setattr(main, "run_in_edge", lambda *_a: None)
    assert client.get("/api/web/search", params={"q": "x"}).status_code == 503
    assert client.post("/api/web/read", json={"url": "example.com"}).status_code == 503
    assert main._tool(lambda: main.web_search_endpoint("x", 0))[0] is False
    monkeypatch.setattr(main, "run_in_edge", lambda *_a: {"title": "T", "url": "https://example.com", "text": "words"})
    assert client.post("/api/web/read", json={"url": "example.com"}).json()["text"] == "words"


def test_recipe_records_leave_out_the_incomplete_ones():
    recipe = recipes.load_all()["duckduckgo"]
    out = asyncio.run(recipes.execute(_opened([GOOD, _Node("", "", "no title")]), recipe, {"q": "x"}))
    assert len(out["fields"]["results"]) == 1


def _opened(rows):
    return _Page({"duckduckgo.com": rows})
