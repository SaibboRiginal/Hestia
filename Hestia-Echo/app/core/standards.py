"""Speech standards — *how* Echo talks to an engine (dossier ``2026-10-20-voice-module`` §4.A).

A standard is a protocol Echo knows (built-in local engines, OpenAI-compatible audio API, Google, ElevenLabs,
Wyoming); a provider is a named instance of a standard (Themis ``echo.providers``). Each standard declares:
directions it serves, whether it needs a key / an address, its **options** (schema drawn by the WebUI as a form,
so a new standard needs no client change), and how to list models and voices.

Engines receive 16 kHz mono WAV when ``wants_pcm`` (local ones); the others accept common formats as they are.
``transcribe`` → ``{text, language}``; ``speak`` → ``(audio bytes, mime)``.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import socket
import tempfile
import threading
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import requests

from . import audio, speech_library
from hestia_common.i18n import current, t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_echo.standards")

MODELS_DIR = Path(os.getenv("ECHO_MODELS_DIR", "/models"))


# ── downloads (hestia_common.downloads, page «Download»): set by main; tests and tools go direct ──────────
DOWNLOADS = None
WHISPER_MB = {"tiny": 75, "base": 145, "small": 484, "medium": 1530, "large-v3": 3090, "large-v3-turbo": 1620}


def fetch(job_id: str, what: str, url: str, dest: Path, size_mb: int = 0) -> Path:
    """The file at ``dest``, downloaded now if missing: through the download manager (progress, resume, retries,
    shown on the Download page) when Echo runs, else directly."""
    if dest.exists():
        return dest
    if DOWNLOADS is None:
        resp = requests.get(url, timeout=600)
        if resp.status_code != 200:
            raise EngineError(f"download {what}: HTTP {resp.status_code}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(resp.content)
        return dest
    DOWNLOADS.file(job_id, what, url, dest, size_hint=size_mb * 1_000_000)
    job = DOWNLOADS.wait(job_id, 1800)
    if job.get("state") != "done" or not dest.exists():
        raise EngineError(job.get("error") or tr("{0}: download not finished", what))
    return dest


def whisper_download(job) -> None:
    """Source ``whisper``: faster-whisper's own download into the folder ``WhisperModel`` reads (no byte progress)."""
    from faster_whisper.utils import download_model
    job.check()
    download_model(job.params["size"], cache_dir=str(MODELS_DIR / "whisper"))


def _library_job(name: str, use: str) -> list[str]:
    """A model or a voice chosen from the search: its files queued, unless they are here."""
    if name in speech_library.on_disk(MODELS_DIR, use):
        return []
    try:
        return [speech_library.download(DOWNLOADS, MODELS_DIR, name, use)["id"]]
    except speech_library.LibraryError as exc:
        logger.warning("[🔄] event=voice_library_not_queued name=%s error=%s fallback=first_use", name, exc)
        return []


def _library_place(name: str, use: str) -> str:
    try:
        return str(speech_library.ensure(DOWNLOADS, MODELS_DIR, name, use))
    except speech_library.LibraryError as exc:
        raise EngineError(str(exc)) from exc


def prefetch(provider_type: str, model: str = "", voice: str = "") -> list[str]:
    """Queue what a local step needs, without waiting (setup «Voice», Download page). Returns the job ids."""
    if DOWNLOADS is None:
        return []
    if provider_type == "whisper_local":
        size = model or "small"
        if speech_library.is_repo(size):
            return _library_job(size, "listen")
        DOWNLOADS.add(f"whisper:{size}", tr("Listening ({0})", size), "whisper", {"size": size},
                      size_hint=WHISPER_MB.get(size, 0) * 1_000_000)
        return [f"whisper:{size}"]
    if provider_type == "piper":
        name = voice or model or PIPER_ITALIAN[0]
        if speech_library.is_repo(name):
            return _library_job(name, "voice")
        return [DOWNLOADS.file(f"piper:{name}{suffix}", Piper.title(name, suffix), url,
                               MODELS_DIR / "piper" / f"{name}{suffix}", size_hint=size)["id"]
                for suffix, url, size in Piper.files(name)]
    if provider_type == "kokoro":
        return [DOWNLOADS.file(f"kokoro:{name}", KOKORO_TITLES[name], url, MODELS_DIR / "kokoro" / name,
                               size_hint=KOKORO_MB[name] * 1_000_000)["id"] for name, url in KOKORO_FILES.items()]
    return []


class EngineError(RuntimeError):
    """An engine failed; ``status`` 429 = out of quota (the chain skips the pair until its reset)."""

    def __init__(self, message: str, status: int = 0, retry_after: float | None = None):
        super().__init__(message)
        self.status_code = status
        self.retry_after = retry_after


def opt(key: str, label: str, type: str, default: Any, *, help: str = "", options: list | None = None,
        min: float | None = None, max: float | None = None, direction: str = "") -> dict:
    out = {"key": key, "label": label, "type": type, "default": default, "help": help}
    for k, v in (("options", options), ("min", min), ("max", max), ("direction", direction or None)):
        if v is not None:
            out[k] = v
    return out


