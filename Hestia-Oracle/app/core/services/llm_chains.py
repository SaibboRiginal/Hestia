"""Model chains and use cases — *which* models, in order, and *what for* (dossier ``2026-10-19-oracle-blocks``).

A **chain** is a named, reusable ordered list of ``provider/model`` steps, like CSS ``font-family``
(setting ``oracle.chains``): a call tries the first usable step; a step out of quota (429,
``RESOURCE_EXHAUSTED``, usage limit…) is marked *exhausted until* its reset and skipped by **every** chain until
then; other errors (timeout, 5xx) move to the next step for this call only, except a computer that is off or does not begin
to answer: two minutes of rest, when another step can answer.

A **use case** is what a call is for: Oracle's own (``oracle.general``, ``oracle.reasoning``…) and the ones
each module declares in its Hub registration (``capabilities.llm_usecases``, see
``hestia_common.oracle_usecases``), e.g. ``scout.listings``. Each points to a chain; Marko's overrides are the
setting ``oracle.usecases`` (``{use_case: {chain, mode, thinking}}``). An undeclared use case runs like
``oracle.general`` and is listed too.
"""
from __future__ import annotations

import contextvars
import logging
import re
import threading
import time
from datetime import datetime, timedelta
from typing import Any, Iterator
from hestia_common import failures
import requests
from hestia_common import claude_limit
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

from agents.providers.endless import Endless, Watch
from core.services import embedding_phrases, llm_bus, thinking_levels

logger = logging.getLogger("hestia_oracle.llm_chains")

# ── Defaults ─────────────────────────────────────────────────────────────────

def _step(provider: str, model: str, **extra) -> dict:
    return {"provider": provider, "model": model, **extra}


DEFAULT_CHAINS: dict[str, dict] = {
    # The conversation; «fast» is the work in the background. A home saved before the two were split: see ``chains``.
    "chat": {"label": "Talking with you", "steps": [
        _step("llamacpp", "locale"), _step("ollama", "gemma4:e4b"), _step("gemini", "gemini-flash-lite-latest"),
        _step("gemini", "gemini-flash-latest")]},
    # llama-server first (brainstorm D17: slots + saved context); skipped at once when it is not running.
    # Gemini by alias (…-latest): Google retires dated models for new keys (2.0-flash, 2.5-flash-lite in 2026-10).
    "fast": {"label": "Fast", "steps": [
        _step("llamacpp", "locale"), _step("ollama", "gemma4:e4b"), _step("gemini", "gemini-flash-lite-latest"),
        _step("gemini", "gemini-flash-latest")]},
    "strong": {"label": "Strong", "steps": [
        _step("llamacpp", "locale"), _step("ollama", "gemma4:e4b"), _step("gemini", "gemini-flash-latest"),
        _step("gemini", "gemini-flash-lite-latest")]},
    "code": {"label": "Code", "steps": [
        _step("llamacpp", "locale"), _step("ollama", "gemma4:e4b"), _step("gemini", "gemini-flash-latest"),
        _step("gemini", "gemini-flash-lite-latest")]},
    # Cloud only (training dataset review, docs/work/2026-10-30-training-dataset): the owner chose a model stronger
    # than the local one; personal data is masked by Metis before the call.
    "cloud": {"label": "Cloud", "steps": [
        _step("gemini", "gemini-flash-latest"), _step("gemini", "gemini-flash-lite-latest")]},
    # One step only: vectors of different models are not comparable (memory and document search would break).
    "embedding": {"label": "Embedding", "steps": [_step("ollama", "qwen3-embedding:0.6b")]},
    "vision": {"label": "Vision", "steps": [
        _step("ollama", "gemma4:e4b"), _step("gemini", "gemini-flash-latest")]},
}
EMBEDDING_CHAIN = "embedding"
DESCRIBE_USECASE = "oracle.describe_image"
DESCRIBE_PROMPT = ("Describe this image for someone who cannot see it: what is in it, readable text "
                   "(transcribe it as written), numbers, colours and useful details. No comments.")

# Oracle's own use cases: id → (label, chain, thinking, help). Internal slot names (AgentBundle) in SLOTS.
ORACLE_USECASES: dict[str, tuple[str, str, str, str]] = {
    "oracle.general": ("General use", "chat", "auto",
                        "Chat, classification, tool choice, memory."),
    "oracle.reasoning": ("Reasoning", "strong", "true", "Long analyses and complex reasoning."),
    "oracle.code": ("Code", "code", "auto", "Code generation and fixing in chat."),
    "oracle.documents": ("Documents and images", "vision", "false", "Reading documents, images and audio."),
    "oracle.describe_image": ("Image description", "vision", "false",
                                 "When the answering model can't see images, a model that sees them describes them first."),
    "oracle.check_rounds": ("Idle-loop check", "fast", "false",
                              "When the assistant repeats the same calls: a quick look to understand whether it is waiting or looping."),
    "oracle.dictation": ("Dictated messages", "chat", "false",
                         "Puts in order what you dictate (names, commas, repetitions) before you send it."),
    "oracle.embedding": ("Embedding (search)", "embedding", "false",
                         "Vectors for memory and documents. Changing it makes the vectors already saved different."),
}
SLOTS = {"generic": "oracle.general", "reasoning": "oracle.reasoning", "code": "oracle.code",
         "documents": "oracle.documents", "embedding": "oracle.embedding"}
GENERAL = "oracle.general"
MODES = [("follow", "Like the Brain"), ("internal", "Internal"), ("external", "External")]

# ── Quota state (memory: a restart costs at most one extra 429 per pair) ────────

