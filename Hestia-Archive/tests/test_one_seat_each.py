"""A burst of requests never stops the archive (docs/work/2026-12-22-every-button). Markers: unit"""
import asyncio

import pytest

from app import database

pytestmark = pytest.mark.unit


def test_a_burst_waits_at_the_door():
    inside, most = 0, 0

    async def app(scope, receive, send):
        nonlocal inside, most
        inside += 1
        most = max(most, inside)
        await asyncio.sleep(0.01)
        inside -= 1

    async def burst():
        door = database.OneSeatEach(app)
        calls = [door({"type": "http", "path": "/api/x"}, None, None) for _ in range(database.SEATS * 3)]
        await asyncio.gather(*calls)

    asyncio.run(burst())
    assert most == database.SEATS


def test_health_answers_with_every_seat_taken():
    async def run():
        held = asyncio.Event()

        async def app(scope, receive, send):
            if scope["path"] != "/health":
                await held.wait()

        door = database.OneSeatEach(app)
        busy = [asyncio.create_task(door({"type": "http", "path": "/api/x"}, None, None)) for _ in range(database.SEATS + 5)]
        await asyncio.sleep(0)
        await asyncio.wait_for(door({"type": "http", "path": "/health"}, None, None), 1)
        held.set()
        await asyncio.gather(*busy)

    asyncio.run(run())
