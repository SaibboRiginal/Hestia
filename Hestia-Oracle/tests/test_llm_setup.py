"""Tests — guided setup «Cervello» (docs/work/2026-10-30-one-click-setup §4.2). No network: providers mocked."""
from __future__ import annotations

import pytest

from core.services import llm_chains, llm_providers, llm_setup, oracle_settings

pytestmark = pytest.mark.unit


def _keys(monkeypatch, *names):
    for name in names:
        monkeypatch.setenv(llm_providers.key_env(name), "test-key")


def test_recommend_by_vram():
    assert llm_setup.recommend(0, 32)["model"] == "gemma4:e4b"
    assert llm_setup.recommend(8, 32)["model"] == "qwen3:8b"
    assert llm_setup.recommend(16, 64)["model"] == "qwen3:14b"


def test_summary_sentence():
    chains = {"fast": {"steps": [{"provider": "ollama", "model": "qwen3:8b"},
                                   {"provider": "gemini", "model": "gemini-flash-latest"}]}}
    assert llm_setup.summary(chains) == ("Ti risponde qwen3:8b sul tuo computer; "
                                         "se non c'è, Gemini Flash nel cloud.")


def test_test_without_key_says_so(monkeypatch):
    monkeypatch.delenv(llm_providers.key_env("gemini"), raising=False)
    result = llm_setup.test("gemini")
    assert result == {"ok": False, "detail": "Manca la chiave."}


def test_test_bad_key_in_plain_words(monkeypatch):
    _keys(monkeypatch, "gemini")
    import requests

    class _Resp:
        status_code, ok = 400, False
    monkeypatch.setattr(requests, "get", lambda *a, **k: _Resp())
    assert llm_setup.test("gemini")["detail"] == "La chiave non è valida."


def test_pull_rejects_bad_names():
    assert llm_setup.pull("rm -rf")["ok"] is False
    assert llm_setup.pull("")["ok"] is False


def test_use_machine_points_ollama_at_satellite(monkeypatch):
    stored = {}
    monkeypatch.setattr(oracle_settings.settings, "get", lambda key, default=None: stored.get(key, default))
    monkeypatch.setattr(oracle_settings.settings, "put",
                        lambda key, value, **kw: stored.__setitem__(key, value) or True)
    assert llm_setup.use_machine("192.168.1.20", "PC studio")["ok"]
    assert stored[oracle_settings.PROVIDERS_KEY]["ollama"]["url"] == "http://192.168.1.20:11434"
    assert llm_setup.machine()["address"] == "192.168.1.20"
    assert "gemini" in stored[oracle_settings.PROVIDERS_KEY]            # the other providers stay
    assert llm_setup.use_machine("")["ok"]
    assert stored[oracle_settings.PROVIDERS_KEY]["ollama"]["url"] == ""
    assert llm_setup.machine()["address"] == ""
    assert llm_setup.use_machine("bad host/x")["ok"] is False


def test_local_models_lists_ollama_chat_models_with_fit_warning(monkeypatch):
    """The setup shows what is already in Ollama (not a hand list): embedding models out, too-big ones flagged."""
    class _Resp:
        ok = True
        def raise_for_status(self): pass
        def json(self):
            return {"models": [
                {"name": "qwen3:14b", "size": 9.3e9, "details": {"family": "qwen3", "parameter_size": "14.8B"}},
                {"name": "llama3.3:70b", "size": 42e9, "details": {"family": "llama"}},
                {"name": "qwen3-embedding:0.6b", "size": 0.6e9, "details": {"family": "qwen3"}},
                {"name": "nomic-bert", "size": 0.3e9, "details": {"family": "nomic-bert", "families": ["nomic-bert"]}},
                {"name": "gemma4:e4b", "size": 3.3e9, "details": {}}]}
    import requests
    monkeypatch.setattr(llm_providers, "get", lambda name: {"type": "ollama"})
    monkeypatch.setattr(llm_providers, "url", lambda name: "http://ollama")
    monkeypatch.setattr(requests, "get", lambda *a, **k: _Resp())
    rows = llm_setup.local_models(16)
    assert [r["model"] for r in rows] == ["qwen3:14b", "gemma4:e4b", "llama3.3:70b"]
    assert [r["fits"] for r in rows] == [True, True, False]
    assert rows[0]["params"] == "14.8B"
    assert all(r["fits"] for r in llm_setup.local_models(0))      # card unknown: no warning


