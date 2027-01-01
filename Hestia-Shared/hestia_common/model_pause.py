"""Work a module does by itself stops asking a model that does not answer, a little longer every time.

A loop that asks again at its usual pace while no model can answer spends the free calls of the day, fills the logs and
solves nothing (2026-12-31: 369 useless attempts in three days). One ``ModelPause`` per kind of automatic work:
``waiting()`` before asking, ``failed()`` / ``answered()`` after. Kept in memory: a restart asks once more.
What the owner asks for himself never looks at ``waiting()``; its outcome is noted all the same.
"""
from __future__ import annotations

import logging
import threading
import time

logger = logging.getLogger("hestia.model_pause")


class ModelPause:
    def __init__(self, name: str, *, first: float = 600, most: float = 7200) -> None:
        self.name, self._first, self._most = name, first, most
        self._lock = threading.Lock()
        self._failures, self._until = 0, 0.0

    def waiting(self) -> float:
        """Seconds left before the next automatic try (0 = go)."""
        with self._lock:
            return max(0.0, self._until - time.monotonic())

    def failed(self) -> float:
        """No model answered: the pause doubles, up to ``most``. Returns it in seconds."""
        with self._lock:
            pause = min(self._most, self._first * 2 ** min(self._failures, 16))
            self._failures += 1
            self._until = time.monotonic() + pause
            count = self._failures
        logger.warning("[🔄] event=model_pause work=%s failures=%d pause_seconds=%d", self.name, count, pause)
        return pause

    def answered(self) -> None:
        with self._lock:
            self._failures, self._until = 0, 0.0
