"""Tests — Claude provider types (anthropic API key, claude_cli subscription).

All network and subprocess calls mocked.
"""
from __future__ import annotations

import json
from types import SimpleNamespace as NS
from unittest.mock import patch

import pytest

from agents.providers.anthropic_api import AnthropicProvider
from agents.providers.base import think_level
from agents.providers.claude_cli import ClaudeCliProvider


class _FakeMessages:
    def __init__(self, content, stop_reason="end_turn"):
        self.calls: list[dict] = []
        self._content = content
        self._stop = stop_reason

    def create(self, **params):
        self.calls.append(params)
        usage = NS(input_tokens=1, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        return NS(content=self._content, stop_reason=self._stop, usage=usage)


def _anthropic(content, stop_reason="end_turn"):
    prov = AnthropicProvider({"api_key": "k"})
    fake = _FakeMessages(content, stop_reason)
    prov._client = NS(messages=fake)
    return prov, fake


@pytest.mark.unit
class TestThinkLevel:
    def test_levels(self):
        assert think_level(False) == "fast"
        assert think_level(None) == "fast"
        assert think_level(True) == "normal"
        assert think_level("deep") == "deep"


@pytest.mark.unit
class TestAnthropicProvider:
    def test_unavailable_without_key(self):
        assert AnthropicProvider({"api_key": ""}).available()[0] is False

    def test_tool_call_and_reasoning(self):
        prov, fake = _anthropic([NS(type="thinking", thinking="penso"),
                                 NS(type="tool_use", name="cal", input={"q": "today"})], "tool_use")
        out = prov.ask_with_tools("claude-haiku-5-5", "sys", "prompt",
                                  [{"name": "cal", "description": "d", "parameters": {"type": "object"}}], True)
        assert out["tool_call"] == {"name": "cal", "params": {"q": "today"}}
        assert out["reasoning_content"] == "penso"
        tools = fake.calls[0]["tools"]
        assert tools[0]["input_schema"] == {"type": "object"}
        assert tools[-1]["cache_control"] == {"type": "ephemeral"}

    def test_mode_maps_to_thinking(self):
        prov, fake = _anthropic([NS(type="text", text="ciao")])
        assert prov.ask("m", "sys", "p", False) == "ciao"
        assert fake.calls[-1]["thinking"] == {"type": "disabled"}
        prov.ask("m", "sys", "p", "deep")
        assert fake.calls[-1]["thinking"]["type"] == "adaptive"
        assert fake.calls[-1]["output_config"] == {"effort": "high"}

    def test_static_prefix_is_cached(self):
        prov, fake = _anthropic([NS(type="text", text="ok")])
        prov.ask("m", "", "STATIC\n\nSYSTEM_PROMPT_DYNAMIC_BOUNDARY\n\nDYN", True)
        content = fake.calls[-1]["messages"][0]["content"]
        assert content[0] == {"type": "text", "text": "STATIC", "cache_control": {"type": "ephemeral"}}
        assert content[1] == {"type": "text", "text": "DYN"}
        assert "system" not in fake.calls[-1]

    def test_refusal_gives_text(self):
        prov, _ = _anthropic([], "refusal")
        assert prov.ask("m", "", "p", False)


@pytest.mark.unit
class TestClaudeCliProvider:
    def _prov(self):
        return ClaudeCliProvider({"bin": "claude", "authed": True, "env": {"PATH": "/usr/bin"}})

    def test_unavailable_without_login(self):
        with patch("agents.providers.claude_cli.shutil.which", return_value="/usr/bin/claude"):
            assert ClaudeCliProvider({"authed": False}).available()[0] is False

    def test_text_tool_calls_parsed(self):
        result = ('<tool_call>{"name": "a", "params": {"x": 1}}</tool_call>\n'
                  '<tool_call>{"name": "b", "params": {}}</tool_call>')
        proc = NS(returncode=0, stdout=json.dumps({"result": result, "is_error": False}), stderr="")
        with patch("agents.providers.claude_cli.shutil.which", return_value="/usr/bin/claude"), \
                patch("agents.providers.claude_cli.subprocess.run", return_value=proc) as run:
            out = self._prov().ask_with_tools("haiku", "sys", "prompt",
                                              [{"name": "a", "description": "d"}], "deep")
        assert [c["name"] for c in out["tool_calls"]] == ["a", "b"]
        cmd = run.call_args.args[0]
        assert cmd[cmd.index("--tools") + 1] == ""
        assert cmd[cmd.index("--effort") + 1] == "high"
        assert "--strict-mcp-config" in cmd
        assert run.call_args.kwargs["env"] == {"PATH": "/usr/bin"}

    def test_cli_error_raises(self):
        proc = NS(returncode=1, stdout="", stderr="boom")
        with patch("agents.providers.claude_cli.shutil.which", return_value="/usr/bin/claude"), \
                patch("agents.providers.claude_cli.subprocess.run", return_value=proc):
            with pytest.raises(RuntimeError):
                self._prov().ask("haiku", "", "p")

    def _stream(self, answer):
        lines = [{"type": "system", "subtype": "init"}, {"type": "assistant", "message": {}},
                 {"type": "result", "result": answer, "is_error": False}]
        return NS(returncode=0, stdout="\n".join(json.dumps(x) for x in lines), stderr="")

    @pytest.mark.parametrize("mime,kind", [("image/jpeg", "image"), ("application/pdf", "document")])
    def test_files_travel_inside_the_message(self, mime, kind):
        with patch("agents.providers.claude_cli.shutil.which", return_value="/usr/bin/claude"), \
                patch("agents.providers.claude_cli.subprocess.run", return_value=self._stream("a receipt")) as run:
            assert self._prov().ask_with_attachment("haiku", "sys", b"\xff\xd8", mime, "what?") == "a receipt"
        cmd = run.call_args.args[0]
        assert cmd[cmd.index("--input-format") + 1] == cmd[cmd.index("--output-format") + 1] == "stream-json"
        assert cmd[cmd.index("--tools") + 1] == ""
        block, text = json.loads(run.call_args.kwargs["input"])["message"]["content"]
        assert block == {"type": kind, "source": {"type": "base64", "media_type": mime, "data": "/9g="}}
        assert text["text"] == "what?"

    def test_stream_without_a_result_raises(self):
        proc = NS(returncode=0, stdout='{"type":"system"}\n', stderr="")
        with patch("agents.providers.claude_cli.shutil.which", return_value="/usr/bin/claude"), \
                patch("agents.providers.claude_cli.subprocess.run", return_value=proc):
            with pytest.raises(RuntimeError):
                self._prov().ask_with_attachment("haiku", "", b"x", "image/png", "p")

    def test_the_gateway_reaches_the_subscription_without_tools(self, monkeypatch):
        """With Claude's subscription as the only brain, the modules' photo readings go through it (no tools)."""
        from core.services import llm_chains, llm_gateway, llm_providers
        monkeypatch.setattr(llm_chains, "chain_steps", lambda uc: [{"provider": "claude", "model": "haiku"}])
        monkeypatch.setattr(llm_providers, "available", lambda name, model="": (True, "ok"))
        monkeypatch.setattr("agents.providers.get_provider", lambda name: self._prov())
        body = {"use_case": "wardrobe.photo", "messages": [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": [{"type": "text", "text": "which garment?"},
                                         {"type": "image_url", "image_url": {"url": "data:image/webp;base64,QUJD"}}]}]}
        with patch("agents.providers.claude_cli.shutil.which", return_value="/usr/bin/claude"), \
                patch("agents.providers.claude_cli.subprocess.run", return_value=self._stream("a shirt")) as run:
            out = llm_gateway.chat(body)
            assert out["choices"][0]["message"]["content"] == "a shirt"
            block, text = json.loads(run.call_args.kwargs["input"])["message"]["content"]
            assert block["source"] == {"type": "base64", "media_type": "image/webp", "data": "QUJD"}
            assert text["text"] == "which garment?"
            with pytest.raises(llm_gateway.LLMGatewayError):      # tools: Forge has its own way
                llm_gateway.chat({**body, "tools": [{"type": "function"}]})


@pytest.mark.unit
def test_cli_env_has_no_api_keys(monkeypatch):
    from agents.llm_config import cli_env

    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    monkeypatch.setenv("ORACLE_KEY_CLAUDE_API", "b")
    monkeypatch.setenv("ORACLE_KEY_DEEPSEEK", "c")
    env = cli_env()
    assert not {"ANTHROPIC_API_KEY", "ORACLE_KEY_CLAUDE_API", "ORACLE_KEY_DEEPSEEK"} & set(env)
