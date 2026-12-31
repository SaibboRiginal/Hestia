"""The owner's calendar: one place for everything with a date (docs/work/2026-12-22-pages-redesign §3.3).

``span(start, end)`` puts together, in layers the owner can show or hide:

- ``commitments``: the linked calendars (Google, Outlook) and what the owner writes here without one;
- ``reminders``: things to remember at a time;
- ``plan``: the weekly plan (workouts, care);
- ``deadlines`` and any other layer a module declares on its agenda event, ``params.calendar`` =
  ``{layer, label?, detail?, page?, timed?}`` (``timed`` = it has its hour, a visit; without it, a day; nothing declared = the module's own work, not the owner's calendar);
- ``people``: birthdays, anniversaries, special days, public holidays;
- ``own``: what the assistant does by herself, only when asked for.

``create``/``change``/``remove`` write where the thing lives: the linked calendar through Hecate (and the Archive copy
at once, so the page never waits for the next sync), the Archive alone when no calendar is linked (source ``local``),
the agenda, or the weekly plan.
"""
from __future__ import annotations

import logging
import re
import threading
import uuid
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any

from core import archive_client
from core import chronos_settings as CS
from hestia_common import failures
from hestia_common.i18n import language, t as tr
from services import agenda as A
from services import coach, special
from services.day_view import _bounds, _tz, is_owners, whole_day

logger = logging.getLogger("hestia_chronos.my_calendar")

LOCAL = "local"
PROVIDERS = ("google", "outlook")
LAYERS = {"commitments": "Commitments", "reminders": "Reminders", "plan": "Training and care", "deadlines": "Deadlines",
          "people": "People and holidays", "own": "What I do"}
_BACK = timedelta(days=31)               # an event that began before the range and still goes on
_DAY = (time(9), time(22))               # the hours the «free» sentence talks about
_FREE = timedelta(hours=2)               # shorter gaps are not worth a sentence
_OFTEN = re.compile(r"FREQ=(MINUTELY|HOURLY)|BYHOUR=\d+,|BYMINUTE=\d+,", re.I)   # own jobs that would fill the day


class CalendarError(Exception):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


# ── reading ─────────────────────────────────────────────────────────────────


def _when(value: Any) -> datetime | None:
    try:
        return A._parse(value, A._TZ_DEFAULT).astimezone(_tz()) if value else None
    except (TypeError, ValueError):
        return None


def _entry(ref: str, layer: str, title: Any, *, start: datetime | None = None, end: datetime | None = None,
           first: date | None = None, last: date | None = None, **more: Any) -> dict:
    """One thing of the calendar. ``first``/``last`` (days, both included) are always there; ``start``/``end`` only when
    it has a time. ``can``: what the owner may do to it here: ``edit`` ``move`` ``remove``."""
    first = first or start.date()
    if last is None:
        last = (end - timedelta(seconds=1)).date() if end and start and end > start else first
    out = {"id": ref, "layer": layer, "title": str(title or tr("Appointment")).strip(), "detail": "", "note": "",
           "all_day": start is None, "start": start.isoformat() if start else None, "end": end.isoformat() if end else None,
           "first": first.isoformat(), "last": max(first, last).isoformat(), "state": "", "can": [], "module": "", "page": "",
           "link": "", "occurrence": "", "source": ""}
    return {**out, **{k: v for k, v in more.items() if v is not None}}


def _events(start: datetime, end: datetime) -> list[dict]:
    out = []
    for r in archive_client.list_items(from_time=(start - _BACK).isoformat(), to_time=end.isoformat(),
                                       exclude_source=A.SOURCE, limit=2000, ongoing=True) or []:
        if not isinstance(r, dict) or r.get("source") == A.SOURCE or r.get("status") == "cancelled":
            continue
        reminder = r.get("kind") == "reminder"
        source, ext = str(r.get("source") or ""), str(r.get("external_id") or "")
        more = {"detail": r.get("location") or "", "note": r.get("description") or "", "link": r.get("html_link") or "",
                "source": source, "can": ["edit", "move", "remove"] if ext and source in (*PROVIDERS, LOCAL) else []}
        ref, layer = f"{source}:{ext}" if ext else f"row:{r.get('id')}", "reminders" if reminder else "commitments"
        if r.get("all_day"):
            first, stop = whole_day(r.get("start_at")), whole_day(r.get("end_at"))
            if first is None:
                continue
            last = stop - timedelta(days=1) if stop and stop > first else first
            if last < start.date() or first >= end.date():
                continue
            out.append(_entry(ref, layer, r.get("title"), first=first, last=last, **more))
            continue
        s, e = _when(r.get("start_at")), _when(r.get("end_at"))
        if s is None or s >= end or ((e or s) <= start and s < start):
            continue
        out.append(_entry(ref, layer, r.get("title"), start=s, end=e if e and e > s else None, **more))
    return out


