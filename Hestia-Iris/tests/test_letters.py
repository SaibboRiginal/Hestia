"""The owner's mail as a person reads it (docs/work/2026-12-22-pages-redesign §3.9): who waits, groups, answers."""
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
        self.may_change, self.changes, self.archived = True, [], []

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
        if path.endswith("/email/change"):
            if not self.may_change:
                raise HubError(409)
            self.changes.append((body["what"], body["ids"]))
            for m in self.inbox + self.archived:
                if m["id"] in body["ids"] and body["what"] in ("read", "unread"):
                    m["labels"] = [x for x in m["labels"] if x != "UNREAD"] + (["UNREAD"] if body["what"] == "unread" else [])
            return {"status": "ok", "count": len(body["ids"])}
        if path.endswith("/email/ids"):
            rows = self.inbox if query["q"].startswith("in:inbox") else self.inbox + self.archived
            return {"status": "ok", "ids": [m["id"] for m in rows if "is:unread" not in query["q"] or "UNREAD" in m["labels"]]}
        if path.endswith("/email/headers"):
            return {"status": "ok", "messages": [m for m in self.inbox + self.archived if m["id"] in body["ids"]]}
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

    def test_a_mail_without_a_date_counts_from_when_it_was_seen(self, letters, hub):
        hub.inbox = [{**mail("a", "Anna <anna@example.it>", "Hi"), "created_at": None}]
        hub.answers[SORT] = sorted_as((1, "person", True, "says hi"))
        letters.sync(force=True)
        first = letters.waiting()[0]["at"]
        assert first
        written = len(hub.rows)
        letters.sync(force=True)
        assert letters.waiting()[0]["at"] == first and len(hub.rows) == written     # it used to go away and come back

    def test_gmail_switched_off_is_said_with_its_page(self, letters, hub, monkeypatch):
        monkeypatch.setattr(hub, "ok", lambda *a, **k: {"status": "error", "problem": "api_off", "fix_url": "https://console.cloud.google.com/x"})
        letters.sync(force=True)
        d = letters.today()
        assert (d["problem"], d["fix_url"]) == ("api_off", "https://console.cloud.google.com/x")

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
class TestAnswers:
    """An answer leaves only from the card that shows it whole, whoever wrote it (docs/work/2026-12-23-nothing-leaves-without-ok)."""

    @pytest.fixture()
    def client(self, letters, hub, monkeypatch):
        from fastapi.testclient import TestClient
        monkeypatch.setattr(iris_main, "letters", letters)
        hub.inbox = [mail("a", "Anna <anna@example.it>", "One")]
        hub.answers[SORT] = sorted_as((1, "person", True, "one"))
        letters.sync(force=True)
        return TestClient(iris_main.app)

    @pytest.mark.parametrize("path,body", [("/api/email/answer", {"id": "a", "text": "Yes."}),
                                           ("/api/email/send", {"reply_to": "a", "body": "Yes."})])
    def test_an_answer_waits_for_the_tap_and_keeps_its_conversation(self, client, letters, fake_hub, fake_hecate, monkeypatch, path, body):
        released = []
        release = iris_main.outbox.release
        monkeypatch.setattr(iris_main.outbox, "release", lambda *a: released.append(release(*a)) or released[-1])
        out = client.post(path, json=body).json()
        assert out["sent"] is False and not fake_hecate.messages and len(letters.waiting()) == 1
        assert "Yes." in fake_hub.cards[0]["_message"]
        assert fake_hub.tap(client, fake_hub.cards[0], "send").status_code == 200
        assert fake_hub.tap(client, fake_hub.cards[0], "send").status_code == 409                 # pressed twice, sent once
        assert released == [{"to": "anna@example.it", "subject": "Re: One", "body": "Yes.", "thread_id": "ta", "in_reply_to": "<a@x>"}]
        assert len(fake_hecate.messages) == 1 and letters.waiting() == []

    def test_dont_send_leaves_it_waiting(self, client, letters, fake_hub, fake_hecate):
        client.post("/api/email/answer", json={"id": "a", "text": "Yes."})
        assert fake_hub.tap(client, fake_hub.cards[0], "cancel").status_code == 200
        assert not fake_hecate.messages and len(letters.waiting()) == 1