_lock = threading.Lock()
_exhausted: dict[tuple[str, str], float] = {}          # (provider, model) → epoch when usable again
_resting: set[tuple[str, str]] = set()                  # …of which only resting after a failure, not out of quota
_seen_usecases: dict[str, float] = {}                   # undeclared use cases seen in calls → last seen
_answered: contextvars.ContextVar[dict | None] = contextvars.ContextVar("llm_chain_answered", default=None)

_QUOTA_WORDS = ("resource_exhausted", "quota", "rate limit", "rate_limit", "ratelimit", "usage limit",
                "too many requests", "limit reached", "credit balance")


class ChainExhausted(RuntimeError):
    """Every step of a chain failed or is out of quota. ``said`` = why, model by model, in words for the owner."""
    said = ""
    problem = "off"


def _status(exc: BaseException) -> int:
    for obj in (exc, getattr(exc, "response", None)):
        for attr in ("status_code", "code", "status"):
            value = getattr(obj, attr, None) if obj is not None else None
            if isinstance(value, int):
                return value
    return 0


def is_quota_error(exc: BaseException) -> bool:
    """Out of quota / rate limited (any provider): skip the pair until its reset."""
    if _status(exc) == 429:
        return True
    text = str(exc).lower()
    return claude_limit.reached(text) or any(word in text for word in _QUOTA_WORDS)


def _midnight_pacific(now: float) -> float:
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("America/Los_Angeles")
        local = datetime.fromtimestamp(now, tz)
        nxt = (local + timedelta(days=1)).replace(hour=0, minute=0, second=5, microsecond=0)
        return nxt.timestamp()
    except Exception:
        return now + 3600


def reset_at(exc: BaseException, now: float | None = None) -> float:
    """When an exhausted pair can be tried again: the provider's hint, else the cooldown setting.
    Gemini daily quotas reset at midnight Pacific time."""
    from core.services import oracle_settings
    now = time.time() if now is None else now
    text = str(exc)
    if claude_limit.reached(text) and claude_limit.resets_at(text, now) > now:
        return claude_limit.resets_at(text, now)
    if re.search(r"per ?day|perday|daily", text, re.IGNORECASE):
        return _midnight_pacific(now)
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    try:
        retry_after = headers.get("retry-after") or headers.get("Retry-After")
        if retry_after:
            return now + max(1.0, float(retry_after))
    except (TypeError, ValueError, AttributeError):
        pass
    m = re.search(r"retry[_ ]?delay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", text, re.IGNORECASE) \
        or re.search(r"retry in (\d+(?:\.\d+)?)\s*s", text, re.IGNORECASE)
    if m:
        return now + max(1.0, float(m.group(1)))
    return now + 60 * oracle_settings.get_int(oracle_settings.CHAIN_COOLDOWN, 1)


def mark_exhausted(provider: str, model: str, exc: BaseException) -> float:
    """The pair answered «limit reached»: skip it until the provider's hint, learn the limit it names
    (``llm_limits``: next time the step is skipped before the request) and keep both across restarts."""
    from core.services import llm_limits
    until = reset_at(exc)
    with _lock:
        _exhausted[(provider, model)] = until
        _resting.discard((provider, model))
    logger.warning("[🔄] event=llm_chain_step_exhausted provider=%s model=%s until=%s error=%s",
                   provider, model, datetime.fromtimestamp(until).isoformat(timespec="minutes"), str(exc)[:200])
    if not llm_limits.learn(provider, model, str(exc)):
        llm_limits.save(provider, model)
    return until


def exhausted_raw(provider: str, model: str) -> float:
    """Epoch the pair was marked usable again after a 429 (0 = not marked), without the learned limits."""
    with _lock:
        return _exhausted.get((provider, model), 0.0)


def restore_exhausted(provider: str, model: str, until: float) -> None:
    """Stored state read back after a restart (``llm_limits``)."""
    with _lock:
        _exhausted[(provider, model)] = max(until, _exhausted.get((provider, model), 0.0))


def exhausted_until(provider: str, model: str) -> float:
    """When the pair can be used again (0 = now): after a 429, or when a learned limit is already reached."""
    from core.services import llm_limits
    with _lock:
        until = _exhausted.get((provider, model), 0.0)
        if until and until <= time.time():
            _exhausted.pop((provider, model), None)
            until = 0.0
    return max(until, llm_limits.ahead(provider, model))


def out_of_quota(provider: str, model: str) -> bool:
    """Its provider refuses it (a failure of a moment ago is not that)."""
    return bool(exhausted_until(provider, model)) and (provider, model) not in _resting


def wake(provider: str) -> None:
    """The models of *provider* resting after a failure are tried again now."""
    from core.services import llm_providers
    llm_providers._silent.pop(provider, None)
    with _lock:
        for key in [k for k in _resting if k[0] == provider]:
            _resting.discard(key)
            _exhausted.pop(key, None)


def usable(uc: str, steps: list[dict] | None = None, with_model: bool = True) -> list[tuple[int, dict]]:
    """The models of the list of *uc* that can answer now, with their place: connected, not out of quota, within the
    owner's rules (``service_rules``). A busy graphics card with the rule «wait» ends the list there. A service that could
    not be reached a moment ago is left out while another one can answer."""
    from core.services import llm_providers, service_rules
    card = usecase_config(uc)["chain"] != EMBEDDING_CHAIN
    out: list[tuple[int, dict]] = []
    for i, step in enumerate(chain_steps(uc) if steps is None else steps):
        provider, model = step["provider"], step["model"]
        if exhausted_until(provider, model):
            continue
        ok, detail = llm_providers.available(provider, model) if with_model else llm_providers.available(provider)
        if not ok:
            logger.debug("event=llm_chain_step_unavailable use_case=%s provider=%s detail=%s", uc, provider, detail)
            continue
        why = service_rules.block(provider, model, uses_card=card)
        if why:
            if why["reason"] == "busy" and service_rules.waits(provider):
                break
            continue
        out.append((i, step))
    return [(i, s) for i, s in out if not llm_providers.silent(s["provider"])] or out


