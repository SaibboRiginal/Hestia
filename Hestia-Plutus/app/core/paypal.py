"""PayPal mails → what they say about money (deterministic first; Oracle only when a money mail is not understood).

PayPal writes for a payment, an authorization, a refund and money received, and also for news that are not money: an order
shipped or delivered, the monthly statement, money on hold, offers. News repeat the amount of the purchase, with another
code and the day of the news: they are told apart here and never become an expense (docs/work/2027-01-01-mail-and-expenses).
The text comes clean from Hecate, the cells of a table with « | » between them. No real receipts in the repo: the tests use
invented ones with the shape of PayPal's templates.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from hestia_common import mail_text
from hestia_common.i18n import word_regex, word_set, words

from .catalog import find_currency, parse_amount, shop_name

# kind, words of the subject/body (every language). The first match wins.
_KINDS = [("refund", word_regex("{0}", "plutus.paypal.refund")),
          ("received", word_regex("{0}", "plutus.paypal.received")),
          ("payment", word_regex("{0}", "plutus.paypal.payment"))]
_NEWS = word_regex("{0}", "plutus.paypal.news")
_DELIVERED, _SHIPPED = word_regex("{0}", "plutus.paypal.delivered"), word_regex("{0}", "plutus.paypal.shipped")
_AUTHORIZED = word_regex("{0}", "plutus.paypal.authorized")
_OFFERS = re.compile(r"@(?:[\w-]+\.)*(?:news|mail|info|promo|offers?)\.paypal\.", re.I)

_MONEY_HINT = word_regex("{0}", "plutus.money_hint")

_MONEY = r"(-?\s*[€$£]?\s*\d[\d.,']*\s*(?:€|EUR|USD|GBP|\$|£)?)"
_MERCHANT_RES = [re.compile(p, re.I) for p in words("plutus.paypal.merchant")]
# One label at a time, the surest first: «you paid 80,88 €» before the first amount of a table (the postage, the subtotal).
_AMOUNT_RES = [re.compile(rf"(?<!\w)(?:{w})(?!\w)[^\d€$£-]{{0,30}}{_MONEY}", re.I)
               for key in ("amount_label", "amount_cell") for w in words(f"plutus.paypal.{key}")]
_ANY_AMOUNT = re.compile(r"([€$£]\s*\d[\d.,']*\s*(?:EUR|USD|GBP)?|(?<!\d)\d[\d.,']{0,20}\s*(?:€|EUR|USD|GBP))", re.I)
_GAP = r"\s*[:|\n#]?\s*"
_TXN_RE = word_regex(rf"(?:{{0}}){_GAP}([A-Z0-9]{{{{10,20}}}})(?!\w)", "plutus.paypal.transaction_id")
_ORDER_RE = word_regex(rf"(?:{{0}}){_GAP}([A-Z0-9][A-Z0-9-]{{{{4,40}}}})", "plutus.paypal.order_id")
_TRACK_RE = word_regex(rf"(?:{{0}}){_GAP}([A-Z0-9]{{{{8,40}}}})", "plutus.paypal.tracking")
_DAY_RE = word_regex(r"(?:{0})\s*[:|\n]?\s*(\d{{1,2}}[/.-]\d{{1,2}}[/.-]\d{{2,4}}|\d{{1,2}}\s+[^\W\d]{{3,12}}\.?\s+\d{{4}}|[^\W\d]{{3,12}}\.?\s+\d{{1,2}},?\s+\d{{4}})",
                     "plutus.paypal.day_label")
_ITEM_RE = re.compile(rf"^([^|\n]{{3,160}}?) \| (?:[^|\n]{{0,60}} \| ){{1,4}}(?:[€$£]\s*\d[\d.,']*|\d[\d.,']*\s*(?:€|EUR|USD|GBP|\$|£))(?: [A-Z]{{3}})?$", re.M)
_NOT_ITEM = word_regex(r"^(?:{0})\b", "plutus.paypal.not_item")


def looks_like_money(subject: str, body: str = "") -> bool:
    return bool(_MONEY_HINT.search(subject or "") or _MONEY_HINT.search((body or "")[:400]))


def clean(body: str) -> str:
    """The text of a mail; one stored before the mails came clean still has its code."""
    return mail_text.to_text(body) if mail_text.looks_html(body) else body or ""


def is_news(subject: str, body: str = "", sender: str = "") -> bool:
    """Something about a purchase or an offer, not money that moved."""
    return bool(_OFFERS.search(sender or "") or _NEWS.search(subject or ""))


def _month(name: str) -> int:
    low = name.lower()
    return next((n for n in range(1, 13) if any(low == w or low[:3] == w[:3] and w.startswith(low.rstrip(".")) for w in word_set(f"date.month.{n}"))), 0)


def read_day(text: str) -> date | None:
    """«6 dic 2026», «Dec 6, 2026», «06/12/2026» after the word that says it is the day."""
    for m in _DAY_RE.finditer(text or ""):
        raw = m.group(1)
        numbers, names = re.findall(r"\d+", raw), re.findall(r"[^\W\d]+", raw)
        try:
            if names:
                return date(int(numbers[1]), _month(names[0]), int(numbers[0]))
            y = int(numbers[2])
            return date(y + 2000 if y < 100 else y, int(numbers[1]), int(numbers[0]))
        except (ValueError, IndexError):
            continue
    return None


def _clean_merchant(m: str) -> str:
    m = re.sub(r"\s+", " ", m or "").strip(" :,\"'")
    if re.search(r"(?:\.{2,}|…)$", m):                     # cut in the middle of a word: that piece goes
        m = re.sub(r"\s+\S*?(?:\.{2,}|…)$", "", m)
    m = word_regex(r"\s+(?:{0})\s+[-€$£]?\s*\d.*$", "plutus.paypal.amount_for").sub("", m)
    return shop_name(m)


def _merchant(subject: str, body: str) -> str:
    # «SHOP NAME: 36,20 € EUR» = the subject of an authorization
    m = re.match(r"^(.{2,80}?):\s*[€$£]?\s*\d[\d.,]*", subject)
    found = [_clean_merchant(m.group(1))] if m else []
    found += [_clean_merchant(m.group(1)) for where in (subject, body) for rx in _MERCHANT_RES if (m := rx.search(where))]
    found = [f for f in found if f and not re.fullmatch(r"[\d.,\s€$£]+", f)]
    if not found:
        return ""
    return found[0]


def items(body: str) -> list[str]:
    """What was bought: rows of the table «name | price | how many | amount»."""
    out = []
    for m in _ITEM_RE.finditer(body):
        name = m.group(1).strip()
        if not _NOT_ITEM.search(name) and re.search(r"[^\W\d]{3}", name) and name not in out:
            out.append(name[:120])
    return out[:12]


def parse(subject: str, body: str, sender: str = "") -> dict[str, Any] | None:
    """``{kind, amount (signed), currency, merchant, txn_id, order_id, tracking, day, items, authorized}``; kind ``news``
    (with ``stage`` shipped | delivered | "") = nothing to write down. None when it is not a mail we understand.
    Payment → negative, refund/received → positive."""
    subject, body = subject or "", clean(body)
    text = f"{subject}\n{body}"
    first = lambda rx: (m.group(1).upper() if (m := rx.search(body)) else "")          # noqa: E731
    more = {"order_id": first(_ORDER_RE), "tracking": first(_TRACK_RE), "day": read_day(body)}
    amount, currency = None, ""
    for rx in (*_AMOUNT_RES, _ANY_AMOUNT):
        for m in rx.finditer(text):
            value = parse_amount(m.group(1))
            if value is not None and abs(value) > 0:
                amount, currency = abs(value), find_currency(m.group(1), find_currency(text[m.end():m.end() + 8], find_currency(text)))
                break
        if amount is not None:
            break
    txn = _TXN_RE.search(text)
    base = {"currency": currency, "merchant": _merchant(subject, body) or "PayPal", "txn_id": txn.group(1).upper() if txn else "", **more}
    if is_news(subject, body, sender):
        stage = "delivered" if _DELIVERED.search(subject) else "shipped" if _SHIPPED.search(subject) else ""
        return {"kind": "news", "stage": stage, "amount": -amount if amount else 0, **base}
    # The subject decides: the text of a receipt also talks about refunds one could ask for.
    kind = next((k for part in (subject, text) for k, rx in _KINDS if rx.search(part)), None)
    if not kind or amount is None:
        return None
    return {"kind": kind, "amount": -amount if kind == "payment" else amount, **base,
            "items": items(body) if kind == "payment" else [], "authorized": bool(_AUTHORIZED.search(text)) and kind == "payment"}