def kept_here(start: datetime, end: datetime) -> list[dict]:
    """The commitments and reminders that live only here, in the shape of a provider's list."""
    rows = archive_client.list_items(from_time=start.isoformat(), to_time=end.isoformat(), source=LOCAL, limit=250) or []
    return [{"provider": LOCAL, "event_id": str(r.get("external_id") or ""), "title": r.get("title"),
             "description": r.get("description"), "start_datetime": r.get("start_at"), "end_datetime": r.get("end_at"),
             "location": r.get("location"), "html_link": None} for r in rows]


def _from_agenda(items: list[dict], start: datetime, end: datetime, own: bool) -> list[dict]:
    """The owner's reminders and appointments in the agenda, special days, what modules put in the owner's calendar."""
    out = []
    for item in items:
        key, params = str(item["key"]), item.get("params") or {}
        if params.get("coach") or key.startswith("coach.") or item["status"] == "cancelled":
            continue
        sp, shown = special.special_of(item), params.get("calendar") or {}
        mine = is_owners(item) and item["type"] in ("task", "event")
        if not (sp or shown or mine or own) or (own and not (sp or shown or mine)
                                                and (item["type"] == "window" or _OFTEN.search(item.get("recurrence") or ""))):
            continue
        try:
            found = A.occurrences(item, start, end)
        except Exception as exc:  # noqa: BLE001 — one wrong rule never empties the calendar
            logger.warning("[🔄] event=calendar_expand_failed item=%s error=%s fallback=without", key, exc)
            continue
        for o in found:
            s, e = _when(o["start"]), _when(o["end"])
            run = o.get("run") or {}
            state = ("skipped" if o["skipped"] else "done" if run.get("ok") or o.get("status") == "completed" else
                     "failed" if run or o.get("status") == "failed" else "")
            ref = f"agenda:{key}"
            if sp:
                out.append(_entry(ref, "people", o["title"], first=s.date(), last=s.date(), detail=sp.get("note") or "", page="events",
                                  module="chronos"))
            elif shown:
                timed = bool(shown.get("timed"))
                out.append(_entry(ref, str(shown.get("layer") or "commitments"), shown.get("label") or o["title"],
                                  start=s if timed else None, end=e if timed else None, first=s.date(), last=s.date(), detail=shown.get("detail") or "", module=item["owner"],
                                  page=shown.get("page") or "", state=state))
            elif mine:
                out.append(_entry(ref, "reminders" if o["type"] == "task" else "commitments", o["title"], start=s, end=e, state=state,
                                  note=item.get("description") or "", occurrence=o["occurrence"] if o["recurring"] else "",
                                  can=["edit", "move", "remove"]))
            else:
                out.append(_entry(ref, "own", o["title"], start=s, end=e, state=state, module="chronos", page="agenda",
                                  occurrence=o["occurrence"]))
    return out


def _from_plan(items: list[dict], start: date, end: date) -> list[dict]:
    out = []
    for raw in items:
        if not (raw.get("params") or {}).get("coach"):
            continue
        i = coach._item_view(raw)
        if i["status"] not in ("planned", "done", "skipped") or (raw["status"] == "cancelled" and i["status"] != "skipped"):
            continue
        s, e = _when(i["start_at"]), _when(i["end_at"])
        day = date.fromisoformat(i["date"])
        if not start <= day < end:
            continue
        timed = s is not None and i["kind"] != "slot"
        out.append(_entry(f"plan:{i['key']}", "plan", i["title"], start=s if timed else None, end=e if timed else None, first=day, last=day,
                          detail=(i.get("variant") or {}).get("note") or "", note=i["reason"], module=i["module"], page=i["link"],
                          state=i["status"] if i["status"] != "planned" else "",
                          can=["move", "remove"] if timed and i["status"] == "planned" else []))
    return out


