"""Shapes of Hercules data (SPEC §3) and their normalization.

Rows travel between the UI (offline outbox), the assistant tools and Archive with the same shapes, so
everything that writes goes through ``normalize(kind, data)``: unknown keys are kept (forward compatible),
known keys are coerced, ids default to new UUIDs.
"""
from __future__ import annotations

import math
import re
import uuid
from datetime import date, timezone
from typing import Any

from .catalog import EQUIPMENT, KINDS, MUSCLES, PATTERNS, JOINTS
from hestia_common.i18n import t as tr  # fixed texts in the owner's language
from hestia_common.typed_numbers import typed_number

SET_TYPES = ("warmup", "normal", "drop", "failure")
PROGRESSIONS = ("double", "linear", "rpe", "none")
SESSION_STATUS = ("active", "done", "discarded")
PLAN_STATUS = ("planned", "skipped", "moved")
PERIODS = ("day", "week", "month")
MEASUREMENTS = {"bodyweight": "kg", "body_fat": "%", "waist": "cm", "chest": "cm", "arm": "cm", "thigh": "cm",
                "hips": "cm", "neck": "cm", "calf": "cm", "forearm": "cm", "shoulders": "cm"}
# Why an exercise was replaced; anything else he says stays as his words.
REPLACED = {"pain": "It hurt", "limit": "One of my limits", "equipment": "Equipment not free", "choice": "I wanted another one"}
LIMIT_LEVELS = {"avoid": "To avoid", "careful": "With care"}
FEEDBACK_TAGS = ("too_heavy", "too_light", "pain", "great", "tired", "bored", "short_time", "technique")


class Invalid(ValueError):
    pass


def new_id() -> str:
    return str(uuid.uuid4())


def day(v: Any) -> str:
    """``YYYY-MM-DD`` of a date sent by a page or a tool; one that does not exist is refused before anything is saved."""
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise Invalid(tr("invalid date: {0}", v))


def moment(v: Any) -> Any:
    """An instant sent by a page, a file or a tool: refused when it is not one, in UTC when it says another zone (rows are
    put in order by this text)."""
    from .store import parse_dt
    at = parse_dt(v)
    if at is None:
        raise Invalid(tr("invalid date: {0}", v))
    return at.astimezone(timezone.utc).isoformat() if at.utcoffset() else v


def _rows(v: Any) -> list[dict]:
    """The items of a list sent by a caller; anything else is refused in plain words."""
    if not isinstance(v or [], list) or any(not isinstance(i, dict) for i in v or []):
        raise Invalid(tr("invalid values: {0}", v))
    return v or []


def _num(v: Any, *, lo: float | None = None, hi: float | None = None, integer: bool = False) -> float | int | None:
    if v is None or v == "":
        return None
    x = typed_number(v)
    if x is None:
        raise Invalid(tr("invalid number: {0!r}", v))
    if not math.isfinite(x):                    # «nan» and «1e999» pass every comparison below
        raise Invalid(tr("invalid number: {0!r}", v))
    if lo is not None and x < lo:
        raise Invalid(tr("{0} below the minimum {1}", v, lo))
    if hi is not None and x > hi:
        raise Invalid(tr("{0} above the maximum {1}", v, hi))
    return int(round(x)) if integer else round(x, 3)


def _str(v: Any, limit: int = 2000) -> str:
    return str(v or "").strip()[:limit]


def _list(v: Any, allowed: dict | tuple | None = None) -> list:
    items = v if isinstance(v, list) else ([] if v in (None, "") else [v])
    out = [str(i).strip() for i in items if str(i).strip()]
    if allowed is not None:
        bad = [i for i in out if i not in allowed]
        if bad:
            raise Invalid(tr("invalid values: {0}", bad))
    return list(dict.fromkeys(out))


def exercise(d: dict) -> dict:
    name = _str(d.get("name"), 120)
    if not name:
        raise Invalid(tr("the exercise needs a name"))
    equip = d.get("equipment") or "other"
    kind = d.get("kind") or "weight_reps"
    pattern = d.get("movement_pattern") or "isolation"
    if equip not in EQUIPMENT or kind not in KINDS or pattern not in PATTERNS:
        raise Invalid(tr("invalid equipment, type or movement pattern"))
    return {**d, "name": name, "aliases": _list(d.get("aliases")),
            "primary_muscles": _list(d.get("primary_muscles"), MUSCLES),
            "secondary_muscles": _list(d.get("secondary_muscles"), MUSCLES),
            "stress_joints": _list(d.get("stress_joints"), JOINTS), "equipment": equip, "kind": kind,
            "movement_pattern": pattern, "unilateral": bool(d.get("unilateral")),
            "is_custom": bool(d.get("is_custom", True)), "archived": bool(d.get("archived")),
            "notes": _str(d.get("notes")), "instructions": _str(d.get("instructions"), 4000),
            "increment_kg": _num(d.get("increment_kg"), lo=0, hi=50), "media_url": _str(d.get("media_url"), 500),
            "favorite": bool(d.get("favorite"))}


