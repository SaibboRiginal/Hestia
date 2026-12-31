"""Mail, calendar and Drive are three switches of the owner's Google Cloud project: the sign-in can be good and one of
them off. Each is tried alone, right after linking and again while one is off, so the card says which one and gives
the page that switches it on (docs/work/2026-12-31-faults-of-1-2-0 §3)."""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable

logger = logging.getLogger("hestia_hecate.google_services")

LIBRARY = "https://console.cloud.google.com/apis/library/{api}{project}"
APIS = {"calendar": "calendar-json.googleapis.com", "mail": "gmail.googleapis.com", "drive": "drive.googleapis.com"}
NAMES = {"calendar": "Google Calendar", "mail": "Gmail", "drive": "Google Drive"}
OFF_WORDS = ("accessNotConfigured", "SERVICE_DISABLED", "has not been used", "it is disabled")
FRESH_SECONDS = 6 * 3600      # all of them on: asked again rarely
RETRY_SECONDS = 15            # one is off: the owner is switching it on now
WAIT_SECONDS = 4              # a card never waits longer for the answers


def enable_url(service: str, client_id: str) -> str:
    """Google's page that switches the service on, already in the owner's project (its number begins the client ID)."""
    number = client_id.split("-", 1)[0]
    return LIBRARY.format(api=APIS[service], project=f"?project={number}" if number.isdigit() else "")


def is_off(error: object) -> bool:
    return any(w in str(error) for w in OFF_WORDS)


class GoogleServices:
    """``probes``: service → a small call that returns «» (it works), «api_off», «scope», or raises."""

    def __init__(self, probes: dict[str, Callable[[], str]]):
        self.probes = probes
        self.off: dict[str, str] = {}
        self._at = 0.0
        self._lock = threading.Lock()

    def reset(self) -> None:
        self.off, self._at = {}, 0.0

    def _try_all(self) -> None:
        if not self._lock.acquire(blocking=False):
            return
        try:
            found: dict[str, str] = {}
            for name, probe in self.probes.items():
                try:
                    said = probe()
                except Exception as exc:  # noqa: BLE001 — Google away says nothing about the switch: what was known stays
                    said = "api_off" if is_off(exc) else self.off.get(name, "")
                    logger.info("[🔄] event=google_service_probe_failed service=%s error=%s", name, type(exc).__name__)
                if said:
                    found[name] = said
            if found != self.off:
                logger.info("event=google_services_checked off=%s", ",".join(f"{k}:{v}" for k, v in found.items()) or "none")
            self.off, self._at = found, time.monotonic()
        finally:
            self._lock.release()

    def check(self, force: bool = False) -> dict[str, str]:
        """``{service: reason}`` of those that do not work; asked again when old, without holding the card."""
        age = time.monotonic() - self._at
        if force or not self._at or age > (RETRY_SECONDS if self.off else FRESH_SECONDS):
            t = threading.Thread(target=self._try_all, daemon=True, name="google-services")
            t.start()
            t.join(WAIT_SECONDS)
        return dict(self.off)
