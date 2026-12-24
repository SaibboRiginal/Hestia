"""A wrong date or number from the caller is a 422 in plain words, and a tool called over REST keeps the status its own
module chose (it used to become a 500)."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from hestia_common import input_errors
from hestia_common.mcp_helpers import MCPTool, mount_missing_rest_routes


class Invalid(ValueError):
    pass


@pytest.fixture
def client():
    app = FastAPI()
    input_errors.accept(app)

    @app.exception_handler(Invalid)
    async def _invalid(_, exc):
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.get("/day")
    def day(d: str):
        return date.fromisoformat(d).isoformat()

    @app.get("/back")
    def back(days: int):
        return (date(2026, 12, 23) - timedelta(days=days)).isoformat()

    @app.get("/fault")
    def fault():
        return [].index("something the module lost")

    @app.get("/number")
    def number(n: str):
        return int(n)

    def refuse(kind: str = ""):
        raise {"http": HTTPException(409, "taken"), "invalid": Invalid("no name"),
               "date": ValueError("Invalid isoformat string: 'x'")}.get(kind) or RuntimeError("broken")

    mount_missing_rest_routes(app, [MCPTool(name="t", description="", parameters={}, handler=refuse, method="POST",
                                            path="/tool")])
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.unit
@pytest.mark.parametrize("path", ["/day?d=x", "/day?d=2026-13-45", "/day?d=2026-02-30", "/day?d=%25", "/day?d=0000-01-01",
                                  "/number?n=ten", "/back?days=2147483648", "/back?days=99999999999999999999", "/back?days=9999999"])
def test_a_wrong_date_or_number_is_refused(client, path):
    r = client.get(path)
    assert r.status_code == 422 and r.json()["detail"]


@pytest.mark.unit
def test_a_real_fault_stays_a_fault(client):
    assert client.get("/fault").status_code == 500


@pytest.mark.unit
@pytest.mark.parametrize("kind,status", [("http", 409), ("invalid", 422), ("date", 422), ("", 500)])
def test_a_tool_over_rest_keeps_its_answer(client, kind, status):
    assert client.post("/tool", json={"kind": kind}).status_code == status
