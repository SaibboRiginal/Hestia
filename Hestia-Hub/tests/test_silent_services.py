"""A module that is still starting has no tools yet: its empty answer is not kept, and it is named."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest


@pytest.mark.unit
def test_the_tools_of_a_module_still_starting_arrive_soon(monkeypatch):
    """Daily use 2026-12-22: after a start of the whole system the chat had no tools of most modules for a minute."""
    from modules import discovery as d
    registry = MagicMock()
    registry.all_services.return_value = [{"name": "hygieia", "capabilities": {"mcp_endpoint": "http://hygieia/mcp"}}]
    ready = MagicMock(status_code=200, json=lambda: {"result": {"tools": [{"name": "selfcare_today", "path": "/x"}]}})
    answers = [OSError("starting"), ready]

    def post(*_a, **_k):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(d.requests, "post", post)
    d._mcp_commands_cache_invalidate()
    assert d.discover_commands(registry) == [] and d.silent_services(registry) == ["hygieia"]
    clock = d.time.time() + d._MCP_SILENT_TTL + 1
    monkeypatch.setattr(d.time, "time", lambda: clock)
    assert [c["command"] for c in d.discover_commands(registry)] == ["selfcare_today"] and d.silent_services(registry) == []
    d._mcp_commands_cache_invalidate()


@pytest.mark.unit
def test_a_module_that_is_off_is_asked_seldom_and_with_little_patience(monkeypatch):
    """Review 2026-12-23: a module switched off made every list of commands wait five seconds, every three."""
    from modules import discovery as d
    registry = MagicMock()
    registry.all_services.return_value = [
        {"name": "off", "updated_at": d.time.time() - 900, "capabilities": {"mcp_endpoint": "http://off/mcp"}}]
    asked = []

    def post(*_a, timeout=0, **_k):
        asked.append(timeout)
        raise OSError("off")
    monkeypatch.setattr(d.requests, "post", post)
    d._mcp_commands_cache_invalidate()
    d.discover_commands(registry)
    clock = d.time.time() + d._MCP_SILENT_TTL + 1
    monkeypatch.setattr(d.time, "time", lambda: clock)
    assert d.discover_commands(registry) == [] and asked == [d._OFF_TIMEOUT]
    d._mcp_commands_cache_invalidate()


@pytest.mark.unit
def test_what_the_registry_gives_is_a_copy():
    from modules.registry import ServiceRegistry
    reg = ServiceRegistry()
    reg.register({"name": "a", "base_url": "http://a"})
    reg.all_services()[0]["base_url"] = reg.get("a")[0]["base_url"] = "http://changed"
    assert reg.get("a")[0]["base_url"] == "http://a"
