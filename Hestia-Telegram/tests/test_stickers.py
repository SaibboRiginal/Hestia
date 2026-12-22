"""The characters of the site as stickers (docs/work/2026-12-22-mascot-game §3.5). Markers: unit."""
from __future__ import annotations

import base64
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.unit
ORDER = [{"event": "chat.steer_taken", "data": {"ids": []}}, {"event": "mascot.stage", "data": {"who": "pet", "act": "sleep"}}]


@pytest.fixture
def world(monkeypatch):
    import telegram_bot.core as core_module
    from telegram_bot import catalog
    from telegram_bot.services import stickers
    asked = []

    def route(service, path, method="GET", **kw):
        asked.append((service, path, kw.get("query")))
        if path.endswith("/now"):
            return True, {"assistant": None, "pet": {"id": "builtin:cat_tabby"}}
        return True, {"mime": "image/webp", "data_b64": base64.b64encode(b"RIFFwebp").decode()}
    monkeypatch.setattr(core_module, "bot", MagicMock())
    monkeypatch.setattr(catalog, "route", route)
    monkeypatch.setattr(stickers, "_last", {})
    monkeypatch.setattr(stickers, "_who", (-stickers.LOOK_AGAIN_S, []))
    clock = [1000.0]
    monkeypatch.setattr(stickers.time, "monotonic", lambda: clock[0])
    return stickers, core_module.bot, asked, clock


def test_an_order_becomes_a_sticker_and_then_a_pause(world):
    stickers, bot, asked, clock = world
    assert stickers.stage(5) == {"who": ["pet"], "stickers": True}          # only who lives on the site
    assert stickers.stage(5) and len(asked) == 1                            # not read again at every message
    assert stickers.send(5, ORDER) is True
    chat, picture = bot.send_sticker.call_args[0]
    assert chat == 5 and picture.read() == b"RIFFwebp" and asked[-1][2] == {"who": "pet", "act": "sleep"}
    assert stickers.stage(5) is None and stickers.stage(6)                  # each chat its own pause
    clock[0] += 31 * 60
    assert stickers.stage(5)


def test_no_order_or_no_look_module_changes_nothing(world, monkeypatch):
    from telegram_bot import catalog
    stickers, bot, _, _ = world
    assert stickers.send(5, []) is False and stickers.send(5, ORDER[:1]) is False
    monkeypatch.setattr(catalog, "route", lambda *a, **k: (False, "down"))
    assert stickers.stage(5) is None and stickers.send(5, ORDER) is False
    bot.send_sticker.assert_not_called()
