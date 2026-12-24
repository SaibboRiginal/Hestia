"""«Annulla riparazione» does something real: stops a repair that never ran, asks the target module
to restore what it changed, and says so when there is nothing to restore (docs/work/2026-10-30-open-items)."""
from __future__ import annotations

import logging

import pytest


@pytest.fixture
def svc(monkeypatch):
    from app.core import remediation_service as rs

    monkeypatch.setattr(rs.fs, "get_bool", lambda *_a, **_k: False)  # no approval gate in these tests
    s = rs.RemediationService(logger=logging.getLogger("t"), hub_api_url="http://hub/api", notify_target="owner",
                              baseline_ref="main", maintenance_paths=["/api/module/maintenance/reconcile"])
    s.calls = []
    s.replies = {}

    def _route(*, service, path, body):
        s.calls.append((service, path, body))
        return s.replies.get(path, (True, {}))

    monkeypatch.setattr(s, "_route_through_hub", _route)
    monkeypatch.setattr(s, "_notify_change", lambda **_k: None)
    return s


def _run(svc, *, dry_run=False, undo_available=True):
    from app.core.models import RemediationRequest
    from app.core.runbooks import RUNBOOKS

    svc.replies["/api/module/maintenance/reconcile"] = (
        True, {"mutation_count": 2, "details": {"undo_available": undo_available}})
    req = RemediationRequest(service="archive", issue="entita incomplete", dry_run=dry_run)
    return svc.create_task(req, RUNBOOKS["rbk_service_health_triage"])


def _undo(svc, task_id):
    from app.core.models import RemediationRollbackRequest
    return svc.rollback_task(task_id, RemediationRollbackRequest(requested_by="marko"))


@pytest.mark.unit
def test_undo_asks_the_module_to_restore(svc):
    task = _run(svc)
    assert task["state"] == "succeeded" and task["undoable"] is True
    out = _undo(svc, task["task_id"])
    assert out["state"] == "rolled_back" and out["rollback_result"]["status"] == "restored"
    service, path, body = svc.calls[-1]
    assert (service, path, body["task_id"]) == ("archive", "/api/module/maintenance/undo", task["task_id"])
    # a second «annulla» does not restore twice
    assert _undo(svc, task["task_id"]) is out and len(svc.calls) == 2


@pytest.mark.unit
def test_nothing_restorable_is_said_not_faked(svc):
    task = _run(svc, undo_available=False)
    out = _undo(svc, task["task_id"])
    assert out["state"] == "succeeded" and out["rollback_result"]["status"] == "nothing_to_undo"
    assert len(svc.calls) == 1  # only the reconcile, no undo call


@pytest.mark.unit
def test_dry_run_is_never_undoable(svc):
    task = _run(svc, dry_run=True)
    assert task["undoable"] is False
    assert _undo(svc, task["task_id"])["rollback_result"]["status"] == "nothing_to_undo"


@pytest.mark.unit
def test_failed_restore_keeps_the_repair_undoable(svc):
    task = _run(svc)
    svc.replies["/api/module/maintenance/undo"] = (False, {"error": "service_status_500"})
    out = _undo(svc, task["task_id"])
    assert out["state"] == "succeeded" and out["undoable"] is True
    assert out["rollback_result"]["status"] == "failed"


@pytest.mark.unit
def test_failed_repair_is_stopped(svc):
    task = _run(svc)
    task["state"] = "failed"
    out = _undo(svc, task["task_id"])
    assert out["state"] == "rolled_back" and out["rollback_result"]["status"] == "cancelled"


@pytest.mark.unit
def test_repair_alone_is_the_owners_ok_only_from_system_health(svc, monkeypatch):
    """«Repair alone» (argus.remediate.mode): the monitor's auto_approve runs the repair even with confirmation on;
    the same flag from anyone else still waits (2026-12-14 settings cleanup)."""
    from app.core import remediation_service as rs
    from app.core.models import RemediationRequest
    from app.core.runbooks import RUNBOOKS

    monkeypatch.setattr(rs.fs, "get_bool", lambda *_a, **_k: True)  # confirmation required, auto-approve allowed
    svc.replies["/api/module/maintenance/reconcile"] = (True, {"mutation_count": 1, "details": {}})
    mine = svc.create_task(RemediationRequest(service="archive", issue="down", dry_run=False, auto_approve=True,
                                              source="argus.monitor"), RUNBOOKS["rbk_service_health_triage"])
    other = svc.create_task(RemediationRequest(service="archive", issue="down", dry_run=False, auto_approve=True,
                                               source="argus"), RUNBOOKS["rbk_service_health_triage"])
    assert mine["state"] != "pending_approval"
    assert other["state"] == "pending_approval"


@pytest.mark.unit
def test_a_repair_running_now_is_not_run_twice_and_does_not_hold_the_list(svc, monkeypatch):
    """Review 2026-12-23: approving twice ran the repair twice, and the page waited for the whole call."""
    import threading

    from app.core.models import RemediationApproveRequest, RemediationRequest
    from app.core.runbooks import RUNBOOKS

    monkeypatch.setattr(svc, "_approval_required", lambda _r: True)
    task = svc.create_task(RemediationRequest(service="archive", issue="service_down"), RUNBOOKS["rbk_service_health_triage"])
    begun, go = threading.Event(), threading.Event()
    calls = []

    def slow(**_k):
        calls.append(1)
        begun.set()
        go.wait(5)
        return True, {}
    monkeypatch.setattr(svc, "_route_through_hub", slow)
    ok = RemediationApproveRequest(approved_by="marko")
    first = threading.Thread(target=svc.approve_task, args=(task["task_id"], ok))
    first.start()
    assert begun.wait(5)
    assert svc.list_tasks()[0]["state"] == "running"               # answers while the repair runs
    assert svc.approve_task(task["task_id"], ok)["state"] == "running"
    go.set()
    first.join(5)
    assert len(calls) == 1 and svc.get_task(task["task_id"])["state"] == "succeeded"


@pytest.mark.unit
@pytest.mark.parametrize("state", ["pending_approval", "succeeded", "failed", "escalated", "rolled_back"])
def test_notices_never_show_ids_or_module_names(svc, state):
    title, text = svc._notice({"task_id": "abc-123", "service": "hygieia", "issue": "service_down", "state": state,
                               "attempts": 9})
    assert title and text and not any(w in f"{title} {text}".lower() for w in ("hygieia", "hephaestus", "abc-123", "service_"))
