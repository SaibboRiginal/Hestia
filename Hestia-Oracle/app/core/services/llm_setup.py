"""Guided setup of the brain (docs/work/2026-10-30-one-click-setup §4.2 «Brain»).

What the setup screen needs from Oracle, and only from Oracle (it owns the providers):
- ``runtimes(vram_gb, hosts)``: the programs that run models at home (Ollama, Strata, LM Studio, Jan, llama.cpp, vLLM), on
  this computer and on the other computers of the home network the user names (e.g. Hestia on a Raspberry, the
  models on the PC with the video card), found by asking their usual port, each with the models it really has and a warning on those bigger than the video
  card. Hestia keeps no model list of its own for them: the program knows;
- ``CATALOG``: a few suggested models per hardware tier, shown only when nothing is installed (Ollama downloads them);
- ``recommend(vram_gb, ram_gb)``: the tier for this PC and its advised model;
- ``test(provider, model)``: one tiny real call with a model the provider really lists, answer in plain words;
- ``summary(chains)``: who answers the owner, in one sentence (the lists themselves: ``model_choice``, ``model_start``);
- ``pull`` / ``pulls``: Ollama downloads in the background with progress (``/api/pull`` stream), so the screen can
  show them while the user answers the next questions.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from hestia_common import failures
from hestia_common.i18n import t as tr  # fixed texts in the owner's language
from core.services.llm_providers import STRATA_PORTS

logger = logging.getLogger("hestia_oracle.llm_setup")

# Tier → models. Sizes are the download size in GB (what the user waits for), "good" is one short line.
CATALOG: list[dict[str, Any]] = [
    {"tier": "cpu", "label": "Without a graphics card", "max_vram": 5.9, "chat": [
        {"model": "gemma4:e4b", "size_gb": 6.6, "good": "Light, answers everyday things well."}]},
    {"tier": "8gb", "label": "Graphics card with 6–11 GB", "max_vram": 11.9, "chat": [
        {"model": "qwen3:8b", "size_gb": 5.2, "good": "Good balance between speed and reasoning."},
        {"model": "gemma4:e4b", "size_gb": 6.6, "good": "Lighter and faster."}]},
    {"tier": "16gb", "label": "Graphics card with 12 GB or more", "max_vram": 999, "chat": [
        {"model": "qwen3:14b", "size_gb": 9.3, "good": "Reasons better, great for tools."},
        {"model": "qwen3:8b", "size_gb": 5.2, "good": "Faster, a bit less accurate."}]},
]


def recommend(vram_gb: float = 0, ram_gb: float = 0) -> dict[str, Any]:
    """The tier of this computer and its advised model ('' when its memory cannot hold it, e.g. a 4 GB Raspberry Pi:
    the cloud answers there)."""
    from core.services.model_library import fit
    vram = float(vram_gb or 0)
    tier = next(t for t in CATALOG if vram <= t["max_vram"])
    first = tier["chat"][0]
    model = "" if fit(first["size_gb"], {"ram_gb": ram_gb, "vram_gb": vram}) == "heavy" else first["model"]
    return {"tier": tier["tier"], "model": model}


def local_models(vram_gb: float = 0) -> list[dict[str, Any]]:
    """Every chat model already in Ollama (embedding models left out), biggest first, each with ``fits``: False when
    the file is bigger than the video card (it still runs, slower, partly on the CPU). Ollama knows the models; the
    curated ``CATALOG`` is only a suggestion when Ollama has none."""
    import requests
    from core.services import llm_providers
    if not llm_providers.get("ollama"):
        return []
    return _ollama_models(llm_providers.url("ollama"), vram_gb) or []


def _ollama_models(base: str, vram_gb: float = 0, timeout: float = 5) -> list[dict[str, Any]] | None:
    """The chat models of the Ollama at ``base`` (None when nothing answers there)."""
    import requests
    try:
        resp = requests.get(f"{base.rstrip('/')}/api/tags", timeout=timeout)
        resp.raise_for_status()
        rows = (resp.json() or {}).get("models", [])
    except Exception as exc:
        logger.info("[🔄] event=llm_setup_local_models_failed base=%s error=%s", base, str(exc)[:160])
        return None
    vram = float(vram_gb or 0)
    out = []
    for m in rows:
        name = m.get("name") or m.get("model") or ""
        details = m.get("details") or {}
        family = " ".join([str(details.get("family") or "")] + [str(f) for f in details.get("families") or []]).lower()
        if not name or _is_embedding(name, family) or _only_embeds(base, m):
            continue
        size_gb = round(float(m.get("size") or 0) / 1e9, 1)
        out.append({"model": name, "size_gb": size_gb, "params": details.get("parameter_size") or "",
                    "quant": details.get("quantization_level") or "",
                    # ~10% over the file for the context; unknown card → no warning
                    "fits": not vram or size_gb * 1.1 <= vram})
    return sorted(out, key=lambda r: (not r["fits"], -r["size_gb"]))


def _ollama_embed(base: str) -> list[str]:
    import requests
    try:
        rows = requests.get(f"{base.rstrip('/')}/api/tags", timeout=3).json().get("models", [])
    except Exception:
        return []
    return [str(m.get("name")) for m in rows if m.get("name") and (
        _is_embedding(str(m.get("name")), str((m.get("details") or {}).get("family") or "")) or _only_embeds(base, m))]


def _only_embeds(base: str, row: dict) -> bool:
    """A memory model by what Ollama itself says (a name such as ``hf.co/x/e5-small`` does not tell)."""
    from core.services import llm_providers
    caps = llm_providers.ollama_caps(base, str(row.get("name") or ""), str(row.get("digest") or ""))
    return bool(caps) and "embedding" in caps


# Programs that serve models on the user's PC with the OpenAI-compatible API (``/v1/models``), on their usual port.
# Probed on the same host as Ollama (``host.docker.internal`` from the containers). Name = the provider block it becomes.
# Strata first: its app has a port of its own; started from the terminal it takes the port of llama.cpp (``_is_strata``).
RUNTIMES: list[dict[str, Any]] = [
    *[{"name": "strata", "label": "Strata", "port": port, "site": "https://github.com/Niko1221/Strata"}
      for port in (*STRATA_PORTS, 8080)],
    {"name": "lmstudio", "label": "LM Studio", "port": 1234, "site": "https://lmstudio.ai"},
    {"name": "jan", "label": "Jan", "port": 1337, "site": "https://jan.ai"},
    {"name": "llamacpp-pc", "label": "llama.cpp", "port": 8080, "site": "https://github.com/ggml-org/llama.cpp"},
    {"name": "vllm", "label": "vLLM", "port": 8000, "site": "https://docs.vllm.ai"},
]
OLLAMA_SITE = "https://ollama.com/download"


def _is_embedding(name: str, family: str = "") -> bool:
    from core.services import llm_providers   # one rule for every picker (llm_providers.is_embedding_name)
    return llm_providers.is_embedding_name(name, family)


def _host() -> str:
    """Where the PC's own programs answer, seen from Oracle: the host of the infrastructure Ollama address."""
    from urllib.parse import urlsplit
    from core.services import llm_providers
    return urlsplit(llm_providers.ollama_host()).hostname or "localhost"


