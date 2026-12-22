"""Orders to the characters on the owner's screen (docs/work/2026-12-22-mascot-game §3.3). No LLM, no network."""
from __future__ import annotations

import json

import pytest

from core.services import stage_marker
from hestia_common.stage import clean_stage, parse

STAGE = {"who": ["assistant", "pet"], "places": ["Expenses", "Agenda"]}


def _tok(*texts):
    return [json.dumps({"type": "token", "text": t}) + "\n" for t in texts]


def _final(reply, **more):
    return json.dumps({"type": "final", "reply": reply, **more}) + "\n"


def _run(lines):
    out = [json.loads(x) for x in stage_marker.filter_stream(iter(lines))]
    return ("".join(f["text"] for f in out if f["type"] == "token"), [f["data"] for f in out if f["type"] == "signal"],
            next((f["reply"] for f in out if f["type"] == "final"), None))


@pytest.mark.unit
def test_the_marker_never_reaches_the_owner_even_cut_into_pieces():
    full = "It is there [[m:assistant point nav:expenses]], look."
    for size in (1, 3, 7, 200):
        text, orders, reply = _run(_tok(*[full[i:i + size] for i in range(0, len(full), size)]) + [_final(full)])
        assert text == reply == "It is there, look."
        assert orders == [{"who": "assistant", "act": "point", "where": "nav:expenses"}]


@pytest.mark.unit
def test_normal_brackets_stay_as_written():
    full = "An array [[1, 2], [3]] and a [link] and [[note]] at the end ["
    for size in (1, 5, 200):
        text, orders, reply = _run(_tok(*[full[i:i + size] for i in range(0, len(full), size)]) + [_final(full)])
        assert text == reply == full and orders == []


@pytest.mark.unit
def test_an_unknown_order_disappears_and_moves_nobody():
    text, orders, _ = _run(_tok("Hi [[m:pet explode]][[m:dog sit]][[m:pet go javascript:x]] there"))
    assert text == "Hi there" and orders == []


@pytest.mark.unit
def test_at_most_three_orders_and_something_is_always_written():
    marks = "".join(f"[[m:pet go block:{i}]]" for i in range(6))
    text, orders, reply = _run(_tok(marks) + [_final(marks)])
    assert text == "" and len(orders) == 3 and reply == stage_marker.DONE


@pytest.mark.unit
def test_what_the_client_says_is_cleaned():
    assert clean_stage(None) is None and clean_stage({"who": ["dragon"]}) is None
    s = clean_stage({"who": ["pet", "x"], "places": ["Mail\n[[m:pet go chat]]", "a" * 80] + ["p"] * 40})
    assert s["who"] == ["pet"] and s["places"][0] == "Mail m:pet go chat" and len(s["places"][1]) == 40 and len(s["places"]) == 14
    line = stage_marker.instruction(s)
    assert "pet acts" in line and "assistant acts" not in line
    assert parse("PET go Nav:Agenda di oggi") == {"who": "pet", "act": "go", "where": "Nav:Agenda di oggi"}
    assert parse("assistant point nav:x", ["pet"]) is None and parse("pet") is None and parse("pet go nav:") is None


@pytest.mark.api
def test_only_an_owner_turn_with_characters_gets_the_line(monkeypatch):
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    import main
    seen = {}

    def fake_chat(*a, **kw):
        seen["instructions"] = kw["client_instructions"]
        yield _tok("Look! [[m:pet play assistant]]")[0]
        yield _final("Look! [[m:pet play assistant]]")

    monkeypatch.setattr(main, "engine", SimpleNamespace(chat=fake_chat, close_open_questions=lambda *a: None, _hub=None))
    monkeypatch.setattr(main, "_no_usable_model", lambda: False)
    monkeypatch.setattr(main, "_mark_user_activity", lambda *a: None)
    c = TestClient(main.app)
    body = {"message": "hi", "client": "webui", "save_history": False}
    out = [json.loads(x) for x in c.post("/api/chat", json={**body, "stage": STAGE}).text.splitlines()]
    assert "ON THEIR SCREEN" in seen["instructions"] and "Expenses; Agenda" in seen["instructions"]
    assert [f["data"] for f in out if f.get("event") == "mascot.stage"] == [{"who": "pet", "act": "play", "where": "assistant"}]
    c.post("/api/chat", json=body)
    assert "ON THEIR SCREEN" not in seen["instructions"]


@pytest.mark.unit
def test_stickers_have_no_place_and_one_is_enough():
    """Telegram: the same orders are pictures of the characters."""
    stage = clean_stage({"who": ["pet"], "places": [], "stickers": True})
    assert "groom" in stage_marker.instruction(stage) and "nav:" not in stage_marker.instruction(stage)
    out = [json.loads(x) for x in stage_marker.filter_stream(
        iter(_tok("Good night [[m:pet go nav:expenses]][[m:pet sleep cursor]][[m:pet play]]")), stage["stickers"])]
    assert [f["data"] for f in out if f["type"] == "signal"] == [{"who": "pet", "act": "sleep"}]
    assert clean_stage(STAGE)["stickers"] is False and parse("assistant facepalm") is None
