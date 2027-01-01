"""Echo: text made speakable, sentence cutting, silence, providers/keys, chains (fallback, quota skip, external mode),
uses, files and streams, kept audio rules, usage, endpoints and manifest.

Fake engines and a fake Archive: no model, no network. Tests that convert audio need ffmpeg (skipped without it).
Markers: unit, api
"""
import base64
import math
import struct
import time
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_ROOT = Path(__file__).parents[1]
for _p in (str(_ROOT), str(_ROOT.parent / "Hestia-Shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.core import audio  # noqa: E402
from app.core.blocks import Blocks, ChainExhausted, key_env  # noqa: E402
from app.core.keep import Keep  # noqa: E402
from app.core.service import Echo, Invalid, NotFound  # noqa: E402
from app.core.standards import STANDARDS, EngineError, Standard  # noqa: E402

pytestmark = pytest.mark.unit
needs_ffmpeg = pytest.mark.skipif(not audio.ffmpeg_available(), reason="ffmpeg not installed")


def tone(seconds=1.0, silence_tail=0.0, rate=16000):
    """16 kHz mono WAV: a 440 Hz tone, then silence."""
    frames = bytearray()
    for i in range(int(seconds * rate)):
        frames += struct.pack("<h", int(0.3 * 32767 * math.sin(2 * math.pi * 440 * i / rate)))
    frames += b"\x00\x00" * int(silence_tail * rate)
    return audio.wav_bytes(bytes(frames), rate)


class FakeEngine(Standard):
    id, label, directions = "fake", "Finto", ("listen", "voice")
    options = []

    def __init__(self):
        self.fail = {}            # provider name → exception
        self.calls = []

    def transcribe(self, provider, model, data, mime, language, opts):
        self.calls.append(("t", provider["name"], model, mime))
        if provider["name"] in self.fail:
            raise self.fail[provider["name"]]
        return {"text": f"ciao da {provider['name']}", "language": language}

    def speak(self, provider, model, voice, text, language, opts):
        self.calls.append(("s", provider["name"], voice, text))
        if provider["name"] in self.fail:
            raise self.fail[provider["name"]]
        return tone(0.3), "audio/wav"


class FakeKeyed(FakeEngine):
    id, needs_key = "fake_keyed", True


class FakeArchive:
    def __init__(self):
        self.rows, self.blobs, self.down, self.n = {}, {}, False, 0

    def ok(self, service, method, path, *, body=None, query=None, timeout=8):
        if self.down:
            raise OSError("archive down")
        if service == "hermes":
            return {"ok": True}
        if path == "api/echo-store/records" and method == "PUT":
            for r in body["rows"]:
                self.rows[(r["kind"], r["id"])] = dict(r)
            return {"applied": [], "stale": []}
        if path == "api/echo-store/records":
            q = query or {}
            rows = [r for r in self.rows.values() if not r.get("deleted")]
            for k in ("kind", "ref_id"):
                if q.get(k):
                    rows = [r for r in rows if r.get(k) == q[k]]
            if q.get("at_from"):
                rows = [r for r in rows if (r.get("at") or "") >= q["at_from"]]
            if q.get("order") == "-at":
                rows.sort(key=lambda r: r.get("at") or "", reverse=True)
            return {"rows": rows}
        if path == "api/blobs" and method == "POST":
            self.n += 1
            bid = f"b{self.n}"
            self.blobs[bid] = (body["data_base64"], body["content_type"])
            return {"blob_id": bid}
        if path.startswith("api/blobs/") and path.endswith("/base64"):
            data, mime = self.blobs[path.split("/")[2]]
            return {"data_b64": data, "mime": mime}
        if path.startswith("api/blobs/") and method == "DELETE":
            self.blobs.pop(path.split("/")[2], None)
            return {"status": "deleted"}
        raise AssertionError(f"unexpected {service} {method} {path}")

    call = None


@pytest.fixture
def engine(monkeypatch):
    fake, keyed = FakeEngine(), FakeKeyed()
    monkeypatch.setitem(STANDARDS, "fake", fake)
    monkeypatch.setitem(STANDARDS, "fake_keyed", keyed)
    return fake


@pytest.fixture
def world(engine, monkeypatch):
    values = {
        "echo.providers": {"uno": {"type": "fake"}, "due": {"type": "fake"}, "chiuso": {"type": "fake_keyed"},
                           "away": {"type": "fake"}},
        "echo.chains": {"listen": {"label": "A", "direction": "listen", "steps": [
                            {"provider": "chiuso", "model": "m0"}, {"provider": "uno", "model": "m1"},
                            {"provider": "due", "model": "m2"}]},
                        "voice": {"label": "V", "direction": "voice", "steps": [
                            {"provider": "uno", "voice": "v1"}, {"provider": "due", "voice": "v2"}]},
                        "only-two": {"label": "D", "direction": "listen", "steps": [{"provider": "due", "model": "x"}]}},
        "echo.usecases": {}, "echo.mode": "internal", "echo.external.provider": "away",
        "echo.external.fallback": "internal", "echo.language": "it", "echo.voice.max_chars": 1200,
        "echo.listening.max_seconds": 600, "echo.audio.space_mb": 2048, "echo.audio.generated_days": 30,
        "echo.chains.cooldown": 60, "echo.pricing": {"uno/m1": {"minute": 0.5}},
    }
    monkeypatch.delenv(key_env("chiuso"), raising=False)
    get = lambda k, d=None: values.get(k, d)  # noqa: E731
    registry = [{"name": "telegram", "capabilities": {"voice_usecases": [
        {"id": "telegram.voice_note", "label": "Vocali", "direction": "listen", "chain": "only-two"}]}}]
    arch = FakeArchive()
    notes = []
    blocks = Blocks(get, lambda: registry)
    keep = Keep(arch, get, notes.append)
    return {"values": values, "blocks": blocks, "keep": keep, "echo": Echo(blocks, keep, get), "archive": arch,
            "engine": engine, "notes": notes}


# ── text and sound helpers ───────────────────────────────────────────────────
def test_speakable_drops_markdown_links_code_and_emoji():
    t = audio.speakable("**Ciao** Marko! 🎉 Vedi [qui](https://x.y) e `codice`.\n```py\nprint(1)\n```\n- punto uno")
    assert "**" not in t and "🎉" not in t and "https" not in t and "print" not in t
    assert "Ciao Marko!" in t and "Vedi qui" in t and "punto uno." in t


def test_speakable_is_quick_on_endless_brackets():
    start = time.monotonic()
    audio.speakable("[" * 60000)
    audio.speakable("<" * 60000)
    audio.speakable("[a](" * 20000)
    assert time.monotonic() - start < 2


def test_shorten_cuts_at_sentence():
    text = "Prima frase lunga abbastanza. Seconda frase anche lei. Terza frase che non entra."
    short, cut = audio.shorten(text, 60)
    assert cut and short.endswith(".") and "Terza" not in short
    assert audio.shorten("corto", 100) == ("corto", False)


def test_sentence_cutter_streams_complete_sentences():
    c = audio.SentenceCutter(min_chars=10)
    assert c.feed("Ciao Marko, oggi") == []
    assert c.feed(" va bene. Domani piove") == ["Ciao Marko, oggi va bene."]
    assert c.feed(" forte. Il") == ["Domani piove forte."]
    assert c.feed(" 3.5 non taglia") == []
    assert c.flush() == ["Il 3.5 non taglia"]


def test_sentence_cutter_joins_short_pieces():
    c = audio.SentenceCutter(min_chars=24)
    assert c.feed("Sì. Ok. Ecco la frase vera e lunga. ") == ["Sì. Ok. Ecco la frase vera e lunga."]


def test_piped_wav_header_does_not_make_audio_endless():
    """ffmpeg piping WAV writes 0xFFFFFFFF as size: a 2.5 s answer read as 134217 s, «audio troppo lungo» (bench)."""
    wav = bytearray(tone(1.0))
    wav[4:8] = b"\xff\xff\xff\xff"
    wav[40:44] = b"\xff\xff\xff\xff"
    assert audio.wav_duration(bytes(wav)) == 1.0
    fixed = audio.to_pcm16k(bytes(wav))
    assert audio.wav_duration(fixed) == 1.0 and fixed[40:44] != b"\xff\xff\xff\xff"


def test_whisper_gets_samples_not_a_file():
    """faster-whisper decoding a file broke on PyAV ≥ 14 (metadata_errors): it gets float samples (bench)."""
    np = pytest.importorskip("numpy")
    from app.core.standards import _whisper_samples
    samples = _whisper_samples(tone(0.5))
    assert samples.dtype == np.float32 and len(samples) == 8000 and 0.25 < float(abs(samples).max()) < 0.35


def test_trailing_silence():
    assert audio.trailing_silence_ms(tone(0.5, silence_tail=1.0)) >= 900
    assert audio.trailing_silence_ms(tone(0.5)) == 0


# ── blocks ───────────────────────────────────────────────────────────────────
def test_provider_key_from_env_only(world, monkeypatch):
    b = world["blocks"]
    assert b.providers()["chiuso"]["key"] == ""
    assert b.provider_state(b.providers()["chiuso"]) == "no_key"
    monkeypatch.setenv("ECHO_KEY_CHIUSO", "k")
    assert b.provider_state(b.providers()["chiuso"]) == "ready"
    assert key_env("kokoro-fast") == "ECHO_KEY_KOKORO_FAST"


def test_chain_skips_step_without_key_and_falls_back(world):
    out, info = world["blocks"].run("x.y", "listen", lambda p, s: p["name"])
    assert out == "uno" and info["step"] == 1 and info["fallback"] is True
    world["engine"].fail["uno"] = EngineError("boom", 500)
    result, info = world["blocks"].run("x.y", "listen",
                                       lambda p, s: STANDARDS["fake"].transcribe(p, s["model"], b"", "", "it", {}))
    assert info["provider"] == "due"
    assert not world["blocks"].exhausted_until("uno", "m1")          # a 500 does not skip the pair later


def test_quota_skips_pair_in_every_chain(world):
    world["engine"].fail["uno"] = EngineError("quota", 429, retry_after=120)
    call = lambda p, s: STANDARDS["fake"].transcribe(p, s["model"], b"", "", "it", {})  # noqa: E731
    world["blocks"].run("x.y", "listen", call)
    assert world["blocks"].exhausted_until("uno", "m1") > 0
    world["engine"].fail.clear()
    _, info = world["blocks"].run("x.y", "listen", call)
    assert info["provider"] == "due"                                  # still skipped until reset
    world["blocks"].clear_exhausted("uno")
    _, info = world["blocks"].run("x.y", "listen", call)
    assert info["provider"] == "uno"


def test_chain_exhausted(world):
    world["engine"].fail.update({"uno": EngineError("x"), "due": EngineError("y")})
    with pytest.raises(ChainExhausted):
        world["blocks"].run("x.y", "listen", lambda p, s: STANDARDS["fake"].transcribe(p, "", b"", "", "", {}))


def test_usecases_declared_by_callers_and_overrides(world):
    b = world["blocks"]
    assert b.usecase_config("telegram.voice_note", "listen")["chain"] == "only-two"
    world["values"]["echo.usecases"] = {"telegram.voice_note": {"chain": "listen"}}
    assert b.usecase_config("telegram.voice_note", "listen")["chain"] == "listen"
    world["values"]["echo.usecases"] = {"telegram.voice_note": {"chain": "voice"}}      # wrong direction → default
    assert b.usecase_config("telegram.voice_note", "listen")["chain"] == "listen"
    b.usecase_config("new.use", "voice")
    rows = {r["id"]: r for r in b.describe_usecases()}
    assert rows["new.use"]["undeclared"] and rows["telegram.voice_note"]["module"] == "telegram"


def test_external_mode_proxies_and_falls_back(world):
    world["values"]["echo.mode"] = "external"
    _, info = world["blocks"].run("x.y", "listen", lambda p, s: p["name"])
    assert info == {**info, "mode": "external", "provider": "away"}
    def boom(p, s):
        if p["name"] == "away":
            raise EngineError("down")
        return p["name"]
    out, info = world["blocks"].run("x.y", "listen", boom)
    assert out == "uno" and info["mode"] == "internal" and info["fallback"]
    world["values"]["echo.external.fallback"] = "none"
    with pytest.raises(ChainExhausted):
        world["blocks"].run("x.y", "listen", boom)
    world["values"]["echo.usecases"] = {"x.y": {"mode": "internal"}}              # a use can stay internal
    assert world["blocks"].run("x.y", "listen", boom)[1]["mode"] == "internal"


def test_describe_chains_states(world):
    steps = world["blocks"].describe_chains()["listen"]["steps"]
    assert [s["state"] for s in steps] == ["no_key", "ready", "ready"]


# ── files ────────────────────────────────────────────────────────────────────
def b64(data):
    return base64.b64encode(data).decode()


def test_transcribe_wav_records_usage(world):
    out = world["echo"].transcribe({"audio_b64": b64(tone(1.2)), "mime_type": "audio/wav", "use_case": "x.y"})
    assert out["text"] == "ciao da uno" and out["provider"] == "uno" and out["duration_s"] == pytest.approx(1.2)
    usage = world["keep"].usage(1)
    assert usage[0]["kind"] == "listen" and usage[0]["cost"] == pytest.approx(0.01, abs=1e-3)
    assert world["echo"].recent[0]["provider"] == "uno"


def test_transcribe_rejects_empty_and_long(world):
    with pytest.raises(Invalid):
        world["echo"].transcribe({"audio_b64": "", "mime_type": "audio/wav"})
    world["values"]["echo.listening.max_seconds"] = 1
    with pytest.raises(Invalid):
        world["echo"].transcribe({"audio_b64": b64(tone(2)), "mime_type": "audio/wav"})


@needs_ffmpeg
def test_recording_is_kept_small_and_found_by_message(world):
    out = world["echo"].transcribe({"audio_b64": b64(tone(1)), "mime_type": "audio/wav", "use_case": "x.y",
                                    "keep": {"kind": "recording", "message_id": "m1", "session_id": "s1"}})
    row = world["keep"].find("m1")
    assert out["blob_id"] == row["id"] and row["data"]["class"] == "recording" and row["data"]["text"] == "ciao da uno"
    assert world["archive"].blobs[row["id"]][1] == "audio/ogg"


@needs_ffmpeg
def test_speak_cleans_text_encodes_and_reuses_kept_audio(world):
    body = {"text": "**Ciao** 🎉 [link](http://a.b)", "format": "ogg_opus", "use_case": "r.x",
            "keep": {"kind": "generated", "message_id": "m9"}}
    first = world["echo"].speak(body)
    assert first["mime_type"] == "audio/ogg" and first["provider"] == "uno"
    assert world["engine"].calls[-1][3] == "Ciao link."
    calls = len(world["engine"].calls)
    again = world["echo"].speak(body)
    assert again["reused"] and len(world["engine"].calls) == calls                  # no new synthesis
    changed = world["echo"].speak({**body, "text": "Altro testo"})
    assert not changed.get("reused")


@needs_ffmpeg
def test_speak_long_text_says_the_rest_is_written(world):
    world["values"]["echo.voice.max_chars"] = 200
    world["echo"].speak({"text": "Una frase di prova abbastanza lunga. " * 20, "format": "wav"})
    assert world["engine"].calls[-1][3].endswith("Il resto è nel testo.")


# ── streams ──────────────────────────────────────────────────────────────────
def test_listen_stream_partials_silence_and_end(world):
    sid = world["echo"].listen_open({"use_case": "x.y", "mime_type": "audio/wav"})["stream_id"]
    one = world["echo"].listen_chunk(sid, {"seq": 0, "audio_b64": b64(tone(0.5, silence_tail=1.2))})
    assert one["partial"] == "ciao da uno" and one["silence_ms"] >= 1000
    dup = world["echo"].listen_chunk(sid, {"seq": 0, "audio_b64": b64(tone(0.5))})      # retried chunk ignored
    assert dup["partial"] == "ciao da uno"
    out = world["echo"].listen_end(sid)
    assert out["text"] == "ciao da uno"
    assert [u["kind"] for u in world["keep"].usage(1)] == ["listen"]                    # partials not counted
    with pytest.raises(NotFound):
        world["echo"].listen_chunk(sid, {"audio_b64": b64(tone(0.2))})


@needs_ffmpeg
def test_say_stream_speaks_sentence_by_sentence_and_keeps_whole(world):
    sid = world["echo"].say_open({"use_case": "webui.answer", "format": "mp3",
                                  "keep": {"kind": "generated", "message_id": "r1"}})["stream_id"]
    assert world["echo"].say_text(sid, {"delta": "Ciao Marko, oggi"})["blocks"] == []
    blocks = world["echo"].say_text(sid, {"delta": " hai dormito male. Domani"})["blocks"]
    assert [b["text"] for b in blocks] == ["Ciao Marko, oggi hai dormito male."] and blocks[0]["seq"] == 0
    end = world["echo"].say_end(sid, {"delta": " andrà meglio, promesso."})
    assert [b["seq"] for b in end["blocks"]] == [1] and end["blob_id"]
    assert world["keep"].find("r1")["data"]["text"].startswith("Ciao Marko")


# ── keeping ──────────────────────────────────────────────────────────────────
def _age(world, blob_id, days):
    row = world["archive"].rows[("audio", blob_id)]
    old = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    row["data"]["last_played"] = old
    row["at"] = old


def test_cleanup_drops_expired_generated_never_recordings(world):
    k = world["keep"]
    rec = k.save("recording", b"r" * 100, "audio/ogg", {"message_id": "a"})
    gen = k.save("generated", b"g" * 100, "audio/ogg", {"message_id": "b", "text": "x"})
    _age(world, rec, 400)
    _age(world, gen, 40)
    out = k.cleanup()
    assert out["expired"] == 1 and rec in world["archive"].blobs and gen not in world["archive"].blobs


def test_cleanup_space_rule_and_warning(world):
    k = world["keep"]
    world["values"]["echo.audio.space_mb"] = 0.0001          # ~104 bytes
    n1 = k.save("notification", b"n" * 80, "audio/ogg", {"notification_id": "n1", "text": "a"})
    rec = k.save("recording", b"r" * 60, "audio/ogg", {"message_id": "a"})
    out = k.cleanup()
    assert out["dropped_for_space"] == 1 and n1 not in world["archive"].blobs and rec in world["archive"].blobs
    assert not out["warned"]
    k.save("recording", b"q" * 90, "audio/ogg", {"message_id": "b"})
    assert k.cleanup()["warned"] and world["notes"]


def test_forget_notification_audio_only_regenerable(world):
    k = world["keep"]
    n = k.save("notification", b"n", "audio/ogg", {"notification_id": "n7", "text": "x"})
    assert k.forget(notification_id="n7") == 1 and n not in world["archive"].blobs


# ── endpoints and manifest ───────────────────────────────────────────────────
@pytest.mark.api
def test_endpoints_and_manifest(monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as main

    fake_arch = FakeArchive()
    monkeypatch.setattr(main.keep, "hub", fake_arch)
    monkeypatch.setitem(STANDARDS, "fake", FakeEngine())
    monkeypatch.setattr(main.settings, "get", lambda k, d=None: {
        "echo.providers": {"uno": {"type": "fake"}},
        "echo.chains": {"listen": {"direction": "listen", "steps": [{"provider": "uno", "model": "m"}]},
                        "voice": {"direction": "voice", "steps": [{"provider": "uno", "voice": "v"}]}},
    }.get(k, d))
    monkeypatch.setattr(main.blocks, "get", main.settings.get)
    monkeypatch.setattr(main.echo, "get", main.settings.get)
    monkeypatch.setattr(main.keep, "get", main.settings.get)
    main.blocks._reg_cache = (1e18, [])
    client = TestClient(main.app)
    assert client.get("/health").json()["service"] == "hestia_echo"
    std = {s["id"]: s for s in client.get("/api/voice/standards").json()["items"]}
    assert {"whisper_local", "piper", "kokoro", "openai", "google", "elevenlabs", "wyoming"} <= set(std)
    assert any(o["key"] == "initial_prompt" for o in std["whisper_local"]["options"])
    r = client.post("/api/voice/transcribe", json={"audio_b64": b64(tone(0.6)), "mime_type": "audio/wav"})
    assert r.status_code == 200 and r.json()["text"] == "ciao da uno"
    assert client.post("/api/voice/transcribe", json={"audio_b64": ""}).status_code == 422
    assert client.post("/api/voice/listen/nope/chunk", json={"audio_b64": ""}).status_code == 404
    assert client.get("/api/voice/chains").json()["items"]["listen"]["steps"][0]["state"] == "ready"
    assert client.get("/api/voice/usage").json()["totals"]["calls"] == 1
    assert client.get("/api/voice/providers/options").json()["options"][1]["value"] == "uno"
    listen = client.get("/api/voice/usecases/options").json()["options"]
    assert any(o["value"] == "echo.test.listening" for o in listen)
    assert not any(o["value"] == "echo.test.voice" for o in listen)        # only listening uses
    manifest = client.get("/api/ui/manifest").json()
    assert manifest["kind"] == "core" and manifest["clients"]["webui"]["page"][0]["id"] == "voice"
    caps = main._registration()["capabilities"]
    assert caps["voice"]["api"] == "/api/voice"


@pytest.mark.api
def test_blocks_write_goes_through_settings(monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as main

    puts = []
    monkeypatch.setattr(main.settings, "put", lambda k, v, **kw: puts.append((k, v)) or True)
    client = TestClient(main.app)
    ok = client.put("/api/voice/blocks/chains", json={"value": {"fast": {"direction": "voice", "steps": []}}})
    assert ok.status_code == 200 and puts == [("echo.chains", {"fast": {"direction": "voice", "steps": []}})]
    assert client.put("/api/voice/blocks/chains", json={"value": {"x": {"direction": "boh", "steps": []}}}).status_code == 422
    assert client.put("/api/voice/blocks/providers", json={"value": {"x": {"type": "nope"}}}).status_code == 422
    assert client.put("/api/voice/blocks/other", json={"value": {}}).status_code == 404


# ── Setup guidato «Voce» (core/voice_setup.py) ─────────────────────────────────────────────

def test_voice_setup_plan_puts_the_choice_first_and_keeps_the_rest():
    """Marko 2026-11-06: voice is configured like the models: the chosen provider first, the others stay as fallback."""
    from app.core import voice_setup
    from app.core.blocks import DEFAULT_CHAINS
    out = voice_setup.plan(DEFAULT_CHAINS, {"provider": "groq", "model": "whisper-large-v3-turbo"},
                           {"provider": "piper", "voice": "it_IT-paola-medium"})
    assert [s["provider"] for s in out["listen"]["steps"]] == ["groq", "whisper-locale"]
    assert out["listen"]["steps"][0]["model"] == "whisper-large-v3-turbo"
    assert [s["provider"] for s in out["voice"]["steps"]] == ["piper", "kokoro"]
    assert out["voice-natural"] == DEFAULT_CHAINS["voice-natural"]         # chains the setup does not show stay
    assert voice_setup.plan(DEFAULT_CHAINS, None, None)["voice"] == DEFAULT_CHAINS["voice"]


def test_voice_setup_plan_takes_several_steps_in_order():
    """Marko 2026-11-06: one local engine, then more cloud services as fallbacks, like the models."""
    from app.core import voice_setup
    from app.core.blocks import DEFAULT_CHAINS
    out = voice_setup.plan(DEFAULT_CHAINS, [{"provider": "whisper-locale", "model": "small"},
                                            {"provider": "groq", "model": "whisper-large-v3-turbo"},
                                            {"provider": "groq", "model": "whisper-large-v3-turbo"}], None)
    assert [(s["provider"], s["model"]) for s in out["listen"]["steps"]] == [
        ("whisper-locale", "small"), ("groq", "whisper-large-v3-turbo")]


def test_voice_setup_catalog_lists_local_first_with_their_choices(monkeypatch):
    from app.core import voice_setup
    from app.core.blocks import Blocks
    monkeypatch.delenv("ECHO_KEY_GROQ", raising=False)
    monkeypatch.setattr(voice_setup, "found_programs", lambda blocks, hosts=None: [])
    b = Blocks(lambda key, default=None: default)
    cat = voice_setup.catalog(b, "it")
    listen = cat["listen"]["providers"]
    assert listen[0]["type"] == "whisper_local" and listen[0]["local"]
    assert any(m["id"] == "small" and m["note"] for m in listen[0]["models"])
    groq = next(p for p in listen if p["name"] == "groq")
    assert groq["needs_key"] and not groq["key"] and groq["models"] == []      # no key: nothing to list yet
    speak = cat["voice"]["providers"]
    assert speak[0]["type"] == "kokoro" and speak[0]["voices"]
    assert "natural" in speak[0]["note"] and any("synthesi" in p["note"] for p in speak)   # Kokoro vs Piper
    assert cat["listen"]["current"]["provider"] == "whisper-locale"


def test_voice_setup_check_reads_the_list_with_the_key(monkeypatch):
    from app.core import voice_setup
    from app.core.blocks import Blocks
    import requests
    monkeypatch.setenv("ECHO_KEY_GROQ", "k")

    class _Bad:
        status_code, ok, text = 401, False, "{}"
    monkeypatch.setattr(requests, "get", lambda *a, **k: _Bad())
    b = Blocks(lambda key, default=None: default)
    assert voice_setup.check(b, "groq")["detail"] == "La chiave non è valida."
    monkeypatch.setenv("ECHO_KEY_ELEVENLABS", "k")
    _Bad.text = '{"detail":{"status":"missing_permissions","message":"missing the permission voices_read"}}'
    assert "Voices: Read" in voice_setup.check(b, "elevenlabs")["detail"]       # a good key without that right, not a wrong one
    monkeypatch.delenv("ECHO_KEY_GROQ")
    assert voice_setup.check(b, "groq")["detail"] == "Manca la chiave."


def test_voice_setup_finds_speech_programs_at_home_and_adds_the_chosen_one(monkeypatch):
    """Marko 2026-11-06: the voice finds the programs at home like the models screen finds Ollama/LM Studio, also on
    another computer of the house."""
    from app.core import voice_setup
    from app.core.blocks import Blocks, PROVIDERS_KEY

    def fake_openai(base, model=""):
        if base == "http://host.docker.internal:8004/v1":              # Chatterbox: no model list, only voices
            return {"listen": [], "voice": [], "voices": [{"id": "Emily.wav", "label": "Emily.wav"}]}
        return ({"listen": [{"id": "Systran/faster-whisper-small", "label": "Systran/faster-whisper-small"}],
                 "voice": [{"id": "speaches-ai/Kokoro-82M", "label": "speaches-ai/Kokoro-82M"}],
                 "voices": [{"id": "af_heart", "label": "af_heart"}]} if base == "http://192.168.1.20:8000/v1" else None)
    monkeypatch.setattr(voice_setup, "_probe_openai", fake_openai)
    monkeypatch.setattr(voice_setup, "_probe_wyoming", lambda host, port: (
        {"listen": [], "voice": [], "voices": [{"id": "it_IT-paola-medium", "label": "it_IT-paola-medium"}]}
        if (host, port) == ("host.docker.internal", 10200) else None))
    stored = {}
    b = Blocks(lambda key, default=None: stored.get(key, default))
    cat = voice_setup.catalog(b, "it", "192.168.1.20")
    speak = {p["name"]: p for p in cat["voice"]["providers"]}
    assert speak["wyoming-piper"]["local"] and speak["wyoming-piper"]["found"]
    assert speak["speaches-192-168-1-20"]["voices"][0]["id"] == "af_heart"
    listen = {p["name"]: p for p in cat["listen"]["providers"]}
    assert "Trovato su 192.168.1.20" in listen["speaches-192-168-1-20"]["note"]
    put = lambda key, value, **kw: stored.__setitem__(key, value) or True
    out = voice_setup.apply(b, put, [{"provider": "speaches-192-168-1-20", "model": "Systran/faster-whisper-small",
                                      "url": "http://192.168.1.20:8000/v1", "type": "openai", "label": "Speaches · 192.168.1.20"}], None)
    assert out["ok"] and stored[PROVIDERS_KEY]["speaches-192-168-1-20"]["url"] == "http://192.168.1.20:8000/v1"
    assert "_new" not in out["chains"]["listen"]["steps"][0]
    assert voice_setup.is_home("http://192.168.1.20:8000/v1") and not voice_setup.is_home("https://api.groq.com/openai/v1")
    # Marko 2026-11-07 «mettiamo tutte le voci locali»: Chatterbox found by its voices, the others offered to install
    assert speak["chatterbox"]["voices"][0]["id"] == "Emily.wav"
    offered = [p["name"] for p in cat["voice"]["programs"]]
    assert "chatterbox" not in offered and "kokoro-fastapi" in offered and "speaches" not in offered


@pytest.mark.unit
def test_voice_follows_the_language_of_the_text():
    """Marko 2026-11-07: an English reply in English with an English voice of the same kind, never Italian Sara."""
    from app.core import lang, standards
    k, p = standards.Kokoro(), standards.Piper()
    assert lang.detect("Hi, tomorrow at nine you have the gym.", "it") == "en"
    assert lang.detect("Domani alle nove hai la palestra.", "en") == "it" and lang.detect("Ok", "it") == "it"
    assert k.for_language("if_sara", "en") == "af_heart" and k.for_language("im_nicola", "en") == "am_michael"
    assert k.for_language("if_sara", "it") == "if_sara" and k.voice_language("bf_emma") == "en"
    assert p.for_language("it_IT-riccardo-x_low", "en") == "en_US-ryan-medium"
    with pytest.raises(standards.EngineError):        # no German Kokoro voice: the chain moves on
        k.for_language("if_sara", "de")
    assert len(k.voices({}, "auto")) == len(standards.KOKORO_ALL) and k.voices({}, "auto")[0] == {"id": "if_sara", "label": "Sara", "lang": "it"}


@pytest.mark.unit
def test_reload_keys_reads_own_env_without_restart(tmp_path, monkeypatch):
    """Round 6: a speech key saved by the setup works at once — Echo re-reads its .env."""
    from app.core import blocks as blocks_mod
    env = tmp_path / ".env"
    env.write_text("ECHO_KEY_GROQ=k1\nORACLE_KEY_X=no\n")
    monkeypatch.setattr(blocks_mod, "env_path", lambda: env)
    monkeypatch.setenv("ECHO_KEY_GROQ", "old")   # registers the undo: the reloaded value must not leak
    assert blocks_mod.reload_keys() == ["ECHO_KEY_GROQ"]
    import os
    assert os.environ["ECHO_KEY_GROQ"] == "k1" and "ORACLE_KEY_X" not in os.environ


def test_setup_hear_tries_that_provider_only(world):
    """Round 7: «Test» of listening in the setup uses the provider and model picked, not the saved chain."""
    out = world["echo"].setup_hear({"provider": "due", "model": "m2", "audio_b64": b64(tone(1)), "mime_type": "audio/wav"})
    assert out == {"ok": True, "text": "ciao da due", "detail": ""}
    assert world["engine"].calls[-1][:3] == ("t", "due", "m2")
    assert world["echo"].setup_hear({"provider": "chiuso", "audio_b64": b64(tone(1))})["ok"] is False   # no key
    assert world["echo"].setup_hear({"provider": "due", "audio_b64": ""})["ok"] is False


@needs_ffmpeg
def test_setup_preview_speaks_with_that_voice(world):
    out = world["echo"].setup_preview({"provider": "due", "voice": "v9"})
    assert out["ok"] and out["audio_b64"] and world["engine"].calls[-1][:3] == ("s", "due", "v9")


@needs_ffmpeg
def test_mute_voice_is_an_error_not_a_silent_play(world):
    """Marko 2026-11-07 «play della voce non sento niente»: a mute file is said, never played as if fine."""
    world["engine"].speak = lambda *a, **k: (audio.wav_bytes(b"\x00\x00" * 16000, 16000), "audio/wav")
    out = world["echo"].setup_preview({"provider": "due", "voice": "v9"})
    assert out["ok"] is False and "muto" in out["detail"]
    assert audio.peak(tone(0.3)) > 0.25 and audio.peak(b"not a wav") == 0.0


# ── The chosen name in the voice (docs/work/2026-11-16-name-everywhere) ─────────────────────────────────────────

@pytest.mark.unit
def test_sample_says_the_chosen_name_and_gender():
    from app.core import lang
    assert lang.sample("it") == "Ciao, sono Hestia. Questa è la mia voce."
    assert lang.sample("ja").startswith("こんにちは、ヘスティアです")            # default name in its own script
    leo = {"assistant": "Leo", "gender": "he"}
    assert lang.sample("pt", leo) == "Olá, eu sou o Leo. Esta é a minha voz."
    assert lang.sample("ja", leo).startswith("こんにちは、Leoです") and lang.sample("xx", leo).startswith("Ciao, sono Leo")


@pytest.mark.unit
def test_recognition_hint_knows_her_name_and_yours():
    from app.core.service import _with_names
    ident = {"assistant": "Leo", "owner": "Marko"}
    assert _with_names("", ident) == "Leo, Marko."
    assert _with_names("Hercules, Roma.", ident) == "Leo, Marko, Hercules, Roma."
    assert _with_names("leo, Roma.", {"assistant": "Leo", "owner": ""}) == "leo, Roma."     # already there


# ── review of 2026-12-24 ────────────────────────────────────────────────────
@needs_ffmpeg
def test_a_recording_no_engine_understood_is_kept(world):
    world["engine"].fail = {n: EngineError("down") for n in ("uno", "due")}
    with pytest.raises(ChainExhausted):
        world["echo"].transcribe({"audio_b64": b64(tone(1)), "mime_type": "audio/wav", "keep": {"message_id": "m9"}})
    assert (world["keep"].find("m9") or {}).get("data", {}).get("class") == "recording"


@needs_ffmpeg
def test_the_last_words_of_a_stream_are_spoken_too(world):
    sid = world["echo"].say_open({})["stream_id"]
    out = world["echo"].say_end(sid, {"delta": "Questa è la prima frase intera. Questa è la seconda. "})
    assert " ".join(b["text"] for b in out["blocks"]) == "Questa è la prima frase intera. Questa è la seconda."


def test_code_is_never_read_in_pieces():
    c = audio.SentenceCutter()
    got = c.feed("Ecco il comando da usare qui sotto. ```\nrm uno. cp due tre quattro. mv cinque.\n``` Poi riavvia tutto quanto il computer. ")
    assert "rm uno" not in " ".join(audio.speakable(x) for x in got)


def test_prices_written_with_words_never_stop_a_voice(world):
    world["values"]["echo.pricing"] = {"uno": {"mchars": "gratis"}}
    world["echo"]._record("voice", {"provider": "uno"}, ms=1, ok=True, chars=100)
    assert world["echo"].recent[0]["cost"] == 0


def test_a_short_text_of_no_known_language_keeps_the_owners(monkeypatch):
    import sys
    import types

    from app.core import lang
    guess = types.SimpleNamespace(prob=0.99, lang="so")
    monkeypatch.setitem(sys.modules, "langdetect", types.SimpleNamespace(DetectorFactory=type("D", (), {}), detect_langs=lambda t: [guess]))
    assert lang.detect("Va bene, a dopo", "it") == "it"


def test_a_google_voice_never_reads_another_language(monkeypatch):
    from app.core import standards
    sent = []
    monkeypatch.setattr(standards.requests, "post", lambda url, **kw: sent.append(kw["json"]["voice"]) or type(
        "R", (), {"status_code": 200, "json": lambda self: {"audioContent": ""}})())
    g = STANDARDS["google"]
    g.speak({"key": "k"}, "", "it-IT-Neural2-A", "Hello", "en", {})
    g.speak({"key": "k"}, "", "it-IT-Neural2-A", "Ciao", "it", {})
    assert sent == [{"languageCode": "en-US"}, {"languageCode": "it-IT", "name": "it-IT-Neural2-A"}]


def _speaking(world, pieces, slow=0.0):
    """The WAVs the engine got and the text shown, for a stream whose audio grows as in *pieces* (seconds, pause after)."""
    echo, heard = world["echo"], []
    sid = echo.listen_open({"use_case": "x.y", "mime_type": "audio/wav"})["stream_id"]
    st = echo._streams[sid]

    def transcribe(provider, model, data, *rest):
        time.sleep(slow)
        heard.append(audio.wav_duration(data))
        return {"text": f"p{len(heard)}"}
    world["home"](transcribe)
    frames, shown = b"", []
    for seconds, pause in pieces:
        frames += audio.wav_frames(tone(seconds, silence_tail=pause))[0]
        wav = audio.wav_bytes(frames, 16000)
        echo._write_while_speaking(sid, st, wav, audio.wav_duration(wav), audio.trailing_silence_ms(wav))
        shown.append(st["partial"])
    return heard, shown, st


@pytest.fixture
def at_home(world, monkeypatch):
    def home(transcribe):
        std = STANDARDS["fake"]
        monkeypatch.setattr(std, "transcribe", transcribe)
        monkeypatch.setattr(world["blocks"], "home_step", lambda uc: ({"name": "uno", "type": "fake", "options": {}}, {"model": "m"}))
    return {**world, "home": home}


def test_after_a_pause_the_piece_is_not_listened_to_again(at_home):
    heard, shown, _ = _speaking(at_home, [(1, 0), (2, 0.6), (1, 0), (1, 0)])
    assert heard == [1.0, 3.6, 1.0, 2.0]
    assert shown == ["p1", "p2", "p2 p3", "p2 p4"]


def test_a_slow_engine_never_holds_the_microphone(at_home):
    started = time.monotonic()
    heard, shown, st = _speaking(at_home, [(1, 0), (1, 0), (1, 0)], slow=1.5)
    assert time.monotonic() - started < 1.4 and shown == ["", "", ""]
    st["job"].join()
    assert heard == [1.0] and st["partial"] == "p1"


def test_without_an_engine_at_home_the_cloud_is_asked_now_and_then(world, monkeypatch):
    calls = []
    monkeypatch.setattr(world["echo"], "_heard", lambda *a, **k: calls.append(1) or ({"text": "x"}, {}, b""))
    world["home"] = lambda fn: None
    _speaking(world, [(1, 0), (1, 0), (1, 0)])
    assert len(calls) == 1
