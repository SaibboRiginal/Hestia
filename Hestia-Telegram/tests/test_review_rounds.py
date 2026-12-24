"""Regressions of the three review rounds (dossier docs/work/2026-12-23-three-review-rounds): each test is one fault."""
from __future__ import annotations

import gzip
import json
from datetime import date
from unittest.mock import MagicMock

import pytest

import message_format as mf

pytestmark = pytest.mark.unit
CHAT = 12345


def _call(data, mid=500):
    return MagicMock(data=data, id="cb", message=MagicMock(chat=MagicMock(id=CHAT), message_id=mid), from_user=MagicMock(id=99999))


@pytest.fixture
def bot(monkeypatch):
    import telegram_bot.core as core
    from telegram_bot import catalog, store
    from telegram_bot.menu import model
    core.bot = MagicMock()
    core.bot.send_message.return_value = MagicMock(message_id=500)
    monkeypatch.setattr(model, "layout", lambda: {})
    yield core.bot
    catalog.set_tools([])
    store.clear_flow(CHAT)
    store.drop_card(CHAT)


# ── formatting ───────────────────────────────────────────────────────────────

def test_a_long_line_of_code_is_split_and_ends():
    parts = mf.split_long_message("<pre>\n" + "x" * 9000 + "</pre>", 4000)
    assert len(parts) >= 3 and all(p.count("<pre>") == p.count("</pre>") == 1 for p in parts)


def test_a_split_never_leaves_a_tag_open_or_cut():
    text = "<b>" + "parola " * 900 + "</b> fine &amp; <a href=\"https://example.org\">" + "z" * 4000 + "</a>"
    parts = mf.split_long_message(text, 4000)
    assert all(p.count("<b>") == p.count("</b>") and p.count("<a ") == p.count("</a>") for p in parts)


def test_code_blocks_keep_their_tag_and_paragraphs_their_line():
    assert mf.sanitize_telegram_html("<pre>a</pre>") == "<pre>a</pre>"
    assert mf.sanitize_telegram_html("<p>one</p><p>two</p>").strip() == "one\ntwo"


def test_an_address_or_code_is_not_formatting():
    html = mf.render_answer_html('<b>x</b> <a href="https://e.org/_a_/*b*">y</a> <code>_c_</code>')
    assert "https://e.org/_a_/*b*" in html and "<code>_c_</code>" in html
    assert mf.format_for_telegram("5 * 3 * 2 = 30") == "5 * 3 * 2 = 30"
    assert mf.format_for_telegram('[a](https://e.org/x_*y*_ "T")') == '<a href="https://e.org/x_*y*_">a</a>'


# ── buttons and flows ────────────────────────────────────────────────────────

def test_the_buttons_of_an_older_card_never_confirm_the_action_open_now(bot, monkeypatch):
    from telegram_bot import actions, catalog, store
    ran = []
    monkeypatch.setattr(catalog, "run", lambda *a, **k: ran.append(a) or (True, {}))
    catalog.set_tools([catalog.Tool(name="finance_add", title="Add", writes=True, schema={
        "type": "object", "properties": {"amount": {"type": "number"}}, "required": ["amount"]})])
    actions.start(CHAT, "finance_add", preset={"amount": 2})
    actions.handle_flow(_call("f:ok", mid=321))
    assert not ran and store.get_flow(CHAT)["mode"] == "confirm"
    actions.handle_flow(_call("f:ok"))
    assert len(ran) == 1


def test_cancel_of_a_rename_gives_the_next_text_back_to_the_chat(bot):
    import telegram_runtime
    from telegram_bot import store
    from telegram_bot.menu import editor
    editor.ask_text(CHAT, "rn", "day", 500)
    assert store.get_flow(CHAT)["kind"] == "menu"
    telegram_runtime.on_callback(_call("m:a:day"))
    assert store.get_flow(CHAT) is None and editor.on_text(CHAT, "piove domani?") is False


def test_a_result_is_not_deleted_by_the_next_card(bot):
    from telegram_bot import nav, store
    store.set_card(CHAT, 500)
    nav.place(CHAT, "<b>Result</b>", None, 500, live=False)
    nav.place(CHAT, "<b>Areas</b>")
    bot.delete_message.assert_not_called()