WAIT_CARD_SEC = 600
_card_waiters = threading.BoundedSemaphore(8)     # the others are told at once: their callers try again later


def wait_card(uc: str) -> None:
    """Work in the background waits for the graphics card when nobody else of its list can answer: never a weaker model,
    never by force. It gives up with its caller."""
    from core.services import llm_providers, service_rules
    if llm_bus.current() == llm_bus.CHAT or usecase_config(uc)["chain"] == EMBEDDING_CHAIN:
        return
    until = min(time.time() + WAIT_CARD_SEC, (llm_bus.deadline_at() or float("inf")) - 2)
    held = said = False
    try:
        while time.time() < until and not usable(uc) and any(
                service_rules.block(s["provider"], s["model"]).get("reason") == "busy" for s in chain_steps(uc)
                if llm_providers.available(s["provider"], s["model"])[0]):
            held = held or _card_waiters.acquire(blocking=False)
            if not held:
                return
            if not said:
                said = True
                logger.info("[🔄] event=llm_wait_graphics_card use_case=%s", uc)
            time.sleep(max(0.05, min(5.0, until - time.time())))
    finally:
        if held:
            _card_waiters.release()


def exhausted_for(provider: str) -> dict[str, str]:
    """Models of *provider* out of quota now → ISO time they come back."""
    with _lock:
        models = {m for (p, m) in _exhausted if p == provider}
    from core.services import llm_limits
    with llm_limits._lock:
        models |= {m for (p, m) in llm_limits._limits if p == provider}
    out = {}
    for m in sorted(models):
        until = exhausted_until(provider, m)
        if until:
            out[m] = datetime.fromtimestamp(until).isoformat(timespec="minutes")
    return out


def clear_exhausted(provider: str = "", model: str = "") -> None:
    """Forget the quota state (all, or one provider/model pair: «Try again now» in the WebUI), learned limits too."""
    from core.services import llm_limits, llm_providers
    for name in [provider] if provider else list(llm_providers._silent):
        llm_providers._silent.pop(name, None)
    with _lock:
        _resting.difference_update([k for k in _resting if not provider or (k[0] == provider and (not model or k[1] == model))])
        if not provider:
            _exhausted.clear()
            keys = []
        else:
            keys = [k for k in _exhausted if k[0] == provider and (not model or k[1] == model)]
            for key in keys:
                del _exhausted[key]
    with llm_limits._lock:
        keys = set(keys) | {k for k in llm_limits._limits if provider and k[0] == provider and (not model or k[1] == model)}
    llm_limits.forget(provider, model)
    for p, m in keys:
        llm_limits.save(p, m)


_outcomes: dict[str, dict] = {}   # use case → {ok_at, ok_index, failed_at} of its last chain calls


def note_outcome(use_case: str, index: int | None) -> None:
    """A chain call answered from step ``index`` (None = every step failed): feeds ``models_state``."""
    with _lock:
        row = _outcomes.setdefault(use_case, {"ok_at": 0.0, "ok_index": 0, "failed_at": 0.0})
        if index is None:
            row["failed_at"] = time.time()
        else:
            row.update(ok_at=time.time(), ok_index=int(index))


def models_state(use_case: str = GENERAL) -> dict:
    """How the assistant can answer now (oracle-offline v3 E, read by Argus from ``/health``; no notification
    logic here): ``ok`` = the chain's first model works · ``limited`` = only later steps (first one out of quota,
    unavailable or failing) · ``none`` = no step usable or the last call failed on every step."""
    steps = chain_steps(use_case)
    ready = [i for i, _ in usable(use_case, steps)]
    with _lock:
        row = dict(_outcomes.get(use_case) or {"ok_at": 0.0, "ok_index": 0, "failed_at": 0.0})
    from core.services import oracle_settings
    # A failure on every step reads «none» for one cooldown (Argus: «Unavailable»); the chat still tries the
    # chain (it refuses only when no step is usable) and the first success clears it.
    failed_recently = row["failed_at"] > row["ok_at"] and \
        time.time() - row["failed_at"] < 60 * oracle_settings.get_int(oracle_settings.CHAIN_COOLDOWN, 1)
    if not ready or failed_recently:
        state = "none"
    elif ready[0] != 0 or (row["ok_at"] and row["ok_index"] > 0):
        state = "limited"
    else:
        state = "ok"
    return {"state": state, "use_case": use_case, "usable_steps": len(ready), "steps": len(steps)}


def step_tag(step: dict) -> str:
    """``provider/model``: the name a stored vector keeps of the model that made it."""
    return f"{step.get('provider', '')}/{step.get('model', '')}"


def vector_tag(step: dict) -> str:
    """The name kept with a vector: ``step_tag`` plus the mark of the opening phrases it was made with."""
    return step_tag(step) + embedding_phrases.mark(step)


def last_answered() -> dict | None:
    """Step that answered the last chain call in this context (use case, chain, index, provider, model)."""
    return _answered.get()


# ── Settings readers ─────────────────────────────────────────────────────────

