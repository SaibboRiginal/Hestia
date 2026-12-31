"""Daily-use acceptance (docs/work/2026-12-22-daily-use-acceptance): a card for every answer, choices from lists, local
times, no codes."""
from __future__ import annotations

import time

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def italian(monkeypatch):
    from hestia_common import i18n
    monkeypatch.setattr(i18n, "current", lambda: "it")
    monkeypatch.setenv("TZ", "Europe/Rome")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def _text(rendered) -> str:
    import re
    return re.sub(r"<[^>]+>", "", rendered.html)


def test_a_utc_time_is_said_in_the_local_one(italian):
    from datetime import date
    from telegram_bot.inputs import human_datetime
    assert human_datetime("2026-12-21T23:30:00Z", today=date(2026, 12, 22)) == "oggi 00:30"


def test_dates_inside_a_sentence_are_said_to_a_person(italian):
    from telegram_bot.render import human_text
    assert human_text("Scade il 2020-02-03") == "Scade il lun 3 feb 2020"


def test_arrows_stay_in_the_texts():
    from telegram_bot import ui
    assert ui.strip_emoji("Impostazioni → Luoghi 🏠") == "Impostazioni → Luoghi"


def test_a_field_without_a_people_name_is_not_shown(italian):
    from telegram_bot.render import render
    text = _text(render({"repo_path": "/srv/x", "state": "in_use", "backoff_ms": 3}, "Prova"))
    assert "repo" not in text and "3" not in text and "In uso" in text


def test_an_empty_answer_is_done_only_after_a_change(italian):
    from telegram_bot.render import render
    assert "Niente da mostrare" in _text(render({}, "Prova")) and "Fatto" in _text(render({}, "Prova", wrote=True))


def test_views_fall_back_to_the_generic_card(italian):
    from telegram_bot.render import render
    assert "Titolo" in _text(render({"services": 3, "title": "Titolo"}, "Prova", tool="system_performance"))


def test_every_view_belongs_to_a_tool_and_survives_an_empty_answer(italian):
    from pathlib import Path
    from telegram_bot import views
    root = Path(__file__).resolve().parents[2]
    code = "\n".join(p.read_text(encoding="utf-8") for ext in ("py", "cs") for p in root.glob(f"Hestia-*/app/**/*.{ext}")
                     if "Telegram" not in str(p))
    gone = [n for n in views.VIEWS if f'"{n}"' not in code]
    assert not gone, f"views of tools that no longer exist: {gone}"
    for name, fn in views.VIEWS.items():
        block = fn({})
        assert block is None or block["title"], name


def test_agenda_lists_a_repeated_item_once(italian):
    from telegram_bot.render import render
    rows = [{"item_id": 1, "title": "Backup", "start": f"2026-12-{d}T03:00:00+01:00"} for d in (24, 25, 26)]
    text = _text(render({"occurrences": rows, "days": 7}, "x", tool="agenda_assistant"))
    assert text.count("Backup") == 1 and "3 volte" in text


# ── choices ──────────────────────────────────────────────────────────────────
def test_picker_rows_of_every_shape():
    from telegram_bot.menu.pickers import Source, rows
    assert rows({"items": [{"id": 1}]}, Source()) == [{"id": 1}]
    assert rows({"states": {"a": {"key": "x"}, "b": {"key": "y"}}}, Source(at="states.*")) == [{"key": "x"}, {"key": "y"}]
    assert rows({"categories": {"food": "Spesa"}}, Source(at="categories", value=("value",), label=("label",))) == \
        [{"value": "food", "label": "Spesa"}]
    assert rows({"items": [{"id": 1, "undoable": False}, {"id": 2, "undoable": True}]},
                Source(where={"undoable": (True,)})) == [{"id": 2, "undoable": True}]


def test_a_searchable_list_sends_the_words(monkeypatch):
    from telegram_bot import catalog
    from telegram_bot.menu import pickers
    sent = {}
    monkeypatch.setattr(catalog, "get", lambda name: name)
    monkeypatch.setattr(catalog, "run", lambda tool, chat, args, timeout=0: (True, sent.update(args) or {"settings": []}))
    pickers.load(pickers.LISTS["settings_get.key"], 1, "tono")
    assert sent["query"] == "tono"