@lru_cache(maxsize=1)
def country() -> str:
    """The country of the clock (``TZ``), for the public holidays; '' when the system does not say."""
    zone = A._TZ_DEFAULT
    texts = []
    try:
        texts.append(resources.files("tzdata.zoneinfo").joinpath("zone.tab").read_text(encoding="utf-8"))
    except (ModuleNotFoundError, FileNotFoundError):
        pass
    system = Path("/usr/share/zoneinfo/zone.tab")
    if system.is_file():
        texts.append(system.read_text(encoding="utf-8"))
    for line in "\n".join(texts).splitlines():
        cells = line.split("\t")
        if len(cells) > 2 and cells[2].strip() == zone:
            return cells[0]
    return ""


def _holidays(start: date, end: date) -> list[dict]:
    code = country()
    if not code:
        return []
    import holidays
    years = range(start.year, end.year + 1)
    spoken = getattr(holidays.country_holidays(code), "supported_languages", ()) or ()
    chosen = next((x for x in spoken if x.split("_")[0] == language()), None)
    found = holidays.country_holidays(code, years=years, language=chosen)
    return [_entry(f"holiday:{d.isoformat()}", "people", name.replace("; ", " · "), first=d, last=d)
            for d, name in sorted(found.items()) if start <= d < end]


def span(first: date, last: date, own: bool = False) -> list[dict]:
    """Everything from ``first`` to ``last`` (both included), in order; a source that fails is left out (logged), the
    store of the events and of the agenda is not: without it the days would look free."""
    start, end = _bounds(first)[0], _bounds(last)[1]
    rows: list[dict] = []

    def add(name: str, build) -> None:
        try:
            rows.extend(build())
        except archive_client.ArchiveDown:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("[🔄] event=calendar_source_failed source=%s error=%s fallback=without", name, exc)

    add("events", lambda: _events(start, end))
    items = A.list_items(include_cancelled=True)
    add("agenda", lambda: _from_agenda(items, start, end, own))
    add("plan", lambda: _from_plan(items, first, last + timedelta(days=1)))
    add("holidays", lambda: _holidays(first, last + timedelta(days=1)))
    now = datetime.now(_tz())
    for r in rows:
        over = _when(r["end"] or r["start"]) < now if not r["all_day"] else date.fromisoformat(r["last"]) < now.date()
        if not r["state"] and over:
            r["state"] = "past"
    order = list(LAYERS)
    # Whole days first, then by time; what the plan leaves «at some point of the day» comes last, it can wait.
    rows.sort(key=lambda r: (r["first"], 2 if r["all_day"] and r["layer"] == "plan" else 0 if r["all_day"] else 1, r["start"] or "",
                             order.index(r["layer"]) if r["layer"] in order else 99, r["title"]))
    return rows


def on_day(rows: list[dict], d: date) -> list[dict]:
    day = d.isoformat()
    return [r for r in rows if r["first"] <= day <= r["last"]]


# ── what the page says ──────────────────────────────────────────────────────


def _hour(t: datetime) -> str:
    return f"{t.hour}:{t.minute:02d}" if t.minute else str(t.hour)


def free(rows: list[dict], d: date) -> str:
    """One sentence about the free time of a day, '' when there is nothing worth saying."""
    now = datetime.now(_tz())
    if d < now.date():
        return ""
    lo, hi = (datetime.combine(d, t, tzinfo=_tz()) for t in _DAY)
    begin = max(lo, now) if d == now.date() else lo
    taken = sorted((_when(r["start"]), _when(r["end"]) or _when(r["start"]) + timedelta(minutes=30)) for r in on_day(rows, d)
                   if not r["all_day"] and r["layer"] in ("commitments", "plan") and r["state"] != "skipped")
    taken = [(s, e) for s, e in taken if e > begin and s < hi]
    if hi - begin < _FREE:
        return ""
    if not taken:
        return tr("Free for the rest of the day.") if begin > lo else tr("Free all day.")
    gaps, at = [], begin
    for s, e in taken:
        gaps.append((at, s))
        at = max(at, e)
    gaps.append((at, hi))
    s, e = max(gaps, key=lambda g: g[1] - g[0])
    if e - s < _FREE:
        return ""
    if s == begin:
        return tr("Free until {0}.", _hour(e))
    return tr("Free from {0} on.", _hour(s)) if e == hi else tr("Free from {0} to {1}.", _hour(s), _hour(e))