def _http_error(resp: requests.Response, what: str) -> EngineError:
    retry = resp.headers.get("retry-after")
    try:
        retry_s = float(retry) if retry else None
    except ValueError:
        retry_s = None
    # ElevenLabs says «no more credit» with a 401: it is a limit reached, not a wrong key.
    status = 429 if "quota_exceeded" in resp.text[:2000] else resp.status_code
    return EngineError(f"{what}: HTTP {resp.status_code} {resp.text[:200]}", status, retry_s)


#: Set by main: who reads the requests of the day a service tells at every answer (``limits.Limits.note_headers``).
ON_HEADERS: Any = None


def _told(provider: dict, model: str, resp: requests.Response) -> None:
    if ON_HEADERS is not None:
        ON_HEADERS(str(provider.get("name") or ""), model, resp.headers)


def _num(opts: dict, key: str, default: float) -> float:
    """An option as a number: 0 is a value of the owner's, only an empty one is the default."""
    value = opts.get(key)
    try:
        return default if value in (None, "") else float(value)
    except (TypeError, ValueError):
        return default


def spoken(language: str | None) -> str:
    """Two letters of ``language``; «auto» or nothing = the owner's language."""
    code = str(language or "auto").lower()
    return current()[:2] if code == "auto" else code[:2]


def _lang_region(language: str) -> str:
    lang = str(language or "auto").lower()
    if "-" in lang:
        return lang.split("-")[0] + "-" + lang.split("-", 1)[1].upper()
    lang = spoken(lang)
    return {"it": "it-IT", "en": "en-US", "es": "es-ES", "fr": "fr-FR", "de": "de-DE", "pt": "pt-BR", "ja": "ja-JP",
            "zh": "cmn-CN", "hi": "hi-IN", "nl": "nl-NL", "pl": "pl-PL", "ru": "ru-RU"}.get(lang, lang)


class Standard:
    id = ""
    label = ""
    directions: tuple[str, ...] = ()
    needs_key = False
    needs_url = False
    default_url = ""
    wants_pcm = False                  # True: give it 16 kHz mono WAV (local engines)
    options: list[dict] = []

    def describe(self) -> dict:
        return {"id": self.id, "label": self.label, "directions": list(self.directions), "needs_key": self.needs_key,
                "needs_url": self.needs_url, "default_url": self.default_url, "options": self.options}

    def url(self, provider: dict) -> str:
        return str(provider.get("url") or self.default_url).rstrip("/")

    def state(self, provider: dict) -> str:
        if self.needs_key and not provider.get("key"):
            return "no_key"
        if self.needs_url and not self.url(provider):
            return "no_url"
        return "ready"

    def models(self, provider: dict) -> list[dict]:
        return []

    def voices(self, provider: dict, language: str = "it") -> list[dict]:
        """``{id, label, lang, langs?, gender? (female|male), character?, kind?}``: what is not known is left out."""
        return []

    def transcribe(self, provider: dict, model: str, data: bytes, mime: str, language: str, opts: dict) -> dict:
        raise EngineError(tr("{0} does not listen", self.label))

    def speak(self, provider: dict, model: str, voice: str, text: str, language: str, opts: dict) -> tuple[bytes, str]:
        raise EngineError(tr("{0} does not speak", self.label))

    def voice_language(self, voice: str) -> str:
        """The language a voice speaks ('' = any: a multilingual cloud voice reads every language itself)."""
        return ""


# ── local engines ────────────────────────────────────────────────────────────

