"""Regressions of the three review rounds before 1.1.0 (docs/work/2026-12-23-three-review-rounds)."""
from __future__ import annotations

import pytest

from dispatch import Dispatcher
from hestia_common.module_kit import HubError, Store
from letters import Letters
from test_dispatch import PLUTUS, FakeHub as DispatchHub, mail as raw_mail
from test_letters import FakeHub, mail

pytestmark = pytest.mark.unit


def test_mail_that_arrives_before_the_rules_are_known_is_kept_for_later():
    hub = DispatchHub()
    hub.down.add("archive")
    assert Dispatcher(hub).incoming([raw_mail("1", "s@paypal.it", "x")])["ok"] is False


def test_a_mail_deleted_or_refused_does_not_block_the_others():
    hub = DispatchHub()
    disp = Dispatcher(hub)
    disp.register("plutus", [PLUTUS])
    assert disp.incoming([raw_mail("gone", "s@paypal.it", "x")])["ok"] is True
    hub.mails["bad"] = raw_mail("bad", "s@paypal.it", "x")

    def refusing(service, method, path, **kw):
        return (422, {}) if path == "api/archive" else hub(service, method, path, **kw)
    disp.hub = refusing
    assert disp.incoming([hub.mails["bad"]])["ok"] is True


def test_a_wrong_rule_leaves_the_others_as_they_were():
    disp = Dispatcher(DispatchHub())
    disp.register("plutus", [PLUTUS])
    with pytest.raises(ValueError):
        disp.register("plutus", [{**PLUTUS, "key": "other"}, {"key": "x"}])
    assert [s["key"] for s in disp.list()] == ["paypal"]


def _letters(hub, rules=()):
    return Letters(Store(hub, "iris-store", name="iris"), hub, lambda: list(rules))


def test_the_answer_goes_where_the_sender_wants_it():
    hub = FakeHub()
    hub.inbox = [{**mail("a", "Form <noreply@site.it>", "Visit"), "reply_to": "Anna <anna@x.it>"}]
    hub.sent = [{**mail("s", "Me <me@example.it>", "Hello", labels=("SENT",)), "to": "Bruno <bruno@x.it>"}]
    letters = _letters(hub)
    assert letters.target("a")["to"] == "anna@x.it"           # read from the mailbox
    letters.take(hub.inbox)
    assert letters.target("a")["to"] == "anna@x.it"           # kept with the mail
    assert letters.target("s")["to"] == "bruno@x.it"          # writing again after a mail of ours


def test_one_rule_whose_search_fails_does_not_hide_the_mailbox():
    hub = FakeHub()
    hub.inbox = [mail("a", "anna@x.it", "Visit")]
    whole = hub.ok

    def ok(service, method, path, **kw):
        if "broken" in str((kw.get("query") or {}).get("q")):
            raise HubError(500)
        return whole(service, method, path, **kw)
    hub.ok = ok
    letters = _letters(hub, [{"id": "x:y", "queries": ["broken"]}])
    assert letters.sync(force=True) is True and letters.problem == ""
