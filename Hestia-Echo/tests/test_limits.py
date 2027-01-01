"""The limits of the voice services: they belong to the service, are read from what it tells or counted here, and move to
the next one of the list. No network. Markers: unit, api"""
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_ROOT = Path(__file__).parents[1]
for _p in (str(_ROOT), str(_ROOT.parent / "Hestia-Shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.core import limits as lim  # noqa: E402
from app.core.voice_choice import VoiceChoice
from app.core.blocks import Blocks, ChainExhausted, key_env  # noqa: E402
from app.core.standards import _http_error  # noqa: E402

pytestmark = pytest.mark.unit

PROVIDERS = {"groq": {"type": "openai", "url": "https://api.groq.com/openai/v1"}, "eleven": {"type": "elevenlabs"},
             "other": {"type": "openai", "url": "https://voice.example.com/v1"},
             "home": {"type": "openai", "url": "http://192.168.1.20:8000/v1"}}
CHAINS = {"listen": {"direction": "listen", "steps": [{"provider": "groq", "model": "w"}, {"provider": "home", "model": "w"}]},
          "voice": {"direction": "voice", "steps": [{"provider": "eleven", "voice": "v"}, {"provider": "home", "voice": "v"}]}}


class Reply:
    def __init__(self, data, status=200):
        self.data, self.status_code, self.text, self.headers = data, status, str(data), {}

    def json(self):
        return self.data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


@pytest.fixture
def world(monkeypatch):
    values = {"echo.providers": PROVIDERS, "echo.chains": CHAINS}
    for name in ("groq", "eleven", "other"):
        monkeypatch.setenv(key_env(name), "k")
    monkeypatch.setattr(lim.requests, "get", lambda *a, **k: Reply({}, 401))
    rows: list[dict] = []
    blocks = Blocks(lambda k, d=None: values.get(k, d))
    blocks.limits = lim.Limits(blocks.get, lambda days: rows)
    return blocks, values, rows


def used(blocks, uc="x.listen", direction="listen"):
    return blocks.run(uc, direction, lambda p, s: p["name"])[0]


def test_requests_a_day_told_by_the_service(world):
    blocks, values, _ = world
    assert blocks.limits_of("groq")["windows"][0]["used"] is None and used(blocks) == "groq"
    values[lim.LIMITS_KEY] = {"groq": {"requests:w": 80}}
    head = {"x-ratelimit-limit-requests": "100", "x-ratelimit-remaining-requests": "21", "x-ratelimit-reset-requests": "2h3m"}
    blocks.limits.note_headers("groq", "w", head)
    assert used(blocks) == "groq"
    blocks.limits.note_headers("groq", "w", {**head, "x-ratelimit-remaining-requests": "20"})
    assert used(blocks) == "home"
    page = VoiceChoice(blocks, None, None, lambda: "it")
    step = next(r for r in page.rows() if r["id"] == "listen")["steps"][0]
    assert step["own_limit"] and step["exhausted_until"]


def test_the_day_that_starts_again_opens_the_service(world):
    blocks, values, _ = world
    values[lim.LIMITS_KEY] = {"groq": {"requests:w": 1}}
    blocks.limits.note_headers("groq", "w", {"x-ratelimit-limit-requests": "100", "x-ratelimit-remaining-requests": "0", "x-ratelimit-reset-requests": "1s"})
    assert used(blocks) == "home"
    blocks.limits._requests[("groq", "w")]["resets_at"] = time.time() - 1
    assert used(blocks) == "groq"


def test_credit_told_by_the_account_and_what_is_read_meanwhile(world, monkeypatch):
    blocks, values, _ = world
    calls = []
    monkeypatch.setattr(lim.requests, "get", lambda *a, **k: calls.append(a) or Reply(
        {"character_count": 7000, "character_limit": 10000, "next_character_count_reset_unix": time.time() + 9000}))
    row = blocks.limits_of("eleven")["windows"][0]
    assert (row["used"], row["max"], row["unit"]) == (7000, 10000, "characters")
    values[lim.LIMITS_KEY] = {"eleven": {"characters": 8000}}
    assert used(blocks, "x.voice", "voice") == "eleven"
    blocks.limits.note_use("eleven", chars=1000)
    assert used(blocks, "x.voice", "voice") == "home" and len(calls) == 1
    blocks.limits.forget("eleven")
    assert used(blocks, "x.voice", "voice") == "eleven" and len(calls) == 2


def test_a_key_that_may_not_read_the_credit_counts_here(world):
    blocks, values, rows = world
    now = datetime.now(timezone.utc)
    rows += [{"at": now.isoformat(), "provider": "eleven", "chars": 500, "ok": True},
             {"at": now.isoformat(), "provider": "eleven", "chars": 90, "ok": False},
             {"at": (now - timedelta(days=32)).isoformat(), "provider": "eleven", "chars": 900, "ok": True}]
    view = blocks.limits_of("eleven")
    assert view["windows"][0]["used"] == 500 and "User: read" in view["note"]
    values[lim.LIMITS_KEY] = {"eleven": {"characters": 600}}
    assert used(blocks, "x.voice", "voice") == "eleven"
    blocks.limits.note_use("eleven", chars=100)
    assert used(blocks, "x.voice", "voice") == "home"


def test_an_unread_archive_never_stops_a_voice(world):
    blocks, values, _ = world
    values[lim.LIMITS_KEY] = {"eleven": {"characters": 1}}

    def down(days):
        raise OSError("down")
    blocks.limits._usage = down
    assert used(blocks, "x.voice", "voice") == "eleven"


def test_an_engine_of_the_house_has_no_limit(world):
    blocks, *_ = world
    assert blocks.limits_of("home") == {} and blocks.limits_of("gone") == {}
    assert {w["id"] for w in blocks.limits_of("other")["windows"]} == {"minutes", "characters"}


def test_the_external_engine_respects_the_limit_too(world):
    blocks, values, _ = world
    values.update({"echo.mode": "external", "echo.external.provider": "groq", "echo.external.model": "w", lim.LIMITS_KEY: {"groq": {"requests:w": 1}}})
    blocks.limits.note_headers("groq", "w", {"x-ratelimit-limit-requests": "9", "x-ratelimit-remaining-requests": "5", "x-ratelimit-reset-requests": "1h"})
    assert used(blocks) == "home"
    values["echo.external.fallback"] = "none"
    with pytest.raises(ChainExhausted):
        used(blocks)


def test_what_can_be_written(world):
    blocks, values, _ = world
    values[lim.LIMITS_KEY] = {"groq": {"requests:w": 5}, "eleven": {"characters": 9}}
    change = blocks.limits.changed
    assert change("groq", {"requests:w": None}, {"requests:w"}) == {"eleven": {"characters": 9}}
    assert change("groq", {"requests:w": "7"}, {"requests:w"})["groq"] == {"requests:w": 7}
    for bad in ({"else": 3}, {"requests:w": "many"}, {"requests:w": -1}):
        with pytest.raises(ValueError):
            change("groq", bad, {"requests:w"})


def test_no_more_credit_is_a_quota_not_a_wrong_key():
    assert _http_error(Reply("{'status': 'quota_exceeded'}", 401), "speech").status_code == 429
    assert _http_error(Reply("{'status': 'invalid_api_key'}", 401), "speech").status_code == 401


@pytest.mark.parametrize("text,seconds", [("2m59.5s", 179.5), ("7.66s", 7.66), ("120ms", 0.12), ("1h2m", 3720), ("", 0)])
def test_times_of_the_headers(text, seconds):
    assert lim.seconds_of(text) == pytest.approx(seconds)


@pytest.mark.api
def test_the_door_of_the_page(world, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main
    blocks, values, _ = world
    monkeypatch.setattr(main, "blocks", blocks)
    monkeypatch.setattr(main.settings, "put", lambda k, v, **kw: values.update({k: v}) or True)
    client = TestClient(main.app)
    monkeypatch.setattr(main.settings, "took", lambda k, v: None)
    monkeypatch.setattr(main.choice, "blocks", blocks)
    monkeypatch.setattr(main.choice, "_store", main.settings.put)
    monkeypatch.setattr(main.choice, "_took", main.settings.took)
    url = "/api/voice/models/services/{0}/rules"
    assert client.put(url.format("groq"), json={"limits": {"requests:w": 50}}).json()["services"]
    assert client.get(url.format("groq")).json()["rules"]["windows"][0]["limit"] == 50
    assert client.put(url.format("groq"), json={"limits": {"other": 50}}).status_code == 422
    assert client.get(url.format("nobody")).status_code == 404
    assert client.get(url.format("home")).json()["rules"] == {}
