"""The Claude program: its list of models, the names people read, and how it stays new (dossier 2026-12-24-clear-model-choice)."""
from __future__ import annotations

import subprocess
from types import SimpleNamespace as NS

import pytest

from core.services import claude_program, llm_providers, model_names

RAW = [{"value": "default", "resolvedModel": "claude-opus-5-6"},
       {"value": "opus", "resolvedModel": "claude-opus-5-6"},
       {"value": "sonnet", "resolvedModel": "claude-sonnet-5-6"},
       {"value": "claude-opus-5-6", "resolvedModel": "claude-opus-5-6"},
       {"value": "claude-opus-5-5", "resolvedModel": "claude-opus-5-5"}]


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setenv("ORACLE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("ORACLE_CLAUDE_BIN", raising=False)
    monkeypatch.setattr(claude_program, "_image_version", lambda: "2.1.300")
    claude_program.forget()
    yield
    claude_program.forget()


@pytest.mark.unit
class TestModels:
    def test_each_model_once_without_default(self, monkeypatch):
        monkeypatch.setattr(claude_program, "_handshake", lambda: RAW)
        assert [r["value"] for r in claude_program.models()] == ["opus", "sonnet", "claude-opus-5-5"]

    def test_list_is_kept_and_last_one_survives_a_failure(self, monkeypatch):
        calls = []
        monkeypatch.setattr(claude_program, "_handshake", lambda: calls.append(1) or RAW)
        claude_program.models(), claude_program.models()
        assert len(calls) == 1
        until, path, rows = claude_program._list
        claude_program._list = (0.0, path, rows)

        def down():
            raise RuntimeError("no answer")
        monkeypatch.setattr(claude_program, "_handshake", down)
        assert len(claude_program.models()) == 3

    def test_short_names_when_never_read(self, monkeypatch):
        def down():
            raise RuntimeError("no answer")
        monkeypatch.setattr(claude_program, "_handshake", down)
        assert [r["value"] for r in claude_program.models()] == ["opus", "sonnet", "haiku"]

    def test_provider_lists_them_with_names(self, monkeypatch):
        monkeypatch.setattr(claude_program, "_handshake", lambda: RAW)
        monkeypatch.setattr(llm_providers, "providers", lambda: {
            "claude": {"name": "claude", "type": "claude_cli", "label": "Claude (subscription)", "url": ""}})
        options = llm_providers.model_options("claude", "chat")
        assert [(o["value"], o["label"]) for o in options] == [
            ("opus", "Opus 5.6"), ("sonnet", "Sonnet 5.6"), ("claude-opus-5-5", "Opus 5.5")]
        assert options[0]["note"]


@pytest.mark.unit
class TestNames:
    @pytest.mark.parametrize("provider,model,label", [
        ("claude", "claude-opus-5-6", "Opus 5.6"), ("claude", "claude-sonnet-5", "Sonnet 5"),
        ("claude", "claude-haiku-4-5-20251001", "Haiku 4.5"), ("claude", "claude-opus-5-6[1m]", "Opus 5.6 · 1M"),
        ("claude", "sonnet", "Sonnet"), ("gemini", "gemini-flash-lite-latest", "Gemini Flash Lite"),
        ("gemini", "gemini-2.5-pro", "Gemini 2.5 Pro"), ("ollama", "gemma4:e4b", "gemma4:e4b")])
    def test_model(self, provider, model, label):
        assert model_names.model_label(provider, model) == label

    def test_no_id_reaches_the_page(self):
        row = model_names.named({"provider": "claude", "model": "claude-opus-5-6", "module": "athena",
                                 "use_case": "athena.unknown", "chain": "agent:claude"})
        shown = " ".join(v for k, v in row.items() if k.endswith("_label")).lower()
        assert "athena" not in shown and "agent:" not in shown and "claude-opus" not in shown
        assert row["use_case"] == "athena.unknown"      # the id stays for the calls back

    def test_turn(self):
        out = model_names.turn_named({"provider": "claude", "model": "opus", "domains": ["real_estate", "xyz"],
                                      "tools": [{"tool": "agenda", "ok": True}, {"tool": "nobody_knows", "ok": True}]})
        assert len(out["areas"]) == 1
        assert all(t["label"] and "_" not in t["label"] for t in out["tools"])


@pytest.mark.unit
class TestStayingNew:
    def _npm(self, monkeypatch, latest, starts=True):
        ran = []

        def run(cmd, **kw):
            ran.append(cmd)
            if cmd[0] == "npm":
                binary = claude_program._copy(latest)
                binary.parent.mkdir(parents=True)
                binary.write_text("#!/bin/sh\n")
                binary.chmod(0o755)
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return subprocess.CompletedProcess(cmd, 0 if starts else 1, f"{latest} (Claude Code)" if starts else "", "")
        monkeypatch.setattr(claude_program.subprocess, "run", run)
        import requests
        monkeypatch.setattr(requests, "get", lambda *a, **k: NS(raise_for_status=lambda: None,
                                                                json=lambda: {"version": latest}))
        return ran

    def test_newer_copy_is_used(self, monkeypatch, tmp_path):
        self._npm(monkeypatch, "2.1.400")
        (tmp_path / "claude-code" / "2.1.350").mkdir(parents=True)
        assert claude_program.update() == "2.1.400"
        assert claude_program.path() == str(claude_program._copy("2.1.400"))
        assert not (tmp_path / "claude-code" / "2.1.350").exists()

    def test_nothing_newer_installs_nothing(self, monkeypatch):
        ran = self._npm(monkeypatch, "2.1.300")
        assert claude_program.update() == "2.1.300"
        assert not ran and claude_program.path() == "claude"

    def test_copy_that_does_not_start_is_dropped(self, monkeypatch):
        self._npm(monkeypatch, "2.1.400", starts=False)
        with pytest.raises(RuntimeError):
            claude_program.update()
        assert claude_program.path() == "claude" and not claude_program._copy("2.1.400").exists()

    def test_newer_image_wins_over_the_copy(self, monkeypatch):
        self._npm(monkeypatch, "2.1.400")
        claude_program.update()
        monkeypatch.setattr(claude_program, "_image_version", lambda: "2.1.500")
        assert claude_program.path() == "claude"

    def test_checked_once_a_week(self, monkeypatch):
        started = []
        monkeypatch.setattr(claude_program.shutil, "which", lambda name: "/usr/bin/" + name)
        monkeypatch.setattr(claude_program.threading, "Thread",
                            lambda **k: NS(start=lambda: started.append(1)))
        monkeypatch.setattr(claude_program, "_updating", False)
        claude_program._save_state(checked_at=claude_program.time.time())
        assert claude_program.refresh() is False and not started
        assert claude_program.refresh(force=True) is True and started
        monkeypatch.setattr(claude_program, "_updating", False)