class WhisperLocal(Standard):
    id, label, directions, wants_pcm = "whisper_local", "Local Whisper (faster-whisper)", ("listen",), True
    SIZES = ["tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"]
    options = [
        opt("beam_size", "Precision (beam)", "int", 5, min=1, max=10, help="Higher = more accurate and slower."),
        opt("vad", "Skip silences", "bool", True),
        opt("initial_prompt", "Words to recognise", "string", "",
            help="Your names and words (e.g. Hercules, Rome), comma separated: it writes them right. «{assistant}» and your name are already there."),
        opt("device", "Where it runs", "enum", "auto", options=[{"value": "auto", "label": "Automatic"},
                                                            {"value": "cpu", "label": "CPU"},
                                                            {"value": "cuda", "label": "Graphics card"}]),
    ]

    def __init__(self):
        self._models: dict[tuple[str, str], Any] = {}
        self._lock = threading.Lock()
        self._loading: set[str] = set()
        self._one = threading.Lock()          # one load at a time: who arrives meanwhile waits, never loads it twice

    def _installed(self) -> bool:
        try:
            import faster_whisper  # noqa: F401
            return True
        except Exception:
            return False

    def state(self, provider: dict) -> str:
        if not self._installed():
            return "not_installed"
        return "downloading" if self._loading else "ready"

    def models(self, provider: dict) -> list[dict]:
        return [{"id": s, "label": s} for s in self.SIZES] + [
            {"id": n, "label": n.split("/")[1]} for n in speech_library.on_disk(MODELS_DIR, "listen")]

    def _model(self, name: str, device: str):
        key = (name, device)
        with self._lock:
            if key in self._models:
                return self._models[key]
        with self._one:
            return self._load(name, device, key)

    @staticmethod
    def _on_disk(name: str) -> bool:
        """Its files are here: a start then takes seconds, and a second voice message waits for it."""
        if speech_library.is_repo(name):
            return name in speech_library.on_disk(MODELS_DIR, "listen")
        try:
            from faster_whisper.utils import download_model
            download_model(name, cache_dir=str(MODELS_DIR / "whisper"), local_files_only=True)
            return True
        except Exception:
            return False

    def _load(self, name: str, device: str, key: tuple[str, str]):
        with self._lock:
            if key in self._models:
                return self._models[key]
        if not self._on_disk(name):
            with self._lock:
                self._loading.add(name)
        try:
            from faster_whisper import WhisperModel
            place = _library_place(name, "listen") if speech_library.is_repo(name) else name
            model = WhisperModel(place, device=device, compute_type="int8" if device != "cuda" else "float16",
                                 download_root=str(MODELS_DIR / "whisper"))
            logger.info("event=voice_whisper_loaded model=%s device=%s", name, device)
            with self._lock:
                self._models[key] = model
            return model
        finally:
            with self._lock:
                self._loading.discard(name)

    def transcribe(self, provider, model, data, mime, language, opts):
        if not self._installed():
            raise EngineError(tr("faster-whisper not installed"))
        m = self._model(model or "small", str(opts.get("device") or "auto"))
        segments, info = m.transcribe(_whisper_samples(data), language=None if language in ("", "auto") else language,
                                      beam_size=int(opts.get("beam_size") or 5),
                                      vad_filter=bool(opts.get("vad", True)),
                                      initial_prompt=str(opts.get("initial_prompt") or "") or None)
        text = " ".join(s.text.strip() for s in segments).strip()
        return {"text": text, "language": getattr(info, "language", language) or language}


def _whisper_samples(data: bytes):
    """16 kHz mono WAV → float32 samples, so faster-whisper never decodes a file itself: its PyAV call breaks on
    PyAV ≥ 14 («open() got an unexpected keyword argument 'metadata_errors'», bench 2026-10-30)."""
    import numpy as np
    frames, rate, width, channels = audio.wav_frames(audio.to_pcm16k(data))
    return np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0


PIPER_ITALIAN = ["it_IT-paola-medium", "it_IT-riccardo-x_low"]
# A Piper voice speaks one language: a text in another one is read by this voice of that language (female, male).
PIPER_BY_LANG = {"it": ("it_IT-paola-medium", "it_IT-riccardo-x_low"), "en": ("en_US-lessac-medium", "en_US-ryan-medium"),
                 "es": ("es_MX-claude-high", "es_ES-davefx-medium"), "fr": ("fr_FR-siwis-medium", "fr_FR-tom-medium"),
                 "de": ("de_DE-eva_k-x_low", "de_DE-thorsten-medium"), "pt": ("pt_BR-faber-medium", "pt_BR-faber-medium")}
PIPER_MALE = {"riccardo", "ryan", "davefx", "tom", "thorsten", "faber"}


