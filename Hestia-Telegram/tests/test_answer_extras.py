"""Components, origin label and undo buttons under an answer (docs/work/2026-10-24-whole-cindy-brainstorm)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture
def bot():
    import telegram_bot.core as core
    core.ALLOWED_USER_ID = "99999"
    core.bot = MagicMock()
    core.bot.send_message.return_value = MagicMock(message_id=500)
    return core.bot


def _renderer():
    from telegram_bot.services.reply_renderer import ReplyRenderer
    return ReplyRenderer(12345, 50, {})


@pytest.mark.unit
def test_components_become_text_and_buttons(bot):
    r = _renderer()
    r.on_final("Ecco\n```hestia-ui\n{\"c\":\"stat\",\"label\":\"Speso\",\"value\":\"12 €\"}\n"
               "{\"c\":\"button\",\"label\":\"Dettagli\",\"send\":\"mostra dettagli\"}\n```",
               {"level": "routine", "label": "Da una tua routine"})
    shown = bot.edit_message_text.call_args[0][0]
    assert "Speso: 12 €" in shown and "hestia-ui" not in shown and "Da una tua routine" in shown
    assert r.buttons[0]["send"] == "mostra dettagli"


@pytest.mark.unit
def test_owner_turn_has_no_origin_label(bot):
    r = _renderer()
    r.on_final("ciao", {"level": "user", "label": "Tu"})
    assert r.origin_label == ""


@pytest.mark.unit
def test_changes_get_an_undo_tool_button(bot):
    from telegram_bot import actions, store
    from telegram_bot.services import answer_extras
    text, markup = answer_extras.changes_view({"items": [
        {"tool": "finance_add", "title": "Registra spesa", "detail": "12 € bar",
         "undo": {"tool": "finance_delete", "args": {"id": "t1"}, "label": "Annulla"}},
        {"tool": "note_add", "title": "Nota"}]})
    assert "Registra spesa" in text and "Nota" in text
    buttons = [b for row in markup.keyboard for b in row]
    assert len(buttons) == 1
    _, tool_id, values_id = buttons[0].callback_data.split(":")
    assert store.resolve(tool_id) == "finance_delete"
    assert actions._values_of(values_id) == {"id": "t1"}


@pytest.mark.unit
def test_nothing_to_undo_means_no_keyboard(bot):
    from telegram_bot.services import answer_extras
    _, markup = answer_extras.changes_view({"items": [{"tool": "x", "title": "X"}]})
    assert markup is None


@pytest.mark.unit
def test_component_button_sends_its_text_to_the_chat(bot):
    from telegram_bot.services import answer_extras
    answer_extras.send_buttons(12345, [{"label": "Dettagli", "send": "mostra dettagli"}])
    data = bot.send_message.call_args.kwargs["reply_markup"].keyboard[0][0].callback_data
    assert answer_extras.is_callback(data)
    call = MagicMock(data=data, id="cb", message=MagicMock(chat=MagicMock(id=12345)))
    with patch("telegram_bot.services.chat_service.chat_from_text") as chat:
        answer_extras.handle_callback(call)
    chat.assert_called_once_with(12345, "mostra dettagli")


@pytest.mark.unit
def test_tools_alone_are_not_called_reasoning(bot):
    """Regression (docs/work/2026-11-11-empty-reasoning): a trace with tool calls only read «Ragionamento · 0 passi»."""
    r = _renderer()
    r.on_thinking({"action": "reasoning", "content": "  \n "})
    r.on_thinking({"action": "tool_call", "tool": "weather_today"})
    r.on_thinking({"action": "tool_result", "tool": "weather_today", "metadata": {"ok": True}})
    block = r._reasoning_block()
    assert "Ragionamento" not in block and "0 passi" not in block
    assert "<b>Strumenti usati</b> · 1" in block


@pytest.mark.unit
def test_real_reasoning_keeps_its_title(bot):
    r = _renderer()
    r.on_thinking({"action": "reasoning", "content": "Serve il meteo."})
    r.on_thinking({"action": "tool_call", "tool": "weather_today"})
    assert "<b>Ragionamento</b> · 1 passo · 1 strumento" in r._reasoning_block()


@pytest.mark.unit
def test_no_steps_no_block(bot):
    r = _renderer()
    r.on_thinking({"action": "reasoning", "content": ""})
    assert r._reasoning_block() == ""


@pytest.mark.unit
def test_a_line_says_when_another_model_answers(bot):
    from telegram_bot.services import reply_renderer
    reply_renderer._last_model.clear()
    shown = lambda: bot.edit_message_text.call_args[0][0]  # noqa: E731
    _renderer().on_final("uno", None, "qwen3:14b")
    assert "qwen3" not in shown()                       # the first answer: nothing changed
    _renderer().on_final("due", None, "qwen3:14b")
    assert "qwen3" not in shown()
    _renderer().on_final("tre", None, "gemini-2.5-flash")
    assert "gemini-2.5-flash" in shown() and shown().index("gemini") < shown().index("tre")
    _renderer().on_final("quattro", None, "")           # model not told: no line, the last one stays
    assert "〜" not in shown()
    _renderer().on_final("cinque", None, "gemini-2.5-flash")
    assert "〜" not in shown()


@pytest.mark.unit
def test_module_agent_frames_become_status_and_steps(bot):
    """Oracle operating mode «agents»: an agent at work shows one status line and a step each (modules-as-agents)."""
    r = _renderer()
    r.on_agent({"type": "agent", "event": "start", "agent_id": "a1", "module": "plutus", "label": "Expenses",
                "task": "spese di novembre"})
    assert "Expenses" in r.status_text or "Spese" in r.status_text
    r.on_agent({"type": "agent", "event": "tool", "agent_id": "a1", "module": "plutus", "tool": "finance_search"})
    r.on_agent({"type": "agent", "event": "end", "agent_id": "a1", "module": "plutus", "label": "Expenses",
                "ok": True})
    assert len(r.steps) == 2


@pytest.mark.unit
def test_a_file_put_away_has_undo_next_steps_and_other_places(bot):
    """docs/work/2026-12-24-photos-to-the-right-place."""
    from telegram_bot import actions
    from telegram_bot.services import answer_extras
    places = [{"tool": "file_move", "args": {"file": "f1", "place": p}, "label": p} for p in ("Spese", "Guardaroba", "Cura di sé")]
    item = {"tool": "file_move", "title": "Documenti", "detail": "Bolletta", "places": places,
            "more": [{"tool": "reminder_add", "args": {"title": "x", "start": "y"}, "label": "Ricordamelo il 13"}],
            "undo": {"tool": "file_undo", "args": {"file": "f1"}, "label": "Annulla"}}
    text, markup = answer_extras.changes_view({"items": [item]})
    assert "Documenti" in text and [[b.text for b in row] for row in markup.keyboard] == [
        ["Ricordamelo il 13"], ["Annulla: Documenti"], ["→ Spese", "→ Guardaroba"], ["→ Cura di sé"]]
    text, markup = answer_extras.changes_view({"items": [{**item, "title": "Dove lo metto?", "undo": None, "more": []}]})
    assert actions._values_of(markup.keyboard[0][0].callback_data.split(":")[2]) == {"file": "f1", "place": "Spese", "_now": "same"}
    assert text == "<b>Dove lo metto?</b>" and len(markup.keyboard) == 2


@pytest.mark.unit
def test_the_words_of_an_album_are_for_all_its_photos(bot):
    from types import SimpleNamespace as NS
    from telegram_bot.services import chat_service as svc
    photo = lambda caption, group: NS(caption=caption, media_group_id=group, chat=NS(id=1))
    assert svc._caption(photo("scontrini", "g")) == "scontrini" and svc._caption(photo(None, "g")) == "scontrini"
    assert svc._caption(photo(None, None)) == ""


@pytest.mark.unit
def test_a_button_that_says_all_runs_at_once_unless_it_destroys(bot):
    from types import SimpleNamespace as NS
    from telegram_bot import actions, catalog
    for destructive, ran in ((False, True), (True, False)):
        tool = catalog.Tool(name="file_move", title="Cambia posto", writes=True, destructive=destructive)
        with patch.object(catalog, "get", return_value=tool), patch.object(actions, "_run") as run, \
                patch.object(actions, "_confirm") as confirm, patch.object(actions, "_fields", return_value={}):
            actions.start(1, "file_move", 7, {"place": "plutus", "_now": "same"})
        assert run.called is ran and confirm.called is not ran
        flow = (run if ran else confirm).call_args.args[1]
        assert flow["values"] == {"place": "plutus"} and flow["message_id"] == 7
