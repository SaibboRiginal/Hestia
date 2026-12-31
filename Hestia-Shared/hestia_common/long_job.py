"""A job that takes a while and was started by the owner: what it is doing now, never a silent button
(docs/work/2026-12-31-faults-of-1-2-0, point 25).

    job = LongJob()
    with job.run():                                   # in the thread that works
        job.step(tr("I ask for the emails"))
        for i, page in enumerate(pages): job.step(tr("I read the pages"), i, len(pages))
        job.result(tr("{0} new houses.", n))          # or job.fail(tr("…"))
    @router.get("/check") → job.view()                # the page draws it with <hxk-job path="…/check">

An exception that leaves ``run`` becomes the error, in words (``failures``), and goes on to the caller. Two threads on
the same job (one asked by hand, one by an arrived email) count as one, from the first start to the last end.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Callable

from hestia_common import failures


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class LongJob:
    def __init__(self, next_at: Callable[[], str | None] | None = None):
        self._lock = threading.Lock()
        self._running = 0
        self._next = next_at or (lambda: None)
        self._s: dict[str, Any] = {"step": "", "done": 0, "total": 0, "started_at": None, "finished_at": None,
                                   "result": "", "error": ""}

    @contextmanager
    def run(self):
        with self._lock:
            self._running += 1
            if self._running == 1:
                self._s.update(step="", done=0, total=0, started_at=_now(), finished_at=None, result="", error="")
        try:
            yield self
        except Exception as exc:
            self.fail(failures.why(exc).text)
            raise
        finally:
            with self._lock:
                self._running -= 1
                if not self._running:
                    self._s.update(step="", done=0, total=0, finished_at=_now())

    @property
    def running(self) -> bool:
        return self._running > 0

    def step(self, text: str, done: int = 0, total: int = 0) -> None:
        """What it does now; with ``total`` also how far it is."""
        self._s.update(step=text, done=int(done), total=int(total))

    def result(self, text: str) -> None:
        """How it ended, in one sentence. It takes the place of an error of a try before it."""
        self._s.update(result=text, error="")

    def fail(self, text: str) -> None:
        self._s.update(error=text, result="")

    def view(self) -> dict[str, Any]:
        return {**self._s, "running": self.running, "next_at": self._next() or None}