def _join(names: list[str]) -> str:
    names = list(dict.fromkeys(names))
    return names[0] if len(names) == 1 else tr("{0} and {1}", ", ".join(names[:-1]), names[-1])


def headline(rows: list[dict], today: date) -> dict:
    """The sentence on top of the page: what is left of today, then tomorrow."""
    mine = [r for r in rows if r["layer"] != "own" and r["state"] not in ("done", "skipped")]
    timed = [r for r in on_day(mine, today) if not r["all_day"]]
    left = [r for r in timed if r["state"] != "past"]
    if len(left) > 3:
        text = tr("Today you still have {0} things, first {1} at {2}.", len(left), left[0]["title"], _hour(_when(left[0]["start"])))
    elif left:
        text = tr("Today there is still {0}.", _join([r["title"] for r in left]))
    else:
        text = tr("You are done for today.") if timed else tr("Today is free.")
    due = [r["title"] for r in on_day(mine, today) if r["layer"] == "deadlines"]
    nxt = on_day(mine, today + timedelta(days=1))
    first = next((r for r in nxt if not r["all_day"]), None)
    if first:
        after = tr("Tomorrow the first thing is {0}, at {1}.", first["title"], _hour(_when(first["start"])))
    else:
        after = tr("Tomorrow: {0}.", _join([r["title"] for r in nxt[:3]])) if nxt else tr("Tomorrow is free.")
    return {"text": text, "sub": " ".join([*([tr("Due today: {0}.", _join(due[:3]))] if due else []), after])}


def view(first: date, last: date, own: bool = False) -> dict:
    """The page: the things of the range, a sentence per day about the free time, the headline about today."""
    if last < first or (last - first).days > 62:
        raise CalendarError(tr("The period is not valid."))
    rows = span(first, last, own)
    today = datetime.now(_tz()).date()
    near = rows if first <= today and last > today else span(today, today + timedelta(days=1))
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    layers = [k for k in LAYERS if k != "own"] + sorted({r["layer"] for r in rows} - set(LAYERS)) + ["own"]
    return {"first": first.isoformat(), "last": last.isoformat(), "today": today.isoformat(), "items": rows,
            "free": {d.isoformat(): text for d in days if (text := free(rows, d))},
            "layers": [{"id": k, "label": tr(LAYERS.get(k, k.capitalize()))} for k in layers],
            "headline": headline(near, today)}


# ── writing ─────────────────────────────────────────────────────────────────


def _hecate(method: str, path: str, **kw: Any) -> tuple[int, Any]:
    return coach._route("hecate", method, path, **kw)


def _refused(where: str, status: int, payload: object) -> str:
    """Why Google or Microsoft did not take it, in words."""
    rows = payload.get("results") if isinstance(payload, dict) else None
    told = next((str(r.get("error")) for r in rows or [] if isinstance(r, dict) and r.get("error")), "")
    name = "Google" if where == "google" else "Microsoft"
    return (failures.why(told, name) if told and status < 400 else failures.of_answer(status, payload, name)).text


def linked() -> str:
    """The calendar new commitments go to: the first linked one, '' without any."""
    try:
        status, payload = _hecate("GET", "api/gateway/providers")
    except Exception as exc:  # noqa: BLE001
        logger.warning("[🔄] event=calendar_providers_unavailable error=%s", exc)
        raise CalendarError(failures.why(exc).text, 503) from exc
    active = ((payload or {}).get("runtime") or {}).get("active") or [] if status < 400 and isinstance(payload, dict) else []
    return next((p for p in PROVIDERS if p in active), "")


def synced_calendar() -> str:
    return str(CS.settings.get(CS.SYNC_CALENDAR_ID) or "primary").strip() or "primary"


