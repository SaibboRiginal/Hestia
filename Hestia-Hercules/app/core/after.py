"""«How did it go?»: a workout done with another app, written down in three taps (docs/work/2026-12-24-day-in-one-tap §3.5).

He follows his gym's own app and types nothing there. Here he says which workout it was, sees the weights of the last time, says
«all the same» or only what changed, then how hard it was. Any plan on any day, or an activity (run, walk, stretching…).
Fixed rules, no model: the page works without the brain. A record carries the id made on the device, so sent twice it is
saved once, and the time it was really done. Also here: the living card, the steps on the path of the day, the plan read
from a screenshot of the gym's app.
"""
from __future__ import annotations

import base64
import json
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

from hestia_common import photos, tiles
from hestia_common.day_steps import call, step
from hestia_common.i18n import t as tr
from hestia_common.typed_numbers import typed_number

from . import adapt as adapt_engine
from . import domain, progression, records
from .activities import KINDS as ACTIVITIES, label as activity_label
from .records import local_date, parse_dt
from .store import now_iso

EFFORT = {"easy": 5, "right": 7, "hard": 9}
PLAN_PHOTO_USE = "hercules.plan_photo"
WARMUP = "warmup"
_PART = re.compile(r"^(?P<name>[^\d]*?)(?P<what>\+?\d.*)$")
_SETS = re.compile(r"^(?P<sets>\d{1,2}) ?[x×*] ?(?P<reps>\d{1,3})$")


def _how(s: dict) -> dict:
    return {k: s[k] for k in ("per_side", "tempo", "hold_s") if s.get(k)}


