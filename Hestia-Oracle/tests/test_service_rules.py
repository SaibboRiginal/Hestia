"""The owner's rules for each service (dossier 2026-12-31-service-limits): limits, a graphics card held by another
program, background work that waits, the question in the chat. No program and no service is known by name."""
from __future__ import annotations

import json
import threading
import time

import pytest

from core.services import llm_bus, llm_chains, llm_limits, llm_providers, model_choice, oracle_settings, service_rules as sr

pytestmark = pytest.mark.unit

HOME, SUB, FREE, PAID = "home", "sub", "gemini", "paid"
CARD = {"known": True, "total_mb": 16000, "free_mb": 0, "engine_found": True, "addresses": ["10.0.0.5"],
        "programs": [{"name": "Engine", "mb": 9000, "engine": True}, {"name": "A Great Game", "mb": 6000, "engine": False}]}


@pytest.fixture(autouse=True)
def house(monkeypatch):
    """Four services, one list; settings in memory, no Hub."""
    saved = {oracle_settings.PROVIDERS_KEY: {
        HOME: {"type": "openai", "label": "My engine", "url": "http://10.0.0.5:47832/v1"}, SUB: {"type": "claude_cli", "label": "Sub"},
        FREE: {"type": "gemini", "label": "Free one"}, PAID: {"type": "openai", "label": "Paid one", "url": "https://api.example.com/v1"}},
        oracle_settings.CHAINS_KEY: {}}
    real = oracle_settings.settings.get
    monkeypatch.setattr(oracle_settings.settings, "get", lambda k, *a: saved[k] if k in saved else real(k, *a))
    monkeypatch.setattr(model_choice, "_put", lambda k, v: saved.__setitem__(k, v))
    monkeypatch.setattr(llm_providers, "available", lambda *a: (True, "ok"))
    monkeypatch.setattr(model_choice, "state", lambda *a: (True, ""))
    monkeypatch.setattr(llm_chains, "_registry_usecases", lambda: [])
    monkeypatch.setattr(llm_limits, "_ensure_loaded", lambda: None)
    monkeypatch.setattr(llm_limits, "save", lambda *a: None)
    monkeypatch.setattr(sr, "_seed", lambda: None)
    for store in (sr._claude, sr._groq, sr._calls, sr._spent, sr._unpriced, sr._cards, sr._forced, sr._told_to_wait):
        store.clear()
    llm_chains.clear_exhausted()
    monkeypatch.setattr(sr, "_card_now", {}, raising=False)
    monkeypatch.setattr(sr, "card", lambda s: sr._card_now if s == HOME else {})

    def lists(*names):
        saved[oracle_settings.CHAINS_KEY] = {c: {"label": c, "set": True, "steps": [{"provider": n, "model": "m"} for n in names]}
                                             for c in ("chat", "fast", "embedding")}
    lists(HOME, FREE)
    return lists


def _who(uc="oracle.general"):
    return [s["provider"] for _, s in llm_chains.usable(uc)]


def _claude(five, week=0.1, resets=3600):
    at = time.time() + resets
    return json.dumps([{"type": "system"}, {"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": {
        "five_hour": {"utilization": five, "resetsAt": at}, "seven_day": {"utilization": week, "resetsAt": at}}}},
        {"type": "result", "result": "hello", "is_error": False}])


def test_the_subscription_stops_at_the_owners_percent_and_comes_back(house):
    from agents.providers.claude_cli import closing
    house(SUB, FREE)
    assert closing(_claude(0.61))["result"] == "hello"
    assert _who() == [SUB, FREE]
    sr.save(SUB, {"five_hour": 60})
    assert _who() == [FREE]
    assert sr.paused(SUB, ["m"])["kind"] == "limit"
    closing(_claude(0.61, resets=-5))            # its window ended meanwhile
    assert _who() == [SUB, FREE]


def test_a_stream_says_it_too():
    sr.note_claude("\n".join(json.dumps(x) for x in json.loads(_claude(0.2, 0.9))))
    assert [round(w["used"]) for w in sr.windows(SUB)] == [20, 90]


def test_requests_of_the_day_are_counted_per_model():
    sr.save(FREE, {"day:m": 2})
    for _ in range(2):
        assert FREE in _who()
        sr.note_row({"provider": FREE, "model": "m"})
    assert FREE not in _who()
    sr.save(FREE, {"day:m": None})
    assert FREE in _who()


def test_the_money_of_the_month_and_a_price_that_is_not_known(house):
    house(PAID, FREE)
    sr.save(PAID, {"month": 1.5})
    sr.note_row({"provider": PAID, "model": "m", "cost_usd": 1.4})
    assert PAID in _who()
    sr.note_row({"provider": PAID, "model": "x", "cost_kind": "unknown"})
    assert "x" in sr.view(PAID)["note"]
    sr.note_row({"provider": PAID, "model": "m", "cost_usd": 0.2})
    assert PAID not in _who()


