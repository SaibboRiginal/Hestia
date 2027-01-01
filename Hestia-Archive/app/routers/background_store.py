"""What the assistant did in the background, one row per question asked to a model (docs/work/2027-01-01-what-i-am-doing).

Archive only stores: what a job or an outcome means lives in Hestia-Oracle, the only caller. Oracle sends two retentions
with every write: the words go first, the fact later (no timer).
"""
from datetime import datetime, timedelta, timezone
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import null, or_
from sqlalchemy.orm import Session

from .. import database, models

router = APIRouter(prefix="/api/background-store", tags=["background"])

_MAX_ROWS = 200


class Call(BaseModel):
    uid: str = Field(..., min_length=1, max_length=64)
    job: str = Field(..., min_length=1, max_length=64)
    at: datetime
    duration_ms: int = 0
    module: str = Field(..., min_length=1)
    use_case: str = Field(..., min_length=1)
    title: Optional[str] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    outcome: str = "ok"
    detail: Optional[str] = None
    said: Optional[str] = None
    words: Optional[dict[str, Any]] = None


class Write(BaseModel):
    rows: List[Call]
    words_days: int = Field(7, ge=1, le=3650)
    retention_days: int = Field(90, ge=1, le=3650)


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


@router.post("/calls")
def write_calls(req: Write, db: Session = Depends(database.get_db)) -> dict:
    """Adds the rows (one already there is left as it is), empties the old words, removes the old rows."""
    if len(req.rows) > _MAX_ROWS:
        raise HTTPException(status_code=413, detail=f"max {_MAX_ROWS} rows per write")
    B = models.BackgroundCall
    known = {u for (u,) in db.query(B.uid).filter(B.uid.in_([r.uid for r in req.rows])).all()}
    written = 0
    for r in req.rows:
        if r.uid in known:
            continue
        known.add(r.uid)
        written += 1
        db.add(B(**{**r.model_dump(), "at": _utc(r.at)}))
    now = datetime.now(timezone.utc)
    emptied = (db.query(B).filter(B.at < now - timedelta(days=req.words_days), or_(B.words.isnot(None), B.said.isnot(None)))
               .update({B.words: null(), B.said: null()}, synchronize_session=False))
    removed = db.query(B).filter(B.at < now - timedelta(days=req.retention_days)).delete(synchronize_session=False)
    db.commit()
    return {"status": "ok", "written": written, "emptied": int(emptied or 0), "removed": int(removed or 0)}


@router.get("/calls")
def list_calls(since: Optional[datetime] = None, until: Optional[datetime] = None, job: str = "",
               limit: int = Query(3000, ge=1, le=5000), db: Session = Depends(database.get_db)) -> dict:
    """The calls between two moments, newest first, without their words; with ``job`` the calls of that job, with them."""
    B = models.BackgroundCall
    q = db.query(B)
    if job:
        q = q.filter(B.job == job)
    if since:
        q = q.filter(B.at >= _utc(since))
    if until:
        q = q.filter(B.at < _utc(until))
    if not job:                                   # the words are heavy: a day is read without them
        from sqlalchemy.orm import defer
        q = q.options(defer(B.words))
    return {"rows": [_view(r, bool(job)) for r in q.order_by(B.at.desc(), B.id.desc()).limit(limit).all()]}


def _view(r: models.BackgroundCall, words: bool) -> dict:
    out = {"uid": r.uid, "job": r.job, "at": _utc(r.at).isoformat(), "duration_ms": r.duration_ms, "module": r.module,
           "use_case": r.use_case, "title": r.title, "provider": r.provider, "model": r.model, "outcome": r.outcome,
           "detail": r.detail, "said": r.said}
    return {**out, "words": r.words} if words else out
