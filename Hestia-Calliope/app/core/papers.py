"""Papers photographed or sent in chat → documents in a folder by kind, with the facts that matter
(dossier docs/work/2026-12-24-photos-to-the-right-place). Oracle reads the fields, the original is kept as it is.
"""
from __future__ import annotations

import logging
import re
from datetime import date, timedelta

from hestia_common.display import money
from hestia_common.i18n import month_name, t as tr
from hestia_common.module_kit import NotFound, typed_number

logger = logging.getLogger("hestia_calliope.papers")

KINDS = {"bill": "Bills", "contract": "Contracts", "warranty": "Warranties", "health": "Health papers", "public": "Taxes and public offices",
         "home": "Home papers", "work": "Work papers", "identity": "Identity papers", "letter": "Letters", "other": "Other papers"}
MIMES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "application/pdf": "pdf"}
ABOUT = ("a paper worth keeping: bill or invoice still to pay, contract, insurance, warranty, medical report, certificate, tax form, "
         "official letter, identity document, ticket")
FIELDS = ('"title": what it is in a few words with who sent it, "kind": one of ' + "|".join(KINDS) + ', "from": who sent it, '
          '"date": date on it, "amount": number to pay, "currency": ISO code, "due": date to pay by, or when it ends or expires, '
          '"summary": the important facts in one or two sentences. Title and summary in the language of the paper')


def _day(value) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _said(d: date) -> str:
    return f"{d.day} {month_name(d.month).lower()} {d.year}"


class Papers:
    def __init__(self, docs, hub, today=date.today):
        self.docs, self.hub, self.today = docs, hub, today

    def add(self, blob_id: str, fields: dict, filename: str = "") -> dict:
        """Answer for Oracle's hand-off: ``{handled, text, title, undo, more}``; ``read: false`` = not a word could be read."""
        title = re.sub(r"\s+", " ", str(fields.get("title") or "")).strip()[:120]
        if not title:
            return {"handled": True, "read": False, "text": tr("I couldn't read this paper. Tell me what it is and I'll keep it.")}
        try:
            got = self.hub.ok("archive", "GET", f"api/blobs/{blob_id}/base64", timeout=30) or {}
        except Exception as exc:
            raise NotFound(tr("file not found")) from exc
        mime = str(got.get("mime") or "image/jpeg")
        kind = str(fields.get("kind") or "").strip().lower()
        kind = kind if kind in KINDS else "other"
        amount, due = typed_number(fields.get("amount")), _day(fields.get("due"))
        facts = {"kind": kind, "from": str(fields.get("from") or "").strip()[:80], "date": str(_day(fields.get("date")) or ""),
                 "amount": round(abs(amount), 2) if amount else None, "currency": str(fields.get("currency") or "EUR").strip().upper()[:3] or "EUR",
                 "due": str(due or ""), "summary": str(fields.get("summary") or "").strip()[:600]}
        facts = {k: v for k, v in facts.items() if v}
        rec, new = self.docs.paper(title, got.get("data_b64") or "", MIMES.get(mime, "jpg"), mime, tr(KINDS[kind]), facts)
        if not new:
            return {"handled": True, "title": rec["title"], "text": tr("I already have this paper: «{0}», in Documents. I add nothing.", rec["title"])}
        logger.info("event=calliope_paper_kept kind=%s due=%s", kind, bool(due))
        bits = [money(facts["amount"], currency=facts["currency"]) if facts.get("amount") else "",
                (tr("to pay by {0}", _said(due)) if kind == "bill" else tr("until {0}", _said(due))) if due else ""]
        said = ", ".join(b for b in bits if b)
        text = tr("Kept in Documents, folder «{0}»: {1}.", tr(KINDS[kind]), title + (f" ({said})" if said else ""))
        return {"handled": True, "document_id": rec["id"], "title": title, "text": text + (f"\n\n{facts['summary']}" if facts.get("summary") else ""),
                "undo": {"method": "DELETE", "path": f"/api/office/{rec['id']}"}, "more": self._remind(title, kind, due, said)}

    def _remind(self, title: str, kind: str, due: date | None, said: str) -> list[dict]:
        """One tap for a reminder: two days before the date, at nine; tomorrow when it is closer; none when it is over."""
        today = self.today()
        if not due or due <= today:
            return []
        on = max(due - timedelta(days=2), today + timedelta(days=1))
        return [{"tool": "reminder_add", "label": tr("Remind me on {0}", _said(on)),
                 "args": {"title": tr("To pay: {0}", title) if kind == "bill" else title, "start": f"{on.isoformat()}T09:00:00", "note": said}}]