def _how(d: dict) -> dict:
    """How a set is done, only what was said: each side on its own, the tempo («3-1-1-0» = down, pause, up, pause), seconds held."""
    tempo = re.sub(r"[\s.:/,]+", "-", _str(d.get("tempo"), 20).lower()).strip("-")
    if re.fullmatch(r"[\dx]{3,4}", tempo):
        tempo = "-".join(tempo)
    if tempo and not re.fullmatch(r"(\d{1,2}|x)(-(\d{1,2}|x)){1,3}", tempo):
        raise Invalid(tr("tempo: seconds like 3-1-1-0"))
    hold = _num(d.get("hold_s"), lo=0, hi=600, integer=True)
    return {**({"per_side": True} if d.get("per_side") in (True, 1, "true") else {}), **({"tempo": tempo} if tempo else {}), **({"hold_s": hold} if hold else {})}


def planned_set(d: dict) -> dict:
    t = d.get("type") or "normal"
    if t not in SET_TYPES:
        raise Invalid(tr("invalid set type: {0}", t))
    rmin = _num(d.get("reps_min", d.get("reps")), lo=0, hi=200, integer=True)
    rmax = _num(d.get("reps_max", d.get("reps")), lo=0, hi=200, integer=True)
    if rmin is not None and rmax is not None and rmin > rmax:
        rmin, rmax = rmax, rmin
    # The repetitions the progression asks today: without them the page would show the top of the range again.
    target = _num(d.get("reps_target"), lo=0, hi=200, integer=True)
    return {"type": t, "reps_min": rmin, "reps_max": rmax, **({"reps_target": target} if target is not None else {}),
            "weight_kg": _num(d.get("weight_kg"), lo=-500, hi=1000), "rpe": _num(d.get("rpe"), lo=1, hi=10), "duration_s": _num(d.get("duration_s"), lo=0, hi=36000, integer=True),
            "distance_m": _num(d.get("distance_m"), lo=0, hi=100000), **_how(d)}


def template_item(d: dict) -> dict:
    if not d.get("exercise_id"):
        raise Invalid(tr("each item of the plan needs an exercise"))
    prog = d.get("progression") or "double"
    if prog not in PROGRESSIONS:
        raise Invalid(tr("invalid progression: {0}", prog))
    sets = [planned_set(s) for s in _rows(d.get("sets"))] or [planned_set({"reps_min": 8, "reps_max": 12}) for _ in range(3)]
    return {"id": d.get("id") or new_id(), "exercise_id": str(d["exercise_id"]),
            "superset": _str(d.get("superset"), 10) or None,
            "rest_seconds": _num(d.get("rest_seconds"), lo=0, hi=1800, integer=True),
            "notes": _str(d.get("notes")), "progression": prog, "priority": _num(d.get("priority"), lo=1, hi=3, integer=True) or 2,
            "sets": sets}


def template(d: dict) -> dict:
    name = _str(d.get("name"), 120)
    if not name:
        raise Invalid(tr("the plan needs a name"))
    return {**d, "name": name, "folder": _str(d.get("folder"), 80), "notes": _str(d.get("notes")),
            "color": _str(d.get("color"), 20), "position": _num(d.get("position"), integer=True) or 0,
            "archived": bool(d.get("archived")), "favorite": bool(d.get("favorite")),
            "items": [template_item(i) for i in _rows(d.get("items"))],
            "revision": _num(d.get("revision"), lo=0, integer=True) or 0}


def program(d: dict) -> dict:
    name = _str(d.get("name"), 120)
    if not name:
        raise Invalid(tr("the programme needs a name"))
    mode = d.get("mode") or "weekly"
    if mode not in ("weekly", "rotation"):
        raise Invalid(tr("program mode: weekly or rotation"))
    days = []
    for x in _rows(d.get("days")):
        if not x.get("template_id"):
            continue
        wd = _num(x.get("weekday"), lo=0, hi=6, integer=True)
        days.append({"weekday": wd, "template_id": str(x["template_id"]), "label": _str(x.get("label"), 40)})
    return {**d, "name": name, "mode": mode, "active": bool(d.get("active", True)), "days": days,
            "start_date": _str(d.get("start_date"), 10), "deload_every_weeks": _num(d.get("deload_every_weeks"), lo=0, hi=52, integer=True),
            "notes": _str(d.get("notes"))}


