"""Providers, chains, uses — the blocks of Echo, same shape as Oracle's blocks (dossier §4).

- **Providers** (``echo.providers``): ``{name: {type, label, url, options}}``; the key only in env
  ``ECHO_KEY_<NAME>`` (upper-case, ``-`` → ``_``).
- **Chains** (``echo.chains``): ``{name: {label, direction, steps: [{provider, model, voice, options}]}}``; a step
  out of quota is skipped by every chain until its reset; other errors move to the next step for this call only.
- **Uses**: Echo's own + the ones callers declare in their Hub registration (``capabilities.voice_usecases``);
  Marko's overrides in ``echo.usecases`` (``{use: {chain, mode}}``).
"""
from __future__ import annotations

import logging
import os
import re
import socket
import threading
import time
from datetime import datetime
from typing import Any, Callable

import requests

from .standards import STANDARDS, EngineError
from hestia_common import failures
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_echo.blocks")

PROVIDERS_KEY = "echo.providers"
CHAINS_KEY = "echo.chains"
USECASES_KEY = "echo.usecases"
COOLDOWN_KEY = "echo.chains.cooldown"
MODE_KEY = "echo.mode"
EXTERNAL_KEY = "echo.external.provider"
EXTERNAL_MODEL_KEY = "echo.external.model"
FALLBACK_KEY = "echo.external.fallback"

DIRECTIONS = ("listen", "voice")

DEFAULT_PROVIDERS: dict[str, dict] = {
    "whisper-locale": {"type": "whisper_local", "label": "Whisper (local)", "url": "", "options": {}},
    "kokoro": {"type": "kokoro", "label": "Kokoro (local)", "url": "", "options": {}},
    "piper": {"type": "piper", "label": "Piper (local)", "url": "", "options": {}},
    "groq": {"type": "openai", "label": "Groq", "url": "https://api.groq.com/openai/v1", "options": {}},
    "openai": {"type": "openai", "label": "OpenAI", "url": "https://api.openai.com/v1", "options": {}},
    "google": {"type": "google", "label": "Google Cloud", "url": "", "options": {}},
    "elevenlabs": {"type": "elevenlabs", "label": "ElevenLabs", "url": "", "options": {}},
}


def _step(provider: str, model: str = "", voice: str = "", **options) -> dict:
    return {"provider": provider, "model": model, "voice": voice, "options": options}


DEFAULT_CHAINS: dict[str, dict] = {
    "listen": {"label": "Listening", "direction": "listen", "steps": [
        _step("whisper-locale", "small"), _step("groq", "whisper-large-v3-turbo")]},
    "listening-precise": {"label": "Precise listening", "direction": "listen", "steps": [
        _step("groq", "whisper-large-v3"), _step("whisper-locale", "medium")]},
    "voice": {"label": "Voice", "direction": "voice", "steps": [
        _step("kokoro", voice="if_sara"), _step("piper", voice="it_IT-paola-medium")]},
    "voice-natural": {"label": "Natural voice", "direction": "voice", "steps": [
        _step("kokoro", voice="if_sara"), _step("google", voice="it-IT-Neural2-A"),
        _step("piper", voice="it_IT-paola-medium")]},
}

#: The same chains on a small computer without a graphics card (a Raspberry Pi, Marko 2026-12-24): the heavy local
#: models would take its memory and answer late, so the cloud comes first (skipped without its key) and then light ones.
SMALL_CHAINS: dict[str, dict] = {
    "listen": {"label": "Listening", "direction": "listen", "steps": [
        _step("groq", "whisper-large-v3-turbo"), _step("whisper-locale", "base")]},
    "listening-precise": {"label": "Precise listening", "direction": "listen", "steps": [
        _step("groq", "whisper-large-v3"), _step("whisper-locale", "base")]},
    "voice": {"label": "Voice", "direction": "voice", "steps": [_step("piper", voice="it_IT-paola-medium")]},
    "voice-natural": {"label": "Natural voice", "direction": "voice", "steps": [
        _step("google", voice="it-IT-Neural2-A"), _step("piper", voice="it_IT-paola-medium")]},
}
SMALL_RAM_GB = 7
SILENT_SEC = 120


