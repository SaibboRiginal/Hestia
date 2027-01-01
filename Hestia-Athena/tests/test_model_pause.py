"""Automatic work does not use up the models (dossier docs/work/2026-12-31-automatic-work-and-models)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from core.schemas import ObservationSnapshot
from core.situation import Situation, facts
from hestia_common.model_pause import ModelPause

pytestmark = pytest.mark.unit


def _runtime(answers, observations):
    from core.runtime import AthenaRuntime
    rt = AthenaRuntime()
    rt.strategist = MagicMock(enabled=True)
    rt.strategist.reason.side_effect = answers
    rt._observe = MagicMock(side_effect=observations)
    rt.presence = MagicMock()
    rt.presence.context_line.return_value = ""
    rt._store_thinking_record = MagicMock()
    return rt


def _rounds(rt, n):
    with patch.object(rt, "_heavy_allowed", return_value=False), \
            patch.object(rt, "_window_open", side_effect=lambda key, _f: key == "athena.thinking"):
        for _ in range(n):
            rt._run_once()


def _seen(**kw):
    return ObservationSnapshot(**kw)


def test_the_pause_doubles_up_to_its_top_and_an_answer_ends_it():
    pause = ModelPause("x", first=600, most=7200)
    assert [pause.failed() for _ in range(6)] == [600, 1200, 2400, 4800, 7200, 7200]
    assert 7190 < pause.waiting() <= 7200
    pause.answered()
    assert pause.waiting() == 0 and pause.failed() == 600


def test_the_same_situation_asks_a_model_once():
    a = _seen(recent_errors=["scout: 3 errors (e.g. event=page_failed id=1)"])
    b = _seen(recent_errors=["scout: 9 errors (e.g. event=page_failed id=77)"])
    rt = _runtime([[], []], [a, b, _seen(), a, _seen(unhealthy_services=["iris"])])
    _rounds(rt, 5)
    assert rt.strategist.reason.call_count == 2         # the first look, then the module that fell
    assert rt._store_thinking_record.call_count == 2    # a round with nothing new writes nothing


def test_a_new_day_thinks_again_and_a_restart_remembers():
    s = Situation()
    now = facts(_seen(unhealthy_services=["iris"]))
    s.thought(now, "2026-12-31")
    again = Situation()
    again.take_kept(s.kept())
    assert not again.news(now, "2026-12-31") and not again.news(set(), "2026-12-31")
    assert again.news(now, "2027-01-01")


def test_no_model_means_a_pause_and_the_situation_stays_to_be_thought():
    rt = _runtime([None, []], [_seen()] * 2)
    _rounds(rt, 4)
    assert rt.strategist.reason.call_count == 1 and rt._thinking_pause.waiting() > 590
    rt._thinking_pause._until = 0
    _rounds(rt, 1)
    assert rt.strategist.reason.call_count == 2 and rt._thinking_pause.waiting() == 0


def test_think_now_never_waits():
    rt = _runtime([None, []], [_seen()] * 2)
    _rounds(rt, 1)
    rt._thinking_cycle("manual", "t")
    assert rt.strategist.reason.call_count == 2 and rt._thinking_pause.waiting() == 0


def test_reflection_without_a_model_is_not_repeated_at_every_round():
    rt = _runtime([], [])
    rt._life_cycle = MagicMock(return_value={"error": "model not available"})
    with patch.object(rt, "_heavy_allowed", return_value=False), \
            patch.object(rt, "_window_open", side_effect=lambda key, _f: key == "athena.reflection"):
        rt._run_once()
        rt._run_once()
    assert rt._life_cycle.call_count == 1 and not rt._reflection_ran_today


def test_no_model_is_not_an_error_to_think_about():
    from core.observer import Observer
    ob = Observer("http://hub/api")
    ob._route_get = MagicMock(return_value={"events": [
        {"service": "oracle", "message": "event=llm_chain_exhausted use_case=athena.strategy"}]})
    assert ob.observe_recent_errors() == []


def test_the_memory_sends_its_wait_to_the_hub():
    from core.consolidator import MemoryConsolidator
    with patch("core.consolidator.requests.post") as post:
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"status_code": 200, "payload": {"response": '{"facts": []}'}}
        assert MemoryConsolidator("http://hub/api")._analyze_with_oracle("s", [], []) == {"facts": []}
    assert post.call_args.kwargs["json"]["timeout_seconds"] >= 60
    assert post.call_args.kwargs["json"]["body"]["use_case"] == "athena.strategy"