def session_exercise(d: dict) -> dict:
    if not d.get("exercise_id"):
        raise Invalid(tr("missing exercise"))
    return {"id": d.get("id") or new_id(), "exercise_id": str(d["exercise_id"]),
            "superset": _str(d.get("superset"), 10) or None, "notes": _str(d.get("notes")),
            "rest_seconds": _num(d.get("rest_seconds"), lo=0, hi=1800, integer=True),
            "replaced_from": d.get("replaced_from") or None, "replaced_reason": _str(d.get("replaced_reason"), 120) if d.get("replaced_from") else "",
            "template_item_id": d.get("template_item_id") or None,
            "planned": [planned_set(s) for s in _rows(d.get("planned"))], "skipped": bool(d.get("skipped"))}


def session(d: dict) -> dict:
    status = d.get("status") or "active"
    if status not in SESSION_STATUS:
        raise Invalid(tr("invalid state: {0}", status))
    if not d.get("started_at"):
        raise Invalid(tr("missing started_at"))
    readiness = d.get("readiness") if isinstance(d.get("readiness"), dict) else {}
    return {**d, "name": _str(d.get("name"), 120) or tr("Training"), "status": status,
            "started_at": moment(d["started_at"]), "ended_at": moment(d["ended_at"]) if d.get("ended_at") else None,
            "template_id": d.get("template_id") or None, "program_id": d.get("program_id") or None,
            "notes": _str(d.get("notes")), "source": d.get("source") or "live",
            "readiness": {k: readiness.get(k) for k in ("energy", "sleep", "soreness", "stress", "pain_areas",
                                                         "time_minutes", "free_text") if k in readiness},
            "perceived_effort": _num(d.get("perceived_effort"), lo=1, hi=10, integer=True),
            "bodyweight_kg": _num(d.get("bodyweight_kg"), lo=20, hi=400),
            "exercises": [session_exercise(e) for e in _rows(d.get("exercises"))]}


def logged_set(d: dict) -> dict:
    t = d.get("type") or "normal"
    if t not in SET_TYPES:
        raise Invalid(tr("invalid set type: {0}", t))
    for k in ("session_id", "session_exercise_id", "exercise_id"):
        if not d.get(k):
            raise Invalid(tr("{0} missing", k))
    return {**{k: v for k, v in d.items() if k not in ("per_side", "tempo", "hold_s")}, **_how(d), "session_id": str(d["session_id"]), "session_exercise_id": str(d["session_exercise_id"]),
            "exercise_id": str(d["exercise_id"]), "type": t,
            "position": _num(d.get("position"), lo=0, hi=200, integer=True) or 0,
            "weight_kg": _num(d.get("weight_kg"), lo=-500, hi=1000), "reps": _num(d.get("reps"), lo=0, hi=1000, integer=True),
            "rpe": _num(d.get("rpe"), lo=1, hi=10), "rir": _num(d.get("rir"), lo=0, hi=10),
            "duration_s": _num(d.get("duration_s"), lo=0, hi=36000, integer=True),
            "distance_m": _num(d.get("distance_m"), lo=0, hi=100000),
            "completed": bool(d.get("completed", True)), "completed_at": d.get("completed_at") or None,
            "notes": _str(d.get("notes"), 300)}


def measurement(d: dict) -> dict:
    kind = _str(d.get("kind"), 40) or "bodyweight"
    value = _num(d.get("value"), lo=0, hi=1000)
    if value is None:
        raise Invalid(tr("missing value"))
    if not d.get("taken_at"):
        raise Invalid(tr("missing taken_at"))
    return {**d, "kind": kind, "value": value, "unit": _str(d.get("unit"), 10) or MEASUREMENTS.get(kind, ""),
            "taken_at": moment(d["taken_at"]), "notes": _str(d.get("notes"), 300)}


def feedback(d: dict) -> dict:
    tags = _list(d.get("tags"), FEEDBACK_TAGS)
    text = _str(d.get("text"), 1000)
    if not tags and not text:
        raise Invalid(tr("empty feedback"))
    return {**d, "tags": tags, "text": text, "session_id": d.get("session_id") or None,
            "exercise_id": d.get("exercise_id") or None, "at": d.get("at"),
            "joints": _list(d.get("joints"), JOINTS), "source": d.get("source") or "ui"}


def goal(d: dict) -> dict:
    scope = d.get("scope") or "any"
    if scope not in ("any", "template", "muscle"):
        raise Invalid(tr("goal scope: any, template or muscle"))
    per = d.get("per") or "week"
    if per not in PERIODS:
        raise Invalid(tr("period: day, week or month"))
    times = _num(d.get("times"), lo=1, hi=31, integer=True)
    if not times:
        raise Invalid(tr("how many times?"))
    if scope != "any" and not d.get("target_id"):
        raise Invalid(tr("specific goal without workout or muscle"))
    return {**d, "scope": scope, "target_id": d.get("target_id") or None, "times": times, "per": per,
            "active": bool(d.get("active", True)), "min_hard_sets": _num(d.get("min_hard_sets"), lo=1, hi=30, integer=True) or 4,
            "label": _str(d.get("label"), 80)}