def test_today_says_when_it_cannot_read(bot, monkeypatch):
    from telegram_bot import catalog, nav, usage
    catalog.set_tools([catalog.Tool(name="day_view", title="Day")])
    monkeypatch.setattr(catalog, "run", lambda *a, **k: (False, None))
    monkeypatch.setattr(usage, "now_items", lambda *a, **k: [])
    nav.show_today(CHAT)
    assert "Non riesco a leggere la tua giornata" in bot.send_message.call_args[0][1]


def test_a_waiting_notification_shows_its_text_and_its_question(bot, monkeypatch):
    from telegram_bot import catalog, nav, store
    item = {"id": "n1", "title": "Ciao", "message": "<b>Prezzo</b> sceso", "level": "info", "actions": [],
            "question": {"kind": "confirm", "options": [{"value": "yes", "label": "Sì"}, {"value": "no", "label": "No"}]}}
    monkeypatch.setattr(catalog, "route", lambda *a, **k: (True, {"items": [item]}))
    nav.notification_detail(CHAT, store.sid("n1"))
    args = bot.send_message.call_args
    assert "<b>Prezzo</b> sceso" in args[0][1]
    assert [b.text for b in args.kwargs["reply_markup"].keyboard[0]] == ["Sì", "No"]


# ── typed values ─────────────────────────────────────────────────────────────

def test_a_month_in_words_is_the_next_one():
    from telegram_bot import inputs
    today = date(2026, 12, 24)
    assert inputs.parse_date("5 gennaio", today) == date(2027, 1, 5)
    assert inputs.parse_datetime("gennaio 5", today) == ("2027-01-05", False)
    assert inputs.parse_datetime("2026-12-30T25:00", today) == (None, False)


# ── import, settings, answers ────────────────────────────────────────────────

def test_a_file_cut_short_is_said_in_words():
    from telegram_bot import transfer_actions as t
    raw = gzip.compress(json.dumps({"hestia": "transfer", "modules": {}}).encode())
    for bad in (raw[:-12], b'{"hestia": "transfer"}', b'{"hestia": "transfer", "format": "x", "modules": {}}'):
        with pytest.raises(t.TransferError):
            t.decode(bad)


def test_nothing_is_imported_without_the_copy_of_before(monkeypatch):
    from telegram_bot import transfer_actions as t
    written = []
    monkeypatch.setattr(t, "modules", lambda: {"plutus": {}, "hera": {}})
    monkeypatch.setattr(t, "build", lambda owners: {"modules": {"plutus": {}}})
    monkeypatch.setattr(t, "run", lambda *a, **k: written.append(1) or {})
    t._pending["k"] = {"data": {"modules": {"plutus": {}, "hera": {}}}, "chat_id": str(CHAT), "at": 0}
    with pytest.raises(t.TransferError):
        t.import_confirm(CHAT, {"token": "k"})
    assert not written and "k" in t._pending


def test_two_taps_on_a_question_answer_it_once(bot, monkeypatch):
    import telegram_bot.core as core
    from telegram_bot import store
    from telegram_bot.services import assistant_questions as q
    sent = []

    def post(path, body, **kw):
        sent.append(body)
        if len(sent) == 1:
            q._submit(None, "tok", entry, "yes")
        return 200, {}
    monkeypatch.setattr(core, "oracle_post", post)
    entry = {"chat_id": str(CHAT), "session_id": "s", "question_id": "ask_1", "kind": "confirm", "options": [], "picked": []}
    store.put_pending("tok", entry)
    assert q._submit(None, "tok", entry, "yes") and len(sent) == 1
    monkeypatch.setattr(core, "oracle_post", lambda *a, **k: (0, {}))
    store.put_pending("tok", entry)
    assert q._submit(None, "tok", entry, "yes") is False and store.get_pending("tok")


def test_every_piece_of_a_long_notification_goes_away(bot):
    from telegram_bot.services import notifications as n
    n._retract({"notification_id": "x", "ref": f"{CHAT}:12+10,11"})
    assert [c[0][1] for c in bot.delete_message.call_args_list] == [12, 10, 11]


def test_texts_waiting_for_an_answer_that_broke_are_given_back():
    from telegram_bot.services import chat_wait
    assert chat_wait.start(7, "s")
    chat_wait._busy["7"]["held"].append({"id": "a", "text": "hello", "note_id": None, "sent": False})
    assert [h["text"] for h in chat_wait.release(7)] == ["hello"] and chat_wait.start(7, "s")
    chat_wait.release(7)