class _ListResp:
    status_code, ok = 200, True

    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


def test_test_reads_the_model_list_and_spends_no_tokens(monkeypatch):
    """Marko 2026-11-06: «Test» must cost (almost) nothing and never ask the key twice: the list is the check."""
    _keys(monkeypatch, "gemini")
    import requests
    import agents.universal_agent as ua
    monkeypatch.setattr(ua, "UniversalAgent", lambda **kw: pytest.fail("no model call when the list can be read"))
    monkeypatch.setattr(requests, "get", lambda *a, **k: _ListResp({"models": [
        {"name": "models/gemini-3-flash", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-3-flash-lite", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-embedding-002", "supportedGenerationMethods": ["embedContent"]}]}))
    result = llm_setup.test("gemini")
    assert result["ok"] and result["models"] == ["gemini-3-flash", "gemini-3-flash-lite"]
    assert result["model"] == "gemini-3-flash-lite"            # the default alias is gone: the cheapest-looking one
    assert llm_setup.test("gemini", "gemini-3-flash")["model"] == "gemini-3-flash"


def test_test_without_a_list_makes_one_tiny_call(monkeypatch):
    monkeypatch.setattr(llm_setup, "_list_checked", lambda provider: (None, ""))
    import agents.universal_agent as ua

    class _Agent:
        def __init__(self, **kw):
            pass

        def ask(self, prompt):
            return "ok"
    monkeypatch.setattr(ua, "UniversalAgent", _Agent)
    monkeypatch.setattr(llm_providers, "available", lambda name, model="": (True, "ok"))
    result = llm_setup.test("deepseek", "deepseek-chat")
    assert result["ok"] and result["model"] == "deepseek-chat"


def test_a_failed_call_never_shows_the_raw_error(monkeypatch):
    monkeypatch.setattr(llm_setup, "_list_checked", lambda provider: (None, ""))
    import agents.universal_agent as ua

    class _Agent:
        def __init__(self, **kw):
            pass

        def ask(self, prompt):
            raise ConnectionError("HTTPConnectionPool(host='10.0.0.9', port=11434): /app/core/secret.py")
    monkeypatch.setattr(ua, "UniversalAgent", _Agent)
    monkeypatch.setattr(llm_providers, "available", lambda name, model="": (True, "ok"))
    result = llm_setup.test("deepseek", "deepseek-chat")
    assert result["ok"] is False and result["detail"]
    assert "10.0.0.9" not in result["detail"] and "/app" not in result["detail"]


def test_pull_skips_a_model_already_in_ollama(monkeypatch):
    """A model made from a Modelfile is on no registry: «già presente», not «non esiste su Ollama»."""
    import requests
    monkeypatch.setattr(requests, "get", lambda *a, **k: _ListResp({"models": [{"name": "gemma-4-26B-A4B-it-UD-IQ4_NL:latest"}]}))
    out = llm_setup.pull("gemma-4-26B-A4B-it-UD-IQ4_NL:latest")
    assert out["ok"] and out["already"] and out["state"] == "done"


def test_is_local_by_type_then_address(monkeypatch):
    provs = {"ollama": {"type": "ollama", "url": ""},
             "lmstudio": {"type": "openai", "url": "http://host.docker.internal:1234/v1"},
             "home": {"type": "openai", "url": "http://192.168.1.20:8000/v1"},
             "deepseek": {"type": "openai", "url": "https://api.deepseek.com/v1"},
             "gemini": {"type": "gemini", "url": ""}}
    monkeypatch.setattr(oracle_settings.settings, "get", lambda key, default=None: provs)
    assert [n for n in provs if llm_providers.is_local(n)] == ["ollama", "lmstudio", "home"]


