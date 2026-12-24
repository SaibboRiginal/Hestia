"""Self care on the home and on the path of the day (docs/work/2026-12-24-day-in-one-tap)."""
from datetime import timedelta

import pytest

from app.core.day import SelfcareDay

from .test_hygieia import _evening, hy  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


def test_a_routine_is_a_step_done_in_one_tap(hy):  # noqa: F811
    r, *_ = _evening(hy)
    day = SelfcareDay(hy, "/api/selfcare")
    s = next(x for x in day.steps(hy.today()) if x["id"] == f"routine:{r['id']}")
    assert s["state"] == "open" and s["slot"] == "evening" and s["do"]["path"].endswith(r["id"]) and s["undo"] and s["skip"]
    hy.log_routine(r["id"])
    s = next(x for x in day.steps(hy.today()) if x["id"] == f"routine:{r['id']}")
    assert s["state"] == "done" and s["at"]


def test_a_skipped_routine_leaves_no_trace(hy):  # noqa: F811
    r, *_ = _evening(hy)
    hy.log_routine(r["id"], status="skipped")
    assert SelfcareDay(hy, "/api/selfcare").steps(hy.today()) == []


def test_tile_counts_the_steps(hy):  # noqa: F811
    day = SelfcareDay(hy, "/api/selfcare")
    assert day.tile()["done"] is False
    r, *_ = _evening(hy)
    assert day.tile()["figure"]["kind"] == "ring" and day.tile()["figure"]["at"] == 0
    hy.log_routine(r["id"])
    assert day.tile()["done"] is True
