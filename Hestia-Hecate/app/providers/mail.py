"""Mail gateway — Gmail via the Google OAuth token only (no IMAP / app passwords).

Iris (email domain) reaches mail only through Hecate; the mail watcher (core.mail_watch) is the
one place that looks for new mail. Read needs scope gmail.readonly, send needs gmail.send (both in
the default GOOGLE_OAUTH_SCOPES).
"""
from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Any

from providers.google import GoogleMailApiOff, GoogleMailAuthError, GoogleMailProvider, is_revoked, is_transient

RETRY_SECONDS = 60


class MailUnavailable(Exception):
    """Gmail cannot serve the request (``auth_required`` → offer re-auth)."""

    def __init__(self, message: str, auth_required: bool = False):
        super().__init__(message)
        self.auth_required = auth_required


def _refused(exc: Exception) -> MailUnavailable:
    return MailUnavailable(str(exc), auth_required=not is_transient(exc))


class MailGateway:
    def __init__(self) -> None:
        self._gmail: GoogleMailProvider | None = None
        self._built_at = 0.0
        self._refusal = ""
        self._lock = threading.Lock()

    def gmail(self) -> GoogleMailProvider:
        with self._lock:
            # Not available when it was built (no network at start-up, Google away): tried again, not for ever off.
            stale = (self._gmail is not None and not self._gmail.is_available()
                     and is_transient(getattr(self._gmail, "_init_error", "")) and time.monotonic() - self._built_at > RETRY_SECONDS)
            if self._gmail is None or stale:
                self._gmail = GoogleMailProvider()
                self._built_at = time.monotonic()
            return self._gmail

    def reset(self) -> None:
        """Rebuild Gmail on next use (new token / scopes)."""
        with self._lock:
            self._gmail = None

    def note(self, exc: Exception | None = None) -> None:
        """What Gmail answered last (``None`` = it worked): a saved access can be there and still be refused."""
        if exc is None:
            self._refusal = ""
        elif isinstance(exc, GoogleMailApiOff):
            self._refusal = "api_off"
        elif (isinstance(exc, GoogleMailAuthError) and not is_transient(exc)) or is_revoked(exc):
            self._refusal = "access"

    def trouble(self) -> str:
        """Why the mail cannot be read: ``""`` (it can, or Google is only away) · ``scope`` (Google is linked without
        the mail) · ``api_off`` (Gmail API not enabled in the project) · ``access`` (to link again)."""
        gmail = self.gmail()
        if gmail.is_available():
            return self._refusal
        if is_transient(gmail._init_error):
            return ""
        return "scope" if gmail.scope_missing else "access"

    def _problem(self, exc: Exception, what: str) -> MailUnavailable:
        """Access taken back by Google while running = to link again; anything else = to try again."""
        self.note(exc)
        revoked = is_revoked(exc)
        if revoked:
            self.reset()
        return MailUnavailable(f"{what}: {exc}", auth_required=revoked)

    def status(self) -> dict[str, Any]:
        gmail = self.gmail()
        return {"backend": "gmail_api" if gmail.is_available() else None,
                "gmail_api": gmail.status(), "can_send": gmail.can_send}

    def search(self, q: str = "", since: datetime | None = None, limit: int = 50, full: bool = True) -> tuple[list[dict], str]:
        gmail = self.gmail()
        if not gmail.is_available():
            error = gmail._init_error or "Gmail not authorized"
            raise MailUnavailable(error, auth_required=not is_transient(error))
        try:
            rows = gmail.list_messages(q=q, limit=limit, since=since, full=full)
            self.note()
            return rows, "gmail_api"
        except GoogleMailAuthError as exc:
            self.note(exc)
            self.reset()
            raise MailUnavailable(str(exc), auth_required=True)
        except Exception as exc:
            raise self._problem(exc, "Gmail API error")

    def get(self, message_id: str) -> dict | None:
        gmail = self.gmail()
        try:
            if not message_id.startswith("<") and "@" not in message_id:
                return gmail.get_message(message_id)
            rows, _ = self.search(q=f"rfc822msgid:{message_id.strip('<>')}", limit=5)
            return rows[0] if rows else None
        except MailUnavailable:
            raise
        except GoogleMailAuthError as exc:
            self.note(exc)
            raise _refused(exc)
        except Exception as exc:
            raise self._problem(exc, "Gmail API error")

    def thread(self, thread_id: str) -> list[dict]:
        try:
            return self.gmail().get_thread(thread_id)
        except GoogleMailAuthError as exc:
            self.note(exc)
            raise _refused(exc)
        except Exception as exc:
            raise self._problem(exc, "Gmail API error")

    def send(self, to: str, subject: str, body: str, thread_id: str = "", in_reply_to: str = "") -> tuple[dict, str]:
        gmail = self.gmail()
        try:
            return gmail.send(to, subject, body, thread_id=thread_id, in_reply_to=in_reply_to), "gmail_api"
        except GoogleMailAuthError as exc:
            raise MailUnavailable(f"{exc} — re-authorize Google to grant gmail.send", auth_required=True)
        except Exception as exc:
            raise self._problem(exc, "Gmail send error")


mail_gateway = MailGateway()
