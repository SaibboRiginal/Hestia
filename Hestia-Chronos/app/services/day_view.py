"""What a day looks like from Chronos — the user's calendar plus Hestia's own agenda.

Two users (docs/work/2026-10-20-daily-recap):

- ``recap(day, nxt)``: the agenda piece of the daily recap — the user's events of ``day`` and ``nxt``, assistant
  tasks done / skipped / failed, jobs that failed (a job that works is not news);
- ``busy(start, end)``: the user's events overlapping a range, used by flexible jobs (§3.8) to fire around them.

The user's calendar = Archive calendar items of every source but ``hestia`` (synced Google/Outlook + local events).
"""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from core import archive_client
from services import agenda as A
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_chronos.day_view")

_MAX_LINES = 6


def _tz() -> ZoneInfo:
    return ZoneInfo(A._TZ_DEFAULT)


def _dt(value: Any) -> datetime | None:
    try:
        return A._parse(value, A._TZ_DEFAULT).astimezone(_tz())
    except (TypeError, ValueError):
        return None


def whole_day(value: Any) -> date | None:
    """The date of an all-day event: providers give a bare date, the Archive keeps it as midnight UTC."""
    if isinstance(value, str) and len(value) == 10:
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    at = _dt(value) if value else None
    if at is None:
        return None
    utc = at.astimezone(timezone.utc)
    return utc.date() if utc.time() == time(0) else at.date()


def user_events(start: datetime, end: datetime) -> list[dict]:
    """The user's events overlapping [start, end), sorted, with parsed ``_start``/``_end`` (local time; an all-day event
    goes from midnight to midnight). What began before and still goes on is there too.
    Archive unreachable → ``ArchiveDown``: a day that could not be read is not a free day."""
    rows = archive_client.list_items(from_time=(start - timedelta(days=1)).isoformat(), to_time=end.isoformat(),
                                     exclude_source=A.SOURCE, limit=500, ongoing=True)
    out = []
    for r in rows or []:
        if not isinstance(r, dict) or r.get("source") == A.SOURCE or r.get("status") == "cancelled":
            continue
        if r.get("all_day"):
            first, stop = whole_day(r.get("start_at")), whole_day(r.get("end_at"))
            if first is None:
                continue
            s = _bounds(first)[0]
            e = _bounds(stop)[0] if stop and stop > first else _bounds(first)[1]
        else:
            s = _dt(r.get("start_at"))
            if s is None:
                continue
            e = _dt(r.get("end_at")) or s
        if e < start or s >= end or (e == start and e > s):
            continue
        out.append({**r, "_start": s, "_end": e})
    return sorted(out, key=lambda r: r["_start"])


def busy(start: datetime, end: datetime) -> list[tuple[datetime, datetime, str]]:
    """Timed (not all-day) user events overlapping [start, end) as ``(start, end, title)``."""
    return [(r["_start"], r["_end"], str(r.get("title") or "commitment"))
            for r in user_events(start, end) if not r.get("all_day") and r.get("kind") != "reminder"]


def _event_line(r: dict) -> str:
    title = str(r.get("title") or tr("Appointment")).strip()
    if r.get("all_day"):
        return tr("{0} (all day)", title)
    return f"{r['_start'].strftime('%H:%M')} {title}"


def _bounds(d: date) -> tuple[datetime, datetime]:
    return (datetime.combine(d, time(0, 0), tzinfo=_tz()),
            datetime.combine(d + timedelta(days=1), time(0, 0), tzinfo=_tz()))


def _cap(lines: list[str]) -> list[str]:
    return lines if len(lines) <= _MAX_LINES else lines[:_MAX_LINES - 1] + [tr("and {0} more", len(lines) - _MAX_LINES + 1)]


