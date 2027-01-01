"""Read, archived, thrown away; the first month; purchases put together (docs/work/2027-01-01-mail-and-expenses). Synthetic mails only."""
from __future__ import annotations

import json

import pytest

from letters import SORT, Letters, NoModify
from hestia_common.module_kit import Store
from test_letters import FakeHub, RULES, mail, sorted_as
from things import PURCHASES, Things

pytestmark = pytest.mark.unit


@pytest.fixture()
def hub():
    return FakeHub()


@pytest.fixture()
def letters(hub):
    return Letters(Store(hub, "iris-store", name="iris"), hub, lambda: RULES)


def test_what_was_read_well_becomes_read_in_the_mailbox(letters, hub):
    hub.inbox = [mail("a", "Anna <anna@example.it>", "Thursday?"), mail("p", "PayPal <service@paypal.it>", "Receipt"), mail("q", "PayPal <service@paypal.it>", "Other"),
                 mail("s", "Bank <no-reply@bank.example>", "New sign-in"), mail("m", "Luca <luca@example.it>", "Photos")]
    hub.answers[SORT] = sorted_as((1, "person", True, "asks"), (2, "notice", False, "sign-in"), (3, "person", False, "photos"))
    letters.sync(force=True)
    assert hub.changes == [("read", ["s"])]                       # the persons wait for the owner, PayPal for the module that reads it
    letters.reported("plutus", [{"id": "p", "ok": True}, {"id": "q", "ok": False, "why": "No amount in it"}])
    assert hub.changes[1:] == [("read", ["p"])]
    rows = {x["id"]: letters.view(x) for x in letters.store.items("letter")}
    assert rows["q"]["unread"] and rows["q"]["unread_why"] == "No amount in it" and not rows["p"]["unread"]
    assert letters.unread() == 3
    letters.change(["p"], "unread")                               # the owner wants it unread: nobody touches it again
    letters.reported("plutus", [{"id": "p", "ok": True}])
    assert hub.changes[-1] == ("unread", ["p"])


def test_without_the_permission_it_holds_here_and_is_told_later(letters, hub):
    hub.inbox, hub.may_change = [mail("a", "Anna <anna@example.it>", "One")], False
    letters.sync(force=True)
    assert letters.change(["a"], "read")["in_mailbox"] is False and letters.unread() == 0
    letters.sync(force=True)
    assert letters.unread() == 0
    with pytest.raises(NoModify):
        letters.change(["a"], "archive")
    hub.may_change = True
    letters.sync(force=True)
    assert hub.changes == [("read", ["a"])] and letters.store.items("change") == []


def test_archive_bin_and_back(letters, hub):
    hub.inbox = [mail("a", "Anna <anna@example.it>", "One"), mail("b", "Bob <bob@example.it>", "Two")]
    letters.sync(force=True)
    out = letters.change(["a", "b"], "trash")
    assert out["back"] == "untrash" and letters.today()["arrived"] == 0
    letters.change(["a", "b"], out["back"])
    assert letters.today()["arrived"] == 2


def test_the_first_look_takes_the_month_then_only_what_is_new(letters, hub):
    hub.inbox = [mail("a", "Anna <anna@example.it>", "One")]
    hub.archived = [mail(f"o{n}", "Shop <hi@shop.example>", "Order", hours=24 * 20, labels=()) for n in range(150)]
    for m in hub.archived:
        m["labels"] = ["CATEGORY_UPDATES"]
    letters.sync(force=True)
    assert len(letters.store.items("letter")) == 151 and letters.today()["arrived"] == 1
    hub.archived.append(mail("late", "Shop <hi@shop.example>", "Order", labels=("CATEGORY_UPDATES",)))
    letters.sync(force=True)
    assert len(letters.store.items("letter")) == 151


def test_the_owner_sees_the_mail_drawn_and_it_becomes_read(letters, hub):
    hub.inbox = [{**mail("a", "Shop <hi@shop.example>", "One"), "html": "<p>Hi</p><img src='https://shop.example/x.png'><script>x</script>"}]
    letters.sync(force=True)
    d = letters.open("a", look=True)
    assert d["blocked"] == 1 and "<script" not in d["page"] and "shop.example/x.png" not in d["page"] and hub.changes == [("read", ["a"])]
    letters.pictures = lambda: ["hi@shop.example"]
    assert "https://shop.example/x.png" in letters.open("a", look=True)["page"]