LOCKED = "locked"      # it answers, but wants a key first


def _probe_openai(base: str) -> list[str] | str | None:
    """Model ids of an OpenAI-compatible server, ``LOCKED`` when it wants a key, or None when nothing answers there
    (short timeout: most are off)."""
    import requests
    from core.services import llm_providers
    name = next((n for n in llm_providers.providers() if llm_providers.url(n).rstrip("/") == base.rstrip("/")), "")
    try:
        resp = requests.get(f"{base}/models", headers=llm_providers.auth_headers(name) if name else {}, timeout=1.5)
        if resp.status_code in (401, 403):
            return LOCKED
        if not resp.ok:
            return None
        data = (resp.json() or {}).get("data")
        if not isinstance(data, list):
            return None
        return [str(m.get("id")) for m in data if isinstance(m, dict) and m.get("id")]
    except Exception:
        return None


def _is_strata(base: str) -> bool:
    """Who answers on the port that Strata's server and llama.cpp share: only Strata's ``/health`` tells its context."""
    import requests
    try:
        return "max_context" in (requests.get(f"{base.removesuffix('/v1')}/health", timeout=1.5).json() or {})
    except Exception:
        return False


HOST_RE = re.compile(r"[A-Za-z0-9.-]{1,120}")


def home_hosts(hosts: str | list[str] | None) -> list[str]:
    """The other computers of the home network to look on (names or addresses, at most 4), checked."""
    raw = hosts.split(",") if isinstance(hosts, str) else list(hosts or [])
    out: list[str] = []
    for h in raw:
        h = str(h).strip().removeprefix("http://").removeprefix("https://").split("/")[0].split(":")[0]
        if h and HOST_RE.fullmatch(h) and h != _host() and h not in out:
            out.append(h)
    return out[:4]


