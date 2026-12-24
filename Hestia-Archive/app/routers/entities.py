"""Entity CRUD, domain discovery, and hybrid search engine."""
import logging
import re
from datetime import datetime, timezone
from typing import Any, List, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import String, cast, desc, or_
from sqlalchemy.orm import Session

from hestia_common.errors import why

from .. import models, schemas, database, vectors

logger = logging.getLogger("hestia_archive.entities")

router = APIRouter(tags=["entities"])
_DATE_LIKE = re.compile(r"\d{4}-\d{2}-\d{2}")


# ── JSON nested-key helpers ───────────────────────────────────────────────────

def _find_nested_key(data: dict, target_key: str) -> Any:
    """Search recursively for *target_key* in a nested dict."""
    if target_key in data:
        return data[target_key]
    for value in data.values():
        if isinstance(value, dict):
            result = _find_nested_key(value, target_key)
            if result is not None:
                return result
    return None


def _find_nested_path(data: dict, target_path: str) -> Any:
    """Traverse a dot-separated path in a nested dict."""
    current = data
    for segment in target_path.split("."):
        if not isinstance(current, dict) or segment not in current:
            return None
        current = current[segment]
    return current


def _to_number(value: Any) -> float | None:
    """Lenient numeric parse: 350000, "350000", "350.000 €", "1,5". None if not numeric.
    (A single unparsable value used to raise and turn the whole search into a 500.)"""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    joined = re.sub(r"(?<=\d)[\s'’\u00a0](?=\d{3}(?!\d))", "", str(value))      # 350 000 → 350000
    found = re.search(r"-?\d[\d.,]*", joined)                                  # the first number: «85 m2» is 85, not 852
    if not found:
        return None
    text = found[0].rstrip(".,")
    if "," in text and "." in text:          # 1.234,56 -> 1234.56
        text = text.replace(".", "").replace(",", ".")
    elif text.count(".") > 1 or (text.count(".") == 1 and len(text.split(".")[1]) == 3):
        text = text.replace(".", "")          # 350.000 -> 350000
    else:
        text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def _sorted(rows: list[dict], key: str, reverse: bool) -> list[dict]:
    """By number when the field holds numbers, else by text (dates, names). Rows without the field go last in both
    directions: «cheapest first» must not start with the houses whose price is unknown."""
    values = [(_find_nested_key(r, key), r) for r in rows]
    known = [(v, r) for v, r in values if v not in (None, "")]
    numbers = [(_to_number(v), r) for v, r in known if not _DATE_LIKE.match(str(v))]
    numbers = [(n, r) for n, r in numbers if n is not None]
    pairs = numbers if len(numbers) * 2 >= len(known) else [(str(v).casefold(), r) for v, r in known]
    done = {id(r) for _, r in pairs}
    return [r for _, r in sorted(pairs, key=lambda p: p[0], reverse=reverse)] + [r for r in rows if id(r) not in done]


# ── Domain / schema discovery ─────────────────────────────────────────────────

@router.get("/api/domains")
def get_available_domains(db: Session = Depends(database.get_db)):
    """Return the distinct domain names present in the entity table."""
    rows = db.query(models.EntityRecord.domain).distinct().all()
    return [r[0] for r in rows if r[0]]


@router.get("/api/schemas")
def get_domain_schemas(db: Session = Depends(database.get_db)):
    """Return the payload field names for one representative entity per domain."""
    rows = db.query(models.EntityRecord.domain).distinct().all()
    result = {}
    for (domain,) in rows:
        entity = (
            db.query(models.EntityRecord)
            .filter(models.EntityRecord.domain == domain)
            .order_by(models.EntityRecord.id.desc())
            .first()
        )
        if entity and entity.payload:
            result[domain] = list(entity.payload.keys())
    return result


# ── Entity CRUD ───────────────────────────────────────────────────────────────