def test_a_parcel_out_for_delivery_is_a_step_of_its_path():
    t = {"id": "t", "mails": [{"id": "a", "stage": "shipped", "day": "2026-12-20"}, {"id": "b", "stage": "arriving", "day": "2026-12-22"}], "shipped_on": "2026-12-20", "expected": "2026-12-23"}
    seen = Things.view(t)
    assert seen["state"] == "arriving" and seen["path"][-1] == {"stage": "arriving", "on": "2026-12-23"}
    assert [p["stage"] for p in Things.view({**t, "delivered_on": "2026-12-23"})["path"]] == ["shipped", "delivered"]


# ── one purchase, many mails ─────────────────────────────────────────────────
BODIES = {"o": "Order 4471-208 confirmed. Wool jumper, blue, M. Total 64,90 EUR", "p": "You paid 64,90 EUR to Nordia Payments GmbH", "s": "Order 4471-208 left. Parcel AB12345678",
          "d": "Parcel AB12345678 was delivered", "x": "You paid 64,90 EUR to Other Shop"}
FACTS = {"o": {"stage": "ordered", "shop": "Nordia SE", "order": "4471-208", "amount": 64.9, "items": ["Wool jumper, blue, M"], "space": "wardrobe"},
         "p": {"stage": "paid", "shop": "Nordia Payments GmbH", "amount": 64.9}, "s": {"stage": "shipped", "shop": "Nordia", "order": "4471-208", "tracking": "AB12345678"},
         "d": {"stage": "delivered", "shop": "", "tracking": "AB12345678"}, "x": {"stage": "paid", "shop": "Other Shop", "amount": 64.9, "order": "99999999"}}


@pytest.mark.parametrize("order", ["opsdx", "dspox"])
def test_the_mails_of_a_purchase_are_one_thing(letters, hub, order):
    for n, i in enumerate(order):
        letters.store.upsert("letter", i, {"at": f"2026-12-2{'opsdx'.index(i)}T10:00:00+00:00", "who": "x", "address": "x@x", "subject": "s", "words": "", "kind": "package"})
    asked, rung = [], []

    def ask(use, prompt):
        assert use == PURCHASES
        asked.append(prompt)
        if "--- mail" not in prompt:
            return {"mails": []}
        mails = [next(i for i, b in BODIES.items() if b in part) for part in prompt.split("--- mail ")[1:]]
        return {"mails": [{"n": n, **FACTS[i]} for n, i in enumerate(mails, 1)]}

    things = Things(letters.store, ask, lambda i: {"body": BODIES[i]}, tell=rung.append)
    things.read()
    both = {len(t["mails"]): t for t in things.list(days=400)}
    assert set(both) == {4, 1}
    t = both[4]
    assert (t["shop"], t["space"], t["state"], t["amount"], t["items"]) == ("Nordia", "wardrobe", "delivered", 64.9, ["Wool jumper, blue, M"])
    assert [s["stage"] for s in t["path"]] == ["ordered", "paid", "shipped", "delivered"] and t["ordered_on"] == "2026-12-20" and t["tracking"] == "AB12345678"
    assert things.of("x")["order_id"] == ""                       # a number that is not in the mail is made up: thrown away
    assert things.of("d")["id"] == t["id"] and len(rung) == 1
    n = len(asked)
    things.read()
    assert len(asked) == n                                         # read once


def test_a_model_that_does_not_answer_leaves_the_mails_for_later(letters):
    letters.store.upsert("letter", "o", {"at": "2026-12-20T10:00:00+00:00", "who": "x", "address": "x@x", "subject": "s", "kind": "package"})

    def ask(use, prompt):
        raise ValueError("no model")
    things = Things(letters.store, ask, lambda i: {"body": BODIES[i]})
    assert things.read() == 0 and len(things._todo()) == 1


def test_whoever_asked_is_rung_when_more_is_known():
    from dispatch import Dispatcher
    calls = []
    d = Dispatcher(lambda *a, **k: calls.append((a, k.get("body"))) or (200, {"rows": []}))
    d.register("plutus", [{"key": "paypal", "path": "/api/finance/mail", "domain": "finance", "senders": ["paypal.it"], "things": True, "backfill_days": 0},
                          {"key": "other", "path": "/x", "domain": "y", "senders": ["a.it"], "backfill_days": 0}])
    d.ring_things(["t1"])
    rings = [b for a, b in calls if a[0] == "plutus"]
    assert len(rings) == 1 and rings[0]["things"] == ["t1"] and json.dumps(rings[0])