def test_the_end_of_a_period_comes_after_its_start():
    from telegram_bot import actions, inputs
    end = inputs.Field(name="end_at", label="End", kind="datetime")
    assert actions._start_of({"start_at": "2026-12-22T08:00:00"}, end) == "2026-12-22T08:00:00"
    assert actions._start_of({"start_at": "x"}, inputs.Field(name="start_at", label="Start", kind="datetime")) == ""


def test_error_details_written_for_the_model_are_not_shown(italian):
    from telegram_bot.actions import _human_problem
    assert _human_problem({"detail": "start_at must be ISO 8601"}) .startswith("Qualcosa si è rotto")
    assert _human_problem({"detail": "Garmin non collegato"}) == "Garmin non collegato."


def test_do_not_ask_for_ratings_is_kept_by_the_client(tmp_path):
    from telegram_bot import core, store
    store.reset_for_tests(str(tmp_path / "ui.json"))
    assert not core._is_feedback_snoozed("1")
    core.snooze_feedback("1", days=2)
    assert core._is_feedback_snoozed("1") and not core._is_feedback_snoozed("2")


def test_a_choice_brings_its_module_and_never_itself():
    """Bench 2026-12-22: «Create from template» asked for the module's name; «Link entries» offered the entry to itself."""
    from types import SimpleNamespace as NS

    from telegram_bot.menu import pickers
    tool = NS(name="agenda_assistant_from_template", service="chronos")
    assert pickers.filled_by_choice(tool, ["owner", "template_id", "start_at"]) == {"owner"}
    assert pickers.source(NS(name="agenda_assistant_link", service="chronos"), "parent").other_than == "ref"
    rows = [{"key": "a", "action": None}, {"key": "b", "action": {"path": "x"}}]
    src = pickers.source(NS(name="agenda_assistant_run", service="chronos"), "ref")
    assert [r["key"] for r in pickers.rows({"items": rows}, src)] == ["b"]


def test_an_event_is_chosen_with_what_the_calendar_needs():
    """Bench 2026-12-23: the agenda gives ``external_id`` and ``source``, so «Delete event» left without its provider."""
    from types import SimpleNamespace as NS

    from telegram_bot.menu import pickers
    row = {"kind": "event", "id": 7, "external_id": "ab12", "source": "local", "title": "Dinner",
           "start_at": "2026-12-24T19:00:00Z"}
    for name in ("calendar_delete_event", "calendar_update_event"):
        src = pickers.source(NS(name=name, service="chronos"), "event_id")
        assert pickers.first(row, src.value) == "ab12"
        assert {arg: row[key] for arg, key in src.fill.items()} == {"provider": "local"}
        assert all(row.get(x) for x in src.label)
        assert "local" in dict(pickers.choices(NS(name=name, service="chronos"), "provider"))     # said in words, never «local»


def test_mails_and_houses_are_chosen_from_a_list():
    """Bench 2026-12-23: «Answer an email» and «Mark a house» asked «Which one» with no choices, only for a typed id."""
    from types import SimpleNamespace as NS

    from telegram_bot.menu import pickers
    mails = {"waiting": [{"id": "m1", "who": "Anna", "address": "a@example.org", "subject": "Lunch", "line": ""}]}
    for name in ("email_answer", "email_done"):
        src = pickers.source(NS(name=name, service="iris"), "id")
        assert [pickers.first(r, src.value) for r in pickers.rows(mails, src)] == ["m1"]
    houses = {"items": [{"id": "h1", "title": "Three rooms", "address": "Street 1"}]}
    mark = NS(name="scout_mark", service="scout")
    src = pickers.source(mark, "house")
    assert [pickers.first(r, src.value) for r in pickers.rows(houses, src)] == ["h1"]
    assert pickers.kind(mark, "visit_at") == "datetime"


def test_memory_clean_up_offers_its_choices():
    """«Apply clean-up» and «Undo what was learnt» asked to type an internal code."""
    from telegram_bot.menu.pickers import LISTS, first, rows
    proposals = {"items": [{"id": "p1", "why": "Said twice", "facts": ["a", "b"]}]}
    for key in ("memory_proposal_apply.pid", "memory_proposal_dismiss.pid"):
        row = rows(proposals, LISTS[key])[0]
        assert first(row, LISTS[key].value) == "p1" and first(row, LISTS[key].label) == "Said twice"
    src = LISTS["memory_learning_undo.entry_id"]
    learnt = {"items": [{"id": "1", "fact": "Likes tea"}, {"id": "2", "fact": "Old", "undone": "2026-12-24"}]}
    assert [first(r, src.value) for r in rows(learnt, src)] == ["1"]
