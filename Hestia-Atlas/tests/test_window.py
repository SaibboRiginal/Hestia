"""Edge must not come in front of the owner's work: window minimised at once (one tab: ``test_search.py``)."""
import asyncio

import pytest

from app import fetcher
from app.fetcher import _set_window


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
    asyncio.run(_set_window(_Page(context), "minimized"))
    assert context.calls[-1] == ("Browser.setWindowBounds", {"windowId": 7, "bounds": {"windowState": "minimized"}})


@pytest.mark.unit
def test_a_refusal_never_stops_the_reading():
    asyncio.run(_set_window(_Page(_Context(fails=True)), "minimized"))


class _Checked(_Page):
    """A page that shows a check until the owner passes it (``after`` looks)."""
    url = "https://www.example.com/x"

    def __init__(self, after):
        super().__init__(_Context())
        self.after, self.front = after, 0

    async def bring_to_front(self):
        self.front += 1

    async def wait_for_timeout(self, _ms):
        self.after -= 1

    async def content(self):
        return "<p>" + "word " * 200 if self.after <= 0 else "<p>captcha-delivery"

    def is_closed(self):
        return False


@pytest.mark.unit
def test_a_check_for_the_owner_shows_the_window_once_and_goes_back(monkeypatch):
    monkeypatch.setattr(fetcher, "_asked", {})
    page = _Checked(after=2)
    assert "word" in asyncio.run(fetcher._owner_check(page))
    states = [p["bounds"]["windowState"] for m, p in page.context.calls if m == "Browser.setWindowBounds"]
    assert states == ["normal", "minimized"] and page.front == 1
    again = _Checked(after=2)                       # the same site soon after: not in front again
    assert asyncio.run(fetcher._owner_check(again)) == "" and again.front == 0


@pytest.mark.unit
def test_nobody_answers_the_check(monkeypatch):
    monkeypatch.setattr(fetcher, "_asked", {})
    monkeypatch.setattr(fetcher, "OWNER_WAIT_SECONDS", 0.01)
    page = _Checked(after=10 ** 9)
    assert asyncio.run(fetcher._owner_check(page)) == ""