def chains() -> dict[str, dict]:
    """Every chain ``{name: {label, steps: [{provider, model, thinking?}]}}`` (setting ``oracle.chains``)."""
    from core.services import oracle_settings
    value = oracle_settings.settings.get(oracle_settings.CHAINS_KEY)
    if not isinstance(value, dict) or not value:
        value = DEFAULT_CHAINS
    out: dict[str, dict] = {}
    for name, raw in value.items():
        if not isinstance(raw, dict):
            continue
        steps = [s for s in (raw.get("steps") or []) if isinstance(s, dict)
                 and str(s.get("provider") or "").strip() and str(s.get("model") or "").strip()]
        out[str(name)] = {"label": str(raw.get("label") or name), "steps": steps, **{k: True for k in ("set", "auto") if raw.get(k)}}
    if "chat" not in out and "fast" in out:      # saved before the conversation had its own list: it was this one
        out["chat"] = {**out["fast"], "label": DEFAULT_CHAINS["chat"]["label"], "steps": [dict(s) for s in out["fast"]["steps"]]}
    return out


def steps_of(chain: str, own_mode: str = "follow") -> list[dict]:
    """The steps of a chain as they answer. A list never written on the page Models (``set``) starts with the model of
    the older «brain mode» external, when that is on (``own_mode`` = the mode of the single use): what the page shows
    is what answers."""
    from core.services import external_agent, llm_providers
    entry = chains().get(chain) or {"steps": []}
    steps = entry["steps"]
    if entry.get("set") or chain in (EMBEDDING_CHAIN, "vision") or own_mode == "internal":
        return steps
    cfg = external_agent.settings_now()
    if cfg["agent"] != "claude" or (cfg["mode"] != "external" and own_mode != "external"):
        return steps
    if steps and llm_providers.type_of(steps[0]["provider"]) == "claude_cli":
        return steps
    provider = next((n for n, p in llm_providers.providers().items() if p["type"] == "claude_cli"), "")
    if not provider:
        return steps
    first = _step(provider, cfg["model"] or "sonnet")
    return [first, *[s for s in steps if (s["provider"], s["model"]) != (first["provider"], first["model"])]]


def first_step(uc: str) -> dict | None:
    """The step that would answer *uc* now (configured, available, not out of quota)."""
    return next((s for _, s in usable(uc)), None)


def rest(uc: str, step: dict, seconds: int = 60) -> None:
    """*step* just failed: skip it for a moment, when another one can answer *uc*."""
    if any(s != step for _, s in usable(uc)):
        with _lock:
            _exhausted[(step["provider"], step["model"])] = time.time() + seconds
            _resting.add((step["provider"], step["model"]))


_agent_usecases: dict[str, dict] = {}


def register_agent_usecases(specs) -> None:
    """Module agents (operating mode «agents»): one use case ``agent.<module>`` per agent, listed on the Models page.
    No chain of their own: they follow «General use» until the owner gives one (``usecase_config``)."""
    with _lock:
        for sp in specs:
            _agent_usecases.setdefault(sp.use_case, {
                "id": sp.use_case, "module": sp.module, "label": "Module agent", "chain": "",
                "thinking": "auto", "mode": "follow", "help": sp.when})


def declared_usecases() -> dict[str, dict]:
    """Oracle's use cases + the ones modules declare in their Hub registration (``llm_usecases``)."""
    out = {uc: {"id": uc, "module": "oracle", "label": label, "chain": chain, "thinking": thinking, "help": help_,
                "mode": "follow"}
           for uc, (label, chain, thinking, help_) in ORACLE_USECASES.items()}
    for row in _registry_usecases():
        out.setdefault(row["id"], row)
    with _lock:
        seen = list(_seen_usecases)
        for uc, row in _agent_usecases.items():
            out.setdefault(uc, dict(row))
    for uc in seen:
        out.setdefault(uc, {"id": uc, "module": uc.split(".", 1)[0], "label": uc, "chain": "",
                            "thinking": "auto", "help": tr("Not declared by the module: uses the «General use» chain."),
                            "mode": "follow", "undeclared": True})
    return out


_registry_cache: tuple[float, list[dict]] = (0.0, [])
_REGISTRY_TTL = 60.0


def _registry_services() -> list[dict]:
    """Registered services from Hub (``/registry/services``)."""
    import os
    from core.services.hub_client import HubClient
    services = HubClient(os.getenv("HUB_API_URL", "http://hestia_hub:19001/api")).hub_get(
        "registry/services", default=[], timeout=4)
    if isinstance(services, dict):
        services = services.get("services") or list(services.values())
    return [svc for svc in services or [] if isinstance(svc, dict)]


def _registry_usecases() -> list[dict]:
    """Use cases declared by modules in Hub's registry (cached 60 s; Hub down → last known)."""
    global _registry_cache
    at, rows = _registry_cache
    if time.time() - at < _REGISTRY_TTL:
        return rows
    try:
        found: list[dict] = []
        for svc in _registry_services():
            module = str(svc.get("service_name") or svc.get("name") or "").strip().lower()
            for item in ((svc.get("capabilities") or {}).get("llm_usecases") or []):
                if isinstance(item, dict) and str(item.get("id") or "").strip():
                    found.append({"id": str(item["id"]).strip().lower(), "module": module,
                                  "label": str(item.get("label") or item["id"]), "chain": str(item.get("chain") or ""),
                                  "thinking": str(item.get("thinking") or "auto"),
                                  "mode": str(item.get("mode") or "follow"), "help": str(item.get("help") or "")})
        _registry_cache = (time.time(), found)
        return found
    except Exception as exc:
        logger.debug("event=llm_usecases_registry_failed error=%s", exc)
        _registry_cache = (time.time() - _REGISTRY_TTL + 10, rows)   # retry in 10 s
        return rows


def note_usecase(uc: str) -> None:
    """Remember an undeclared use case seen in a call, so the Models page can list it."""
    with _lock:
        _seen_usecases[uc] = time.time()


