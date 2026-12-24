"""Forge output that must fit a model window: the chat task list and the local engine prompt."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.forge.engines import BuiltinEngine
from app.forge.router import BRIEF_CHARS, brief


def _task(i: int, state: str = "awaiting_review", request: str = "Re-attivazione ciclo Athena " * 6) -> dict:
    return {"id": f"{i:06d}abcdef", "state": state, "services": ["athena"], "request": request}


@pytest.mark.unit
class TestBrief:
    def test_every_task_listed_with_its_request(self):
        out = brief([_task(i) for i in range(8)])
        assert out["total"] == 8 and len(out["tasks"]) == 8
        assert all("Re-attivazione" in line for line in out["tasks"])
        assert out["tasks"][0].startswith("000000 · awaiting_review · athena · ")
        assert "omitted" not in out

    def test_fits_oracle_tool_result_cap(self):
        """Regression: 8 full task records were cut by Oracle at 2000 chars after 2 tasks."""
        out = brief([_task(i) for i in range(8)])
        assert len(str(out)) < 2000

    def test_too_many_drops_oldest_closed_first(self):
        rows = [_task(0, "proposed")] + [_task(i, "deployed") for i in range(1, 60)]
        out = brief(rows)
        assert len(str(out)) < 2000
        assert out["tasks"][0].startswith("000000 · proposed")
        assert out["by_state"] == {"proposed": 1, "deployed": 59}
        assert "omitted" in out
        assert sum(len(line) for line in out["tasks"]) <= BRIEF_CHARS


def _engine(window: int) -> BuiltinEngine:
    eng = BuiltinEngine(MagicMock(), "local")
    eng.context_window = window
    return eng


@pytest.mark.unit
class TestEngineWindow:
    def test_budget_follows_window(self):
        assert _engine(0)._budget() == BuiltinEngine._CONTEXT_CHAR_BUDGET
        assert _engine(8192)._budget() == int(8192 * 3 * 0.7)

    def test_trim_shrinks_old_then_clips_latest(self):
        eng = _engine(8192)
        msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
        for _ in range(4):
            msgs += [{"role": "assistant", "content": ""}, {"role": "tool", "content": "x" * 20000}]
        eng._trim(msgs)
        assert sum(len(m["content"]) for m in msgs) <= eng._budget() + 100
        assert msgs[3]["content"] == "[old output trimmed]"
        assert "cut to fit the context window" in msgs[-1]["content"]

    def test_stop_reason(self):
        eng = _engine(8192)
        assert "context full (8192 token)" in eng._stop_reason(3, 40, "length")
        assert eng._stop_reason(40, 40, "stop").startswith("turn limit reached (40)")
        assert eng._stop_reason(5, 40, "stop") == "model stopped calling tools without finish"


@pytest.mark.unit
def test_engines_import_like_the_container():
    """Regression: the container has only /code (app + hestia_common) on sys.path, no bare ``core``."""
    import subprocess, sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    shared = root.parent / "Hestia-Shared"
    code = ("import sys; sys.path[:0]=[sys.argv[1], sys.argv[2]];"
            "from app.forge.engines import BuiltinEngine; from app.forge.config import load_forge_config;"
            "BuiltinEngine(load_forge_config())")
    res = subprocess.run([sys.executable, "-c", code, str(root), str(shared)], capture_output=True, text=True,
                         cwd="/", env={"PATH": "/usr/bin:/bin", "LOG_LEVEL": "WARNING"})
    assert res.returncode == 0, res.stderr[-800:]


@pytest.mark.unit
class TestShapedCommandOutput:
    """Test and search output go back to the model shaped (hestia_common.compact_output), dossier 2026-11-17."""

    def test_failure_in_the_middle_survives(self, tmp_path):
        from app.forge.agent_tools import AgentTools
        log = "\n".join([f"PASSED test_{i}" for i in range(400)] + ["E   AssertionError: 1 != 2", "FAILED t_x"]
                        + [f"PASSED t2_{i}" for i in range(400)] + ["=== 1 failed, 800 passed ==="])
        tools = AgentTools(tmp_path, lambda paths: (False, log))
        out = tools.t_run_tests()
        assert out.startswith("FAIL\n") and len(out) <= 4100
        assert "AssertionError" in out and out.endswith("=== 1 failed, 800 passed ===")

    def test_repeated_lines_squeezed(self, tmp_path):
        from app.forge.agent_tools import AgentTools
        tools = AgentTools(tmp_path, lambda paths: (True, "warning: x\n" * 50 + "ok"))
        assert tools.t_run_tests() == "PASS\nwarning: x  [×50]\nok"


@pytest.mark.unit
def test_jobs_and_repairs_for_a_person_have_no_codes():
    """Daily use 2026-12-22: Telegram showed task ids, `service_down` and raw states."""
    from app.core.remediation_service import _repair_label
    from app.forge.router import jobs_card
    card = jobs_card([{"id": "0a1b2c3d", "request": "Fix the page", "state": "merged"}])
    assert "Fix the page" in str(card["items"]) and "0a1b2c3d" not in str(card["items"]) and "merged" not in str(card["items"])
    assert jobs_card([])["lines"]
    assert "_" not in _repair_label({"service": "oracle", "issue": "service_down"})


@pytest.mark.unit
def test_tools_of_the_coding_model_answer_instead_of_breaking(tmp_path):
    """Review 2026-12-23: a folder read as a file or a pattern starting with «-» ended the whole development."""
    import subprocess

    from app.forge.agent_tools import AgentTools
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "a.md").write_text("one --flag here\n")
    (tmp_path / "dir").mkdir()
    (tmp_path / ".env.local").write_text("K=v\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "a.md"], check=True)
    tools = AgentTools(tmp_path, lambda _p: (True, ""))
    assert "a.md:1:" in tools.call("search", {"pattern": "--flag"})
    assert tools.call("read_file", {"path": "dir"}).startswith("ERROR")
    assert tools.call("read_file", {"path": ".env.local"}).startswith("ERROR")