def test_an_alert_turned_off_can_be_chosen_to_turn_it_on_again():
    """Round 3: «Turn a notice back on» offered the ones already on, with technical names; a commitment asked for a code."""
    from telegram_bot.menu import pickers
    on = pickers.LISTS["notification_enable.subscription_id"]
    assert on.args == {"state": "off"} and pickers.LISTS["notification_disable.subscription_id"].args == {}
    row = {"subscription_id": "s1", "domain": "real_estate", "event_type": "entity.upserted", "is_active": False,
           "filters": {"max_price": 400000}}
    assert "entity" not in pickers.rows([row], on)[0]["what"] and "400" in pickers.rows([row], on)[0]["what"]
    assert pickers.LISTS["athena_commitment_resolve.brief_id"].value == ("brief_id",)


# ── 2026-12-24-nothing-lost: whatever the owner sends gets an answer ──────────

def _thing(kind, **fields):
    from types import SimpleNamespace as N

    def deep(v):
        return N(**{k: deep(x) for k, x in v.items()}) if isinstance(v, dict) else [deep(x) for x in v] if isinstance(v, list) else v
    return N(content_type=kind, chat=N(id=CHAT), from_user=N(id=99999), message_id=7, reply_to_message=None, **{kind: deep(fields)})


@pytest.mark.parametrize("message,words", [
    (_thing("location", latitude=45.4642, longitude=9.19), "45.464200, 9.190000"),
    (_thing("venue", title="Duomo", address="Piazza Duomo 1", location={"latitude": 45.46, "longitude": 9.19}), "Duomo, Piazza Duomo 1"),
    (_thing("contact", first_name="Ada", last_name=None, phone_number="555 0100"), "Ada, phone 555 0100"),
    (_thing("sticker", emoji="😂", set_name="cats"), "😂"),
    (_thing("poll", question="Pizza?", options=[{"text": "yes"}, {"text": "no"}]), "yes; no"),
    (_thing("dice", emoji="🎲", value=6), "6"),
])
def test_what_is_not_text_nor_a_file_becomes_a_message_of_the_owner(bot, monkeypatch, message, words):
    import telegram_runtime as rt
    from hestia_common import i18n
    asked = []
    monkeypatch.setattr(i18n, "current", lambda: "en")
    monkeypatch.setattr(rt.chat_service, "is_authorized", lambda m: True)
    monkeypatch.setattr(rt.chat_service, "run_chat_turn", lambda m, chat, text, **kw: asked.append(text))
    rt.on_shared_thing(message)
    assert len(asked) == 1 and words in asked[0]


def test_what_cannot_be_read_is_said_and_every_kind_has_its_handler(bot, monkeypatch):
    import telegram_runtime as rt
    monkeypatch.setattr(rt.chat_service, "is_authorized", lambda m: True)
    rt.on_shared_thing(_thing("story", id=1))
    assert bot.reply_to.called
    rt.register_handlers()
    kinds = {k for c in bot.register_message_handler.call_args_list for k in (c.kwargs.get("content_types") or ["text"])}
    assert {"text", "photo", "animation", "location", "venue", "contact", "sticker", "poll", "dice", "story"} <= kinds


def test_an_update_the_library_cannot_read_does_not_stop_the_bot(monkeypatch):
    import telegram_bot.core as core
    said = []
    fine = {"update_id": 2, "message": {"message_id": 1, "date": 0, "chat": {"id": CHAT, "type": "private"}, "text": "hi"}}
    broken = {"update_id": 1, "message": {"from": {"id": 99999}, "chat": {"id": CHAT}}}
    monkeypatch.setattr(core, "is_allowed_user", lambda user: user == 99999)
    monkeypatch.setattr(core.apihelper, "get_updates", lambda *a, **k: [broken, fine])
    b = core.Bot("123456:FAKE", threaded=False)
    monkeypatch.setattr(b, "send_message", lambda chat, text, **k: said.append(chat))
    got = b.get_updates()
    assert [u.update_id for u in got] == [1, 2] and got[0].message is None and got[1].message.text == "hi"
    assert said == [CHAT]
