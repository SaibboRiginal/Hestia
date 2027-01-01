"""The page «Models»: one ordered list per job, from any service (dossier 2026-12-24-clear-model-choice part 2).
No network: Themis, the keys and the providers' state are replaced."""
from __future__ import annotations

import pytest

from hestia_common.i18n import t as tr

from core.services import external_agent, llm_chains, llm_providers, model_choice, oracle_settings

pytestmark = pytest.mark.unit

GEMINI = {"provider": "gemini", "model": "gemini-flash-latest"}
OPUS = {"provider": "claude", "model": "claude-opus-5-6"}
LOCAL = {"provider": "ollama", "model": "gemma4:e4b"}


@pytest.fixture(autouse=True)
def home(monkeypatch):
    """Settings kept in memory, every service answers."""
    values = oracle_settings.settings._effective
    for key in (oracle_settings.CHAINS_KEY, oracle_settings.USECASES_KEY, oracle_settings.PROVIDERS_KEY, oracle_settings.BRAIN_MODE):
        monkeypatch.setitem(values, key, values.get(key))
    monkeypatch.setattr(oracle_settings.settings, "put", lambda *a, **k: True)
    monkeypatch.setattr(oracle_settings.settings, "took", lambda k, v: values.__setitem__(k, v))
    monkeypatch.setattr(llm_providers, "available", lambda name, model="": (True, "ok"))
    llm_chains._exhausted.clear()
    yield values
    llm_chains._exhausted.clear()


def _row(name):
    return next(r for r in model_choice.rows() if r["id"] == name)


def _pairs(steps):
    return [(s["provider"], s["model"]) for s in steps]


def test_every_job_has_its_row_with_names_people_read():
    rows = model_choice.rows()
    assert [r["id"] for r in rows if r["job"]] == list(model_choice.JOBS)
    assert _row("chat")["steps"][-1]["model_label"].startswith("Gemini")
    assert any(u["id"] == "oracle.general" for u in _row("chat")["uses"]) and _row("embedding")["use"] == "embedding"


def test_a_home_saved_before_keeps_its_conversation_models(home):
    home[oracle_settings.CHAINS_KEY] = {"fast": {"label": "Fast", "steps": [LOCAL]}, "embedding": {"steps": [LOCAL]}}
    assert _pairs(_row("chat")["steps"]) == _pairs([LOCAL])
    assert llm_chains.usecase_config("oracle.general")["chain"] == "chat"


def test_saving_a_list_changes_who_answers_and_nothing_else():
    before = _pairs(_row("fast")["steps"])
    model_choice.save("chat", [OPUS, {**GEMINI, "thinking": "true"}, GEMINI, {"provider": "", "model": "x"}])
    row = _row("chat")
    assert _pairs(row["steps"]) == _pairs([OPUS, GEMINI]) and row["steps"][1]["thinking"] == "high"      # «always», written before the levels
    assert row["steps"][1]["levels"] == ["low", "medium", "high"]
    assert _pairs(_row("fast")["steps"]) == before


@pytest.mark.parametrize("steps", [[], None, [{"provider": "nobody", "model": "m"}]])
def test_an_empty_or_unknown_list_is_refused(steps):
    with pytest.raises(model_choice.ChoiceError):
        model_choice.save("chat", steps)


def test_claude_first_answers_the_chat_itself_and_the_next_takes_over():
    model_choice.save("chat", [OPUS, GEMINI])
    assert external_agent.mode_for("oracle.general") == "external"
    assert external_agent.brain("oracle.general")["model"] == OPUS["model"]
    external_agent._step_failed("oracle.general", external_agent.brain("oracle.general"), RuntimeError("down"))
    assert external_agent.mode_for("oracle.general") == "internal"       # no second try: Gemini answers
    assert external_agent.falls_back("oracle.general")
    model_choice.save("chat", [GEMINI, OPUS])
    llm_chains._exhausted.clear()
    assert external_agent.mode_for("oracle.general") == "internal"


