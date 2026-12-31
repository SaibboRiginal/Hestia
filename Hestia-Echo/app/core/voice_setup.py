"""Guided setup «Voice» (docs/work/2026-10-30-one-click-setup §4.2): the same shape as the models screen.

Echo owns the speech providers, so the screen asks Echo only:
- ``catalog(blocks, language, hosts)``: for each direction (``listen`` = listening, ``voice`` = speaking) the providers
  that can do it, local first, each with what it offers (Whisper sizes, Kokoro/Piper voices, a cloud service's
  models and voices once its key is there) and the step the chain uses now; plus the speech programs found at home
  (Speaches/LocalAI with the OpenAI API, Home Assistant's Wyoming servers) on this computer and on the other
  computers the user names, like the models screen finds Ollama or LM Studio;
- ``check(blocks, name, language)``: «Test» without spending anything: a cloud service's model or voice list read
  with its key proves the key;
- ``plan(chains, listen, speak)``: the chosen steps first, in order, in the ``listen`` / ``voice`` chains (one local
  engine, then any cloud services as fallbacks), the other steps kept after them (pure, for the tests); ``apply``
  writes it through Themis.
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

from .blocks import CHAINS_KEY, DEFAULT_CHAINS, DEFAULT_PROVIDERS, DIRECTIONS, PROVIDERS_KEY
from .standards import STANDARDS
from . import lang
from hestia_common.i18n import t as tr  # fixed texts in the owner's language
from hestia_common.secret_hint import saved_hint

logger = logging.getLogger("hestia_echo.voice_setup")

LOCAL_TYPES = {"whisper_local", "piper", "kokoro"}
# Shown first and preselected when nothing is chosen yet.
PREFERRED = {"listen": ("whisper_local", "small"), "voice": ("kokoro", "")}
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
    return {"listen": [{"id": i, "label": i} for i in listen],
            "voice": [{"id": i, "label": i} for i in speak], "voices": voices}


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
                    "where": tr("this computer") if here else host, **got})
    return out


def _items(rows: list[dict]) -> list[dict]:
    # ``lang``: the language a voice speaks (the setup filters the list with a language selector, Marko 2026-11-07)
    return [{"id": str(r.get("id")), "label": str(r.get("label") or r.get("id")),
             **({"lang": r["lang"], "lang_label": lang.name(r["lang"]).capitalize()} if r.get("lang") else {})}
            for r in rows if r.get("id")]


def catalog(blocks, language: str = "it", hosts: str | list[str] | None = None) -> dict[str, Any]:
    """``{listen: {providers[], current, steps}, voice: {…}}``. A provider row: ``{name, label, type, local, note,
    needs_key, key, state, models[], voices[], found?, url?}`` (models/voices only when usable: a cloud service needs
    its key). ``local`` = Echo's own engines and every program at home (a private address); ``found`` = a program
    that answered at home and becomes a block when chosen (its ``url`` comes back with the step)."""
    chains = blocks.chains()
    found = found_programs(blocks, hosts)
    small = bool(blocks.small)
    engine_notes = {**ENGINE_NOTES, **SMALL_ENGINE_NOTES} if small else ENGINE_NOTES
    first = {"listen": ("whisper_local", "base"), "voice": ("piper", "it_IT-paola-medium")} if small else PREFERRED
    out: dict[str, Any] = {}
    for direction in DIRECTIONS:
        rows = []
        for p in blocks.providers().values():
            std = STANDARDS[p["type"]]
            if direction not in std.directions:
                continue
            if direction == "voice" and p["name"] == "groq" and not language.startswith("en"):
                continue                               # its voices speak English and Arabic only
            state = blocks.provider_state(p)
            ready = state in ("ready", "not_installed", "downloading") if p["type"] in LOCAL_TYPES else state == "ready"
            models = _items(std.models(p)) if ready and direction == "listen" else []
            voices = _items(std.voices(p, language)) if ready and direction == "voice" else []
            if p["type"] == "whisper_local":
                models = [{**m, "note": (SMALL_WHISPER_NOTES.get(m["id"], tr("Too heavy for this computer.") if m["id"] in std.SIZES else "")
                                         if small else WHISPER_NOTES.get(m["id"], ""))} for m in models]
            models = [{**m, "label": f"Whisper {m['label']}"} for m in models] if p["type"] == "whisper_local" else models
            if small and p["type"] == "kokoro":
                voices = [{**v, "note": tr("Too heavy for this computer.")} for v in voices]
            if p["type"] == first[direction][0]:       # the one to pick when nothing was chosen yet
                rec = first[direction][1]
                models, voices = ([{**r, **({"recommended": True} if (r["id"] == rec if rec else not i) else {})}
                                   for i, r in enumerate(rows_)] for rows_ in (models, voices))
            home = p["type"] in LOCAL_TYPES or (p["type"] in ("openai", "wyoming") and is_home(p.get("url") or ""))
            rows.append({"name": p["name"], "label": p["label"], "type": p["type"], "local": home,
                         "note": engine_notes.get(p["type"], "") if home else CLOUD_NOTES.get(p["name"], ""),
                         "free": not home and p["name"] in FREE_CLOUD,
                         "needs_key": bool(std.needs_key) or state == "no_key", "key": bool(p["key"]),
                         "key_hint": saved_hint(p["key"]),
                         "state": state, "models": models, "voices": voices})
        for f in found:
            models, voices = (f["listen"], []) if direction == "listen" else (f["voice"], f["voices"] or f["voice"])
            if not models and not voices:
                continue
            rows.append({"name": f["name"], "label": f["label"], "type": f["type"], "local": True, "found": True,
                         "url": f["url"], "note": tr("{0} Found on {1}.", ENGINE_NOTES[f['type']], f['where']),
                         "needs_key": False, "key": False, "state": "ready", "models": models, "voices": voices})
        rows.sort(key=lambda r: (not r["local"], r["type"] != first[direction][0], not r.get("free"), r["name"] == "openai"))
        chain = chains.get(direction) or {"steps": []}
        steps = [{"provider": s.get("provider", ""), "model": s.get("model", ""), "voice": s.get("voice", "")}
                 for s in chain.get("steps") or [] if s.get("provider")]
        # ``current`` = the first step (kept for older pages), ``steps`` = the whole chain in order.
        have = [f["name"] for f in found] + [p["name"] for p in blocks.providers().values()]
        programs = [{"name": sp["name"], "label": sp["label"], "site": sp["site"], "note": sp["note"]}
                    for sp in SPEECH_PROGRAMS if sp.get("site") and direction in sp["dirs"] and not small
                    and not any(h == sp["name"] or h.startswith(sp["name"] + "-") for h in have)]
        out[direction] = {"providers": rows, "current": steps[0] if steps else {"provider": "", "model": "", "voice": ""},
                          "steps": steps, "programs": programs}
    return out


def check(blocks, name: str, language: str = "it") -> dict[str, Any]:
    """«Test» for a cloud speech service: its list read with the key (no audio made, nothing spent)."""
    p = blocks.providers().get(name)
    if p is None:
        return {"ok": False, "detail": tr("This service is not configured.")}
    std = STANDARDS[p["type"]]
    if p["type"] in LOCAL_TYPES:
        return {"ok": True, "detail": tr("It works on your computer."), "models": _items(std.models(p)),
                "voices": _items(std.voices(p, language))}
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
            return {"ok": False, "detail": tr("The key is not valid.")}
        if not resp.ok and resp.status_code != 429:
            return {"ok": False, "detail": tr("It does not answer (error {0}).", resp.status_code)}
    logger.info("event=voice_setup_check_ok provider=%s", name)
    models, voices = _items(std.models(p)), _items(std.voices(p, language))
    # Preselected once the key works, so nothing is asked: the first model and the first voice it lists.
    return {"ok": True, "detail": tr("The key works.") if p["key"] else tr("It answers."), "models": models, "voices": voices,
            "recommended": {"listen": [m["id"] for m in models[:1]], "voice": [v["id"] for v in voices[:1]]}}


def _steps(choice: dict | list | None) -> list[dict]:
    """The setup's choice for one direction: one step or several in order (a local engine, then cloud services)."""
    rows = [choice] if isinstance(choice, dict) else list(choice or [])
    out, seen = [], set()
    for c in rows:
        if not isinstance(c, dict) or not c.get("provider"):
            continue
        step = {"provider": str(c["provider"]), "model": str(c.get("model") or ""), "voice": str(c.get("voice") or ""),
                "options": {}}
        if c.get("url"):                 # a program found at home, not a block yet: kept aside for ``apply``
            step["_new"] = {"url": str(c["url"]), "type": str(c.get("type") or ""), "label": str(c.get("label") or "")}
        key = (step["provider"], step["model"], step["voice"])
        if key not in seen:
            seen.add(key)
            out.append(step)
    return out