class After:
    def __init__(self, hercules, activities, api: str, hub=None):
        self.h = hercules
        self.a = activities
        self.api = api
        self.hub = hub

    # ── what to show ────────────────────────────────────────────────────────
    def last_sets(self, t: dict) -> list[dict]:
        """One row per exercise of the plan: the working sets of the last time, else those of the plan."""
        data = self.h.data()
        exs = {e["id"]: e for e in self.h.store.items("exercise")}
        out = []
        for it in t.get("items") or []:
            ex = exs.get(it["exercise_id"]) or {"id": it["exercise_id"], "name": "?"}
            seen = [s for s in data.sets_by_exercise.get(ex["id"], []) if records.is_working(s)]
            last = [s for s in seen if s.get("session_id") == seen[-1].get("session_id")] if seen else []
            sets = [{"weight_kg": s.get("weight_kg"), "reps": s.get("reps"), "duration_s": s.get("duration_s"), **_how(s)} for s in last] or \
                   [{"weight_kg": s.get("weight_kg"), "reps": s.get("reps_max") or s.get("reps_min"), "duration_s": s.get("duration_s"), **_how(s)}
                    for s in it.get("sets") or [] if s.get("type") != WARMUP]
            inc = progression.increment_for(ex, self.h.increments())
            out.append({"exercise_id": ex["id"], "name": ex.get("name"), "item_id": it.get("id"), "sets": sets, "seen": bool(last),
                        "increment": inc or 1, "loaded": any(s["weight_kg"] is not None for s in sets) or (ex.get("kind") or "weight_reps") == "weight_reps"})
        return out

    def view(self, template_id: str = "", day: str = "") -> dict:
        """The page: the workouts to choose from, the likely one first, with the numbers of the last time."""
        nxt = self.h.next_workout()
        templates = [t for t in self.h.templates()]
        chosen = next((t for t in templates if t["id"] == template_id), None) or next(
            (t for t in templates if t["id"] == (nxt.get("template") or {}).get("id")), None) or (templates[0] if templates else None)
        if chosen:
            templates.sort(key=lambda t: t["id"] != (nxt.get("template") or {}).get("id"))
        today = self.h.today()
        done = [{"id": s["id"], "name": s.get("name") or tr("Training"), "at": s.get("ended_at")} for s in self.h.data().sessions
                if local_date(s.get("started_at"), self.h.tz) == today]
        return {"workouts": [{"id": t["id"], "name": t["name"], "exercises": self.last_sets(t)} for t in templates],
                "activities": [{"id": k, "name": activity_label(k)} for k in ACTIVITIES if k != "other"],
                "chosen": chosen["id"] if chosen else None, "name": chosen["name"] if chosen else "",
                "minutes": adapt_engine.estimate_minutes(self.h._plan_from_template(chosen, suggest=False)) if chosen else None,
                "exercises": self.last_sets(chosen) if chosen else [], "done_today": done, "units": self.h.cfg("units", "kg"),
                "date": day or today.isoformat(), "updated_at": now_iso()}

    # ── what changed, in his words ──────────────────────────────────────────
    def changes(self, text: str, rows: list[dict]) -> list[str]:
        """«bench 62.5, rows 4x10, the rest the same» on ``rows``, in place. A lone number is the weight of an exercise with a
        weight, the reps of the others. Returns what was not understood; words without numbers are «the same»."""
        exs = {e["id"]: e for e in self.h.store.items("exercise")}
        mine = [exs.get(r["exercise_id"]) or {"id": r["exercise_id"], "name": r["name"]} for r in rows]
        unknown = []
        for part in re.split(r"[;\n]+|,\s+|,(?=\D)", str(text or "")):
            m = _PART.match(part.strip())
            if not m:
                continue
            said = m["name"].strip(" :-")
            ex = self._called(said, mine) if said else (mine[0] if len(mine) == 1 else None)
            row = next((r for r in rows if ex and r["exercise_id"] == ex["id"]), None)
            if not row or not self._change(row, m["what"].strip()):
                unknown.append(part.strip())
        return unknown

    def _called(self, said: str, mine: list[dict]) -> dict | None:
        """The exercise meant by «bench at»: the last words may belong to the sentence."""
        parts = said.split()
        for n in range(len(parts), 0, -1):
            ex = self.h._find_exercise(" ".join(parts[:n]), mine)
            if ex:
                return ex
        return None

    def _change(self, row: dict, what: str) -> bool:
        what = re.sub(r" ?(kg|lb)\b", "", " ".join(what.lower().split())).strip()
        sets = _SETS.match(what)
        load = re.match(r"^(\+?)(\d{1,4}(?:[.,]\d{1,2})?)(?: ?[x×*] ?(\d{1,3}))?$", what)
        if sets and int(sets["sets"]) <= 10:
            first = row["sets"][0] if row["sets"] else {"weight_kg": None, "duration_s": None}
            row["sets"] = [{**first, "reps": int(sets["reps"])} for _ in range(int(sets["sets"]))]
            return True
        if not load:
            return False
        value, reps = typed_number(load[2]), load[3]
        row["sets"] = row["sets"] or [{"weight_kg": None, "reps": None, "duration_s": None}]
        if row["loaded"] or reps:
            for s in row["sets"]:
                kg = value * 0.45359237 if self.h.cfg("units", "kg") == "lb" else value
                s["weight_kg"] = round((s["weight_kg"] or 0) + kg if load[1] else kg, 2)
                s["reps"] = int(reps) if reps else s["reps"]
        else:
            for s in row["sets"]:
                s["reps"] = int(value)
        return True

    # ── save ────────────────────────────────────────────────────────────────
    def _when(self, at: str, day: str) -> datetime:
        now = datetime.now(self.h.tz)
        when = parse_dt(at) if at else None
        if when:
            return min(when.astimezone(self.h.tz), now)
        if day and domain.day(day) != now.date().isoformat():
            d = date.fromisoformat(domain.day(day))
            if d > now.date():
                raise domain.Invalid(tr("that day has not come yet"))
            return datetime(d.year, d.month, d.day, 18, 0, tzinfo=self.h.tz)
        return now

    def save(self, body: dict) -> dict:
        """One workout done. ``id`` (from the device), ``template_id`` or ``kind``, ``changes`` (words) or ``exercises`` (rows of
        ``view`` changed by hand), ``effort`` easy · right · hard, ``minutes``, ``km``, ``at`` or ``date``."""
        when = self._when(str(body.get("at") or ""), str(body.get("date") or ""))
        kind = str(body.get("kind") or "")
        if kind and kind in ACTIVITIES:
            return self._activity(kind, body, when)
        t = self.h.get("template", str(body.get("template_id") or "")) if body.get("template_id") else None
        if not t:
            raise domain.Invalid(tr("Which workout did you do?"))
        sid = domain._str(body.get("id"), 80) or domain.new_id()
        if self.h.store.data("session", sid):            # sent twice by a phone that was offline
            return {**self.outcome(sid), "already": True}
        rows = self.last_sets(t)
        by_hand = {r.get("exercise_id"): r for r in body.get("exercises") or [] if isinstance(r, dict)}
        for r in rows:
            sets = (by_hand.get(r["exercise_id"]) or {}).get("sets")
            if isinstance(sets, list):
                r["sets"] = [{**{k: s.get(k) for k in ("weight_kg", "reps", "duration_s")}, **_how(s)} for s in sets if isinstance(s, dict)]
        unknown = self.changes(str(body.get("changes") or ""), rows)
        plan = self.h._plan_from_template(t, suggest=False)
        minutes = domain._num(body.get("minutes"), lo=1, hi=600, integer=True) or adapt_engine.estimate_minutes(plan) or 60
        start = max(when - timedelta(minutes=minutes), when.replace(hour=0, minute=0, second=0, microsecond=0)).astimezone(timezone.utc)
        prog = self.h.active_program()
        session = domain.normalize("session", {
            "name": t["name"], "status": "done", "started_at": start.isoformat(), "ended_at": when.astimezone(timezone.utc).isoformat(),
            "template_id": t["id"], "source": "quick", "exercises": plan, "perceived_effort": EFFORT.get(str(body.get("effort") or "")),
            "notes": domain._str(body.get("note"), 500),
            "program_id": prog["id"] if prog and any(d["template_id"] == t["id"] for d in prog["days"]) else None})
        out = [{"kind": "session", "id": sid, "data": session, **domain.index_columns("session", session)}]
        for se, r in zip(plan, rows):
            for pos, s in enumerate(r["sets"]):
                st = domain.logged_set({"session_id": sid, "session_exercise_id": se["id"], "exercise_id": se["exercise_id"], **s,
                                        "position": pos, "completed": True, "completed_at": start.isoformat(), "session_at": start.isoformat()})
                out.append({"kind": "set", "id": domain.new_id(), "data": st, **domain.index_columns("set", st)})
        self.h.store.write(out)
        self.h._emit("done", at=when.isoformat())
        return {**self.outcome(sid), "unknown": unknown}

    def sets_done(self, text: str, day: str) -> dict:
        """Exercises done on a day, without a plan («yesterday bench 60x8x4»): a finished workout of that day. Told in more
        than one message they end in the same one."""
        when = self._when("", day)
        found, unknown = self.h.read_sets(text)
        if not found:
            return {"saved": False, "logged": 0, "unknown": unknown, "session_id": None}
        mine = next((s for s in self.h.store.items("session") if s.get("source") == "quick" and not s.get("template_id")
                     and local_date(s.get("started_at"), self.h.tz) == when.date()), None)
        if not mine:
            start = max(when - timedelta(hours=1), when.replace(hour=0, minute=0, second=0, microsecond=0)).astimezone(timezone.utc)
            mine = self.h.save("session", {"name": tr("Training"), "status": "done", "source": "quick", "started_at": start.isoformat(),
                                           "ended_at": when.astimezone(timezone.utc).isoformat(), "exercises": []})
        for one in found:
            self.h.log_set(mine["id"], {**one, "completed_at": mine["started_at"]})
        self.h._emit("done", at=when.isoformat())
        return {"saved": True, "logged": len(found), "unknown": unknown, "session_id": mine["id"], "date": when.date().isoformat(),
                "sets_now": self.h.sets_now(mine["id"])}

    def _activity(self, kind: str, body: dict, when: datetime) -> dict:
        aid = domain._str(body.get("id"), 80)
        old = next((a for a in self.h.store.items("activity") if aid and a.get("ext") == f"app:{aid}"), None)
        if old:
            return {"saved": True, "already": True, "kind": kind, "id": old["id"], "name": activity_label(kind)}
        got = self.a.log(kind, when.date().isoformat(), domain._num(body.get("minutes"), lo=1, hi=1440, integer=True),
                         domain._num(body.get("km"), lo=0, hi=1000), domain._str(body.get("note"), 300), ext=f"app:{aid}" if aid else "",
                         at=when.isoformat(), hr_avg=body.get("hr_avg"), hr_max=body.get("hr_max"))
        return {"saved": True, "kind": kind, "id": got.get("id") or "", "name": activity_label(kind)}

    def outcome(self, sid: str) -> dict:
        """What to say after it: records, and what I would do next time."""
        s = self.h.get("session", sid)
        data = self.h.data()
        prs = [p for p in records.session_prs(data, s, self.h.formula()) if not p["first"]]
        t = self.h.store.data("template", s.get("template_id") or "")
        steps = []
        for it in (t or {}).get("items") or []:
            ex = data.exercises.get(it["exercise_id"])
            if ex:
                sug = progression.suggest(data, it, ex, formula=self.h.formula(), increments=self.h.increments(),
                                          feedback=self.h.store.items("feedback"))
                if sug["action"] == "increase" and s.get("perceived_effort") != EFFORT["hard"]:
                    top = next((x.get("weight_kg") for x in sug["sets"] if x.get("type") != WARMUP), None)
                    steps.append({"name": ex.get("name"), "weight_kg": top})
        best: dict[str, dict] = {}
        for p in prs:                                    # one line per exercise: its heaviest news
            best.setdefault(p["exercise_id"], p)
        return {"saved": True, "id": sid, "name": s.get("name"), "effort": next((k for k, v in EFFORT.items() if v == s.get("perceived_effort")), ""),
                "records": [{"name": p["exercise"], "label": p["label"], "value": p["value"]} for p in best.values()][:3], "next": steps[:3],
                "text": self.words(list(best.values()), steps, s.get("perceived_effort"))}

    def words(self, prs: list[dict], steps: list[dict], effort: int | None) -> str:
        kg = progression.fmt_kg
        said = [tr("New record: {0}, {1}.", prs[0]["exercise"], kg(prs[0]["value"]))] if prs else [tr("Saved.")]
        if effort == EFFORT["hard"]:
            said.append(tr("It was hard: next time I keep these weights."))
        elif steps:
            said.append(tr("Next time try {0} with {1} kg.", steps[0]["name"], kg(steps[0]["weight_kg"])))
        elif effort:
            said.append(tr("Next time I keep these weights."))
        return " ".join(said)

    def effort(self, sid: str, value: str) -> dict:
        if value not in EFFORT:
            raise domain.Invalid(tr("Easy, right or hard?"))
        self.h.update_session(sid, {"perceived_effort": EFFORT[value]})
        return self.outcome(sid)

    def undo(self, sid: str) -> dict:
        if self.h.store.data("activity", sid):
            return self.a.unlog(sid)
        out = self.h.delete("session", sid)
        return out

    # ── the plan of the gym's app, from a screenshot ────────────────────────
    def read_plan(self, upload: dict) -> dict:
        """What the picture says: ``{name, exercises: [{name, exercise_id, sets, reps, weight_kg}]}``; nothing is saved."""
        raw, mime = photos.process(photos.decode(upload, 15)[0])["medium"]
        prompt = ("Workout plan on the screen of a gym app or on paper. Copy it. Reply ONLY JSON: {\"name\": title of the workout, "
                  "\"exercises\": [{\"name\": as written, \"sets\": number, \"reps\": number, \"weight_kg\": number}]}. Leave out what is not written.")
        out = self.hub.ok("oracle", "POST", "api/llm/chat", timeout=90, body={
            "use_case": PLAN_PHOTO_USE, "temperature": 0, "max_tokens": 1500, "messages": [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(raw).decode()}"}}]}]}) or {}
        text = (out.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        if isinstance(text, list):
            text = " ".join(str(x.get("text", "")) for x in text if isinstance(x, dict))
        found = re.search(r"\{.*\}", str(text), re.S)
        try:
            got = json.loads(found.group(0)) if found else {}
        except ValueError:
            got = {}
        return self.understood(got)

    def understood(self, got: Any) -> dict:
        exs, rows = self.h.store.items("exercise"), []
        listed = got.get("exercises") if isinstance(got, dict) else None
        for e in listed if isinstance(listed, list) else []:
            name = str((e or {}).get("name") or "").strip()[:80] if isinstance(e, dict) else ""
            if not name:
                continue
            known = self.h._find_exercise(name, exs)
            num = lambda k, top: next((n for n in [typed_number(str(e.get(k) or ""))] if n and 0 < n <= top), None)   # noqa: E731,B023
            rows.append({"name": known["name"] if known else name, "exercise_id": known["id"] if known else None,
                         "sets": int(num("sets", 20) or 3), "reps": int(num("reps", 100) or 10), "weight_kg": num("weight_kg", 1000)})
        name = str(got.get("name") or "").strip()[:60] if isinstance(got, dict) else ""
        return {"name": name or tr("Gym plan"), "exercises": rows}

    def save_plan(self, body: dict) -> dict:
        """The plan he looked at and kept: exercises that are not in the catalogue yet are added to it."""
        rows = [r for r in body.get("exercises") or [] if isinstance(r, dict) and str(r.get("name") or "").strip()]
        if not rows:
            raise domain.Invalid(tr("I found no exercise in it"))
        items = []
        for r in rows:
            eid = r.get("exercise_id") if self.h.store.data("exercise", str(r.get("exercise_id") or "")) else None
            eid = eid or self.h.save("exercise", {"name": str(r["name"]).strip()[:80]})["id"]
            reps = domain._num(r.get("reps"), lo=1, hi=100, integer=True) or 10
            items.append({"exercise_id": eid, "sets": [{"type": "normal", "reps_min": reps, "reps_max": reps,
                                                        "weight_kg": domain._num(r.get("weight_kg"), lo=0, hi=1000)}
                                                       for _ in range(domain._num(r.get("sets"), lo=1, hi=20, integer=True) or 3)]})
        return self.h.save_template({"name": domain._str(body.get("name"), 60) or tr("Gym plan"), "favorite": True, "items": items})

    # ── the owner's day ─────────────────────────────────────────────────────
    def _done_on(self, day: date) -> list[dict]:
        """Workouts and activities really done that day, in order."""
        rows = [{"id": s["id"], "name": s.get("name") or tr("Training"), "at": s.get("ended_at") or s.get("started_at") or "", "icon": "dumbbell"}
                for s in self.h.data().sessions if local_date(s.get("started_at"), self.h.tz) == day]
        rows += [{"id": a["id"], "name": activity_label(a["kind"]), "at": a.get("at") or "", "icon": "run"} for a in self.a.logs(day, day)]
        return sorted(rows, key=lambda r: r["at"])

    def steps(self, day: date) -> list[dict]:
        self.h.store.refresh()
        done = self._done_on(day)
        out = [step(f"done:{r['id']}", r["name"], icon=r["icon"], page="training", at=r["at"], slot="evening", rank=40, state="done",
                    undo=call("DELETE", f"{self.api}/done/{r['id']}")) for r in done]
        nxt = self.h.next_workout(day)
        t = nxt.get("template")
        if day >= self.h.today() and t and not done and not nxt.get("skipped") and not nxt.get("rest_day"):
            minutes = nxt.get("estimated_minutes")
            slot = str(self.h.cfg("coach.time_of_day", "evening"))
            out.append(step("workout", tr("Train, if you like") if nxt.get("advised") else tr("Training"), detail=t["name"] + (tr(", about {0} minutes", minutes) if minutes else ""), icon="dumbbell",
                            page="done", slot=slot if slot in ("morning", "midday", "afternoon", "evening") else "any", rank=40,
                            need="workout", label=tr("I trained"), skip=call("POST", f"{self.api}/days/skip", {"date": day.isoformat()},
                                      back=call("DELETE", f"{self.api}/days/skip?date={day.isoformat()}"))))
        for p in self.a.plans():
            for s in p.get("slots") or []:
                if p.get("status") == "confirmed" and s.get("status") == "planned" and s["start"][:10] == day.isoformat():
                    base = f"{self.api}/activities/{p['id']}/slots/{s['id']}"
                    out.append(step(f"slot:{s['id']}", activity_label(p["kind"]), detail=p.get("place") or "", icon="run", page="training",
                                    at=s["start"], slot="any", rank=40, do=call("POST", f"{base}/done"), skip=call("POST", f"{base}/missed")))
        return out

    def tile(self) -> dict:
        """The workouts of this week as dots, on the goal or on the fixed days."""
        self.h.store.refresh()
        w = self.h.week_view()
        acts = sum(1 for d in w["days"] for _ in self.a.logs(date.fromisoformat(d["date"]), date.fromisoformat(d["date"])))
        done = w["done"] + acts
        goal = w.get("goal") or {}
        of = int(goal.get("times") or 0) if goal.get("per") == "week" else w["done"] + w["left"]
        today = next((d for d in w["days"] if d["date"] == w["today"]), {})
        return tiles.tile(tr("this week"), value=str(done), figure=tiles.dots(done, of) if of or done else None,
                          done=today.get("status") == "done" or bool(self.a.logs(self.h.today(), self.h.today())))
