"""Self care in the owner's day: its living card on the home and its steps on the path
(docs/work/2026-12-24-day-in-one-tap)."""
from __future__ import annotations

from datetime import date, datetime

from hestia_common import tiles
from hestia_common.day_steps import call, step
from hestia_common.i18n import t as tr

FACE = "face"
EVENING_HOUR = 15          # from here on the card counts the evening routines, before it the morning ones


class SelfcareDay:
    def __init__(self, hygieia, api: str):
        self.h = hygieia
        self.api = api

    @staticmethod
    def _wanted(p: dict) -> list[dict]:
        return [s for s in p["steps"] if s["include"] and not s.get("optional")]

    def tile(self) -> dict:
        """The steps of this part of the day; when they are done, the next ones."""
        rows = [p for p in self.h.plan()["routines"] if p["state"] in ("due", "suggested", "done") and not p["skipped_id"]]
        now = [p for p in rows if p["slot"] in ("anytime", "evening" if self.h.now().hour >= EVENING_HOUR else "morning")] or rows
        steps = [s for p in now for s in self._wanted(p)]
        if not steps:
            done = sum(1 for p in rows if p["state"] == "done")
            return tiles.tile(tr("nothing left for today") if done else tr("nothing for today"), done=bool(done))
        did = sum(1 for s in steps if s["done"])
        return tiles.tile(tr("steps"), value=tr("{0} of {1}", did, len(steps)), figure=tiles.ring(did, len(steps)), done=did == len(steps))

    def steps(self, day: date) -> list[dict]:
        out = []
        for p in self.h.plan(day.isoformat())["routines"]:
            done = p["state"] == "done" and p["complete"]
            if p["skipped_id"] and not done or not (done or p["state"] in ("due", "suggested", "done")):
                continue
            wanted = self._wanted(p)
            left = sum(1 for s in wanted if not s["done"])
            detail = "" if done or not wanted else tr("one step") if left == 1 else tr("{0} steps", left)
            rid = p["routine_id"]
            slot = {"morning": "morning", "evening": "evening"}.get(p["slot"], "any")
            out.append(step(f"routine:{rid}", p["name"], detail=detail, icon="droplet" if FACE in p["areas"] else p["icon"] or "sparkle",
                            page="today", slot=slot, rank=(10 if FACE in p["areas"] else 30) + (200 if slot == "evening" else 0), state="done" if done else "open",
                            at=str(p["done_at"] or "") if done else "", need=f"routine.{rid}",
                            do=call("POST", f"{self.api}/quick/routine/{rid}"), undo=call("DELETE", f"{self.api}/quick/routine/{rid}"),
                            skip=call("POST", f"{self.api}/routines/{rid}/skip")))
        return out
