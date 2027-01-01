"""Presence engine — signals → states → effects (SPEC docs/work/2026-10-10-assistant-presence).

No network: store, agenda window and Hermes are fakes.
"""
from __future__ import annotations

from datetime import timedelta

import pytest


@pytest.fixture
def engine():
    from services import presence as P

    calls: dict[str, list] = {"emit": [], "release": [], "drain": [], "catchup": []}
    window = {"open": False}

    def store(method, path, body=None, query=None, timeout=8):
        if method == "GET" and path == "api/presence-store":
            return {"signals": [], "snapshot": None}
        return {}

    eng = P.PresenceEngine(window_status=lambda key: {"active": window["open"]}, store=store,
                           emit=lambda event, payload: calls["emit"].append(payload["base"]))
    eng._release_held = lambda level: calls["release"].append(level)
    eng._drain_chat_queues = lambda: calls["drain"].append(True)
    eng._catch_up = lambda since: calls["catchup"].append(since)
    eng._async = lambda fn, *args: fn(*args)        # synchronous for tests
    eng.load()
    eng.window, eng.calls = window, calls
    return eng


def _idle(eng, minutes):
    from services import presence as P

    eng._signals["user.last_interaction"]["value"] = P._iso(P._now() - timedelta(minutes=minutes))
    eng._windows.clear()


@pytest.mark.unit
class TestPresence:
    def test_interaction_makes_awake_and_defers_background(self, engine):
        state = engine.ping("telegram", "chat")
        assert state["base"] == "awake"
        assert state["effects"]["work.heavy"] == "defer"
        assert state["last_interaction_client"] == "telegram"

    def test_idle_nap_deep_sleep_by_inactivity(self, engine):
        engine.ping("telegram")
        _idle(engine, 10)
        assert engine.view()["base"] == "idle"
        _idle(engine, 50)
        assert engine.view()["effects"]["work.heavy"] == "local"
        _idle(engine, 200)
        assert engine.view()["base"] == "deep_sleep"

    def test_night_window_gives_deep_sleep_but_chat_wakes_up(self, engine):
        engine.ping("webui", "ui")
        _idle(engine, 10)
        engine.window["open"] = True
        assert engine.view()["base"] == "deep_sleep"
        assert engine.ping("telegram")["base"] == "awake"

    def test_hybrid_overlay_busy_with_notice(self, engine):
        engine.ping("telegram")
        engine.activity_start("forge.task", label="Forge", load="heavy", resource="claude_quota")
        state = engine.view()
        assert state["label"] == "Sveglio · Occupato: Forge"
        assert "Forge" in state["effects"]["chat.notice"]
        engine.activity_stop("forge.task")
        assert engine.view()["overlays"] == []

    def test_overlay_is_most_restrictive(self, engine):
        engine.window["open"] = True
        engine.ping("telegram")
        _idle(engine, 300)
        engine.set_signal("resource.claude_quota_left", 5)
        state = engine.view()
        assert state["base"] == "deep_sleep" and state["effects"]["llm.claude"] == "save"
        assert state["effects"]["chat.style"] == "brief"

    def test_dnd_has_priority_and_ends(self, engine):
        engine.ping("telegram")
        assert engine.set_dnd(minutes=30)["base"] == "dnd"
        assert engine.view()["effects"]["notify.level"] == "urgent"
        assert engine.clear_dnd()["base"] == "awake"
        assert "all" in engine.calls["release"]

    def test_core_states_cannot_be_removed_and_new_states_work(self, engine, monkeypatch):
        from core import presence_settings as PS

        custom = {"awake": {"enabled": False}, "lunch": {
            "kind": "overlay", "priority": 45, "label": "Pranzo",
            "when": [[{"signal": "clock.hour", "op": ">=", "value": 0}]], "effects": {"work.heavy": "defer"}}}
        monkeypatch.setitem(PS.settings._effective, PS.STATES, custom)
        states = engine.states()
        assert "awake" in states and states["awake"]["enabled"] is True
        engine.ping("telegram")
        assert "Pranzo" in engine.view()["label"]

    def test_disabled_means_no_effects(self, engine, monkeypatch):
        from core import presence_settings as PS

        monkeypatch.setitem(PS.settings._effective, PS.ENABLED, False)
        state = engine.view()
        assert state["base"] == "awake" and state["effects"]["work.heavy"] == "allow"

    def test_derived_signals_are_read_only(self, engine):
        with pytest.raises(ValueError):
            engine.set_signal("user.idle_minutes", 3)

    def test_change_is_emitted_once(self, engine):
        engine.ping("telegram")
        before = list(engine.calls["emit"])
        engine.ping("telegram")
        assert engine.calls["emit"] == before


