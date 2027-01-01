"""Outdoor activities (run, bike, walk…) — light intentions next to the gym, never a Garmin replacement.

Dossier docs/work/2026-10-20-weather-hecate §3.8. «I feel like running twice this week» →
``propose`` picks the best slots of the week from the forecast at the place (Hecate) and the free time in the
calendar; nothing reaches the calendar until ``confirm``. A confirmed slot becomes an event in Marko's Google
calendar «Workouts» (owned by Hercules: activities and finished gym sessions = the training history) and a
one-off agenda task that asks afterwards «Did you do it?» (Done / Not done / Moved). A morning agenda job
nudges «Great day for…» only while an intention is open. Partial data is fine.

Store kinds: ``activity_plan`` (the weekly intention with its slots), ``activity`` (one done activity),
``calendar_link`` (session/slot → provider event), ``activity_nudge`` (one marker per morning message).
The slot picker (``score_hour`` / ``pick_slots``) is pure; ``Activities`` wires store, Hub and agenda.
"""
from __future__ import annotations

import logging
import math
import threading
from datetime import date, datetime, timedelta
from typing import Any, Callable

from . import domain
from .store import now_iso
from hestia_common.display import number
from hestia_common.i18n import t as tr, weekday_name, word_set  # owner language; owner words per language

logger = logging.getLogger("hestia_hercules.activities")

KINDS = {"run": "Running", "bike": "Cycling", "walk": "Walking", "swim": "Swimming", "stretch": "Stretching", "other": "Activity"}
HEART = ("hr_avg", "hr_max")                     # beats per minute
SLOT_STATUS = ("proposed", "planned", "done", "missed", "moved", "cancelled")
CALENDAR_NAME = "Workouts"
EARLIEST, LATEST = 6, 21          # hours a slot may start
GOOD_SCORE = 70                    # «great day» threshold


def kind_of(text: Any) -> str:
    k = domain._str(text, 40).lower().strip()
    k = next((kind for kind in KINDS if kind != "other" and k in word_set(f"hercules.activity.{kind}")), k)
    return k if k in KINDS else ("other" if k else "run")


# Whole sentences per kind: a noun dropped into one sentence breaks the grammar of other languages.
GREAT_DAY = {"run": "Great day for running: {0}–{1}", "bike": "Great day for cycling: {0}–{1}",
             "walk": "Great day for a walk: {0}–{1}", "swim": "Great day for swimming: {0}–{1}"}
GREAT_DAY_ANY = "Great day to move: {0}–{1}"
DID_YOU = {"run": "Did you go running at {0:%H:%M}?", "bike": "Did you go cycling at {0:%H:%M}?",
           "walk": "Did you go for a walk at {0:%H:%M}?", "swim": "Did you go swimming at {0:%H:%M}?",
           "other": "Did you do the activity at {0:%H:%M}?"}
RAIN_AT = {"run": "Rain at {0} for the run", "bike": "Rain at {0} for the ride", "walk": "Rain at {0} for the walk",
           "swim": "Rain at {0} for the swim", "other": "Rain at {0} for the activity"}


def _deg(t: Any) -> str:
    return f"{number(t, 1)}°"


def _km(v: Any) -> str:
    return f"{number(v, 2)} km"


def label(kind: str) -> str:
    return tr(KINDS.get(kind, "Activity"))


# ── normalizers (registered in domain.NORMALIZERS) ─────────────────────────
def norm_plan(d: dict) -> dict:
    times = domain._num(d.get("times"), lo=0, hi=14, integer=True)
    slots = []
    for s in d.get("slots") or []:
        if not isinstance(s, dict) or not s.get("start"):
            continue
        status = s.get("status") or "proposed"
        if status not in SLOT_STATUS:
            raise domain.Invalid(tr("invalid state: {0}", status))
        slots.append({**s, "id": s.get("id") or domain.new_id(), "status": status})
    return {**d, "kind": kind_of(d.get("kind")), "times": 1 if times is None else times,
            "minutes": domain._num(d.get("minutes"), lo=10, hi=600, integer=True) or 45,
            "place": domain._str(d.get("place"), 120), "week_from": domain.day(d.get("week_from")),
            "week_to": domain.day(d.get("week_to")), "status": d.get("status") or "proposed", "slots": slots}


def norm_activity(d: dict) -> dict:
    if not d.get("date"):
        raise domain.Invalid(tr("missing date"))
    return {**d, "kind": kind_of(d.get("kind")), "date": domain.day(d["date"]),
            "minutes": domain._num(d.get("minutes"), lo=1, hi=1440, integer=True),
            "km": domain._num(d.get("km"), lo=0, hi=1000), "note": domain._str(d.get("note"), 300),
            **{k: domain._num(d.get(k), lo=30, hi=250, integer=True) for k in HEART}, "status": d.get("status") or "done"}


def pace(a: dict) -> str:
    """Minutes per kilometre («5:30»): computed, never written; only for what is done on foot."""
    if a.get("kind") not in ("run", "walk") or not a.get("minutes") or not a.get("km"):
        return ""
    s = round(a["minutes"] * 60 / a["km"])
    return f"{s // 60}:{s % 60:02d}" if 60 <= s < 3600 else ""


