"""Edge must not come in front of the owner's work: window minimised at once, tabs opened in the background."""
import asyncio

import pytest

from app.fetcher import _minimise, background_tab


class _Cdp:
    def __init__(self, calls, fails=False):
        self.calls, self.fails = calls, fails

    async def send(self, method, params=None):
        if self.fails:
            raise RuntimeError("not allowed")
        self.calls.append((method, params))
        return {"windowId": 7}

    async def detach(self):
        pass


class _Coming:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    @property
    def value(self):
        async def page():
            return "background tab"
        return page()


class _Context:
    def __init__(self, fails=False):
        self.calls, self.fails = [], fails

    async def new_cdp_session(self, page):
        return _Cdp(self.calls, self.fails)

    def expect_page(self, timeout=None):
        return _Coming()

    async def new_page(self):
        return "tab in front"


class _Page:
    def __init__(self, context):
        self.context = context


@pytest.mark.unit
def test_window_is_minimised():
    context = _Context()
    asyncio.run(_minimise(_Page(context)))
    assert context.calls[-1] == ("Browser.setWindowBounds", {"windowId": 7, "bounds": {"windowState": "minimized"}})


@pytest.mark.unit
def test_other_tabs_open_in_the_background():
    context = _Context()
    assert asyncio.run(background_tab(_Page(context))) == "background tab"
    assert context.calls == [("Target.createTarget", {"url": "about:blank", "background": True})]


@pytest.mark.unit
def test_a_refusal_never_stops_the_reading():
    page = _Page(_Context(fails=True))
    asyncio.run(_minimise(page))
    assert asyncio.run(background_tab(page)) == "tab in front"
