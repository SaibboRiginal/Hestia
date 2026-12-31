"""The lists nobody touched fill themselves from what gets connected (dossier 2026-12-24-clear-model-choice part 3).
No network: Themis, the services and this computer are replaced."""
from __future__ import annotations

import pytest

from core.services import llm_chains, llm_providers, llm_setup, model_choice, model_library, model_start, oracle_settings

pytestmark = pytest.mark.unit

LISTS = {("claude", "chat"): ["opus", "sonnet", "haiku"], ("gemini", "chat"): ["gemini-flash-lite-latest", "gemini-flash-latest"],
         ("gemini", "embedding"): ["gemini-embedding-001"]}


@pytest.fixture(autouse=True)
def home(monkeypatch):
    """A home just born: ``up`` = the services that answer, ``here`` = the models in Ollama."""
    values = oracle_settings.settings._effective
    for key in (oracle_settings.CHAINS_KEY, oracle_settings.USECASES_KEY, oracle_settings.PROVIDERS_KEY, oracle_settings.BRAIN_MODE):
        monkeypatch.setitem(values, key, None)
    world = {"up": set(), "here": [], "hw": {"ram_gb": 32, "vram_gb": 0, "free_gb": 200}, "pulled": [], "values": values}
    monkeypatch.setattr(oracle_settings.settings, "put", lambda *a, **k: True)
    monkeypatch.setattr(oracle_settings.settings, "took", lambda k, v: values.__setitem__(k, v))

    def available(name, model=""):
        there = {m["model"] for m in world["here"]}
        return (name in world["up"] and (name != "ollama" or not model or model in there), "no")
    monkeypatch.setattr(llm_providers, "available", available)
    monkeypatch.setattr(llm_providers, "awake", lambda name: name in world["up"])
    monkeypatch.setattr(llm_providers, "refused", lambda name: False)
    monkeypatch.setattr(llm_providers, "claude_token_set", lambda: "claude" in world["up"])
    monkeypatch.setattr(llm_providers, "api_key", lambda name: "k" if name in world["up"] else "")
    monkeypatch.setattr(llm_providers, "list_models", lambda name, use="": [m["model"] for m in world["here"] if use == "chat"]
                        if name == "ollama" else LISTS.get((name, use), []))
    monkeypatch.setattr(llm_providers, "ollama_caps", lambda base, model, digest="": {"completion"})
    monkeypatch.setattr(llm_setup, "_ollama_models", lambda base, vram=0, timeout=5: world["here"])
    monkeypatch.setattr(llm_setup, "pull", lambda model, provider="ollama", url="", use="": world["pulled"].append((model, use)) or {"ok": True})
    monkeypatch.setattr(model_library, "hardware", lambda *a, **k: world["hw"])
    return world


def _steps(name):
    return [(s["provider"], s["model"]) for s in llm_chains.chains()[name]["steps"]]


def test_nothing_connected_changes_nothing_and_cannot_go_on(home):
    assert model_start.fill() is False and not home["values"][oracle_settings.CHAINS_KEY]
    out = model_start.confirm()
    assert not out["ok"] and out["detail"] and not home["pulled"]


def test_claude_alone_gives_each_job_its_size(home):
    home["up"] = {"claude"}
    assert model_start.fill()
    assert _steps("chat") == [("claude", "sonnet")] and _steps("code") == _steps("strong") == [("claude", "sonnet")] and _steps("fast") == [("claude", "haiku")]
    assert model_start.confirm()["ok"]


def test_the_background_work_uses_the_free_service_first(home):
    home["up"] = {"claude", "gemini"}
    model_start.fill()
    assert _steps("fast")[0][0] == "gemini" and _steps("fast")[-1] == ("claude", "haiku")
    assert not any(m == "opus" for name in model_choice.JOBS for _, m in _steps(name))


def test_the_next_service_joins_the_untouched_lists_only(home):
    home["up"] = {"claude"}
    model_start.fill()
    model_choice.save("code", [{"provider": "claude", "model": "sonnet"}])
    home["up"] = {"claude", "gemini"}
    assert model_start.fill()
    assert _steps("chat")[0] == ("claude", "sonnet") and _steps("chat")[1][0] == "gemini"
    assert _steps("code") == [("claude", "sonnet")]                        # his choice: nobody touches it
    assert _steps("embedding") == [("gemini", "gemini-embedding-001")]
    assert model_start.fill() is False                                      # nothing new: nothing written


def test_a_home_chosen_before_is_left_as_it_is(home):
    old = {"chat": {"label": "Chat", "steps": [{"provider": "ollama", "model": "mine"}]}}
    home["values"][oracle_settings.CHAINS_KEY] = old
    home["up"] = {"claude"}
    assert model_start.fill() is False
    home["values"][oracle_settings.CHAINS_KEY], home["values"][oracle_settings.BRAIN_MODE] = None, "external"
    assert model_start.fill() is False


def test_only_ollama_advises_what_suits_and_downloads_it_on_next(home):
    home["up"], home["hw"] = {"ollama"}, {"ram_gb": 64, "vram_gb": 16, "free_gb": 200}
    model_start.fill()
    assert _steps("chat") == [("ollama", "qwen3:14b")] and _steps("vision") == [("ollama", model_start.EYES)]
    assert not home["pulled"]                                               # nothing starts before he says go on
    assert model_start.confirm()["ok"]
    assert ("qwen3:14b", "chat") in home["pulled"] and home["pulled"][-1][1] == "embedding"
    assert len(home["pulled"]) == len(set(home["pulled"]))


def test_the_graphics_card_does_the_background_work(home):
    home["up"], home["hw"] = {"ollama", "claude"}, {"ram_gb": 64, "vram_gb": 16, "free_gb": 200}
    home["here"] = [{"model": "qwen3:14b", "size_gb": 9.3}]
    model_start.fill()
    assert _steps("fast") == [("ollama", "qwen3:14b"), ("claude", "haiku")]
    assert _steps("chat") == [("claude", "sonnet"), ("ollama", "qwen3:14b")] and _steps("vision") == [("claude", "sonnet")]


def test_a_small_computer_leaves_the_talking_to_the_cloud(home):
    home["up"], home["hw"] = {"ollama", "claude"}, {"ram_gb": 3.7, "vram_gb": 0, "free_gb": 15}
    model_start.fill()
    assert _steps("chat") == [("claude", "sonnet")] and _steps("embedding")[0][0] == "ollama"


def test_a_small_computer_never_downloads_what_it_cannot_run(home):
    """Raspberry Pi with 4 GB, no cloud connected yet: «Next» must not fetch the 6.6 GB of the light model."""
    home["up"], home["hw"] = {"ollama"}, {"ram_gb": 3.7, "vram_gb": 0, "free_gb": 15}
    model_start.fill()
    assert _steps("chat") == _steps("vision") == []
    assert not model_start.confirm()["ok"] and all(use == "embedding" for _, use in home["pulled"])
    home["here"] = [{"model": "qwen3:0.6b", "size_gb": 0.5}]
    model_start.fill()
    assert _steps("chat") == [("ollama", "qwen3:0.6b")] and _steps("vision") == []
    home["up"] = {"ollama", "claude"}
    model_start.fill()
    assert _steps("chat")[0] == ("claude", "sonnet") and _steps("vision") == [("claude", "sonnet")]


def test_a_program_that_is_off_is_not_ready(home):
    home["up"] = set()
    assert not next(s for s in model_choice.services() if s["name"] == "ollama")["ready"]
