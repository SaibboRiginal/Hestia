"""assistant_profile: Hestia's persona + the user's instructions + memory for another AI (mod «hestia» in Claude).

SPEC docs/work/2026-10-30-hestia-in-claude §3.3. No LLM, Themis and Archive mocked."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from core.services import assistant_profile, oracle_settings


def _memory(facts):
    svc = MagicMock()
    svc.recall.return_value = (True, [{"fact": f} for f in facts])
    return svc


def _build(memory=None, *, max_tokens=5000, instructions=None):
    with patch.object(oracle_settings, "get_int", return_value=max_tokens), \
            patch.object(oracle_settings, "chat_instructions", return_value=instructions or []):
        return assistant_profile.build(memory)


@pytest.mark.unit
class TestProfile:
    def test_persona_without_telegram_formatting(self):
        text = _build()["text"]
        assert text.startswith("You are Hestia")
        assert "TELEGRAM" not in text.upper() and "{" not in text.split("INSIDE CLAUDE")[0]
        assert "YOU ARE Hestia INSIDE CLAUDE" in text and "memory_note" in text and "LANGUAGE:" in text

    def test_user_instructions_and_memory(self):
        out = _build(_memory(["Va in palestra il martedì", "Non mangia latticini"]),
                     instructions=["Tono: diretto, essenziale, niente preamboli.", "Istruzioni dell'utente: breve"])
        assert "Tono: diretto" in out["text"] and "Istruzioni dell'utente: breve" in out["text"]
        assert "- Va in palestra il martedì" in out["text"] and out["memories"] == 2

    def test_cap_drops_memory_first(self):
        facts = [f"Fatto numero {i} " + "x" * 200 for i in range(20)]
        fixed_tokens = _build()["tokens_estimate"]
        cap = fixed_tokens + 300
        out = _build(_memory(facts), max_tokens=cap)
        assert len(out["text"]) <= cap * 4 + 200    # fixed parts are never cut, memory fills what is left
        assert out["memories"] > 0
        assert out["memories"] < 20

    def test_revision_follows_content(self):
        a = _build(_memory(["A"]))["revision"]
        assert a == _build(_memory(["A"]))["revision"]
        assert a != _build(_memory(["B"]))["revision"]

    def test_memory_down_still_answers(self):
        svc = MagicMock()
        svc.recall.side_effect = RuntimeError("archive down")
        out = _build(svc)
        assert out["memories"] == 0 and "You are Hestia" in out["text"]

    def test_unknown_client_falls_back_to_claude(self):
        with patch.object(oracle_settings, "get_int", return_value=1500), \
                patch.object(oracle_settings, "chat_instructions", return_value=[]):
            assert assistant_profile.build(None, client="other")["client"] == "claude"

    def test_default_cap_leaves_room_for_instructions_and_memory(self):
        """The full system prompt (2026-12-14) is ~3,000 tokens: the default must still carry the owner's
        instructions and memories into the other AI."""
        out = _build(_memory(["Va in palestra il martedì"]), max_tokens=5000, instructions=["Tono: diretto"])
        assert "Tono: diretto" in out["text"] and out["memories"] == 1


@pytest.mark.unit
def test_profile_carries_the_owner_language():
    """The mod's band texts follow Hestia's «Language» setting, read from the profile."""
    from core.services import prompt_config
    with patch.object(prompt_config, "owner_language", return_value="en"):
        assert _build()["language"] == "en"


@pytest.mark.unit
def test_profile_carries_the_assistant_name():
    """«Hestia» is the app: the band calls the assistant by the name the owner chose."""
    from core.services import prompt_config
    with patch.object(prompt_config, "assistant_label", return_value="Luna"):
        assert _build()["name"] == "Luna"


@pytest.mark.unit
def test_contract_keeps_the_sentence_the_mod_reads_the_name_from():
    """A mod newer than its Hestia reads the name from this sentence (`nameOf` in the mod)."""
    from core.services import prompt_config
    assert "YOU ARE {assistant} INSIDE CLAUDE" in prompt_config._DEFAULT_PROMPTS["client_contract_claude"]