def plan(d: dict) -> dict:
    """A day override of the program: do template X on date D, or skip D, or D moved elsewhere."""
    if not d.get("date"):
        raise Invalid(tr("missing date (YYYY-MM-DD)"))
    status = d.get("status") or "planned"
    if status not in PLAN_STATUS:
        raise Invalid(tr("invalid state: {0}", status))
    return {**d, "date": day(d["date"]), "status": status, "template_id": d.get("template_id") or None,
            "from_date": _str(d.get("from_date"), 10) or None, "note": _str(d.get("note"), 300)}


def limit(d: dict) -> dict:
    """Something his body cannot do, or only with care: a joint or a muscle, for always or for a period. Every suggestion minds it."""
    from .adapt import muscle_key, resolve_areas
    joints, muscles = resolve_areas([d.get("area")])
    word = str(d.get("area") or "").strip()
    area = next(iter(joints), None) or muscle_key(word) or next(iter(muscles), None)
    if not area:
        raise Invalid(tr("I don't know this part of the body: {0}", word or "?"))
    level = d.get("level") or "careful"
    if level not in LIMIT_LEVELS:
        raise Invalid(tr("to avoid or with care?"))
    start, end = (day(d[k]) if d.get(k) else None for k in ("from", "until"))
    if start and end and end < start:
        raise Invalid(tr("it ends before it starts"))
    return {**d, "area": area, "level": level, "note": _str(d.get("note"), 300), "from": start, "until": end}


def checkin(d: dict) -> dict:
    """How I feel today (energy 1–5, sleep 1–5, soreness/pain areas, minutes available)."""
    if not d.get("at"):
        raise Invalid(tr("missing at"))
    return {**d, "energy": _num(d.get("energy"), lo=1, hi=5, integer=True),
            "sleep": _num(d.get("sleep"), lo=1, hi=5, integer=True), "stress": _num(d.get("stress"), lo=1, hi=5, integer=True),
            "soreness": _list(d.get("soreness")), "pain_areas": _list(d.get("pain_areas")),
            "time_minutes": _num(d.get("time_minutes"), lo=5, hi=300, integer=True),
            "equipment_missing": _list(d.get("equipment_missing"), EQUIPMENT), "free_text": _str(d.get("free_text"), 1000)}


NORMALIZERS = {"plan": plan, "checkin": checkin, "exercise": exercise, "template": template, "program": program, "session": session, "set": logged_set,
               "measurement": measurement, "feedback": feedback, "goal": goal, "limit": limit, "adaptation": lambda d: dict(d), "reminder": lambda d: dict(d),
               "activity_plan": lambda d: _activities().norm_plan(d), "activity": lambda d: _activities().norm_activity(d)}


def _activities():
    from . import activities                       # outdoor activities live in their own module (imports domain)
    return activities


def normalize(kind: str, data: dict) -> dict:
    fn = NORMALIZERS.get(kind)
    if fn is None:
        raise Invalid(tr("unknown type: {0}", kind))
    return fn(dict(data or {}))


def index_columns(kind: str, data: dict) -> dict:
    """Store columns (parent/ref/at) derived from the data, so queries by time/exercise/session work."""
    if kind == "session":
        return {"ref_id": data.get("template_id"), "at": data.get("started_at")}
    if kind == "set":
        return {"parent_id": data.get("session_id"), "ref_id": data.get("exercise_id"), "at": data.get("session_at")}
    if kind == "measurement":
        return {"ref_id": data.get("kind"), "at": data.get("taken_at")}
    if kind == "feedback":
        return {"parent_id": data.get("session_id"), "ref_id": data.get("exercise_id"), "at": data.get("at")}
    if kind == "plan":
        return {"ref_id": data.get("template_id"), "at": (data.get("date") or "") + "T12:00:00+00:00"}
    if kind == "checkin":
        return {"at": data.get("at")}
    if kind == "activity_plan":
        return {"ref_id": data.get("kind"), "at": (data.get("week_from") or "") + "T12:00:00+00:00"}
    if kind == "activity":
        return {"ref_id": data.get("kind"), "at": data.get("at") or (data.get("date") or "") + "T12:00:00+00:00"}
    if kind == "adaptation":
        return {"parent_id": data.get("session_id"), "at": data.get("created_at")}
    return {}
