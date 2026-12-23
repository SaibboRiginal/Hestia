"""Hercules: engines (e1RM, progression, adaptation, goals, import) and the service over a fake Archive store.

Markers: unit
"""
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

_ROOT = Path(__file__).parents[1]
for _p in (str(_ROOT), str(_ROOT.parent / "Hestia-Shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from app.core import adapt, catalog, domain, goals, importer, progression, records
from app.core.service import Conflict, Hercules
from app.core.store import Store, StoreUnavailable, parse_dt

pytestmark = pytest.mark.unit


class FakeArchive:
    """In-memory /api/hercules-store with the same LWW + seq semantics as Archive."""

    def __init__(self):
        self.rows, self.seq, self.down = {}, 0, False

    def ok(self, service, method, path, *, body=None, query=None, timeout=8):
        assert service == "archive" and path == "api/hercules-store/records"
        if self.down:
            raise OSError("archive down")
        if method == "PUT":
            applied, stale = [], []
            for r in body["rows"]:
                key = (r["kind"], r["id"])
                old = self.rows.get(key)
                if old and parse_dt(old["updated_at"]) > parse_dt(r["updated_at"]):
                    stale.append(old)
                    continue
                self.seq += 1
                self.rows[key] = {**r, "seq": self.seq}
                applied.append({"kind": r["kind"], "id": r["id"], "seq": self.seq})
            return {"applied": applied, "stale": stale, "cursor": self.seq}
        since = int((query or {}).get("since_seq") or 0)
        rows = sorted((r for r in self.rows.values() if r["seq"] > since), key=lambda r: r["seq"])
        return {"rows": rows, "cursor": self.seq}


@pytest.fixture
def hc():
    store = Store(FakeArchive(), min_refresh_seconds=0)
    h = Hercules(store, lambda key: None, tz_name="Europe/Rome")
    h.ensure_catalog()
    return h


def _ex(h, slug):
    return h.store.data("exercise", catalog.exercise_id(slug))


def _template(h):
    bench, squat = _ex(h, "bench_press"), _ex(h, "back_squat")
    return h.save_template({"name": "Push A", "favorite": True, "items": [
        {"exercise_id": bench["id"], "sets": [{"reps_min": 6, "reps_max": 8, "weight_kg": 80}] * 3},
        {"exercise_id": squat["id"], "progression": "linear", "sets": [{"reps_min": 5, "reps_max": 5, "weight_kg": 100}] * 3},
    ]})


# ── engines ─────────────────────────────────────────────────────────────────
def test_e1rm_formulas():
    assert records.e1rm(100, 1) == 100
    assert round(records.e1rm(80, 8), 2) == 101.33
    assert records.e1rm(100, 5, "brzycki") == pytest.approx(112.5, rel=1e-3)
    assert records.e1rm(None, 5) is None


def test_plates_and_rounding():
    assert progression.round_to(81.3, 2.5) in (80.0, 82.5)
    p = progression.plates(100, 20, [25, 20, 15, 10, 5, 2.5, 1.25])
    assert p and isinstance(p, dict)


def test_catalog_ids_are_stable_and_unique():
    seed = catalog.seed()
    assert len(seed) >= 100
    assert len({e["id"] for e in seed}) == len(seed)
    assert catalog.exercise_id("bench_press") == catalog.exercise_id("bench_press")


def test_domain_rejects_set_without_session():
    with pytest.raises(domain.Invalid):
        domain.normalize("set", {"reps": 5})


# ── service ─────────────────────────────────────────────────────────────────
def test_catalog_seed_is_idempotent(hc):
    assert hc.ensure_catalog() == 0
    names = [e["name"] for e in hc.exercises(q="panca")[:3]]
    assert any("Bench" in n for n in names)


def test_live_session_prs_and_double_progression(hc):
    t = _template(hc)
    s = hc.start_session(t["id"])
    with pytest.raises(Conflict):
        hc.start_session(t["id"])
    block = s["blocks"][0]
    for _ in range(3):
        hc.log_set(s["id"], {"session_exercise_id": block["id"], "weight_kg": 80, "reps": 8})
    hc.log_sets_text(s["id"], "squat 100x5x3")
    done = hc.finish_session(s["id"])
    assert done["prs"] == [] or all(p.get("first") for p in done["prs"])
    detail = hc.template_detail(t["id"])
    sug = {it["exercise_id"]: it["suggestion"] for it in detail["items"]}
    bench_sets = sug[catalog.exercise_id("bench_press")]["sets"]
    assert bench_sets[0]["weight_kg"] == 82.5            # top of the range on every set → +2.5 kg
    assert sug[catalog.exercise_id("back_squat")]["sets"][0]["weight_kg"] == 102.5


def test_bodyweight_exercise_never_suggests_the_bodyweight_as_load(hc):
    """Bench run 2026-10-19: an inverted row (bodyweight) got «67,5 kg» planned — the bodyweight-based load."""
    row = _ex(hc, "inverted_row")
    hc.log_measurement("bodyweight", 78)
    t = hc.save_template({"name": "Corpo", "items": [
        {"exercise_id": row["id"], "sets": [{"reps_min": 8, "reps_max": 12}] * 2}]})
    s = hc.start_session(t["id"])
    for _ in range(2):
        hc.log_set(s["id"], {"session_exercise_id": s["blocks"][0]["id"], "reps": 12})
    hc.finish_session(s["id"])
    sug = hc.template_detail(t["id"])["items"][0]["suggestion"]
    assert sug["sets"][0]["weight_kg"] is None           # no load to type on a bodyweight exercise
    assert sug["action"] == "reps"


def test_adaptation_for_pain_removes_pressing(hc):
    t = _template(hc)
    a = hc.adapt_today({"energy": 2, "time_minutes": 30, "pain_areas": ["spalla"]}, template_id=t["id"])
    names = [e.get("exercise_id") for e in a["exercises"] if not e.get("skipped")]
    assert catalog.exercise_id("bench_press") not in names
    assert a["minutes_after"] <= a["minutes_before"]
    assert a["warnings"] or a["trace"]


def test_the_latest_adaptation_is_applied_without_its_id(hc):
    """Bench 2026-12-22: «Apply adaptation» from the Telegram menu asked for a code nobody has."""
    with pytest.raises(Exception, match="allenamento adattato"):
        hc.apply_adaptation("")
    t = _template(hc)
    a = hc.adapt_today({"energy": 2, "time_minutes": 30}, template_id=t["id"])
    assert hc.apply_adaptation("")["id"] == hc.store.data("adaptation", a["adaptation_id"])["session_id"]


def test_quick_done_and_goal_progress(hc):
    t = _template(hc)
    hc.save("goal", {"times": 3, "per": "week", "scope": "any"})
    out = hc.quick_done(t["id"])
    assert out
    g = hc.goals()[0]
    assert g["progress"]["done"] == 1 and g["progress"]["remaining"] == 2


def test_sync_is_idempotent_and_last_write_wins(hc):
    sid = domain.new_id()
    now = datetime.now(timezone.utc)
    op = {"op_id": "o1", "kind": "measurement", "id": sid, "action": "upsert",
          "fields": {"kind": "bodyweight", "value": 80, "taken_at": now.isoformat()},
          "updated_at": now.isoformat(), "device_id": "phone"}
    first = hc.sync("phone", 0, [op])
    assert "o1" in first["applied"]
    again = hc.sync("phone", first["cursor"], [op])
    assert "o1" in again["applied"] and not again["rejected"]
    old = {**op, "op_id": "o2", "fields": {**op["fields"], "value": 70},
           "updated_at": (now - timedelta(hours=1)).isoformat()}
    late = hc.sync("tablet", 0, [old])
    assert hc.store.data("measurement", sid)["value"] == 80
    assert late["stale"] or "o2" in late["applied"]
    bad = hc.sync("phone", 0, [{"op_id": "o3", "kind": "nope", "id": "x", "action": "upsert", "fields": {}}])
    assert bad["rejected"]


def test_store_unavailable_keeps_mirror(hc):
    hc.store.hub.down = True
    assert hc.store.refresh(force=True) is False
    assert hc.exercises(q="squat")
    with pytest.raises(StoreUnavailable):
        hc.log_measurement("bodyweight", 80)


def test_strong_import_is_idempotent(hc):
    csv = ("Date,Workout Name,Duration,Exercise Name,Set Order,Weight,Reps,Distance,Seconds,Notes,Workout Notes,RPE\n"
           "2026-09-01 18:00:00,Push,1h 0m,Bench Press (Barbell),1,80,8,0,0,,,\n"
           "2026-09-01 18:00:00,Push,1h 0m,Bench Press (Barbell),2,80,7,0,0,,,\n")
    pv = hc.import_preview(csv)
    assert pv["format"] == "strong" and pv["workouts"] == 1 and pv["sets"] == 2
    first = hc.import_commit(csv, {})
    second = hc.import_commit(csv, {})
    assert len(hc.store.items("session")) == 1
    assert first and second


def test_reminder_off_by_default(hc):
    assert hc.reminder_decision()["send"] is False


def test_reminder_once_a_day():
    cfg = {"hercules.reminder.enabled": True, "hercules.reminder.max_per_week": 3}
    h = Hercules(Store(FakeArchive(), min_refresh_seconds=0), cfg.get, tz_name="Europe/Rome")
    h.save("goal", {"times": 5, "per": "week"})
    if h.reminder_decision().get("why") == "on_track":
        pytest.skip("goal not behind on this weekday")
    assert h.reminder_decision()["send"] is True
    h.mark_reminder_sent()
    assert h.reminder_decision()["why"] == "sent_today"


# ── daily recap piece (docs/work/2026-10-20-daily-recap) ─────────────
def test_recap_lists_today_session_and_tomorrow_plan(hc):
    t = _template(hc)
    s = hc.start_session(t["id"])
    hc.log_set(s["id"], {"session_exercise_id": s["blocks"][0]["id"], "weight_kg": 80, "reps": 8})
    hc.finish_session(s["id"])
    today = hc.today()
    tomorrow = today + timedelta(days=1)
    hc.save("program", {"name": "Settimana", "mode": "weekly", "active": True,
                        "days": [{"weekday": tomorrow.weekday(), "template_id": t["id"]}]})
    facts = hc.recap(today, tomorrow)
    assert facts["done"] and facts["done"][0]["text"].startswith("Push A: ")
    assert facts["next"] and facts["next"][0]["text"].startswith("Push A")
    assert facts["missed"] == []


def test_recap_planned_day_without_session_is_missed(hc):
    t = _template(hc)
    today = hc.today()
    hc.save("program", {"name": "Settimana", "mode": "weekly", "active": True,
                        "days": [{"weekday": today.weekday(), "template_id": t["id"]}]})
    facts = hc.recap(today, today + timedelta(days=1))
    assert facts["done"] == [] and "non fatto" in facts["missed"][0]["text"]
    hc.skip_day(today.isoformat())
    assert hc.recap(today, today + timedelta(days=1))["missed"][0]["text"] == "Allenamento saltato"


def test_recap_quiet_day_is_empty(hc):
    today = hc.today()
    facts = hc.recap(today, today + timedelta(days=1))
    assert facts == {"done": [], "missed": [], "next": [], "note": ""}


# ── weekly plan coach (SPEC docs/work/2026-10-20-coach-of-every-kind §7.1) ──────
def test_coach_needs_follow_the_goal_and_report_done(hc):
    from hestia_common.coach import validate_need
    from app.core.coach import HerculesCoach
    events = []
    hc.on_event = lambda e, d: events.append(e)
    coach = HerculesCoach(hc)
    today = hc.today()
    assert coach.needs(today, today + timedelta(days=7))["needs"] == []       # no goal, no program: nothing to plan
    t = _template(hc)
    hc.save("goal", {"times": 3, "per": "week", "scope": "any"})
    assert events[-1] == "changed"
    n = [validate_need(x) for x in coach.needs(today, today + timedelta(days=7))["needs"]]
    assert n[0]["id"] == "workout" and n[0]["kind"] == "block" and n[0]["minutes"] >= n[0]["min_minutes"]
    remaining = n[0]["count"]
    hc.quick_done(t["id"])
    assert events[-1] == "done"
    left = coach.needs(today, today + timedelta(days=7))["needs"]
    assert (left[0]["count"] if left else 0) == max(0, remaining - 1)


def test_coach_weekly_program_needs_and_short_fit(hc):
    from app.core.coach import HerculesCoach
    coach = HerculesCoach(hc)
    t = _template(hc)
    today = hc.today()
    hc.save("program", {"name": "Settimana", "active": True, "mode": "weekly",
                        "days": [{"weekday": (today.weekday() + 1) % 7, "template_id": t["id"]}]})
    needs = coach.needs(today, today + timedelta(days=7))["needs"]
    assert len(needs) == 1 and needs[0]["days"] == [(today.weekday() + 1) % 7] and needs[0]["title"] == "Push A"
    fit = coach.fit(needs[0]["id"], today + timedelta(days=1), 15)
    assert fit["ok"] and fit["minutes"] <= 15 and "corto" in fit["title"]
    coach.on_placed("w", [{"need_id": needs[0]["id"], "key": "k", "status": "planned",
                           "start_at": datetime.combine(today + timedelta(days=1), datetime.min.time()).replace(hour=18).isoformat()}])
    assert coach.next_planned()["label"].startswith("domani")
    review = coach.review(today - timedelta(days=7), today)
    assert review["done"] == 0


# ── the week page (docs/work/2026-12-22-pages-redesign §3.10) ─────────────────
def _program(hc, days):
    """A weekly program on the given offsets from today: {offset: template name}."""
    today = hc.today()
    ids = {}
    for name in dict.fromkeys(days.values()):
        ids[name] = hc.save_template({"name": name, "items": [{"exercise_id": _ex(hc, "bench_press")["id"], "sets": [{"reps_min": 6, "reps_max": 8, "weight_kg": 60}] * 3}]})["id"]
    hc.save("program", {"name": "P", "mode": "weekly", "active": True,
                        "days": [{"weekday": (today + timedelta(days=o)).weekday(), "template_id": ids[n]} for o, n in days.items()]})
    return ids


def _view(hc, offset=0):
    d = hc.today() + timedelta(days=offset)
    return next(x for x in hc.week_view(d)["days"] if x["date"] == d.isoformat())


def test_moving_onto_a_busy_day_swaps_and_loses_nothing(hc):
    _program(hc, {0: "Push", 1: "Pull"})
    day = hc.today()
    out = hc.postpone((day + timedelta(days=1)).isoformat())
    assert out["swapped_with"] == "Pull"
    assert (_view(hc)["name"], _view(hc, 1)["name"]) == ("Pull", "Push")
    hc.postpone(day.isoformat(), (day + timedelta(days=1)).isoformat())          # and back
    assert (_view(hc)["name"], _view(hc, 1)["name"]) == ("Push", "Pull")


def test_moving_to_a_free_day_is_the_next_workout(hc):
    _program(hc, {0: "Push", 3: "Pull"})
    hc.postpone((hc.today() + timedelta(days=1)).isoformat())
    assert _view(hc)["status"] == "rest" and _view(hc, 1)["name"] == "Push"
    nxt = hc.next_workout()
    assert nxt["template"]["name"] == "Push" and nxt["rest_day"] and nxt["planned_date"] == (hc.today() + timedelta(days=1)).isoformat()
    with pytest.raises(Conflict):
        hc.postpone(hc.today().isoformat(), hc.today().isoformat())


def test_moving_without_a_program_too(hc):
    _template(hc)
    hc.postpone((hc.today() + timedelta(days=2)).isoformat())
    nxt = hc.next_workout()
    assert nxt["rest_day"] and nxt["planned_date"] == (hc.today() + timedelta(days=2)).isoformat()


def test_week_view_statuses(hc):
    ids = _program(hc, {0: "Push"})
    assert _view(hc)["status"] == "planned" and _view(hc)["minutes"]
    hc.skip_day()
    assert _view(hc)["status"] == "skipped"
    hc.unskip_day()
    hc.quick_done(ids["Push"])
    assert _view(hc)["status"] == "done" and _view(hc)["sessions"][0]["name"] == "Push"
    w = hc.week_view()
    assert len(w["days"]) == 7 and w["done"] == 1 and w["fixed"]


def test_loads_show_first_to_last_session(hc):
    t = _template(hc)
    now = datetime.now(timezone.utc)
    for weeks, weight in ((2, 70), (1, 75), (0, 80)):
        s = hc.start_session(t["id"], started_at=(now - timedelta(weeks=weeks, minutes=5)).isoformat())
        hc.log_set(s["id"], {"session_exercise_id": s["blocks"][0]["id"], "weight_kg": weight, "reps": 8})
        hc.finish_session(s["id"])
    row = hc.week_view()["loads"][0]
    assert row["points"] == [70, 75, 80] and row["gain"] == 10 and row["exercise_id"] == catalog.exercise_id("bench_press")


def test_the_suggested_repetitions_survive_saving(hc):
    """They were dropped at save: after +2.5 kg the live page asked for the top of the range again."""
    t = _template(hc)
    s = hc.start_session(t["id"])
    for _ in range(3):
        hc.log_set(s["id"], {"session_exercise_id": s["blocks"][0]["id"], "weight_kg": 80, "reps": 8})
    hc.finish_session(s["id"])
    planned = hc.start_session(t["id"])["exercises"][0]["planned"][0]
    assert planned["weight_kg"] == 82.5 and planned["reps_target"] == 6


def test_exercise_names_and_sets_written_by_hand(hc):
    """The words read without patterns that slow down on long text (GitHub security notes 2026-12-23)."""
    import time
    assert importer._split("Bench Press (Barbell)") == ("bench press", "barbell")
    assert importer._split("Row (old) (Cable)")[1] == "cable" and importer._split("Squat") == ("squat", None)
    s = hc.start_session(name="Training")
    out = hc.log_sets_text(s["id"], "squat  80 kgx8, 80x8x2@8.5; nothing")
    assert out["logged"] == 3 and out["unknown"] == ["nothing"]
    start = time.monotonic()
    importer._split("(" + " " * 60000)
    hc.log_sets_text(s["id"], "a" + " " * 60000 + "x; squat 8" + "\t" * 60000 + "x")
    assert time.monotonic() - start < 2


@pytest.mark.parametrize("text, sets", [
    ("82,5x8", [(82.5, 8)]),
    ("80x8,82,5x7,85x6", [(80, 8), (82.5, 7), (85, 6)]),
    ("80x8, 82,5x7, 77.5x6", [(80, 8), (82.5, 7), (77.5, 6)]),
    ("80x8,80x8", [(80, 8), (80, 8)]),
    ("100x5,5x5", [(100, 5), (5, 5)]),
    ("82,5 kg x 8", [(82.5, 8)]),
    ("80 x 8 82,5 x 6", [(80, 8), (82.5, 6)]),
    ("8, 7, 6", [(None, 8), (None, 7), (None, 6)]),
    ("8,7,6", [(None, 8), (None, 7), (None, 6)]),
    ("8, 20x5", [(None, 8), (20, 5)]),
    ("8,100x5", [(None, 8), (100, 5)]),
    ("82,5x5x2", [(82.5, 5), (82.5, 5)]),
])
def test_a_weight_with_the_comma_is_one_weight(hc, text, sets):
    out = hc.log_sets_text(hc.start_session(name="Training")["id"], f"squat {text}")
    assert out["unknown"] == []
    logged = [r for r in hc.store.items("set")]
    assert sorted((r.get("weight_kg") or 0, r["reps"]) for r in logged) == sorted((w or 0, n) for w, n in sets)


def test_the_effort_can_have_the_comma(hc):
    out = hc.log_sets_text(hc.start_session(name="Training")["id"], "squat 80x8@8,5, 80x8@8,82,5x6@9")
    assert out["logged"] == 3 and out["unknown"] == []
    assert sorted((r["weight_kg"], r["rpe"]) for r in hc.store.items("set")) == [(80, 8), (80, 8.5), (82.5, 9)]


def test_numbers_no_one_can_mean_are_told_back(hc):
    import time
    sid = hc.start_session(name="Training")["id"]
    start = time.monotonic()
    for text in ("80x8x9999", "0" * 60000, "0" * 60000 + "x" + "0" * 60000, "8x" * 30000, "0," * 20 + "0" * 60000 + "!"):
        assert hc.log_sets_text(sid, f"squat {text}")["unknown"]
    assert time.monotonic() - start < 2