def plan(chains: dict[str, dict], listen: dict | list | None, speak: dict | list | None) -> dict[str, dict]:
    """New ``echo.chains``: the chosen steps first, in order, in ``listen`` / ``voice``; the other steps of providers
    not chosen stay after them as fallbacks. Pure function."""
    out = {name: dict(c) for name, c in (chains or DEFAULT_CHAINS).items()}
    for direction, choice in (("listen", listen), ("voice", speak)):
        chosen = _steps(choice)
        if not chosen:
            continue
        chosen = [{k: v for k, v in s.items() if k != "_new"} for s in chosen]
        names = {s["provider"] for s in chosen}
        base = out.get(direction) or DEFAULT_CHAINS[direction]
        rest = [dict(s) for s in base.get("steps") or [] if s.get("provider") not in names]
        out[direction] = {"label": base.get("label") or direction.capitalize(), "direction": direction,
                          "steps": chosen + rest}
    return out


def _add_found(blocks, put: Callable[..., Any], steps: list[dict]) -> bool:
    """Programs found at home and chosen become blocks (``openai`` with their address, or ``wyoming``)."""
    new = {s["provider"]: s["_new"] for s in steps if s.get("_new") and s["provider"] not in blocks.providers()}
    new = {n: d for n, d in new.items() if d["type"] in ("openai", "wyoming") and is_home(d["url"])}
    if not new:
        return True
    current = blocks.get(PROVIDERS_KEY, None)
    provs = {k: dict(v) for k, v in (current if isinstance(current, dict) and current else DEFAULT_PROVIDERS).items()}
    for name, d in new.items():
        provs[name] = {"type": d["type"], "label": d["label"] or name, "url": d["url"], "options": {}}
    ok = put(PROVIDERS_KEY, provs, actor="user", reason=tr("Guided setup: voice program at home"))
    logger.info("event=voice_setup_programs_added names=%s ok=%s", ",".join(new), bool(ok))
    return bool(ok)


def apply(blocks, put: Callable[..., Any], listen: dict | list | None, speak: dict | list | None) -> dict[str, Any]:
    if not _add_found(blocks, put, _steps(listen) + _steps(speak)):
        return {"ok": False, "detail": tr("The settings did not accept the voice program.")}
    chains = plan(blocks.chains(), listen, speak)
    if not put(CHAINS_KEY, chains, actor="user", reason=tr("Guided setup: voice")):
        return {"ok": False, "detail": tr("The settings did not accept the choice.")}
    logger.info("event=voice_setup_applied listen=%s speak=%s", ",".join(s["provider"] for s in _steps(listen)) or "-",
                ",".join(s["provider"] for s in _steps(speak)) or "-")
    return {"ok": True, "chains": chains}