@router.post("/api/entities", response_model=schemas.EntityResponse)
def upsert_entity(entity: schemas.EntityUpsert, db: Session = Depends(database.get_db)):
    """Upsert an entity with intelligent payload merging."""
    db_entity = db.query(models.EntityRecord).filter(
        models.EntityRecord.entity_id == entity.entity_id
    ).first()

    if db_entity:
        db_entity.status = entity.status
        if db_entity.payload and entity.payload:
            merged = dict(db_entity.payload)
            for key, new_val in entity.payload.items():
                old_val = merged.get(key)
                if new_val is None or new_val == "":
                    if old_val is not None:
                        merged[key] = old_val
                elif key == "summary" and isinstance(new_val, str) and isinstance(old_val, str):
                    merged[key] = new_val if len(
                        new_val) > len(old_val) else old_val
                elif key == "specs" and isinstance(old_val, dict) and isinstance(new_val, dict):
                    specs = dict(old_val)
                    specs.update(
                        {k: v for k, v in new_val.items() if v is not None})
                    merged[key] = specs
                elif key == "location" and isinstance(new_val, dict) and new_val.get("lat") is not None:
                    if not isinstance(old_val, dict) or old_val.get("lat") is None:
                        merged[key] = new_val
                else:
                    merged[key] = new_val
            db_entity.payload = merged
        else:
            db_entity.payload = entity.payload
        if entity.embedding:
            db_entity.embedding = entity.embedding
            db_entity.embedding_model = entity.embedding_model
    else:
        db_entity = models.EntityRecord(**entity.model_dump())
        db.add(db_entity)

    db.commit()
    db.refresh(db_entity)
    return db_entity


@router.get("/api/entities")
def get_active_entities(
    domain: Optional[str] = None, db: Session = Depends(database.get_db)
):
    """Return all active entities, optionally filtered by domain."""
    q = db.query(models.EntityRecord).filter(
        models.EntityRecord.status == "active")
    if domain:
        q = q.filter(models.EntityRecord.domain == domain)
    return [{"url": e.entity_id, **dict(e.payload)} for e in q.all()]


@router.get("/api/entities/records", response_model=List[schemas.EntityResponse])
def get_entity_records(
    domain: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 500,
    include_embedding: bool = True,
    db: Session = Depends(database.get_db),
):
    """Return paginated raw entity rows with optional domain/status filters.
    ``include_embedding=false`` drops the vectors (a module UI listing rows needs only payload + dates)."""
    q = db.query(models.EntityRecord)
    if domain:
        q = q.filter(models.EntityRecord.domain == domain)
    if status:
        q = q.filter(models.EntityRecord.status == status)
    rows = q.order_by(models.EntityRecord.updated_at.desc()).limit(max(1, min(limit, 5000))).all()
    if include_embedding:
        return rows
    return [{"id": r.id, "entity_id": r.entity_id, "domain": r.domain, "status": r.status, "payload": r.payload,
             "created_at": r.created_at, "updated_at": r.updated_at, "embedding": None} for r in rows]


# ── Hybrid search (vector + SQL filters) ─────────────────────────────────────

@router.post("/api/entities/search")
def search_entities(req: schemas.AdvancedSearchRequest, db: Session = Depends(database.get_db)):
    """Hybrid search: SQL hard filters → vector reranking → Python numeric filters."""
    try:
        q = db.query(models.EntityRecord).filter(
            models.EntityRecord.status == "active")

        if req.domain and req.domain != "general":
            q = q.filter(models.EntityRecord.domain == req.domain)

        # SQL text filters (ilike on the JSON blob)
        if req.filters:
            for key, value in req.filters.items():
                if isinstance(value, list):
                    conditions = [
                        cast(models.EntityRecord.payload,
                             String).ilike(f"%{str(v)}%")
                        for v in value
                    ]
                    q = q.filter(or_(*conditions))
                else:
                    q = q.filter(
                        cast(models.EntityRecord.payload,
                             String).ilike(f"%{str(value)}%")
                    )

        # Vector ordering (semantic reranking), each row against the query of its own model (app/vectors.py).
        # A vector of the wrong size used to raise inside pgvector -> 500 -> no results at all: it is skipped.
        dist = vectors.distance(models.EntityRecord.embedding, models.EntityRecord.embedding_model,
                                query_vectors=req.query_vectors, untagged_model=req.untagged_model or "",
                                query_vector=req.query_vector)
        if req.query_vector and dist is None:
            import logging
            logging.getLogger("hestia_archive").warning(
                "[🔄] event=search_vector_dim_mismatch got=%d expected=%d (vector ordering skipped)",
                len(req.query_vector), models.EntityRecord.embedding.type.dim)
        if dist is not None:
            q = q.order_by(dist.asc().nulls_last(), desc(models.EntityRecord.id))
        else:
            q = q.order_by(desc(models.EntityRecord.id))

        # Numeric filters run in Python, so fetch a wider window first: a fixed
        # LIMIT 100 used to drop matches older than the 100 newest rows.
        numeric = bool(req.filters_gt or req.filters_lt)
        window = min(5000, max(req.limit * 20, 1000)) if numeric else max(100, req.limit)
        db_results = q.limit(window).all()
        output = []
        for e in db_results:
            item = {"url": e.entity_id, **dict(e.payload)}
            if req.filters_gt and not all(
                (n := _to_number(_find_nested_key(item, k))) is not None and n > float(v)
                for k, v in req.filters_gt.items()
            ):
                continue
            if req.filters_lt and not all(
                (n := _to_number(_find_nested_key(item, k))) is not None and n < float(v)
                for k, v in req.filters_lt.items()
            ):
                continue
            output.append(item)

        if req.sort_by and output:
            output = _sorted(output, req.sort_by, req.sort_order == "desc")

        return output[: req.limit]

    except Exception as exc:
        logger.exception("event=entities_search_failed")        # the answer must not carry the SQL
        raise HTTPException(status_code=500, detail=why(exc)) from exc


