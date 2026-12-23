"""The mailbox sends only what the owner approved (docs/work/2026-12-23-nothing-leaves-without-ok)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import app.main as hecate

pytestmark = pytest.mark.api


class _Resp:
    def __init__(self, status, payload):
        self._data = {"status_code": status, "payload": payload}

    def raise_for_status(self):
        return None

    def json(self):
        return self._data


@pytest.fixture()
def world(monkeypatch):
    sent, asked = [], []
    state = {"can_send": True, "answer": _Resp(200, {"to": "a@b.com", "subject": "S", "body": "approved"})}
    monkeypatch.setattr(hecate.mail_gateway, "status", lambda: {"can_send": state["can_send"]})
    monkeypatch.setattr(hecate.mail_gateway, "send", lambda *a: (sent.append(a) or {"id": "1"}, "gmail_api"))

    def post(url, json=None, **_k):
        asked.append(url)
        return state["answer"]
    monkeypatch.setattr(hecate.requests, "post", post)
    return state, sent, asked


@pytest.fixture()
def client():
    return TestClient(hecate.app, raise_server_exceptions=False)


@pytest.mark.parametrize("path", ["/api/gateway/email/send", "/api/gateway/mail/send"])
def test_a_text_from_the_caller_is_refused(client, world, path):
    assert client.post(path, json={"to": "x@y.com", "subject": "s", "body": "b"}).status_code == 422
    assert world[1] == []


def test_sends_the_approved_text(client, world):
    resp = client.post("/api/gateway/email/send", json={"id": "e1", "code": "c", "body": "other"})
    assert resp.status_code == 200 and world[1] == [("a@b.com", "S", "approved", "", "")]


def test_an_answer_stays_in_its_conversation(client, world):
    world[0]["answer"] = _Resp(200, {"to": "a@b.com", "subject": "Re: S", "body": "ok", "thread_id": "t1", "in_reply_to": "<m@x>"})
    assert client.post("/api/gateway/email/send", json={"id": "e1", "code": "c"}).status_code == 200
    assert world[1] == [("a@b.com", "Re: S", "ok", "t1", "<m@x>")]


def test_not_approved_is_refused(client, world):
    world[0]["answer"] = _Resp(409, {"detail": "no"})
    assert client.post("/api/gateway/email/send", json={"id": "e1", "code": "c"}).status_code == 403
    assert world[1] == []


def test_mailbox_not_linked_leaves_the_card_valid(client, world):
    world[0]["can_send"] = False
    assert client.post("/api/gateway/email/send", json={"id": "e1", "code": "c"}).status_code == 503
    assert world[1] == [] and world[2] == []