def _times(body: dict, old: dict | None = None) -> dict:
    """``start``/``end`` (ISO with or without offset, local when without) and ``all_day`` → stored and provider shapes."""
    old = old or {}
    all_day = bool(body.get("all_day", old.get("all_day", False)))
    raw, stop = body.get("start") or old.get("start_at"), body.get("end")
    try:
        if all_day:
            first = whole_day(raw)
            last = whole_day(stop) if stop else first       # the owner says the last day, calendars store the day after
            if not stop and old.get("all_day") and old.get("end_at"):
                last = first + (whole_day(old["end_at"]) - whole_day(old["start_at"])) - timedelta(days=1)
            if first is None:
                raise ValueError
            if last < first:
                raise CalendarError(tr("The end comes before the start."))
            return {"all_day": True, "start": first.isoformat(), "end": (last + timedelta(days=1)).isoformat()}
        start = A._parse(raw, A._TZ_DEFAULT).astimezone(_tz())
        end = A._parse(stop, A._TZ_DEFAULT).astimezone(_tz()) if stop else None
    except (TypeError, ValueError) as exc:
        raise CalendarError(tr("The date is not valid.")) from exc
    if end is None and old.get("end_at") and not old.get("all_day"):
        end = start + (_when(old["end_at"]) - _when(old["start_at"]))      # moving keeps how long it lasts
    if end and end < start:
        raise CalendarError(tr("The end comes before the start."))
    return {"all_day": False, "start": start.isoformat(), "end": end.isoformat() if end else None}


def _keep(source: str, ext: str, title: str, when: dict, *, kind: str = "event", location: str = "", note: str = "",
          old: dict | None = None) -> dict:
    old = old or {}
    saved = archive_client.upsert_calendar_item(
        external_id=ext, source=source, kind=kind, title=title, description=note or None, start_at=when["start"], end_at=when["end"],
        all_day=when["all_day"], location=location or None, attendees=old.get("attendees"), recurrence=old.get("recurrence"),
        html_link=old.get("html_link"), nag_enabled=True)
    if not saved:
        raise CalendarError(tr("Not saved. {0}", failures.say("off", archive=True)), 503)
    return saved


def _changed() -> None:
    """A commitment was written: the weekly plan makes room for it, without keeping the page waiting."""
    def run() -> None:
        try:
            coach.on_calendar_synced()
        except Exception as exc:  # noqa: BLE001
            logger.warning("[🔄] event=calendar_replan_failed error=%s", exc)
    threading.Thread(target=run, daemon=True, name="chronos-calendar-replan").start()


def _provider_times(when: dict) -> dict:
    """What Hecate gets: local wall time and the name of the zone, or bare days."""
    if when["all_day"]:
        return {"start_datetime": when["start"], "end_datetime": when["end"], "all_day": True, "timezone": A._TZ_DEFAULT}
    start = _when(when["start"])
    end = _when(when["end"]) or start + timedelta(hours=1)
    return {"start_datetime": start.isoformat(), "end_datetime": end.isoformat(), "all_day": False, "timezone": A._TZ_DEFAULT}


def create(body: dict) -> dict:
    """``{title, start, end?, all_day?, location?, note?, kind: commitment | reminder}``. A commitment goes to the linked
    calendar; without one, and always for a reminder, it stays here."""
    title = str(body.get("title") or "").strip()[:300]
    if not title:
        raise CalendarError(tr("Write what it is."))
    when = _times(body)
    location, note = str(body.get("location") or "").strip(), str(body.get("note") or "").strip()
    reminder = body.get("kind") == "reminder"
    where = "" if reminder else linked()
    if where:
        when["end"] = when["end"] or (_when(when["start"]) + timedelta(hours=1)).isoformat()
        event = {"title": title, "location": location or None, "description": note or None, **_provider_times(when)}
        status, payload = _hecate("POST", "api/gateway/calendar/events", timeout=25,
                                  body={"event": event, "target_providers": [where], "calendar_id": synced_calendar()})
        made = next((r for r in (payload or {}).get("results") or [] if r.get("success")), None) if status < 400 and isinstance(payload, dict) else None
        if not made:
            logger.warning("event=calendar_create_failed provider=%s status=%s", where, status)
            raise CalendarError(tr("Your calendar did not take it. {0}", _refused(where, status, payload)), 502)
        ext = str(made["event_id"])
        from services import sync_worker
        sync_worker.know(where, ext)
    else:
        where, ext = LOCAL, uuid.uuid4().hex[:12]
        if not reminder and not when["all_day"] and not when["end"]:
            when["end"] = (_when(when["start"]) + timedelta(hours=1)).isoformat()
    _keep(where, ext, title, when, kind="reminder" if reminder else "event", location=location, note=note)
    logger.info("event=calendar_created source=%s kind=%s", where, "reminder" if reminder else "event")
    if not reminder:
        _changed()
    return {"status": "ok", "id": f"{where}:{ext}", "source": where, "title": title, "start": when["start"], "end": when["end"],
            "all_day": when["all_day"]}


