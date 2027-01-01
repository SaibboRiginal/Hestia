"""What to train today, for who has no fixed plan (docs/work/2027-01-01-day-food-training §3.7): he trains when he feels like it, his
workouts are a list he picks from. From the last days: a muscle worked hard less than two days ago rests, what loads one of his limits
waits, and the workout whose muscles have been still the longest comes first. Pure rules, no model; each answer says why.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from hestia_common.i18n import t as tr, weekday_name

from . import records
from .adapt import muscle_key
from .catalog import MUSCLE_GROUPS, group_of

LOOK_BACK = 14
REST_DAYS = 2              # a group worked today or yesterday is still tired
WORKED = 3                 # hard sets from which a group counts as worked
IN_A_ROW = 4               # so many days of training one after the other: rest
LONG_RUN = {"minutes": 50, "km": 8}
GROUP_NAMES = {"chest": "Chest", "shoulders": "Shoulders", "arms": "Arms", "back": "alt::Back", "core": "Core", "legs": "Legs"}


def shares(template: dict, exercises: dict[str, dict]) -> dict[str, float]:
    """How much of a workout is for each group of muscles (0–1)."""
    out: dict[str, float] = defaultdict(float)
    for it in template.get("items") or []:
        n = sum(1 for s in it.get("sets") or [] if s.get("type") != "warmup")
        for g in {group_of(m) for m in (exercises.get(it["exercise_id"]) or {}).get("primary_muscles") or []} - {"", None}:
            out[g] += n
    total = sum(out.values())
    return {g: v / total for g, v in out.items()} if total else {}


def last_worked(data: records.Data, day: date, tz, runs: list[dict] = ()) -> tuple[dict[str, int], set[date]]:
    """Days since each group was worked hard, and the days he trained."""
    ago: dict[str, int] = {}
    days: set[date] = set()
    for s in data.sessions:
        d = records.local_date(s.get("started_at"), tz)
        if not d or not 0 <= (day - d).days <= LOOK_BACK:
            continue
        days.add(d)
        for g, n in records.group_sets(records.muscle_sets(data, [s])).items():
            if n >= WORKED:
                ago[g] = min(ago.get(g, LOOK_BACK + 1), (day - d).days)
    for r in runs:
        d = date.fromisoformat(str(r["date"])[:10])
        if 0 <= (day - d).days <= LOOK_BACK and (r.get("kind") in ("run", "bike")) and ((r.get("minutes") or 0) >= LONG_RUN["minutes"] or (r.get("km") or 0) >= LONG_RUN["km"]):
            ago["legs"] = min(ago.get("legs", LOOK_BACK + 1), (day - d).days)
            days.add(d)
    return ago, days


def _names(groups: list[str]) -> str:
    return ", ".join(tr(GROUP_NAMES[g]).lower() for g in groups)


def _when(n: int, day: date) -> str:
    return tr("today") if n == 0 else tr("yesterday") if n == 1 else tr("advice::on {0}", weekday_name((day - timedelta(days=n)).weekday()).lower()) if n < 7 else tr("{0} days ago", n)


def advise(templates: list[dict], data: records.Data, day: date, tz, *, exercises: dict[str, dict], avoid: Any = None, runs: list[dict] = (),
           wish: str = "") -> dict | None:
    """``{template, reason, rest, choices}``; ``wish`` = the muscles he wants today («legs»). None without workouts to choose from.
    ``avoid(exercise)`` says whether one of his limits is on it."""
    templates = [t for t in templates if t.get("items")]
    if not templates:
        return None
    ago, days = last_worked(data, day, tz, runs)
    done = {}
    for s in data.sessions:
        d = records.local_date(s.get("started_at"), tz)
        if d and d <= day and s.get("template_id"):
            done[s["template_id"]] = max(done.get(s["template_id"], date.min), d)
    want = muscle_key(wish)
    want = group_of(want) or want if want else ""
    rows = []
    for t in templates:
        part = shares(t, exercises)
        tired = [g for g, v in sorted(part.items(), key=lambda x: -x[1]) if ago.get(g, 99) < REST_DAYS and v >= .2]
        load = sum(part[g] for g in part if ago.get(g, 99) < REST_DAYS)
        hurt = sum(1 for it in t["items"] if avoid and avoid(exercises.get(it["exercise_id"]) or {})) / len(t["items"])
        since = (day - done[t["id"]]).days if t["id"] in done else None
        still = sum(v * min(ago.get(g, LOOK_BACK), LOOK_BACK) for g, v in part.items()) if part else LOOK_BACK / 2
        main = [g for g, v in sorted(part.items(), key=lambda x: -x[1]) if v >= .25][:2]
        if tired:
            why = tr("{0}: worked {1}, they still rest.", _names(tired).capitalize(), _when(min(ago[g] for g in tired), day))
        elif hurt > .5:
            why = tr("It loads what you told me to avoid.")
        elif main and all(g in ago for g in main):
            why = tr("{0}: still since {1}.", _names(main).capitalize(), _when(min(ago[g] for g in main), day)) if min(ago[g] for g in main) < 7 \
                else tr("{0}: still for {1} days.", _names(main).capitalize(), min(ago[g] for g in main))
        elif main and ago:
            why = tr("{0}: not worked in the last two weeks.", _names(main).capitalize())
        else:
            why = tr("The plan you haven't done for the longest time.") if since else tr("Not done yet.")
        rows.append({"template": t, "ok": load < .34 and hurt <= .5, "why": why, "tired": bool(tired), "wish": part.get(want, 0) if want in MUSCLE_GROUPS else 0,
                     "score": still - 30 * load - 20 * hurt + min(since if since is not None else LOOK_BACK, LOOK_BACK) / 2 + (1 if t.get("favorite") else 0)})
    rows.sort(key=lambda r: (-round(r["wish"], 2), not r["ok"], -r["score"], r["template"]["name"]))
    best, row_of_days = rows[0], 0
    while day - timedelta(days=row_of_days + 1) in days:
        row_of_days += 1
    rest = False
    reason = best["why"]
    if not want and day in days:
        rest, reason = True, tr("You already trained today.")
    elif not want and row_of_days >= IN_A_ROW:
        rest, reason = True, tr("You trained {0} days in a row: today rest, or something light.", row_of_days)
    elif not want and not best["ok"]:
        rest, reason = True, tr("Everything you have was worked in these two days: today rest, or something light.") if any(r["tired"] for r in rows) else tr("All your workouts load what you told me to avoid: choose another one, or I change the exercises with you.")
    return {"template": best["template"], "reason": reason, "rest": rest,
            "choices": [{"id": r["template"]["id"], "name": r["template"]["name"], "why": r["why"], "ok": r["ok"]} for r in rows[:6]]}