# ── Maintenance ───────────────────────────────────────────────────────────────

@router.post("/api/entities/cleanup", response_model=schemas.EntityCleanupResponse)
def cleanup_entities(req: schemas.EntityCleanupRequest, db: Session = Depends(database.get_db)):
    """Delete entity records that are missing required fields."""
    q = db.query(models.EntityRecord).filter(
        or_(models.EntityRecord.domain.is_(None), models.EntityRecord.domain != TRASH_DOMAIN))
    if req.domain:
        q = q.filter(models.EntityRecord.domain == req.domain)

    records = q.order_by(models.EntityRecord.updated_at.desc()).limit(
        max(1, min(req.delete_limit, 5000))
    ).all()

    to_delete = []
    for record in records:
        payload = dict(record.payload or {})
        invalid = (
            (req.require_created_at and record.created_at is None)
            or not (record.entity_id or "").strip()
        )
        if not invalid:
            for field in req.required_fields:
                val = _find_nested_path(payload, field)
                if val is None or (isinstance(val, str) and not val.strip()):
                    invalid = True
                    break
        if invalid:
            to_delete.append(record)

    sampled_ids = [r.entity_id for r in to_delete[:50] if r.entity_id]
    if not req.dry_run:
        if req.trash_key and to_delete:
            _put_in_trash(db, req.trash_key, to_delete)
        for r in to_delete:
            db.delete(r)
        db.commit()

    return schemas.EntityCleanupResponse(
        scanned=len(records),
        deleted=0 if req.dry_run else len(to_delete),
        sampled_deleted_ids=sampled_ids,
        dry_run=req.dry_run,
    )


@router.post("/api/module/maintenance/reconcile", response_model=schemas.ModuleMaintenanceResponse)
def module_maintenance_reconcile(req: schemas.ModuleMaintenanceRequest, db: Session = Depends(database.get_db)):
    """Run a generic maintenance reconcile pass over Archive entities."""
    metadata = req.metadata if isinstance(req.metadata, dict) else {}
    domain = req.domain
    if not domain and isinstance(metadata.get("domain"), str):
        domain = metadata.get("domain")

    required_fields = list(req.required_fields or [])
    if not required_fields and isinstance(metadata.get("required_fields"), list):
        required_fields = metadata.get("required_fields")

    require_created_at = bool(req.require_created_at)
    if "require_created_at" in metadata:
        require_created_at = bool(metadata.get("require_created_at"))

    delete_limit = int(req.delete_limit or 500)
    if "delete_limit" in metadata:
        delete_limit = int(metadata.get("delete_limit") or delete_limit)

    task_id = str(req.task_id or uuid4())
    cleanup_req = schemas.EntityCleanupRequest(
        trash_key=task_id,
        domain=domain,
        required_fields=[str(item)
                         for item in required_fields if str(item).strip()],
        require_created_at=require_created_at,
        delete_limit=max(1, min(delete_limit, 5000)),
        dry_run=req.dry_run,
    )
    cleanup_result = cleanup_entities(cleanup_req, db)

    deleted = int(cleanup_result.deleted or 0)
    scanned = int(cleanup_result.scanned or 0)
    summary = (
        f"Archive reconcile completed: scanned={scanned}, "
        f"deleted={deleted}, dry_run={req.dry_run}."
    )

    return schemas.ModuleMaintenanceResponse(
        status="ok",
        service="archive",
        dry_run=req.dry_run,
        task_id=task_id,
        executed_at=datetime.now(timezone.utc),
        retriable=True,
        summary=summary,
        mutation_count=deleted,
        details={**cleanup_result.model_dump(), "undo_available": deleted > 0},
    )


