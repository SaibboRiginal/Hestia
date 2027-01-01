"""The same trouble is written by the model once a day (docs/work/2026-12-31-automatic-work-and-models)."""
import pytest

from schemas.reports import ServiceAlert
from worker import alert_worker


@pytest.mark.unit
def test_the_same_trouble_costs_one_model_call(monkeypatch):
    asked = []
    monkeypatch.setattr(alert_worker, "_told", {})
    monkeypatch.setattr(alert_worker.oracle_watch, "is_offline", lambda: False)
    monkeypatch.setattr(alert_worker.oracle_client, "analyze", lambda p, voice=False: asked.append(p) or f"told {len(asked)}")

    def tell(message):
        return alert_worker._narrate_batch([ServiceAlert(service="scout", kind="log", level="ERROR", message=message)])
    assert [tell("event=page_failed id=1"), tell("event=page_failed id=2"), tell("event=other")] == ["told 1", "told 1", "told 2"]


@pytest.mark.unit
def test_no_answer_is_not_kept(monkeypatch):
    monkeypatch.setattr(alert_worker, "_told", {})
    monkeypatch.setattr(alert_worker.oracle_watch, "is_offline", lambda: False)
    answers = iter(["", "now"])
    monkeypatch.setattr(alert_worker.oracle_client, "analyze", lambda p, voice=False: next(answers))
    assert [alert_worker._tell("x", "p"), alert_worker._tell("x", "p"), alert_worker._tell("x", "p")] == ["", "now", "now"]
