"""Regressions of the three review rounds (dossier docs/work/2026-12-23-three-review-rounds): each test is one fault."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from core.learning import Learning

pytestmark = pytest.mark.unit


def _runtime():
    from core.runtime import AthenaRuntime
    return AthenaRuntime()


def test_a_broken_cycle_does_not_end_the_thoughts():
    rt = _runtime()
    calls = []

    def once():
        calls.append(1)
        if len(calls) == 2:
            rt._stop_event.set()
        raise RuntimeError("broken")
    with patch.object(type(rt), "loop_enabled", True), patch.object(rt, "_run_once", side_effect=once), patch.object(rt, "_talk_tick"), \
            patch.object(rt, "_light_work_wait", return_value=0), patch.object(rt._stop_event, "wait"):
        rt._loop()
    assert len(calls) == 2


def test_a_closed_commitment_is_still_readable():
    rt = _runtime()
    rt._register_commitment({"brief_id": "b1", "title": "x"}, 0.7, "t")
    assert rt.resolve_commitment("b1")
    assert rt.list_commitments() == [] and len(rt.list_commitments(include_resolved=True)) == 1
    assert rt.resolve_commitment("b1") is None


def test_memory_of_the_night_is_tried_again_for_the_chats_the_model_missed():
    rt = _runtime()
    rt.consolidator = MagicMock()
    rt.consolidator.get_active_sessions.return_value = ["a", "b"]
    rt.consolidator.consolidate.side_effect = [{"facts_extracted": 1}, {"failed": True}, {"facts_extracted": 0}]
    rt.skill_curator = MagicMock()
    rt.skill_curator.run_cycle.return_value = {}
    with patch.object(rt, "_heavy_allowed", return_value=True), \
            patch.object(rt, "_window_open", side_effect=lambda key, _f: key == "athena.consolidation"):
        rt._run_once()
        assert rt._consolidation_ran_today == ""
        rt._run_once()                      # no model a moment ago: not asked again at once
        assert rt.consolidator.consolidate.call_count == 2
        rt._memory_pause._until = 0
        rt._run_once()
    assert rt._consolidation_ran_today and [c[0][0] for c in rt.consolidator.consolidate.call_args_list] == ["a", "b", "b"]


def test_the_proof_stays_when_the_proposal_could_not_leave():
    from core.evidence import Evidence
    ev = Evidence("http://hub/api")
    ev._loaded = True
    ev._save = MagicMock()
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
    ev._rows["_start"] = {"key": "_start", "first_day": "2026-11-01"}
    c = SimpleNamespace(kind="setting", setting_key="a.b", title="x")
    for d in range(3):
        out = ev.weigh(c, now=now + timedelta(days=d))
    assert out["ready"]
    ev.give_back(out, now)
    assert ev.weigh(c, now=now + timedelta(days=3))["ready"]


def _learning(routes):
    le = Learning("http://hub/api")
    le.sent = []

    def route(service, method, path, body=None, query=None, timeout=10):
        le.sent.append((method, path, body))
        for (m, p), out in routes.items():
            if m == method and path.startswith(p):
                return out
        return 200, {}
    le._route = route
    return le


def test_joining_two_memories_writes_the_new_text_before_removing_the_old_ones():
    prop = {"id": "p1", "status": "pending", "retire": [2], "keep": 1, "merged": "likes tea and coffee"}
    rows = (200, {"rows": [{"id": "p1", "data": prop}]})
    le = _learning({("GET", "api/athena-store"): rows, ("POST", "api/memory"): (0, None)})
    assert le.apply("p1")[0] == 502 and not [s for s in le.sent if s[0] == "PATCH"]
    prop["status"] = "pending"
    le = _learning({("GET", "api/athena-store"): rows, ("POST", "api/memory"): (200, {"id": 9})})
    assert le.apply("p1")[0] == 200
    assert [s[1] for s in le.sent if s[0] == "PATCH"] == ["api/memory/2", "api/memory/1"]


def test_the_review_reads_ids_as_a_model_writes_them_and_never_removes_the_one_it_keeps():
    memories = [{"id": 1, "fact": "a"}, {"id": 2, "fact": "b"}]
    answer = '{"findings": [{"kind": "duplicate", "keep": "1", "retire": ["1", "2", 2], "why": "x"}]}'
    le = _learning({("POST", "api/llm"): (200, {"response": answer})})
    assert [(f["keep"], f["retire"]) for f in le._model_findings(memories)] == [(1, [2])]


def test_a_cleanup_left_as_it_is_is_not_proposed_again():
    old = {"id": "p", "status": "dismissed", "retire": [2]}
    le = _learning({("GET", "api/athena-store"): (200, {"rows": [{"id": "p", "data": old}]}),
                    ("GET", "api/memory/active"): (200, [{"id": 1, "fact": "Same", "created_at": "1"},
                                                         {"id": 2, "fact": "same!", "created_at": "2"}]),
                    ("POST", "api/llm"): (200, {"response": "{}"})})
    publish = MagicMock()
    assert le.review(publish)["proposals"] == 0 and not publish.called


def test_undo_never_removes_a_memory_corrected_by_the_owner():
    entry = {"id": "e", "action": "add", "memory_id": 5, "fact": "old", "after": {"is_active": True}}
    le = _learning({("GET", "api/athena-store"): (200, {"rows": [{"id": "e", "data": entry}]}),
                    ("GET", "api/memory/5"): (200, {"id": 5, "fact": "corrected", "is_active": True})})
    assert le.undo("e")[0] == 409


def test_today_says_when_the_calendar_does_not_answer():
    from core.today import TodayView
    recap = MagicMock()
    recap._route.side_effect = RuntimeError("away")
    recap.collect.return_value = []
    view = TodayView(recap, now=lambda: datetime(2026, 12, 24, 10)).view()
    assert "calendar" in view["headline"]["text"] and view["unread"]


def test_a_recap_nobody_took_is_sent_again(monkeypatch):
    from core import recap as mod
    monkeypatch.setattr(mod, "RETRY_AFTER", (0, 0, 0))
    c = mod.RecapComposer("http://hub/api", session=MagicMock())
    with patch.object(c, "deliver", side_effect=[False, True]) as deliver:
        assert c._deliver_later("x", "evening", date(2026, 12, 24), [])
    assert deliver.call_count == 2


def test_a_new_skill_survives_its_first_night():
    from core.skill_curator import SkillCurator
    cur = SkillCurator("http://hub/api", embed_fn=lambda _t: [])
    young = {"id": 1, "extra_data": {"use_count": 0}, "created_at": datetime.now(timezone.utc).isoformat()}
    old = {"id": 2, "extra_data": {"use_count": 0}, "created_at": "2026-01-01T00:00:00+00:00"}
    with patch.object(cur, "_route_archive", return_value=[young, old]) as route:
        assert cur._manage_lifecycle()["deleted"] == 1
        assert [c[0][1] for c in route.call_args_list if c[0][0] == "PATCH"] == ["/api/memory/2"]
        route.reset_mock()
        cur._update_skill(1, use_count=4, used=True)
        assert route.call_args[1]["body"]["extra_data"]["use_count"] == 4


def test_she_waits_when_she_cannot_read_what_she_already_wrote():
    from core.talk import Talk, shown
    talk = Talk("http://hub/api", idle_seconds=lambda: None)
    talk.reader = MagicMock()
    talk.reader.rows.side_effect = RuntimeError("away")
    now = datetime(2026, 12, 24, 10, tzinfo=timezone.utc)
    assert not talk.due(now) and talk._loaded_day == ""
    talk.reader.rows = MagicMock(return_value=[])
    assert talk.due(now + timedelta(minutes=11))
    with patch("core.talk.tr", side_effect=lambda s: {"Expenses": "Spese"}.get(s, s)):
        assert shown("Expenses: more than usual").startswith("Spese:")


def test_a_message_of_the_hour_before_is_not_skipped_by_the_time_zone():
    from core.consolidator import _after
    since = datetime(2026, 12, 23, 2, tzinfo=timezone.utc)
    assert _after("2026-12-23T03:30:00+01:00", since) and not _after("2026-12-23T02:30:00+01:00", since)


def test_bold_field_names_of_a_small_model_are_read():
    from core.strategist import _parse_candidates
    out = _parse_candidates("**ACTION:** Restart\n**TYPE:** remediation\n")
    assert out == [{"title": "Restart", "type": "remediation"}]


def test_a_memory_that_does_not_answer_is_said_and_nothing_is_proposed_again():
    from app.core import memory_api
    from app.core.learning import StoreDown
    from app.main import app
    from fastapi.testclient import TestClient
    with patch.object(memory_api.learning, "_route", lambda *a, **k: (503, None)):
        client = TestClient(app)
        assert client.get("/api/athena/memory/proposals").status_code == 502
        assert client.post("/api/athena/memory/review").status_code == 502
        with pytest.raises(StoreDown):
            memory_api.learning.log()


def _promise(key, **more):
    import time
    return {"brief_id": key, "title": key, "expires_at": time.time() + 600, "resolved": False, **more}


def test_commitments_survive_a_restart(kept_rows):
    from core.kept import Commitments, StoreDown
    down = kept_rows[1]
    before = Commitments("http://hub/api")
    before.add(_promise("a"))
    before.add(_promise("b"))
    before.close("b", "resolved", None)
    after = Commitments("http://hub/api")
    assert {r["brief_id"]: r["resolved"] for r in after.all()} == {"a": False, "b": True}
    down.append(1)                                   # storage away: added all the same, written later
    after.add(_promise("c"))
    down.clear()
    after.all()
    assert {r["brief_id"] for r in Commitments("http://hub/api").all()} == {"a", "b", "c"}
    down.append(1)
    with pytest.raises(StoreDown):                   # never «no commitments» when they cannot be read
        Commitments("http://hub/api").all()


def test_an_expired_commitment_leaves_the_storage_too(kept_rows):
    from core.kept import Commitments
    rows = kept_rows[0]
    Commitments("http://hub/api").add(_promise("old", expires_at=1))
    assert Commitments("http://hub/api").all() == [] and rows[("commitment", "old")]["deleted"] is True


def test_what_was_done_today_is_not_done_again_after_a_restart(kept_rows):
    from core.kept import DayState
    down, state = kept_rows[1], {"skills": ""}
    first = DayState("http://hub/api", lambda: dict(state), state.update)
    assert first.recall() is True
    state["skills"] = "2026-12-24"
    first.save()
    state["skills"] = ""
    second = DayState("http://hub/api", lambda: dict(state), state.update)
    down.append(1)
    assert second.recall() is False and state["skills"] == ""
    down.clear()
    assert second.recall() is True and state["skills"] == "2026-12-24"