def usecase_config(uc: str) -> dict:
    """Effective config of a use case: ``{id, chain, thinking, mode, declared}`` (overrides → declaration →
    «General use»). An unknown chain name falls back to the background work's chain."""
    from core.services import oracle_settings
    uc = str(uc or GENERAL).strip().lower()
    declared = declared_usecases()
    decl = declared.get(uc)
    if decl is None:
        note_usecase(uc)
    overrides = oracle_settings.settings.get(oracle_settings.USECASES_KEY)
    overrides = overrides if isinstance(overrides, dict) else {}
    general = {**declared[GENERAL], **(overrides.get(GENERAL) or {})}
    own = dict(overrides.get(uc) or {}) if isinstance(overrides.get(uc), dict) else {}
    all_chains = chains()
    # Not declared, or a chain that is gone: work of a module in the background, never the owner's conversation.
    spare = "fast" if uc != GENERAL and "fast" in all_chains else general["chain"]
    chain = str(own.get("chain") or (decl or {}).get("chain") or spare)
    if chain not in all_chains:
        logger.warning("[🔄] event=llm_usecase_unknown_chain use_case=%s chain=%s fallback=%s", uc, chain, spare)
        chain = spare
    mode = str(own.get("mode") or (decl or {}).get("mode") or "follow")
    return {"id": uc, "chain": chain, "thinking": str(own.get("thinking") or (decl or general).get("thinking")
                                                      or "auto").lower(),
            "mode": mode if mode in {m for m, _ in MODES} else "follow", "declared": decl is not None}


def chain_steps(uc: str) -> list[dict]:
    """The list of *uc* as it answers now; the model picked for the conversation of this turn goes in front."""
    cfg = usecase_config(uc)
    return thinking_levels.first(uc, steps_of(cfg["chain"], cfg["mode"]))


# ── Thinking per step ──────────────────────────────────────────────────────────

_family_cache: dict[str, str] = {}


def _ollama_family(provider: str, model: str) -> str:
    key = f"{provider}/{model}"
    if key not in _family_cache:
        from core.services import llm_providers
        try:
            resp = requests.post(f"{llm_providers.url(provider)}/api/show", json={"name": model}, timeout=5)
            resp.raise_for_status()
            details = (resp.json() or {}).get("details") or {}
            _family_cache[key] = str(details.get("family", "") or "").strip().lower()
        except Exception as exc:
            logger.debug("event=thinking_auto_detect_failed model=%s error=%s — assuming False", model, exc)
            return ""
    return _family_cache[key]


def step_thinking(step: dict, usecase_thinking: str) -> bool:
    """Thinking flag of one step: the step's own value, else the use case's (auto = detected for Ollama,
    on for Claude/OpenAI-compatible types, off for Gemini)."""
    from core.services import llm_providers, oracle_settings
    raw = str(step.get("thinking") or usecase_thinking or "auto").strip().lower()
    if raw in thinking_levels.ORDER:        # a level the owner gave to this model; a use that wants no thinking keeps none
        return raw != "none" and str(usecase_thinking or "").strip().lower() != "false"
    if raw in ("true", "false"):
        return raw == "true"
    ptype = llm_providers.type_of(step["provider"])
    if ptype == "ollama":
        family = _ollama_family(step["provider"], step["model"])
        return bool(family) and family in set(oracle_settings.get_list(oracle_settings.THINKING_FAMILIES,
                                                                      lower=True))
    return ptype not in ("gemini", "")


# ── Chain agent ────────────────────────────────────────────────────────────────

