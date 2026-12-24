"""The voice on a small computer (a Raspberry Pi): the cloud first, then light models (2026-12-24-any-local-model)."""
from __future__ import annotations

import pytest

from app.core import voice_setup
from app.core.blocks import CHAINS_KEY, DEFAULT_CHAINS, SMALL_CHAINS, Blocks, is_small

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("hw,small", [({"ram_gb": 3.7, "vram_gb": 0}, True), ({"ram_gb": 64, "vram_gb": 16}, False),
                                      ({"ram_gb": 4, "vram_gb": 8}, False), ({}, False), (None, False)])
def test_what_is_small(hw, small):
    assert is_small(hw) is small


def test_chains_nobody_touched_follow_the_computer():
    saved = {CHAINS_KEY: DEFAULT_CHAINS}
    b = Blocks(lambda key, default: saved.get(key, default))
    assert b.chains()["voice"]["steps"][0]["provider"] == "kokoro"
    b.small = True
    assert b.chains()["voice"]["steps"] == SMALL_CHAINS["voice"]["steps"]
    assert [s["provider"] for s in b.chains()["listen"]["steps"]] == ["groq", "whisper-locale"]
    saved[CHAINS_KEY] = {"voice": DEFAULT_CHAINS["voice"]}          # the owner's choice wins, also a heavy one
    assert b.chains()["voice"]["steps"][0]["provider"] == "kokoro"


def test_the_setup_says_what_suits_a_small_computer(monkeypatch):
    monkeypatch.setattr(voice_setup, "found_programs", lambda blocks, hosts=None: [])
    b = Blocks(lambda key, default: default)
    b.small = True
    cat = voice_setup.catalog(b)
    voice, listen = cat["voice"]["providers"], cat["listen"]["providers"]
    assert voice[0]["type"] == "piper"
    whisper = next(p for p in listen if p["type"] == "whisper_local")
    if whisper["models"]:
        assert [m["id"] for m in whisper["models"] if m.get("recommended")] == ["base"]
        assert next(m for m in whisper["models"] if m["id"] == "small")["note"] != voice_setup.WHISPER_NOTES["small"]
    assert next(p for p in listen if p["name"] == "groq")["note"]
