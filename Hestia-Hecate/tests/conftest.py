"""Hecate test suite conftest."""
from __future__ import annotations

import os
import sys

_HECATE_APP = os.path.join(os.path.dirname(__file__), "..", "app")
_SHARED = os.path.join(os.path.dirname(__file__), "..", "..", "Hestia-Shared")
for _p in [_HECATE_APP, _SHARED]:
    _abs = os.path.abspath(_p)
    if _abs not in sys.path:
        sys.path.insert(0, _abs)

os.environ.setdefault("LOG_LEVEL", "WARNING")
os.environ.setdefault("HUB_API_URL", "http://localhost:19001/api")
os.environ.setdefault("ARCHIVE_API_URL", "http://localhost:19002/api")
# Disable real OAuth providers in tests
os.environ.setdefault("STARTUP_WAIT_TIMEOUT_SECONDS", "0")
# Keep OAuth token/pending files out of /code/data during tests.
import tempfile as _tempfile
_TOKEN_DIR = _tempfile.mkdtemp(prefix="hecate-test-")
os.environ["GOOGLE_TOKEN_FILE"] = os.path.join(_TOKEN_DIR, "google_token.json")
os.environ["HECATE_MAIL_WATCH_STATE"] = os.path.join(_TOKEN_DIR, "mail_watch.json")
for _key in ("HECATE_GMAIL_PUBSUB_TOPIC", "HECATE_GMAIL_PUBSUB_SUBSCRIPTION"):
    os.environ[_key] = ""
# Blank out credential env vars BEFORE load_dotenv() runs so .env values
# don't leak into the test environment (load_dotenv respects existing vars).
for _key in (
    "GOOGLE_TOKEN_JSON", "GOOGLE_CREDENTIALS_JSON",
    "HECATE_KEY_GOOGLE_CLIENT_ID", "HECATE_KEY_GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN",
    "GOOGLE_SERVICE_ACCOUNT_JSON",
    "HECATE_KEY_OUTLOOK_CLIENT_ID", "HECATE_KEY_OUTLOOK_CLIENT_SECRET",
    "HECATE_KEY_OUTLOOK_TENANT", "OUTLOOK_REFRESH_TOKEN",
):
    if _key not in os.environ:
        os.environ[_key] = ""


import glob as _glob
import pytest as _pytest


@_pytest.fixture(autouse=True)
def _google_is_not_asked(monkeypatch):
    """The sign-in asks Google whether it would refuse the address: never from a test (its own test gives the answer)."""
    from core import google_oauth
    monkeypatch.setattr(google_oauth, "refused_by_google", lambda url: "")
    yield


@_pytest.fixture(autouse=True)
def _clean_token_dir():
    """Each test starts without a persisted token or pending OAuth flow."""
    for f in _glob.glob(os.path.join(_TOKEN_DIR, "*")):
        os.remove(f)
    yield
    for f in _glob.glob(os.path.join(_TOKEN_DIR, "*")):
        os.remove(f)
