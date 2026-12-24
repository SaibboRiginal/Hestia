"""Tests — Atlas HTML fetcher service (Phase 13)

Tests for Atlas schemas, health endpoint, and fetch response contracts.
No real browser/CDP calls — all mocked.
"""
from __future__ import annotations

import pytest
from unittest.mock import patch, MagicMock


# ─────────────────────────────────────────────────────────────────────────────
# Schemas
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestFetchHtmlSchemas:
    def test_request_defaults(self):
        from schemas import FetchHtmlRequest
        req = FetchHtmlRequest(url="https://example.com")
        assert req.timeout_seconds == 30
        assert req.wait_ms == 3000
        assert req.strategy == "edge_cdp"

    def test_request_custom_values(self):
        from schemas import FetchHtmlRequest
        req = FetchHtmlRequest(
            url="https://example.com/page",
            timeout_seconds=60,
            wait_ms=1000,
            strategy="cdp",
        )
        assert req.timeout_seconds == 60
        assert req.strategy == "cdp"

    def test_response_ok_status(self):
        from schemas import FetchHtmlResponse
        resp = FetchHtmlResponse(
            status="ok",
            url="https://example.com",
            html="<html></html>",
            content_length=14,
            fetch_method="edge_cdp",
        )
        assert resp.status == "ok"
        assert resp.blocked is False

    def test_response_error_status(self):
        from schemas import FetchHtmlResponse
        resp = FetchHtmlResponse(
            status="error",
            url="https://example.com",
            error="Timeout",
        )
        assert resp.status == "error"
        assert resp.error == "Timeout"


# ─────────────────────────────────────────────────────────────────────────────
# _is_blocked detection
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestIsBlocked:
    def test_captcha_delivery_marker_detected(self):
        from fetcher import _is_blocked
        assert _is_blocked("geo.captcha-delivery.com is the source") is True

    def test_ddblock_detected(self):
        from fetcher import _is_blocked
        assert _is_blocked("Some ddblock challenge page") is True

    def test_clean_page_not_blocked(self):
        from fetcher import _is_blocked
        assert _is_blocked("<html><body>Normal content</body></html>") is False

    def test_empty_string_not_blocked(self):
        from fetcher import _is_blocked
        assert _is_blocked("") is False


# ─────────────────────────────────────────────────────────────────────────────
# Atlas health endpoint
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.api
class TestAtlasHealth:
    def test_health_returns_200(self):
        with patch("requests.post"), patch("requests.get"):
            from fastapi.testclient import TestClient
            from app.main import app as atlas_app
            client = TestClient(atlas_app, raise_server_exceptions=False)
            resp = client.get("/health")
        assert resp.status_code == 200

    def test_health_body_status_ok(self):
        with patch("requests.post"), patch("requests.get"):
            from fastapi.testclient import TestClient
            from app.main import app as atlas_app
            client = TestClient(atlas_app, raise_server_exceptions=False)
            body = client.get("/health").json()
        assert body.get("status") == "ok"
        assert "atlas" in body.get("service", "").lower()


# ── daily use (docs/work/2026-12-22-daily-use-acceptance) ────────────────────
@pytest.mark.unit
def test_a_listing_with_the_antibot_script_is_not_a_blocked_page():
    from fetcher import _is_blocked
    script = "<script src='https://geo.captcha-delivery.com/captcha/x.js'></script>"
    assert _is_blocked(f"<html>{script}<p>Please enable JS</p></html>")
    assert not _is_blocked(f"<html>{script}<p>{'casa luminosa ' * 200}</p></html>")


@pytest.mark.unit
def test_the_page_reading_tool_works_outside_the_endpoint(monkeypatch):
    """Called as a function, the endpoint got FastAPI's ``Query`` objects as defaults: every page failed."""
    from app import main
    seen = {}
    monkeypatch.setattr(main, "fetch_html", lambda **kw: seen.update(kw) or {"status": "ok"})
    assert main._fetch_mcp_handler("https://example.com", 600) == (True, {"status": "ok"})
    assert seen["timeout_seconds"] == 120 and isinstance(seen["wait_ms"], int) and isinstance(seen["strategy"], str)


@pytest.mark.unit
class TestStartsOnTheComputer:
    """Atlas runs outside Docker, from its folder, with nothing of Hestia installed."""

    def test_imports_from_the_folder_with_nothing_on_the_path(self):
        import os
        import subprocess
        import sys
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        out = subprocess.run([sys.executable, "-c", "import app.main"], cwd=root, capture_output=True, text=True,
                             timeout=60, env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"})
        assert out.returncode == 0, out.stderr[-400:]

    def test_one_port_everywhere_and_nobody_else_has_it(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        code = (root / "app" / "main.py").read_text(encoding="utf-8")
        env = (root / ".env.example").read_text(encoding="utf-8")
        assert 'host.docker.internal:19030"' in code and '"FETCH_PORT", "19030"' in code
        assert "host.docker.internal:19030" in env and "FETCH_PORT=19030" in env
        assert '"19030:' not in (root.parent / "docker-compose.global.yml").read_text(encoding="utf-8")

    @pytest.mark.parametrize("url", ["file:///C:/Users/me/secret.txt", "edge://settings", "javascript:alert(1)"])
    def test_only_web_pages_are_opened(self, url):
        from pydantic import ValidationError
        from schemas import FetchHtmlRequest
        with pytest.raises(ValidationError):
            FetchHtmlRequest(url=url)


@pytest.mark.unit
def test_tool_answers_are_the_answer_not_a_pair():
    """Review 2026-12-23: a tool that gives (ok, answer) reached the assistant as «[true, {...}]»."""
    import json

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from hestia_common.mcp_helpers import MCPTool, create_mcp_router
    tools = [MCPTool(name=n, description="d", parameters={"type": "object", "properties": {}}, handler=h)
             for n, h in (("good", lambda: (True, {"a": 1})), ("bad", lambda: (False, {"error": "no"})))]
    app = FastAPI()
    app.include_router(create_mcp_router(tools, service_name="t"))
    call = lambda n: TestClient(app).post("/mcp", json={"id": 1, "method": "tools/call", "params": {"name": n, "arguments": None}}).json()["result"]  # noqa: E731
    assert json.loads(call("good")["content"][0]["text"]) == {"a": 1} and "isError" not in call("good")
    assert json.loads(call("bad")["content"][0]["text"]) == {"error": "no"} and call("bad")["isError"] is True


@pytest.mark.api
def test_the_recipe_tool_without_a_name_lists_them():
    """The tool was called at ``/api/recipes/{name}/run`` with the braces still in the address: 404 for the assistant."""
    from fastapi.testclient import TestClient
    from app import main
    path = next(t.path for t in main._atlas_mcp_tools if t.name == "atlas_recipe")
    client = TestClient(main.app)
    assert "{" not in path
    assert {r["name"] for r in client.post(path, json={}).json()["items"]} >= {"page", "duckduckgo"}
    assert client.post(path, json={"name": "nothing"}).status_code == 404
