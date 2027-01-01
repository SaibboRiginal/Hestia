"""The page of the voice, the same the models have (dossier 2027-01-01-models-and-voice): lists that fill themselves, voices a person
can read, services that say why they do not work. No network: the lists of the services are replaced."""
from __future__ import annotations

import pytest
import requests

from app.core import voice_catalog, voice_setup
from app.core.blocks import CHAINS_KEY, DEFAULT_CHAINS, PROVIDERS_KEY, Blocks, ChainExhausted
from app.core.standards import STANDARDS, ElevenLabs
from app.core.voice_choice import KEY_LINKS, KEY_STEPS, ChoiceError, VoiceChoice

pytestmark = pytest.mark.unit


def _voice(vid, name, gender, word, lang="en", also=()):
    return ElevenLabs._voice({"voice_id": vid, "name": name, "labels": {"gender": gender, "descriptive": word, "language": lang, "accent": "american"},
                              "verified_languages": [{"language": x} for x in also]})


ELEVEN = [_voice("CwhRBWXz", "Roger - Laid-Back, Casual, Resonant", "male", "classy"), _voice("EXAVITQu", "Sarah - Mature, Reassuring", "female", "professional", also=("it",)),
          _voice("FGY2WhTY", "Laura", "female", "sassy"), _voice("XrExE9yK", "Matilda", "female", "warm", also=("it",)),
          _voice("nPczCjzI", "Brian", "male", "calm", also=("it",)), _voice("paola", "Paola", "female", "calm", lang="it")]


@pytest.fixture
def page(monkeypatch):
    stored: dict = {}
    blocks = Blocks(lambda key, default=None: stored.get(key, default))
    for std in ("whisper_local", "piper", "kokoro"):
        monkeypatch.setattr(type(STANDARDS[std]), "state", lambda self, p: "ready")
    monkeypatch.setattr(type(STANDARDS["elevenlabs"]), "voices", lambda self, p, language="it": ELEVEN)
    monkeypatch.setattr(type(STANDARDS["openai"]), "models", lambda self, p: [{"id": i, "label": i} for i in (
        "whisper-large-v3", "whisper-large-v3-turbo", "playai-tts")])
    for name in ("GROQ", "ELEVENLABS", "OPENAI", "GOOGLE"):
        monkeypatch.delenv(f"ECHO_KEY_{name}", raising=False)
    voice_catalog.forget()
    out = VoiceChoice(blocks, lambda key, value, **kw: stored.__setitem__(key, value) or True, lambda k, v: None, lambda: "it")
    out.stored = stored
    yield out
    voice_catalog.forget()


def _row(page, name):
    return next(r for r in page.rows() if r["id"] == name)


def _steps(page, name):
    return [(s["provider"], s["model"]) for s in _row(page, name)["steps"]]


def test_free_cloud_first_and_this_computer_behind(page, monkeypatch):
    monkeypatch.setenv("ECHO_KEY_GROQ", "k")
    monkeypatch.setenv("ECHO_KEY_ELEVENLABS", "k")
    assert page.fill()
    assert _steps(page, "listen") == [("groq", "whisper-large-v3-turbo"), ("whisper-locale", "small")]
    assert _steps(page, "listening-precise")[0] == ("groq", "whisper-large-v3")
    assert _steps(page, "voice") == [("elevenlabs", "paola"), ("kokoro", "if_sara"), ("piper", "it_IT-paola-medium")]
    assert [s["model_label"] for s in _row(page, "voice")["steps"]] == ["Paola", "Sara", "Paola"]
    assert not page.fill()                                            # nothing changed: nothing written


def test_a_small_computer_takes_light_models(page):
    page.blocks.small = True
    page.fill()
    assert _steps(page, "listen") == [("whisper-locale", "base")] and _steps(page, "voice") == [("piper", "it_IT-paola-medium")]


def test_a_list_the_owner_wrote_is_never_touched(page, monkeypatch):
    page.save("voice", [{"provider": "piper", "model": "it_IT-riccardo-x_low"}])
    monkeypatch.setenv("ECHO_KEY_ELEVENLABS", "k")
    page.fill()
    assert _steps(page, "voice") == [("piper", "it_IT-riccardo-x_low")]


def test_voices_say_who_they_are_and_never_an_id(page, monkeypatch):
    monkeypatch.setenv("ECHO_KEY_ELEVENLABS", "k")
    rows = page.options("elevenlabs", "voice")
    assert [r["label"] for r in rows if r["best"]][0] == "Paola" and sum(r["best"] for r in rows) == 4
    assert rows[0]["tags"] == ["Donna", "Calma"] and "italiano" in rows[0]["note"].lower()
    assert next(r for r in rows if r["label"] == "Roger")["tags"] == ["Uomo", "Calma"] and not next(r for r in rows if r["label"] == "Roger")["best"]
    for r in rows:
        assert r["value"] not in (r["label"], *r["tags"]) and r["value"] not in r["note"]


def test_what_is_saved_keeps_its_name_and_its_settings(page, monkeypatch):
    monkeypatch.setenv("ECHO_KEY_ELEVENLABS", "k")
    page.stored[CHAINS_KEY] = {**DEFAULT_CHAINS, "voice": {"label": "Voice", "direction": "voice", "steps": [
        {"provider": "kokoro", "model": "", "voice": "if_sara", "options": {"speed": 1.2}}]}}
    page.save("voice", [{"provider": "elevenlabs", "model": "EXAVITQu", "model_label": "Sarah"}, {"provider": "kokoro", "model": "if_sara"}])
    saved = page.stored[CHAINS_KEY]["voice"]["steps"]
    assert saved[1]["options"] == {"speed": 1.2} and saved[0]["voice"] == "EXAVITQu"
    assert _row(page, "voice")["steps"][0]["model_label"] == "Sarah"


