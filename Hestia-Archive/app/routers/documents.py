"""Document storage and RAG retrieval endpoints."""
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, text
from sqlalchemy.orm import Session, defer

from .. import models, schemas, database, vectors

router = APIRouter(prefix="/api/documents", tags=["documents"])


def _fit_vector(vec, column):
    """Keep a vector only if it matches the pgvector column size: a mismatched
    embedding model used to make the whole document insert fail."""
    if not vec:
        return None
    dims = column.type.dim
    if len(vec) != dims:
        import logging
        logging.getLogger("hestia_archive").warning(
            "[🔄] event=document_vector_dim_mismatch got=%d expected=%d (stored without vector)", len(vec), dims)
        return None
    return vec


@router.post("", response_model=schemas.DocumentRead)
def store_document(
    doc: schemas.DocumentIngest, db: Session = Depends(database.get_db)
):
    """Ingest a document with pre-computed chunks. Idempotent on document_id."""
    existing = db.query(models.DocumentRecord).filter(
        models.DocumentRecord.document_id == doc.document_id
    ).first()
    if existing:
        return existing

    db_doc = models.DocumentRecord(
        document_id=doc.document_id,
        session_id=doc.session_id,
        chat_id=doc.chat_id,
        filename=doc.filename,
        mime_type=doc.mime_type,
        file_size_bytes=doc.file_size_bytes,
        file_hash=doc.file_hash,
        title=doc.title,
        summary=doc.summary,
        extracted_text=doc.extracted_text,
        embedding=_fit_vector(doc.embedding, models.DocumentRecord.embedding),
        embedding_model=vectors.tag(_fit_vector(doc.embedding, models.DocumentRecord.embedding), doc.embedding_model),
        is_permanent=doc.is_permanent,
        domain=doc.domain or "documents",
        tags=doc.tags,
        chunk_count=len(doc.chunks),
    )
    db.add(db_doc)
    for chunk in doc.chunks:
        db.add(models.DocumentChunk(
            document_id=doc.document_id,
            chunk_index=chunk.chunk_index,
            chunk_text=chunk.chunk_text,
            embedding=_fit_vector(chunk.embedding, models.DocumentChunk.embedding),
            embedding_model=vectors.tag(_fit_vector(chunk.embedding, models.DocumentChunk.embedding),
                                        chunk.embedding_model or doc.embedding_model),
        ))
    db.commit()
    db.refresh(db_doc)
    return db_doc


@router.get("", response_model=List[schemas.DocumentRead])
def list_documents(
    session_id: Optional[str] = None,
    chat_id: Optional[str] = None,
    is_permanent: Optional[bool] = None,
    domain: Optional[str] = None,
    limit: int = 50,
    db: Session = Depends(database.get_db),
):
    """List documents with optional session / chat / permanence / domain filters."""
    q = db.query(models.DocumentRecord)
    if session_id:
        q = q.filter(models.DocumentRecord.session_id == session_id)
    if chat_id:
        q = q.filter(models.DocumentRecord.chat_id == chat_id)
    if is_permanent is not None:
        q = q.filter(models.DocumentRecord.is_permanent == is_permanent)
    if domain:
        q = q.filter(models.DocumentRecord.domain == domain.lower().strip())
    return q.order_by(models.DocumentRecord.created_at.desc()).limit(max(1, min(limit, 200))).all()


