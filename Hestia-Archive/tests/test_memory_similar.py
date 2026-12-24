"""Memory similarity search ranks inside Postgres (docs/work/2026-11-06-memory-search-in-db).

Unit tests cover the guards that answer before any query; the live test needs ``ARCHIVE_TEST_PG_URL``
(a Postgres with pgvector, e.g. the cloud bench) and is skipped otherwise.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

_ARCHIVE_ROOT = Path(__file__).parents[1]
if str(_ARCHIVE_ROOT) not in sys.path:
    sys.path.insert(0, str(_ARCHIVE_ROOT))

from app.routers.memory import search_similar_memories  # noqa: E402

URL = os.getenv("ARCHIVE_TEST_PG_URL", "")


def _vec(*head: float) -> list[float]:
    return list(head) + [0.0] * (768 - len(head))


@pytest.mark.unit
def test_missing_or_bad_embedding_is_400():
    for body in ({}, {"embedding": []}, {"embedding": "x"}, {"embedding": ["a"] * 768}):
        with pytest.raises(HTTPException) as exc:
            search_similar_memories(body, db=MagicMock())
        assert exc.value.status_code == 400


@pytest.mark.unit
def test_wrong_size_or_zero_vector_returns_nothing_without_query():
    db = MagicMock()
    assert search_similar_memories({"embedding": [0.1, 0.2, 0.3]}, db=db) == []
    assert search_similar_memories({"embedding": _vec()}, db=db) == []
    db.query.assert_not_called()


@pytest.mark.unit
def test_the_control_state_is_no_memory():
    """«Active preferences» and «What do you remember» showed the JSON of when and how the assistant writes."""
    from app.routers.memory import _similar, get_active_preferences

    def asked(call) -> str:                 # the conditions given to the database, whatever the vector column is
        q = MagicMock()
        q.filter.return_value = q.options.return_value = q
        call(MagicMock(query=MagicMock(return_value=q)))
        return " ".join(str(a) for c in q.filter.call_args_list for a in c.args)

    assert "domain IS DISTINCT FROM" in asked(lambda db: get_active_preferences(limit=5, db=db))
    assert "domain IS DISTINCT FROM" in asked(lambda db: _similar(db, MagicMock(), {}))
    assert "DISTINCT" not in asked(lambda db: get_active_preferences(domain="user_controls", limit=5, db=db))


@pytest.mark.integration
@pytest.mark.skipif(not URL, reason="needs ARCHIVE_TEST_PG_URL")
def test_ranking_filters_and_similarity_on_postgres():
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker

    from app import models, schema

    engine = create_engine(URL)
    schema.migrate(engine)
    db = sessionmaker(bind=engine)()
    try:
        db.execute(text("DELETE FROM user_preferences WHERE fact LIKE 'simtest:%'"))
        rows = [
            ("simtest:same", _vec(1.0, 0.0), "skill", "calendar", True),
            ("simtest:near", _vec(1.0, 1.0), "skill", "general", True),
            ("simtest:far", _vec(0.0, 1.0), "skill", "calendar", True),
            ("simtest:off", _vec(1.0, 0.0), "skill", "calendar", False),
            ("simtest:other-class", _vec(1.0, 0.0), "durable_user_preference", "calendar", True),
            ("simtest:other-domain", _vec(1.0, 0.0), "skill", "expenses", True),
            ("simtest:zero", _vec(), "skill", "calendar", True),
        ]
        for fact, emb, cls, dom, active in rows:
            db.add(models.UserPreference(fact=fact, embedding=emb, memory_class=cls, domain=dom, is_active=active))
        db.commit()

        out = search_similar_memories({"embedding": _vec(2.0, 0.0), "memory_class": "skill",
                                       "domain": "calendar", "limit": 5}, db=db)
        facts = [r["fact"] for r in out if r["fact"].startswith("simtest:")]
        assert facts == ["simtest:same", "simtest:near", "simtest:far"]
        sims = {r["fact"]: r["_similarity"] for r in out}
        assert sims["simtest:same"] == 1.0
        assert sims["simtest:near"] == pytest.approx(0.7071, abs=1e-4)
        assert sims["simtest:far"] == 0.0

        top = search_similar_memories({"embedding": _vec(1.0, 0.0), "memory_class": "skill",
                                       "domain": "calendar", "limit": 1}, db=db)
        assert [r["fact"] for r in top] == ["simtest:same"]
    finally:
        db.rollback()
        db.execute(text("DELETE FROM user_preferences WHERE fact LIKE 'simtest:%'"))
        db.commit()
        db.close()
        engine.dispose()


@pytest.mark.integration
@pytest.mark.skipif(not URL, reason="needs ARCHIVE_TEST_PG_URL")
def test_vectors_made_again_change_nothing_else_on_postgres():
    """Another memory model: memories, passages and documents get its vector, the rest of the row stays as it is."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app import models, schema, schemas
    from app.routers.documents import set_vectors, stale_vectors
    from app.routers.memory import get_active_preferences, set_memory_vectors

    engine = create_engine(URL)
    schema.migrate(engine)
    db = sessionmaker(bind=engine)()
    doc_id = "vectest-doc"

    def clean():
        db.rollback()
        db.query(models.UserPreference).filter(models.UserPreference.fact == "vectest:memory").delete()
        db.query(models.DocumentChunk).filter(models.DocumentChunk.document_id == doc_id).delete()
        db.query(models.DocumentRecord).filter(models.DocumentRecord.document_id == doc_id).delete()
        db.commit()
    try:
        clean()
        memory = models.UserPreference(fact="vectest:memory", domain="general", memory_class="vectest", is_active=True)
        db.add(memory)
        db.add(models.DocumentRecord(document_id=doc_id, session_id="vectest", mime_type="text/plain", title="Bill", extracted_text="x" * 900, embedding=_vec(1.0),
                                     embedding_model="old"))
        db.flush()
        db.add(models.DocumentChunk(document_id=doc_id, chunk_index=0, chunk_text="part", embedding=_vec(1.0),
                                    embedding_model="new"))
        db.commit()
        before = memory.updated_at

        item = {"embedding": _vec(1.0), "embedding_model": "new"}
        assert set_memory_vectors(schemas.VectorUpdate(items=[
            {**item, "id": memory.id, "domains": ["clothing", "work"]},
            {**item, "id": memory.id, "embedding": [1.0]}]), db=db) == {"updated": 1}     # the wrong size is refused
        db.refresh(memory)
        assert (memory.domain, memory.domains, memory.embedding_model) == ("clothing", ["clothing", "work"], "new")
        assert memory.updated_at == before
        row = get_active_preferences(memory_class="vectest", db=db)[0]
        assert row["embedding_model"] == "new" and "embedding" not in row

        assert [r for r in stale_vectors("new", "chunk", db=db) if r["title"] == "Bill"] == []
        old = [r for r in stale_vectors("new", "document", limit=100, db=db) if r["title"] == "Bill"]
        assert len(old) == 1 and len(old[0]["text"]) == 400
        assert set_vectors(schemas.VectorUpdate(kind="document", items=[{**item, "id": old[0]["id"]}]),
                           db=db) == {"updated": 1}
        assert [r for r in stale_vectors("new", "document", limit=100, db=db) if r["title"] == "Bill"] == []
    finally:
        clean()
        db.close()
        engine.dispose()