def test_only_limits_that_exist_can_be_set():
    for name, limits in ((SUB, {"month": 3}), (SUB, {"week": 140}), (HOME, {"week": 10}), (FREE, {"day:m": "many"})):
        with pytest.raises(model_choice.ChoiceError):
            sr.save(name, limits)
    with pytest.raises(model_choice.ChoiceError):
        sr.save(HOME, busy="sometimes")


def test_a_card_held_by_another_program(monkeypatch):
    sr._card_now = CARD
    assert sr.taken_by(HOME) == "A Great Game" and _who() == [FREE]
    assert _who("oracle.embedding") == [HOME, FREE]            # the vectors of the memory fit anyway
    sr.save(HOME, busy="wait")
    assert _who() == []                                         # the list ends there
    sr.save(HOME, busy="force")
    assert _who() == [FREE]                                     # work on its own never forces…
    with llm_bus.priority(llm_bus.CHAT):
        assert _who() == [HOME, FREE] and sr.patient(HOME)      # …the owner may
    sr._card_now = {**CARD, "programs": [CARD["programs"][0], {"name": "Desktop", "mb": 900, "engine": False}]}
    assert not sr.taken_by(HOME)
    sr._card_now = {**CARD, "engine_found": False}
    assert not sr.taken_by(HOME)                                # nobody is accused when the engine is not recognised


def test_background_work_waits_for_the_card(house, monkeypatch):
    house(HOME)
    sr._card_now = CARD
    real = time.sleep
    monkeypatch.setattr(llm_chains.time, "sleep", lambda s: real(0.02))
    threading.Timer(0.2, lambda: setattr(sr, "_card_now", {})).start()
    t0 = time.monotonic()
    llm_chains.wait_card("oracle.general")
    assert 0.1 < time.monotonic() - t0 < 3 and _who() == [HOME]
    sr._card_now = CARD
    with llm_bus.deadline(time.time() + 2.2):                   # it gives up with its caller
        llm_chains.wait_card("oracle.general")
    assert _who() == []
    with llm_bus.priority(llm_bus.CHAT):                        # the owner is never kept waiting in silence
        t0 = time.monotonic()
        llm_chains.wait_card("oracle.general")
        assert time.monotonic() - t0 < 0.1


def test_the_question_names_what_is_true_now():
    sr._card_now = CARD
    llm_chains.mark_exhausted(FREE, "m", RuntimeError("quota"))
    with llm_bus.priority(llm_bus.CHAT):
        ask = sr.question("oracle.general")
        assert "A Great Game" in ask["prompt"] and "My engine" in ask["prompt"] and ask["service"] == HOME
        assert "My engine" in ask["options"][0]["label"]
        sr.force(HOME)
        assert _who() == [HOME] and sr.question("oracle.general") is None
    assert _who() == []                                         # forced for him only


def test_what_the_provider_refuses_cannot_be_forced(house):
    house(FREE)
    llm_chains.mark_exhausted(FREE, "m", RuntimeError("quota"))
    with llm_bus.priority(llm_bus.CHAT):
        assert sr.question("oracle.general") is None
    assert sr.paused(FREE, ["m"])["kind"] == "quota"


def test_as_soon_as_it_is_free_is_not_asked_twice():
    sr.wait_in("s1")
    assert sr.asked_to_wait("s1") and not sr.asked_to_wait("s1") and not sr.asked_to_wait("s2")


def test_a_computer_with_the_same_address():
    assert sr._same_computer("10.0.0.5", ["10.0.0.5", "pc"]) and not sr._same_computer("10.0.0.9", ["10.0.0.5"])


def test_headers_of_the_day(monkeypatch):
    monkeypatch.setattr(llm_providers, "url", lambda n: "https://api.groq.com/openai/v1")
    sr.note_headers(PAID, "m", {"x-ratelimit-limit-requests": "1000", "x-ratelimit-remaining-requests": "990", "x-ratelimit-reset-requests": "2m59.5s"})
    assert sr._groq[(PAID, "m")]["left"] == 990 and sr._seconds("2m59.5s") == 179.5


def test_a_service_is_known_by_its_whole_domain():
    assert sr._is_host("https://api.groq.com/openai/v1", "groq.com")
    assert sr._is_host("https://groq.com", "groq.com")
    assert not sr._is_host("https://my-groq.com/v1", "groq.com")
    assert not sr._is_host("https://groq.com.example.org/v1", "groq.com")
