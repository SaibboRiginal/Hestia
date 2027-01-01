from __future__ import annotations

import html as html_lib
import json
import logging
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

from providers.base import AbstractCalendarProvider
from schemas.calendar_events import CalendarEvent, CalendarEventRecord
from hestia_common import mail_text, safe_file

logger = logging.getLogger("hestia_hecate.google")

GMAIL_READ_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
GMAIL_MODIFY_SCOPE = "https://www.googleapis.com/auth/gmail.modify"      # read/unread, archive, trash; it cannot delete for ever
GMAIL_FULL_SCOPE = "https://mail.google.com/"


class GoogleMailAuthError(Exception):
    """Gmail API auth failure — missing scopes or invalid credentials.

    Not transient: the caller returns a user-facing error with a re-auth button
    (or falls back to IMAP when configured).
    """


class GoogleMailNoModify(GoogleMailAuthError):
    """Google is linked and the mail can be read, but not changed: linked before this was asked for."""


class GoogleMailApiOff(GoogleMailAuthError):
    """The Gmail API is not enabled in the owner's Google Cloud project: signing in again would not help."""

try:
    from google.oauth2 import service_account
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError

    _GOOGLE_LIBS_AVAILABLE = True
except ImportError:
    _GOOGLE_LIBS_AVAILABLE = False


_SCOPES = [
    s for s in os.getenv("GOOGLE_OAUTH_SCOPES", "").replace(",", " ").split() if s
] or ["https://www.googleapis.com/auth/calendar", GMAIL_READ_SCOPE, GMAIL_SEND_SCOPE, GMAIL_MODIFY_SCOPE,
       "https://www.googleapis.com/auth/drive.file"]

# Persistent token storage path — the ``data/`` directory is volume-mounted
# in docker-compose.yml, so tokens written here survive container restarts.
_TOKEN_FILE = Path(os.getenv("GOOGLE_TOKEN_FILE", "/code/data/google_token.json"))
_TOKEN_FILE_LOCK = threading.Lock()


# Old lines written by hand in .env before the Google card (docs/work/2026-12-22-google-env-leftovers): a refresh
# token moves into the token file at import, a service account JSON into HECATE_KEY_GOOGLE_SERVICE_ACCOUNT; then
# main empties the old lines through Hephaestus. Nothing is read from them after that.
LEGACY_TOKEN_ENVS = ("GOOGLE_REFRESH_TOKEN", "GOOGLE_TOKEN_JSON")
LEGACY_ACCOUNT_ENVS = ("GOOGLE_CREDENTIALS_JSON", "GOOGLE_SERVICE_ACCOUNT_JSON")
SERVICE_ACCOUNT_KEY = "HECATE_KEY_GOOGLE_SERVICE_ACCOUNT"     # base64 of the service account JSON


token_move_failed = False     # the token could not be written: main keeps its old line


def adopt_env_token() -> bool:
    """An old refresh token in .env becomes the token file when there is none yet → True if one was moved."""
    rt = os.getenv("GOOGLE_REFRESH_TOKEN", "").strip()
    data: dict = {}
    raw = os.getenv("GOOGLE_TOKEN_JSON", "").strip()
    if raw:
        try:
            parsed = json.loads(raw)
            data = parsed if isinstance(parsed, dict) else {}
        except ValueError:
            logger.warning("[🔄] event=google_token_json_parse_failed — ignored")
    if rt and not data.get("refresh_token"):
        data = {"refresh_token": rt}
    for env in LEGACY_TOKEN_ENVS:
        os.environ.pop(env, None)
    if not data.get("refresh_token") or has_stored_token():
        return False
    data.setdefault("token_uri", "https://oauth2.googleapis.com/token")
    GoogleCalendarProvider.persist_token(data)
    global token_move_failed
    token_move_failed = not has_stored_token()
    if token_move_failed:
        logger.warning("[🔄] event=google_token_adopt_failed — the old line is kept, next start tries again")
        return False
    logger.info("[🔄] event=google_token_adopted_from_env")
    return True


def forget_token() -> None:
    """«Unlink» on the Google card."""
    _drop_token_file("unlinked")


def legacy_service_account() -> str:
    """The service account JSON still written by hand in .env (moved into the key by main), or ''."""
    return (os.getenv("GOOGLE_CREDENTIALS_JSON", "").strip() or os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip())


def service_account_info() -> dict | None:
    import base64
    raw = os.getenv(SERVICE_ACCOUNT_KEY, "").strip()
    text = ""
    if raw:
        try:
            text = base64.b64decode(raw).decode()
        except Exception:  # noqa: BLE001
            logger.warning("event=google_service_account_key_unreadable")
    text = text or legacy_service_account()
    if not text:
        return None
    try:
        info = json.loads(text)
    except ValueError:
        return {}
    return info if isinstance(info, dict) else {}


