"""Model and level picked for one conversation (docs/work/2027-01-01-usable-chat)."""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from core.services import claude_program, external_agent, llm_chains, llm_providers, oracle_settings, thinking_levels as tl

CLAUDE = [{"value": "sonnet", "resolvedModel": "claude-sonnet-5-6", "supportsEffort": True,
           "supportedEffortLevels": ["low", "medium", "high", "xhigh", "max"]},
          {"value": "claude-haiku-4-5", "resolvedModel": "claude-haiku-4-5"}]


@pytest.fixture(autouse=True)
def home(monkeypatch):
    claude_program.forget()
    monkeypatch.setattr(claude_program, "_handshake", lambda: CLAUDE)
    monkeypatch.setattr(tl, "_refused", set())
    monkeypatch.setattr(tl, "_ollama", {})
    monkeypatch.setitem(oracle_settings.settings._effective, oracle_settings.CHAINS_KEY, {
        "chat": {"label": "c", "set": True, "steps": [{"provider": "gemini", "model": "gemini-flash-lite-latest"},
                                                      {"provider": "groq", "model": "openai/gpt-oss-120b"}]},
        "strong": {"label": "s", "set": True, "steps": [{"provider": "claude", "model": "sonnet"}]},
        "fast": {"label": "f", "set": True, "steps": [{"provider": "gemini", "model": "gemini-flash-lite-latest"}]},
    })
    monkeypatch.setitem(oracle_settings.settings._effective, oracle_settings.PROVIDERS_KEY, {
        "gemini": {"type": "gemini"}, "claude": {"type": "claude_cli"},
        "groq": {"type": "openai", "url": "https://api.groq.com/openai/v1"},
        "deepseek": {"type": "openai", "url": "https://api.deepseek.com/v1"}})
    monkeypatch.setattr(llm_providers, "available", lambda name, model="": (True, "ok"))
    yield
    claude_program.forget()


def _chosen(provider="", model="", level=""):
    return tl.picked({"provider": provider, "model": model, "level": level})


@pytest.mark.unit
class TestLevels:
    def test_each_service_tells_its_own(self):
        assert tl.levels("claude", "sonnet") == ["low", "medium", "high", "xhigh", "max"]
        assert tl.levels("claude", "claude-haiku-4-5") == []
        assert tl.levels("gemini", "gemini-flash-lite-latest")[0] == "minimal"
        assert tl.levels("gemini", "gemini-flash-latest") == ["low", "medium", "high"]
        assert tl.levels("gemini", "gemini-2.5-flash") == []
        assert tl.levels("groq", "openai/gpt-oss-120b") == ["low", "medium", "high"]
        assert tl.levels("groq", "llama-3.3-70b-versatile") == []
        assert tl.levels("deepseek", "deepseek-chat") == ["none", "low", "high", "max"]

    @pytest.mark.parametrize("show, wanted", [
        ({"thinking": {"values": ["low", "medium", "high"]}}, ["low", "medium", "high"]),
        ({"thinking": {"values": [True, False]}}, ["none", "on"]),
        ({"thinking": {"values": [False]}}, []),
        ({"capabilities": ["completion", "thinking"]}, ["none", "on"]),
        ({"capabilities": ["completion"]}, []),
    ])
    def test_ollama_says_it(self, monkeypatch, show, wanted):
        monkeypatch.setattr(llm_providers, "type_of", lambda n: "ollama")
        monkeypatch.setattr(llm_providers, "url", lambda n: "http://o")
        monkeypatch.setattr(tl.requests, "post", lambda *a, **k: NS(raise_for_status=lambda: None, json=lambda: show))
        assert tl.levels("ollama", "x") == wanted

    def test_nearest(self):
        assert tl.nearest("max", ["low", "high"]) == "high"
        assert tl.nearest("none", ["low", "high"]) == "low"
        assert tl.nearest("max", ["none", "on"]) == "on"
        assert tl.nearest("high", []) == ""