@pytest.mark.parametrize("steps", [[], None, [{"provider": "nobody", "model": "m"}], [{"provider": "groq", "model": ""}]])
def test_an_empty_or_unknown_list_is_refused(page, steps):
    with pytest.raises(ChoiceError):
        page.save("voice", steps)


def test_what_was_removed_can_come_back(page, monkeypatch):
    page.drop_service("piper")
    gone = next(s for s in page.services() if s["name"] == "piper")
    assert not gone["saved"] and gone["local"] and all(s["provider"] != "piper" for r in page.rows() for s in r["steps"])
    page.save_service("piper")
    assert next(s for s in page.services() if s["name"] == "piper")["ready"]


def test_a_program_found_at_home_keeps_its_kind(page, monkeypatch):
    monkeypatch.setattr(voice_setup, "_probe_openai", lambda base, model="": None)
    monkeypatch.setattr(voice_setup, "_probe_wyoming", lambda host, port: (
        {"listen": [], "voice": [], "voices": [{"id": "it_IT-paola-medium", "label": "x"}]} if port == 10200 else None))
    here = page.found()
    assert [f["type"] for f in here["found"]] == ["wyoming"] and any(p["name"] == "speaches" for p in here["programs"])
    f = here["found"][0]
    page.save_service(f["name"], f["label"], f["url"], f["type"])
    assert page.stored[PROVIDERS_KEY]["wyoming-piper"]["type"] == "wyoming"
    page._awake["wyoming-piper"] = (1e18, False)
    assert page.state(page.blocks.providers()["wyoming-piper"]) == (False, "Il programma è spento.")


def test_a_service_says_what_to_choose_for_its_key(page):
    for s in page.services():
        if s["needs"] == "key":
            assert s["key_link"] == KEY_LINKS[s["name"]] and len(s["key_steps"]) == len(KEY_STEPS[s["name"]])
            assert not s["ready"] and s["detail"] == "Manca la chiave."
    assert "Voices" in " ".join(next(s for s in page.services() if s["name"] == "elevenlabs")["key_steps"])


def test_the_voices_of_groq_are_not_offered_to_who_does_not_speak_english(page):
    assert next(s for s in page.services() if s["name"] == "groq")["uses"] == ["listen"]
    page._language = lambda: "en"
    assert "voice" in next(s for s in page.services() if s["name"] == "groq")["uses"]


def test_a_service_that_cannot_be_reached_waits_behind_the_others(page, monkeypatch):
    monkeypatch.setenv("ECHO_KEY_GROQ", "k")
    page.fill()
    asked = []

    def call(p, s):
        asked.append(p["name"])
        if p["name"] == "groq":
            raise requests.ConnectTimeout("off")
        return "ok"
    assert page.blocks.run("x.listen", "listen", call)[0] == "ok" and page.blocks.run("x.listen", "listen", call)[0] == "ok"
    assert asked == ["groq", "whisper-locale", "whisper-locale"]
    assert not _row(page, "listen")["steps"][0]["available"]
    page.blocks.note_answered("groq")
    assert _row(page, "listen")["steps"][0]["available"]


def test_alone_it_is_tried_again_all_the_same(page, monkeypatch):
    monkeypatch.setenv("ECHO_KEY_GROQ", "k")
    page.save("listen", [{"provider": "groq", "model": "whisper-large-v3"}])
    page.blocks.note_silent("groq")
    assert page.blocks.run("x.listen", "listen", lambda p, s: "ok")[0] == "ok"
    with pytest.raises(ChainExhausted):
        page.blocks.run("x.listen", "listen", lambda p, s: 1 / 0)


def test_one_use_can_have_a_list_of_its_own(page):
    page.give_own("echo.test.voice")
    page.save("use.echo.test.voice", [{"provider": "piper", "model": "it_IT-paola-medium"}])
    assert page.blocks.usecase_config("echo.test.voice", "voice")["chain"] == "use.echo.test.voice"
    page.drop_own("use.echo.test.voice")
    assert page.blocks.usecase_config("echo.test.voice", "voice")["chain"] == "voice"


def test_a_refused_key_is_told_and_not_tried_again(page, monkeypatch):
    monkeypatch.setenv("ECHO_KEY_ELEVENLABS", "wrong")
    page.blocks.note_key("elevenlabs", False)
    assert page.state(page.blocks.providers()["elevenlabs"]) == (False, "La chiave non è valida.")
    monkeypatch.setenv("ECHO_KEY_ELEVENLABS", "right")
    assert page.state(page.blocks.providers()["elevenlabs"])[0]


@pytest.mark.unit
def test_only_the_address_of_openai_itself_has_its_usual_speech_model(monkeypatch):
    vc = voice_catalog
    monkeypatch.setattr(STANDARDS["openai"], "models", lambda p: [{"id": "kokoro-tts"}])
    assert vc.speech_model({"type": "openai", "url": "https://api.openai.com/v1"}) == ""
    assert vc.speech_model({"type": "openai", "url": ""}) == ""
    assert vc.speech_model({"type": "openai", "url": "http://home.example/api.openai.com/v1"}) == "kokoro-tts"
