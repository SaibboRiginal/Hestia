"""No email leaves without the owner's tap (docs/work/2026-12-23-nothing-leaves-without-ok)."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.main import app, outbox

pytestmark = pytest.mark.api
MAIL = {"to": "agency@example.com", "subject": "Visit", "body": "Is <b>Friday</b> fine?"}


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _prepare(client, fake_hub, **over):
    resp = client.post("/api/email/send", json={**MAIL, **over})
    assert resp.status_code == 200, resp.text
    return resp.json(), fake_hub.cards[-1]


def test_card_shows_everything_and_nothing_is_sent(client, fake_hub, fake_hecate):
    answer, card = _prepare(client, fake_hub, body="x" * 9000 + " END")
    assert fake_hecate.messages == []
    assert "agency@example.com" in card["_message"] and card["_message"].endswith(" END")
    # whoever asked (the model, an external AI, a routine) never gets what is needed to approve
    code = card["_actions"][0]["body"]["code"]
    assert code not in json.dumps(answer) and "outbox" not in json.dumps(answer)
    assert code not in json.dumps(list(fake_hub.store.values()))


def test_tap_sends_the_text_of_the_card_once(client, fake_hub, fake_hecate):
    _, card = _prepare(client, fake_hub)
    assert "&lt;b&gt;Friday" in card["_message"]
    assert fake_hub.tap(client, card, "send").status_code == 200
    assert [(m["to"], m["body"]) for m in fake_hecate.messages] == [(MAIL["to"], MAIL["body"])]
    assert fake_hub.tap(client, card, "send").status_code == 409
    assert len(fake_hecate.messages) == 1


def test_the_reason_is_on_the_card_and_never_in_the_email(client, fake_hub, fake_hecate):
    _, card = _prepare(client, fake_hub, why="You asked for a <visit>")
    assert "You asked for a &lt;visit&gt;" in card["_message"]
    fake_hub.tap(client, card, "send")
    assert "You asked" not in json.dumps(fake_hecate.messages)


def test_dont_send_is_final(client, fake_hub, fake_hecate):
    _, card = _prepare(client, fake_hub)
    assert fake_hub.tap(client, card, "cancel").status_code == 200
    assert fake_hub.tap(client, card, "send").status_code == 409
    assert fake_hecate.messages == []


@pytest.mark.parametrize("code", ["", "guess"])
def test_no_code_no_email(client, fake_hub, fake_hecate, code):
    _, card = _prepare(client, fake_hub)
    path = card["_actions"][0]["path"]
    assert client.post(path, json={"code": code, "action": "send"}).status_code == 403
    assert client.post(path.replace("answer", "release"), json={"code": code}).status_code == 403
    assert fake_hecate.messages == []


def test_mailbox_cannot_collect_before_the_tap(client, fake_hub):
    _, card = _prepare(client, fake_hub)
    button = card["_actions"][0]
    resp = client.post(button["path"].replace("answer", "release"), json={"code": button["body"]["code"]})
    assert resp.status_code == 409


def test_second_recipient_cannot_hide_in_a_line_break(client, fake_hub):
    _, card = _prepare(client, fake_hub, to="a@b.com\nBcc: spy@x.com")
    assert "a@b.com Bcc: spy@x.com" in card["_message"]


def test_no_card_no_email(client, fake_hub, fake_hecate):
    fake_hub.down = {"hermes"}
    assert client.post("/api/email/send", json=MAIL).status_code == 503
    assert next(iter(fake_hub.store.values()))["data"]["state"] == "cancelled"
    assert fake_hecate.messages == []


def test_card_still_works_after_a_restart(client, fake_hub, fake_hecate):
    _, card = _prepare(client, fake_hub)
    outbox.rows.clear()
    assert fake_hub.tap(client, card, "send").status_code == 200
    assert len(fake_hecate.messages) == 1


def test_failure_before_collecting_can_be_tapped_again_after_it_never(client, fake_hub, monkeypatch):
    import app.main as iris_main
    from fastapi import HTTPException

    _, card = _prepare(client, fake_hub)

    def not_linked(*_a, **_k):
        raise HTTPException(status_code=503, detail="not linked")
    with monkeypatch.context() as m:
        m.setattr(iris_main, "_hecate", not_linked)
        assert fake_hub.tap(client, card, "send").status_code == 503

    def lost_after(_method, _path, *, body=None, **_k):
        outbox.release(body["id"], body["code"])
        raise HTTPException(status_code=503, detail="timeout")
    with monkeypatch.context() as m:
        m.setattr(iris_main, "_hecate", lost_after)
        assert fake_hub.tap(client, card, "send").status_code == 409
    assert fake_hub.tap(client, card, "send").status_code == 409


def test_a_closed_email_keeps_no_second_copy_of_the_text(client, fake_hub, fake_hecate):
    _, sent = _prepare(client, fake_hub, body="first text")
    _, dropped = _prepare(client, fake_hub, body="second text")
    fake_hub.tap(client, sent, "send")
    fake_hub.tap(client, dropped, "cancel")
    assert fake_hecate.messages[0]["body"] == "first text"
    kept = json.dumps(list(fake_hub.store.values()))
    assert "first text" not in kept and "second text" not in kept