# Undo of a maintenance pass: deleted rows are kept in one trash entity per task (domain TRASH_DOMAIN)
# and put back on request, so «Undo repair» really restores what the reconcile removed.
TRASH_DOMAIN = "archive_trash"


def _trash_id(task_id: str) -> str:
    return f"trash:{task_id}"


def _put_in_trash(db: Session, task_id: str, records: list) -> None:
    rows = [{
        "entity_id": r.entity_id,
        "domain": r.domain,
        "status": r.status,
        "payload": r.payload,
        "embedding": [float(x) for x in r.embedding] if r.embedding is not None else None,
        "embedding_model": r.embedding_model,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in records]
    _upsert_trash(db, task_id, rows)


def _upsert_trash(db: Session, task_id: str, rows: list[dict]) -> None:
    trash = db.query(models.EntityRecord).filter(models.EntityRecord.entity_id == _trash_id(task_id)).first()
    payload = {"task_id": task_id, "rows": rows, "deleted_at": datetime.now(timezone.utc).isoformat()}
    if trash:
        trash.payload = {**payload, "rows": list((trash.payload or {}).get("rows") or []) + rows}
    else:
        db.add(models.EntityRecord(entity_id=_trash_id(task_id), domain=TRASH_DOMAIN,
                                   status="trash", payload=payload))


@router.post("/api/module/maintenance/undo", response_model=schemas.ModuleMaintenanceResponse)
def module_maintenance_undo(req: schemas.ModuleMaintenanceRequest, db: Session = Depends(database.get_db)):
    """Put back the rows a maintenance reconcile deleted (task_id = the reconcile's task)."""
    task_id = str(req.task_id or "").strip()
    trash = db.query(models.EntityRecord).filter(
        models.EntityRecord.entity_id == _trash_id(task_id)).first() if task_id else None
    if not trash:
        raise HTTPException(status_code=404, detail=f"nothing to undo for task {task_id or '-'}")
    restored, skipped = 0, []
    for row in list((trash.payload or {}).get("rows") or []):
        eid = row.get("entity_id")
        if db.query(models.EntityRecord.id).filter(models.EntityRecord.entity_id == eid).first():
            skipped.append(eid)  # recreated meanwhile: the newer row wins
            continue
        created = row.get("created_at")
        db.add(models.EntityRecord(
            entity_id=eid, domain=row.get("domain"), status=row.get("status") or "active",
            payload=row.get("payload") or {}, embedding=row.get("embedding"),
            embedding_model=row.get("embedding_model"),
            created_at=datetime.fromisoformat(created) if created else None,
        ))
        restored += 1
    db.delete(trash)
    db.commit()
    return schemas.ModuleMaintenanceResponse(
        status="ok",
        service="archive",
        dry_run=False,
        task_id=task_id,
        executed_at=datetime.now(timezone.utc),
        retriable=False,
        summary=f"Archive undo completed: restored={restored}, skipped={len(skipped)}.",
        mutation_count=restored,
        details={"restored": restored, "skipped_ids": skipped[:50]},
    )


@router.post("/api/maintenance/reconcile", response_model=schemas.ModuleMaintenanceResponse)
def maintenance_reconcile_alias(req: schemas.ModuleMaintenanceRequest, db: Session = Depends(database.get_db)):
    """Compatibility alias for module maintenance reconcile."""
    return module_maintenance_reconcile(req, db)