def test_the_older_brain_mode_shows_its_model_until_a_list_is_written(home, monkeypatch):
    home[oracle_settings.BRAIN_MODE] = "external"
    monkeypatch.setitem(home, oracle_settings.BRAIN_MODEL, "opus")
    assert _pairs(_row("chat")["steps"])[0] == ("claude", "opus")
    model_choice.save("chat", [GEMINI])
    assert _pairs(_row("chat")["steps"]) == _pairs([GEMINI]) and external_agent.mode_for("oracle.general") == "internal"


def test_the_only_model_that_failed_is_not_paused():
    model_choice.save("chat", [OPUS])
    llm_chains.rest("oracle.general", OPUS)
    assert not llm_chains.exhausted_until(OPUS["provider"], OPUS["model"])


def test_one_use_can_have_a_list_of_its_own_and_go_back(home):
    row = model_choice.give_own("oracle.reasoning")
    assert llm_chains.usecase_config("oracle.reasoning")["chain"] == row and _row(row)["own"]
    model_choice.save(row, [GEMINI])
    assert _pairs(llm_chains.chain_steps("oracle.reasoning")) == _pairs([GEMINI])
    model_choice.drop_own(row)
    assert llm_chains.usecase_config("oracle.reasoning")["chain"] == "strong" and row not in llm_chains.chains()
    with pytest.raises(model_choice.ChoiceError):
        model_choice.drop_own("chat")


def test_any_service_can_be_connected_and_removed(home):
    assert model_choice.save_service("", "My Server", "http://192.168.1.9:8000/v1") == "my-server"
    assert llm_providers.get("my-server")["type"] == "openai"
    model_choice.save("chat", [{"provider": "my-server", "model": "m"}, GEMINI])
    model_choice.drop_service("my-server")
    assert "my-server" not in llm_providers.providers() and _pairs(_row("chat")["steps"]) == _pairs([GEMINI])
    with pytest.raises(model_choice.ChoiceError):
        model_choice.save_service("x", "X", "ftp://nowhere")
    with pytest.raises(model_choice.ChoiceError):
        model_choice.save_service("x", "X", "")


def test_a_service_alone_in_a_list_can_be_removed_and_the_list_waits_for_the_next_one():
    model_choice.save("chat", [GEMINI])
    model_choice.drop_service("gemini")
    assert "gemini" not in llm_providers.providers() and _row("chat")["steps"] == []
    assert llm_chains.chains()["chat"]["auto"]                  # the next service connected fills it


def test_services_never_show_a_key(monkeypatch):
    monkeypatch.setenv("ORACLE_KEY_GEMINI", "sk-secret")
    monkeypatch.setenv("ORACLE_KEY_CLAUDE", "tok-secret")
    view = model_choice.view()
    assert "sk-secret" not in str(view) and "tok-secret" not in str(view) and next(s for s in view["services"] if s["name"] == "claude")["key_set"]
    assert {"openai", "mistral"} <= {s["name"] for s in view["services"] if not s["saved"]}
    rows = {s["name"]: s["key_hint"] for s in view["services"]}
    assert rows["gemini"] == rows["claude"] == "•" and rows["openai"] == ""        # a short key tells only that it is there
    monkeypatch.setenv("ORACLE_KEY_GEMINI", "AIza-a-real-long-key-7Qx2")
    assert next(s for s in model_choice.view()["services"] if s["name"] == "gemini")["key_hint"] == "7Qx2"


def test_a_wish_in_words_puts_the_named_models_first(monkeypatch):
    monkeypatch.setenv("ORACLE_KEY_GEMINI", "k")
    options = {"claude": [{"value": "claude-opus-5-6", "label": "Opus 5.6"}, {"value": "claude-sonnet-5-6", "label": "Sonnet 5.6"}],
               "gemini": [{"value": "gemini-pro-latest", "label": "Gemini Pro"}, {"value": "gemini-flash-latest", "label": "Gemini Flash"}]}
    monkeypatch.setattr(llm_providers, "model_options", lambda name, use="": options.get(name, []))
    before = _pairs(_row("code")["steps"])
    value, words = model_choice.wish("code", ["Opus", "gemini flash"])
    now = _pairs(value["code"]["steps"])
    assert now[:2] == [("claude", "claude-opus-5-6"), ("gemini", "gemini-flash-latest")] and set(before) <= set(now)
    assert "Opus 5.6, Gemini Flash" in words and _pairs(_row("code")["steps"]) == before      # only a proposal
    with pytest.raises(model_choice.ChoiceError):
        model_choice.wish("code", ["llama nine"])
    with pytest.raises(model_choice.ChoiceError):
        model_choice.wish("cooking", ["Opus"])