def has_stored_token() -> bool:
    """True when the persistent token file holds a refresh token."""
    try:
        if not _TOKEN_FILE.exists():
            return False
        data = json.loads(_TOKEN_FILE.read_text(encoding="utf-8") or "{}")
        return bool(isinstance(data, dict) and data.get("refresh_token"))
    except Exception:
        return False


def _http_status(exc: Exception) -> int:
    return int(getattr(getattr(exc, "resp", None), "status", 0) or 0)


def is_revoked(error) -> bool:
    """Google no longer accepts the saved access (the owner must link again); anything else may pass by itself."""
    return "invalid_grant" in str(error or "")


def is_transient(error) -> bool:
    """The access could not be checked now (no network yet, Google away): not a reason to link again."""
    text = str(error or "")
    return text.startswith("OAuth token refresh error") and not any(
        w in text for w in ("invalid_", "unauthorized_client", "deleted_client", "missing", "unreadable token"))


def _build_service(name: str, version: str, creds):
    """A Google client every thread can use at once: ``httplib2`` connections are not thread-safe, so each thread
    has its own (a mail search while the watcher ran could mix or break the two answers)."""
    import google_auth_httplib2
    import httplib2
    from googleapiclient.http import HttpRequest
    local = threading.local()

    def request(_http, *args, **kwargs):
        if not hasattr(local, "http"):
            local.http = google_auth_httplib2.AuthorizedHttp(creds, http=httplib2.Http(timeout=60))
        return HttpRequest(local.http, *args, **kwargs)
    other = os.getenv("GOOGLE_API_URL", "").strip()       # the stand-in of the test bench (tools/cloud_test/fake_gmail.py); empty = Google's own
    service = build(name, version, http=google_auth_httplib2.AuthorizedHttp(creds, http=httplib2.Http(timeout=60)),
                    requestBuilder=request, cache_discovery=False, **({"client_options": {"api_endpoint": other}} if other else {}))
    if other:                                              # Google's library always sends many calls at once over https
        from googleapiclient.http import BatchHttpRequest
        service.new_batch_http_request = lambda callback=None: BatchHttpRequest(callback=callback, batch_uri=f"{other.rstrip('/')}/batch")
    return service