def is_small(hardware: dict | None) -> bool:
    hw = hardware or {}
    return 0 < float(hw.get("ram_gb") or 0) < SMALL_RAM_GB and not float(hw.get("vram_gb") or 0)


# Echo's own uses (the plugin's test box); callers declare theirs.
ECHO_USECASES = {
    "echo.test.listening": {"label": "Test · listening", "direction": "listen", "chain": "listen",
                           "help": "The microphone of the Voice page."},
    "echo.test.voice": {"label": "Test · voice", "direction": "voice", "chain": "voice",
                        "help": "The «speak» button of the Voice page."},
}


def unreachable(exc: BaseException) -> bool:
    """It did not accept the connection (off, no network, no such address): none of its models can work now."""
    from urllib3.exceptions import MaxRetryError
    return isinstance(exc, (requests.ConnectTimeout, ConnectionRefusedError, socket.gaierror)) or (
        isinstance(exc, requests.ConnectionError) and bool(exc.args) and isinstance(exc.args[0], MaxRetryError))


class ChainExhausted(RuntimeError):
    """Every step failed, is out of quota or has no key. ``said`` = why, engine by engine, in words for the owner."""

    def __init__(self, message: str, said: list[str] | None = None):
        super().__init__(message)
        self.said = " ".join([tr("No voice engine can do it now."), *dict.fromkeys(said or [])])


_STATE_WORDS = {"bad_key": lambda label: tr("{0}: the key is not valid.", label),
                "no_key": lambda label: tr("{0}: the key is missing.", label), "no_url": lambda label: tr("{0}: the address is missing.", label),
                "not_installed": lambda label: tr("{0} is not on this computer.", label), "downloading": lambda label: tr("{0} is still downloading its model.", label),
                "quota": lambda label: tr("{0}: its limit is used up for now.", label)}


def key_env(name: str) -> str:
    return "ECHO_KEY_" + re.sub(r"[^A-Z0-9]", "_", name.upper())


def env_path():
    """Echo's own ``.env`` (``Hestia-Echo/app/.env``, mounted at ``/code/app``), written by the guided setup."""
    from pathlib import Path
    return Path(__file__).resolve().parents[1] / ".env"


def reload_keys() -> list[str]:
    """Re-read the ``ECHO_KEY_*`` lines of Echo's ``.env``: a key saved by the setup works at once."""
    from hestia_common import env_keys
    return env_keys.reload(env_path(), "ECHO_KEY_")