class ChainAgent:
    """Same interface as ``UniversalAgent`` for one use case: every call walks the use case's chain.
    Settings are read at call time (live): changing a chain or a use case needs no restart."""

    def __init__(self, use_case: str, role_prompt: Any = "", label: str = ""):
        self.use_case = use_case
        # A callable is read at every call: the persona follows the personal settings (name, she/he, owner).
        self._role = role_prompt if callable(role_prompt) else (lambda: role_prompt)
        self.label = label or use_case
        self._agents: dict[tuple, Any] = {}
        self._alock = threading.Lock()

    @property
    def role_prompt(self) -> str:
        return str(self._role() or "")

    # ── steps ────────────────────────────────────────────────────────────
    def _agent(self, step: dict, thinking: bool):
        from agents.universal_agent import UniversalAgent
        role = self.role_prompt
        key = (step["provider"], step["model"], thinking, role)
        with self._alock:
            agent = self._agents.get(key)
            if agent is None:
                if len(self._agents) > 64:      # identity changed many times: drop the old personas
                    self._agents.clear()
                agent = UniversalAgent(role_prompt=role, provider=step["provider"],
                                       model_name=step["model"], thinking=thinking, label=self.label)
                self._agents[key] = agent
            return agent

    def steps(self) -> list[tuple[int, dict, Any]]:
        """(index, step, agent) of the usable steps now: provider configured/available, not exhausted."""
        cfg = usecase_config(self.use_case)
        return [(i, step, self._agent(step, step_thinking(step, cfg["thinking"])))
                for i, step in usable(self.use_case)]

    def _level(self, step: dict) -> str:
        """The level the owner gave to this model of the list; "none" for a use that asks for no thinking."""
        level = str(step.get("thinking") or "")
        quiet = str(usecase_config(self.use_case)["thinking"]).strip().lower() == "false"
        return "" if level not in thinking_levels.ORDER else "none" if quiet else level

    def _first(self):
        steps = self.steps()
        return steps[0][2] if steps else None

    # Attributes callers read (model gauge, logs): those of the step that would answer now.
    @property
    def model_name(self) -> str:
        agent = self._first()
        return agent.model_name if agent else ""

    @property
    def provider(self) -> str:
        agent = self._first()
        return agent.provider_name if agent else ""

    @property
    def thinking(self) -> bool:
        agent = self._first()
        return bool(agent.thinking) if agent else False

    def _answered(self, index: int, step: dict) -> None:
        from core.services import llm_providers
        llm_providers.note_key(step["provider"], True)
        _answered.set({"use_case": self.use_case, "chain": usecase_config(self.use_case)["chain"], "step": index,
                       "provider": step["provider"], "model": step["model"]})
        note_outcome(self.use_case, index)

    def _usage(self, index: int, step: dict):
        from core.services import llm_usage
        return llm_usage.step(self.use_case, usecase_config(self.use_case)["chain"], index, step["provider"],
                              step["model"])

    def _failed(self, step: dict, exc: Exception, errors: list[str], usage: dict | None = None) -> None:
        quota = is_quota_error(exc)
        if usage is not None:
            from core.services import llm_usage
            llm_usage.finish(usage, "quota" if quota else "error", str(exc)[:300])
        if quota:
            mark_exhausted(step["provider"], step["model"], exc)
        else:
            if _status(exc) == 401:
                from core.services import llm_providers
                llm_providers.note_key(step["provider"], False)
            logger.warning("[🔄] event=llm_chain_step_failed use_case=%s provider=%s model=%s error=%s",
                           self.use_case, step["provider"], step["model"], str(exc)[:200])
            from agents.providers.openai_compat import Silent
            if _unreachable(exc):
                from core.services import llm_providers
                llm_providers.note_silent(step["provider"])
            if isinstance(exc, (Silent, Endless, requests.ConnectTimeout)):
                rest(self.use_case, step, 120)    # an answer has many steps: do not wait for the same computer at each
        errors.append(f"{step['provider']}/{step['model']}: {str(exc)[:160]}")

    def _exhausted(self, errors: list[str]) -> ChainExhausted:
        note_outcome(self.use_case, None)
        cfg = usecase_config(self.use_case)
        logger.error("event=llm_chain_exhausted use_case=%s chain=%s errors=%s", self.use_case, cfg["chain"],
                     " | ".join(errors) or "no usable step")
        out = ChainExhausted(f"chain '{cfg['chain']}' ({self.use_case}): "
                             + (" | ".join(errors) or "no usable step (keys, logins or quota)"))
        out.said = self._why(chain_steps(self.use_case), errors)
        return out

    @staticmethod
    def _why(steps: list[dict], errors: list[str]) -> str:
        """One reason per service of the list: its limit is used up, it cannot be used, it failed now."""
        from core.services import llm_providers
        from core.services.llm_setup import when_words
        failed = dict(e.split(": ", 1) for e in errors if ": " in e)
        told: dict[str, str] = {}
        for step in steps:
            name = step["provider"]
            label, until = llm_providers.label(name), exhausted_until(name, step["model"])
            if name in told:
                continue
            if until:
                told[name] = tr("{0}: its limit is used up, it answers again {1}.", label, when_words(until))
            elif f"{name}/{step['model']}" in failed:
                stuck = "stuck repeating itself" in failed[f"{name}/{step['model']}"]
                told[name] = tr("{0} got stuck on the same words, so I stopped it.", label) if stuck else failures.why(failed[f"{name}/{step['model']}"], label, local=llm_providers.is_local(name)).text
            else:
                ok, detail = llm_providers.available(name, step["model"])
                told[name] = f"{label}: {detail}" if not ok else tr("{0} did not do it.", label)
        return " ".join([tr("None of my models can answer now."), *told.values()]) if told \
            else tr("I have no model to answer with: choose one in Models.")

    def _call(self, method: str, *args, **kwargs):
        from core.services import background_jobs
        with background_jobs.begin(self.use_case, args[0] if args and isinstance(args[0], str) else args[2] if len(args) > 2 else "",
                                   skip=method == "embed") as job:
            return self._along(job, method, *args, **kwargs)

    def _along(self, job, method: str, *args, **kwargs):
        errors: list[str] = []
        from core.services import background_jobs, llm_usage
        wait_card(self.use_case)
        for index, step, agent in self.steps():
            _still_wanted(self.use_case, errors)
            job.trying(step["provider"], step["model"])
            with self._usage(index, step) as usage, background_jobs.writing(job):
                try:
                    if method == "embed":    # embeddings never queue (llm_bus docstring)
                        result = agent.embed(embedding_phrases.apply(step, *args, **kwargs))
                    else:
                        own = "none" if kwargs.get("thinking") is False else self._level(step)
                        result = _in_line(step["provider"], self.use_case, lambda: thinking_levels.call(
                            self.use_case, step["provider"], step["model"], lambda: getattr(agent, method)(*args, **kwargs), own))
                except llm_bus.Expired:
                    raise    # the caller gave up: no other step either
                except Exception as exc:
                    self._failed(step, exc, errors, usage)
                    job.failed(step["provider"], step["model"], exc)
                    continue
            llm_usage.finish(usage)
            job.answered(result)
            self._answered(index, step)
            return result
        raise self._exhausted(errors)

    # ── UniversalAgent interface ───────────────────────────────────────────
    def ask(self, user_message: str, thinking: bool | str | None = None) -> str:
        return self._call("ask", user_message, thinking=thinking)

    def ask_with_tools(self, user_message: str, tools: list[dict], thinking: bool | None = None) -> dict:
        return self._call("ask_with_tools", user_message, tools, thinking=thinking)

    def complete(self, prompt: str) -> str:
        return self._call("complete", prompt)

    def ask_with_attachment(self, file_bytes: bytes = b"", mime_type: str = "", user_message: str = "",
                            *args, **kwargs) -> str:
        """Attachments along the chain. Vision bridge (Cindy 16): an image never goes to a step whose model is
        text-only (``oracle.documents.vision_models``): that step gets a description made by the ``vision`` chain
        (use case ``oracle.describe_image``) instead. Steps that see images are untouched."""
        if not str(mime_type or "").startswith("image/"):
            return self._call("ask_with_attachment", file_bytes, mime_type, user_message, *args, **kwargs)
        from core.services import background_jobs
        with background_jobs.begin(self.use_case, user_message) as job:
            return self._along_image(job, file_bytes, mime_type, user_message)

    def _along_image(self, job, file_bytes: bytes, mime_type: str, user_message: str) -> str:
        from core.document import capabilities
        from core.services import background_jobs, llm_usage
        from core.services.llm_providers import type_of
        errors: list[str] = []
        description: str | None = None
        wait_card(self.use_case)
        for index, step, agent in self.steps():
            _still_wanted(self.use_case, errors)
            # the CLI's short names (haiku, sonnet, opus) say nothing by themselves: every Claude sees
            sees = type_of(step["provider"]) == "claude_cli" or capabilities.model_supports_vision(step["model"])
            if not sees and description is None and self.use_case != DESCRIBE_USECASE:
                try:
                    description = agent_for(DESCRIBE_USECASE).ask_with_attachment(
                        file_bytes, mime_type, DESCRIBE_PROMPT)
                except Exception as exc:
                    logger.warning("[🔄] event=vision_bridge_failed use_case=%s error=%s", self.use_case, exc)
                    description = ""
            if not sees and not description:
                continue
            job.trying(step["provider"], step["model"])
            with self._usage(index, step) as usage, background_jobs.writing(job):
                try:
                    def run():
                        if sees:
                            return agent.ask_with_attachment(file_bytes, mime_type, user_message)
                        logger.info("event=vision_bridge_used use_case=%s model=%s", self.use_case, step["model"])
                        return agent.ask(f"[Attached image, described by a model that sees]\n{description}"
                                         f"\n\n{user_message}")
                    result = _in_line(step["provider"], self.use_case, lambda: thinking_levels.call(
                        self.use_case, step["provider"], step["model"], run, self._level(step)))
                except llm_bus.Expired:
                    raise
                except Exception as exc:
                    self._failed(step, exc, errors, usage)
                    job.failed(step["provider"], step["model"], exc)
                    continue
            llm_usage.finish(usage)
            job.answered(result)
            self._answered(index, step)
            return result
        raise self._exhausted(errors)

    def embed(self, text: str) -> list[float]:
        return self._call("embed", text)

    # ── one memory, several embedding models (dossier 2026-11-18-real-test-problems E2) ─────────────────────
    # A vector is only comparable with vectors of the same model: what is stored records its model
    # (``embed_tagged``), a search embeds the query with every model it can reach (``embed_all``) and Archive
    # compares each row with the query of its own model. Rows stored before models were recorded belong to the
    # chain's first model (``primary_tag``). Models read a question and a text with different opening phrases
    # (``embedding_phrases``): vectors made with them carry a mark (``vector_tag``).
    def primary_tag(self) -> str:
        """Model of the rows stored before models were recorded (they had no phrases)."""
        steps = chain_steps(self.use_case)
        return step_tag(steps[0]) if steps else ""

    def current_tag(self) -> str:
        """Tag of the vectors made now by the chain's first model."""
        steps = chain_steps(self.use_case)
        return vector_tag(steps[0]) if steps else ""

    def embed_tagged(self, text: str, side: str = embedding_phrases.DOCUMENT) -> tuple[list[float], str]:
        """Vector of the first step that answers, with the model that made it (``provider/model``)."""
        vector = self._call("embed", text, side=side)
        answered = last_answered() or {}
        return vector, vector_tag(answered) if answered.get("provider") else ""

    def embed_all(self, text: str) -> list[dict]:
        """``[{model, vector}]`` of a question from every step usable now (a search compares each stored row with its
        own model). A model with phrases also answers for its rows made without them, until they are made again."""
        from core.services import llm_usage
        out: list[dict] = []
        errors: list[str] = []
        for index, step, agent in self.steps():
            with self._usage(index, step) as usage:
                try:
                    vector = agent.embed(embedding_phrases.apply(step, text, embedding_phrases.QUERY))
                except Exception as exc:
                    self._failed(step, exc, errors, usage)
                    continue
            llm_usage.finish(usage)
            if vector:
                out.extend({"model": tag, "vector": vector} for tag in dict.fromkeys((vector_tag(step), step_tag(step))))
        if not out:
            raise self._exhausted(errors)
        note_outcome(self.use_case, 0)
        return out

    def embed_with(self, tag: str, text: str, side: str = embedding_phrases.DOCUMENT) -> list[float]:
        """Vector made by one given model of the chain (``vector_tag``); [] when it is not usable now."""
        for index, step, agent in self.steps():
            if vector_tag(step) != tag:
                continue
            with self._usage(index, step) as usage:
                try:
                    vector = agent.embed(embedding_phrases.apply(step, text, side))
                except Exception as exc:
                    self._failed(step, exc, [], usage)
                    return []
            from core.services import llm_usage
            llm_usage.finish(usage)
            return vector
        return []

    def ask_stream(self, user_message: str) -> Iterator[str]:
        """Stream from the first step that produces a token; a step failing before its first token passes
        to the next one; after the first token a failure ends the stream (callers keep what they got)."""
        from core.services import background_jobs
        with background_jobs.begin(self.use_case, user_message) as job:
            yield from self._along_stream(job, user_message)

    def _along_stream(self, job, user_message: str) -> Iterator[str]:
        from core.services import llm_usage
        errors: list[str] = []
        wait_card(self.use_case)
        for index, step, agent in self.steps():
            started, watch = False, Watch()
            job.trying(step["provider"], step["model"])
            with self._usage(index, step) as usage:
                pass   # the context is re-bound around each next(): a generator may resume elsewhere
            stream: Iterator[str] = iter(())
            # One local worker for the whole stream of this step (the model is generating until it ends).
            bus = llm_bus.slot(step["provider"], self.use_case, mark=False)
            bus.__enter__()
            try:
                while True:
                    bound = llm_usage.resume(usage)
                    try:
                        if started:
                            token = next(stream)
                        else:       # the call starts here: with the level picked, or once more without it
                            stream, token = thinking_levels.call(self.use_case, step["provider"], step["model"],
                                                                 lambda: _begin(agent.ask_stream(user_message)), self._level(step))
                    except StopIteration:
                        break
                    finally:
                        llm_usage.suspend(bound)
                    if not started:
                        started = True
                        self._answered(index, step)
                    job.piece(token)
                    yield token
                    watch.add(token)
            except Exception as exc:
                if started:
                    llm_usage.finish(usage, "error", str(exc)[:300])
                    raise
                self._failed(step, exc, errors, usage)
                job.failed(step["provider"], step["model"], exc)
                continue
            finally:
                bus.__exit__(None, None, None)
            llm_usage.finish(usage)
            job.answered(None)
            return
        raise self._exhausted(errors)


