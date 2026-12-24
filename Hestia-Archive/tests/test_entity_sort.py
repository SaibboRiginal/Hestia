"""Search results in order: unknown values last in both directions, the first number of a text, dates as text."""
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.modules.setdefault("pgvector", MagicMock())
sys.modules.setdefault("pgvector.sqlalchemy", MagicMock())
pytest.importorskip("sqlalchemy")


@pytest.mark.unit
@pytest.mark.parametrize("text,value", [("350.000 €", 350000), ("350 000", 350000), ("85 m2", 85), ("1,5", 1.5),
                                        ("1.234,56", 1234.56), ("on request", None), (True, None), (-3, -3), ("120-150", 120)])
def test_first_number(text, value):
    from app.routers.entities import _to_number
    assert _to_number(text) == value


@pytest.mark.unit
def test_rows_without_the_value_go_last():
    from app.routers.entities import _sorted
    rows = [{"n": "?"}, {"n": "b", "price": "200.000"}, {"n": "a", "price": 90000}, {"n": "c", "price": None}]
    assert [r["n"] for r in _sorted(rows, "price", False)] == ["a", "b", "?", "c"]
    assert [r["n"] for r in _sorted(rows, "price", True)] == ["b", "a", "?", "c"]


@pytest.mark.unit
def test_dates_are_sorted_as_dates():
    from app.routers.entities import _sorted
    rows = [{"seen": "2026-12-02"}, {"seen": "2026-01-30"}, {"seen": "2026-11-15"}]
    assert [r["seen"][5:7] for r in _sorted(rows, "seen", False)] == ["01", "11", "12"]


@pytest.mark.unit
def test_prune_is_not_the_id_of_a_document():
    from app.routers import documents
    paths = [r.path for r in documents.router.routes if "DELETE" in r.methods]
    assert paths.index("/api/documents/prune") < paths.index("/api/documents/{document_id}")