# ── slot picker (pure) ──────────────────────────────────────────────────────
def score_hour(h: dict, *, sunrise: str = "", sunset: str = "", kind: str = "run") -> tuple[int, list[str]]:
    """0–100 for starting the activity at hour ``h`` (Hecate hour row) + the reasons."""
    hh = int(str(h.get("time") or "T00")[11:13] or 0)
    why: list[str] = []
    score = 100
    rain = h.get("rain_prob") or 0
    if rain >= 60 or (h.get("rain_mm") or 0) >= 1:
        return 0, [tr("rain")]
    if rain >= 30:
        score -= 35
        why.append(tr("rain possible {0}%", rain))
    if sunrise and sunset and not (sunrise[:5] <= f"{hh:02d}:30" and f"{hh:02d}:00" < sunset[:5]):
        return 0, [tr("dark")]
    if not h.get("is_day", True) and not (sunrise and sunset):
        return 0, [tr("dark")]
    t = h.get("feels_c") if h.get("feels_c") is not None else h.get("temp_c")
    lo, hi = (8, 20) if kind in ("run", "walk") else (12, 24)
    if t is not None:
        if t < lo - 8 or t > hi + 10:
            return 0, [tr("{0}° too cold", number(t)) if t < lo else tr("{0}° too hot", number(t))]
        if t < lo:
            score -= int((lo - t) * 4)
            why.append(tr("cool ({0}°)", number(t)))
        elif t > hi:
            score -= int((t - hi) * 4)
            why.append(tr("hot ({0}°)", number(t)))
        else:
            why.append(_deg(t))
    wind = h.get("wind_kmh") or 0
    if wind > 30:
        score -= min(40, int((wind - 30) * 2))
        why.append(tr("wind {0} km/h", number(wind, 0)))
    if rain < 30:
        why.append(tr("dry"))
    if hh in (7, 8, 17, 18, 19):          # usual training hours: a small preference, never a rule
        score += 5
    return max(0, min(100, score)), why


def _overlaps(start: datetime, end: datetime, busy: list[tuple[datetime, datetime]]) -> bool:
    return any(start < b1 and b0 < end for b0, b1 in busy)


def best_of_day(day: str, hours: list[dict], *, minutes: int, busy: list[tuple[datetime, datetime]],
                sunrise: str = "", sunset: str = "", kind: str = "run", not_before: datetime | None = None,
                tz=None) -> dict | None:
    """Best free starting hour of ``day`` (needs the whole duration dry and free)."""
    best = None
    rows = [h for h in hours if str(h.get("time", "")).startswith(day)]
    for i, h in enumerate(rows):
        hh = int(h["time"][11:13])
        if not EARLIEST <= hh <= LATEST:
            continue
        start = datetime.fromisoformat(h["time"]).replace(tzinfo=tz)
        end = start + timedelta(minutes=minutes)
        if not_before and start < not_before:
            continue
        if _overlaps(start, end, busy):
            continue
        sc, why = score_hour(h, sunrise=sunrise, sunset=sunset, kind=kind)
        for later in rows[i + 1:i + math.ceil(minutes / 60)]:          # every hour it lasts, not only the next
            sc2, _ = score_hour(later, sunrise=sunrise, sunset=sunset, kind=kind)
            sc = min(sc, sc2 + 10) if sc2 else 0
        if sc and (best is None or sc > best["score"]):
            best = {"start": start.isoformat(), "end": end.isoformat(), "score": sc, "why": why,
                    "weather": {k: h.get(k) for k in ("temp_c", "condition", "icon", "rain_prob")}}
    return best


def pick_slots(candidates: list[dict], times: int) -> list[dict]:
    """``times`` best days, avoiding back-to-back days when there is a choice."""
    ranked = sorted([c for c in candidates if c], key=lambda c: -c["score"])
    chosen: list[dict] = []
    for spaced in (True, False):
        for c in ranked:
            if len(chosen) >= times:
                break
            if c in chosen:
                continue
            d = date.fromisoformat(c["start"][:10])
            if spaced and any(abs((date.fromisoformat(x["start"][:10]) - d).days) < 2 for x in chosen):
                continue
            chosen.append(c)
    return sorted(chosen, key=lambda c: c["start"])


def slot_text(slot: dict) -> str:
    s = datetime.fromisoformat(slot["start"])
    w = slot.get("weather") or {}
    out = tr("{0} {1} at {2:%H:%M}", weekday_name(s.weekday()), s.day, s)
    if w.get("temp_c") is not None:
        out += f", {_deg(w['temp_c'])}"
    if w.get("condition"):
        out += f" {w['condition']}"
    return out


