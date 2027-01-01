"""The path of the day (docs/work/2026-12-24-day-in-one-tap §3.3): the steps every module puts on it
(``hestia_common.day_steps``) and the calendar on one line of time.

A plan is only a suggestion. What is still possible is open; what was done stays where it really happened; what was not done and
is not possible any more leaves the path without a trace. A step without an hour stands in its part of the day, and never before
now: what can still be done comes before what has a later hour.
"""
from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from typing import Any

from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_athena")

START = {"morning": 7 * 60, "midday": 12 * 60 + 30, "afternoon": 16 * 60, "evening": 18 * 60, "any": 9 * 60}    # minute where the part stands; the rank adds its minutes
OVER = {"morning": 14, "midday": 16, "afternoon": 21, "evening": 24, "any": 24}                          # hour when an open step of it is over
WORDS = {"morning": "in the morning", "midday": "at lunch", "afternoon": "in the afternoon", "evening": "in the evening", "any": "when you like"}
TIMEOUT = 6.0


def when(item: dict) -> str:
    """The hour, or the words of its part of the day."""
    if item.get("all_day"):
        return tr("all day")
    return str(item.get("at") or "")[11:16] or tr(WORDS.get(str(item.get("slot") or ""), WORDS["any"]))


def _minute(item: dict) -> int:
    """Where it stands on the line: its hour, else the place :func:`lay` gave it, else its part of the day."""
    at = str(item.get("at") or "")
    if len(at) >= 16:
        return int(at[11:13]) * 60 + int(at[14:16])
    if item.get("stands") is not None:
        return int(item["stands"])
    return START.get(str(item.get("slot") or ""), START["any"]) + int(item.get("rank") or 50)


def ordered(items: list[dict]) -> list[dict]:
    return sorted(items, key=lambda i: (not i.get("all_day"), _minute(i), int(i.get("rank") or 50)))


def _local(at: str, now: datetime) -> str:
    """The moment on the owner's clock; '' when it is not one."""
    try:
        t = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
    except ValueError:
        return ""
    return (t.astimezone(now.tzinfo) if t.tzinfo else t).isoformat()


def lay(day_items: list[dict], answers: list[dict], *, now: datetime, skipped: set[str] = frozenset()) -> list[dict]:
    """Calendar + steps → the items of the path. A module that answered puts its own things: the weekly plan only gives them an hour."""
    who = {a["module"] for a in answers}
    plan = {(i.get("module"), i.get("need_id")): i for i in day_items
            if i.get("kind") == "plan" and i.get("need_id") and i.get("state") not in ("done", "skipped")}
    out = [i for i in day_items if i.get("state") != "skipped" and i.get("ref") not in skipped
           and not (i.get("kind") == "plan" and (i.get("module") in who or i.get("state") == "past"))]
    for a in answers:
        for s in a["steps"]:
            sid = f"{a['module']}:{s['id']}"
            done = s.get("state") == "done"
            meant = None if done else next((p for (m, need), p in plan.items() if m == a["module"] and s.get("need")
                                            and (need == s["need"] or str(need).startswith(s["need"] + "."))), None)
            at = _local(s.get("at") or (meant or {}).get("at") or "", now)
            slot = s.get("slot") or "any"
            if not done and (sid in skipped or now.hour >= OVER.get(slot, 24)):
                continue
            if len(at) < 16 or (meant and not s.get("at") and at[:16] < now.isoformat()[:16]):    # the plan said 8:00 and it is 10: any moment is good
                at = ""
            out.append({"ref": sid, "at": at or None, "end": None, "all_day": False, "title": s["title"], "detail": s.get("detail") or "",
                        "kind": "step", "module": a["module"], "page": s.get("page") or "", "state": "done" if done else "later",
                        "slot": slot, "rank": s.get("rank") or 50,
                        **({} if done or at else {"stands": max(START[slot if slot in START else "any"] + int(s.get("rank") or 50), now.hour * 60 + now.minute)}), "icon": s.get("icon") or "",
                        **{k: s[k] for k in ("do", "undo", "label") if s.get(k)}, **({"own_skip": s["skip"]} if s.get("skip") else {})})
    return ordered(out)


class Steps:
    """The steps of every module with ``capabilities.day_endpoint``, in parallel; one that does not answer is left out."""

    def __init__(self, recap):
        self.recap = recap

    def collect(self, day: date) -> list[dict]:
        try:
            sources = self.recap.sources("day_endpoint")
        except Exception as exc:  # noqa: BLE001
            logger.warning("[🔄] event=day_steps_discovery_failed error=%s fallback=calendar_only", exc)
            return []

        def one(src: tuple[str, str]) -> dict | None:
            try:
                status, got = self.recap._route(src[0], "GET", src[1], query={"day": day.isoformat()}, timeout=TIMEOUT)
                if status < 400 and isinstance(got, dict) and not got.get("failed"):
                    return {"module": src[0], "steps": [s for s in got.get("steps") or [] if isinstance(s, dict) and s.get("id") and s.get("title")]}
                logger.warning("[🔄] event=day_steps_failed module=%s status=%s fallback=without", src[0], status)
            except Exception as exc:  # noqa: BLE001
                logger.warning("[🔄] event=day_steps_failed module=%s error=%s fallback=without", src[0], exc)
            return None

        if not sources:
            return []
        with ThreadPoolExecutor(max_workers=max(1, min(8, len(sources)))) as pool:
            return [a for a in pool.map(one, sources) if a]


def find(items: list[dict], ref: str) -> dict | None:
    """The step with this id, else the one he means with these words («the gym», «face»)."""
    ref = str(ref or "").strip()
    hit = next((i for i in items if i.get("ref") == ref), None)
    if hit or not ref:
        return hit
    said = set(re.findall(r"\w{3,}", ref.casefold()))

    def match(i: dict) -> int:
        words = set(re.findall(r"\w{3,}", f"{i.get('title')} {i.get('detail') or ''}".casefold()))
        return sum(1 for w in said if any(w.startswith(x) or x.startswith(w) for x in words))
    steps = [i for i in items if i.get("kind") == "step"]
    best = max(steps, key=match, default=None)
    return best if best and match(best) else None