@pytest.mark.unit
def test_oracle_offline_overlay_queues_chat_and_drains_when_back(engine):
    engine.ping("telegram")
    engine.set_signal("oracle.offline", True)
    state = engine.view()
    assert [o["key"] for o in state["overlays"]] == ["oracle_offline"]
    assert state["overlays"][0]["icon"] == "hourglass" and state["overlays"][0]["tone"] == "warning"
    assert state["icon"] == "sun" and state["tone"] == "success"      # base awake: WebUI icon, Telegram keeps emoji
    assert state["effects"]["chat.reply"] == "queued" and state["effects"]["work.light"] == "defer"
    assert "appena possibile" in state["effects"]["chat.notice"]
    assert engine.calls["drain"] == []
    engine.clear_signal("oracle.offline")
    state = engine.view()
    assert state["effects"]["chat.reply"] == "live" and state["overlays"] == []
    assert engine.calls["drain"] == [True]
    assert len(engine.calls["catchup"]) == 1 and engine.calls["catchup"][0] is not None   # «Mentre non c'ero»


@pytest.mark.unit
def test_oracle_limited_overlay_brief_and_heavy_waits(engine):
    """v3 E: only fallback models → «Limitato», heavy work waits, chat stays live."""
    engine.ping("telegram")
    engine.set_signal("oracle.limited", True)
    state = engine.view()
    assert [o["key"] for o in state["overlays"]] == ["oracle_limited"]
    assert state["overlays"][0]["icon"] == "battery-low" and state["overlays"][0]["tone"] == "warning"
    assert state["effects"]["work.heavy"] == "defer" and state["effects"]["chat.style"] == "brief"
    assert state["effects"]["chat.reply"] == "live"
    engine.clear_signal("oracle.limited")
    assert engine.view()["overlays"] == []


@pytest.mark.unit
def test_the_owners_last_choice_wins(engine):
    """Bench 2026-12-22: with «Awake» picked by hand, «Do not disturb» answered ok and changed nothing."""
    engine.set_manual("awake", minutes=60)
    assert engine.set_dnd(minutes=5)["base"] == "dnd"
    assert engine.set_manual("awake", minutes=60)["base"] == "awake"
    assert engine.clear_manual()["base"] != "dnd"


@pytest.mark.unit
def test_a_message_left_in_the_queue_is_answered_without_a_change_of_state(engine):
    """The card was busy for less than a round of Argus: no «Unavailable», and the message stayed there (2027-01-01)."""
    waiting, can = {"items": [{"id": 1}]}, {"now": False}
    engine._store = lambda *a, **kw: waiting if a[1] == "api/chat-queue" else {}
    engine._can_answer = lambda: can["now"]
    engine.ping("webui")
    engine.answer_waiting()
    assert engine.calls["drain"] == []                   # nobody can answer yet
    can["now"] = True
    engine.answer_waiting()
    engine.answer_waiting()                              # the clients are at work: not called again at once
    assert engine.calls["drain"] == [True]
    engine._waiting_next = 0
    waiting["items"] = []
    engine.answer_waiting()
    assert engine.calls["drain"] == [True] and engine._waiting_tries == 0


@pytest.mark.unit
def test_do_not_disturb_says_its_end_on_the_owners_clock(engine):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from services import presence as P
    engine._tz = "Europe/Rome"
    state = engine.set_dnd(minutes=120)
    end = datetime.fromisoformat(state["dnd_until"])
    assert next(iter(state)) == "dnd_until" and end.utcoffset() == end.astimezone(ZoneInfo("Europe/Rome")).utcoffset()
    assert abs((end - P._now()).total_seconds() - 7200) < 5
    bare = (datetime.now(ZoneInfo("Europe/Rome")) + timedelta(hours=3)).replace(tzinfo=None, microsecond=0)
    said = datetime.fromisoformat(engine.set_dnd(until=bare.isoformat())["dnd_until"])
    assert said.replace(tzinfo=None) == bare             # a time without its zone is the owner's
