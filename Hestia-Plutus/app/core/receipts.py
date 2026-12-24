"""Photographed receipts → expenses (dossier docs/work/2026-12-24-photos-to-the-right-place).

Oracle reads the fields, this module decides: a new expense with the picture of its receipt, or, when the same payment is
already known (told in chat, by mail, by the phone, by a statement), only the picture on that row. Never counted twice.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from hestia_common.display import money
from hestia_common.i18n import t as tr

from . import catalog
from .service import NotFound, Plutus, _d

logger = logging.getLogger("hestia_plutus.receipts")

MIMES = ["image/jpeg", "image/png", "image/webp", "application/pdf"]
ABOUT = "the receipt of something already paid: till or card slip, restaurant bill, paid invoice, order confirmation with the total"
FIELDS = ('"shop": its name, "date": when it was paid, "total": number actually paid, "currency": ISO code, "bought": what was bought '
          'in a few words, in the language of the receipt, "category": one of '
          + "|".join(c[0] for c in catalog.CATEGORIES if c[4] == "expense"))


class Receipts:
    def __init__(self, plutus: Plutus, hub):
        self.p, self.hub = plutus, hub

    def add(self, blob_id: str, fields: dict, filename: str = "") -> dict:
        """Answer for Oracle's hand-off: ``{handled, text, title, undo}``; ``read: false`` = no total, nothing saved."""
        amount = catalog.parse_amount(fields.get("total"))
        if not amount:
            return {"handled": True, "read": False,
                    "text": tr("I couldn't read the total on this receipt. Tell me how much and where, and I'll write it down.")}
        amount, today = abs(amount), self.p.today()
        when = _d(fields.get("date"))
        if not when or when > today or when < today - timedelta(days=3650):
            when = today
        shop = str(fields.get("shop") or "").strip()[:120]
        bought = str(fields.get("bought") or "").strip()[:300]
        currency = self.p._currency(fields.get("currency"))
        known = self._same(amount, currency, when, shop)
        if known and known.get("receipt"):
            return {"handled": True, "title": known.get("merchant") or tr("Receipt"),
                    "text": tr("I already have this receipt: {0}. I add nothing.", self._line(known))}
        picture = self._keep(blob_id, filename or shop)
        if known:
            self.p._again(known, receipt=picture, merchant=known.get("merchant") or shop,
                          description=known.get("description") or bought)
            logger.info("event=plutus_receipt_attached tx=%s source=%s", known["id"], known.get("source"))
            return {"handled": True, "transaction_id": known["id"], "title": self._line({**known, "merchant": known.get("merchant") or shop}),
                    "undo": {"method": "DELETE", "path": f"/api/finance/transactions/{known['id']}/receipt"},
                    "text": tr("This payment was already among your expenses: {0}. I put the receipt on it.",
                               self._line({**known, "merchant": known.get("merchant") or shop}))}
        category = self.p.categorize(shop, bought) or self.p.resolve_category(str(fields.get("category") or ""))
        tx = self.p.add_tx({"amount": amount, "type": "expense", "date": when.isoformat(), "merchant": shop, "description": bought,
                            "currency": currency, "category": category, "receipt": picture}, source="receipt")
        return {"handled": True, "transaction_id": tx["id"], "title": self._line(tx),
                "undo": {"method": "DELETE", "path": f"/api/finance/transactions/{tx['id']}"},
                "text": tr("Added to your expenses: {0}, in «{1}».", self._line(tx), tr(tx["category_label"]))}

    def _line(self, t: dict) -> str:
        d = _d(t["date"])
        return ", ".join(x for x in (t.get("merchant"), money(abs(t["amount"]), currency=t.get("currency") or "EUR"),
                                     f"{d.day:02d}/{d.month:02d}/{d.year}") if x)

    def _same(self, amount: float, currency: str, when, shop: str) -> dict | None:
        """The row of this very payment: same amount, same day; some days apart only when the shop has the same name."""
        window = max(0, int(self.p.setting("plutus.link.window_days", 3)))
        words = {w for w in catalog.norm_merchant(shop).split() if len(w) > 2}
        best = None
        for t in self.p._tx_rows():
            if t["amount"] >= 0 or abs(-t["amount"] - amount) > 0.01 or t.get("currency") != currency or t.get("linked_to"):
                continue
            gap = abs((_d(t["date"]) - when).days)
            theirs = {w for w in catalog.norm_merchant(t.get("merchant")).split() if len(w) > 2}
            named = bool(words and theirs and (words <= theirs or theirs <= words))      # «Bar Sole» is not «Bar Luna»
            if t.get("receipt") and not (named and gap == 0):
                continue                             # it has its own receipt: this is another purchase
            if gap == 0 or named and gap <= window:
                rank = (gap, not named)
                if best is None or rank < best[0]:
                    best = (rank, t)
        return best[1] if best else None

    def _keep(self, blob_id: str, name: str) -> str | None:
        """Our own copy: the one of the chat goes away with the chat."""
        try:
            got = self.hub.ok("archive", "GET", f"api/blobs/{blob_id}/base64", timeout=20) or {}
            meta = self.hub.ok("archive", "POST", "api/blobs", timeout=20, body={
                "owner_module": "plutus", "content_type": got.get("mime") or "image/jpeg", "data_base64": got.get("data_b64") or "",
                "meta": {"name": name[:120], "kind": "receipt"}}) or {}
            return meta.get("blob_id")
        except Exception as exc:  # noqa: BLE001 — the expense matters more than its picture
            logger.warning("[🔄] event=plutus_receipt_not_kept error=%s fallback=no_picture", exc)
            return None

    def file(self, id: str) -> dict:
        t = self.p.get("tx", id)
        if not t.get("receipt"):
            raise NotFound(tr("no receipt here"))
        got = self.hub.ok("archive", "GET", f"api/blobs/{t['receipt']}/base64", timeout=20) or {}
        mime = got.get("mime") or "image/jpeg"
        return {"name": f"{catalog.slug(t.get('merchant')) or 'receipt'}-{t['date']}.{mime.split('/')[-1]}", "mime": mime,
                "data_b64": got.get("data_b64")}

    def remove(self, id: str) -> dict:
        """Only the receipt: the expense stays."""
        t = self.p.get("tx", id)
        self.p._again(t, receipt=None)
        self.p.drop_receipt(t)
        return self.p.tx_view(self.p.get("tx", id))