def _split(ref: str) -> tuple[str, str]:
    kind, _, rest = str(ref or "").partition(":")
    if not rest or kind not in (*PROVIDERS, LOCAL, "agenda", "plan"):
        raise CalendarError(tr("This can't be changed here."), 404)
    return kind, rest


def _row(source: str, ext: str) -> dict:
    found = archive_client.list_items(source=source, external_ids=ext, limit=1)
    if not found:
        raise CalendarError(tr("It is no longer in your calendar."), 404)
    return found[0]


def change(ref: str, body: dict) -> dict:
    """Same fields as :func:`create`, only the ones to change (``occurrence`` for one time of a repeated thing)."""
    kind, rest = _split(ref)
    if kind == "plan":
        coach.move(rest, str(body.get("start") or ""), body.get("end"))
        return {"status": "ok", "id": ref}
    if kind == "agenda":
        when = {k: body[k] for k in ("start", "end") if body.get(k)}
        if body.get("occurrence") and when:
            old = next((o for o in A.occurrences(A.get(rest), *_around(body["occurrence"])) if o["occurrence"] == body["occurrence"]), {})
            stop = body.get("end")
            if not stop and old.get("end") and body.get("start"):
                stop = (_when(body["start"]) + (_when(old["end"]) - _when(old["start"]))).isoformat()
            A.move_occurrence(rest, body["occurrence"], body.get("start"), stop)
            when = {}
        words = {k: v for k, v in {"title": body.get("title"), "description": body.get("note")}.items() if v is not None}
        if when or words:
            A.update(rest, {**words, **{f"{k}_at": v for k, v in when.items()}})
        return {"status": "ok", "id": ref}
    old = _row(kind, rest)
    when = _times(body, old) if any(k in body for k in ("start", "end", "all_day")) else _times({}, old)
    title = str(body.get("title") or old.get("title") or "").strip()[:300]
    location = str(body["location"] if body.get("location") is not None else old.get("location") or "").strip()
    note = str(body["note"] if body.get("note") is not None else old.get("description") or "").strip()
    if kind != LOCAL:
        updates: dict[str, Any] = {k: v for k, v, sent in (("title", title, "title"), ("location", location, "location"),
                                                           ("description", note, "note")) if body.get(sent) is not None}
        if any(k in body for k in ("start", "end", "all_day")):
            updates.update(_provider_times(when))
        status, payload = _hecate("PUT", f"api/gateway/calendar/events/{rest}", timeout=25,
                            body={"provider": kind, "updates": updates, "calendar_id": synced_calendar()})
        if status >= 400:
            logger.warning("event=calendar_change_failed provider=%s status=%s", kind, status)
            raise CalendarError(tr("Your calendar did not take the change. {0}", _refused(kind, status, payload)), 502)
    _keep(kind, rest, title, when, kind=old.get("kind") or "event", location=location, note=note, old=old)
    _changed()
    return {"status": "ok", "id": ref}


def _around(occurrence: str) -> tuple[datetime, datetime]:
    at = A._parse(occurrence, "UTC")
    return at - timedelta(days=9), at + timedelta(days=9)


def remove(ref: str, occurrence: str = "") -> dict:
    kind, rest = _split(ref)
    if kind == "plan":
        coach.skip(rest)
    elif kind == "agenda":
        A.skip(rest, occurrence) if occurrence else A.cancel(rest)
    else:
        if kind != LOCAL:
            status, payload = _hecate("DELETE", f"api/gateway/calendar/events/{rest}", timeout=25,
                                query={"provider": kind, "calendar_id": synced_calendar()})
            if status >= 400 and status not in (404, 410):
                logger.warning("event=calendar_remove_failed provider=%s status=%s", kind, status)
                raise CalendarError(tr("Your calendar did not take the change. {0}", _refused(kind, status, payload)), 502)
        archive_client.delete_calendar_item_by_external(kind, rest)
    return {"status": "ok", "id": ref}
