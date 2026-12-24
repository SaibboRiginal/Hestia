"""Athena test suite conftest — sys.path + env setup."""
from __future__ import annotations

import os
import sys

# ── sys.path ─────────────────────────────────────────────────────────────────
_ATHENA_APP = os.path.join(os.path.dirname(__file__), "..", "app")
_SHARED = os.path.join(os.path.dirname(__file__), "..", "..", "Hestia-Shared")
for _p in [_ATHENA_APP, _SHARED]:
    _abs = os.path.abspath(_p)
    if _abs not in sys.path:
        sys.path.insert(0, _abs)

# ── env defaults ──────────────────────────────────────────────────────────────
os.environ.setdefault("HUB_API_URL", "http://localhost:19001/api")
os.environ.setdefault("HERMES_API_URL", "http://localhost:19005")
os.environ.setdefault("LOG_LEVEL", "WARNING")

# disable background loop in tests (central setting, no env var)
from core.athena_settings import LOOP_ENABLED, settings as _athena_settings  # noqa: E402

_athena_settings._effective[LOOP_ENABLED] = False

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def kept_rows(monkeypatch):
    """The assistant's own storage (``athena-store``) in memory, empty at every test: ``rows`` and a ``down`` switch."""
    from app.core import kept as of_the_app       # main.py is imported as «app.main»: another copy of the module
    from core import kept
    rows, down = {}, []

    def call(self, method, *, query=None, body=None):
        if down:
            raise kept.StoreDown("off")
        if method == "PUT":
            rows.update({(r["kind"], r["id"]): r for r in body["rows"]})
            return {"cursor": 1}
        return {"rows": [r for (kind, _), r in rows.items() if kind == query["kind"]]}
    monkeypatch.setattr(kept._Rows, "_call", call)
    monkeypatch.setattr(of_the_app._Rows, "_call", call)
    return rows, down