def test_thinking_of_a_step_reaches_claude():
    model_choice.save("chat", [{**OPUS, "thinking": "true"}])
    assert external_agent.brain("oracle.general")["effort"] == "high"
    assert "--effort" in external_agent.ClaudeCodeAgent.command("m", "", "", "", "high")
    assert "--effort" not in external_agent.ClaudeCodeAgent.command("m", "", "", "")


def test_a_refused_key_is_told_on_the_row_too_until_another_one_works(monkeypatch):
    """The window said «not valid» while the row still said «ready»; and after a good key the row kept the old no."""
    key = {"now": "wrong"}
    monkeypatch.setattr(llm_providers, "api_key", lambda name: key["now"])
    row = lambda: next(s for s in model_choice.services() if s["name"] == "gemini")
    assert row()["ready"]
    llm_providers.note_key("gemini", False)
    assert not row()["ready"] and row()["detail"] == tr("The key is not valid.")
    key["now"] = "another"
    assert row()["ready"]
    key["now"] = "wrong"
    llm_providers.note_key("gemini", True)
    assert row()["ready"]


def test_a_service_that_cannot_be_reached_waits_with_all_its_models(monkeypatch):
    """20b of the real test: every model of a service that is off was tried in turn."""
    flash, pro = GEMINI, {"provider": "gemini", "model": "gemini-pro-latest"}
    model_choice.save("chat", [flash, pro, LOCAL])
    llm_providers.note_silent("gemini")
    try:
        assert [s["provider"] for _, s in llm_chains.usable("oracle.general")][0] == "ollama"
        assert not _row("chat")["steps"][1]["available"]
    finally:
        llm_providers._silent.clear()
    assert [s["provider"] for _, s in llm_chains.usable("oracle.general")][0] == "gemini"


def test_a_cloud_service_of_the_usual_standard_needs_its_key(home):
    home[oracle_settings.PROVIDERS_KEY] = {**llm_providers.DEFAULT_PROVIDERS, "deepseek": dict(model_choice.PRESETS["deepseek"]),
                                           "house": {"type": "openai", "label": "House", "url": "http://192.168.1.9:1234/v1"}}
    assert llm_providers.needs_key("deepseek") and not llm_providers.needs_key("house") and not llm_providers.needs_key("ollama")


def test_a_program_found_at_home_keeps_its_kind(home):
    model_choice.save_service("ollama-pc", "Ollama PC", "http://192.168.1.9:11434", "ollama")
    assert home[oracle_settings.PROVIDERS_KEY]["ollama-pc"]["type"] == "ollama"


def test_ollama_taken_off_can_be_connected_again(home):
    home[oracle_settings.PROVIDERS_KEY] = {"gemini": {"type": "gemini", "label": "Gemini", "url": ""}, "ollama": {"type": "ollama", "label": "Ollama", "url": ""}}
    model_choice.drop_service("ollama")
    assert "ollama" not in llm_providers.providers()
    model_choice.save_service("ollama", "", llm_providers.ollama_host(), "ollama")
    assert home[oracle_settings.PROVIDERS_KEY]["ollama"]["type"] == "ollama" and not home[oracle_settings.PROVIDERS_KEY]["ollama"]["url"]


def test_every_key_says_what_to_choose_when_it_is_made():
    rows = {s["name"]: s for s in model_choice.view()["services"]}
    assert all(rows[n]["key_steps"] and rows[n]["key_link"] for n in model_choice.PRESETS if n != "claude")