# Before the routes with {document_id}: «prune» would be read as the id of a document.
@router.delete("/prune")
def prune_documents(
    req: schemas.DocumentPruneRequest,
    db: Session = Depends(database.get_db),
):
    """Bulk-delete non-permanent documents that are stale and rarely accessed.

    A document is pruned when is_permanent=False AND it is older than
    idle_days AND access_count ≤ max_access_count.  Pass dry_run=true to
    preview without committing.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=req.idle_days)
    q = db.query(models.DocumentRecord).filter(
        models.DocumentRecord.is_permanent == False,  # noqa: E712
        models.DocumentRecord.access_count <= req.max_access_count,
        or_(
            models.DocumentRecord.last_accessed_at < cutoff,
            models.DocumentRecord.last_accessed_at.is_(None),
        ),
        models.DocumentRecord.created_at < cutoff,
    )
    candidates = q.all()
    candidate_ids = [doc.document_id for doc in candidates]

    if req.dry_run:
        return {"dry_run": True, "would_delete": len(candidate_ids), "document_ids": candidate_ids}

    if candidate_ids:
        db.query(models.DocumentChunk).filter(
            models.DocumentChunk.document_id.in_(candidate_ids)
        ).delete(synchronize_session=False)
        db.query(models.DocumentRecord).filter(
            models.DocumentRecord.document_id.in_(candidate_ids)
        ).delete(synchronize_session=False)
        db.commit()

    return {"dry_run": False, "deleted": len(candidate_ids), "document_ids": candidate_ids}


@router.get("/{document_id}", response_model=schemas.DocumentRead)
def get_document(document_id: str, db: Session = Depends(database.get_db)):
    """Return a single document by its UUID."""
    doc = db.query(models.DocumentRecord).filter(
        models.DocumentRecord.document_id == document_id
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return doc


@router.delete("/{document_id}")
def delete_document(document_id: str, db: Session = Depends(database.get_db)):
    """Delete a document and all its associated chunks."""
    doc = db.query(models.DocumentRecord).filter(
        models.DocumentRecord.document_id == document_id
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    db.query(models.DocumentChunk).filter(
        models.DocumentChunk.document_id == document_id
    ).delete()
    db.delete(doc)
    db.commit()
    return {"status": "deleted", "document_id": document_id}


@router.patch("/{document_id}/permanent")
def update_document_permanent(
    document_id: str,
    update: schemas.DocumentPermanentUpdate,
    db: Session = Depends(database.get_db),
):
    """Toggle permanent / temporary status of a document."""
    doc = db.query(models.DocumentRecord).filter(
        models.DocumentRecord.document_id == document_id
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    doc.is_permanent = update.is_permanent
    db.commit()
    return {"document_id": document_id, "is_permanent": doc.is_permanent}


@router.get("/vectors/stale")
def stale_vectors(model: str, kind: str = "chunk", after: int = 0, limit: int = 20,
                  db: Session = Depends(database.get_db)):
    """Passages (``kind=chunk``) or documents (``kind=document``) whose vector was not made by *model*, by id from
    *after*, with the texts Oracle needs to make it again."""
    limit = max(1, min(limit, 100))
    doc = models.DocumentRecord
    if kind == "document":
        rows = db.query(doc).options(defer(doc.embedding)).filter(
            doc.id > after, doc.embedding_model.is_distinct_from(model)).order_by(doc.id).limit(limit).all()
        return [{"id": d.id, "title": d.title, "filename": d.filename, "summary": d.summary,
                 "text": (d.extracted_text or "")[:400]} for d in rows]
    chunk = models.DocumentChunk
    rows = (db.query(chunk.id, chunk.chunk_text, doc.title, doc.filename, doc.summary)
            .join(doc, doc.document_id == chunk.document_id)
            .filter(chunk.id > after, chunk.embedding_model.is_distinct_from(model))
            .order_by(chunk.id).limit(limit).all())
    return [{"id": i, "title": t, "filename": f, "summary": s, "text": c} for i, c, t, f, s in rows]


@router.put("/vectors")
def set_vectors(req: schemas.VectorUpdate, db: Session = Depends(database.get_db)):
    """Vectors made again by another memory model; the document itself does not change."""
    table = models.DocumentRecord if req.kind == "document" else models.DocumentChunk
    done = 0
    for item in req.items:
        if not _fit_vector(item.embedding, table.embedding):
            continue
        values = {"embedding": item.embedding, "embedding_model": vectors.tag(item.embedding, item.embedding_model)}
        if req.kind == "document":
            values["updated_at"] = models.DocumentRecord.updated_at
        done += db.query(table).filter(table.id == item.id).update(values, synchronize_session=False)
    db.commit()
    return {"updated": done}


@router.post("/search", response_model=List[schemas.DocumentSearchResult])
def search_document_chunks(
    req: schemas.DocumentSearchRequest,
    db: Session = Depends(database.get_db),
):
    """Semantic search over document chunks using L2 vector distance.

    Returns at most 2 chunks per document to avoid flooding context.
    Optionally tracks access stats when *track_access* is True.
    """
    dist = vectors.distance(models.DocumentChunk.embedding, models.DocumentChunk.embedding_model,
                            query_vectors=req.query_vectors, untagged_model=req.untagged_model or "",
                            query_vector=req.query_vector)
    if dist is None:
        return []

    dist_col = dist.label("distance")
    q = (
        db.query(models.DocumentChunk, models.DocumentRecord, dist_col)
        .join(models.DocumentRecord, models.DocumentRecord.document_id == models.DocumentChunk.document_id)
        .filter(models.DocumentChunk.embedding.isnot(None))
        .filter(dist.isnot(None))
    )
    if req.session_id:
        q = q.filter(models.DocumentRecord.session_id == req.session_id)
    if req.chat_id:
        q = q.filter(models.DocumentRecord.chat_id == req.chat_id)
    if req.is_permanent is not None:
        q = q.filter(models.DocumentRecord.is_permanent == req.is_permanent)
    if req.domain:
        q = q.filter(models.DocumentRecord.domain ==
                     req.domain.lower().strip())

    rows = q.order_by(text("distance")).limit(req.limit * 4).all()

    results: list[schemas.DocumentSearchResult] = []
    per_doc_count: dict[str, int] = {}
    accessed_ids: set[str] = set()

    for chunk, doc, distance in rows:
        dist_f = float(distance)
        if dist_f > req.threshold:
            break
        doc_id = chunk.document_id
        if per_doc_count.get(doc_id, 0) >= 2:
            continue
        results.append(schemas.DocumentSearchResult(
            document_id=doc_id,
            title=doc.title,
            summary=doc.summary,
            chunk_text=chunk.chunk_text,
            chunk_index=chunk.chunk_index,
            distance=dist_f,
            is_permanent=doc.is_permanent,
            domain=doc.domain or "documents",
            tags=doc.tags,
            created_at=doc.created_at,
            last_accessed_at=doc.last_accessed_at,
            access_count=doc.access_count or 0,
        ))
        per_doc_count[doc_id] = per_doc_count.get(doc_id, 0) + 1
        accessed_ids.add(doc_id)
        if len(results) >= req.limit:
            break

    if req.track_access and accessed_ids:
        now = datetime.now(timezone.utc)
        db.query(models.DocumentRecord).filter(
            models.DocumentRecord.document_id.in_(accessed_ids)
        ).update(
            {"last_accessed_at": now,
                "access_count": models.DocumentRecord.access_count + 1},
            synchronize_session=False,
        )
        db.commit()

    return results