@pytest.mark.unit
class TestPick:
    def test_picked_model_goes_first_only_in_the_conversation(self):
        with _chosen("claude", "sonnet"):
            assert [s["provider"] for s in llm_chains.chain_steps("oracle.general")] == ["claude", "gemini", "groq"]
            assert [s["provider"] for s in llm_chains.chain_steps("oracle.classifier")][0] == "gemini"
        assert llm_chains.chain_steps("oracle.general")[0]["provider"] == "gemini"

    def test_picked_model_out_of_quota_leaves_the_others(self):
        llm_chains.restore_exhausted("claude", "sonnet", 9e12)
        with _chosen("claude", "sonnet"):
            assert llm_chains.first_step("oracle.general")["provider"] == "gemini"

    def test_claude_picked_runs_the_turn_itself(self):
        assert external_agent.mode_for("oracle.general") == "internal"
        with _chosen("claude", "sonnet", "max"):
            assert external_agent.mode_for("oracle.general") == "external"
            cfg = external_agent.brain("oracle.general")
            assert (cfg["agent"], cfg["model"], cfg["effort"]) == ("claude", "sonnet", "max")
            assert external_agent.falls_back("oracle.general")

    def test_level_reaches_the_call_as_the_model_has_it(self, monkeypatch):
        seen = []
        agent = NS(ask=lambda *a, **k: seen.append(tl.wanted()) or "ok")
        chain = llm_chains.ChainAgent("oracle.general")
        monkeypatch.setattr(chain, "_agent", lambda step, thinking: agent)
        with _chosen("groq", "openai/gpt-oss-120b", "max"):
            assert chain.ask("hi") == "ok"
        chain.ask("hi")
        assert seen == ["high", ""]

    def test_refused_level_is_sent_no_more(self, monkeypatch):
        seen = []

        def ask(*a, **k):
            seen.append(tl.wanted())
            if tl.wanted():
                raise RuntimeError("400 thinking level not supported")
            return "ok"

        def stream(*a):
            yield ask()
            yield "!"
        chain = llm_chains.ChainAgent("oracle.general")
        monkeypatch.setattr(chain, "_agent", lambda step, thinking: NS(ask=ask, ask_stream=stream))
        with _chosen(level="high"):
            assert list(chain.ask_stream("hi")) == ["ok", "!"]
            assert chain.ask("hi") == "ok"
        assert seen == ["high", "", ""]

    def test_bound_around_every_piece(self):
        def stream():
            yield tl.pick().get("level")
            yield tl.pick().get("level")
        assert list(tl.bind(stream(), {"level": "low"})) == ["low", "low"]
        assert tl.pick() == {}


@pytest.mark.unit
class TestView:
    def test_models_with_levels_and_who_answers(self, monkeypatch):
        monkeypatch.setattr(oracle_settings.settings, "user_values", lambda **k: {
            oracle_settings.CHAT_MODEL: "claude/sonnet", oracle_settings.CHAT_THINKING: "high"})
        out = tl.view("webui", "s1")
        assert [m["id"] for m in out["models"]] == ["gemini/gemini-flash-lite-latest", "groq/openai/gpt-oss-120b", "claude/sonnet"]
        assert out["automatic"] == "gemini/gemini-flash-lite-latest"
        assert out["now"] == out["pick"]["id"] == "claude/sonnet"
        assert out["level_labels"]["high"]

    def test_a_service_taken_away_is_automatic_again(self, monkeypatch):
        monkeypatch.setattr(oracle_settings.settings, "user_values", lambda **k: {oracle_settings.CHAT_MODEL: "gone/x"})
        assert tl.read_pick("webui", "s1")["model"] == ""


@pytest.mark.unit
def test_openai_compatible_body(monkeypatch):
    from agents.providers.openai_compat import OpenAICompatProvider
    deepseek = OpenAICompatProvider({"name": "deepseek", "base_url": "https://api.deepseek.com/v1"})
    with tl.using("none"):
        body = deepseek._body("m", [], True)
    assert body["thinking"] == {"type": "disabled"} and "reasoning_effort" not in body
    with tl.using("high"):
        assert deepseek._body("m", [], True)["reasoning_effort"] == "high"
    assert "reasoning_effort" not in deepseek._body("m", [], True)


@pytest.mark.unit
def test_a_service_is_known_by_its_host_not_by_a_word_in_the_address():
    assert llm_providers.hosted_by("https://api.groq.com/openai/v1", "groq.com")
    assert not llm_providers.hosted_by("https://example.org/groq.com", "groq.com")
    assert not llm_providers.hosted_by("https://notgroq.com/v1", "groq.com")
    assert not llm_providers.hosted_by(None, "groq.com")
