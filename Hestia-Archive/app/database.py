import asyncio
import logging
import os

from sqlalchemy import create_engine, text
from sqlalchemy.exc import DataError, IntegrityError, StatementError
from sqlalchemy.orm import declarative_base
from sqlalchemy.orm import sessionmaker

logger = logging.getLogger("hestia_archive")

# Gets the URL from docker-compose.yml
SQLALCHEMY_DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://hestia_admin:super_secret_local_password@localhost:5432/hestia_memory")

# Requests served together (``OneSeatEach``). Each holds one connection from its first query until its answer is ready,
# so the pool is larger: a request that got in never waits for the connection of another.
SEATS = 40
POOL = {} if SQLALCHEMY_DATABASE_URL.startswith("sqlite") else {
    "pool_size": 20, "max_overflow": 40, "pool_timeout": 10, "pool_pre_ping": True}

engine = create_engine(SQLALCHEMY_DATABASE_URL, **POOL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

# Dependency to give each API request its own secure database connection


class OneSeatEach:
    """At most ``SEATS`` requests inside at a time, the others wait at the door (they hold nothing).

    Without it a burst stopped the whole archive: preparing an answer needs a free thread, all the threads were
    waiting for a connection, and the connections were held by the answers to prepare. 30 s until somebody gave up."""

    def __init__(self, app):
        self.app = app
        self._seats: asyncio.Semaphore | None = None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path") == "/health":
            return await self.app(scope, receive, send)
        if self._seats is None:                       # made inside the loop that serves the requests
            self._seats = asyncio.Semaphore(SEATS)
        async with self._seats:
            await self.app(scope, receive, send)


def refuse_impossible_rows(app) -> None:
    """A row the database cannot hold is the caller's mistake: 409 when it is already there, 422 when a value does not fit
    (a number out of range, an embedding of another size). A 500 here would look like a broken archive."""
    from fastapi import Request
    from fastapi.responses import JSONResponse

    def answer(request: Request, exc: Exception, status: int, detail: str):
        reason = str(getattr(exc, "orig", None) or exc).splitlines()[0][:200]
        logger.warning("event=archive_row_refused method=%s path=%s status=%s reason=%s", request.method,
                       request.url.path, status, reason)
        return JSONResponse(status_code=status, content={"detail": detail})

    @app.exception_handler(IntegrityError)
    async def _integrity(request: Request, exc: IntegrityError):
        return answer(request, exc, 409, "the row clashes with one already stored")

    @app.exception_handler(DataError)
    async def _data(request: Request, exc: DataError):
        return answer(request, exc, 422, "a value does not fit its column")

    @app.exception_handler(StatementError)
    async def _statement(request: Request, exc: StatementError):
        if not isinstance(exc.orig, ValueError):          # a lost connection and the like stay a 500
            raise exc
        return answer(request, exc, 422, "a value does not fit its column")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def one_writer(db, table: str) -> None:
    """One write at a time per store, until the commit. Two at once could commit their ``seq`` in the other order: a
    mirror that had already read the higher one never saw the lower."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:t))"), {"t": table})
