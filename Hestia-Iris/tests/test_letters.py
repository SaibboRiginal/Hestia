"""The owner's mail as a person reads it (docs/work/2026-12-22-pages-redesign §3.9): who waits, groups, answers, drafts."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

import app.main as iris_main
from hestia_common.i18n import t as tr
from hestia_common.module_kit import HubError, Store
from letters import REPLY, SORT, Letters


def mail(id, sender, subject, *, hours=1, thread="", labels=("INBOX", "UNREAD"), snippet="words"):
    return {"id": id, "thread_id": thread or f"t{id}", "message_id": f"<{id}@x>", "from": sender, "to": "me@example.it", "subject": subject,
            "snippet": snippet, "body": f"body of {id}", "labels": list(labels),
            "created_at": (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()}


class FakeHub:
    def __init__(self):
        self.rows, self.inbox, self.sent, self.out, self.events, self.asked = [], [], [], [], [], []
        self.answers: dict[str, dict | Exception] = {}
        self.linked = True

    def ok(self, service, method, path, *, body=None, query=None, timeout=8):
        if service == "archive":
            if method == "GET":
                return {"rows": []}
            self.rows += body["rows"]
            first = len(self.rows) - len(body["rows"]) + 1
            return {"applied": [{"kind": r["kind"], "id": r["id"], "seq": n} for n, r in enumerate(body["rows"], first)], "stale": []}
        if service == "oracle":
            self.asked.append(body)
            got = self.answers.get(body["use_case"], {})
            if isinstance(got, Exception):
                raise got
            return {"response": "```json\n" + json.dumps(got) + "\n```"}
        if service == "hecate" and "/messages/" in path:
            found = next((m for m in self.inbox + self.sent if m["id"] == path.rsplit("/", 1)[1]), None)
            if not found:
                raise HubError(404)
            return {"message": found}
        if not self.linked:
            return {"status": "error", "action_required": "reauth"}
        return {"status": "ok", "messages": self.sent if query["q"].startswith("in:sent") else self.inbox}

    def notify(self, event):
        self.events.append(event)
        return True


RULES = [{"id": "kairos:mail", "subject_contains": ["payment"], "group": "Deadlines", "done": "the date waits for your yes"},
         {"id": "plutus:paypal", "senders": ["paypal.it"], "group": "Money", "done": "written in the expenses", "page": "plutus:overview"}]


@pytest.fixture()
def hub():
    return FakeHub()


@pytest.fixture()
def letters(hub):
    return Letters(Store(hub, "iris-store", name="iris"), hub, lambda: RULES)


def sorted_as(*rows):
    return {"mails": [{"n": n, "kind": k, "ask": a, "line": line} for n, k, a, line in rows]}


@pytest.mark.unit
class TestSorting:
    def test_who_waits_and_groups(self, letters, hub):
        hub.inbox = [mail("a", '"Anna Rossi" <anna@example.it>', "Thursday?"), mail("p", "PayPal <service@paypal.it>", "Your payment", hours=2),
                     mail("n", "Shop <hello@shop.example>", "Offers", hours=3, labels=("INBOX", "CATEGORY_PROMOTIONS"))]
        hub.answers[SORT] = sorted_as((1, "person", True, "asks about Thursday"))
        assert letters.sync(force=True)
        day = letters.today()
        assert [(w["who"], w["line"]) for w in day["waiting"]] == [("Anna Rossi", "asks about Thursday")]
        # the sender is a stronger sign than a word in the subject; the module's group joins the page's own with that name
        assert [(g["id"], bool(g["done"]), len(g["items"])) for g in day["groups"]] == [("money", True, 1), ("news", False, 1)]
        assert day["arrived"] == 3 and day["unsorted"] == 0
        prompt = hub.asked[0]["prompt"]
        assert "anna@example.it" in prompt and "paypal" not in prompt and "shop.example" not in prompt     # only what nobody recognised

    def test_a_robot_never_waits(self, letters, hub):
        hub.inbox = [mail("r", "Site <no-reply@site.example>", "Confirm now")]
        hub.answers[SORT] = sorted_as((1, "notice", True, "wants you to confirm"))
        letters.sync(force=True)
        assert letters.waiting() == []

    def test_without_the_model_nothing_is_lost(self, letters, hub):
        hub.inbox = [mail("a", "Anna <anna@example.it>", "Hi")]
        hub.answers[SORT] = RuntimeError("no model")
        letters.sync(force=True)
        day = letters.today()
        assert day["unsorted"] == 1 and [g["id"] for g in day["groups"]] == ["person"]
        hub.answers[SORT] = sorted_as((1, "person", True, "says hi"))
        letters.sync(force=True)
        assert len(letters.waiting()) == 1

    def test_answered_elsewhere_or_archived_stops_waiting(self, letters, hub):
        hub.inbox = [mail("a", "Anna <anna@example.it>", "One"), mail("b", "Bruno <b@example.it>", "Two")]
        hub.answers[SORT] = sorted_as((1, "person", True, "one"), (2, "person", True, "two"))
        letters.sync(force=True)
        assert len(letters.waiting()) == 2
        hub.sent = [mail("s", "me@example.it", "Re: One", hours=0, thread="ta", labels=("SENT",))]
        hub.inbox = hub.inbox[:1]
        letters.sync(force=True)
        assert letters.waiting() == []

    def test_not_linked_is_said(self, letters, hub):
        hub.linked = False
        letters.sync(force=True)
        assert letters.today()["problem"] == "not_linked"


@pytest.mark.unit
class TestAnswers:
    def test_prepared_once_then_kept(self, letters, hub):
        hub.inbox = [mail("a", "Anna <anna@example.it>", "One")]
        letters.sync(force=True)
        hub.asked.clear()
        hub.answers[REPLY] = {"brief": "asks", "replies": [{"label": "Yes", "text": "Yes."}, {"label": "No", "text": "No."}, {"text": "third"}]}
        assert [r["text"] for r in letters.help("a")["replies"]] == ["Yes.", "No."]
        letters.help("a")
        assert len(hub.asked) == 1
        hub.answers[REPLY] = {"replies": [{"label": "Later", "text": "Later."}]}
        assert letters.help("a", "say later")["replies"][0]["text"] == "Later."
        assert letters.open("a")["replies"][0]["text"] == "Yes."          # an answer on request does not replace the prepared ones

    def test_done_and_back(self, letters, hub):
        hub.inbox = [mail("a", "Anna <anna@example.it>", "One")]
        hub.answers[SORT] = sorted_as((1, "person", True, "one"))
        letters.sync(force=True)
        letters.settle("a")
        assert letters.waiting() == []
        letters.settle("a", False)
        assert len(letters.waiting()) == 1


@pytest.mark.api
class TestDrafts:
    """What the assistant writes never leaves by itself."""

    @pytest.fixture()
    def client(self, letters, hub, monkeypatch):
        from fastapi.testclient import TestClient
        monkeypatch.setattr(iris_main, "letters", letters)
        hub.inbox = [mail("a", "Anna <anna@example.it>", "One")]
        letters.sync(force=True)
        return TestClient(iris_main.app)

    def test_no_tool_sends(self):
        assert all(t.path != "/api/email/send" for t in iris_main._iris_mcp_tools)

    def test_in_chat_the_answer_carries_the_confirmation(self, client, hub, fake_hecate):
        out = client.post("/api/email/drafts/answer", json={"id": "a", "text": "Yes."}, headers={"X-Session-Id": "s1"}).json()
        assert set(out["confirm"]["actions"]) == {"send", "drop"} and not hub.events and not fake_hecate.messages
        path = out["confirm"]["actions"]["send"]["path"]
        assert client.post(path).status_code == 200
        assert client.post(path).status_code == 409                       # pressed twice, sent once
        sent = [c for c in fake_hecate.calls if c[1].endswith("/send")]
        assert len(sent) == 1 and sent[0][3] == {"to": "anna@example.it", "subject": "Re: One", "thread_id": "ta", "in_reply_to": "<a@x>", "body": "Yes."}

    def test_elsewhere_a_notice_asks(self, client, hub, fake_hecate):
        client.post("/api/email/drafts", json={"to": "b@example.it", "subject": "Hi", "body": "Text"})
        assert [a["id"] for a in hub.events[0]["payload"]["_actions"]] == ["send", "drop"] and not fake_hecate.messages
        assert client.post(hub.events[0]["payload"]["_actions"][1]["path"]).status_code == 200
        assert not fake_hecate.messages

    def test_a_failed_send_can_be_pressed_again(self, client, hub, monkeypatch):
        client.post("/api/email/drafts", json={"to": "b@example.it", "body": "Text"})
        path = hub.events[0]["payload"]["_actions"][0]["path"]
        good = iris_main._hecate

        def broken(*a, **k):
            raise iris_main.HTTPException(status_code=503, detail="down")
        monkeypatch.setattr(iris_main, "_hecate", broken)
        assert client.post(path).status_code == 503
        monkeypatch.setattr(iris_main, "_hecate", good)
        assert client.post(path).status_code == 200

    def test_an_address_is_needed(self, client):
        got = client.post("/api/email/drafts", json={"to": "Mario", "body": "x"})
        assert got.status_code == 422 and got.json()["detail"] == tr("Who is it for? I need an email address.")
