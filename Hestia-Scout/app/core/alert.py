"""The notice «a house like the ones you look for»: one alert of the owner in Hermes' list, kept in step with the
settings ``scout.wish.*``. Scout says on each house whether it is ``wanted``; Hermes only checks that word.

The alert is written when the owner changes what they look for, never at start: a notice turned off from the list of
the alerts stays off.
"""
from __future__ import annotations

import logging
import threading
import time

from core.archive_client import ArchiveClient
from domain.wish import Wish

logger = logging.getLogger("hestia_scout.alert")

ALERT_ID = "scout-wish"
_lock = threading.Lock()
_wanted = [0]


def follow(archive: ArchiveClient, domain: str, wish: Wish) -> None:
    """Turns the alert on (something to look for) or off (nothing any more), in the background, with a few tries."""
    with _lock:
        _wanted[0] += 1
        turn = _wanted[0]
    body = {"subscription_id": ALERT_ID, "owner": "owner", "domain": domain, "event_type": "entity.upserted",
            "filters": {"wanted": True}, "channels": [{"type": "all", "target": "owner"}], "is_active": bool(wish)}

    def _run() -> None:
        for wait in (0, 5, 30, 120):
            time.sleep(wait)
            if turn != _wanted[0]:
                return                                  # changed again meanwhile: the newer call writes it
            if archive.upsert_subscription(body):
                logger.info("event=scout_alert_updated active=%s", body["is_active"])
                return
        logger.warning("[🔄] event=scout_alert_not_updated active=%s", body["is_active"])
    threading.Thread(target=_run, daemon=True, name="scout-alert").start()