def _unreachable(exc: BaseException) -> bool:
    """It did not accept the connection (off, no network, no such address): none of its models can answer now."""
    from urllib3.exceptions import MaxRetryError
    return isinstance(exc, requests.ConnectTimeout) or (
        isinstance(exc, requests.ConnectionError) and bool(exc.args) and isinstance(exc.args[0], MaxRetryError))


def _begin(stream: Iterator[str]) -> tuple[Iterator[str], str]:
    """A stream with its first piece taken. An empty one is a plain end (``StopIteration``)."""
    return stream, next(stream)


def _still_wanted(use_case: str, errors: list[str]) -> None:
    """A model of the list failed slowly and the caller has given up meanwhile: the next one is not asked. Its answer
    would be paid and read by nobody."""
    until = llm_bus.deadline_at()
    if errors and until and time.time() >= until:
        logger.info("[🔄] event=llm_chain_stopped use_case=%s reason=caller_gone tried=%d", use_case, len(errors))
        raise llm_bus.Expired(f"the caller stopped waiting before {use_case} could go on")


def _in_line(provider: str, use_case: str, run):
    """One model call through the bus. Stopped for the owner's turn (``Preempted``) → back in line, run again."""
    from core.services import background_jobs
    while True:
        try:
            background_jobs.state(background_jobs.WAITING)
            with llm_bus.slot(provider, use_case):
                background_jobs.state(background_jobs.RUNNING)
                return run()
        except llm_bus.Preempted:
            logger.info("[🔄] event=llm_call_requeued use_case=%s provider=%s reason=owner_turn", use_case, provider)
        except Exception as exc:
            if isinstance(exc.__cause__, llm_bus.Preempted):
                logger.info("[🔄] event=llm_call_requeued use_case=%s provider=%s reason=owner_turn",
                            use_case, provider)
                continue
            raise


