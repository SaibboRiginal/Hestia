"""What an answer may say about an exception (``hestia_common.errors``, docs/work/2026-12-23-github-notices).

Markers: unit
"""
import json

import pytest
import requests
from fastapi import HTTPException
from pydantic import BaseModel

from hestia_common.errors import why

pytestmark = pytest.mark.unit


class OwnError(Exception):
    """An error class of a module."""


class DetailError(Exception):
    def __init__(self, detail, status=400):
        super().__init__(status)
        self.status_code, self.detail = status, detail


class Asked(BaseModel):
    days: int


@pytest.mark.parametrize("exc, text", [
    (ValueError("Name the access"), "Name the access"),
    (KeyError("workout 12"), "workout 12"),
    (RuntimeError("Garmin not linked"), "Garmin not linked"),
    (OwnError("the plan is empty"), "the plan is empty"),
    (DetailError("already sent"), "already sent"),
    (HTTPException(422, "days must be a number"), "days must be a number"),
    (HTTPException(400, {"error": "code expired", "hint": "x"}), "code expired"),
    (ValueError(), "ValueError"),
])
def test_an_error_raised_on_purpose_keeps_its_message(exc, text):
    assert why(exc) == text


def test_a_wrong_field_is_named():
    with pytest.raises(ValueError) as err:
        Asked(days="many")
    assert why(err.value).startswith("days: ")
    assert "http" not in why(err.value)


@pytest.mark.parametrize("exc", [
    requests.ConnectionError("HTTPConnectionPool(host='hestia_hub', port=19001): refused"),
    PermissionError(13, "Permission denied", "/code/data/token.json"),
    FileNotFoundError(2, "No such file", "/code/data/token.json"),
    OSError("/var/run/docker.sock"),
])
def test_an_error_of_a_library_says_only_its_kind(exc):
    assert why(exc) == type(exc).__name__


def test_a_tool_that_fails_does_not_tell_internal_addresses():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from hestia_common import mcp_helpers

    def broken():
        raise requests.ConnectionError("http://hestia_hub:19001 refused")

    def refused():
        raise OwnError("the plan is empty")

    app = FastAPI()
    app.include_router(mcp_helpers.create_mcp_router([
        mcp_helpers.MCPTool(name="t_broken", description="d", parameters={"type": "object"}, handler=broken),
        mcp_helpers.MCPTool(name="t_refused", description="d", parameters={"type": "object"}, handler=refused)], "test"))
    client = TestClient(app)

    def call(name):
        return client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": name, "arguments": {}}})

    assert "19001" not in call("t_broken").text
    assert json.loads(call("t_refused").text)["error"]["message"] == "the plan is empty"
