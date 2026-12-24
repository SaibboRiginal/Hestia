"""Failover only when a write never reached the instance (core review 2026-11-27 §4.6)."""
from __future__ import annotations

import pytest
import requests
from urllib3.exceptions import MaxRetryError, NewConnectionError, ProtocolError

from modules.router import may_fail_over, target_url


def _refused() -> requests.ConnectionError:
    return requests.ConnectionError(MaxRetryError(None, "http://a/x", reason=NewConnectionError(None, "refused")))


@pytest.mark.unit
class TestMayFailOver:
    def test_reads_always_fail_over(self):
        assert may_fail_over("GET", requests.ReadTimeout("slow"))
        assert may_fail_over("get", _refused())

    def test_write_fails_over_when_never_reached(self):
        assert may_fail_over("POST", _refused())
        assert may_fail_over("POST", requests.ConnectTimeout("connect timed out"))

    def test_write_is_not_repeated_after_a_read_timeout(self):
        assert not may_fail_over("POST", requests.ReadTimeout("read timed out"))
        assert not may_fail_over("DELETE", requests.ReadTimeout("read timed out"))

    def test_write_is_not_repeated_after_a_cut_mid_answer(self):
        cut = requests.ConnectionError(ProtocolError("Connection aborted.", ConnectionResetError()))
        assert not may_fail_over("POST", cut)


@pytest.mark.unit
class TestAddressOfACall:
    """Review 2026-12-23: the path arrives decoded, a «?» of an id became a query for the service."""

    def test_signs_of_a_name_are_encoded_again(self):
        assert target_url("http://a:1/", "api/items/what?%23") == "http://a:1/api/items/what%3F%2523"
        assert target_url("http://a:1", "api/x y/è") == "http://a:1/api/x%20y/%C3%A8"

    def test_usual_paths_stay_as_they_are(self):
        assert target_url("http://a:1", "/api/agenda/items/hercules:plan.1") == "http://a:1/api/agenda/items/hercules:plan.1"
        assert target_url("http://a:1/", "") == "http://a:1"


@pytest.mark.unit
class TestBadCalls:
    @pytest.fixture()
    def client(self):
        from fastapi.testclient import TestClient
        from src import main as hub_main
        return TestClient(hub_main.app, raise_server_exceptions=False)

    def test_a_wrong_envelope_is_said_not_a_crash(self, client):
        assert client.post("/api/route/x/y", json={"method": "GET", "query": 3}).status_code == 422
        assert client.get("/api/route/x/y", headers={"x-hub-timeout-seconds": "soon"}).status_code == 422
