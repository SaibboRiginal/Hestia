"""Generic module store router — rows with last-write-wins and a global cursor.

Same contract as ``hercules-store`` / ``selfcare-store`` / ``wardrobe-store`` (PUT/GET ``records``, GET
``cursor``), built once for every newer module (Plutus ``finance-store``, Iris ``iris-store``, reflection ``signals-store``,
Echo ``echo-store``, Oracle ``oracle-store`` pending questions, Argus ``argus-store`` journal, Hermes ``hermes-store`` Web Push
subscriptions, Chronos ``chronos-store`` routine results, and the W5 modules: Apollo ``images-store``, Aphrodite
``appearance-store``, Lares ``home-store``, Hera ``people-store``, Demeter ``food-store``, Calliope ``office-store``,
Kairos ``deadlines-store``; W6: Metis ``metis-store`` usage log; Psyche ``mood-store``; Metis ``dataset-store``
training traces).
Archive only stores: the owner module gives each ``kind`` its meaning.
"""
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from .. import database, maintenance, models

_MAX_LIMIT = 20000


class StoreRow(BaseModel):
    kind: str = Field(..., min_length=1, max_length=40)
    id: str = Field(..., min_length=1, max_length=120)
    parent_id: Optional[str] = None
    ref_id: Optional[str] = None
    at: Optional[datetime] = None
    data: dict = Field(default_factory=dict)
    updated_at: datetime
    deleted: bool = False


class StoreWrite(BaseModel):
    rows: List[StoreRow]


def _utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def build_router(prefix: str, model, tag: str) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag])

    def view(row) -> dict:
        return {"kind": row.kind, "id": row.id, "parent_id": row.parent_id, "ref_id": row.ref_id,
                "at": row.at.isoformat() if row.at else None, "data": row.data or {},
                "updated_at": row.updated_at.isoformat() if row.updated_at else None,
                "deleted": bool(row.deleted), "seq": int(row.seq or 0)}

    def cursor(db: Session) -> int:
        return int(db.query(func.coalesce(func.max(model.seq), 0)).scalar() or 0)

    @router.put("/records")
    def write_records(req: StoreWrite, db: Session = Depends(database.get_db)):
        """Upsert rows; an older row (``updated_at``) is not written and comes back in ``stale``."""
        if len(req.rows) > 5000:
            raise HTTPException(status_code=413, detail="max 5000 rows per write")
        database.one_writer(db, model.__tablename__)
        applied, stale = [], []
        for r in req.rows:
            incoming = _utc(r.updated_at)
            row = db.query(model).filter(model.kind == r.kind, model.id == r.id).first()
            if row is not None and row.updated_at and _utc(row.updated_at) > incoming:
                stale.append(view(row))
                continue
            if row is None:
                row = model(kind=r.kind, id=r.id)
                db.add(row)
            row.parent_id, row.ref_id, row.at = r.parent_id, r.ref_id, _utc(r.at)
            row.data, row.updated_at, row.deleted = r.data or {}, incoming, bool(r.deleted)
            row.seq = int(db.execute(text(f"SELECT nextval('{model.SEQ_NAME}')")).scalar())
            db.flush()
            applied.append({"kind": row.kind, "id": row.id, "seq": int(row.seq)})
        db.commit()
        return {"applied": applied, "stale": stale, "cursor": cursor(db)}

    @router.get("/cursor")
    def read_cursor(db: Session = Depends(database.get_db)):
        return {"cursor": cursor(db), "epoch": maintenance.epoch()}

    @router.get("/records")
    def list_records(kind: Optional[str] = None, parent_id: Optional[str] = None, ref_id: Optional[str] = None,
                     ids: Optional[str] = None, at_from: Optional[datetime] = None,
                     at_to: Optional[datetime] = None, since_seq: Optional[int] = None,
                     include_deleted: bool = False, order: str = "seq", limit: int = 5000,
                     db: Session = Depends(database.get_db)) -> dict:
        """Filtered rows; ``since_seq`` for sync pulls (tombstones included)."""
        q = db.query(model)
        for col, value in ((model.kind, kind), (model.parent_id, parent_id), (model.ref_id, ref_id),
                           (model.id, ids)):
            if value:
                q = q.filter(col.in_([v for v in value.split(",") if v]))
        if at_from:
            q = q.filter(model.at >= _utc(at_from))
        if at_to:
            q = q.filter(model.at < _utc(at_to))
        if since_seq is not None:
            q = q.filter(model.seq > since_seq)
        elif not include_deleted:
            q = q.filter(model.deleted.is_(False))
        col = {"at": model.at.asc().nulls_first(), "-at": model.at.desc().nulls_last()}.get(order, model.seq.asc())
        rows = q.order_by(col).limit(max(1, min(int(limit), _MAX_LIMIT))).all()
        return {"rows": [view(r) for r in rows], "cursor": cursor(db), "epoch": maintenance.epoch()}

    @router.get("/count")
    def count_records(kind: Optional[str] = None, at_from: Optional[datetime] = None,
                      db: Session = Depends(database.get_db)) -> dict:
        """How many live rows (one kind, from a date): a status page without pulling big rows."""
        q = db.query(func.count()).select_from(model).filter(model.deleted.is_(False))
        if kind:
            q = q.filter(model.kind.in_([v for v in kind.split(",") if v]))
        if at_from:
            q = q.filter(model.at >= _utc(at_from))
        return {"count": int(q.scalar() or 0)}

    return router


finance_router = build_router("/api/finance-store", models.FinanceRecord, "finance")
iris_router = build_router("/api/iris-store", models.IrisRecord, "iris")
echo_router = build_router("/api/echo-store", models.EchoRecord, "echo")
signals_router = build_router("/api/signals-store", models.SignalRecord, "signals")
oracle_router = build_router("/api/oracle-store", models.OracleRecord, "oracle")
argus_router = build_router("/api/argus-store", models.ArgusRecord, "argus")
hermes_router = build_router("/api/hermes-store", models.HermesRecord, "hermes")
chronos_router = build_router("/api/chronos-store", models.ChronosRecord, "chronos")
athena_router = build_router("/api/athena-store", models.AthenaRecord, "athena")
apollo_router = build_router("/api/images-store", models.ImagesRecord, "apollo")
aphrodite_router = build_router("/api/appearance-store", models.AppearanceRecord, "aphrodite")
lares_router = build_router("/api/home-store", models.HomeRecord, "lares")
hera_router = build_router("/api/people-store", models.PeopleRecord, "hera")
demeter_router = build_router("/api/food-store", models.FoodRecord, "demeter")
calliope_router = build_router("/api/office-store", models.OfficeRecord, "calliope")
kairos_router = build_router("/api/deadlines-store", models.DeadlinesRecord, "kairos")
psyche_router = build_router("/api/mood-store", models.MoodRecord, "psyche")
metis_router = build_router("/api/metis-store", models.MetisRecord, "metis")
dataset_router = build_router("/api/dataset-store", models.DatasetRecord, "metis")
