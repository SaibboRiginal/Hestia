"""What an action needs, read from the tool's own JSON Schema (docs/work/2026-10-23-telegram-from-scratch §5.5).

Pure functions: a schema property becomes a ``Field`` with a label in words, a kind (choice, yes/no, number, date,
date and time, time, list, file, text), quick values for buttons and a parser for what the user types. Nothing is
ever asked by its technical name.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from telegram_bot.menu import pickers
from hestia_common.display import number
from hestia_common.typed_numbers import typed_number
from hestia_common.i18n import is_yes, month_name, t as tr, weekday_name, word_regex, word_set  # owner language

LABELS = {
    "title": "Title", "name": "Name", "q": "What are you looking for", "query": "What are you looking for", "text": "Text",
    "note": "Note", "notes": "Notes", "description": "Description", "date": "Date", "days": "Days",
    "limit": "How many", "amount": "Amount", "category": "Category", "merchant": "Where", "account": "Account",
    "income": "It's income", "month": "Month", "months": "Months", "place": "Place", "location": "Place",
    "start_datetime": "Start", "end_datetime": "End", "start_at": "Start", "end_at": "End",
    "date_from": "From", "date_to": "Until", "since": "From", "until": "Until", "kind": "Type", "status": "Status",
    "service": "Service", "issue": "Problem", "severity": "Severity", "reason": "Reason", "task_id": "Work", "entry_id": "Which", "brief_id": "Which", "pid": "Which",
    "url": "Web address", "subject": "Subject", "body": "Text", "exercise": "Exercise", "template": "Workout plan",
    "routine": "Routine", "product": "Product", "piece": "Item", "outfit": "Outfit", "pieces": "Items", "all": "Everything",
    "minutes": "Minutes", "km": "Km", "energy": "Energy", "effort": "Effort", "sleep": "Sleep",
    "soreness": "Soreness", "key": "Which", "value": "Value", "request": "What do you want",
    "fact": "What to remember", "facts": "What to remember", "topic": "Topic", "domain": "Scope",
    "occasion": "Occasion", "season": "Season", "color": "Colour", "colors": "Colours", "brand": "Brand",
    "size": "Size", "price": "Price", "times": "How many times", "per": "Every", "time_minutes": "Minutes available",
    "provider": "Calendar", "event_id": "Event", "ref": "Which item", "occurrence": "Which time", "to": "To",
    "id": "Which", "moment": "Moment", "level": "Level", "contains": "Contains", "candidate_model": "Model",
    "dataset_name": "Dataset", "adapter_name": "Adapter name", "branch": "alt::Branch", "summary": "Summary",
    "paused": "Paused", "dry_run": "Test only", "minutes_dnd": "Minutes", "code": "Code", "type": "Type",
    "recurrence": "Repetition", "favorite": "Favourite", "rating": "Rating", "areas": "Zones", "actives": "pl::Active",
    "temp_c": "Temperature", "rain": "Rain", "styles": "Styles", "count": "How many", "hourly": "Hour by hour",
    "owner": "For whom", "template_id": "Model", "now": "Right away",
    "weight": "Weight", "measurement": "Measure", "goal": "Goal", "target": "Goal", "scope": "Scope",
    "pain_areas": "Where it hurts", "free_text": "Something else to say", "intent": "What do you want to do", "week": "Week",
    "slots": "When", "outcome": "How it went", "plan_id": "Plan", "slot_id": "Which time",
    "due": "Due date", "day": "Day", "deadline": "Which deadline", "person": "Which person", "supplement": "Which supplement",
    "meal": "Which meal", "device": "Which device", "scene": "Which scene", "document": "Which document",
    "document_id": "Which document", "subscription_id": "Which notice", "state": "State", "area": "Area", "slot": "When",
    "dose": "Dose", "moments": "When", "group": "Group", "left": "How many are left", "target_weight": "Goal weight (kg)", "intolerances": "Intolerances", "idea": "Gift idea", "gift": "Gift idea", "dislike": "They don't like it", "relation": "Relationship",
    "birthday": "Birthday", "likes": "What they like", "contact_every_days": "Remind me every (days)",
    "date_label": "Another date to remember", "date_day": "Which day", "lead_days": "Notice days before",
    "causes": "What caused it", "stress": "Stress", "labels": "How you feel", "tags": "Tags", "tag": "With this tag",
    "remove": "Tags to remove", "pinned": "Keep it on top", "training_days_only": "Only on training days",
    "with_food": "With food", "kcal": "Calories", "protein": "Protein (g)", "rules": "Rules", "room": "Room",
    "label": "Name of the action", "command": "What to do", "cadence_mode": "How often", "steps": "Steps",
    "add_step": "Step to add", "remove_step": "Step to remove", "step": "Which step", "step_times": "Step: how many times",
    "step_per": "Step: every", "pause_days": "Pause for (days)", "wait_minutes": "Minutes to wait", "reminder": "Reminder",
    "plan_with": "Together with", "skipped_steps": "Skipped steps", "scores": "Scores", "verdict": "Verdict",
    "repurchased": "Bought again", "opened_at": "Opened on", "expires_at": "Expires on", "pao_months": "Months after opening",
    "unit": "Unit", "active": "Active", "purchase_date": "Bought on", "store_name": "Shop", "materials": "Materials",
    "seasons": "Seasons", "occasions": "Occasions", "warmth": "How warm (1-5)", "formality": "How formal (1-5)",
    "not_worn_days": "Not worn for (days)", "muscle": "Muscle", "sets": "Sets", "reps_min": "Repetitions from",
    "reps_max": "Repetitions to", "remove_exercise": "Exercise to remove", "add_exercise": "Exercise to add",
    "equipment_missing": "Equipment you don't have", "adaptation_id": "Which change", "always": "Always for this shop",
    "to_review": "Only to check", "commit": "Save right away", "blob_id": "Bank statement", "file_id": "Which backup",
    "token": "Code", "format": "Format", "theme": "Style", "html": "Content", "must_contain": "What it must contain",
    "prompt": "What to draw", "purpose": "What for", "negative": "What to avoid", "width": "Width", "height": "Height",
    "job": "Which image", "species": "Animal", "look": "How it looks", "pet": "Pet", "auto": "Follow the season",
    "client": "Where", "on": "On", "deliver": "How to send it", "instruction": "What to do each time", "parent": "Linked to",
    "reset": "Back to the usual time", "source": "From", "radius_km": "Within (km)", "nearby": "Nearby towns too",
    "city": "Town", "price_min": "Price from", "price_max": "Price up to", "rooms_min": "Rooms at least",
    "surface_min": "Square metres at least", "heard": "What I understood", "corrected": "What you said", "word": "Word",
    "engine": "Who works on it", "services": "Parts involved", "module": "Part", "address": "Address", "last": "The last one",
    "decision": "Decision", "trace_id": "Which answer", "answer": "Right answer", "schedule": "When", "model": "Model",
    "base_model": "Starting model", "baseline_model": "Model to compare with", "quality_labels": "Which quality",
    "min_score": "Minimum score", "max_examples": "At most (examples)", "deduplicate": "Skip the duplicates",
    "plain": "Real data, not masked", "include_unreviewed": "Also the ones not checked", "values": "Details",
    "reset_day": "Reset day", "reset_time": "Reset time", "window_hours": "Hours per window", "night": "Night hours",
    "night_max_tasks": "Jobs per night at most", "final_hours": "Last hours before the reset",
}

PLACEHOLDERS = {
    "amount": "12,50", "title": "Dinner with Luca", "q": "electricity bill", "query": "blue jacket",
    "start_datetime": "tomorrow 18:30", "start_at": "tomorrow 18:30", "date": "tomorrow or 25/10", "value": "78,4",
    "text": "bench 4x8 62.5", "place": "Home", "request": "add the weather to the recap", "url": "https://…",
    "to": "name@example.com", "facts": "I have the dentist on Tuesdays", "fact": "I prefer the morning",
}

_RELATIVE = (("date.today", 0), ("date.tomorrow", 1), ("date.day_after_tomorrow", 2), ("date.yesterday", -1),
             ("date.day_before_yesterday", -2))


@dataclass
class Field:
    name: str
    label: str
    kind: str                       # choice | bool | int | number | date | datetime | time | list | object | file | text
    required: bool = False
    help: str = ""
    placeholder: str = ""
    options: list[tuple[str, str]] = field(default_factory=list)   # (value, label)
    minimum: float | None = None
    maximum: float | None = None
    default: Any = None
    media: str = ""                 # file fields: contentMediaType (audio/* = ask for a voice note)


# Descriptions of a format or a code: the question already offers days, hours and lists.
_FOR_MODELS = re.compile(r"\bISO\b|AAAA|YYYY|HH:MM|\bRRULE\b|\bJSON\b|\bids?\b|\bchiave\b|\bkeys?\b", re.I)


def _short_help(desc: str) -> str:
    text = re.split(r"(?<=[.;])\s|\s\(|\s—\s", str(desc or "").strip(), maxsplit=1)[0].strip(" .;:")
    return text if 3 <= len(text) <= 90 and not _FOR_MODELS.search(text) else ""


def _humanize(name: str) -> str:
    return re.sub(r"[_.]+", " ", name).strip().capitalize()


def _kind(name: str, spec: dict) -> str:
    typ = spec.get("type")
    typ = typ[0] if isinstance(typ, list) and typ else typ
    fmt = str(spec.get("format") or "").lower()
    desc = str(spec.get("description") or "").lower()
    lname = name.lower()
    if spec.get("contentMediaType") or fmt in ("binary", "byte") or lname in ("blob_id", "photo", "image", "file"):
        return "file"
    if isinstance(spec.get("enum"), list) and spec["enum"]:
        return "choice"
    if typ == "boolean":
        return "bool"
    if typ == "integer":
        return "int"
    if typ == "number":
        return "number"
    if typ == "array":
        return "list"
    if typ == "object":
        return "object"
    if fmt == "date-time" or lname.endswith("_datetime") or lname in ("start_at", "end_at") or \
            ("iso" in desc and ("ora" in desc or "time" in desc or "hh:mm" in desc)):
        return "datetime"
    if fmt == "date" or lname in ("date", "date_from", "date_to", "since", "until", "purchase_date", "opened_at",
                                  "expires_at") or "yyyy-mm-dd" in desc:
        return "date"
    if fmt == "time" or lname.endswith("_time") or "hh:mm" in desc:
        return "time"
    return "text"


def _word(value: str) -> str:
    """An enum value as people read it («yearly» → «Every year» when the catalog has it, else the word)."""
    plain = _humanize(value)
    shown = tr(plain)
    return shown if shown != plain else tr(plain.lower())[:1].upper() + tr(plain.lower())[1:]


def _parts(tool, name: str, values: dict) -> list[tuple[str, dict]]:
    """The pieces of an object argument, asked one by one: a fixed list, or the fields of the chosen template."""
    fixed = pickers.PARTS.get(f"{tool.name}.{name}")
    if fixed:
        return [(p, {"type": "array"} if p == "colors" else {"type": "number"} if p == "price" else {"type": "string"})
                for p in fixed]
    return pickers.dynamic_parts(tool, name, values)


def fields(tool, values: dict | None = None) -> list[Field]:
    """Fields of a tool: required ones first, in schema order. ``values`` = what is already chosen (the pieces of an
    object argument can depend on it: the fields of a template, the scores of an area). An optional argument for the
    model only (``pickers.HIDDEN``) is not a field; an object is asked piece by piece as ``<argument>.<piece>``."""
    from hestia_common import i18n
    from telegram_settings import settings
    lang = i18n.language(settings.get)
    props = tool.properties()
    required = set(tool.required())
    out: list[Field] = []
    todo: list[tuple[str, str, dict]] = []      # (argument, name used for label and shape, schema)
    for name, spec in props.items():
        if name not in required and pickers.hidden(tool, name):
            continue
        if _kind(name, spec) == "object":
            pieces = _parts(tool, name, values or {})
            todo += [(f"{name}.{p}", p, s) for p, s in pieces]
            required |= {f"{name}.{p}" for p, s in pieces if s.get("required") is True}
        else:
            todo.append((name, name, spec))
    for name, short, spec in todo:
        kind = pickers.kind(tool, name) or _kind(short, spec)
        # the schema's description is English, for the model; people read the help of the people catalog
        desc = i18n.param_help(getattr(tool, "name", ""), name, lang) or (
            str(spec.get("description") or "") if lang == i18n.SOURCE else "")
        label = tr(str(spec.get("title") or spec.get("label") or LABELS.get(short) or _short_help(desc) or _humanize(short)))
        options: list[tuple[str, str]] = []
        if kind == "choice":
            names = spec.get("enumNames") or spec.get("x-labels") or []
            for i, v in enumerate(spec["enum"]):
                options.append((str(v), tr(str(names[i])) if i < len(names) else _word(str(v))))
        elif words := pickers.choices(tool, name):
            options = [(v, tr(w)) for v, w in words]
        examples = spec.get("examples") if isinstance(spec.get("examples"), list) else []
        out.append(Field(name=name, label=label[:40], kind=kind, required=name in required,
                         help=_short_help(desc) if _short_help(desc).lower() != label.lower() else "",
                         placeholder=str(examples[0]) if examples else tr(PLACEHOLDERS.get("date" if kind == "date" else short, "")),
                         options=options, minimum=spec.get("minimum"), maximum=spec.get("maximum"),
                         default=spec.get("default"), media=str(spec.get("contentMediaType") or "")))
    out.sort(key=lambda f: not f.required)
    return out


def quick_values(f: Field, today: date | None = None) -> list[tuple[str, str]]:
    """Buttons for a field: (label, value)."""
    today = today or date.today()
    if f.options:
        return [(lbl, v) for v, lbl in f.options]
    if f.kind == "bool":
        return [(tr("Yes"), "true"), (tr("no").capitalize(), "false")]
    if f.kind in ("date", "datetime"):
        return [(tr("Today"), today.isoformat()), (tr("Tomorrow"), (today + timedelta(days=1)).isoformat()),
                (tr("Day after tomorrow"), (today + timedelta(days=2)).isoformat())]
    if f.kind == "time":
        return [(t, t) for t in ("08:00", "09:00", "12:30", "18:00", "20:00")]
    if f.kind == "int":
        lo, hi = f.minimum, f.maximum
        if lo is not None and hi is not None and 0 <= hi - lo <= 5:
            return [(str(i), str(i)) for i in range(int(lo), int(hi) + 1)]
        presets = {"days": ["1", "7", "30"], "limit": ["5", "10", "20"], "minutes": ["15", "30", "60"],
                   "months": ["1", "3", "12"], "count": ["1", "3", "5"], "times": ["1", "2", "3"]}
        return [(v, v) for v in presets.get(f.name, [])]
    return []


def time_values() -> list[tuple[str, str]]:
    return [(t, t) for t in ("08:00", "09:00", "12:30", "15:00", "18:00", "20:00")]


# ── parsing what the user types ──────────────────────────────────────────────

def parse_date(text: str, today: date | None = None) -> date | None:
    today = today or date.today()
    s = str(text or "").strip().lower()
    if not s:
        return None
    for key, delta in _RELATIVE:
        if s in word_set(key):
            return today + timedelta(days=delta)
    for i in range(7):
        if any(s in (wd, wd[:3]) for wd in word_set(f"date.weekday.{i}")):
            return today + timedelta(days=(i - today.weekday()) % 7 or 7)
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{2,4}))?", s)
    if m:
        year = int(m[3]) if m[3] else today.year
        year = year + 2000 if year < 100 else year
        try:
            d = date(year, int(m[2]), int(m[1]))
        except ValueError:
            return None
        return d if m[3] or d >= today - timedelta(days=60) else date(year + 1, d.month, d.day)
    m = re.fullmatch(r"(\d{1,2})\s+([^\W\d_]+)(?:\s+(\d{4}))?", s) or re.fullmatch(
        r"([^\W\d_]+)\s+(\d{1,2})(?:\s+(\d{4}))?", s)
    if m and not m[1].isdigit():
        m = [m[0], m[2], m[1], m[3]]
    if m:
        month = next((i for i in range(1, 13) if any(n.startswith(m[2][:3]) for n in word_set(f"date.month.{i}"))), 0)
        if month:
            try:
                d = date(int(m[3]) if m[3] else today.year, month, int(m[1]))
                return d if m[3] or d >= today - timedelta(days=60) else date(d.year + 1, d.month, d.day)
            except ValueError:
                return None
    return None


def parse_time(text: str) -> str | None:
    s = word_regex(r"^(?:(?:{0})\s+)+", "date.time_prefix").sub("", str(text or "").strip().lower())
    m = re.fullmatch(r"(\d{1,2})(?:[:.](\d{2}))?", s)
    if not m:
        return None
    h, mi = int(m[1]), int(m[2] or 0)
    return f"{h:02d}:{mi:02d}" if 0 <= h <= 23 and 0 <= mi <= 59 else None


def parse_datetime(text: str, today: date | None = None) -> tuple[str | None, bool]:
    """``("YYYY-MM-DDTHH:MM:00", True)`` or a date alone ``("YYYY-MM-DD", False)`` (time still to ask)."""
    s = str(text or "").strip()
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})[T ](\d{1,2}:\d{2})(?::\d{2})?.*", s)
    if m:
        at = parse_time(m[2])
        return (f"{m[1]}T{at}:00", True) if at and parse_date(m[1]) else (None, False)
    parts = word_regex(r" (?:(?:{0}) )?(?=\d{{1,2}}(?:[:.]\d{{2}})?$)", "date.time_prefix").split(" ".join(s.lower().split()), maxsplit=1)
    d = parse_date(parts[0], today)
    if d and len(parts) == 2:
        t = parse_time(parts[1])
        if t:
            return f"{d.isoformat()}T{t}:00", True
    d = d if d and len(parts) == 1 else parse_date(s, today)       # «January 5»: the 5 is the day, not the time
    if d:
        return d.isoformat(), False
    t = parse_time(s)
    if t:
        return f"{(today or date.today()).isoformat()}T{t}:00", True
    return None, False


def parse(f: Field, text: str) -> tuple[bool, Any, str]:
    """``(ok, value, problem)`` — ``problem`` is a short sentence for the user."""
    s = str(text or "").strip()
    if not s:
        return False, None, tr("Write something, or Cancel.")
    if f.options and f.kind != "list":
        for v, lbl in f.options:
            if s.casefold() in (v.casefold(), lbl.casefold()):
                return True, v, ""
        if f.kind == "choice":
            return False, None, tr("Choose one of the options.")
    if f.kind == "bool":
        low = s.casefold()
        if low == tr("yes").casefold() or is_yes(low):
            return True, True, ""
        if low in word_set("common.no_word"):
            return True, False, ""
        return False, None, tr("Answer yes or no.")
    if f.kind in ("int", "number"):
        num = typed_number(s)
        if num is None:
            return False, None, tr("Write a number.")
        if f.minimum is not None and num < f.minimum or f.maximum is not None and num > f.maximum:
            return False, None, tr("A number between {0:g} and {1:g}.", f.minimum, f.maximum) if f.minimum is not None \
                and f.maximum is not None else tr("Number out of range.")
        return True, (int(num) if f.kind == "int" else num), ""
    if f.kind == "date":
        d = parse_date(s)
        return (True, d.isoformat(), "") if d else (False, None, tr("I don't understand the date: try «tomorrow» or «25/10»."))
    if f.kind == "time":
        t = parse_time(s)
        return (True, t, "") if t else (False, None, tr("I don't understand the time: try «18:30»."))
    if f.kind == "datetime":
        value, full = parse_datetime(s)
        if not value:
            return False, None, tr("I don't understand: try «tomorrow 18:30» or «25/10 9:00».")
        return True, value, "" if full else "time"
    if f.kind == "list":
        words = {lbl.casefold(): v for v, lbl in f.options}
        return True, [words.get(p.strip().casefold(), p.strip()) for p in re.split(r"[,;\n]", s) if p.strip()], ""
    if f.kind == "object":
        try:
            value = json.loads(s)
            if isinstance(value, dict):
                return True, value, ""
        except ValueError:
            pass
        pairs = [p.split("=", 1) for p in re.split(r"[;\n]", s) if "=" in p]
        if pairs:
            return True, {k.strip(): v.strip() for k, v in pairs}, ""
        return False, None, tr("Write the changes as «field=value; field=value».")
    return True, s, ""


def shown_value(f: Field, value: Any) -> str:
    """A value as the user reads it in a summary."""
    if value is None or value == "":
        return "—"
    if f.kind == "bool":
        return tr("Yes") if value in (True, "true") else tr("no").capitalize()
    if f.options and not isinstance(value, list):
        return dict(f.options).get(str(value), str(value))
    if f.kind in ("date", "datetime"):
        return human_datetime(str(value))
    if f.kind == "list" and isinstance(value, list):
        return ", ".join(dict(f.options).get(str(v), str(v)) for v in value)
    if f.kind == "number" and isinstance(value, float):
        return number(value, 2)
    if f.kind == "file":
        return tr("file received")
    return str(value)


def human_datetime(value: str, today: date | None = None) -> str:
    """``2026-10-25T18:30:00`` → «Sun 25 Oct 18:30» in the owner's language (today/tomorrow in words)."""
    today = today or date.today()
    s = str(value or "")
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return s
    if dt.tzinfo is not None:
        dt = dt.astimezone()     # written in UTC by some modules: the owner reads their own clock
    d = dt.date()
    if d == today:
        day = tr("today")
    elif d == today + timedelta(days=1):
        day = tr("tomorrow")
    elif d == today - timedelta(days=1):
        day = tr("yesterday")
    else:
        day = f"{weekday_name(d.weekday())[:3]} {d.day} {month_name(d.month)[:3]}" + (
            f" {d.year}" if d.year != today.year else "")
    has_time = "T" in s or " " in s.strip()
    return f"{day} {dt:%H:%M}" if has_time and (dt.hour or dt.minute) else day