class GoogleCalendarProvider(AbstractCalendarProvider):
    def __init__(self) -> None:
        self._service = None
        self._init_error: Optional[str] = None
        self._setup()

    @property
    def name(self) -> str:
        return "google"

    def is_available(self) -> bool:
        return self._service is not None

    def create_event(self, event: CalendarEvent, calendar_id: str = "primary") -> str:
        body = _build_google_event_body(event)
        result = self._service.events().insert(
            calendarId=calendar_id, body=body).execute()
        return str(result.get("id", ""))

    def list_events(
        self,
        start: datetime,
        end: datetime,
        calendar_id: str = "primary",
        max_results: int = 50,
    ) -> list[CalendarEventRecord]:
        response = (
            self._service.events()
            .list(
                calendarId=calendar_id,
                timeMin=_to_rfc3339(start),
                timeMax=_to_rfc3339(end),
                maxResults=max_results,
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )
        return [_google_item_to_record(item) for item in response.get("items", [])]

    def delete_event(self, event_id: str, calendar_id: str = "primary") -> bool:
        try:
            self._service.events().delete(calendarId=calendar_id, eventId=event_id).execute()
            return True
        except Exception as exc:
            if _http_status(exc) in (404, 410):        # 410 = already deleted
                return False
            raise RuntimeError(f"Google delete failed: {exc}") from exc

    def update_event(self, event_id: str, updates: dict, calendar_id: str = "primary") -> bool:
        try:
            existing = self._service.events().get(
                calendarId=calendar_id, eventId=event_id).execute()
        except Exception as exc:
            if _http_status(exc) in (404, 410):
                return False
            raise
        patch = _build_google_patch_body(updates, existing)
        self._service.events().patch(calendarId=calendar_id,
                                     eventId=event_id, body=patch).execute()
        return True

    def probe(self) -> None:
        """One tiny call: it raises when Google's calendar is switched off or refuses."""
        self._service.calendarList().list(maxResults=1).execute()

    def list_calendars(self) -> list[dict]:
        out, page = [], None
        while True:
            resp = self._service.calendarList().list(pageToken=page, maxResults=250).execute()
            out += [{"id": str(r.get("id")), "name": str(r.get("summary") or r.get("id")), "primary": bool(r.get("primary"))}
                    for r in resp.get("items", [])]
            page = resp.get("nextPageToken")
            if not page:
                return out

    def ensure_calendar(self, name: str) -> str:
        """Find the calendar by its title among the user's calendars, else create it (scope ``calendar``)."""
        wanted = str(name or "").strip()
        page = None
        while True:
            resp = self._service.calendarList().list(pageToken=page, maxResults=250).execute()
            for row in resp.get("items", []):
                if str(row.get("summary") or "").strip() == wanted:
                    return str(row.get("id"))
            page = resp.get("nextPageToken")
            if not page:
                break
        created = self._service.calendars().insert(body={"summary": wanted}).execute()
        logger.info("event=google_calendar_created name=%s", wanted)
        return str(created.get("id", ""))

    def _setup(self) -> None:
        if not _GOOGLE_LIBS_AVAILABLE:
            self._init_error = "google-api-python-client not installed"
            logger.warning(
                "event=google_provider_lib_missing Google libs not installed")
            return

        creds = self._load_credentials()
        if creds is None:
            return

        try:
            self._service = _build_service("calendar", "v3", creds)
        except Exception as exc:
            self._init_error = str(exc)
            logger.warning(
                "event=google_provider_build_failed Failed to build Google service: %s", exc)

    def refresh(self) -> bool:
        """Re-load and refresh Google credentials; rebuild the API service client."""
        logger.info(
            "event=google_provider_refresh Refreshing Google credentials")
        self._service = None
        self._init_error = None
        self._setup()
        available = self.is_available()
        logger.info("event=google_provider_refresh_result available=%s error=%s",
                    available, self._init_error)
        return available

    # ------------------------------------------------------------------
    # Public helpers (used by main.py OAuth completion flow)
    # ------------------------------------------------------------------

    @staticmethod
    def persist_token(token_data: dict) -> None:
        """Write *token_data* to the persistent file (``data/google_token.json``).

        Thread-safe — uses a module-level lock so concurrent calendar
        operations don't interleave writes.
        """
        serialized = json.dumps(token_data, indent=2)
        with _TOKEN_FILE_LOCK:
            try:
                safe_file.write_text(_TOKEN_FILE, serialized, mode=0o600)   # only the account Hestia runs with reads it
                _revoked_file().unlink(missing_ok=True)
                logger.info(
                    "event=google_token_persisted path=%s", _TOKEN_FILE)
            except Exception as exc:
                logger.warning(
                    "event=google_token_persist_failed path=%s error=%s",
                    _TOKEN_FILE, exc)

    # ------------------------------------------------------------------
    # Internal credential loading
    # ------------------------------------------------------------------

    @staticmethod
    def _read_token_file() -> dict | None:
        if not _TOKEN_FILE.exists():
            return None
        try:
            raw = _TOKEN_FILE.read_text(encoding="utf-8").strip()
            data = json.loads(raw) if raw else None
            return data if isinstance(data, dict) else None
        except Exception as exc:
            logger.warning(
                "event=google_token_cache_read_error path=%s error=%s",
                _TOKEN_FILE, exc)
            return None

    @staticmethod
    def _candidate_tokens() -> list[tuple[str, dict]]:
        """The authorized-user token: the persistent file (written by the Google card, the host helper or a previous
        refresh; an old refresh token from .env is moved there by ``adopt_env_token``). Client id/secret come from
        the card's keys."""
        from core import google_oauth   # own client typed in the card, else the one that comes with Hestia
        env_id, env_secret = google_oauth.client_credentials()
        raw: list[tuple[str, dict]] = []

        file_data = GoogleCalendarProvider._read_token_file()
        if file_data:
            raw.append(("file", file_data))

        seen: set[str] = set()
        out: list[tuple[str, dict]] = []
        for source, data in raw:
            rt = str(data.get("refresh_token") or "").strip()
            if not rt or rt in seen:
                continue
            seen.add(rt)
            merged = dict(data)
            # Env client creds win: the token file may carry an old client.
            merged["client_id"] = env_id or str(data.get("client_id") or "")
            merged["client_secret"] = env_secret or str(data.get("client_secret") or "")
            merged.setdefault("token_uri", "https://oauth2.googleapis.com/token")
            out.append((source, merged))
        return out

    def _load_credentials(self):
        creds, error = load_google_credentials()
        self._init_error = error
        return creds


def load_google_credentials():
    """Return ``(credentials, error)``. Shared by Calendar and Gmail.

    Order: service account (``HECATE_KEY_GOOGLE_SERVICE_ACCOUNT``) → the authorized-user token file.
    The token's own scopes are used (requesting scopes it was never granted
    makes Google answer ``invalid_scope``).  A refresh token Google rejects
    with ``invalid_grant`` is dropped from the token file, so the next OAuth
    flow starts clean.
    """
    if not _GOOGLE_LIBS_AVAILABLE:
        return None, "google-api-python-client not installed"
    info = service_account_info()
    if info is not None:
        try:
            if not info:
                raise ValueError("not a JSON object")
            logger.info("event=google_auth_mode mode=service_account")
            return service_account.Credentials.from_service_account_info(info, scopes=_SCOPES), None
        except Exception as exc:
            error = f"Service account parse error: {exc}"
            logger.warning("event=google_service_account_parse_failed %s", error)
            return None, error

    from core import google_oauth
    candidates = GoogleCalendarProvider._candidate_tokens()
    if not candidates:
        error = ("Google not authorized yet: no refresh token found. Run the OAuth flow "
                 "(Telegram: Connect Google, or POST /api/gateway/auth/initiate/google)")
        logger.warning("event=google_missing_refresh_token %s", error)
        return None, error

    errors: list[str] = []
    for source, data in candidates:
        if not data.get("client_id") or not data.get("client_secret"):
            errors.append(f"{source}: HECATE_KEY_GOOGLE_CLIENT_ID/HECATE_KEY_GOOGLE_CLIENT_SECRET missing")
            continue
        try:
            creds = Credentials.from_authorized_user_info(data, data.get("scopes") or _SCOPES)
        except Exception as exc:
            errors.append(f"{source}: unreadable token ({exc})")
            continue

        # A cached access token with a known future expiry is reusable.
        if creds.valid and getattr(creds, "expiry", None) is not None:
            logger.info("event=google_auth_mode mode=cached_token source=%s expiry=%s",
                        source, creds.expiry)
            return creds, None

        try:
            creds.refresh(Request())
        except Exception as exc:
            msg = str(exc)
            if "invalid_grant" in msg:
                msg += (" — refresh token revoked or expired. If the OAuth consent screen is in "
                        "'Testing' mode Google expires tokens after 7 days: set it to "
                        "'In production', then re-run the OAuth flow.")
                _drop_token_file("invalid_grant")
            elif "invalid_scope" in msg:
                msg += " — token lacks the requested scopes: re-run the OAuth flow."
            errors.append(f"{source}: {msg}")
            logger.warning("event=google_oauth_refresh_failed source=%s error=%s", source, msg)
            continue

        logger.info("event=google_token_refreshed source=%s new_expiry=%s scopes=%s",
                    source, getattr(creds, "expiry", None), list(creds.scopes or []))
        if google_oauth.client_credentials()[1]:
            GoogleCalendarProvider.persist_token(_credentials_to_json_dict(creds))
        # else: an old token file is the only place that holds its client: it stays as it is
        return creds, None

    return None, "OAuth token refresh error: " + " | ".join(errors)


def _revoked_file() -> Path:
    return _TOKEN_FILE.with_suffix(".revoked")


def was_revoked() -> bool:
    """The account was linked and Google took the access back: the owner has to know (until linked or unlinked)."""
    return _revoked_file().exists()


def _drop_token_file(reason: str) -> None:
    with _TOKEN_FILE_LOCK:
        try:
            if _TOKEN_FILE.exists():
                _TOKEN_FILE.unlink()
                logger.info("event=google_token_file_deleted reason=%s path=%s", reason, _TOKEN_FILE)
                if reason == "invalid_grant":
                    _revoked_file().write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")
            if reason == "unlinked":
                _revoked_file().unlink(missing_ok=True)
        except Exception as exc:
            logger.warning("event=google_token_file_delete_failed path=%s error=%s", _TOKEN_FILE, exc)


def _credentials_to_json_dict(creds) -> dict:
    """Serialize a :class:`google.oauth2.credentials.Credentials` object to the
    canonical ``GOOGLE_TOKEN_JSON`` dict shape for persistence.

    ``expiry`` must be stored: without it google-auth treats any cached access
    token as valid forever and the first call after a restart gets a 401.
    The client secret is not in it: it has one place, the key saved by the card.
    """
    expiry = getattr(creds, "expiry", None)
    return {
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": getattr(creds, "token_uri",
                              "https://oauth2.googleapis.com/token"),
        "client_id": creds.client_id,
        "scopes": list(creds.scopes or _SCOPES),
        "expiry": (expiry.isoformat() + "Z") if expiry else None,
    }


