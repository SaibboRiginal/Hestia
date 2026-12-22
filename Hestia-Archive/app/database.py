import asyncio
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base
from sqlalchemy.orm import sessionmaker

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


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