def test_runtimes_finds_lm_studio_and_lists_its_models(monkeypatch):
    monkeypatch.setattr(llm_setup, "_ollama_up", lambda: False)
    monkeypatch.setattr(llm_setup, "_host", lambda: "host.docker.internal")
    monkeypatch.setattr(llm_providers, "providers", lambda: {})
    answers = {"http://host.docker.internal:1234/v1": ["qwen3-14b", "text-embedding-nomic-embed-text-v1.5"]}
    monkeypatch.setattr(llm_setup, "_probe_openai", lambda base: answers.get(base))
    rows = {r["name"]: r for r in llm_setup.runtimes(16)}
    assert rows["ollama"]["found"] is False
    assert rows["lmstudio"]["found"] is True and not rows["lmstudio"]["configured"]
    assert [m["model"] for m in rows["lmstudio"]["models"]] == ["qwen3-14b"]
    assert rows["lmstudio"]["embed"] == ["text-embedding-nomic-embed-text-v1.5"]
    assert rows["jan"]["found"] is False and rows["vllm"]["models"] == []


def test_key_ok_preselects_more_than_one_model_in_order(monkeypatch):
    """Marko 2026-11-06 (fourth time): a working key must not stop on «pick a model»: two models are preselected,
    the second as the fallback, and speech/picture models are never among them."""
    _keys(monkeypatch, "gemini")
    import requests
    monkeypatch.setattr(requests, "get", lambda *a, **k: _ListResp({"models": [
        {"name": f"models/{m}", "supportedGenerationMethods": ["generateContent"]}
        for m in ("gemini-2.5-flash-preview-tts", "gemini-2.5-pro", "gemini-2.5-flash", "gemini-flash-lite-latest")]}))
    result = llm_setup.test("gemini")
    assert result["recommended"] == ["gemini-flash-lite-latest", "gemini-2.5-flash"]


def test_runtimes_also_look_on_another_computer_of_the_house(monkeypatch):
    """Marko 2026-11-06: «locale» may be another PC of the house (Hestia on a Raspberry, the models on the PC)."""
    monkeypatch.setattr(llm_setup, "_ollama_up", lambda: False)
    monkeypatch.setattr(llm_setup, "_host", lambda: "host.docker.internal")
    monkeypatch.setattr(llm_providers, "providers", lambda: {})
    monkeypatch.setattr(llm_setup, "_probe_openai", lambda base: ["qwen3-14b"] if base == "http://192.168.1.20:1234/v1" else None)
    monkeypatch.setattr(llm_setup, "_ollama_models", lambda base, vram=0, timeout=5: (
        [{"model": "qwen3:8b", "size_gb": 5.2, "params": "8B", "quant": "Q4", "fits": True}] if "192.168.1.20" in base else None))
    monkeypatch.setattr(llm_setup, "_ollama_embed", lambda base: ["qwen3-embedding:0.6b"])
    rows = {r["name"]: r for r in llm_setup.runtimes(16, "192.168.1.20, bad host!, 192.168.1.20")}
    assert rows["ollama-192-168-1-20"]["type"] == "ollama" and rows["ollama-192-168-1-20"]["host"] == "192.168.1.20"
    assert rows["ollama-192-168-1-20"]["embed"] == ["qwen3-embedding:0.6b"]
    assert rows["lmstudio-192-168-1-20"]["label"] == "LM Studio · 192.168.1.20"
    assert "jan-192-168-1-20" not in rows                      # another computer: only what answers there
    assert rows["lmstudio"]["host"] == "" and rows["lmstudio"]["found"] is False


