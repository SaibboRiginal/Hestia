"""What the page of the voice needs to know of the services (``voice_choice``): one line on each, the speech programs found at
home (Speaches/LocalAI with the OpenAI API, Home Assistant's Wyoming servers) on this computer and on the other computers the
owner names, and ``check``: «Test» without spending anything, a cloud service's list read with its key proves the key.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable
from urllib.parse import urlsplit

import requests

from .standards import STANDARDS
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_echo.voice_setup")

LOCAL_TYPES = {"whisper_local", "piper", "kokoro"}
# One line per engine, so the user knows what to pick (Marko: «how do I know whether to pick Kokoro or Piper?»).
ENGINE_NOTES = {
    "whisper_local": "Understands what you say on your computer, free and private. Bigger = more accurate and slower.",
    "kokoro": "The most natural voice, almost human. About 350 MB, fine even without a graphics card. Recommended.",
    "piper": "Very light and instant (about 60 MB per voice), even on old computers; sounds more like a synthesiser.",
    "wyoming": "The Home Assistant voice server you have at home.",
    "openai": "A voice program you have at home (Chatterbox, Speaches, LocalAI…).",
}
WHISPER_NOTES = {"tiny": "The lightest, makes more mistakes.", "base": "Light.",
                 "small": "Good balance: recommended.", "medium": "More accurate, slower.",
                 "large-v3": "The most accurate, needs a good graphics card."}
#: The same on a small computer without a graphics card (``Blocks.small``).
SMALL_ENGINE_NOTES = {
    "whisper_local": "Understands what you say on this computer, but slowly: a cloud service answers sooner.",
    "kokoro": "The most natural voice, but too slow on this computer.",
    "piper": "Very light and instant. Recommended for this computer.",
}
SMALL_WHISPER_NOTES = {"tiny": "The lightest, makes more mistakes.", "base": "The best one for this computer."}
#: Cloud services: what they cost, in one line.
FREE_CLOUD = ("groq", "elevenlabs")          # a free part without a card: listed first
CLOUD_NOTES = {
    "groq": "Free up to a daily limit. Recommended for listening.",
    "google": "Free up to a monthly limit, but it asks for a card.",
    "elevenlabs": "Very natural voices. About 10 minutes a month for free.",
    "openai": "Paid by use.",
}


# Speech programs that may run at home, on their usual port. Seen from the container, this computer is
# ``host.docker.internal`` (compose ``extra_hosts``).
THIS_COMPUTER = "host.docker.internal"
# ``site``/``note``/``dirs``: a free program the setup offers to install when it is not found (Marko 2026-11-07:
# «let's put all the local voices»). ``model``: its speech model when it has no ``/v1/models`` list.
SPEECH_PROGRAMS = [
    {"name": "chatterbox", "label": "Chatterbox", "port": 8004, "type": "openai", "model": "chatterbox",
     "site": "https://github.com/devnen/Chatterbox-TTS-Server", "dirs": ("voice",),
     "note": "The most natural voice, in 23 languages (Italian included). Uses the graphics card, works without it too but slowly."},
    {"name": "kokoro-fastapi", "label": "Kokoro (program)", "port": 8880, "type": "openai", "model": "kokoro",
     "site": "https://github.com/remsky/Kokoro-FastAPI", "dirs": ("voice",),
     "note": "Kokoro as a separate program, faster with the graphics card."},
    {"name": "speaches", "label": "Speaches", "port": 8000, "type": "openai",
     "site": "https://github.com/speaches-ai/speaches", "dirs": ("listen", "voice"),
     "note": "Listening and voice in one program (Whisper, Kokoro, Piper)."},
    {"name": "localai", "label": "LocalAI", "port": 8080, "type": "openai"},
    {"name": "wyoming-whisper", "label": "Home Assistant Whisper", "port": 10300, "type": "wyoming"},
    {"name": "wyoming-piper", "label": "Home Assistant Piper", "port": 10200, "type": "wyoming"},
]
_LISTEN_WORDS = ("whisper", "transcrib", "stt", "parakeet", "asr")
_SPEAK_WORDS = ("tts", "kokoro", "piper", "speech", "voice", "xtts", "melo")
HOST_RE = re.compile(r"[A-Za-z0-9.-]{1,120}")


def home_hosts(hosts: str | list[str] | None) -> list[str]:
    """This computer, then the other computers of the home network the user named (at most 4), checked."""
    raw = hosts.split(",") if isinstance(hosts, str) else list(hosts or [])
    out = [THIS_COMPUTER]
    for h in raw:
        h = str(h).strip().removeprefix("http://").removeprefix("https://").split("/")[0].split(":")[0]
        if h and HOST_RE.fullmatch(h) and h not in out:
            out.append(h)
    return out[:5]


def is_home(url: str) -> bool:
    """An address inside the house (this computer, a private address, a .local/.lan name): local, not cloud."""
    host = (urlsplit(url if "://" in url else "tcp://" + url).hostname or "").lower()
    if not host:
        return False
    if host in ("localhost", THIS_COMPUTER) or host.endswith((".local", ".lan", ".home")) or "." not in host:
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback
    except ValueError:
        return False


def _probe_openai(base: str, model: str = "") -> dict[str, list[dict]] | None:
    """An OpenAI-compatible server's speech models (None when nothing answers or it only has chat models).
    ``model``: a speech-only program without a model list (Chatterbox): it counts when its voice list answers."""
    try:
        resp = requests.get(f"{base}/models", timeout=1.5)
        ids = [str(m.get("id")) for m in (resp.json() or {}).get("data") or [] if isinstance(m, dict) and m.get("id")] \
            if resp.ok else None
    except Exception:
        ids = None
    if not ids and model:
        try:
            ids = [model] if requests.get(f"{base}/audio/voices", timeout=1.5).ok else None
        except Exception:
            ids = None
    if ids is None:
        return None
    listen = [i for i in ids if any(w in i.lower() for w in _LISTEN_WORDS)]
    speak = [i for i in ids if any(w in i.lower() for w in _SPEAK_WORDS)]
    if not listen and not speak:
        return None                      # a server for chat models (vLLM, llama.cpp…): the models screen shows it
    return {"listen": [{"id": i, "label": i} for i in listen],
            "voice": [{"id": i, "label": i} for i in speak], "voices": home_voices(base)}


def home_voices(base: str) -> list[dict]:
    """The voices of a speech program of the house ([] when it has no list)."""
    voices: list[dict] = []
    try:
        got = requests.get(f"{base}/audio/voices", timeout=1.5)
        rows = got.json() if got.ok else []
        rows = rows.get("voices") or rows.get("data") or [] if isinstance(rows, dict) else rows
        for v in rows or []:
            vid = v.get("voice_id") or v.get("id") or v.get("name") if isinstance(v, dict) else v
            if vid:
                voices.append({"id": str(vid), "label": str(v.get("name") or vid) if isinstance(v, dict) else str(vid)})
    except Exception:
        pass
    return voices


def _probe_wyoming(host: str, port: int) -> dict[str, list[dict]] | None:
    """A Wyoming server (Home Assistant's whisper/piper): ``describe`` → what it can do."""
    try:
        with socket.create_connection((host, port), timeout=1.5) as sock:
            sock.settimeout(1.5)
            sock.sendall(json.dumps({"type": "describe", "data": {}}).encode() + b"\n")
            f = sock.makefile("rb")
            line = f.readline()
            header = json.loads(line) if line else {}
            data = header.get("data") or {}
            if header.get("data_length"):
                data.update(json.loads(f.read(int(header["data_length"]))))
    except Exception:
        return None
    if header.get("type") != "info":
        return None
    listen = [{"id": str(m.get("name")), "label": str(m.get("name"))}
              for p in data.get("asr") or [] for m in p.get("models") or [] if m.get("name")]
    voices = [{"id": str(v.get("name")), "label": str(v.get("name"))}
              for p in data.get("tts") or [] for v in p.get("voices") or [] if v.get("name")]
    if not listen and not voices and not (data.get("asr") or data.get("tts")):
        return None
    return {"listen": listen or ([{"id": "", "label": tr("Default")}] if data.get("asr") else []),
            "voice": [], "voices": voices or ([{"id": "", "label": tr("f::Default")}] if data.get("tts") else [])}


def found_programs(blocks, hosts: str | list[str] | None = None) -> list[dict]:
    """The speech programs that answer at home, not yet a block (a block at the same address is listed already)."""
    known = {(p.get("url") or "").rstrip("/") for p in blocks.providers().values()}
    probes = [(spec, host) for host in home_hosts(hosts) for spec in SPEECH_PROGRAMS]

    def ask(probe):
        spec, host = probe
        if spec["type"] == "wyoming":
            return f"tcp://{host}:{spec['port']}", _probe_wyoming(host, spec["port"])
        base = f"http://{host}:{spec['port']}/v1"
        return base, _probe_openai(base, spec.get("model", ""))
    with ThreadPoolExecutor(max_workers=min(16, len(probes))) as pool:
        answers = list(pool.map(ask, probes))
    out = []
    for (spec, host), (url, got) in zip(probes, answers):
        if got is None or url in known:
            continue
        if spec.get("model") and spec["model"] not in {v["id"] for v in got["voice"]}:
            got["voice"].append({"id": spec["model"], "label": spec["model"]})
        here = host == THIS_COMPUTER
        out.append({"name": spec["name"] if here else f"{spec['name']}-{re.sub(r'[^a-z0-9]+', '-', host.lower()).strip('-')}",
                    "label": spec["label"] if here else f"{spec['label']} · {host}", "type": spec["type"], "url": url,
                    "here": here, "where": host, **got})
    return out


def note(p: dict, home: bool, small: bool) -> str:
    """One line on what a service is like (English source)."""
    if not home:
        return CLOUD_NOTES.get(p["name"], "")
    return (SMALL_ENGINE_NOTES.get(p["type"]) if small else "") or ENGINE_NOTES.get(p["type"], "")


def whisper_note(small: bool) -> Callable[[str], str]:
    if not small:
        return lambda size: WHISPER_NOTES.get(size, "")
    return lambda size: SMALL_WHISPER_NOTES.get(size) or ("Too heavy for this computer." if size in WHISPER_NOTES else "")


def check(blocks, name: str, language: str = "it") -> dict[str, Any]:
    """«Test» for a cloud speech service: its list read with the key (no audio made, nothing spent)."""
    p = blocks.providers().get(name)
    if p is None:
        return {"ok": False, "detail": tr("This service is not configured.")}
    std = STANDARDS[p["type"]]
    if p["type"] in LOCAL_TYPES:
        return {"ok": True, "detail": tr("It works on your computer.")}
    if blocks.provider_state(p) == "no_key" or (std.needs_key and not p["key"]):
        return {"ok": False, "detail": tr("The key is missing.")}
    url = std.url(p).rstrip("/")
    try:
        if p["type"] == "openai":
            resp = requests.get(f"{url}/models", headers={"Authorization": f"Bearer {p['key']}"} if p["key"] else {},
                                timeout=10)
        elif p["type"] == "google":
            resp = requests.get("https://texttospeech.googleapis.com/v1/voices", params={"key": p["key"]}, timeout=10)
        elif p["type"] == "elevenlabs":
            resp = requests.get(f"{url}/voices", headers={"xi-api-key": p["key"]}, timeout=10)
        else:
            parts = urlsplit(url if "://" in url else "tcp://" + url)
            if _probe_wyoming(parts.hostname or "localhost", parts.port or 10300) is None:
                return {"ok": False, "detail": tr("It does not answer: check the connection.")}
            resp = None
    except Exception as exc:
        logger.info("[🔄] event=voice_setup_check_failed provider=%s error=%s", name, str(exc)[:160])
        return {"ok": False, "detail": tr("It does not answer: check the connection.")}
    if resp is not None:
        if "missing_permissions" in resp.text[:2000]:       # ElevenLabs: a good key without the right to read its voices
            return {"ok": False, "detail": tr("The key is good but it may not read the voices: on the service's site give it the permission «Voices: Read», then try again.")}
        if resp.status_code in (400, 401, 403):
            return {"ok": False, "problem": "key", "detail": tr("The key is not valid.")}
        if not resp.ok and resp.status_code != 429:
            return {"ok": False, "detail": tr("It does not answer (error {0}).", resp.status_code)}
    logger.info("event=voice_setup_check_ok provider=%s", name)
    return {"ok": True, "detail": tr("The key works.") if p["key"] else tr("It answers.")}
