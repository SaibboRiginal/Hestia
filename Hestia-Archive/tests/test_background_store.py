"""What the assistant did in the background: rows written once, words emptied before the rows
(docs/work/2027-01-01-what-i-am-doing). The real router on an in-memory SQLite."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

_ARCHIVE_ROOT = Path(__file__).parents[1]
if str(_ARCHIVE_ROOT) not in sys.path:
    sys.path.insert(0, str(_ARCHIVE_ROOT))
sys.modules.setdefault("pgvector", MagicMock())
sys.modules.setdefault("pgvector.sqlalchemy", MagicMock())

sqlalchemy = pytest.importorskip("sqlalchemy")
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.dialects.postgresql import JSONB  # noqa: E402
from sqlalchemy.ext.compiler import compiles  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

BASE = "/api/background-store/calls"


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(_type, _compiler, **_kw):
    return "JSON"


@pytest.fixture
def client():
    from app import database, models
    from app.routers import background_store

    engine = sqlalchemy.create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    models.Base.metadata.create_all(bind=engine, tables=[models.BackgroundCall.__table__])
    session = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    def _db():
        db = session()
        try:
            yield db
        finally:
            db.close()

    app = FastAPI()
    app.include_router(background_store.router)
    app.dependency_overrides[database.get_db] = _db
    return TestClient(app)


def _row(uid: str, days_ago: float = 0, **kw) -> dict:
    at = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return {"uid": uid, "job": f"j-{uid}", "at": at.isoformat(), "module": "scout", "use_case": "scout.listings",
            "provider": "ollama", "model": "m", "said": "three rooms", "words": {"asked": "read", "answer": "three rooms"}, **kw}


@pytest.mark.api
class TestBackgroundStore:
    def test_a_day_has_no_words_and_a_job_has_them(self, client):
        assert client.post(BASE, json={"rows": [_row("a"), _row("b", job="j-a")]}).json()["written"] == 2
        day = client.get(BASE).json()["rows"]
        assert {r["uid"] for r in day} == {"a", "b"} and all("words" not in r for r in day)
        job = client.get(BASE, params={"job": "j-a"}).json()["rows"]
        assert len(job) == 2 and job[0]["words"]["answer"] == "three rooms"

    def test_the_same_row_twice_is_one(self, client):
        client.post(BASE, json={"rows": [_row("a")]})
        assert client.post(BASE, json={"rows": [_row("a"), _row("a")]}).json()["written"] == 0
        assert len(client.get(BASE).json()["rows"]) == 1

    def test_words_go_first_then_the_row(self, client):
        client.post(BASE, json={"rows": [_row("new"), _row("old", 10), _row("gone", 100)], "words_days": 365, "retention_days": 365})
        out = client.post(BASE, json={"rows": [], "words_days": 7, "retention_days": 90}).json()
        assert out["removed"] == 1
        assert client.get(BASE, params={"job": "j-old"}).json()["rows"][0]["words"] is None
        assert client.get(BASE, params={"job": "j-new"}).json()["rows"][0]["words"]["asked"] == "read"
        assert client.post(BASE, json={"rows": []}).json()["emptied"] == 0     # already empty: not written again

    def test_between_two_moments(self, client):
        client.post(BASE, json={"rows": [_row("a"), _row("b", 2)]})
        since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        assert [r["uid"] for r in client.get(BASE, params={"since": since}).json()["rows"]] == ["a"]
        assert [r["uid"] for r in client.get(BASE, params={"until": since}).json()["rows"]] == ["b"]