def _to_rfc3339(dt: datetime, tz: str = "UTC") -> str:
    """A time without offset is on the clock of ``tz``."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(tz))
    return dt.isoformat()


def _build_google_event_body(event: CalendarEvent) -> dict:
    body: dict = {
        "summary": event.title,
        "start": {},
        "end": {},
    }
    if event.description:
        body["description"] = event.description
    if event.location:
        body["location"] = event.location

    if event.all_day:
        body["start"] = {"date": event.start_datetime.date().isoformat()}
        body["end"] = {"date": event.end_datetime.date().isoformat()}
    else:
        body["start"] = {"dateTime": _to_rfc3339(
            event.start_datetime, event.timezone), "timeZone": event.timezone}
        body["end"] = {"dateTime": _to_rfc3339(
            event.end_datetime, event.timezone), "timeZone": event.timezone}

    if event.reminders_minutes_before:
        body["reminders"] = {
            "useDefault": False,
            "overrides": [{"method": "popup", "minutes": m} for m in event.reminders_minutes_before],
        }
    else:
        body["reminders"] = {"useDefault": True}
    return body


def _build_google_patch_body(updates: dict, existing: dict) -> dict:
    patch: dict = {}
    if "title" in updates:
        patch["summary"] = updates["title"]
    if "description" in updates:
        patch["description"] = updates["description"]
    if "location" in updates:
        patch["location"] = updates["location"]
    # An all-day event has ``date``, a timed one ``dateTime``: a patch merges, so the other one is cleared.
    for side in ("start", "end"):
        value = updates.get(f"{side}_datetime")
        if not value:
            continue
        if updates.get("all_day"):
            patch[side] = {"date": str(value)[:10], "dateTime": None, "timeZone": None}
        else:
            tz = updates.get("timezone", existing.get(side, {}).get("timeZone", "UTC"))
            patch[side] = {"dateTime": value, "timeZone": tz, "date": None}
    return patch


def _google_item_to_record(item: dict) -> CalendarEventRecord:
    start = item.get("start", {})
    end = item.get("end", {})
    return CalendarEventRecord(
        provider="google",
        event_id=str(item.get("id", "")),
        title=item.get("summary"),
        description=item.get("description"),
        start_datetime=start.get("dateTime") or start.get("date"),
        end_datetime=end.get("dateTime") or end.get("date"),
        location=item.get("location"),
        html_link=item.get("htmlLink"),
    )


# ---------------------------------------------------------------------------
# Gmail API provider
# ---------------------------------------------------------------------------

_IMAP_TO_GMAIL = [
    (r'\bFROM\s+"([^"]+)"', r"from:(\1)"),
    (r'\bTO\s+"([^"]+)"', r"to:(\1)"),
    (r'\bSUBJECT\s+"([^"]+)"', r'subject:("\1")'),
    (r'\b(?:TEXT|BODY)\s+"([^"]+)"', r'"\1"'),
    (r"\b(?-i:UNSEEN)\b", "is:unread"),     # capitals only: «have you seen» is a text to look for
    (r"\b(?-i:SEEN)\b", "is:read"),
]
_IMAP_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _closes_at(text: str) -> int:
    """Where the bracket opened at the start is closed (-1 = never)."""
    depth = 0
    for i, c in enumerate(text):
        depth += (c == "(") - (c == ")")
        if depth == 0:
            return i
    return -1


def imap_to_gmail_query(query: str) -> str:
    """Translate simple IMAP criteria (what Scout/connectors send) to Gmail search.

    ``FROM "a@b.it"`` → ``from:(a@b.it)``; ``SINCE 01-Jan-2026`` → ``after:2026/01/01``.
    Free text passes through unchanged.
    """
    import re

    q = str(query or "").strip()
    if not q:
        return ""
    if q.startswith("(") and _closes_at(q) == len(q) - 1:       # «(FROM "x")», never «from:(x)»
        q = q[1:-1].strip()
    for pattern, repl in _IMAP_TO_GMAIL:
        q = re.sub(pattern, repl, q, flags=re.I)

    def _since(m):
        day, mon, year = m.group(1), m.group(2).lower()[:3], m.group(3)
        return f"after:{year}/{_IMAP_MONTHS.get(mon, 1):02d}/{int(day):02d}"

    q = re.sub(r"\bSINCE\s+(\d{1,2})-([A-Za-z]{3})-(\d{4})", _since, q, flags=re.I)
    return re.sub(r"\s+", " ", q).strip()


def _decoded(raw: bytes, part: dict) -> str:
    """UTF-8, or the charset the part declares: an old «windows-1252» mail kept its accents only as holes."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    kind = next((str(h.get("value") or "") for h in part.get("headers") or []
                 if str(h.get("name") or "").lower() == "content-type"), "")
    charset = kind.lower().partition("charset=")[2].split(";")[0].strip(" \"'")
    try:
        return raw.decode(charset or "cp1252", errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _gmail_parts(payload: dict) -> tuple[str, str]:
    """``(plain text, html)`` as they were sent."""
    import base64

    plain: list[str] = []
    html: list[str] = []

    def walk(part: dict) -> None:
        mime = part.get("mimeType", "")
        data = (part.get("body") or {}).get("data")
        if data and mime in {"text/plain", "text/html"} and not part.get("filename"):
            try:
                (html if mime == "text/html" else plain).append(_decoded(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)), part))
            except Exception:
                pass
        for child in part.get("parts") or []:
            walk(child)

    walk(payload or {})
    return "\n\n".join(t for t in plain if t.strip()), "\n".join(t for t in html if t.strip())


