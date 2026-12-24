"""Edge must not come in front of the owner's work: window minimised at once (one tab: ``test_search.py``)."""
import asyncio

import pytest

from app.fetcher import _minimise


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


class _Context:
    def __init__(self, fails=False):
        self.calls, self.fails = [], fails

    async def new_cdp_session(self, page):
        return _Cdp(self.calls, self.fails)


class _Page:
    def __init__(self, context):
        self.context = context


@pytest.mark.unit
def test_window_is_minimised():
    context = _Context()
    asyncio.run(_minimise(_Page(context)))
    assert context.calls[-1] == ("Browser.setWindowBounds", {"windowId": 7, "bounds": {"windowState": "minimized"}})


@pytest.mark.unit
def test_a_refusal_never_stops_the_reading():
    asyncio.run(_minimise(_Page(_Context(fails=True))))