class Blocks:
    def __init__(self, get: Callable[[str, Any], Any], registry: Callable[[], list[dict]] | None = None):
        self.get = get
        self._registry = registry or (lambda: [])
        self.limits: Any = None                  # how far each service may be used (``limits.Limits``), set by main
        self.small = False                       # a small computer (``is_small``), set by main once it is known
        self._lock = threading.Lock()
        self._exhausted: dict[tuple[str, str], float] = {}
        self._unavailable_logged: dict[tuple[str, str], str] = {}
        self._bad_keys: dict[str, str] = {}      # service → the key it refused
        self._silent: dict[str, float] = {}      # service → until when it stays behind the others
        self._seen: dict[str, str] = {}          # undeclared use → direction
        self._reg_cache: tuple[float, list[dict]] = (0.0, [])

    # ── providers ────────────────────────────────────────────────────────────
    def providers(self) -> dict[str, dict]:
        raw = self.get(PROVIDERS_KEY, None)
        raw = raw if isinstance(raw, dict) and raw else DEFAULT_PROVIDERS
        out = {}
        for name, p in raw.items():
            if not isinstance(p, dict) or str(p.get("type") or "") not in STANDARDS:
                continue
            out[str(name)] = {"name": str(name), "type": str(p["type"]), "label": str(p.get("label") or name),
                              "url": str(p.get("url") or ""), "options": dict(p.get("options") or {}),
                              "key": os.getenv(key_env(str(name)), "").strip()}
        return out

    def provider_state(self, provider: dict) -> str:
        state = STANDARDS[provider["type"]].state(provider)
        refused = state == "ready" and provider.get("key") and self._bad_keys.get(provider.get("name") or "") == provider["key"]
        return "bad_key" if refused else state

    # ── chains ───────────────────────────────────────────────────────────────
    def chains(self) -> dict[str, dict]:
        raw = self.get(CHAINS_KEY, None)
        raw = raw if isinstance(raw, dict) and raw else DEFAULT_CHAINS
        if self.small and raw == DEFAULT_CHAINS:          # never changed by the owner
            raw = SMALL_CHAINS
        out = {}
        for name, c in raw.items():
            if not isinstance(c, dict) or c.get("direction") not in DIRECTIONS:
                continue
            steps = [{"provider": str(s.get("provider")), "model": str(s.get("model") or ""),
                      "voice": str(s.get("voice") or ""), "options": dict(s.get("options") or {}),
                      **({"label": str(s["label"])} if s.get("label") else {})}
                     for s in c.get("steps") or [] if isinstance(s, dict) and s.get("provider")]
            out[str(name)] = {"label": str(c.get("label") or name), "direction": c["direction"], "steps": steps,
                              **{k: True for k in ("set", "auto") if c.get(k)}}
        return out

    # ── the owner's limits (they belong to the service, not to a model) ──
    def has_limits(self, provider: dict) -> bool:
        return bool(self.limits is not None and self.limits.has(provider))

    def own_limit(self, provider: dict, step: dict, direction: str) -> float:
        """When the service is back after the limit the owner set on it (0 = it can be used)."""
        return self.limits.reached(provider, step["model"] or step["voice"], direction) if self.limits is not None else 0.0

    def limits_of(self, name: str) -> dict:
        """The limits of a service: its models in the chains, and what it is used for."""
        p = self.providers().get(name)
        if p is None or self.limits is None:
            return {}
        models, uses = [], set()
        for c in self.chains().values():
            for s in c["steps"]:
                if s["provider"] == name:
                    uses.add(c["direction"])
                    models.append(s["model"] or s["voice"])
        return self.limits.view(p, list(dict.fromkeys(models)), uses or set(STANDARDS[p["type"]].directions))

    # ── a service that cannot be reached: behind the others for two minutes, all its models together ──
    def note_silent(self, name: str) -> None:
        self._silent[name] = time.monotonic() + SILENT_SEC

    def note_answered(self, name: str) -> None:
        self._silent.pop(name, None)
        self._bad_keys.pop(name, None)

    def note_key(self, name: str, good: bool) -> None:
        """What the service said of its key: a refused one is not tried again until another is given or it answers."""
        if good:
            self._bad_keys.pop(name, None)
        else:
            self._bad_keys[name] = (self.providers().get(name) or {}).get("key") or ""

    def silent(self, name: str) -> bool:
        return self._silent.get(name, 0.0) > time.monotonic()

    # ── quota state (memory: a restart costs at most one extra 429 per pair) ──
    def mark_exhausted(self, provider: str, model: str, exc: BaseException) -> None:
        retry = getattr(exc, "retry_after", None)
        until = time.time() + (retry if retry else 60 * float(self.get(COOLDOWN_KEY, 60) or 60))
        with self._lock:
            self._exhausted[(provider, model)] = until
        logger.warning("[🔄] event=voice_chain_step_exhausted provider=%s model=%s until=%s", provider, model,
                       datetime.fromtimestamp(until).isoformat(timespec="minutes"))

    def exhausted_until(self, provider: str, model: str) -> float:
        with self._lock:
            until = self._exhausted.get((provider, model), 0.0)
            if until and until <= time.time():
                self._exhausted.pop((provider, model), None)
                return 0.0
            return until

    def exhausted_for(self, provider: str) -> dict[str, str]:
        now = time.time()
        with self._lock:
            return {m: datetime.fromtimestamp(t).isoformat(timespec="minutes")
                    for (p, m), t in self._exhausted.items() if p == provider and t > now}

    def clear_exhausted(self, provider: str = "") -> None:
        with self._lock:
            for k in [k for k in self._exhausted if not provider or k[0] == provider]:
                del self._exhausted[k]

    # ── uses ─────────────────────────────────────────────────────────────────
    def _registry_usecases(self) -> list[dict]:
        at, rows = self._reg_cache
        if time.time() - at < 60:
            return rows
        try:
            found = []
            for svc in self._registry():
                module = str(svc.get("service_name") or svc.get("name") or "").strip().lower()
                for item in ((svc.get("capabilities") or {}).get("voice_usecases") or []):
                    if isinstance(item, dict) and item.get("id") and item.get("direction") in DIRECTIONS:
                        found.append({"id": str(item["id"]).lower(), "module": module,
                                      "label": str(item.get("label") or item["id"]), "direction": item["direction"],
                                      "chain": str(item.get("chain") or item["direction"]),
                                      "mode": str(item.get("mode") or "follow"), "help": str(item.get("help") or "")})
            self._reg_cache = (time.time(), found)
            return found
        except Exception as exc:
            logger.debug("event=voice_usecases_registry_failed error=%s", exc)
            self._reg_cache = (time.time() - 50, rows)
            return rows

    def declared_usecases(self) -> dict[str, dict]:
        out = {uc: {"id": uc, "module": "echo", "mode": "follow", **d} for uc, d in ECHO_USECASES.items()}
        for row in self._registry_usecases():
            out.setdefault(row["id"], row)
        with self._lock:
            seen = dict(self._seen)
        for uc, direction in seen.items():
            out.setdefault(uc, {"id": uc, "module": uc.split(".", 1)[0], "label": uc, "direction": direction,
                                "chain": direction, "mode": "follow", "undeclared": True,
                                "help": tr("Not declared: uses the default chain of the direction.")})
        return out

    def describe_usecases(self) -> list[dict]:
        overrides = self.get(USECASES_KEY, None)
        overrides = overrides if isinstance(overrides, dict) else {}
        rows = []
        for uc, d in sorted(self.declared_usecases().items()):
            o = overrides.get(uc) if isinstance(overrides.get(uc), dict) else {}
            rows.append({**d, "suggested_chain": d["chain"], "chain": o.get("chain") or d["chain"],
                         "mode": o.get("mode") or d.get("mode") or "follow", "overridden": bool(o)})
        return rows

    def usecase_config(self, uc: str, direction: str) -> dict:
        uc = (uc or f"echo.test.{direction}").strip().lower()
        decl = self.declared_usecases().get(uc)
        if decl is None:
            with self._lock:
                self._seen[uc] = direction
            decl = {"chain": direction, "mode": "follow"}
        overrides = self.get(USECASES_KEY, None)
        o = (overrides or {}).get(uc) if isinstance(overrides, dict) else None
        o = o if isinstance(o, dict) else {}
        chains = self.chains()
        chain = str(o.get("chain") or decl.get("chain") or direction)
        if chain not in chains or chains[chain]["direction"] != direction:
            chain = direction if direction in chains else next(
                (n for n, c in chains.items() if c["direction"] == direction), "")
        mode = str(o.get("mode") or decl.get("mode") or "follow")
        if mode == "follow":              # a list the owner wrote on the page decides by itself who answers
            own = (chains.get(chain) or {}).get("set") and not chains[chain].get("auto")
            mode = "internal" if own else str(self.get(MODE_KEY, "internal") or "internal")
        return {"id": uc, "chain": chain, "mode": mode}

    # ── running ──────────────────────────────────────────────────────────────
    def external_step(self, direction: str) -> tuple[dict, dict] | None:
        """``(provider, step)`` of the external engine for ``external`` (None = not usable for this direction)."""
        name = str(self.get(EXTERNAL_KEY, "") or "")
        p = self.providers().get(name)
        if not p or direction not in STANDARDS[p["type"]].directions or self.provider_state(p) != "ready":
            return None
        model = str(self.get(EXTERNAL_MODEL_KEY, "") or "")
        return p, {"provider": name, "model": model if direction == "listen" else "",
                   "voice": model if direction == "voice" else "", "options": {}}

    def home_step(self, uc: str) -> tuple[dict, dict] | None:
        """The first engine of this computer in the listening list of *uc*, when it is ready: it may be asked at every
        word, a cloud service has a few requests a day."""
        chain = self.chains().get(self.usecase_config(uc, "listen")["chain"]) or {"steps": []}
        provs = self.providers()
        return next(((p, s) for s in chain["steps"] if (p := provs.get(s["provider"])) is not None
                     and STANDARDS[p["type"]].wants_pcm and "listen" in STANDARDS[p["type"]].directions
                     and self.provider_state(p) == "ready"), None)

    def run(self, uc: str, direction: str, call: Callable[[dict, dict], Any]) -> tuple[Any, dict]:
        """Run ``call(provider, step)`` on the use's chain (or the external engine). Returns ``(result, info)``
        with ``info = {use_case, chain, mode, step, provider, model, voice, fallback}``."""
        cfg = self.usecase_config(uc, direction)
        errors: list[str] = []
        said: list[str] = []
        if cfg["mode"] == "external":
            ext = self.external_step(direction)
            if ext is not None:
                p, s = ext
                try:
                    if self.own_limit(p, s, direction):
                        raise EngineError(tr("at the limit you set"))
                    return call(p, s), {"use_case": cfg["id"], "chain": "", "mode": "external", "step": 0,
                                        "provider": p["name"], "model": s["model"], "voice": s["voice"],
                                        "fallback": False}
                except Exception as exc:
                    errors.append(f"{p['name']}: {exc}")
                    said.append(failures.why(exc, p["label"]).text)
                    logger.warning("[🔄] event=voice_external_failed provider=%s error=%s", p["name"], str(exc)[:200])
            else:
                errors.append(tr("external engine not ready"))
            if str(self.get(FALLBACK_KEY, "internal") or "internal") != "internal":
                raise ChainExhausted("; ".join(errors), said)
        chain = self.chains().get(cfg["chain"])
        if not chain:
            raise ChainExhausted(tr("no {0} chain", direction))
        provs = self.providers()
        for i, s in sorted(enumerate(chain["steps"]), key=lambda x: self.silent(x[1]["provider"])):
            p = provs.get(s["provider"])
            what = s["model"] or s["voice"]
            reason = (tr("missing provider") if p is None else
                      tr("wrong direction") if direction not in STANDARDS[p["type"]].directions else
                      self.provider_state(p) if self.provider_state(p) != "ready" else
                      "quota" if self.exhausted_until(s["provider"], what) else
                      tr("at the limit you set") if self.own_limit(p, s, direction) else "")
            if reason:
                self._log_unavailable(s["provider"], what, reason)
                errors.append(f"{s['provider']}: {reason}")
                if reason in _STATE_WORDS and p:
                    said.append(_STATE_WORDS[reason](p["label"]))
                continue
            try:
                result = call(p, s)
            except Exception as exc:
                if isinstance(exc, EngineError) and exc.status_code == 429:
                    self.mark_exhausted(s["provider"], what, exc)
                elif isinstance(exc, EngineError) and exc.status_code == 401:
                    self.note_key(s["provider"], False)
                elif unreachable(exc):
                    self.note_silent(s["provider"])
                logger.warning("[🔄] event=voice_step_failed use_case=%s chain=%s step=%d provider=%s error=%s",
                               cfg["id"], cfg["chain"], i, s["provider"], str(exc)[:200])
                errors.append(f"{s['provider']}: {str(exc)[:120]}")
                said.append(failures.why(exc, p["label"]).text)
                continue
            self.note_answered(s["provider"])
            return result, {"use_case": cfg["id"], "chain": cfg["chain"], "mode": "internal", "step": i,
                            "provider": s["provider"], "model": s["model"], "voice": s["voice"],
                            "fallback": i > 0 or cfg["mode"] == "external"}
        logger.error("event=voice_chain_exhausted use_case=%s chain=%s errors=%s", cfg["id"], cfg["chain"], errors)
        raise ChainExhausted("; ".join(errors) or tr("empty chain"), said)

    def _log_unavailable(self, provider: str, model: str, reason: str) -> None:
        key = (provider, model)
        if self._unavailable_logged.get(key) != reason:
            self._unavailable_logged[key] = reason
            logger.info("event=voice_chain_step_unavailable provider=%s model=%s reason=%s", provider, model, reason)