def test_key_check_also_gives_the_cloud_memory_models(monkeypatch):
    _keys(monkeypatch, "gemini")
    import requests
    monkeypatch.setattr(requests, "get", lambda *a, **k: _ListResp({"models": [
        {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-embedding-001", "supportedGenerationMethods": ["embedContent"]}]}))
    result = llm_setup.test("gemini")
    assert result["models"] == ["gemini-2.5-flash"] and result["embed"] == ["gemini-embedding-001"]


def test_reload_keys_reads_own_env_without_restart(tmp_path, monkeypatch):
    """Round 6: the setup writes the key in Oracle's .env and Oracle re-reads it at once (no re-create)."""
    env = tmp_path / ".env"
    env.write_text("# ORACLE_KEY_OLD=x\nORACLE_KEY_GEMINI=\"abc\"\nOTHER_SECRET=no\nORACLE_KEY_EMPTY=\n")
    monkeypatch.setattr(llm_providers, "env_path", lambda: env)
    monkeypatch.setenv("ORACLE_KEY_GEMINI", "old")   # registers the undo: the reloaded value must not leak
    monkeypatch.delenv("OTHER_SECRET", raising=False)
    assert llm_providers.reload_keys() == ["ORACLE_KEY_GEMINI"]
    assert llm_providers.api_key("gemini") == "abc"
    import os
    assert "OTHER_SECRET" not in os.environ      # only its own provider keys


def test_test_lists_only_chat_models_and_embed_apart(monkeypatch):
    """Round 6 filter: «Modelli» shows chat models only, «Memoria» the embedding ones (Gemini has them too)."""
    _keys(monkeypatch, "gemini")
    listed = ["gemini-2.5-flash", "gemini-2.5-flash-preview-tts", "imagen-4.0-generate-001", "gemini-embedding-001",
              "gemini-2.5-flash-native-audio-dialog"]
    monkeypatch.setattr(llm_setup, "_list_checked", lambda provider: (listed, ""))
    out = llm_setup.test("gemini")
    assert out["models"] == ["gemini-2.5-flash"]
    assert out["embed"] == ["gemini-embedding-001"]


def test_a_reached_limit_means_the_access_is_good(monkeypatch):
    """The real words of Claude's program (25/12/2026): «Save and try» called them a failure."""
    import agents.universal_agent as ua
    from core.services import llm_chains

    class _Agent:
        def __init__(self, **kw):
            pass

        def ask(self, prompt):
            raise RuntimeError("claude CLI failed rc=1: You've hit your 5-hour limit · resets 4:20pm (Europe/Rome)")
    monkeypatch.setattr(ua, "UniversalAgent", _Agent)
    monkeypatch.setattr(llm_providers, "available", lambda name, model="": (True, "ok"))
    try:
        result = llm_setup.test("claude")
        assert result["ok"] and result["limited"] and ":20" in result["detail"]
        assert llm_chains.exhausted_until("claude", result["model"])
    finally:
        llm_chains.clear_exhausted()


@pytest.mark.parametrize("said, now, back", [
    ("You've hit your 5-hour limit · resets 4:20pm (Europe/Rome)", "2026-12-25T15:22+01:00", "2026-12-25T16:20+01:00"),
    ("You've hit your session limit · resets 1am (Europe/Rome)", "2026-12-25T22:00+01:00", "2026-12-26T01:00+01:00"),
    ("You've hit your weekly limit · resets Jan 2, 9am (UTC)", "2026-12-28T10:00+00:00", "2027-01-02T09:00+00:00"),
    ("Claude AI usage limit reached|1798210800", "2026-12-25T10:00+00:00", "2026-12-25T15:00+00:00")])
def test_the_limit_of_claude_says_when_it_comes_back(said, now, back):
    from datetime import datetime
    from hestia_common import claude_limit
    assert claude_limit.reached(said)
    assert claude_limit.resets_at(said, datetime.fromisoformat(now).timestamp()) == datetime.fromisoformat(back).timestamp()


def test_a_pull_ends_well(monkeypatch):
    """1.2.0: the model was downloaded and the last step broke on a missing import, so the page said «failed»."""
    import json
    import requests
    lines = [{"status": "pulling manifest"}, {"status": "pulling a", "digest": "a", "total": 100, "completed": 40},
             {"status": "pulling a", "digest": "a", "total": 100, "completed": 100}, {"status": "success"}]

    class Resp:
        status_code = 200
        text = ""

        def __enter__(self): return self
        def __exit__(self, *a): return False
        def raise_for_status(self): pass
        def iter_lines(self): return [json.dumps(x).encode() for x in lines]

    class Job:
        params = {"model": "embeddinggemma:300m", "base": "http://ollama:11434", "use": "embedding"}
        seen: list = []
        def progress(self, done, size): self.seen.append((done, size))
        def check(self): pass

    monkeypatch.setattr(requests, "post", lambda url, **k: Resp())
    monkeypatch.setattr(llm_providers, "ollama_caps", lambda base, model: ["embedding"])
    llm_setup._run_pull(Job())
    assert Job.seen[-1] == (100, 100)