_chain_agents: dict[str, ChainAgent] = {}


def agent_for(use_case: str, voice: bool = False) -> ChainAgent:
    """Shared chain agent of a use case (module calls through ``/api/llm/generate``).

    *voice*: the text is meant for the owner (a notification, a recap, a plan), so the model gets the same system
    prompt as the chat (``prompt_config.system_identity``: name, she/he, owner, style, language). Without it the
    call is a plain tool for the module (extraction, scoring, review) and has no persona."""
    use_case = str(use_case or GENERAL).strip().lower()
    key = f"{use_case}|voice" if voice else use_case
    with _lock:
        agent = _chain_agents.get(key)
        if agent is None:
            role: Any = ""
            if voice:
                from core.services import prompt_config
                role = prompt_config.system_identity
            agent = _chain_agents[key] = ChainAgent(use_case, role_prompt=role, label=use_case)
        return agent


def claude_code_model(use_case: str = "forge.code") -> str:
    """Model for Claude Code runs (Forge engine ``claude``): the first ``claude_cli`` step of the use case's
    chain, else "" (Claude Code's own default)."""
    from core.services import llm_providers
    for step in chain_steps(use_case):
        if llm_providers.type_of(step["provider"]) == "claude_cli":
            return step["model"]
    return ""


def chains_view() -> dict:
    """Chains with each step's provider state (WebUI Models, ``GET /api/llm/chains``)."""
    from core.services import llm_providers
    out = {}
    for name, chain in chains().items():
        rows = []
        for step in chain["steps"]:
            ok, detail = llm_providers.available(step["provider"], step["model"])
            until = exhausted_until(step["provider"], step["model"])
            from core.services import llm_limits
            rows.append({**step, "available": ok, "detail": detail,
                         "exhausted_until": datetime.fromtimestamp(until).isoformat(timespec="minutes")
                         if until else "", "limits": llm_limits.learned(step["provider"], step["model"])})
        out[name] = {"label": chain["label"], "steps": rows, "use": "embedding" if name == EMBEDDING_CHAIN else "chat"}
    return out


def usecases_view() -> list[dict]:
    """Every use case (Oracle's, modules', undeclared seen) with its effective chain and mode."""
    rows = []
    for uc, decl in declared_usecases().items():
        cfg = usecase_config(uc)
        rows.append({**decl, "effective_chain": cfg["chain"], "effective_mode": cfg["mode"],
                     "effective_thinking": cfg["thinking"]})
    return sorted(rows, key=lambda r: (r["module"] != "oracle", r["module"], r["id"]))
