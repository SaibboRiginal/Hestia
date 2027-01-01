"""Outbox: no email leaves without the owner's tap (dossier docs/work/2026-12-23-nothing-leaves-without-ok).

``POST /api/email/send`` sends nothing: whoever calls it (chat, Telegram form, external AI, routine, module) only
**prepares** an email. The owner reads recipient, subject and the whole text on a Hermes card and taps «Send».

- The card's buttons carry a one-time ``code``. Only Hermes has it: clients see button labels, the model and the
  caller never get it, the outbox keeps only its hash.
- ``waiting → approved → sending → sent`` (or ``cancelled``). What is sent is the stored text, the one on the card:
  nobody can change it in between.
- Hecate, which owns the mailbox, accepts only ``{id, code}`` and collects the text here once (``release``), so
  calling Hecate directly sends nothing either.
- A failure before Hecate collected the text puts the email back to ``waiting`` (the card can be tapped again).
  After that the outcome is unknown: it is never sent a second time.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import logging
import secrets
import threading
from datetime import datetime, timezone
from typing import Any, Callable
from uuid import uuid4

from hestia_common import failures
from hestia_common.i18n import t as tr  # fixed texts in the owner's language
from hestia_common.reminders import reminder_event

logger = logging.getLogger("hestia_iris.outbox")

HubCall = Callable[..., tuple[int, Any]]
KIND = "outbox"


class OutboxError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def _hash(code: str) -> str:
    return hashlib.sha256(str(code or "").encode()).hexdigest()


def _line(value: str) -> str:
    """One header line: a line break in recipient or subject could hide a second recipient."""
    return " ".join(str(value or "").split())


class Outbox:
    def __init__(self, hub: HubCall):
        self.hub = hub
        self.rows: dict[str, dict] = {}
        self._lock = threading.RLock()

    # ── storage (Archive iris-store, survives a restart) ─────────────────────
    def _save(self, row: dict) -> bool:
        if row["state"] in ("sent", "cancelled"):
            row["body"] = ""        # closed: the copy in the mailbox is the one that stays, not a second one here
        status, _ = self.hub("archive", "PUT", "api/iris-store/records", timeout=10, body={"rows": [{
            "kind": KIND, "id": row["id"], "ref_id": row["state"], "data": dict(row),
            "updated_at": datetime.now(timezone.utc).isoformat(), "deleted": False}]})
        if not status or status >= 400:
            logger.warning("[🔄] event=outbox_store_failed id=%s status=%s", row["id"], status)
            return False
        return True

    def _find(self, email_id: str) -> dict:
        row = self.rows.get(email_id)
        if row is None:
            status, payload = self.hub("archive", "GET", "api/iris-store/records",
                                       query={"kind": KIND, "limit": 5000}, timeout=10)
            if not status or status >= 400 or not isinstance(payload, dict):
                raise OutboxError(503, failures.of_answer(status or 503, payload, archive=True).text)
            for r in payload.get("rows") or []:
                if not r.get("deleted"):
                    self.rows.setdefault(r["id"], dict(r.get("data") or {}))
            row = self.rows.get(email_id)
        if row is None:
            raise OutboxError(404, tr("This email is no longer waiting."))
        return row

    def _checked(self, email_id: str, code: str) -> dict:
        row = self._find(email_id)
        if not code or not hmac.compare_digest(row.get("code_hash") or "", _hash(code)):
            logger.warning("event=outbox_refused id=%s reason=code", email_id)
            raise OutboxError(403, tr("Only you can send an email, from the card that shows it."))
        return row

    # ── prepare ──────────────────────────────────────────────────────────────
    def prepare(self, to: str, subject: str, body: str, *, reply_to: str = "", thread_id: str = "", in_reply_to: str = "",
                why: str = "") -> dict:
        """Keep the email and ask the owner. Nothing is sent. Without a card to see there is no email.
        ``why``: the reason, for the owner only: it is on the card, never in the email.
        An answer also keeps the mail answered (``reply_to``) and its conversation."""
        to, subject = _line(to), _line(subject)
        if "@" not in to:
            raise OutboxError(422, tr("The recipient's address is missing."))
        code = secrets.token_urlsafe(24)
        row = {"id": uuid4().hex, "to": to, "subject": subject, "body": str(body or ""), "state": "waiting",
               "reply_to": reply_to, "thread_id": thread_id, "in_reply_to": in_reply_to, "code_hash": _hash(code), "created_at": datetime.now(timezone.utc).isoformat()}
        if not self._save(row):
            raise OutboxError(503, tr("I couldn't prepare the email: nothing was sent."))
        with self._lock:
            self.rows[row["id"]] = row

        def button(action: str, label: str, style: str) -> dict:
            return {"id": action, "label": label, "style": style, "resolves": True, "service": "iris",
                    "method": "POST", "path": f"/api/email/outbox/{row['id']}/answer",
                    "body": {"code": code, "action": action, "client": "<client>"}}
        text = tr("To: <b>{0}</b>\nSubject: <b>{1}</b>", html.escape(to), html.escape(subject)) + \
            (f"\n{tr('Why: {0}', html.escape(_line(why)[:300]))}" if why.strip() else "") + "\n\n" + html.escape(row["body"])
        status, _ = self.hub("hermes", "POST", "api/events/ingest", timeout=15, body=reminder_event(
            module="iris", domain="email", key=f"iris.outbox.{row['id']}", kind="iris.outbox",
            title=tr("Do I send this email?"), text=text, page="email", level="warning",
            actions=[button("send", tr("Send"), "primary"), button("cancel", tr("Don't send"), "default")]))
        if not status or status >= 400:
            row["state"] = "cancelled"
            self._save(row)
            raise OutboxError(503, tr("I couldn't ask you to confirm the email: nothing was sent."))
        logger.info("event=outbox_waiting id=%s", row["id"])
        return row

    # ── the owner's answer ───────────────────────────────────────────────────
    def answer(self, email_id: str, code: str, action: str, send: Callable[[str, str], dict]) -> dict:
        """``send(id, code)`` asks Hecate, which collects the text with ``release``."""
        with self._lock:
            row = self._checked(email_id, code)
            if row["state"] != "waiting":
                raise OutboxError(409, tr("Already sent.") if row["state"] == "sent"
                                  else tr("This email is no longer waiting."))
            if action not in ("send", "cancel"):
                raise OutboxError(422, "action: send | cancel")
            row["state"] = "approved" if action == "send" else "cancelled"
            self._save(row)
        if action == "cancel":
            logger.info("event=outbox_cancelled id=%s", email_id)
            return {"status": "ok", "message": tr("Not sent.")}
        try:
            send(email_id, code)
        except Exception:
            with self._lock:
                collected = row["state"] != "approved"
                row["state"] = "unknown" if collected else "waiting"
                self._save(row)
            logger.warning("[🔄] event=outbox_send_failed id=%s state=%s", email_id, row["state"])
            if collected:
                raise OutboxError(409, tr("The mailbox gave an error: check the sent mail before writing it again."))
            raise
        with self._lock:
            row["state"] = "sent"
            self._save(row)
        logger.info("event=outbox_sent id=%s", email_id)
        return {"status": "ok", "message": tr("Email sent."), "reply_to": row.get("reply_to") or ""}

    def release(self, email_id: str, code: str) -> dict:
        """The approved text, once, for the mailbox owner."""
        with self._lock:
            row = self._checked(email_id, code)
            if row["state"] != "approved":
                raise OutboxError(409, "email not approved or already collected")
            row["state"] = "sending"
            if not self._save(row):   # not written down = after a restart it could leave twice
                row["state"] = "approved"
                raise OutboxError(503, "outbox not writable")
        return {k: row.get(k) or "" for k in ("to", "subject", "body", "thread_id", "in_reply_to")}