def _slug(host: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", host.lower()).strip("-")


def runtimes(vram_gb: float = 0, hosts: str | list[str] | None = None) -> list[dict[str, Any]]:
    """Every program for local models: on this computer Ollama first, then the OpenAI-compatible ones of
    ``RUNTIMES``; then the same programs on each other computer of ``hosts``. Each row: ``{name, label, type, url,
    host, site, found, locked, configured, models: [{model, size_gb, params, quant, fits}], embed: [model]}`` (``host`` empty
    = this computer; ``locked`` = it wants its key before showing the models). A program already configured as a
    block (same address) keeps its block name; one on another computer is named ``<program>-<address>``."""
    from concurrent.futures import ThreadPoolExecutor
    from core.services import llm_providers
    # Taken off the services it is looked for all the same: what was removed can be connected again.
    ollama = {"name": "ollama", "label": "Ollama", "type": "ollama", "host": "", "url": llm_providers.url("ollama"),
              "site": OLLAMA_SITE, "configured": "ollama" in llm_providers.providers(), "found": False,
              "models": [], "embed": [], "locked": False}
    if _ollama_up():
        ollama["found"] = True
        ollama["models"] = local_models(vram_gb)
        ollama["embed"] = _ollama_embed(llm_providers.url("ollama"))
    blocks = {llm_providers.url(n).rstrip("/"): n for n in llm_providers.providers()
              if llm_providers.type_of(n) in ("openai", "ollama")}
    probes: list[tuple[dict, str, str]] = [(spec, _host(), f"http://{_host()}:{spec['port']}/v1") for spec in RUNTIMES]
    others = home_hosts(hosts)
    for host in others:
        probes.append(({"name": "ollama", "label": "Ollama", "port": 11434, "site": OLLAMA_SITE}, host, f"http://{host}:11434"))
        probes += [(spec, host, f"http://{host}:{spec['port']}/v1") for spec in RUNTIMES]

    def ask(probe):
        spec, host, base = probe
        if spec["name"] == "ollama":
            return _ollama_models(base, vram_gb, timeout=1.5), _ollama_embed(base)
        ids = _probe_openai(base)
        if ids is not None and spec["port"] == 8080 and _is_strata(base) != (spec["name"] == "strata"):
            ids = None
        if ids == LOCKED:
            return LOCKED, []
        return ([{"model": m, "size_gb": 0, "params": "", "quant": "", "fits": True} for m in ids if not _is_embedding(m)]
                if ids is not None else None), [m for m in ids or [] if _is_embedding(m)]
    with ThreadPoolExecutor(max_workers=min(16, len(probes))) as pool:
        answers = list(pool.map(ask, probes))
    rows = [ollama]
    known: dict[tuple[str, str], dict] = {}
    for (spec, host, base), (models, embed) in zip(probes, answers):
        remote, locked = host != _host(), models == LOCKED
        if remote and models is None:
            continue                       # another computer: only what answers there
        same = known.get((spec["name"], host))
        if same and (models is None or same["found"]):
            continue                       # one program with more than one port is one row: the port that answers
        own = f"{spec['name']}-{_slug(host)}" if remote else spec["name"]
        row = {"name": blocks.get(base.rstrip("/"), own), "label": f"{spec['label']} · {host}" if remote else spec["label"],
               "type": "ollama" if spec["name"] == "ollama" else "openai", "url": base, "host": host if remote else "",
               "site": spec["site"], "configured": base.rstrip("/") in blocks, "found": models is not None,
               "locked": locked,
               # an OpenAI-compatible program does not say the size: no warning rather than a wrong one
               "models": [] if locked else models or [], "embed": embed}
        if same:
            rows[rows.index(same)] = row
        else:
            rows.append(row)
        known[(spec["name"], host)] = row
    return rows


def _ollama_up() -> bool:
    import requests
    from core.services import llm_providers
    try:
        return requests.get(f"{llm_providers.url('ollama')}/api/version", timeout=3).ok
    except Exception:
        return False


# ── Test ────────────────────────────────────────────────────────────────────

def _pick_model(provider: str, wanted: str, listed: list[str]) -> str:
    """The model to try: the one asked if the provider lists it (or lists nothing), else Hestia's default for it if
    listed, else the provider's first chat model. So a retired name never blocks the «Test»."""
    chat = [m for m in listed if not _is_embedding(m)]
    if wanted and (not listed or wanted in listed):
        return wanted
    default = _default_model(provider)
    if default and (not listed or default in listed):
        return default
    from core.services import llm_providers
    preferred = ([m for m in chat if "flash-lite" in m] or [m for m in chat if "flash" in m]
                 if llm_providers.type_of(provider) == "gemini" else [])
    return (preferred or chat or [wanted or default])[0]


def _list_checked(provider: str) -> tuple[list[str] | None, str]:
    """The provider's model list read with its key, without generating anything (zero tokens). Returns
    ``(models, "")`` when the service answered, ``(None, reason)`` when the key is wrong or it does not answer, and
    ``(None, "")`` when this kind of service has no list to read (then a tiny call is the only check)."""
    import requests
    from core.services import llm_providers
    ptype = llm_providers.type_of(provider)
    key = llm_providers.api_key(provider)
    base = llm_providers.url(provider).rstrip("/")
    label, local = llm_providers.label(provider), llm_providers.is_local(provider)
    try:
        if ptype == "gemini":
            resp = requests.get(f"{base}/v1beta/models", params={"pageSize": 1000},
                                headers={"x-goog-api-key": key or ""}, timeout=10)
            ids = lambda data: [str(m.get("name") or "").removeprefix("models/") for m in data.get("models") or []
                                if {"generateContent", "embedContent"} & set(m.get("supportedGenerationMethods") or [])]
        elif ptype in ("openai", "llamacpp"):
            resp = requests.get(f"{base}/models", headers={"Authorization": f"Bearer {key}"} if key else {}, timeout=10)
            ids = lambda data: [str(m.get("id")) for m in data.get("data") or [] if m.get("id")]
        elif ptype == "anthropic":
            resp = requests.get(f"{base or 'https://api.anthropic.com'}/v1/models", timeout=10,
                                headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
            ids = lambda data: [str(m.get("id")) for m in data.get("data") or [] if m.get("id")]
        elif ptype == "ollama":
            resp = requests.get(f"{base}/api/tags", timeout=10)
            ids = lambda data: [str(m.get("name")) for m in data.get("models") or [] if m.get("name")]
        else:
            return None, ""
    except Exception as exc:
        logger.info("[🔄] event=llm_setup_list_failed provider=%s error=%s", provider, str(exc)[:160])
        return None, failures.why(exc, label, local=local).text
    llm_providers.note_key(provider, resp.status_code not in (400, 401, 403))
    if resp.status_code in (400, 401, 403):
        return None, tr("The key is not valid.") if key else tr("The key is missing.")
    if resp.status_code == 429:
        return [], ""
    if not resp.ok:
        return None, failures.of_answer(resp.status_code, what=label, local=local).text
    try:
        return [m for m in ids(resp.json() or {}) if m], ""
    except ValueError:
        return None, tr("Invalid answer from the service.")


def test(provider: str, model: str = "") -> dict[str, Any]:
    """«Test» without spending tokens: reading the model list with the key proves the key works and gives the models
    for the picker. Returns ``{ok, detail, model, models}`` in words a person understands; ``model`` = the one to
    preselect (the one asked, else Hestia's default, else the cheapest-looking listed). Only a service with no list
    to read gets one tiny real call."""
    from core.services import llm_providers, model_choice
    if not llm_providers.get(provider):
        return {"ok": False, "detail": tr("This service is not configured.")}
    llm_providers.forget_installed()        # turned on a moment ago: asked now, not remembered
    ok, why = llm_providers.available(provider)
    if not ok:
        return {"ok": False, "detail": model_choice.why_not(provider, why)}
    listed, error = _list_checked(provider)
    if error:
        return {"ok": False, "detail": error, "models": []}
    # only chat models for «Models» (no speech, pictures, live audio); the embedding ones go to «Memory»
    models = None if listed is None else [m for m in listed if is_chat(m)]
    embed = [m for m in listed or [] if _is_embedding(m)]
    if models is not None:
        if llm_providers.type_of(provider) == "ollama" and not models:
            return {"ok": True, "empty": True, "model": "", "models": [], "embed": embed,
                    "detail": tr("It answers. It has no model to chat with yet: download one.")}
        if not models:
            return {"ok": True, "detail": tr("The key works (today's quota might be used up)."),
                    "model": model or _default_model(provider), "models": []}
        chosen = _pick_model(provider, model, models)
        logger.info("event=llm_setup_test_ok provider=%s models=%s via=list", provider, len(models))
        return {"ok": True, "detail": tr("It answers: {0} models.", len(models)) if llm_providers.is_local(provider)
                else tr("The key works: {0} models available.", len(models)), "model": chosen,
                "models": models, "recommended": recommended(provider, models), "embed": embed}
    # the subscription: its lightest model, by the short name its program always knows
    light = "haiku" if llm_providers.type_of(provider) == "claude_cli" else ""
    return _tiny_call(provider, model or light or _default_model(provider))


def is_chat(name: str) -> bool:
    """A model to chat with: not an embedding one, not speech/pictures/live audio (the «Models» step lists only these)."""
    from core.services import llm_providers
    return llm_providers.is_chat_name(name)


def recommended(provider: str, listed: list[str], limit: int = 2) -> list[str]:
    """The models preselected for a service once its key works, in order (the first answers, the next ones take over
    when it fails or its quota ends): Hestia's default models that the service still lists, then the cheapest-looking
    chat models it lists. The user may change them; nothing is asked when the key is right."""
    from core.services import llm_chains, llm_providers
    chat = [m for m in listed if is_chat(m)]
    out: list[str] = []
    for chain in llm_chains.DEFAULT_CHAINS.values():
        for step in chain["steps"]:
            if step["provider"] == provider and step["model"] in chat and step["model"] not in out:
                out.append(step["model"])
    if llm_providers.type_of(provider) == "gemini":
        stable = [m for m in chat if "preview" not in m and "exp" not in m]
        for word in ("flash-lite", "flash"):
            out += [m for m in stable if word in m and m not in out][:1]
    out += [m for m in chat if m not in out]
    return out[:limit]


def when_words(until: float) -> str:
    """«at 16:20», with the day when it is not today."""
    at = datetime.fromtimestamp(until)
    return tr("at {0}", f"{at:%H:%M}") if at.date() == datetime.now().date() else tr("on {0} at {1}", f"{at.day}/{at.month}", f"{at:%H:%M}")


TRY_SEC = 90


def _tiny_call(provider: str, model: str) -> dict[str, Any]:
    """One tiny real call («ok»), for services whose model list cannot be read."""
    from agents.universal_agent import UniversalAgent
    from core.services import llm_chains, llm_providers
    if not model:
        return {"ok": False, "detail": tr("No model to try."), "models": []}
    started = time.monotonic()
    try:
        agent = UniversalAgent(role_prompt="", provider=provider, model_name=model, thinking=False, label="oracle.setup")
        if isinstance(getattr(getattr(agent, "_impl", None), "config", None), dict):
            agent._impl.config["timeout_sec"] = TRY_SEC         # somebody is looking at the page: never the minutes of a real answer
        answer = agent.ask("Reply only with: ok")
    except Exception as exc:
        text = str(exc)
        if llm_chains.is_quota_error(exc):       # it knows who we are: the access is good, only not now
            llm_providers.note_key(provider, True)
            until = llm_chains.mark_exhausted(provider, model, exc)
            return {"ok": True, "limited": True, "model": model, "models": [], "detail": tr(
                "The access works. Its limit is used up now: it answers again {0}.", when_words(until))}
        logger.info("[🔄] event=llm_setup_test_failed provider=%s model=%s error=%s", provider, model, text[:200])
        found = failures.why(exc, llm_providers.label(provider), local=llm_providers.is_local(provider))
        if found.problem == "key":
            llm_providers.note_key(provider, False)
        detail = {"key": tr("The key is not valid."),
                  "missing": tr("{0} does not have the model {1}: choose another one.", llm_providers.label(provider), model)}
        return {"ok": False, "detail": detail.get(found.problem, found.text), "models": []}
    llm_providers.note_key(provider, True)
    ms = int((time.monotonic() - started) * 1000)
    logger.info("event=llm_setup_test_ok provider=%s model=%s ms=%s via=call", provider, model, ms)
    return {"ok": bool(str(answer or "").strip()), "detail": tr("It works ({0}, {1:.1f} s).", model, ms / 1000), "model": model,
            "models": []}


def _default_model(provider: str) -> str:
    from core.services import llm_chains
    for chain in llm_chains.DEFAULT_CHAINS.values():
        for step in chain["steps"]:
            if step["provider"] == provider:
                return step["model"]
    from core.services import llm_providers
    models = [m for m in llm_providers.list_models(provider) if not _is_embedding(m)]
    return models[0] if models else ""


# ── What was chosen, in words ────────────────────────────────────────────────

def summary(chains: dict[str, dict]) -> str:
    """One sentence: who answers first, and who if not («X answers you on your computer; if it is not there, Y.»)."""
    from core.services import llm_providers
    from core.services.model_names import model_label
    steps = (chains.get("chat") or chains.get("fast") or {}).get("steps") or []
    if not steps:
        return tr("No model chosen.")

    def say(step: dict) -> str:
        where = tr("on your computer") if llm_providers.is_local(step["provider"]) else tr("in the cloud")
        return f"{model_label(step['provider'], step['model'])} {where}"
    text = tr("{0} answers you", say(steps[0]))
    if len(steps) > 1:
        text += tr("; if missing, {0}", say(steps[1]))
    return text + "."


def machine() -> dict[str, Any]:
    """Where the local models run now: ``{address, label}`` (empty address = this machine)."""
    from urllib.parse import urlsplit
    from core.services import llm_providers, oracle_settings
    current = oracle_settings.settings.get(oracle_settings.PROVIDERS_KEY)
    provs = current if isinstance(current, dict) and current else llm_providers.DEFAULT_PROVIDERS
    entry = provs.get("ollama") or {}
    return {"address": urlsplit(str(entry.get("url") or "")).hostname or "", "label": entry.get("label") or ""}


def use_machine(address: str, name: str = "") -> dict[str, Any]:
    """«Use its graphics card» on the Machines page: the local provider ``ollama`` points at a satellite's Ollama
    (``http://<address>:11434``); empty address = back to this machine's own (infrastructure env)."""
    import re
    from core.services import llm_providers, oracle_settings
    address = str(address or "").strip()
    if address and not re.fullmatch(r"[A-Za-z0-9.-]{1,120}", address):
        return {"ok": False, "detail": tr("Invalid address.")}
    current = oracle_settings.settings.get(oracle_settings.PROVIDERS_KEY)
    provs = {k: dict(v) for k, v in (current if isinstance(current, dict) and current
                                     else llm_providers.DEFAULT_PROVIDERS).items()}
    entry = provs.get("ollama") or {"type": "ollama", "label": tr("Ollama (local)"), "url": ""}
    entry["url"] = f"http://{address}:11434" if address else ""
    entry["label"] = f"Ollama ({name or address})" if address else tr("Ollama (local)")
    provs["ollama"] = entry
    if not oracle_settings.settings.put(oracle_settings.PROVIDERS_KEY, provs, actor="user",
                                        reason=tr("Machines: local models on {0}", name or address or tr("this machine"))):
        return {"ok": False, "detail": tr("The settings did not accept the choice.")}
    logger.info("event=llm_setup_machine address=%s", address or "local")
    return {"ok": True, "detail": tr("Local models now run on {0}.", name or address) if address
            else tr("Local models are back on this machine.")}


# ── Model downloads (Ollama) — hestia_common.downloads, page «Download» ──────────────

_downloads = None
_dlock = threading.Lock()


def downloads():
    """Oracle's download manager (source ``ollama``): jobs in ``data/downloads.json``, notices through Hermes."""
    global _downloads
    with _dlock:
        if _downloads is None:
            from hestia_common.downloads import Downloads
            from hestia_common.module_kit import Hub
            hub = Hub(os.getenv("HUB_API_URL", "http://hestia_hub:19001/api"))
            _downloads = Downloads("oracle", state_path=Path(os.getenv("ORACLE_DATA_DIR", "data")) / "downloads.json",
                                   hub=hub, page="brain")
            _downloads.source("ollama", _run_pull, remove=_remove_model)
        return _downloads


def pulls() -> list[dict[str, Any]]:
    return [j for j in downloads().list() if j["source"] == "ollama"]


def _own_base(provider: str = "ollama", url: str = "") -> str:
    """The address of the Ollama a model goes to: a provider block of type ``ollama``, or one found on another
    computer of the house that is not a block yet (``url`` from ``runtimes``). '' when it is neither."""
    from core.services import llm_providers
    provider = provider or "ollama"
    if llm_providers.get(provider):
        return llm_providers.url(provider).rstrip("/") if llm_providers.type_of(provider) == "ollama" else ""
    parts = urlsplit(str(url or ""))
    try:
        port = parts.port
    except ValueError:
        return ""
    if parts.scheme == "http" and port == 11434 and HOST_RE.fullmatch(parts.hostname or "") and home_hosts([parts.hostname or ""]):
        return f"http://{parts.hostname}:11434"
    return ""


def runs_here(provider: str = "ollama", url: str = "") -> bool:
    """That Ollama is on this computer (its memory and disk are the ones Hestia knows)."""
    return (urlsplit(_own_base(provider, url)).hostname or "") == _host()


def pull(model: str, provider: str = "ollama", url: str = "", use: str = "") -> dict[str, Any]:
    """Queue (or report) the download of an Ollama model on *provider* (or on the Ollama at *url*, found on another
    computer of the house). Idempotent per model. *use* (``chat`` | ``embedding``): checked once it is there."""
    import requests
    from core.services import model_library
    model = model_library.clean_name(model) if not any(c.isspace() for c in str(model or "").strip()) else ""
    if not model:
        return {"ok": False, "detail": tr("Invalid model name.")}
    provider = provider or "ollama"
    base = _own_base(provider, url)
    if not base:
        return {"ok": False, "detail": tr("The program that downloads the models is missing.")}
    job_id = f"ollama:{model}" if provider == "ollama" else f"ollama@{provider}:{model}"
    try:
        rows = requests.get(f"{base}/api/tags", timeout=5).json().get("models") or []
        have = {str(m.get("name") or "").lower() for m in rows}
    except Exception as exc:
        logger.info("[🔄] event=llm_setup_pull_list_failed base=%s error=%s", base, str(exc)[:160])
        have = None
    if have is not None and {model.lower(), f"{model.lower()}:latest"} & have:
        # Already on the computer (also one made from a Modelfile, which is on no registry): nothing to download.
        return {"ok": True, "id": job_id, "state": "done", "already": True}
    known = [m for t in CATALOG for m in t["chat"]] + model_library.RECOMMENDED_MEMORY
    size = next((int(m["size_gb"] * 1e9) for m in known if m["model"] == model), 0)
    params = {"model": model, "base": "" if provider == "ollama" else base, "use": use}
    # ``again``: a finished download whose model is no longer in Ollama (deleted by hand) starts over
    return {"ok": True, **downloads().add(job_id, model, "ollama", params, size_hint=size, again=have is not None)}


def _job_base(job) -> str:
    from core.services import llm_providers
    return job.params.get("base") or llm_providers.url("ollama").rstrip("/")


def _unsuited(base: str, model: str, use: str) -> str:
    """Why a downloaded model cannot do what it was chosen for ('' = it can, or Ollama does not say)."""
    from core.services import llm_providers
    caps = llm_providers.ollama_caps(base, model) if use else None
    if not caps:
        return ""
    if use == "embedding" and "embedding" not in caps:
        return tr("{0} is downloaded, but it only chats: choose another model for the memory.", model)
    if use == "chat" and "completion" not in caps:
        return tr("{0} is downloaded, but it does not chat: it is a model for the memory.", model)
    if use == "embedding":                             # tiny: tried at once, some files download but do not start
        import requests
        try:
            resp = requests.post(f"{base}/api/embed", json={"model": model, "input": "ok"}, timeout=120)
        except requests.RequestException as exc:
            logger.info("[🔄] event=llm_setup_pull_trial_failed model=%s error=%s", model, str(exc)[:160])
            return ""
        if resp.status_code >= 400:
            logger.warning("event=llm_setup_model_does_not_start model=%s error=%s", model, resp.text[:200])
            return tr("{0} is downloaded, but it does not start on this computer: choose another one.", model)
    return ""


def _run_pull(job) -> None:
    """``ollama pull`` with progress summed over its layers; Ollama resumes a broken pull by itself."""
    import requests
    from core.services import llm_providers
    from hestia_common.downloads import DownloadError
    model, base = job.params["model"], _job_base(job)
    layers: dict[str, tuple[int, int]] = {}
    try:
        opened = requests.post(f"{base}/api/pull", json={"model": model, "stream": True}, stream=True, timeout=(10, 600))
    except requests.RequestException as exc:
        raise DownloadError(failures.why(exc, "Ollama", local=True).text) from exc
    with opened as resp:
        if resp.status_code != 404:                    # a wrong name is told in the body
            resp.raise_for_status()
        for line in resp.iter_lines():
            if not line:
                continue
            data = json.loads(line)
            if data.get("error"):
                text = str(data["error"])
                low = text.lower()
                if "space" in low:
                    raise DownloadError(tr("The disk is full: free some space or choose a smaller model."), final=True)
                if "newer version" in low:
                    raise DownloadError(tr("{0} needs a newer version of the program that runs the models: update it, then try again.", model), final=True)
                if "location header" in low:           # Hugging Face answers without the address of the file
                    raise DownloadError(tr("Hugging Face does not say where the file of {0} is: choose another version of it.", model), final=True)
                if any(w in low for w in ("not found", "manifest", "not exist", "not available")):
                    raise DownloadError(tr("{0} cannot be downloaded from here: if you created it or it comes from elsewhere, load it into the program that runs the models and choose it there.", model), final=True)
                logger.warning("event=llm_setup_pull_refused model=%s error=%s", model, text[:200])
                raise DownloadError(failures.why(text, "Hugging Face" if model.startswith("hf.co/") else "ollama.com").text)
            if data.get("total") and data.get("digest"):
                layers[data["digest"]] = (int(data.get("completed") or 0), int(data["total"]))
                job.progress(sum(c for c, _ in layers.values()), sum(t for _, t in layers.values()))
            else:
                job.checking = "verifying" in str(data.get("status") or "") or "writing" in str(data.get("status") or "")
                job.check()
            if data.get("status") == "success":
                logger.info("event=llm_setup_pull_done model=%s", model)
                llm_providers.forget_installed()
                why = _unsuited(base, model, str(job.params.get("use") or ""))
                if why:
                    raise DownloadError(why, final=True)
                return
    raise DownloadError(tr("The download stopped half way: what has arrived is kept."))


def _remove_model(job) -> None:
    import requests
    requests.delete(f"{_job_base(job)}/api/delete", json={"model": job.params["model"]},
                    timeout=30).raise_for_status()
    logger.info("event=llm_setup_model_removed model=%s", job.params["model"])
