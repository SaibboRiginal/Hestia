"""What the assistant holds open, kept in the Archive so a restart changes nothing (docs/work/2026-12-24-nothing-lost).

- ``Commitments``: what she promised or wants to follow up. Rows of ``athena-store``, kind ``commitment``. Written at once;
  a write the storage refused is tried again at the next use.
- ``DayState``: what she already did today (proposals sent, nightly work done), so a restart does not do it twice. One row,
  kind ``state``.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

import requests

from .learning import StoreDown

logger = logging.getLogger("hestia_athena.kept")

STORE = "api/athena-store/records"


class _Rows:
    def __init__(self, hub_api_url: str, kind: str) -> None:
        self.url, self.kind = f"{hub_api_url.rstrip('/')}/route/archive/{STORE}", kind

    def _call(self, method: str, *, query: dict | None = None, body: dict | None = None) -> dict:
        try:
            resp = requests.post(self.url, json={"method": method, "headers": {}, "query": query or {}, "body": body,
                                                 "timeout_seconds": 6}, timeout=8)
            routed = resp.json() or {}
            if int(routed.get("status_code", resp.status_code)) >= 400 or not isinstance(routed.get("payload"), dict):
                raise RuntimeError(f"status {routed.get('status_code', resp.status_code)}")
            return routed["payload"]
        except Exception as exc:  # noqa: BLE001 - the caller decides what a silent storage means
            raise StoreDown(f"{self.kind}: {type(exc).__name__}") from exc

    def read(self) -> dict[str, dict]:
        rows = self._call("GET", query={"kind": self.kind, "order": "-at", "limit": 500}).get("rows") or []
        return {str(r["id"]): r.get("data") or {} for r in rows if not r.get("deleted")}

    def write(self, rows: dict[str, dict | None]) -> None:
        """``None`` = the row goes away."""
        now = datetime.now(timezone.utc).isoformat()
        self._call("PUT", body={"rows": [{"kind": self.kind, "id": key, "at": now, "data": data or {}, "updated_at": now,
                                          "deleted": data is None} for key, data in rows.items()]})


class Commitments:
    def __init__(self, hub_api_url: str) -> None:
        self._store = _Rows(hub_api_url, "commitment")
        self._lock = threading.RLock()
        self._rows: dict[str, dict[str, Any]] = {}
        self._unsaved: set[str] = set()
        self._loaded = False

    def _sync(self) -> None:
        """Reads them once, drops the expired ones, writes what is not written yet. Raises StoreDown when they were never read."""
        if not self._loaded:
            self._rows = {**self._store.read(), **self._rows}      # what was added meanwhile is newer
            self._loaded = True
        now = time.time()
        for key in [k for k, row in self._rows.items() if float(row.get("expires_at") or 0) <= now]:
            del self._rows[key]                  # a closed one stays readable (include_resolved) until it expires
            self._unsaved.add(key)
        if self._unsaved:
            waiting = set(self._unsaved)
            try:
                self._store.write({k: self._rows.get(k) for k in waiting})
                self._unsaved -= waiting
            except StoreDown as exc:
                logger.warning("[🔄] event=commitments_write_failed count=%d error=%s fallback=retry", len(waiting), exc)

    def add(self, row: dict[str, Any]) -> None:
        with self._lock:
            self._rows[row["brief_id"]] = row
            self._unsaved.add(row["brief_id"])
            try:
                self._sync()
            except StoreDown as exc:
                logger.warning("[🔄] event=commitments_read_failed error=%s fallback=retry", exc)

    def all(self) -> list[dict[str, Any]]:
        with self._lock:
            self._sync()
            return [dict(row) for row in self._rows.values()]

    def close(self, brief_id: str, status: str, note: str | None) -> dict[str, Any] | None:
        with self._lock:
            self._sync()
            row = self._rows.get(brief_id)
            if not row or row.get("resolved"):
                return None
            row.update(resolved=True, resolved_at=datetime.now(timezone.utc).isoformat(), resolution_status=status,
                       resolution_note=note)
            self._unsaved.add(brief_id)
            self._sync()
            return dict(row)


class DayState:
    """``read``/``apply`` = the fields to keep, as plain JSON, and how to put them back."""

    def __init__(self, hub_api_url: str, read: Callable[[], dict], apply: Callable[[dict], None]) -> None:
        self._store = _Rows(hub_api_url, "state")
        self._read, self._apply = read, apply
        self._written: dict | None = None         # None = not read yet

    def recall(self) -> bool:
        """Once, before the first cycle. False = the storage did not answer: tried again at the next one."""
        if self._written is not None:
            return True
        try:
            kept = self._store.read().get("day") or {}
        except StoreDown as exc:
            logger.warning("[🔄] event=day_state_read_failed error=%s fallback=retry", exc)
            return False
        if kept:
            self._apply(kept)
        self._written = kept
        return True

    def save(self) -> None:
        now = self._read()
        if self._written is None or now == self._written:
            return
        try:
            self._store.write({"day": now})
            self._written = now
        except StoreDown as exc:
            logger.warning("[🔄] event=day_state_write_failed error=%s fallback=retry", exc)
