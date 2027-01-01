"""Emails an older reader went through go back in the queue once (docs/work/2026-12-31-all-listing-data)."""
from __future__ import annotations

from types import SimpleNamespace as Row
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.unit


def test_only_what_an_older_reader_read_is_reopened():
    pytest.importorskip("sqlalchemy")
    from app.routers.archive import read_again
    rows = [Row(payload=p, is_evaluated=True) for p in (
        {"ai_evaluation": {"status": "parsed"}}, {"ai_evaluation": {"reader": 1}}, {"ai_evaluation": {"reader": 2}}, {})]
    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = rows
    assert read_again("real_estate", 2, db)["reopened"] == 3
    assert [r.is_evaluated for r in rows] == [False, False, True, False]
    assert read_again("real_estate", 0, db)["reopened"] == 0


@pytest.mark.parametrize("replace, left", [(False, {"url": "u", "price": 1, "seen": 2}), (True, {"url": "u", "seen": 2})])
def test_a_replaced_payload_leaves_nothing_of_the_old_one(replace, left):
    pytest.importorskip("sqlalchemy")
    from app.routers.entities import upsert_entity
    from app.schemas import EntityUpsert
    row = Row(status="active", payload={"url": "u", "price": 1}, embedding=[1.0], embedding_model="m")
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = row
    upsert_entity(EntityUpsert(entity_id="u", domain="d", status="forgotten", payload={"url": "u", "seen": 2}, replace=replace), db)
    assert (row.payload, row.status, row.embedding) == (left, "forgotten", None if replace else [1.0])
