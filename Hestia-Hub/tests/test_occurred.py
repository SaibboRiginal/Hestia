"""hestia_common.occurred: a thing marked without network keeps its own time (docs/work/2026-12-24-app-on-phone-and-tablet)."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hestia_common import occurred


@pytest.mark.unit
def test_the_time_of_the_tap_only_for_that_call():
    app = FastAPI()
    occurred.accept(app)

    @app.post("/x")
    def x():                       # in a thread, like the routes of the modules
        return occurred.now().isoformat()

    client, present = TestClient(app), datetime.now(timezone.utc)
    tap = present - timedelta(hours=9)
    seen = lambda **h: datetime.fromisoformat(client.post("/x", headers=h).json())
    assert seen(**{"X-Hestia-At": tap.isoformat().replace("+00:00", "Z")}) == tap
    for wrong in ("", "yesterday", "2026-12-24T10:00:00", (present + timedelta(days=2)).isoformat(), "1999-01-01T00:00:00Z"):
        assert seen(**{"X-Hestia-At": wrong}) >= present