# ── service ─────────────────────────────────────────────────────────────────
class Activities:
    def __init__(self, hercules, call: Callable[..., tuple[int, Any]], agenda=None, *, api: str = "/api/hercules"):
        """``call(service, method, path, body=, query=, timeout=)`` = Hub route (raises on transport errors)."""
        self.h = hercules
        self.call = call
        self.agenda = agenda
        self.api = api
        self._syncing = threading.Lock()
        self.on_event: Callable[[str, str, str | None], None] | None = None   # (done|changed, need_id, at) → weekly plan

    def _emit(self, event: str, plan_id: str = "", at: str | None = None) -> None:
        if self.on_event:
            try:
                self.on_event(event, f"activity.{plan_id}", at)
            except Exception as exc:
                logger.warning("[🔄] event=hercules_activity_coach_event_failed error=%s", exc)

    # ── helpers ─────────────────────────────────────────────────────────────
    @property
    def tz(self):
        return self.h.tz

    def _when(self, text: Any) -> datetime:
        """A moment chosen by the owner, in their zone; words that are not one are refused before anything changes."""
        try:
            at = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
        except ValueError:
            raise domain.Invalid(tr("invalid date: {0}", text))
        return at.astimezone(self.tz) if at.tzinfo else at.replace(tzinfo=self.tz)

    def _now(self) -> datetime:
        return datetime.now(self.tz)

    def _week(self, which: str = "") -> tuple[date, date]:
        """Rest of this week (from today) or the whole next one, by the personal week start."""
        today = self.h.today()
        ws = self.h.week_start()
        start = today - timedelta(days=(today.weekday() - ws) % 7)
        if str(which).lower() in word_set("common.next_week"):
            start += timedelta(days=7)
            return start, start + timedelta(days=6)
        return today, start + timedelta(days=6)

    def _hecate(self, method: str, path: str, **kw) -> dict:
        try:
            status, payload = self.call("hecate", method, path, **kw)
        except Exception as exc:
            logger.warning("[🔄] event=hercules_hecate_failed path=%s error=%s", path, exc)
            return {"status": "unavailable"}
        if status >= 400 or not isinstance(payload, dict):
            return {"status": "unavailable", "code": status}
        return payload

    def forecast(self, place: str, d0: date, d1: date) -> dict:
        q = {"date_from": d0.isoformat(), "date_to": d1.isoformat(), "hourly": "true", **({"place": place} if place else {})}
        return self._hecate("GET", "api/gateway/weather/forecast", query=q, timeout=8)

    def busy(self, d0: date, d1: date) -> list[tuple[datetime, datetime]]:
        """Busy intervals of Marko's calendars (all providers, primary) + slots already planned here."""
        out: list[tuple[datetime, datetime]] = []
        ev = self._hecate("GET", "api/gateway/calendar/events", timeout=12, query={
            "start_datetime": datetime.combine(d0, datetime.min.time(), self.tz).isoformat(),
            "end_datetime": datetime.combine(d1 + timedelta(days=1), datetime.min.time(), self.tz).isoformat(),
            "max_results": 250})
        for e in ev.get("events") or []:
            try:
                s, t = str(e.get("start_datetime") or ""), str(e.get("end_datetime") or "")
                if len(s) <= 10:              # all-day events do not block an hour
                    continue
                both = [datetime.fromisoformat(x.replace("Z", "+00:00")) for x in (s, t)]
                out.append(tuple(x if x.tzinfo else x.replace(tzinfo=self.tz) for x in both))
            except ValueError:
                continue
        for p in self.h.store.items("activity_plan"):
            for s in p.get("slots") or []:
                if s.get("status") == "planned":
                    out.append((datetime.fromisoformat(s["start"]), datetime.fromisoformat(s["end"])))
        return out

    def plans(self, *, open_only: bool = False) -> list[dict]:
        rows = sorted(self.h.store.items("activity_plan"), key=lambda p: p.get("week_from") or "")
        if open_only:
            today = self.h.today().isoformat()
            rows = [p for p in rows if p.get("status") == "confirmed" and (p.get("week_to") or "") >= today]
        return rows

    def logs(self, d0: date | None = None, d1: date | None = None) -> list[dict]:
        rows = [a for a in self.h.store.items("activity") if a.get("status", "done") == "done"]
        if d0:
            rows = [a for a in rows if a.get("date", "") >= d0.isoformat()]
        if d1:
            rows = [a for a in rows if a.get("date", "") <= d1.isoformat()]
        return sorted(rows, key=lambda a: a.get("date", ""))

    def progress(self, plan: dict) -> dict:
        done = [a for a in self.logs(date.fromisoformat(plan["week_from"]), date.fromisoformat(plan["week_to"]))
                if a.get("kind") == plan.get("kind")]
        times = int(plan.get("times") or 0)
        return {"done": len(done), "times": times, "remaining": max(0, times - len(done)),
                "hint": f"{label(plan['kind'])} {len(done)}/{times}"}

    def _candidates(self, plan: dict, d0: date, d1: date, *, exclude_days: set[str] | None = None) -> tuple[list[dict], dict]:
        f = self.forecast(plan.get("place") or "", d0, d1)
        if f.get("status") != "ok":
            return [], f
        hours = [h for d in f.get("days") or [] for h in d.get("hours") or []]
        busy = self.busy(d0, d1)
        now = self._now() + timedelta(minutes=30)
        cands = []
        for d in f.get("days") or []:
            if exclude_days and d["date"] in exclude_days:
                continue
            c = best_of_day(d["date"], hours, minutes=int(plan.get("minutes") or 45), busy=busy,
                            sunrise=d.get("sunrise") or "", sunset=d.get("sunset") or "", kind=plan.get("kind", "run"),
                            not_before=now, tz=self.tz)
            if c:
                cands.append(c)
        return cands, f

    # ── propose / confirm ───────────────────────────────────────────────────
    def propose(self, kind: str = "run", times: int = 1, place: str = "", minutes: int = 45, week: str = "") -> dict:
        """Best slots for the intention (nothing in the calendar yet). Without forecast: the intention alone."""
        d0, d1 = self._week(week)
        plan = {"kind": kind_of(kind), "times": max(1, int(times or 1)), "minutes": int(minutes or 45),
                "place": place or "", "week_from": d0.isoformat(), "week_to": d1.isoformat(), "status": "proposed",
                "created_at": now_iso()}
        cands, f = self._candidates(plan, d0, d1)
        chosen = pick_slots(cands, plan["times"])
        plan["slots"] = [{**c, "id": domain.new_id(), "status": "proposed"} for c in chosen]
        saved = self.h.save("activity_plan", plan)
        out = {"plan_id": saved["id"], "kind": label(saved["kind"]), "times": saved["times"],
               "week": f"{d0.isoformat()} → {d1.isoformat()}", "place": (f.get("place") or {}).get("label") or place,
               "slots": [{"n": i + 1, "id": s["id"], "when": slot_text(s), "start": s["start"], "why": s["why"]}
                         for i, s in enumerate(saved["slots"])],
               "next": "Confirm with fitness_confirm_activity (plan_id, optional slots): nothing goes in the calendar before."}
        if f.get("status") != "ok":
            out["weather"] = f.get("status")
            out["hint"] = (tr("Forecast not available: I can only save the intention and I'll suggest the days in the morning")
                           if f.get("status") != "needs_place" else tr("Add Home to your places to get the weather"))
        elif len(chosen) < plan["times"]:
            out["hint"] = tr("Only {0} good moments this week (rain, dark or appointments)", len(chosen))
        logger.info("event=hercules_activity_proposed kind=%s times=%s slots=%s", saved["kind"], saved["times"], len(chosen))
        return out

    def confirm(self, plan_id: str, slots: list | None = None) -> dict:
        """Confirm the intention; ``slots`` = numbers/ids of proposed slots to keep or ISO starts (default: all)."""
        plan = self.h.get("activity_plan", plan_id)
        proposed = [s for s in plan.get("slots") or [] if s.get("status") == "proposed"]
        keep: list[dict] = []
        if slots is None:
            keep = proposed
        else:
            for x in slots if proposed or plan.get("status") != "confirmed" else []:      # pressed twice: already done
                xs = str(x).strip()
                hit = next((s for i, s in enumerate(proposed) if xs in (s["id"], str(i + 1))), None)
                if hit:
                    keep += [hit] if hit not in keep else []
                else:                          # an explicit time from the user: «Thursday at 7pm»
                    start = self._when(xs)
                    keep.append({"id": domain.new_id(), "start": start.isoformat(), "why": [tr("chosen by you")],
                                 "end": (start + timedelta(minutes=int(plan.get("minutes") or 45))).isoformat()})
        kept_ids = {s["id"] for s in keep}
        new_slots = [s for s in plan.get("slots") or [] if s.get("status") != "proposed"]
        for s in keep:
            new_slots.append({**s, "status": "planned"})
        for s in proposed:
            if s["id"] not in kept_ids:
                new_slots.append({**s, "status": "cancelled"})
        plan.update(status="confirmed", slots=new_slots, confirmed_at=now_iso())
        plan = self.h.save("activity_plan", plan, id=plan_id)
        for s in plan["slots"]:
            if s["status"] == "planned" and s["id"] in kept_ids:
                self._schedule(plan, s)
        planned = [s for s in plan["slots"] if s["status"] == "planned"]
        self._emit("changed", plan_id)
        logger.info("event=hercules_activity_confirmed plan=%s slots=%s", plan_id, len(planned))
        return {"confirmed": True, "plan_id": plan_id, "kind": label(plan["kind"]), "times": plan["times"],
                "planned": [slot_text(s) for s in planned],
                "note": tr("Events in the «{0}» calendar; after each outing I ask if you did it.", tr(CALENDAR_NAME))
                        if planned else tr("Intention saved: in the morning I tell you when it's a good moment.")}

    def add_slot(self, plan_id: str, start: str = "") -> dict:
        """«Plan» from the morning message or the plugin: a new planned slot (default: best today)."""
        plan = self.h.get("activity_plan", plan_id)
        if start:
            st = self._when(start)
            slot = {"id": domain.new_id(), "start": st.isoformat(), "why": [tr("chosen by you")],
                    "end": (st + timedelta(minutes=int(plan.get("minutes") or 45))).isoformat()}
        else:
            today = self.h.today()
            cands, _ = self._candidates(plan, today, today)
            if not cands:
                return {"error": tr("today I see no good moment")}
            slot = {**cands[0], "id": domain.new_id()}
        same = next((s for s in plan.get("slots") or [] if s.get("status") == "planned" and s["start"] == slot["start"]), None)
        if same:                               # pressed twice: one outing, one event
            return {"planned": slot_text(same), "plan_id": plan_id, "slot_id": same["id"]}
        slot["status"] = "planned"
        plan["slots"] = [*(plan.get("slots") or []), slot]
        if plan.get("status") != "confirmed":
            plan["status"] = "confirmed"
        plan = self.h.save("activity_plan", plan, id=plan_id)
        self._schedule(plan, slot)
        self._emit("changed", plan_id)
        return {"planned": slot_text(slot), "plan_id": plan_id, "slot_id": slot["id"]}

    # ── slot outcome ────────────────────────────────────────────────────────
    def _slot(self, plan_id: str, slot_id: str) -> tuple[dict, dict]:
        plan = self.h.get("activity_plan", plan_id)
        slot = next((s for s in plan.get("slots") or [] if s.get("id") == slot_id), None)
        if not slot:
            raise domain.Invalid(tr("moment not found"))
        return plan, slot

    def _set_slot(self, plan: dict, slot_id: str, **changes) -> dict:
        plan["slots"] = [{**s, **changes} if s.get("id") == slot_id else s for s in plan.get("slots") or []]
        return self.h.save("activity_plan", plan, id=plan["id"])

    def slot_done(self, plan_id: str, slot_id: str, minutes: int | None = None, km: float | None = None,
                  ext: str = "", hr_avg: int | None = None, hr_max: int | None = None) -> dict:
        plan, slot = self._slot(plan_id, slot_id)
        if slot.get("status") != "done":
            self.h.save("activity", {"kind": plan["kind"], "date": slot["start"][:10], "at": slot["start"],
                                     "minutes": minutes or plan.get("minutes"), "km": km, "hr_avg": hr_avg, "hr_max": hr_max, "plan_id": plan_id,
                                     "slot_id": slot_id, "source": "slot", **({"ext": ext} if ext else {})})
        plan = self._set_slot(plan, slot_id, status="done")
        self._event_title(plan, slot, done=True)
        self._close_question(slot_id, tr("Done"))
        self._emit("done", plan_id, slot["start"])
        return {"done": True, **self.progress(plan)}

    def slot_missed(self, plan_id: str, slot_id: str) -> dict:
        plan, slot = self._slot(plan_id, slot_id)
        for a in self.logs():                  # «done» pressed by mistake: the outing it had written goes too
            if a.get("slot_id") == slot_id:
                self.h.delete("activity", a["id"])
        plan = self._set_slot(plan, slot_id, status="missed")
        self._event_title(plan, slot, done=False)
        self._close_question(slot_id, tr("Not done"))
        return {"missed": True, **self.progress(plan)}

    def slot_moved(self, plan_id: str, slot_id: str, to: str = "") -> dict:
        """Moved: the old slot goes, a new one is planned (``to`` or the best one left this week)."""
        plan, slot = self._slot(plan_id, slot_id)
        if slot.get("status") == "moved":      # pressed twice
            return {"moved": True, "planned": None}
        if to:
            self._when(to)
        plan = self._set_slot(plan, slot_id, status="moved")
        self._unschedule(plan, slot)
        self._close_question(slot_id, tr("Moved"))
        if to:
            return {"moved": True, **self.add_slot(plan_id, to)}
        d0 = max(self.h.today(), date.fromisoformat(plan["week_from"]))
        d1 = date.fromisoformat(plan["week_to"])
        used = {s["start"][:10] for s in plan["slots"] if s.get("status") in ("planned", "done")}
        cands, _ = self._candidates(plan, d0, d1, exclude_days=used | {slot["start"][:10]})
        if not cands:
            return {"moved": True, "planned": None, "note": tr("No other good moment this week")}
        best = pick_slots(cands, 1)[0]
        return {"moved": True, **self.add_slot(plan_id, best["start"])}

    def log(self, kind: str = "run", day: str = "", minutes: int | None = None, km: float | None = None,
            note: str = "", ext: str = "", at: str = "", hr_avg: int | None = None, hr_max: int | None = None) -> dict:
        """«I ran 5 km»: one done activity; a planned slot of the same kind that day becomes done.
        ``ext``: id of the same activity on a device (``garmin:<id>``), so a device sync never logs it twice."""
        d = domain.day(day) if day else self.h.today().isoformat()
        k = kind_of(kind)
        for plan in self.plans():
            for s in plan.get("slots") or []:
                if s.get("status") == "planned" and s["start"][:10] == d and plan.get("kind") == k:
                    return {**self.slot_done(plan["id"], s["id"], minutes=minutes, km=km, ext=ext, hr_avg=hr_avg, hr_max=hr_max),
                            "slot": slot_text(s)}
        a = self.h.save("activity", {"kind": k, "date": d, "at": at or now_iso(), "minutes": minutes, "km": km, "hr_avg": hr_avg, "hr_max": hr_max,
                                     "note": note, "source": "device" if ext else "log",
                                     **({"ext": ext} if ext else {})})
        self._history_event_for_log(a, at)
        open_plan = next((p for p in self.plans(open_only=True) if p.get("kind") == k
                          and p["week_from"] <= d <= p["week_to"]), None)
        if open_plan:
            self._emit("done", open_plan["id"], a["at"])
        return {"logged": True, "id": a["id"], "kind": label(k), "date": d, **({"pace": pace(a)} if pace(a) else {}),
                **(self.progress(open_plan) if open_plan else {})}

    def from_wearable(self, item: dict) -> list[dict]:
        """Feed ``wearable.daily`` (B10): the watch's outdoor activities become done activities (once each)."""
        # deleted rows count too: an activity the owner removed never comes back with the next sync
        seen = {(r.get("data") or {}).get("ext") for r in self.h.store.all("activity", deleted=True)}
        out = []
        for act in item.get("activities") or []:
            ext = f"{item.get('source') or 'device'}:{act.get('id')}"
            if not act.get("id") or ext in seen or act.get("kind") not in KINDS or act.get("kind") == "other":
                continue
            day = str(act.get("start") or item.get("date") or "")[:10]
            out.append(self.log(act["kind"], day, act.get("minutes"), act.get("km"), str(act.get("name") or ""),
                                ext=ext, at=str(act.get("start") or "") if len(str(act.get("start") or "")) > 10 else "",
                                hr_avg=act.get("avg_hr"), hr_max=act.get("max_hr")))
            seen.add(ext)
        if out:
            logger.info("event=activities_from_wearable count=%d", len(out))
        return out

    def unlog(self, id: str) -> dict:
        """Undo a log: the activity goes; a slot it had closed is planned again, its history event goes."""
        a = self.h.get("activity", id)
        out = self.h.delete("activity", id)
        if a.get("plan_id") and a.get("slot_id"):
            try:
                plan, slot = self._slot(a["plan_id"], a["slot_id"])
                self._set_slot(plan, slot["id"], status="planned")
                self._update_event(f"slot:{slot['id']}", {"title": label(plan["kind"])})
            except (domain.Invalid, LookupError):
                pass
        else:
            self._delete_event(f"activity:{id}")
        return out

    # ── calendar «Workouts» + agenda ─────────────────────────────────────
    def _calendar(self) -> str | None:
        r = self._hecate("POST", "api/gateway/calendar/calendars", body={"name": tr(CALENDAR_NAME), "provider": "google"})
        return r.get("calendar_id") if r.get("status") == "ok" else None

    def _create_event(self, link_id: str, title: str, start: str, end: str, *, location: str = "",
                      description: str = "", reminders: list[int] | None = None) -> bool:
        if self.h.store.data("calendar_link", link_id):
            return False
        cal = self._calendar()
        if not cal:
            logger.warning("[🔄] event=hercules_calendar_sync_failed link=%s reason=no_calendar fallback=next_write", link_id)
            return False
        r = self._hecate("POST", "api/gateway/calendar/events", timeout=15, body={
            "event": {"title": title, "start_datetime": start, "end_datetime": end, "location": location or None,
                      "description": description or None, "timezone": str(self.tz),
                      "reminders_minutes_before": reminders or []},
            "target_providers": ["google"], "calendar_id": cal, "nag": False})
        ok = next((x for x in r.get("results") or [] if x.get("success")), None)
        if not ok:
            logger.warning("[🔄] event=hercules_calendar_sync_failed link=%s fallback=next_write", link_id)
            return False
        self.h.store.write([{"kind": "calendar_link", "id": link_id, "at": now_iso(),
                             "data": {"event_id": ok["event_id"], "calendar_id": cal, "provider": "google"}}])
        logger.info("event=hercules_calendar_event_created link=%s", link_id)
        return True

    def session_removed(self, session_id: str) -> None:
        """A gym session deleted (or its «Mark done» undone): its event leaves the calendar too."""
        self._delete_event(f"session:{session_id}")

    def _update_event(self, link_id: str, updates: dict) -> None:
        link = self.h.store.data("calendar_link", link_id)
        if not link:
            return
        self._hecate("PUT", f"api/gateway/calendar/events/{link['event_id']}", timeout=15,
                     body={"provider": link.get("provider", "google"), "calendar_id": link["calendar_id"],
                           "updates": updates})

    def _delete_event(self, link_id: str) -> None:
        link = self.h.store.data("calendar_link", link_id)
        if not link:
            return
        self._hecate("DELETE", f"api/gateway/calendar/events/{link['event_id']}", timeout=15,
                     query={"provider": link.get("provider", "google"), "calendar_id": link["calendar_id"]})
        self.h.store.delete("calendar_link", link_id)

    def _schedule(self, plan: dict, slot: dict) -> None:
        w = slot.get("weather") or {}
        desc = tr("Planned by {assistant}") + (tr(" · forecast {0}°, {1}", w.get('temp_c'), w.get('condition') or "") if w.get("temp_c") is not None else "")
        self._create_event(f"slot:{slot['id']}", label(plan["kind"]), slot["start"], slot["end"],
                           location=plan.get("place") or "", description=desc, reminders=[30])
        if self.agenda:
            ask_at = datetime.fromisoformat(slot["end"]) + timedelta(minutes=30)
            self.agenda.plan(f"hercules.activity.{slot['id']}", tr("{0}: did you do it?", label(plan['kind'])), ask_at,
                             action={"service": "hercules", "method": "POST",
                                     "path": f"{self.api}/activities/{plan['id']}/slots/{slot['id']}/ask"},
                             description=tr("{0} {1}: afterwards I'll ask whether you did it.", label(plan['kind']), slot_text(slot)),
                             params={"place": plan.get("place") or "", "start": slot["start"]})

    def _unschedule(self, plan: dict, slot: dict) -> None:
        self._delete_event(f"slot:{slot['id']}")
        if self.agenda:
            self.agenda.cancel(f"hercules.activity.{slot['id']}")

    def _event_title(self, plan: dict, slot: dict, *, done: bool) -> None:
        # Google shows no icons: a check / cross in the title is the only mark there (Hestia clients use icons)
        self._update_event(f"slot:{slot['id']}", {"title": f"{label(plan['kind'])} {'✓' if done else '✗'}"})
        if self.agenda:
            self.agenda.done(f"hercules.activity.{slot['id']}")

    def _close_question(self, slot_id: str, outcome: str = "Marked") -> None:
        """Answered from anywhere (plugin, chat): the live «Did you do it?» closes (Hermes ``closes``)."""
        key = f"hercules.activity.{slot_id}"
        try:
            self.call("hermes", "POST", "api/events/ingest", timeout=5, body={
                "event_type": "service.action_required", "domain": "fitness", "entity_id": key,
                "payload": {"closes": key, "decision": "done", "outcome_text": outcome, "_source": "hercules"}})
        except Exception as exc:
            logger.warning("[🔄] event=hercules_question_close_failed error=%s fallback=expires_on_its_own", exc)

    def _history_event_for_log(self, a: dict, at: str = "") -> None:
        """The event ends now («I ran»), or starts when the watch says."""
        minutes = int(a.get("minutes") or 45)
        start = self._when(at) + timedelta(minutes=minutes) if at else \
            datetime.fromisoformat(f"{a['date']}T{datetime.now(self.tz):%H:%M}").replace(tzinfo=self.tz)
        title = f"{label(a['kind'])} ✓" + (f" {_km(a['km'])}" if a.get("km") else "")
        self._create_event(f"activity:{a['id']}", title, (start - timedelta(minutes=minutes)).isoformat(),
                           start.isoformat())

    def sync_sessions(self, days: int = 14) -> int:
        """Finished gym sessions → events in «Workouts» (history). Idempotent through ``calendar_link``."""
        with self._syncing:                    # two workouts closed together never write the same event twice
            return self._sync_sessions(days)

    def _sync_sessions(self, days: int) -> int:
        since = (self.h.today() - timedelta(days=days)).isoformat()
        n = 0
        for s in self.h.store.items("session"):
            if s.get("status") != "done" or str(s.get("started_at") or "")[:10] < since:
                continue
            if self.h.store.data("calendar_link", f"session:{s['id']}"):
                continue
            end = s.get("ended_at") or s.get("started_at")
            n += self._create_event(f"session:{s['id']}", s.get("name") or tr("Gym"), s["started_at"], end,
                                    description=tr("Workout logged in {assistant}"))
        return n

    # ── questions to Marko (Hermes) ─────────────────────────────────────────
    def ask(self, plan_id: str, slot_id: str) -> dict | None:
        """The «Did you do it?» message for a slot that is still planned (None = nothing to ask)."""
        plan, slot = self._slot(plan_id, slot_id)
        if slot.get("status") != "planned":
            return None
        base = f"{self.api}/activities/{plan_id}/slots/{slot_id}"
        s = datetime.fromisoformat(slot["start"])
        text = tr(DID_YOU.get(plan['kind'], DID_YOU["other"]), s)
        actions = [{"id": "done", "label": tr("Done"), "text": tr("Done"), "style": "primary", "service": "hercules",
                    "method": "POST", "path": f"{base}/done", "body": {}, "resolves": True},
                   {"id": "missed", "label": tr("Not done"), "text": tr("Not done"), "service": "hercules", "method": "POST",
                    "path": f"{base}/missed", "body": {}, "resolves": True},
                   {"id": "moved", "label": tr("Moved"), "text": tr("Moved"), "service": "hercules", "method": "POST",
                    "path": f"{base}/moved", "body": {}, "resolves": True}]
        return {"key": f"hercules.activity.{slot_id}", "text": text, "actions": actions}

    def morning(self) -> dict | None:
        """Morning coach line: rain on today's slot → offer to move; else a good window and the week behind →
        «Great day for…». One message a day at most, only while an intention is open."""
        today = self.h.today()
        if any(r.get("day") == today.isoformat() for r in self.h.store.items("activity_nudge")):
            return {"skip": "sent_today"}
        for plan in self.plans(open_only=True):
            prog = self.progress(plan)
            if prog["remaining"] <= 0:
                continue
            todays = [s for s in plan["slots"] if s.get("status") == "planned" and s["start"][:10] == today.isoformat()]
            cands, f = self._candidates(plan, today, today)
            if f.get("status") != "ok":
                continue
            base = f"{self.api}/activities/{plan['id']}"
            if todays:
                slot = todays[0]
                hour = next((h for d in f["days"] for h in d.get("hours") or [] if h["time"][:13] == slot["start"][:13]), None)
                score, why = score_hour(hour, kind=plan["kind"]) if hour else (100, [])
                if score >= 40:
                    continue                              # the planned slot still holds, or nothing is known: nothing to say
                alt = cands[0] if cands else None
                wet = (hour.get("rain_prob") or 0) >= 30 or (hour.get("rain_mm") or 0) >= 1
                text = tr(RAIN_AT.get(plan["kind"], RAIN_AT["other"]), slot['start'][11:16]) if wet else \
                    tr("{0} at {1}, the weather is not on your side: {2}", label(plan["kind"]), slot['start'][11:16], ", ".join(why))
                actions = []
                if alt and alt["start"][:13] != slot["start"][:13]:
                    text += tr(": better at {0}?", alt['start'][11:16])
                    actions.append({"id": "move", "label": tr("Move to {0}", alt['start'][11:16]), "style": "primary",
                                    "service": "hercules", "method": "POST",
                                    "path": f"{base}/slots/{slot['id']}/moved", "body": {"to": alt["start"]},
                                    "resolves": True})
                else:
                    text += tr(": today I see no better moment. Shall we move to another day?")
                    actions.append({"id": "move", "label": tr("Another day"), "style": "primary", "service": "hercules",
                                    "method": "POST", "path": f"{base}/slots/{slot['id']}/moved", "body": {},
                                    "resolves": True})
                actions.append({"id": "keep", "label": tr("Keep"), "service": "hercules", "method": "POST",
                                "path": f"{base}/keep", "body": {}, "resolves": True})
                return {"key": f"hercules.activity.morning.{plan['id']}", "text": text, "actions": actions}
            future = [s for s in plan["slots"] if s.get("status") == "planned" and s["start"][:10] > today.isoformat()]
            if len(future) >= prog["remaining"] or not cands or cands[0]["score"] < GOOD_SCORE:
                continue
            best = cands[0]
            w = best.get("weather") or {}
            text = (tr(GREAT_DAY.get(plan['kind'], GREAT_DAY_ANY), best['start'][11:16], best['end'][11:16])
                    + (f", {_deg(w['temp_c'])}" if w.get("temp_c") is not None else "")
                    + (f", {w['condition']}" if w.get("condition") else "") + f" · {prog['hint']}")
            actions = [{"id": "plan", "label": tr("alt::Plan"), "style": "primary", "service": "hercules", "method": "POST",
                        "path": f"{base}/slots", "body": {"start": best["start"]}, "resolves": True},
                       {"id": "no", "label": tr("Not today"), "service": "hercules", "method": "POST", "path": f"{base}/keep",
                        "body": {}, "resolves": True}]
            return {"key": f"hercules.activity.morning.{plan['id']}", "text": text, "actions": actions}
        return None

    def mark_nudge(self) -> None:
        self.h.store.write([{"kind": "activity_nudge", "id": domain.new_id(), "at": now_iso(), "data": {"at": now_iso(), "day": self.h.today().isoformat()}}])

    # ── daily recap (hestia_common.recap, merged into the training piece) ───
    def recap(self, day: date, nxt: date) -> dict:
        """Outdoor lines: activities done on ``day``, slots planned on ``nxt``. No network."""
        n = nxt.isoformat()
        done = []
        for a in self.logs(day, day):
            extra = ", ".join(x for x in (_km(a["km"]) if a.get("km") else "",
                                          f"{a['minutes']} min" if a.get("minutes") else "") if x)
            done.append({"text": label(a["kind"]) + (f": {extra}" if extra else ""), "tone": "success"})
        upcoming = []
        for p in self.plans():
            if p.get("status") != "confirmed":
                continue
            for s in p.get("slots") or []:
                when = s["start"][11:16]
                if s["start"][:10] == n and s.get("status") == "planned":
                    w = s.get("weather") or {}
                    upcoming.append({"text": tr("{0} at {1}", label(p['kind']), when)
                                     + (f" · {_deg(w['temp_c'])}" if w.get("temp_c") is not None else ""), "at": s["start"]})
        return {"done": done, "next": upcoming}

    # ── views ───────────────────────────────────────────────────────────────
    def week(self) -> dict:
        """This week's intentions with progress and slots (plugin week widget, summary, recap)."""
        d0, d1 = self._week()
        out = []
        for p in self.plans():
            if p.get("status") not in ("confirmed",) or not (p["week_from"] <= d1.isoformat() and p["week_to"] >= d0.isoformat()):
                continue
            out.append({"id": p["id"], "kind": p["kind"], "label": label(p["kind"]), "place": p.get("place") or "",
                        **self.progress(p),
                        "slots": [{"id": s["id"], "start": s["start"], "end": s["end"], "status": s["status"],
                                   "when": slot_text(s)} for s in p["slots"] if s["status"] in ("planned", "done", "missed")]})
        logs = self.logs(d0 - timedelta(days=(d0.weekday() - self.h.week_start()) % 7), d1)
        return {"intentions": out, "done": [{"id": a["id"], "kind": a["kind"], "label": label(a["kind"]), "date": a["date"],
                                             "minutes": a.get("minutes"), "km": a.get("km")} for a in logs]}

    def cancel(self, plan_id: str) -> dict:
        plan = self.h.get("activity_plan", plan_id)
        for s in plan.get("slots") or []:
            if s.get("status") == "planned":
                self._unschedule(plan, s)
                if s["end"] < self._now().isoformat():         # its «Did you do it?» may be waiting for an answer
                    self._close_question(s["id"], tr("Cancelled"))
        plan["slots"] = [{**s, "status": "cancelled"} if s.get("status") in ("planned", "proposed") else s
                         for s in plan.get("slots") or []]
        plan["status"] = "cancelled"
        self.h.save("activity_plan", plan, id=plan_id)
        self._emit("changed", plan_id)
        return {"cancelled": True}

    # ── weekly plan (coach contract, hestia_common.coach) ───────────────────
    def coach_needs(self, start: date, end: date) -> list[dict]:
        """Open intentions with times still neither done nor planned → ``outdoor`` blocks for the weekly plan
        (Chronos places them in free time without rain). Planned slots are already in the calendar."""
        out = []
        for p in self.plans(open_only=True):
            if p["week_to"] < start.isoformat() or p["week_from"] >= end.isoformat():
                continue
            prog = self.progress(p)
            future = [s for s in p.get("slots") or [] if s.get("status") == "planned"
                      and s["start"][:10] >= start.isoformat()]
            left = min(prog["remaining"] - len(future), (end - start).days)
            if left <= 0:
                continue
            minutes = int(p.get("minutes") or 45)
            out.append({"id": f"activity.{p['id']}", "title": label(p["kind"]), "kind": "block", "count": left,
                        "minutes": minutes, "min_minutes": minutes, "time_of_day": "any", "min_gap_days": 1,
                        "tags": ["outdoor", "activity", "effort:2"], "priority": "could",
                        "reason": prog["hint"] + (f" · {p['place']}" if p.get("place") else ""), "link": "training"})
        return out
