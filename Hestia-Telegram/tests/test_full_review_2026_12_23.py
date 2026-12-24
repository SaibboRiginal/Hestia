"""Regressions of the full review of 2026-12-23 (dossier docs/work/2026-12-23-full-review): each test is one fault."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

import message_format as mf

pytestmark = pytest.mark.unit
CHAT = 12345


def _call(data):
    return MagicMock(data=data, id="cb", message=MagicMock(chat=MagicMock(id=CHAT), message_id=500), from_user=MagicMock(id=99999))


@pytest.fixture
def desk(monkeypatch):
    """One writing action waiting for «Confirm»; ``runs`` counts how often the module was called."""
    import telegram_bot.core as core
    from telegram_bot import actions, catalog, store
    from telegram_bot.menu import model
    core.bot = MagicMock()
    core.bot.send_message.return_value = MagicMock(message_id=500)
    tools = [catalog.Tool(name="finance_add", title="Add", writes=True, schema={"type": "object", "properties": {
        "amount": {"type": "number"}}, "required": ["amount"]}),
        catalog.Tool(name="mood_log", title="Mood", writes=True, schema={"type": "object", "properties": {
            "mood": {"type": "number"}}, "required": ["mood"]})]
    catalog.set_tools(tools)
    monkeypatch.setattr(model, "layout", lambda: {})
    actions.start(CHAT, "finance_add", preset={"amount": 2.5})
    yield actions, catalog, store, monkeypatch
    catalog.set_tools([])
    store.clear_flow(CHAT)


def test_a_double_tap_on_confirm_writes_once(desk):
    actions, catalog, store, mp = desk
    waiting, runs = store.get_flow(CHAT), []

    def run(tool, chat, args, timeout=30):
        runs.append(args)
        if len(runs) == 1:
            actions.handle_flow(_call("f:ok"))                       # the second tap, while the first one is working
            actions._run(CHAT, dict(waiting), tool)                  # or both had already read «waiting»
        return True, {}
    mp.setattr(catalog, "run", run)
    actions.handle_flow(_call("f:ok"))
    actions.handle_flow(_call("f:ok"))                               # and one more when it is done
    assert runs == [{"amount": 2.5}] and store.get_flow(CHAT)["mode"] == "done"


def test_a_late_result_leaves_the_action_opened_meanwhile(desk):
    actions, catalog, store, mp = desk
    mp.setattr(catalog, "run", lambda *a, **kw: (actions.start(CHAT, "mood_log"), (True, {}))[1])
    actions.handle_flow(_call("f:ok"))
    flow = store.get_flow(CHAT)
    assert flow["tool"] == "mood_log" and flow["mode"] == "ask"


def test_a_new_line_tag_becomes_a_new_line():
    """Telegram refuses the whole message for one <br>: it arrived without bold and with the lines joined."""
    assert mf.render_answer_html("<b>Uno</b><br>due<br/>tre") == "<b>Uno</b>\ndue\ntre"
    assert mf.build_delivery_messages("a<br>b", "HTML")[0] == ["a\nb"]


def test_a_bullet_star_is_not_an_italic():
    assert mf.format_for_telegram("* uno *due* tre") == "• uno <i>due</i> tre"
    assert mf._convert_markdown_in_html("* uno *due* <b>tre</b>") == "• uno <i>due</i> <b>tre</b>"


def test_code_stays_as_written():
    assert mf.format_for_telegram("usa `a*b*c` e **vai**") == "usa <code>a*b*c</code> e <b>vai</b>"
    assert mf.format_for_telegram("```\n- x *y*\n```") == "<pre>\n- x *y*\n</pre>"


def test_an_answer_whose_message_is_gone_arrives_as_a_new_one():
    import telegram_bot.core as core
    from telegram_bot.services.reply_renderer import ReplyRenderer
    core.bot = MagicMock()
    core.bot.edit_message_text.side_effect = RuntimeError("Bad Request: message to edit not found")
    core.bot.send_message.return_value = MagicMock(message_id=901)
    r = ReplyRenderer(CHAT, 5, {})
    r.on_final("Ecco la risposta")
    assert core.bot.send_message.call_args[0][1] == "Ecco la risposta" and r.answer_ids == [901]


def test_a_new_conversation_keeps_the_one_before(monkeypatch):
    from telegram_bot import catalog, core, local_actions
    asked = []
    monkeypatch.setattr(catalog, "route", lambda *a, **kw: asked.append(a) or (True, {}))
    monkeypatch.setattr(core, "reset_session", lambda chat: asked.append(("reset", chat)))
    local_actions._new_chat(CHAT, {})
    assert asked == [("reset", str(CHAT))]


def test_a_broken_sessions_file_is_never_seen_half_written(tmp_path):
    import session_store
    path = str(tmp_path / "s" / "state.json")
    first = session_store.get_session(path, "1")
    session_store.get_session(path, "2")
    assert session_store.get_session(path, "1") == first
    assert [p.name for p in (tmp_path / "s").iterdir()] == ["state.json"]