def recap(day: date, nxt: date) -> dict:
    """Facts for the daily recap: plain data, no LLM."""
    done: list[dict] = []
    missed: list[dict] = []
    upcoming: list[dict] = []
    d0, d1 = _bounds(day)
    n0, n1 = _bounds(nxt)

    events = user_events(d0, d1)
    if events:
        done.append({"text": tr("Appointments: ") + ", ".join(_cap([_event_line(r) for r in events]))})

    tasks_done, handled, tasks_skipped, failed = [], [], [], []
    for o in A.agenda(d0, d1, include_done=True):
        if o["type"] == "task":
            run = o.get("run") or {}
            if o["skipped"]:
                tasks_skipped.append(o["title"])
            elif run and not run.get("ok"):
                failed.append(o["title"])
            elif run or o.get("status") == "completed":
                (tasks_done if is_owners(o) else handled).append(o["title"])
        elif o["type"] == "job" and (o.get("run") or {}).get("ok") is False:
            failed.append(o["title"])
    if tasks_done:
        done.append({"text": tr("alt::Done: ") + ", ".join(_cap(list(dict.fromkeys(tasks_done)))), "tone": "success"})
    if tasks_skipped:
        missed.append({"text": tr("alt2::Skipped: ") + ", ".join(_cap(list(dict.fromkeys(tasks_skipped)))), "tone": "warning"})
    if failed:
        missed.append({"text": tr("Failed: ") + ", ".join(_cap(list(dict.fromkeys(failed)))), "tone": "danger"})

    for r in user_events(n0, n1):
        upcoming.append({"text": _event_line(r), "at": r["_start"].isoformat()})
    for o in A.agenda(n0, n1, type_="task"):
        if not o["skipped"]:
            s = _dt(o["start"])
            upcoming.append({"text": f"{s.strftime('%H:%M')} {o['title']}" if s else o["title"], "at": o["start"]})
    upcoming.sort(key=lambda x: x.get("at") or "")
    out = {"done": done, "missed": missed, "next": upcoming[:_MAX_LINES]}
    if handled:
        out["handled"] = [{"text": t} for t in _cap(list(dict.fromkeys(handled)))]
    return out


# ── the whole day on one line of time («Today» page, docs/work/2026-12-22-today-page) ──
def is_owners(o: dict) -> bool:
    """A reminder or appointment of the owner in the assistant's agenda, not one of the assistant's own jobs."""
    return o.get("owner") == "user" or o.get("created_by") == "user"


def _entry(at: Any, title: str, kind: str, *, end: Any = None, all_day: bool = False, detail: str = "",
           module: str = "chronos", page: str = "agenda", state: str = "", ref: str = "") -> dict:
    s, e = _dt(at), _dt(end) if end else None
    return {"ref": ref, "at": s.isoformat() if s else None, "end": e.isoformat() if e else None, "all_day": all_day,
            "title": str(title or tr("Appointment")).strip(), "detail": str(detail or "").strip(), "kind": kind,
            "module": module, "page": page, "state": state}


def day(d: date) -> list[dict]:
    """Everything with a time on ``d``: the owner's calendar, his reminders, the weekly plan, special days. In order,
    all-day first. ``state``: done · skipped · past · next · later. A failing source is left out (logged);
    without the Archive there is no day to show (``ArchiveDown``)."""
    from services import coach, special
    start, end = _bounds(d)
    now = datetime.now(_tz())
    rows: list[dict] = []

    def add(name: str, build) -> None:
        try:
            rows.extend(build())
        except archive_client.ArchiveDown:      # the calendar itself could not be read: not a free day
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("[🔄] event=day_source_failed source=%s error=%s fallback=without", name, exc)

    add("calendar", lambda: [_entry(r["_start"].isoformat(), r.get("title"),
                                    "reminder" if r.get("kind") == "reminder" else "event", end=r["_end"].isoformat(),
                                    all_day=bool(r.get("all_day")), detail=r.get("location") or "",
                                    ref=str(r.get("id") or "")) for r in user_events(start, end)])
    add("agenda", lambda: [_entry(o["start"], o["title"], "reminder" if o["type"] == "task" else "event", end=o.get("end"),
                                  ref=o["key"], state="skipped" if o["skipped"] else
                                  "done" if o["type"] == "task" and ((o.get("run") or {}).get("ok")
                                                                     or o.get("status") == "completed") else "")
                           for o in A.agenda(start, end, include_done=True)
                           if o["type"] in ("task", "event") and is_owners(o) and o.get("status") != "cancelled"
                           and not special.special_of(o) and not str(o["key"]).startswith("coach.")])
    add("plan", lambda: [_entry(i["start_at"], i["title"], "plan", end=i.get("end_at"), detail=i.get("reason") or "",
                                module=i["module"], page=i.get("link") or "", ref=i["key"],
                                state=i["status"] if i["status"] in ("done", "skipped") else "")
                         for i in coach.today_items(d)])
    add("special", lambda: [_entry(start.isoformat(), s["title"], "special", all_day=True, detail=s.get("note") or "",
                                   ref=s["key"]) for s in special.list_special(d) if s["in_days"] == 0])
    rows.sort(key=lambda r: (not r["all_day"], r["at"] or ""))
    found_next = False
    for r in rows:
        if r["state"] or r["all_day"]:
            continue
        last = _dt(r["end"] or r["at"])
        if last and last < now:
            r["state"] = "past"
        else:
            r["state"] = "later" if found_next else "next"
            found_next = True
    return rows