class Piper(Standard):
    id, label, directions = "piper", "Piper (local, fast)", ("voice",)
    options = [
        opt("length_scale", "Slowness", "float", 1.0, min=0.5, max=2.0, help="1 = normal; higher = slower."),
        opt("noise_scale", "alt::Change", "float", 0.667, min=0.0, max=1.0),
        opt("sentence_silence", "Pause between sentences", "float", 0.2, min=0.0, max=2.0),
    ]

    def __init__(self):
        self._voices: dict[str, Any] = {}
        self._lock = threading.Lock()

    def _installed(self) -> bool:
        try:
            import piper  # noqa: F401
            return True
        except Exception:
            return False

    def state(self, provider):
        return "ready" if self._installed() else "not_installed"

    def voices(self, provider, language="it"):
        lang = spoken(language)
        names = {v for pair in PIPER_BY_LANG.values() for v in pair}     # one per kind in every language: always there
        if DOWNLOADS is not None:                                        # Echo runs: every voice of the project
            names |= {v["id"] for v in speech_library.official_voices(MODELS_DIR)}
        d = MODELS_DIR / "piper"
        if d.is_dir():
            names |= {p.stem for p in d.glob("*.onnx")}
        speakers = [n.rsplit("-", 1)[0] for n in names]
        kinds = {v: kind for pair in PIPER_BY_LANG.values() for v, kind in zip(pair, ("female", "male"))}
        rows = [{"id": n, "label": self.label_of(n, speakers.count(n.rsplit("-", 1)[0]) > 1), "lang": self.voice_language(n),
                 "gender": kinds.get(n, "")} for n in names]
        rows += [{"id": n, "label": speech_library.voice_label(n), "lang": self.voice_language(n)}
                 for n in speech_library.on_disk(MODELS_DIR, "voice")]
        return sorted(rows, key=lambda v: (v["lang"] != lang, v["lang"], v["id"]))

    @staticmethod
    def label_of(name: str, twins: bool = False) -> str:
        """«Serena»; with the quality when the same person has more than one (*twins*)."""
        if name.count("-") < 2:
            return name
        speaker, quality = name.split("-")[1].replace("_", " ").capitalize(), name.rsplit("-", 1)[1]
        words = {"x_low": tr("very light"), "low": tr("f::light"), "medium": tr("medium quality"), "high": tr("high quality")}
        return f"{speaker} · {words.get(quality, quality)}" if twins else speaker

    @staticmethod
    def title(name: str, suffix: str = ".onnx") -> str:
        """«Paola voice» for it_IT-paola-medium (the small .json is its settings)."""
        speaker = name.split("-")[1].capitalize() if name.count("-") >= 2 else name
        return tr("Voice {0}", speaker) + (tr(" · settings") if suffix.endswith(".json") else "")

    @staticmethod
    def files(name: str) -> list[tuple[str, str, int]]:
        """(suffix, url, size in bytes) of a Piper voice on Hugging Face."""
        try:
            locale, speaker, quality = name.split("-")
        except ValueError:
            raise EngineError(tr("invalid Piper voice {0!r} (e.g. it_IT-paola-medium)", name))
        base = (f"https://huggingface.co/rhasspy/piper-voices/resolve/main/{locale.split('_')[0]}/{locale}/"
                f"{speaker}/{quality}/{name}")
        size = {"x_low": 21, "low": 63, "medium": 63, "high": 114}.get(quality, 63) * 1_000_000
        return [(".onnx", base + ".onnx", size), (".onnx.json", base + ".onnx.json", 5_000)]

    def _download(self, name: str) -> Path:
        if speech_library.is_repo(name):
            return Path(_library_place(name, "voice"))
        d = MODELS_DIR / "piper"
        for suffix, url, size in self.files(name):
            fetch(f"piper:{name}{suffix}", self.title(name, suffix), url, d / f"{name}{suffix}", size // 1_000_000)
        logger.info("event=voice_piper_ready voice=%s", name)
        return d / f"{name}.onnx"

    def _voice(self, name: str):
        with self._lock:
            if name not in self._voices:
                from piper import PiperVoice
                self._voices[name] = PiperVoice.load(str(self._download(name)))
            return self._voices[name]

    def voice_language(self, voice: str) -> str:
        if speech_library.is_repo(voice):
            return speech_library.voice_language(MODELS_DIR, voice)
        return voice.split("_")[0].lower() if "_" in voice.split("-")[0] else ""

    def for_language(self, voice: str, language: str) -> str:
        """The voice to read a text in ``language``: the chosen one when it speaks it, else that language's voice of
        the same kind (female/male); a language Piper has no voice for → error, the chain moves on."""
        lang = (language or "")[:2]
        if not lang or lang == "au" or self.voice_language(voice) in ("", lang):
            return voice
        pair = PIPER_BY_LANG.get(lang)
        if not pair:
            raise EngineError(tr("Piper has no voice in {0}", lang))
        male = voice.rsplit("/", 1)[-1].split("-")[1] in PIPER_MALE if voice.rsplit("/", 1)[-1].count("-") >= 2 else False
        return pair[1] if male else pair[0]

    def speak(self, provider, model, voice, text, language, opts):
        if not self._installed():
            raise EngineError(tr("piper-tts not installed"))
        v = self._voice(self.for_language(voice or model or PIPER_ITALIAN[0], language))
        import wave
        buf = tempfile.SpooledTemporaryFile()
        with wave.open(buf, "wb") as w:
            pause = _num(opts, "sentence_silence", 0.2)
            try:                                                # piper-tts ≥ 1.3
                from piper import SynthesisConfig
                rows = v.synthesize(text, syn_config=SynthesisConfig(length_scale=_num(opts, "length_scale", 1.0) or 1.0,
                                                                     noise_scale=_num(opts, "noise_scale", 0.667)))
                for n, row in enumerate(rows):                  # one row per sentence: the pause goes between them
                    if not n:
                        w.setframerate(row.sample_rate)
                        w.setsampwidth(row.sample_width)
                        w.setnchannels(row.sample_channels)
                    elif pause > 0:
                        w.writeframes(bytes(int(row.sample_rate * pause) * row.sample_width * row.sample_channels))
                    w.writeframes(row.audio_int16_bytes)
            except ImportError:                                 # piper-tts 1.2
                v.synthesize(text, w, length_scale=_num(opts, "length_scale", 1.0) or 1.0,
                             noise_scale=_num(opts, "noise_scale", 0.667), sentence_silence=pause)
        buf.seek(0)
        return buf.read(), "audio/wav"


KOKORO_VOICES = {"it": [("if_sara", "Sara"), ("im_nicola", "Nicola")],
                 "en": [("af_heart", "Heart"), ("af_bella", "Bella"), ("am_michael", "Michael"), ("bf_emma", "Emma")]}
# Kokoro voice ids start with their language (a/b English US/UK, i Italian…) and kind (f/m). A text in another
# language is read by that language's voice of the same kind, never by an Italian voice reading English.
KOKORO_LANG_OF = {"a": "en", "b": "en", "e": "es", "f": "fr", "h": "hi", "i": "it", "j": "ja", "p": "pt", "z": "zh"}
KOKORO_BY_LANG = {"it": ("if_sara", "im_nicola"), "en": ("af_heart", "am_michael"), "es": ("ef_dora", "em_alex"),
                  "fr": ("ff_siwis", "ff_siwis"), "pt": ("pf_dora", "pm_alex"), "ja": ("jf_alpha", "jm_kumo"),
                  "zh": ("zf_xiaoxiao", "zm_yunxi"), "hi": ("hf_alpha", "hm_omega")}
KOKORO_ESPEAK = {"a": "en-us", "b": "en-gb", "e": "es", "f": "fr-fr", "h": "hi", "i": "it", "j": "ja", "p": "pt-br",
                 "z": "cmn"}
# Every voice of voices-v1.0.bin (Marko 2026-11-07: «let's put all the voices»), listed in the setup.
KOKORO_ALL = ["af_alloy", "af_aoede", "af_bella", "af_heart", "af_jessica", "af_kore", "af_nicole", "af_nova", "af_river",
              "af_sarah", "af_sky", "am_adam", "am_echo", "am_eric", "am_fenrir", "am_liam", "am_michael", "am_onyx",
              "am_puck", "am_santa", "bf_alice", "bf_emma", "bf_isabella", "bf_lily", "bm_daniel", "bm_fable", "bm_george",
              "bm_lewis", "ef_dora", "em_alex", "em_santa", "ff_siwis", "hf_alpha", "hf_beta", "hm_omega", "hm_psi",
              "if_sara", "im_nicola", "jf_alpha", "jf_gongitsune", "jf_nezumi", "jf_tebukuro", "jm_kumo", "pf_dora", "pm_alex",
              "pm_santa", "zf_xiaobei", "zf_xiaoni", "zf_xiaoxiao", "zf_xiaoyi", "zm_yunjian", "zm_yunxi", "zm_yunxia", "zm_yunyang"]
KOKORO_TITLES = {"kokoro-v1.0.onnx": "Natural voice", "voices-v1.0.bin": "Natural voice · timbres"}
KOKORO_MB = {"kokoro-v1.0.onnx": 326, "voices-v1.0.bin": 28}
KOKORO_FILES = {"kokoro-v1.0.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx",
                "voices-v1.0.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"}


class Kokoro(Standard):
    id, label, directions = "kokoro", "Kokoro (local, natural)", ("voice",)
    options = [opt("speed", "Speed", "float", 1.0, min=0.5, max=2.0)]

    def __init__(self):
        self._engine = None
        self._lock = threading.Lock()

    def _installed(self) -> bool:
        try:
            import kokoro_onnx  # noqa: F401
            return True
        except Exception:
            return False

    def state(self, provider):
        return "ready" if self._installed() else "not_installed"

    def voices(self, provider, language="it"):
        lang = spoken(language)
        first = [v for v, _ in KOKORO_VOICES.get(lang, []) + KOKORO_VOICES["en"]]   # the usual ones on top
        order = first + [v for v in KOKORO_ALL if v not in first]
        return [{"id": v, "label": v[3:].replace("_", " ").capitalize(), "lang": self.voice_language(v),
                 "gender": {"f": "female", "m": "male"}.get(v[1:2], "")}
                for v in dict.fromkeys(order)]

    def voice_language(self, voice: str) -> str:
        return KOKORO_LANG_OF.get(voice[:1], "") if len(voice) > 2 and voice[2] == "_" else ""

    def for_language(self, voice: str, language: str) -> str:
        """The voice to read a text in ``language`` (see KOKORO_BY_LANG); no voice in that language → error, so the
        chain moves on to the next voice (e.g. German → a cloud voice)."""
        lang = (language or "")[:2]
        if not lang or lang == "au" or self.voice_language(voice) in ("", lang):
            return voice
        pair = KOKORO_BY_LANG.get(lang)
        if not pair:
            raise EngineError(tr("Kokoro has no voice in {0}", lang))
        return pair[1] if voice[1:2] == "m" else pair[0]

    def _load(self):
        with self._lock:
            if self._engine is None:
                d = MODELS_DIR / "kokoro"
                d.mkdir(parents=True, exist_ok=True)
                for name, url in KOKORO_FILES.items():
                    fetch(f"kokoro:{name}", KOKORO_TITLES[name], url, d / name, KOKORO_MB[name])
                from kokoro_onnx import Kokoro as Engine
                self._engine = Engine(str(d / "kokoro-v1.0.onnx"), str(d / "voices-v1.0.bin"))
            return self._engine

    def speak(self, provider, model, voice, text, language, opts):
        if not self._installed():
            raise EngineError(tr("kokoro-onnx not installed"))
        name = self.for_language(voice or model or "if_sara", language)
        engine = self._load()
        samples, rate = engine.create(text, voice=name, speed=float(opts.get("speed") or 1.0),
                                      lang=KOKORO_ESPEAK.get(name[:1], "it"))
        return audio.float_to_wav(samples, int(rate)), "audio/wav"


# ── cloud / remote engines ───────────────────────────────────────────────────

class OpenAICompatible(Standard):
    id, label, directions = "openai", "OpenAI compatible (OpenAI, Groq, Speaches, LocalAI…)", ("listen", "voice")
    needs_key, needs_url, default_url = True, True, "https://api.openai.com/v1"
    options = [
        opt("prompt", "Words to recognise", "string", "", direction="listen"),
        opt("temperature", "Temperature", "float", 0.0, min=0.0, max=1.0, direction="listen"),
        opt("speed", "Speed", "float", 1.0, min=0.25, max=4.0, direction="voice"),
        opt("instructions", "Voice style", "string", "", direction="voice",
            help="For the models that accept it (e.g. «warm, calm»)."),
    ]

    def state(self, provider):
        if not self.url(provider):
            return "no_url"
        # Self-hosted servers (Speaches, LocalAI) need no key: a key is required only for public hosts.
        host = urlsplit(self.url(provider)).hostname or ""
        if not provider.get("key") and any(h in host for h in ("openai.com", "groq.com")):
            return "no_key"
        return "ready"

    def _headers(self, provider):
        return {"Authorization": f"Bearer {provider['key']}"} if provider.get("key") else {}

    def models(self, provider):
        try:
            resp = requests.get(f"{self.url(provider)}/models", headers=self._headers(provider), timeout=8)
            if resp.status_code == 200:
                ids = [m.get("id") for m in (resp.json().get("data") or []) if isinstance(m, dict)]
                audio_ids = [i for i in ids if i and any(w in i.lower() for w in ("whisper", "tts", "transcribe",
                                                                                 "speech", "kokoro", "piper"))]
                return [{"id": i, "label": i} for i in (audio_ids or ids)]
        except Exception as exc:
            logger.debug("event=voice_models_failed provider=%s error=%s", provider.get("name"), exc)
        return [{"id": i, "label": i} for i in ("whisper-1", "gpt-4o-mini-transcribe", "whisper-large-v3-turbo",
                                                 "tts-1", "gpt-4o-mini-tts")]

    def voices(self, provider, language="it"):
        from . import voice_catalog, voice_setup
        if voice_setup.is_home(self.url(provider)):              # a program of the house has its own
            return [{"id": v["id"], "label": v["label"], "lang": "", "gender": ""}
                    for v in voice_setup.home_voices(self.url(provider))] or [{"id": "", "label": voice_catalog.label(None, "voice", "")}]
        return [{"id": v, "label": v.capitalize(), "lang": "", "gender": kind} for v, kind in voice_catalog.OPENAI_GENDERS.items()]

    def transcribe(self, provider, model, data, mime, language, opts):
        ext = {"audio/x-m4a": "m4a", "audio/m4a": "m4a", "audio/aac": "m4a", "audio/flac": "flac", "video/webm": "webm",
               "video/mp4": "mp4", "audio/mp3": "mp3", "audio/opus": "ogg", "audio/ogg": "ogg", "audio/webm": "webm", "audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/wav": "wav",
               "audio/x-wav": "wav"}.get(mime.split(";")[0], "wav")
        form = {"model": model or "whisper-1", "response_format": "json",
                "temperature": str(opts.get("temperature") or 0)}
        if language and language != "auto":
            form["language"] = language
        if opts.get("prompt"):
            form["prompt"] = str(opts["prompt"])
        resp = requests.post(f"{self.url(provider)}/audio/transcriptions", headers=self._headers(provider),
                             data=form, files={"file": (f"audio.{ext}", data, mime)}, timeout=180)
        _told(provider, model, resp)
        if resp.status_code >= 400:
            raise _http_error(resp, "transcription")
        return {"text": str(resp.json().get("text") or "").strip(), "language": language}

    def speak(self, provider, model, voice, text, language, opts):
        body = {"model": model or "tts-1", "voice": voice or "alloy", "input": text, "response_format": "wav",
                "speed": float(opts.get("speed") or 1.0)}
        if opts.get("instructions"):
            body["instructions"] = str(opts["instructions"])
        host = urlsplit(self.url(provider)).hostname or ""
        if language and language != "auto" and not any(h in host for h in ("openai.com", "groq.com")):
            body["language"] = language[:2]      # programs at home (Chatterbox multilingual…) read it; public APIs not
        resp = requests.post(f"{self.url(provider)}/audio/speech", headers=self._headers(provider), json=body,
                             timeout=120)
        _told(provider, model or voice, resp)
        if resp.status_code >= 400:
            raise _http_error(resp, "speech")
        return resp.content, resp.headers.get("content-type", "audio/wav").split(";")[0]


class Google(Standard):
    id, label, directions = "google", "Google Cloud (Speech-to-Text, Text-to-Speech)", ("listen", "voice")
    needs_key = True
    options = [
        opt("recognition_model", "Listening model", "enum", "latest_short", direction="listen",
            options=[{"value": "latest_short", "label": "Short sentences"}, {"value": "latest_long", "label": "Long audio"},
                     {"value": "default", "label": "Default"}]),
        opt("punctuation", "Punctuation", "bool", True, direction="listen"),
        opt("speaking_rate", "Speed", "float", 1.0, min=0.25, max=4.0, direction="voice"),
        opt("pitch", "Tone", "float", 0.0, min=-20.0, max=20.0, direction="voice"),
        opt("profile", "Audio profile", "enum", "headphone-class-device", direction="voice",
            options=[{"value": "headphone-class-device", "label": "Headphones"},
                     {"value": "handset-class-device", "label": "Phone"},
                     {"value": "small-bluetooth-speaker-class-device", "label": "Small speaker"},
                     {"value": "large-home-entertainment-class-device", "label": "Home speakers"}]),
    ]

    def voice_language(self, voice: str) -> str:
        first = voice.split("-")[0].lower() if voice.count("-") >= 2 else ""
        return "zh" if first == "cmn" else first

    def voices(self, provider, language="it"):
        if provider.get("key"):
            try:
                resp = requests.get("https://texttospeech.googleapis.com/v1/voices",
                                    params={"languageCode": _lang_region(language), "key": provider["key"]}, timeout=8)
                if resp.status_code == 200:
                    from . import voice_catalog
                    return [{"id": v["name"], "label": voice_catalog.google_name(v["name"]), "lang": self.voice_language(v["name"]),
                             "gender": str(v.get("ssmlGender") or "").lower(), "rank": 0 if "Chirp" in v["name"] else 2 if "Standard" in v["name"] else 1}
                            for v in resp.json().get("voices") or []]
            except Exception as exc:
                logger.debug("event=voice_google_voices_failed error=%s", exc)
        return []

    def transcribe(self, provider, model, data, mime, language, opts):
        body = {"config": {"encoding": "LINEAR16", "sampleRateHertz": 16000,
                           "languageCode": _lang_region(language),
                           "model": model or str(opts.get("recognition_model") or "latest_short"),
                           "enableAutomaticPunctuation": bool(opts.get("punctuation", True))},
                "audio": {"content": base64.b64encode(data).decode()}}
        resp = requests.post("https://speech.googleapis.com/v1/speech:recognize", params={"key": provider["key"]},
                             json=body, timeout=120)
        if resp.status_code >= 400:
            raise _http_error(resp, "transcription")
        parts = [r["alternatives"][0].get("transcript", "") for r in resp.json().get("results") or []
                 if r.get("alternatives")]
        return {"text": " ".join(p.strip() for p in parts).strip(), "language": language}

    wants_pcm = True

    def speak(self, provider, model, voice, text, language, opts):
        name, region = voice or model, _lang_region(language)
        # A Google voice speaks one language: a text in another one is read by that language's own voice.
        own = self.voice_language(name)
        said = {"languageCode": "-".join(name.split("-")[:2]), "name": name} if own and own == spoken(language) else {"languageCode": region}
        body = {"input": {"text": text}, "voice": said,
                "audioConfig": {"audioEncoding": "LINEAR16", "speakingRate": float(opts.get("speaking_rate") or 1.0),
                                "pitch": float(opts.get("pitch") or 0.0)}}
        if opts.get("profile"):
            body["audioConfig"]["effectsProfileId"] = [str(opts["profile"])]
        resp = requests.post("https://texttospeech.googleapis.com/v1/text:synthesize",
                             params={"key": provider["key"]}, json=body, timeout=60)
        if resp.status_code >= 400:
            raise _http_error(resp, "speech")
        return base64.b64decode(resp.json()["audioContent"]), "audio/wav"


class ElevenLabs(Standard):
    id, label, directions = "elevenlabs", "ElevenLabs", ("listen", "voice")
    needs_key, default_url = True, "https://api.elevenlabs.io/v1"
    options = [
        opt("stability", "Stability", "float", 0.5, min=0.0, max=1.0, direction="voice"),
        opt("similarity", "Similarity", "float", 0.75, min=0.0, max=1.0, direction="voice"),
        opt("style", "Expressiveness", "float", 0.0, min=0.0, max=1.0, direction="voice"),
    ]

    def models(self, provider):
        return [{"id": "scribe_v1", "label": "Scribe"}]

    def voices(self, provider, language="it"):
        if provider.get("key"):
            try:
                resp = requests.get(f"{self.url(provider)}/voices", headers={"xi-api-key": provider["key"]}, timeout=8)
                if resp.status_code == 200:
                    return [self._voice(v) for v in resp.json().get("voices") or [] if v.get("voice_id")]
            except Exception as exc:
                logger.debug("event=voice_elevenlabs_voices_failed error=%s", exc)
        return []

    @staticmethod
    def _voice(v: dict) -> dict:
        """«Sarah - Mature, Reassuring, Confident» + its labels → what is known of a voice."""
        from . import voice_catalog
        said = v.get("labels") if isinstance(v.get("labels"), dict) else {}
        name, _, about = str(v.get("name") or "").partition(" - ")
        words = " ".join(str(x or "") for x in (said.get("descriptive") or said.get("description"), about, said.get("use_case")))
        return {"id": v["voice_id"], "label": name.strip(), "lang": str(said.get("language") or "")[:2].lower(),
                "langs": [str(x.get("language") or "")[:2].lower() for x in v.get("verified_languages") or [] if isinstance(x, dict)],
                "gender": str(said.get("gender") or "").lower(), "character": voice_catalog.character(words)}

    def transcribe(self, provider, model, data, mime, language, opts):
        form = {"model_id": model or "scribe_v1"}
        if language and language != "auto":
            form["language_code"] = language
        resp = requests.post(f"{self.url(provider)}/speech-to-text", headers={"xi-api-key": provider["key"]},
                             data=form, files={"file": ("audio", data, mime)}, timeout=180)
        if resp.status_code >= 400:
            raise _http_error(resp, "transcription")
        return {"text": str(resp.json().get("text") or "").strip(), "language": language}

    def speak(self, provider, model, voice, text, language, opts):
        if not voice:
            raise EngineError(tr("ElevenLabs: choose a voice"))
        body = {"text": text, "model_id": model or "eleven_multilingual_v2",
                "voice_settings": {"stability": float(opts.get("stability", 0.5)),
                                   "similarity_boost": float(opts.get("similarity", 0.75)),
                                   "style": float(opts.get("style", 0.0))}}
        resp = requests.post(f"{self.url(provider)}/text-to-speech/{voice}", headers={"xi-api-key": provider["key"]},
                             params={"output_format": "mp3_44100_128"}, json=body, timeout=120)
        if resp.status_code >= 400:
            raise _http_error(resp, "speech")
        return resp.content, "audio/mpeg"


class Wyoming(Standard):
    """Home Assistant's voice protocol (whisper/piper servers on the LAN): JSON event lines + binary payloads."""
    id, label, directions, wants_pcm = "wyoming", "Wyoming (Home Assistant voice server)", ("listen", "voice"), True
    needs_url = True
    options = []

    def _addr(self, provider) -> tuple[str, int]:
        parts = urlsplit(self.url(provider) if "://" in self.url(provider) else "tcp://" + self.url(provider))
        return parts.hostname or "localhost", parts.port or 10300

    @staticmethod
    def _send(sock, etype: str, data: dict | None = None, payload: bytes = b"") -> None:
        header = {"type": etype, "data": data or {}}
        if payload:
            header["payload_length"] = len(payload)
        sock.sendall(json.dumps(header).encode() + b"\n" + payload)

    @staticmethod
    def _read(f) -> tuple[str, dict, bytes]:
        line = f.readline()
        if not line:
            raise EngineError(tr("Wyoming: connection closed"))
        header = json.loads(line)
        data = header.get("data") or {}
        if header.get("data_length"):
            data.update(json.loads(f.read(int(header["data_length"]))))
        payload = f.read(int(header["payload_length"])) if header.get("payload_length") else b""
        return str(header.get("type")), data, payload

    def transcribe(self, provider, model, data, mime, language, opts):
        frames, rate, width, channels = audio.wav_frames(data)
        fmt = {"rate": rate, "width": width, "channels": channels}
        with socket.create_connection(self._addr(provider), timeout=120) as sock:
            f = sock.makefile("rb")
            self._send(sock, "transcribe", {"language": None if language == "auto" else language,
                                            **({"name": model} if model else {})})
            self._send(sock, "audio-start", fmt)
            step = rate * width * channels                     # one second per chunk
            for i in range(0, len(frames), step):
                self._send(sock, "audio-chunk", fmt, frames[i:i + step])
            self._send(sock, "audio-stop", {})
            while True:
                etype, edata, _ = self._read(f)
                if etype == "transcript":
                    return {"text": str(edata.get("text") or "").strip(), "language": language}

    def speak(self, provider, model, voice, text, language, opts):
        with socket.create_connection(self._addr(provider), timeout=120) as sock:
            f = sock.makefile("rb")
            self._send(sock, "synthesize", {"text": text, **({"voice": {"name": voice}} if voice else {})})
            fmt, frames = {}, bytearray()
            while True:
                etype, edata, payload = self._read(f)
                if etype == "audio-start":
                    fmt = edata
                elif etype == "audio-chunk":
                    fmt = fmt or edata
                    frames += payload
                elif etype == "audio-stop":
                    break
        return audio.wav_bytes(bytes(frames), int(fmt.get("rate") or 22050), int(fmt.get("width") or 2),
                               int(fmt.get("channels") or 1)), "audio/wav"


STANDARDS: dict[str, Standard] = {s.id: s for s in (WhisperLocal(), Piper(), Kokoro(), OpenAICompatible(), Google(),
                                                    ElevenLabs(), Wyoming())}