def _gmail_body(payload: dict) -> str:
    """What a person reads in the mail: never its code (docs/work/2027-01-01-mail-and-expenses)."""
    return mail_text.read(*_gmail_parts(payload))


def _gmail_files(payload: dict) -> list[dict]:
    """Files and pictures that came with the mail: ``{id, name, mime, size, cid}``."""
    out: list[dict] = []

    def walk(part: dict) -> None:
        body, headers = part.get("body") or {}, {str(h.get("name") or "").lower(): str(h.get("value") or "") for h in part.get("headers") or []}
        cid = headers.get("content-id", "").strip("<> ")
        if body.get("attachmentId") and (part.get("filename") or cid):
            out.append({"id": body["attachmentId"], "name": part.get("filename") or "", "mime": part.get("mimeType") or "application/octet-stream",
                        "size": int(body.get("size") or 0), "cid": cid,
                        "inside": bool(cid) and not headers.get("content-disposition", "").lower().startswith("attachment")})
        for child in part.get("parts") or []:
            walk(child)

    walk(payload or {})
    return out


class GmailHistoryExpired(Exception):
    """Gmail no longer keeps the requested history point (about a week): fall back to a search."""


class GoogleMailProvider:
    """Gmail API provider (read: gmail.readonly; send only with gmail.send; read/unread, archive, trash with gmail.modify)."""

    def __init__(self) -> None:
        self._service = None
        self._scopes: set[str] = set()
        self._init_error: Optional[str] = None
        self._setup()

    @property
    def name(self) -> str:
        return "gmail_api"

    def is_available(self) -> bool:
        return self._service is not None

    @property
    def can_send(self) -> bool:
        return self.is_available() and GMAIL_SEND_SCOPE in self._scopes

    @property
    def can_modify(self) -> bool:
        return self.is_available() and bool(self._scopes & {GMAIL_MODIFY_SCOPE, GMAIL_FULL_SCOPE})

    @property
    def scope_missing(self) -> bool:
        """Google is linked, but reading the mail was not granted on its page."""
        return "scope" in str(self._init_error or "") and "not granted" in str(self._init_error)

    def status(self) -> dict:
        return {"available": self.is_available(), "can_send": self.can_send, "can_modify": self.can_modify,
                "error": None if self.is_available() else self._init_error}

    def _setup(self) -> None:
        creds, error = load_google_credentials()
        if creds is None:
            self._init_error = error or "No Google credentials"
            return
        self._scopes = set(getattr(creds, "scopes", None) or [])
        if not self._scopes & {GMAIL_READ_SCOPE, GMAIL_MODIFY_SCOPE, GMAIL_FULL_SCOPE}:
            self._init_error = (
                f"Gmail scope '{GMAIL_READ_SCOPE}' not granted (granted: {sorted(self._scopes)}). "
                "Re-authorize Google and allow 'read your email'.")
            logger.error("event=gmail_setup_missing_scope granted_scopes=%s", sorted(self._scopes))
            return
        try:
            self._service = _build_service("gmail", "v1", creds)
        except Exception as exc:
            self._init_error = str(exc)
            logger.warning("event=gmail_provider_build_failed error=%s", exc)

    def _auth_error(self, exc) -> GoogleMailAuthError:
        logger.error("event=gmail_auth_failed status=%s reason=%s", exc.resp.status, exc)
        if any(w in str(exc) for w in ("accessNotConfigured", "has not been used", "it is disabled")):
            return GoogleMailApiOff(f"Gmail API not enabled in the Google project ({exc.resp.status})")
        return GoogleMailAuthError(
            f"Gmail API returned {exc.resp.status}: insufficient permissions or revoked token. "
            "Re-authorize Google (calendar + gmail.readonly).")

    def _row(self, msg_id: str, full: bool) -> dict:
        detail = self._service.users().messages().get(
            userId="me", id=msg_id, format="full" if full else "metadata",
            metadataHeaders=["Subject", "From", "To", "Reply-To", "Date", "Message-ID"]).execute()
        return self._as_row(detail, full)

    @staticmethod
    def _as_row(detail: dict, full: bool) -> dict:
        from email.utils import parsedate_to_datetime

        payload = detail.get("payload", {}) or {}
        headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
        try:
            created = parsedate_to_datetime(headers.get("date", "")).astimezone(timezone.utc).isoformat()
        except Exception:
            ms = int(detail.get("internalDate") or 0)
            created = (datetime.fromtimestamp(ms / 1000, tz=timezone.utc) if ms
                       else datetime.now(timezone.utc)).isoformat()
        plain, html = _gmail_parts(payload) if full else ("", "")
        body = mail_text.read(plain, html)
        if mail_text.looks_html(plain) and not html:
            html = plain
        words = mail_text.tidy(html_lib.unescape(detail.get("snippet") or "")).replace("\n", " ")      # Gmail gives its first words written for a web page
        return {
            "id": detail.get("id", ""),
            "message_id": headers.get("message-id", ""),
            "thread_id": detail.get("threadId", ""),
            "subject": headers.get("subject", "") or "No Subject",
            "from": headers.get("from", ""),
            "to": headers.get("to", ""),
            "reply_to": headers.get("reply-to", ""),
            "date": headers.get("date", ""),
            "created_at": created,
            "snippet": words,
            "body": body or words,
            **({"html": html, "files": _gmail_files(payload)} if full else {}),
            "labels": list(detail.get("labelIds") or []),
            "direction": "inbound",
        }

    def list_messages(self, q: str = "", limit: int = 20, since: datetime | None = None,
                      full: bool = True) -> list[dict]:
        """Search Gmail. ``q`` = Gmail syntax or simple IMAP criteria (translated)."""
        if not self._service:
            raise GoogleMailAuthError(self._init_error or "Gmail provider not available")
        query = imap_to_gmail_query(q)
        if since:
            query = f"{query} after:{int(since.timestamp())}".strip()
        try:
            params = {"userId": "me", "maxResults": max(1, min(int(limit), 500))}
            if query:
                params["q"] = query
            results = self._service.users().messages().list(**params).execute()
            out = []
            for m in results.get("messages", [])[:limit]:
                try:
                    out.append({**self._row(m["id"], full), "id": m["id"]})
                except HttpError as exc:
                    if exc.resp.status != 404:           # deleted meanwhile: the others are still good
                        raise
            logger.info("event=gmail_search_done query=%s results=%d", query, len(out))
            return out
        except HttpError as exc:
            if exc.resp.status in (401, 403):
                raise self._auth_error(exc) from exc
            logger.warning("event=gmail_list_http_error status=%s error=%s", exc.resp.status, exc)
            raise RuntimeError(f"Gmail API error {exc.resp.status}") from exc

    def get_message(self, message_id: str) -> dict | None:
        if not self._service:
            raise GoogleMailAuthError(self._init_error or "Gmail provider not available")
        try:
            return {**self._row(message_id, True), "id": message_id}
        except HttpError as exc:
            if exc.resp.status in (400, 404):         # 400 = not an id of Gmail
                return None
            if exc.resp.status in (401, 403):
                raise self._auth_error(exc) from exc
            raise RuntimeError(f"Gmail API error {exc.resp.status}") from exc

    def get_thread(self, thread_id: str) -> list[dict]:
        """Every message of a conversation, oldest first ([] = no such conversation)."""
        self._require()
        try:
            found = self._service.users().threads().get(userId="me", id=thread_id, format="full").execute()
        except HttpError as exc:
            if exc.resp.status in (400, 404):
                return []
            if exc.resp.status in (401, 403):
                raise self._auth_error(exc) from exc
            raise RuntimeError(f"Gmail API error {exc.resp.status}") from exc
        return [self._as_row(m, True) for m in found.get("messages") or []]

    # ── watcher support (history API: one tiny call when nothing arrived) ────────
    def _require(self) -> None:
        if not self._service:
            raise GoogleMailAuthError(self._init_error or "Gmail provider not available")

    def _http(self, exc: HttpError, what: str):
        if exc.resp.status in (401, 403):
            return self._auth_error(exc)
        return RuntimeError(f"Gmail {what} error {exc.resp.status}")

    def current_history_id(self) -> str:
        self._require()
        try:
            return str(self._service.users().getProfile(userId="me").execute().get("historyId") or "")
        except HttpError as exc:
            raise self._http(exc, "profile") from exc

    def added_since(self, start_history_id: str, max_pages: int = 20) -> tuple[list[str], str]:
        """Ids of messages added after ``start_history_id`` and the newest history id.
        Raises ``GmailHistoryExpired`` when Gmail no longer has that point (404)."""
        self._require()
        ids: list[str] = []
        latest, last_read = str(start_history_id), ""
        params = {"userId": "me", "startHistoryId": str(start_history_id), "historyTypes": ["messageAdded"],
                  "maxResults": 500}
        try:
            for _ in range(max_pages):
                page = self._service.users().history().list(**params).execute()
                latest = str(page.get("historyId") or latest)
                for h in page.get("history", []) or []:
                    last_read = h.get("id") or last_read
                    for added in h.get("messagesAdded", []) or []:
                        msg = added.get("message") or {}
                        labels = set(msg.get("labelIds") or [])
                        if msg.get("id") and not labels & {"DRAFT", "SENT", "SPAM", "TRASH"} and msg["id"] not in ids:
                            ids.append(msg["id"])
                if not page.get("nextPageToken"):
                    break
                params["pageToken"] = page["nextPageToken"]
            else:                        # more pages than we take at once: the next run goes on from the last one read
                latest = str(last_read or latest)
        except HttpError as exc:
            if exc.resp.status == 404:
                raise GmailHistoryExpired(str(start_history_id)) from exc
            raise self._http(exc, "history") from exc
        return ids, latest

    def headers(self, message_id: str) -> dict | None:
        """Headers + labels + snippet only (no body): what Iris needs to match subscriptions."""
        self._require()
        try:
            return {**self._row(message_id, False), "id": message_id}
        except HttpError as exc:
            if exc.resp.status == 404:
                return None
            raise self._http(exc, "message") from exc

    def many(self, ids: list[str]) -> list[dict]:
        """Headers of many mails, 40 per call; the ones Google leaves out (too many at once) are asked one by one."""
        self._require()
        if len(ids) < 4:
            return [r for r in map(self.headers, ids) if r]
        found: dict[str, dict] = {}
        for i in range(0, len(ids), 40):
            part = ids[i:i + 40]
            raw: dict[str, dict] = {}
            gone: set[str] = set()

            def take(mid, answer, exc):
                if exc is None:
                    raw[mid] = answer
                elif isinstance(exc, HttpError) and exc.resp.status == 404:
                    gone.add(mid)

            try:
                batch = self._service.new_batch_http_request(callback=take)
                for mid in part:
                    batch.add(self._service.users().messages().get(userId="me", id=mid, format="metadata"), request_id=mid)
                batch.execute()
            except HttpError as exc:
                raise self._http(exc, "messages") from exc
            for mid in part:
                row = self._as_row(raw[mid], False) if mid in raw else None if mid in gone else self.headers(mid)
                if row:
                    found[mid] = {**row, "id": mid}
        return list(found.values())

    def ids(self, q: str, since: datetime | None = None, most: int = 5000) -> list[str]:
        """Every mail a search finds, however many, newest first (ids only: one call for 500)."""
        self._require()
        query = imap_to_gmail_query(q) + (f" after:{int(since.timestamp())}" if since else "")
        out: list[str] = []
        params = {"userId": "me", "maxResults": 500, "q": query.strip()}
        try:
            while len(out) < most:
                found = self._service.users().messages().list(**params).execute()
                out += [m["id"] for m in found.get("messages") or []]
                if not found.get("nextPageToken"):
                    break
                params["pageToken"] = found["nextPageToken"]
        except HttpError as exc:
            raise self._http(exc, "list") from exc
        return out[:most]

    def modify(self, ids: list[str], add: list[str], remove: list[str]) -> int:
        """Labels of many mails in one call (``UNREAD``, ``INBOX``): read/unread, put away."""
        self._may_modify()
        try:
            for i in range(0, len(ids), 1000):
                self._service.users().messages().batchModify(
                    userId="me", body={"ids": ids[i:i + 1000], "addLabelIds": add, "removeLabelIds": remove}).execute()
        except HttpError as exc:
            raise self._http(exc, "modify") from exc
        return len(ids)

    def trash(self, ids: list[str], back: bool = False) -> int:
        """To the bin of Gmail (30 days there) or ``back`` from it. A mail that is gone already is not an error."""
        self._may_modify()
        box, done = self._service.users().messages(), 0
        for mid in ids:
            try:
                (box.untrash if back else box.trash)(userId="me", id=mid).execute()
                done += 1
            except HttpError as exc:
                if exc.resp.status not in (400, 404):
                    raise self._http(exc, "trash") from exc
        return done

    def _may_modify(self) -> None:
        self._require()
        if not self.can_modify:
            raise GoogleMailNoModify("Gmail changes not authorized (scope gmail.modify missing)")

    def attachment(self, message_id: str, attachment_id: str) -> bytes | None:
        import base64
        self._require()
        try:
            data = self._service.users().messages().attachments().get(userId="me", messageId=message_id, id=attachment_id).execute().get("data") or ""
        except HttpError as exc:
            if exc.resp.status in (400, 404):
                return None
            raise self._http(exc, "attachment") from exc
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))

    def watch(self, topic: str, label_ids: list[str] | None = None) -> dict:
        """Gmail push: publish mailbox changes on a Pub/Sub topic (expires after 7 days → renew)."""
        self._require()
        body = {"topicName": topic, "labelFilterBehavior": "include", "labelIds": label_ids or ["INBOX"]}
        try:
            return self._service.users().watch(userId="me", body=body).execute()
        except HttpError as exc:
            raise self._http(exc, "watch") from exc

    def send(self, to: str, subject: str, body: str, *, thread_id: str = "", in_reply_to: str = "") -> dict:
        """``thread_id`` + ``in_reply_to`` (the Message-ID answered) = a reply inside its conversation, for both sides."""
        import base64
        from email.message import EmailMessage

        if not self.can_send:
            raise GoogleMailAuthError("Gmail send not authorized (scope gmail.send missing)")
        msg = EmailMessage()
        msg["To"], msg["Subject"] = to, subject
        if in_reply_to:
            msg["In-Reply-To"] = msg["References"] = in_reply_to
        msg.set_content(body)
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
        try:
            sent = self._service.users().messages().send(
                userId="me", body={"raw": raw, **({"threadId": thread_id} if thread_id else {})}).execute()
        except HttpError as exc:
            if exc.resp.status in (401, 403):
                raise self._auth_error(exc) from exc
            raise RuntimeError(f"Gmail send error {exc.resp.status}") from exc
        return {"id": sent.get("id", ""), "to": to, "subject": subject,
                "created_at": datetime.now(timezone.utc).isoformat(), "direction": "outbound"}
