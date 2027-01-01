"""Hygieia: planner (goals, conflicts, pauses), products lifecycle, routine versions, logs, alerts, reminders.

Service over a fake Archive store (same LWW + seq semantics as /api/selfcare-store). Markers: unit
"""
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

_ROOT = Path(__file__).parents[1]
for _p in (str(_ROOT), str(_ROOT.parent / "Hestia-Shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from app.core import catalog
from app.core.planner import goal_state, norm_cadence, period_start
from app.core.service import Conflict, Hygieia, Invalid, NotFound
from app.core.store import Store, StoreUnavailable, parse_dt

pytestmark = pytest.mark.unit


class FakeArchive:
    def __init__(self):
        self.rows, self.seq, self.down = {}, 0, False

    def ok(self, service, method, path, *, body=None, query=None, timeout=8):
        assert service == "archive" and path == "api/selfcare-store/records"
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


SETTINGS: dict = {}


@pytest.fixture
def hy():
    return Hygieia(Store(FakeArchive(), min_refresh_seconds=0), SETTINGS.get, tz_name="Europe/Rome")


def _evening(h):
    cl = h.save_product({"name": "Detergente", "brand": "CeraVe", "category": "cleanser"})
    ret = h.save_product({"name": "Retinolo 0.3", "brand": "TO", "actives": ["retinol"]})
    aha = h.save_product({"name": "Tonico glicolico", "actives": [{"name": "aha_glycolic", "percent": 7}]})
    r = h.save_routine({"name": "Viso sera", "slot": "evening", "cadence": {"mode": "daily"}, "steps": [
        {"product_id": cl["id"]},
        {"product_id": ret["id"], "cadence": {"mode": "target", "times": 3, "per": "week"}},
        {"product_id": aha["id"], "cadence": {"mode": "target", "times": 1, "per": "week"}}]})
    return r, cl, ret, aha


# ── planner ───────────────────────────────────────────────────────────────────
def test_goal_state_target_behind_and_spacing():
    monday = date(2026, 10, 12)
    g = goal_state({"mode": "target", "times": 2, "per": "week"}, [], monday)
    assert g["state"] == "suggested" and g["hint"] == "0/2 sett." and not g["behind"]
    sunday = monday + timedelta(days=6)
    assert goal_state({"mode": "target", "times": 1}, [], sunday)["state"] == "due"
    # 3/week done yesterday → wait (every other day)
    assert goal_state({"mode": "target", "times": 3}, [monday], monday + timedelta(days=1))["state"] == "wait"
    assert goal_state({"mode": "target", "times": 1}, [monday], monday + timedelta(days=2))["state"] == "ok"


def test_goal_state_modes():
    d = date(2026, 10, 14)  # Wednesday
    assert goal_state({"mode": "daily"}, [], d)["state"] == "due"
    assert goal_state({"mode": "fixed_days", "days": [2]}, [], d)["state"] == "due"
    assert goal_state({"mode": "fixed_days", "days": [0]}, [], d)["state"] == "off"
    assert goal_state({"mode": "as_needed"}, [], d)["state"] == "rest"
    assert norm_cadence({"mode": "bogus"})["mode"] == "target"
    assert period_start(d, "week") == date(2026, 10, 12) and period_start(d, "month") == date(2026, 10, 1)


def test_conflicting_steps_alternate(hy):
    r, _, ret, aha = _evening(hy)
    steps = {s["label"]: s for s in r["plan"]["steps"]}
    assert steps["Retinolo 0.3"]["include"] is not steps["Tonico glicolico"]["include"]
    excluded = steps["Tonico glicolico"] if steps["Retinolo 0.3"]["include"] else steps["Retinolo 0.3"]
    assert excluded["reason"].startswith("non oggi")
    assert any("alterna" in n["text"] for n in r["check"])


def test_after_a_retinol_evening_the_aha_says_not_today(hy):
    """Bench run 2026-10-19: once the retinol step was done, the AHA step went back to «suggested» the same evening."""
    r, _, ret, aha = _evening(hy)
    hy.log_routine(r["id"], None, "done", None, "")
    plan = hy.routine_plan(r["id"])
    steps = {s["label"]: s for s in plan["steps"]}
    done = "Retinolo 0.3" if steps["Retinolo 0.3"]["done"] else "Tonico glicolico"
    other = "Tonico glicolico" if done == "Retinolo 0.3" else "Retinolo 0.3"
    assert steps[done]["include"] and steps[done]["done"]
    assert not steps[other]["include"] and steps[other]["reason"] == f"non oggi: {done}"
    # another evening routine the same day names the product that clashes, not a generic «conflitto»
    r2 = hy.save_routine({"name": "Viso sera bis", "cadence": {"mode": "daily"}, "steps": [
        {"product_id": ret["id"] if done == "Tonico glicolico" else aha["id"], "cadence": {"mode": "target", "times": 3}}]})
    assert hy.routine_plan(r2["id"])["steps"][0]["reason"] == f"non oggi: {done}"


def test_step_pause(hy):
    r, _, ret, _ = _evening(hy)
    steps = [dict(s) for s in hy.get("routine", r["id"])["steps"]]
    steps[1]["paused_until"] = (hy.today() + timedelta(days=7)).isoformat()
    d = hy.save_routine({"steps": steps}, id=r["id"], reason="irritation")
    st = next(s for s in d["plan"]["steps"] if s["label"] == "Retinolo 0.3")
    assert not st["include"] and st["state"] == "paused"
    assert d["version"] == 2 and d["versions"][0]["reason"] == "irritation"


def test_routines_not_same_day_from_actives(hy):
    ret = hy.save_product({"name": "Retinale", "actives": ["retinal"]})
    bha = hy.save_product({"name": "BHA 2%", "actives": ["bha_salicylic"]})
    a = hy.save_routine({"name": "Notte retinoide", "cadence": {"mode": "target", "times": 3}, "steps": [{"product_id": ret["id"]}]})
    b = hy.save_routine({"name": "Notte esfoliante", "cadence": {"mode": "target", "times": 1}, "steps": [{"product_id": bha["id"]}]})
    hy.log_routine(a["id"])
    plan = {p["name"]: p for p in hy.plan()["routines"]}
    assert plan["Notte esfoliante"]["state"] == "blocked" and "Notte retinoide" in plan["Notte esfoliante"]["reason"]


# ── logs ──────────────────────────────────────────────────────────────────────
def test_log_once_per_day_and_undo(hy):
    r, *_ = _evening(hy)
    out = hy.log_routine(r["id"])
    assert out["status"] == "done" and all(s["done"] for s in out["steps"])
    with pytest.raises(Conflict):
        hy.log_routine(r["id"])
    assert hy.plan()["routines"][0]["state"] == "done"
    hy.undo_log(routine_id=r["id"])
    assert hy.plan()["routines"][0]["state"] == "due"
    with pytest.raises(NotFound):
        hy.undo_log(routine_id=r["id"])


def test_partial_log_and_product_uses(hy):
    r, cl, ret, aha = _evening(hy)
    included = [s["step_id"] for s in r["plan"]["steps"] if s["include"]]
    out = hy.log_routine(r["id"], steps=included[:1])
    assert out["status"] == "partial"
    assert hy.product_detail(cl["id"])["uses"] == 1
    hy.log_product(aha["id"])
    assert hy.product_detail(aha["id"])["uses"] == 1


def test_skipped_does_not_count(hy):
    r = hy.save_routine({"name": "Maschera", "cadence": {"mode": "target", "times": 1}, "steps": [{"label": "mask"}]})
    hy.log_routine(r["id"], status="skipped")
    assert hy.routine_stats(hy.get("routine", r["id"]))["total"] == 0


# ── products ──────────────────────────────────────────────────────────────────
def test_product_lifecycle_events_and_expiry(hy):
    p = hy.save_product({"name": "Siero", "status": "stock", "pao_months": 6})
    assert p["opened_at"] is None and p["expiry"] is None
    p = hy.set_status(p["id"], "in_use")
    assert p["opened_at"] == hy.today().isoformat() and 175 <= p["expires_in"] <= 190
    p = hy.set_status(p["id"], "finished")
    types = [e["type"] for e in hy.product_detail(p["id"])["events"]]
    assert "opened" in types and "finished" in types and "bought" in types
    with pytest.raises(Invalid):
        hy.save_product({"name": ""})
    with pytest.raises(Invalid):
        hy.save_product({"name": "x", "status": "boh"})


def test_repurchase_and_finish_estimate(hy):
    old = hy.save_product({"name": "Crema", "brand": "CeraVe", "opened_at": (hy.today() - timedelta(days=100)).isoformat()})
    hy.save_product({"status": "finished", "finished_at": (hy.today() - timedelta(days=10)).isoformat()}, id=old["id"])
    new = hy.save_product({"name": "Crema", "brand": "CeraVe", "opened_at": (hy.today() - timedelta(days=80)).isoformat()})
    fe = hy.product_detail(new["id"])["finish_estimate"]
    assert fe and fe["days_left"] == 10
    again = hy.repurchase(new["id"])
    assert again["status"] == "stock" and again["product_key"] == new["product_key"]


def test_alerts_and_shopping(hy):
    p = hy.save_product({"name": "Shampoo", "level": "almost_empty"})
    exp = hy.save_product({"name": "SPF", "opened_at": (hy.today() - timedelta(days=360)).isoformat(), "pao_months": 12})
    types = {(a["type"], a["product_id"]) for a in hy.alerts()}
    assert ("restock", p["id"]) in types and ("expiry", exp["id"]) in types
    assert hy.shopping()["count"] >= 1
    hy.repurchase(p["id"])
    assert not any(a["type"] == "restock" and a["product_id"] == p["id"] for a in hy.alerts())


# ── versions, history, assistant ──────────────────────────────────────────────
def test_versions_undo_timeline_period(hy):
    r, cl, ret, aha = _evening(hy)
    hy.save_routine({"steps": [{"product_id": cl["id"]}]}, id=r["id"], reason="pausa attivi")
    assert hy.get("routine", r["id"])["version"] == 2
    hy.save_routine({"name": "Viso sera!"}, id=r["id"])          # no step change → no new version
    assert hy.get("routine", r["id"])["version"] == 2
    d = hy.undo_routine(r["id"])
    assert d["version"] == 3 and len(d["steps"]) == 3
    assert any(t["type"] == "version" and "pausa attivi" in t["text"] for t in hy.timeline())
    assert hy.period(hy.today().isoformat())["routines"][0]["version"] == 3


def test_summary_and_context(hy):
    _evening(hy)
    assert "Viso sera" in hy.summary()["text"]
    assert hy.context_text(60).endswith("…") or len(hy.context_text(60)) <= 60
    ov = hy.overview()
    assert ov["routines"][0]["steps"][1].startswith("Retinolo") and "[Almeno 3" in ov["routines"][0]["steps"][1]


def test_journal(hy):
    hy.journal_add({"entries": [{"area": "face", "scores": {"pimples": 2}}, {"area": "hair", "scores": {"hair_loss": 3}}]})
    j = hy.journal()
    assert len(j["items"]) == 2 and j["series"]["face"]["pimples"][0]["value"] == 2
    with pytest.raises(Invalid):
        hy.journal_add({"area": "face", "scores": {"pimples": 9}})


# ── reminders, quick ──────────────────────────────────────────────────────────
def test_reminders_weekly_limit_and_snooze(hy, monkeypatch):
    monkeypatch.setitem(SETTINGS, "hygieia.reminder.enabled", True)   # common switch, off by default
    r = hy.save_routine({"name": "Maschera", "cadence": {"mode": "daily"}, "reminder": True, "steps": [{"label": "mask"}]})
    d = hy.reminder_decisions()
    assert d[0]["send"]
    hy.mark_reminder_sent(r["id"])
    assert hy.reminder_decisions()[0]["why"] == "sent_today"
    hy.snooze_routine(r["id"])
    row = hy.store.data("reminder", r["id"])
    assert row["silenced_until"] > hy.today().isoformat()


def test_reminder_off_by_default(hy):
    hy.save_routine({"name": "Corpo", "cadence": {"mode": "daily"}, "steps": [{"label": "cream"}]})
    assert hy.reminder_decisions() == []


def test_quick_chips(hy):
    r = hy.save_routine({"name": "Viso mattina", "favorite": True, "cadence": {"mode": "daily"}, "steps": [{"label": "acqua"}]})
    chips = hy.quick_routines()
    assert chips[0]["id"] == r["id"] and chips[0]["state"] in ("todo", "late")
    hy.log_routine(r["id"])
    assert hy.quick_routines()[0]["state"] == "done"


def test_options_and_find(hy):
    hy.add_option("actives", {"label": "Acido tranexamico", "family": ""})
    assert any(a["value"] == "acido_tranexamico" for a in hy.options("actives"))
    hy.save_product({"name": "Siero Vitamina C", "brand": "Garnier"})
    assert hy.find_product("vitamina c")["name"] == "Siero Vitamina C"
    assert catalog.product_key("CeraVe", "Crème") == "cerave_creme"


def test_journal_tags_have_people_labels(hy):
    # 2026-11-28 page review: the diary showed «little_sleep», «illness» (the stored values) as chips.
    tags = hy.options("tags")
    assert {t["value"] for t in tags} == set(catalog.JOURNAL_TAGS)
    assert all(t["label"] != t["value"] and t["label"].startswith("tag::") for t in tags)


def test_store_unavailable(hy):
    hy.store.hub.down = True
    with pytest.raises(StoreUnavailable):
        hy.save_product({"name": "x"})


# ── daily recap piece (docs/work/2026-10-20-daily-recap) ──────────────
def test_recap_daily_routine_due_then_done(hy):
    r, *_ = _evening(hy)
    today = hy.today()
    facts = hy.recap(today, today + timedelta(days=1))
    assert "missed" not in facts and facts["done"] == []        # a day is told by what was done, never by what was not
    assert facts["next"] and "Viso sera" in facts["next"][0]["text"]
    hy.log_routine(r["id"])
    facts = hy.recap(today, today + timedelta(days=1))
    assert facts["done"][0]["text"] == "Fatte: Viso sera"


def test_recap_skipped_routine(hy):
    r, *_ = _evening(hy)
    today = hy.today()
    hy.log_routine(r["id"], status="skipped")
    facts = hy.recap(today, today + timedelta(days=1))
    assert facts["done"] == [] and "Saltat" not in str(facts)


# ── weekly plan coach (SPEC docs/work/2026-10-20-coach-of-every-kind §7.2) ──────
def test_coach_needs_slots_conflicts_and_supplements(hy):
    from hestia_common.coach import validate_need
    from app.core.coach import HygieiaCoach
    events = []
    hy.on_event = lambda e, d: events.append((e, d.get("need_id")))
    ret = hy.save_product({"name": "Retinale", "actives": ["retinal"]})
    bha = hy.save_product({"name": "BHA 2%", "actives": ["bha_salicylic"]})
    a = hy.save_routine({"name": "Notte retinoide", "slot": "evening", "cadence": {"mode": "target", "times": 3},
                         "steps": [{"product_id": ret["id"]}]})
    b = hy.save_routine({"name": "Notte esfoliante", "slot": "evening", "cadence": {"mode": "target", "times": 1},
                         "steps": [{"product_id": bha["id"]}]})
    vit = hy.save_product({"name": "Creatina", "category": "supplement", "status": "in_use"})
    c = hy.save_routine({"name": "Creatina", "cadence": {"mode": "daily"}, "steps": [{"product_id": vit["id"]}],
                         "plan_with": "workout"})
    assert events and events[-1][0] == "changed"
    start = hy.today()
    needs = {n["id"]: validate_need(n) for n in HygieiaCoach(hy).needs(start, start + timedelta(days=7))["needs"]}
    na, nb = needs[f"routine.{a['id']}"], needs[f"routine.{b['id']}"]
    assert na["kind"] == "slot" and na["time_of_day"] == "evening" and na["count"] == 3 and na["min_gap_days"] == 2
    assert f"routine.{b['id']}" in na["not_same_day"] and f"routine.{a['id']}" in nb["not_same_day"]
    assert needs[f"routine.{c['id']}"]["with"] == {"tag": "workout", "relation": "same_day"}
    assert "integratori: Creatina" in hy.summary()["text"]
    hy.log_routine(a["id"])
    assert events[-1] == ("done", f"routine.{a['id']}")
    review = HygieiaCoach(hy).review(start, start + timedelta(days=1))
    assert review["done"] == 1


# ── pages of 2026-12-22: one step at a time, how much is left, photos, what works ─────────────────────────
def _simple(h, slot="morning", **k):
    a, b = h.save_product({"name": "Cleanser A", "category": "cleanser"}), h.save_product({"name": "Cream B", "category": "cream"})
    return h.save_routine({"name": f"Face {slot}", "slot": slot, "cadence": {"mode": "daily"}, "steps": [{"product_id": a["id"]}, {"product_id": b["id"]}], **k})


def test_ticks_make_and_undo_the_log_of_the_day(hy):
    seen = []
    hy.on_event = lambda event, data: seen.append(event)
    r = _simple(hy)
    ids = [s["step_id"] for s in hy.routine_plan(r["id"])["steps"]]
    seen.clear()
    p = hy.tick(r["id"], ids[0])
    assert p["steps"][0]["done"] and not p["steps"][1]["done"] and not p["complete"] and "done" not in seen
    p = hy.tick(r["id"], ids[1])
    assert p["complete"] and seen.count("done") == 1 and len([l for l in hy.items("log")]) == 1
    hy.tick(r["id"], ids[0], False)
    p = hy.tick(r["id"], ids[1], False)
    assert p["log_id"] is None and not hy.items("log")
    with pytest.raises(NotFound):
        hy.tick(r["id"], "nope")


def test_done_after_some_ticks_completes_the_rest(hy):
    r = _simple(hy)
    hy.tick(r["id"], hy.routine_plan(r["id"])["steps"][0]["step_id"])
    out = hy.log_routine(r["id"])
    assert out["status"] == "done" and hy.routine_plan(r["id"])["complete"]
    with pytest.raises(Conflict):
        hy.log_routine(r["id"])


def test_ticking_a_skipped_routine_takes_the_skip_back(hy):
    r = _simple(hy)
    hy.log_routine(r["id"], status="skipped")
    assert hy.routine_plan(r["id"])["skipped_id"]
    assert hy.tick(r["id"], "*")["complete"] and hy.routine_plan(r["id"])["skipped_id"] is None


def test_vitamin_c_in_the_morning_leaves_the_evening_to_retinol(hy):
    c, ret = hy.save_product({"name": "C", "actives": ["vitamin_c"]}), hy.save_product({"name": "R", "actives": ["retinol"]})
    m = hy.save_routine({"name": "Morning", "slot": "morning", "cadence": {"mode": "daily"}, "steps": [{"product_id": c["id"]}]})
    e = hy.save_routine({"name": "Evening", "slot": "evening", "cadence": {"mode": "daily"},
                         "steps": [{"product_id": ret["id"], "cadence": {"mode": "target", "times": 3, "per": "week"}}]})
    hy.tick(m["id"], "*")
    assert hy.routine_plan(e["id"])["steps"][0]["include"]


def test_how_much_is_left(hy):
    today = hy.today()
    p = hy.save_product({"name": "Serum", "category": "serum", "size": 30, "opened_at": (today - timedelta(days=29)).isoformat()})
    assert hy.product_view(p)["finish_estimate"] is None                          # never used, no level: nothing is guessed
    for n in range(20):
        hy.log_product(p["id"], (today - timedelta(days=n)).isoformat())
    e = hy.product_view(hy.get("product", p["id"]))["finish_estimate"]
    assert e["guess"] and e["left"] == pytest.approx(1 - 20 * .5 / 30, abs=.01) and e["days_left"] == 60
    hy.save_product({"level": "half"}, id=p["id"])
    e = hy.product_view(hy.get("product", p["id"]))["finish_estimate"]
    assert not e["guess"] and e["left"] == .5 and e["days_left"] == 29              # what the owner says wins, from that day on


def test_skin_in_one_press_and_what_works(hy):
    today, p = hy.today(), None
    p = hy.save_product({"name": "Calming cream", "areas": ["face"], "opened_at": (today - timedelta(days=30)).isoformat(), "verdict": "repurchase"})
    for n in (50, 45, 40):
        hy.skin("irritated", (today - timedelta(days=n)).isoformat())
    for n in (10, 5, 1):
        hy.skin("good", (today - timedelta(days=n)).isoformat())
    w = hy.works()
    assert w["changes"][0]["result"] == "better" and w["changes"][0]["product_id"] == p["id"] and w["changes"][0]["together"] == []
    assert [x["name"] for x in w["liked"]] == ["Calming cream"]
    hy.skin(None, (today - timedelta(days=1)).isoformat())
    hy.skin(None, (today - timedelta(days=5)).isoformat())
    assert hy.works()["changes"] == []                                          # two notes are too few
    with pytest.raises(Invalid):
        hy.skin("shiny")


def test_the_photo_of_a_product_is_kept_shared_and_dropped(hy, monkeypatch):
    blobs, base = {}, hy.store.hub.ok

    def ok(service, method, path, *, body=None, query=None, timeout=8):
        if not path.startswith("api/blobs"):
            return base(service, method, path, body=body, query=query, timeout=timeout)
        if method == "POST":
            blobs[f"b{len(blobs)}"] = body["data_base64"]
            return {"blob_id": f"b{len(blobs) - 1}"}
        return {"mime": "image/jpeg", "data_b64": blobs[path.split("/")[2]]}

    monkeypatch.setattr(hy.store.hub, "ok", ok, raising=False)
    monkeypatch.setattr(hy.store.hub, "call", lambda s, m, path, **k: (200, blobs.pop(path.split("/")[-1], None)), raising=False)
    p = hy.save_product({"name": "Oil"})
    parts = {"original": (b"big", "image/jpeg"), "medium": (b"mid", "image/jpeg"), "thumb": (b"tiny", "image/jpeg")}
    assert hy.add_photo(p["id"], {}, parts)["photo"]
    assert hy.photo_file(p["id"], "medium")["data_b64"] == "bWlk"
    again = hy.repurchase(p["id"])
    assert again["photo"] and len(blobs) == 3
    hy.delete_product(p["id"])
    assert len(blobs) == 3 and hy.photo_file(again["id"])["data_b64"] == "dGlueQ=="   # the other pack still shows it
    hy.remove_photo(again["id"])
    assert not blobs
    with pytest.raises(NotFound):
        hy.photo_file(again["id"])


# ── review of 2026-12-24 ────────────────────────────────────────────────────
def test_the_owners_words_are_keys(hy):
    p = hy.save_product({"name": "Crema", "areas": ["viso"], "category": "Crema idratante", "actives": ["Acido salicilico"], "level": "metà"})
    assert (p["areas"], p["category"], p["actives"], p["level"]) == (["face"], "cream", [{"name": "bha_salicylic"}], "half")
    assert [x["id"] for x in hy.products(area="viso", status="in uso")] == [p["id"]]
    r = _simple(hy, slot="sera")
    assert hy.get("routine", r["id"])["slot"] == "evening"
    with pytest.raises(Invalid):
        hy.save_routine({"status": "boh"}, id=r["id"])


def test_names_in_other_alphabets(hy):
    a, b = hy.save_product({"name": "Крем"}), hy.save_product({"name": "Лосьон"})
    assert a["product_key"] != b["product_key"] and hy.find_product("Лосьон")["id"] == b["id"]
    assert hy.find_product("???") is None


def test_a_pair_named_by_the_owner_holds(hy):
    hy.add_option("conflicts", {"a": "retinol", "b": "niacinamide"})
    a = hy.save_product({"name": "R", "actives": ["retinol"]})
    hy.save_product({"name": "N", "actives": ["niacinamide"]})
    assert [n["steps"] for n in hy.check(product=a["name"])["notes"]] == [["N"]]


def test_a_deleted_product_leaves_its_step_by_name(hy):
    p = hy.save_product({"name": "Tonico"})
    r = hy.save_routine({"name": "Sera", "steps": [{"product_id": p["id"]}, {"label": "Massaggio"}]})
    hy.save_routine({"steps": [{"product_id": p["id"]}]}, id=r["id"])
    hy.delete_product(p["id"])
    assert [s["label"] for s in hy.plan()["routines"][0]["steps"]] == ["Tonico"]
    assert hy.save_routine({"steps": hy.get("routine", r["id"])["steps"] + [{"label": "Altro"}]}, id=r["id"])["version"] == 4


def test_a_finished_product_taken_up_again_has_no_end(hy):
    p = hy.save_product({"name": "Siero"})
    hy.set_status(p["id"], "finished")
    assert hy.set_status(p["id"], "in_use")["finished_at"] is None


def test_a_new_routine_is_not_judged_on_the_weeks_before_it(hy):
    r = _simple(hy, cadence={"mode": "daily"})
    hy.log_routine(r["id"])
    st = hy.routine_stats(hy.get("routine", r["id"]))
    assert st["adherence"] in (100, None) and [h["met"] for h in st["history"][:-1]] == [None] * 11


def test_skipping_twice_is_one_skip_and_tomorrow_cannot_be_logged(hy):
    r = _simple(hy)
    a, b = hy.log_routine(r["id"], status="skipped"), hy.log_routine(r["id"], status="skipped")
    assert a["id"] == b["id"]
    hy.log_routine(r["id"])
    assert [l["status"] for l in hy.logs()] == ["done"]
    with pytest.raises(Invalid):
        hy.log_routine(r["id"], day=(hy.today() + timedelta(days=1)).isoformat())


def test_what_a_model_reads_badly_on_a_pack(hy, monkeypatch):
    from hestia_common import photos
    monkeypatch.setattr(photos, "decode", lambda u, m: (b"x", "image/jpeg"))
    monkeypatch.setattr(photos, "process", lambda b, trim=False: {"medium": (b"x", "image/jpeg")})
    said = '{"name": "Crema", "size": "50 ml", "pao_months": "12M", "areas": 3, "actives": "retinol", "category": ["cream"], "unit": null}'
    monkeypatch.setattr(hy.store.hub, "ok", lambda *a, **k: {"choices": [{"message": {"content": said}}]})
    assert hy.read_photo({})[0] == {"name": "Crema", "size": 50.0, "pao_months": 12.0, "actives": ["retinol"], "unit": "ml"}


def test_impossible_figures_are_refused(hy):
    for bad in ({"size": -5}, {"pao_months": 1e12}, {"opened_at": "0001-01-01"}, {"price": "nan"}):
        with pytest.raises(Invalid):
            hy.save_product({"name": "X", **bad})


def test_undo_of_a_product_from_a_photo(hy, monkeypatch):
    """docs/work/2026-12-24-photos-to-the-right-place: a new product goes, one that was there loses only the picture."""
    hub_ok = hy.store.hub.ok
    monkeypatch.setattr(hy.store.hub, "ok", lambda s, m, p, **k: {} if p.startswith("api/blobs") else hub_ok(s, m, p, **k), raising=False)
    monkeypatch.setattr(hy, "read_photo", lambda up: ({"name": "Crema viso", "brand": "Nivea"}, {}))
    monkeypatch.setattr(hy, "add_photo", lambda id, up, parts: None)
    new = hy.from_chat_photo("b")
    assert new["undo"]["path"] == f"/api/selfcare/products/{new['product_id']}" and new["title"] == "Nivea Crema viso"
    assert hy.from_chat_photo("b")["undo"]["path"].endswith("/photo")
    monkeypatch.setattr(hy, "read_photo", lambda up: ({}, {}))
    assert hy.from_chat_photo("b")["read"] is False


def test_price_history_spare_links_and_returned(hy):
    """docs/work/2027-01-01-day-food-training §3.3."""
    p = hy.save_product({"name": "Shampoo", "brand": "A", "category": "shampoo", "price": 12, "shop": "One", "purchased_at": "2026-11-02",
                         "links": ["https://two.example/x", "not a link"]})
    assert p["prices"] == [{"date": "2026-11-02", "price": 12.0, "currency": "EUR", "shop": "One"}] and p["role"] == "main"
    p = hy.save_product({"price": 9.5, "shop": "Two"}, id=p["id"])
    assert [x["price"] for x in p["prices"]] == [12.0, 9.5] and p["links"] == [{"url": "https://two.example/x", "shop": "two.example"}]
    again = hy.repurchase(p["id"])
    assert len(again["prices"]) == 2                                      # the same thing bought again keeps what it cost
    spare = hy.save_product({"name": "Shampoo light", "role": "spare"})
    assert hy.find_product("shampoo")["id"] == p["id"] and spare["role"] == "spare"
    back = hy.set_status(spare["id"], "returned")
    assert back["finished_at"] and back["status"] == "returned"
def test_what_was_used_on_a_day_can_be_read_back(hy):
    """A product used on its own was written and could not be read by the assistant (2027-01-01)."""
    one = hy.save_product({"name": "Siero Luna", "areas": ["face"]})
    hy.log_product(one["id"])
    hy.log_product(one["id"])
    day = hy.today().isoformat()
    assert hy.used_on(day) == ["Siero Luna"] and hy.used_on("2020-01-01") == []
