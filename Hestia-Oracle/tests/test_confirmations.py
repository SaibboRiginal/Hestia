"""When a change asked in chat waits for the owner's tap (docs/work/2026-12-23-ask-before-deleting)."""
from types import SimpleNamespace

import pytest

from core.services import confirmations as c, oracle_settings as o

USER = {"level": "user"}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    c._chats.clear()
    c._waiting.clear()
    monkeypatch.setitem(o.settings._effective, o.APPROVAL_MODE, "auto")
    monkeypatch.setitem(o.settings._effective, o.APPROVAL_TTL, 600)


def tool(name, calls, description="Does it.", writes=True, props=("id",), ok=True):
    def run(**kw):
        calls.append((name, kw))
        return ok, {"done": True}
    return SimpleNamespace(name=name, title=name, description=description, writes=writes, service="chronos", handler=run,
                           parameters={"type": "object", "properties": {p: {"type": "string"} for p in props}})


def gated(session="s", origin=USER, **kw):
    calls = []
    t = tool(calls=calls, **kw)
    c.gate([t], session, origin)
    return t, calls


@pytest.mark.unit
def test_deleting_waits_for_the_yes_and_then_runs_without_the_card_text():
    t, calls = gated(name="calendar_delete_event")
    assert c.ARG in t.parameters["properties"]
    ok, out = t.handler(id="7", confirm_text="Dentist, 4 January")
    assert ok and out["waiting_confirmation"] and not calls
    qid = out["confirm"]["question_id"]
    card = c.card(qid)
    assert "Dentist, 4 January" in card["prompt"] and [x["value"] for x in card["options"]] == ["yes", "chat", "no"]
    assert c.answer(qid, "yes")["ok"] and calls == [("calendar_delete_event", {"id": "7"})]
    assert c.answer(qid, "yes")["expired"] and len(calls) == 1          # a second tap does nothing


@pytest.mark.unit
def test_no_drops_it_and_for_this_chat_stops_asking_only_there():
    t, calls = gated(name="food_meal_delete")
    assert c.answer(t.handler(id="1")[1]["confirm"]["question_id"], "no") ["approved"] is False and not calls
    c.answer(t.handler(id="1")[1]["confirm"]["question_id"], "chat")
    assert len(calls) == 1
    t, calls = gated(name="food_meal_delete")
    t.handler(id="2")
    assert calls                                                       # same chat: at once
    t, calls = gated(name="food_meal_delete", session="other")
    t.handler(id="3")
    assert not calls


@pytest.mark.unit
def test_automatic_mode_adds_and_changes_at_once_manual_asks():
    t, calls = gated(name="calendar_add")
    t.handler(id="1")
    assert calls
    o.settings._effective[o.APPROVAL_MODE] = "manual"
    t, calls = gated(name="calendar_add")
    out = t.handler(id="1")[1]
    assert not calls and [x["value"] for x in c.card(out["confirm"]["question_id"])["options"]] == ["yes", "no"]
    t.handler()                                                        # no values: it only reads
    assert calls


@pytest.mark.unit
@pytest.mark.parametrize("text,asks", [
    ("cancella le cene di ieri, fallo in automatico", False), ("elimina pure senza chiedere", False),
    ("delete it without asking", False), ("cancella la cena di ieri", True), ("non fare in automatico, cancella solo questo", True),
    ("metti la bolletta in automatico tra le scadenze", True)])
def test_the_owner_s_words_choose_for_the_chat(text, asks):
    c.note_words("s", text)
    t, calls = gated(name="food_meal_delete")
    t.handler(id="1")
    assert bool(calls) is not asks


@pytest.mark.unit
def test_ask_me_first_brings_the_questions_back():
    c.note_words("s", "senza chiedere")
    c.note_words("s", "da adesso chiedimi sempre")
    t, calls = gated(name="calendar_add")
    t.handler(id="1")
    assert not calls


@pytest.mark.unit
def test_one_card_for_the_whole_turn_and_typed_answers():
    calls = []
    tools = [tool("food_meal_delete", calls), tool("mood_delete", calls)]
    c.gate(tools, "s", USER)
    ids = {t.handler(id="1", confirm_text=t.name)[1]["confirm"]["question_id"] for t in tools}
    assert len(ids) == 1 and c.card(ids.pop())["prompt"].count("\n") == 1
    assert c.typed("other", "sì") is None and c.typed("s", "sì ma prima dimmi che ore sono") is None
    assert c.typed("s", "Sì!")["approved"] and len(calls) == 2
    assert c.typed("s", "sì") is None                                  # nothing waits any more: a normal message


@pytest.mark.unit
def test_too_late_a_failure_and_the_tools_left_alone():
    t, calls = gated(name="mood_delete", ok=False)
    qid = t.handler(id="1", confirm_text="Monday")[1]["confirm"]["question_id"]
    out = c.answer(qid, "yes")
    assert not out["ok"] and "Monday" in out["message"]
    qid = t.handler(id="1")[1]["confirm"]["question_id"]
    c._waiting[qid]["expires"] = 0
    assert c.answer(qid, "yes")["expired"] and len(calls) == 1
    for name in ("agenda_assistant_cancel", "fitness_cancel_activity"):     # «cancel for good» is deleting
        t, calls = gated(name=name)
        assert "confirm" in t.handler(id="1")[1] and not calls
    for kw in ({"name": "x_delete", "description": "Sends a confirmation."},
               {"name": "mood_delete", "origin": {"level": "routine"}}, {"name": "x_delete", "writes": False}):
        t, calls = gated(**kw)
        t.handler(id="1")
        assert calls


@pytest.mark.unit
def test_a_tool_that_asks_elsewhere_asks_here_on_the_same_card():
    """«Butta la camicia», «sì»: the module sent a notification, the yes in the chat did nothing (2026-12-24)."""
    t, calls = gated(name="wardrobe_delete", props=("piece", "confirmed"))
    assert "confirmed" not in t.parameters["properties"] and t.asks_owner
    t.handler(piece="shirt", confirm_text="Blue shirt")
    assert not calls and c.typed("s", "sì")["approved"]
    assert calls == [("wardrobe_delete", {"piece": "shirt", "confirmed": True})]


@pytest.mark.unit
def test_a_yes_given_later_to_something_else_deletes_nothing():
    t, calls = gated(name="mood_delete")
    qid = t.handler(id="1")[1]["confirm"]["question_id"]
    c.note_words("s", "che tempo fa domani?")
    assert c.typed("s", "sì") is None and not calls
    assert c.answer(qid, "yes")["ok"] and calls                        # the card itself still works
