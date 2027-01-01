"""What the thoughts already saw today: a model is asked again only when something new appears.

The loop looks around every few minutes (cheap: no model). An observation is cut into facts that do not move by
themselves (a service in trouble, a kind of error, a complaint, a setting): numbers, times and the presence line are
left out. The first round of the day always thinks (proposals need the same finding on several days), then only a fact
not seen yet today calls the model. Errors that come and go do not count twice.
"""
from __future__ import annotations

import re
from typing import Any

from .schemas import ObservationSnapshot

_EVENT = re.compile(r"event=([a-z0-9_]+)")


def _still(text: str) -> str:
    return re.sub(r"\d+", "#", text).strip()


def _error(line: str) -> str:
    """«oracle: 7 errors (e.g. … event=x …)» → service and event; without an event the service alone (texts vary)."""
    event = _EVENT.search(line)
    return f"{line.partition(':')[0]}:{event.group(1) if event else ''}"


def facts(seen: ObservationSnapshot) -> set[str]:
    return {*(f"service {s}" for s in seen.unhealthy_services), *(f"error {_error(e)}" for e in seen.recent_errors),
            *(f"quality {_still(q.partition(' (e.g.')[0])}" for q in seen.quality_issues),
            *(f"setting {s}" for s in seen.settings), *(f"blind {e}" for e in seen.raw_errors),
            *(["failures in a row"] if seen.failure_streak else [])}


class Situation:
    def __init__(self) -> None:
        self._day, self._seen = "", set()

    def news(self, now: set[str], day: str) -> bool:
        return day != self._day or not now <= self._seen

    def thought(self, now: set[str], day: str) -> None:
        """A model answered about these facts."""
        self._seen = (self._seen if day == self._day else set()) | now
        self._day = day

    def kept(self) -> dict[str, Any]:
        return {"day": self._day, "seen": sorted(self._seen)}

    def take_kept(self, kept: dict[str, Any]) -> None:
        self._day, self._seen = str(kept.get("day") or ""), {str(x) for x in kept.get("seen") or []}
