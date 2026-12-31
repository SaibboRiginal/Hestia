"""«Notices and planned things» (docs/work/2026-12-22-pages-redesign §3.5): everything the assistant tells or does for
the owner by herself, as sentences whose words can be changed.

A line comes from the agenda, nothing new is stored:

- a **routine** the owner wrote (``services.routines``);
- a module's rule that speaks to the owner, declared with ``params.tells`` =
  ``{"text": "{days} at {time} I ask you how today went.", "on"?: <bool setting>, "page"?: "module:page"}``;
- a repeating reminder or job the owner put in the calendar.

``text`` is one plain English sentence (catalog key). Its words between braces are the parts the owner can change:
``{days}`` ``{time}`` ``{until}`` (when), ``{says}`` ``{senders}`` ``{deliver}`` (a routine) or a setting's key
(``{plutus.alerts.threshold}``). With ``{days}`` it is something that comes back by the clock, without it is something
that waits for a fact. ``on``: the setting that switches it; without one the switch pauses the agenda item.

``understand`` turns the owner's words into a new line or into the change of one that is there; nothing is saved until
the owner says so.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from core import chronos_settings as CS
from hestia_common import failures
from hestia_common.i18n import t as tr
from services import agenda as A
from services import agenda_parse, routines
from services.day_view import is_owners

logger = logging.getLogger("hestia_chronos.planned")

DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
_ONE = {"MO": "every Monday", "TU": "every Tuesday", "WE": "every Wednesday", "TH": "every Thursday", "FR": "every Friday",
        "SA": "every Saturday", "SU": "every Sunday"}
_SHORT = {"MO": "abbr::Mon", "TU": "abbr::Tue", "WE": "abbr::Wed", "TH": "abbr::Thu", "FR": "abbr::Fri", "SA": "abbr::Sat",
          "SU": "abbr::Sun"}
_DELIVER = {"hermes": "with a notice", "recap": "in the evening recap"}
_TOKEN = re.compile(r"\{([a-z][a-z_.]*)\}")
_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_AHEAD = timedelta(days=62)
_OFTEN = re.compile(r"FREQ=(MINUTELY|HOURLY)", re.I)

# Sentences of the owner's own lines (a module declares its own).
ROUTINE = "{days} at {time} {says}, {deliver}."
ROUTINE_MAIL = "When an email arrives from {senders} {says}, {deliver}."
ROUTINE_FACT = "When something happens {says}, {deliver}."
OWN_REMINDER = "{days} at {time} I remind you: {says}."
OWN_JOB = "{days} at {time} I do this for you: {says}."


# ── when ────────────────────────────────────────────────────────────────────


def _rule(item: dict) -> dict[str, str]:
    body = str(item.get("recurrence") or "").upper().removeprefix("RRULE:")
    return dict(p.split("=", 1) for p in body.split(";") if "=" in p)


def _tz(item: dict) -> ZoneInfo:
    return ZoneInfo(item.get("tz") or A._TZ_DEFAULT)


def _start(item: dict, field: str = "start_at") -> datetime:
    return A._parse(item[field], item.get("tz") or A._TZ_DEFAULT).astimezone(_tz(item))


def days_of(item: dict) -> dict:
    """``{"every": "day" | "week" | "month" | "other", "days": [...], "month_days": [...]}``."""
    r = _rule(item)
    freq, plain = r.get("FREQ"), r.get("INTERVAL", "1") == "1"
    if freq == "DAILY" and plain:
        return {"every": "day", "days": [], "month_days": []}
    if freq == "WEEKLY" and plain:
        return {"every": "week", "days": [d for d in DAYS if d in (r.get("BYDAY") or DAYS[_start(item).weekday()]).split(",")],
                "month_days": []}
    if freq == "MONTHLY" and plain and "BYDAY" not in r:
        found = [int(d) for d in (r.get("BYMONTHDAY") or str(_start(item).day)).split(",") if d.lstrip("-").isdigit()]
        return {"every": "month", "days": [], "month_days": found}
    return {"every": "other", "days": [], "month_days": []}


def days_text(item: dict) -> str:
    d = days_of(item)
    if d["every"] == "day":
        return tr("every day")
    if d["every"] == "week":
        if len(d["days"]) == 7:
            return tr("every day")
        if d["days"] == list(DAYS[:5]):
            return tr("on weekdays")
        if d["days"] == ["SA", "SU"]:
            return tr("at the weekend")
        if len(d["days"]) == 1:
            return tr(_ONE[d["days"][0]])
        return tr("on {0}", ", ".join(tr(_SHORT[x]) for x in d["days"]))
    if d["every"] == "month":
        if d["month_days"] == [1]:
            return tr("on the first of the month")
        if d["month_days"] == [-1]:
            return tr("on the last day of the month")
        return tr("on the {0} of the month", ", ".join(str(x) for x in d["month_days"]))
    r = _rule(item)
    if r.get("FREQ") == "MONTHLY":
        return tr("every month")
    if r.get("FREQ") == "YEARLY":
        return tr("every year")
    return tr("from time to time")


def time_of(item: dict, field: str = "start_at") -> str:
    r = _rule(item)
    if field == "start_at" and r.get("BYHOUR", "").isdigit():
        return f"{int(r['BYHOUR'])}:{int(r.get('BYMINUTE') or 0):02d}"
    at = _start(item, field)
    return f"{at.hour}:{at.minute:02d}"


def _with_days(item: dict, value: Any) -> None:
    v = value if isinstance(value, dict) else {}
    every = v.get("every")
    r = _rule(item)
    keep = {k: r[k] for k in ("BYHOUR", "BYMINUTE") if k in r}
    if every == "day":
        new = {"FREQ": "DAILY"}
    elif every == "week":
        days = [d for d in DAYS if d in {str(x).upper()[:2] for x in v.get("days") or []}]
        if not days:
            raise A.AgendaError(tr("Choose at least one day."), 422)
        new = {"FREQ": "WEEKLY", "BYDAY": ",".join(days)}
    elif every == "month":
        found = sorted({int(x) for x in v.get("month_days") or [] if str(x).lstrip("-").isdigit() and (1 <= int(x) <= 31 or int(x) == -1)})
        if not found:
            raise A.AgendaError(tr("Choose at least one day."), 422)
        new = {"FREQ": "MONTHLY", "BYMONTHDAY": ",".join(map(str, found))}
    else:
        raise A.AgendaError(tr("I did not understand which days."), 422)
    item["recurrence"] = "RRULE:" + ";".join(f"{k}={x}" for k, x in {**new, **keep}.items())


def _with_time(item: dict, value: Any, field: str = "start_at") -> None:
    m = _TIME.match(str(value or "").strip())
    if not m:
        raise A.AgendaError(tr("Write the time like 8:30."), 422)
    hour, minute = int(m[1]), int(m[2])
    if field == "start_at":
        r = _rule(item)
        if "BYHOUR" in r:
            r.update(BYHOUR=str(hour), BYMINUTE=str(minute))
            item["recurrence"] = "RRULE:" + ";".join(f"{k}={x}" for k, x in r.items())
        flex = (item.get("params") or {}).get("flex") or {}
        if flex and not (str(flex.get("earliest") or "") <= f"{hour:02d}:{minute:02d}" <= str(flex.get("latest") or "99")):
            item["params"] = {k: x for k, x in item["params"].items() if k != "flex"}      # an hour he chose is that hour
    start, end = _start(item), _start(item, "end_at") if item.get("end_at") else None
    if field == "start_at":
        start = start.replace(hour=hour, minute=minute, second=0, microsecond=0)
        item["start_at"] = start.isoformat()
    else:
        end = start.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if end is not None:                        # a window: the two hours are independent, over midnight if needed
        end = start.replace(hour=end.hour, minute=end.minute)
        item["end_at"] = (end if end > start else end + timedelta(days=1)).isoformat()


# ── the lines ───────────────────────────────────────────────────────────────


def _text_of(item: dict) -> tuple[str, dict] | None:
    """The sentence of an agenda item and what else is known about it, or None when it does not speak to the owner."""
    params = item.get("params") or {}
    r = routines.routine_of(item)
    if r:
        on = r.get("on") or {}
        return (ROUTINE_MAIL if on.get("mail") else ROUTINE_FACT if on else ROUTINE), {"mine": True}
    tells = params.get("tells")
    if isinstance(tells, dict) and tells.get("text"):
        return str(tells["text"]), {"on": tells.get("on"), "page": tells.get("page")}
    if is_owners(item) and item.get("recurrence") and item["type"] in ("job", "task", "event") and not params.get("calendar") \
            and not params.get("special") and not _OFTEN.search(item["recurrence"]):
        return (OWN_JOB if item.get("action") else OWN_REMINDER), {"mine": True}
    return None


def _short(text: str, limit: int = 110) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rsplit(" ", 1)[0] + "…"


def _part(name: str, item: dict, settings: dict[str, dict]) -> dict | None:
    r = routines.routine_of(item)
    if name == "days":
        return {"text": days_text(item), "kind": "days", "value": days_of(item)}
    if name in ("time", "until"):
        at = time_of(item, "start_at" if name == "time" else "end_at")
        return {"text": at, "kind": "time", "value": at.zfill(5)}
    if name == "says":
        if not r:
            return {"text": _short(item["title"]), "kind": "text", "value": item["title"]}
        said = str(r.get("says") or "").strip()
        return {"text": _short(said or tr("I do this: «{0}»", str(r.get("instruction") or "").rstrip("."))), "kind": "long",
                "value": said if said and r.get("template") else r.get("instruction") or ""}      # a ready one is written for the model
    if name == "senders":
        senders = (r.get("on") or {}).get("mail", {}).get("senders")
        senders = ", ".join(senders) if isinstance(senders, list) else str(senders or "")
        return {"text": senders or "…", "kind": "text", "value": senders}
    if name == "deliver":
        value = r.get("deliver") or "hermes"
        return {"text": tr(_DELIVER[value]), "kind": "choice", "value": value,
                "options": [{"value": k, "label": tr(v)} for k, v in _DELIVER.items()]}
    d = settings.get(name)
    if not d:
        return None
    options = [o if isinstance(o, dict) else {"value": o, "label": str(o)} for o in d.get("options") or []]
    shown = next((o.get("label") for o in options if o.get("value") == d.get("value")), d.get("value"))
    return {"text": str(shown), "kind": "choice" if options else "number", "value": d.get("value"), "options": options,
            "min": d.get("min"), "max": d.get("max"), "label": d.get("label")}


def pieces(text: str, item: dict, settings: dict[str, dict]) -> list[dict]:
    """The sentence cut in plain text and parts, with a capital first letter."""
    out: list[dict] = []
    said = tr(text)
    at = 0
    for m in _TOKEN.finditer(said):
        if m.start() > at:
            out.append({"text": said[at:m.start()]})
        part = _part(m[1], item, settings)
        out.append({"part": m[1], **part} if part else {"text": "…"})
        at = m.end()
    if at < len(said):
        out.append({"text": said[at:]})
    if out and out[0]["text"]:
        out[0]["text"] = out[0]["text"][0].upper() + out[0]["text"][1:]
    return out


def _settings() -> dict[str, dict]:
    try:
        return CS.settings.catalog()
    except Exception as exc:  # noqa: BLE001 — the lines are shown anyway, without the numbers
        logger.warning("[🔄] event=planned_settings_unreachable error=%s", exc)
        return {}


def _next(item: dict, now: datetime) -> str | None:
    if not item.get("recurrence") or _OFTEN.search(item["recurrence"]):
        return None
    try:
        return next((o["start"] for o in A.occurrences(item, now, now + _AHEAD)
                     if not o["skipped"] and datetime.fromisoformat(o["start"]) >= now), None)
    except (ValueError, KeyError):
        return None


def line(item: dict, settings: dict[str, dict], now: datetime | None = None) -> dict | None:
    found = _text_of(item)
    if not found:
        return None
    text, more = found
    now = now or datetime.now(timezone.utc)
    switch = settings.get(more.get("on") or "") if more.get("on") else None
    on = item["status"] != "paused" and (switch is None or bool(switch.get("value")))
    parts = pieces(text, item, settings)
    last = (item.get("runs") or [None])[-1]
    clock = "{days}" in text
    return {"key": item["key"], "pieces": parts, "text": "".join(p["text"] for p in parts), "on": on,
            "group": "clock" if clock else "fact", "module": item["owner"], "page": more.get("page") or "", "mine": bool(more.get("mine")),
            "can_run": bool(item.get("action")), "next": _next(item, now) if on and clock else None,
            "last": {"at": last.get("at"), "ok": bool(last.get("ok")), "detail": "" if last.get("ok") else str(last.get("detail") or "")}
            if isinstance(last, dict) and more.get("mine") else None, "at": time_of(item) if clock else ""}


def listing() -> dict:
    """Every line, by the clock in the order of the day, then what waits for a fact."""
    settings, now = _settings(), datetime.now(timezone.utc)
    lines = [x for x in (line(i, settings, now) for i in A.list_items()) if x]
    lines.sort(key=lambda x: (x["group"] != "clock", x["at"].zfill(5), x["text"]))
    return {"items": lines, "count": len(lines), "on": sum(x["on"] for x in lines),
            "ideas": [{"id": t["id"], "label": tr(t["label"]), "help": tr(t["help"]), "icon": t.get("icon")} for t in routines.TEMPLATES]}


# ── changing ────────────────────────────────────────────────────────────────


def _apply(item: dict, part: str, value: Any) -> None:
    """One part of the sentence changed on ``item`` (in memory)."""
    if part == "days":
        return _with_days(item, value)
    if part in ("time", "until"):
        return _with_time(item, value, "start_at" if part == "time" else "end_at")
    text = str(value or "").strip()
    r = routines.routine_of(item)
    if not text:
        raise A.AgendaError(tr("Write something first."), 422)
    if part == "says" and not r:
        item["title"] = text[:200]
        return None
    if part == "says":
        if text == r.get("says"):
            return None
        r.update(instruction=text[:2000], says="")
    elif part == "senders" and (r.get("on") or {}).get("mail"):
        r["on"] = {**r["on"], "mail": {**r["on"]["mail"], "senders": text}}
    elif part == "deliver" and value in _DELIVER:
        r["deliver"] = value
    else:
        raise A.AgendaError(tr("This can't be changed here."), 404)
    item["params"] = {**(item.get("params") or {}), "routine": r}
    return None


def change(key: str, changes: dict[str, Any]) -> dict:
    """The owner changed words of a line (``{part: value}``) or its switch (``{"on": bool}``)."""
    item = A.get(key)
    found = _text_of(item)
    if not found or item["status"] == "cancelled":
        raise A.AgendaError(tr("This line is not there any more."), 404)
    text, more = found
    allowed = set(_TOKEN.findall(text)) | {"on"}
    if not changes or set(changes) - allowed:
        raise A.AgendaError(tr("This can't be changed here."), 404)
    new = {**item, "params": dict(item.get("params") or {})}
    wanted_settings: dict[str, Any] = {}
    for part, value in changes.items():
        if part == "on":
            if more.get("on"):
                wanted_settings[more["on"]] = bool(value)
            if value:
                new["status"] = "confirmed"
            elif not more.get("on"):
                new["status"] = "paused"
        elif "." in part:
            wanted_settings[part] = value
        else:
            _apply(new, part, value)
    for name, value in wanted_settings.items():
        if not CS.settings.put(name, value, reason="planned things page"):
            raise A.AgendaError(tr("Not saved: the settings do not answer, they are starting or they stopped."), 502)
    fields = {f: new[f] for f in ("title", "start_at", "end_at", "recurrence", "status", "params") if new.get(f) != item.get(f)}
    if "start_at" in fields and new.get("end_at"):
        fields["end_at"] = new["end_at"]          # said out loud, or the agenda moves the end together with the start
    if fields:
        item = A.update(key, fields)
        if routines.routine_of(item).get("on", {}) and {"senders", "on"} & set(changes):
            routines.refresh_mail_subscriptions()
    logger.info("event=planned_changed key=%s parts=%s", key, ",".join(sorted(changes)))
    return line(item, _settings()) or {}


# ── a new line ──────────────────────────────────────────────────────────────


def _draft_item(d: dict) -> dict:
    """The agenda item a draft would become (nothing saved)."""
    routine = {k: d[k] for k in ("instruction", "says", "deliver", "on", "template") if d.get(k)}
    return {"key": "draft", "type": "job", "owner": "user", "created_by": "user", "title": d.get("title") or "", "status": "confirmed",
            "start_at": d.get("start_at") or datetime.now(ZoneInfo(A._TZ_DEFAULT)).replace(hour=8, minute=0, second=0, microsecond=0).isoformat(),
            "recurrence": A._norm_rrule(d.get("recurrence")), "tz": A._TZ_DEFAULT, "params": {"routine": {"deliver": "hermes", **routine}},
            "action": None, "runs": []}


def _drawn(d: dict) -> dict:
    out = {"kind": "new", "draft": d, "pieces": (line(_draft_item(d), {}) or {}).get("pieces") or []}
    if d.get("template"):
        tpl = _template(d["template"])
        out["fields"] = [{"field": k, "label": tr(v["label"]), "required": bool(v.get("required")), "value": (d.get("values") or {}).get(k) or ""}
                         for k, v in tpl["fields"].items()]
    return out


def _template(template_id: str) -> dict:
    tpl = next((t for t in routines.TEMPLATES if t["id"] == template_id), None)
    if not tpl:
        raise A.AgendaError(tr("This template is not available right now."), 404)
    return tpl


def idea(template_id: str, values: dict | None = None, base: dict | None = None) -> dict:
    """A ready idea as a draft; ``base`` = the draft being filled (the hour and the days already changed stay)."""
    tpl = _template(template_id)
    values = {k: str(v or "").strip() for k, v in (values or {}).items() if k in tpl["fields"]}
    shown = {k: values.get(k) or "…" for k in tpl["fields"]}
    base = base or {}
    rule = tpl.get("recurrence")
    return _drawn({"template": template_id, "values": values, "title": tr(tpl["label"]),
                   "instruction": routines._fill(tpl["instruction"], shown), "says": routines._fill(tr(tpl["says"]), shown),
                   "deliver": base.get("deliver") or tpl.get("deliver", "hermes"), "on": routines._fill(tpl.get("on"), shown),
                   "recurrence": base.get("recurrence") or rule, "start_at": base.get("start_at")})


def redraw(draft: dict, part: str = "", value: Any = None) -> dict:
    """A word of the proposal changed before adding it."""
    item = _draft_item(draft)
    if part:
        _apply(item, part, value)
    r = item["params"]["routine"]
    return _drawn({**draft, "start_at": item["start_at"], "recurrence": item["recurrence"], "instruction": r.get("instruction") or "",
                   "says": r.get("says") or "", "deliver": r.get("deliver"), "on": r.get("on")})


def add(draft: dict) -> dict:
    """The owner said yes to a draft."""
    if draft.get("template"):
        tpl = _template(draft["template"])
        values = draft.get("values") or {}
        for name, spec in tpl["fields"].items():
            if spec.get("required") and not str(values.get(name) or "").strip():
                raise A.AgendaError(tr("«{0}» is missing.", tr(spec["label"])), 422)
        edited = not draft.get("says")          # the instruction was rewritten by hand: that one wins
        item = routines.from_template(draft["template"], values, recurrence=draft.get("recurrence"), start_at=draft.get("start_at"),
                                      deliver=draft.get("deliver"), instruction=draft.get("instruction") if edited else "")
    else:
        item = routines.create(title=draft.get("title") or _short(draft.get("instruction") or "", 60), instruction=draft.get("instruction") or "",
                               says=draft.get("says") or "", recurrence=draft.get("recurrence"), start_at=draft.get("start_at"),
                               on=draft.get("on"), deliver=draft.get("deliver") or "hermes")
    return line(item, _settings()) or {}


_PROMPT = """The owner writes what he wants the assistant to do or tell him by herself, or to change about it.
Now: {now} ({weekday}). Already there (key | sentence | on or off):
{lines}
Owner: "{text}"
Reply ONLY JSON, one of:
A) it changes, stops or restarts one already there, or asks for what one already does:
{{"key":"<key>","on":true|false|null,"time":"HH:MM"|null,"until":"HH:MM"|null,"every":"day|week|month"|null,"days":["MO"],"month_days":[1]}}
B) something new:
{{"title":"short","instruction":"what the assistant must do, complete, no time","says":"the same said by the assistant to the owner, first person, lower case, no time, no full stop","when":"clock|mail|once","every":"day|week|month","days":["MO"],"month_days":[1],"time":"HH:MM"|null,"senders":"address or domain or name","deliver":"hermes|recap"}}
Rules: title, instruction and says in the owner's language. No time said -> null. "recap" only if he asks for the evening recap.
"until" only for a line with two hours (between time and until). In A at least one field besides key differs from now.
Being written to less, earlier or later in general -> the line where the assistant writes first: with no hour said, move one of its two
hours by about two hours («less in the evening» -> an earlier until; «not so early» -> a later time).
when=mail if it starts from an email of someone; once if it happens one time only."""


def understand(text: str) -> dict:
    """The owner's words → ``{"kind": "new", draft, pieces}`` · ``{"kind": "change", key, changes, before, pieces}`` ·
    ``{"kind": "once"}`` (one time only: that is a reminder of the calendar)."""
    text = (text or "").strip()
    if len(text) < 4:
        raise A.AgendaError(tr("Write something first."), 422)
    settings = _settings()
    lines = {x["key"]: x for x in (line(i, settings) for i in A.list_items()) if x}
    now = datetime.now(ZoneInfo(A._TZ_DEFAULT))
    prompt = _PROMPT.format(now=now.strftime("%Y-%m-%d %H:%M"), weekday=agenda_parse._DAYS[now.weekday()], text=text[:500].replace('"', "'"),
                            lines="\n".join(f"{k} | {x['text']} | {'on' if x['on'] else 'off'}" for k, x in lines.items()) or "none")
    try:
        data = agenda_parse._extract_json(agenda_parse._generate(prompt))
    except Exception as exc:
        logger.warning("[🔄] event=planned_understand_failed error=%s", str(exc)[:200])
        raise A.AgendaError(tr("I cannot think about it now, start from a ready idea. {0}", failures.why(exc).text), 503) from exc
    when = {k: data.get(k) for k in ("every", "days", "month_days")}
    if data.get("key") in lines:
        return _changed(lines[data["key"]], data, when, settings)
    if data.get("when") == "once":
        return {"kind": "once", "text": text}
    if not str(data.get("instruction") or "").strip():
        raise A.AgendaError(tr("I did not understand: try with other words."), 422)
    draft = {"title": str(data.get("title") or "")[:80], "instruction": str(data["instruction"])[:2000],
             "says": str(data.get("says") or "").strip().rstrip(".")[:200], "deliver": "recap" if data.get("deliver") == "recap" else "hermes"}
    if data.get("when") == "mail" and str(data.get("senders") or "").strip():
        return _drawn({**draft, "on": {"mail": {"senders": str(data["senders"]).strip()}}})
    item = _draft_item({**draft, "recurrence": "FREQ=DAILY"})
    for part, value in (("days", when), ("time", data.get("time") or "8:00")):
        try:
            _apply(item, part, value)
        except A.AgendaError:
            logger.info("[🔄] event=planned_part_not_understood part=%s", part)       # the owner sees it and can touch it
    return _drawn({**draft, "recurrence": item["recurrence"], "start_at": item["start_at"]})


def _changed(old: dict, data: dict, when: dict, settings: dict) -> dict:
    """What the line would become; only what the sentence really holds can change."""
    has = {p["part"] for p in old["pieces"] if p.get("part")}
    item = {**A.get(old["key"])}
    changes: dict[str, Any] = {}
    for part, value in (("days", when if when.get("every") else None), ("time", data.get("time")), ("until", data.get("until"))):
        if value and part in has:
            try:
                _apply(item, part, value)
                changes[part] = value
            except A.AgendaError:
                logger.info("[🔄] event=planned_part_not_understood part=%s", part)
    on = data.get("on")
    if not isinstance(on, bool):
        on = True if not old["on"] else None       # he asks for one that is off: that means «turn it on»
    if on is not None and on != old["on"]:
        changes["on"] = on
    new = line(item, settings) or old
    return {"kind": "change", "key": old["key"], "changes": changes, "before": old["text"], "was_on": old["on"],
            "on": changes.get("on", old["on"]), "pieces": new["pieces"]}


# ── MCP / Telegram ──────────────────────────────────────────────────────────


def told() -> dict:
    """The lines for a chat: sentence, on or off, key."""
    return {"items": [{"key": x["key"], "text": x["text"], "on": x["on"]} for x in listing()["items"]]}
