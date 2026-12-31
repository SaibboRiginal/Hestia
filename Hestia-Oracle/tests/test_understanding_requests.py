"""Real requests answered wrong at the end of 2026 (dossier docs/work/2026-12-31-understanding-requests): the filter of an
earlier question kept for «the list», an empty search told as «it does not exist», raw results shown to the owner."""
from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from core.agent_loop import ToolDefinition, result_limits, run_agent_loop
from core.services import prompt_config, stream_emitter

pytestmark = pytest.mark.unit


def test_a_filtered_result_says_it_is_not_everything():
    note = result_limits("scout_search", False, {"must": ["balcony"], "limit": 50}, {"count": 1, "text": "…"})
    assert "balcony" in note and "not everything" in note and "limit" not in note


def test_nothing_found_does_not_prove_that_it_does_not_exist():
    for result in ({"items": []}, {"count": 0}, []):
        note = result_limits("settings_search", False, {"query": "tunnel"}, result)
        assert "does not prove" in note and "tunnel" in note


def test_no_note_where_it_says_nothing():
    assert result_limits("scout_search", False, {"limit": 10}, {"items": [1, 2]}) == ""      # no filter: it is everything
    assert result_limits("finance_add", True, {"amount": 3}, {"items": []}) == ""           # a write
    assert result_limits("away_status", False, {}, {"on": True, "url": "https://x"}) == ""     # not a list
    assert result_limits("module_manual", False, {"module": "scout"}, {"tools": []}) == ""


def _ask(*answers):
    left = list(answers)
    seen = []

    def ask(prompt, *a, **k):
        seen.append(prompt)
        return left.pop(0)
    return ask, seen


def test_the_model_reads_the_note_and_the_owner_a_name():
    ask, seen = _ask('<tool_call>{"name": "scout_search", "params": {"must": ["balcony"]}}</tool_call>', "Una casa.")
    frames = []
    tool = ToolDefinition(name="scout_search", description="d", parameters={}, title="Search houses",
                          handler=MagicMock(return_value=(True, {"count": 1, "items": [{"title": "Casa"}]})))
    run_agent_loop(user_message="quali hanno il balcone?", history_text="", preference_facts=[], tools=[tool],
                   ask_fn=ask, on_thinking=lambda line: frames.append(json.loads(line)))
    assert "not everything" in str(seen[-1])
    titles = {f.get("title") for f in frames if f.get("tool")}
    assert titles == {"Cerca case"}


def test_what_was_done_is_told_without_the_raw_answer():
    raw = '{"status": "ok", "id": "7f3a", "count": 1}'
    items = stream_emitter.changes_from_log([
        {"tool": "create_event", "title": "Create event", "ok": True, "writes": True, "params": {"title": "Dentista"}, "result_preview": raw},
        {"tool": "settings_propose", "ok": True, "writes": True, "params": {"value": {"a": 1}}, "result_preview": raw}])
    assert items[0]["detail"] == "Dentista" and items[1]["detail"] == ""
    assert not any("{" in i["title"] + i["detail"] or "_" in i["title"] for i in items)


def test_the_rules_of_the_tools_cover_these_mistakes():
    text = prompt_config.prompt("agent_loop_system_preamble", tools_json="[]").lower()
    for words in ("latest message", "not the same as not existing", "exactly"):
        assert words in text, words
