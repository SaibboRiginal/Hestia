"""How much a model may think, and what the owner picked for one conversation (dossier ``2027-01-01-usable-chat``).

``levels(provider, model)`` = the levels that model really has, lowest first, out of ``ORDER``; [] = it cannot be told.
The list comes from the service itself where it says it (Claude's program, Ollama), else from its documentation.

The **pick** of a conversation (settings ``oracle.chat.model`` and ``oracle.chat.thinking``) lives in a context variable
bound to the turn: the model picked goes first in the list of the conversation (``llm_chains``), the others stay behind
it. ``wanted(provider, model)`` is the level a provider must use in the call it is making.
"""
from __future__ import annotations

import contextlib
import contextvars
import logging
import re
import time
from typing import Iterator

import requests

logger = logging.getLogger("hestia_oracle.thinking_levels")

ORDER = ("none", "minimal", "low", "on", "medium", "high", "xhigh", "max")
LABELS = {"none": "Off", "on": "On", "minimal": "Minimal", "low": "Low", "medium": "Medium", "high": "High",
          "xhigh": "Very high", "max": "Maximum"}
# The pick is about what he is talking about now, not about classifiers, memory or work in the background.
USES = ("oracle.general", "oracle.reasoning", "oracle.code")

_pick: contextvars.ContextVar[dict] = contextvars.ContextVar("chat_model_pick", default={})
_level: contextvars.ContextVar[str] = contextvars.ContextVar("thinking_level", default="")
_refused: set[tuple[str, str]] = set()      # the service refused its level once: not sent again until a restart
_ollama: dict[tuple[str, str], tuple[float, tuple[str, ...]]] = {}


# ── what a model offers ──────────────────────────────────────────────────────

def levels(provider: str, model: str) -> list[str]:
    from core.services import llm_providers
    ptype, name = llm_providers.type_of(provider), str(model or "").lower()
    if (provider, model) in _refused:
        return []
    if ptype in ("claude_cli", "anthropic"):
        return _claude(name)
    if ptype == "gemini":
        return _gemini(name)
    if ptype == "ollama":
        return list(_from_ollama(provider, model))
    if ptype == "llamacpp":
        return ["none", "on"]
    if ptype == "openai":
        if llm_providers.is_strata(provider):
            return ["none", "low", "high"]
        address = llm_providers.url(provider)
        if llm_providers.hosted_by(address, "deepseek.com"):
            return ["none", "low", "high", "max"]
        if llm_providers.hosted_by(address, "groq.com"):
            return _groq(name)
        if llm_providers.is_local(provider):
            return ["none", "on"]
    return []


def _claude(name: str) -> list[str]:
    from core.services import claude_program
    return [v for v in ORDER if v in claude_program.efforts(name)]


def _gemini(name: str) -> list[str]:
    if re.search(r"gemini-(1|2)\b|gemini-[12]\.|gemma|embedding", name):
        return []       # a budget of tokens instead of a level
    if "flash-lite" in name:
        return ["minimal", "low", "medium", "high"]
    if "flash" in name:
        return ["low", "medium", "high"]
    if "pro" in name:
        return ["low", "high"] if re.search(r"gemini-3-pro", name) else ["low", "medium", "high"]
    return []


def _groq(name: str) -> list[str]:
    if "gpt-oss" in name:
        return ["low", "medium", "high"]
    if "qwen3" in name:
        return ["none", "low", "medium", "high"]
    return []


def _from_ollama(provider: str, model: str) -> tuple[str, ...]:
    from core.services import llm_chains, llm_providers, oracle_settings
    key = (provider, model)
    at, known = _ollama.get(key, (0.0, ()))
    if at > time.monotonic():
        return known
    ttl = 3600.0
    try:
        resp = requests.post(f"{llm_providers.url(provider)}/api/show", json={"model": model}, timeout=4)
        resp.raise_for_status()
        data = resp.json() or {}
        values = (data.get("thinking") or {}).get("values") if isinstance(data.get("thinking"), dict) else None
        if isinstance(values, list) and values:
            words = {("on" if v else "none") if isinstance(v, bool) else str(v).lower() for v in values}
            found = tuple(v for v in ORDER if v in words)
            found = () if found == ("none",) else found
        else:       # an older Ollama says only whether it can
            caps = {str(c) for c in data.get("capabilities") or []}
            family = str((data.get("details") or {}).get("family") or "").lower()
            can = "thinking" in caps if caps else family in set(
                oracle_settings.get_list(oracle_settings.THINKING_FAMILIES, lower=True))
            found = ("none", "on") if can else ()
    except Exception as exc:
        logger.debug("event=ollama_levels_unknown model=%s error=%s", model, exc)
        found, ttl = known, 30.0
    _ollama[key] = (time.monotonic() + ttl, found)
    return found


def nearest(level: str, offered: list[str]) -> str:
    """*level*, or the closest one the model has (the lower of two equally near); "" when it has none."""
    if not offered or level not in ORDER:
        return ""
    if level in offered:
        return level
    at = ORDER.index(level)
    if offered == ["none", "on"]:
        return "on"         # every level above «off» is «on»
    return min(offered, key=lambda v: (abs(ORDER.index(v) - at), ORDER.index(v)))


# ── the pick of a conversation ───────────────────────────────────────────────

def read_pick(client: str, session: str) -> dict:
    """``{provider, model, level}`` chosen for this conversation; empty strings = automatic."""
    from core.services import llm_providers, oracle_settings as s
    s.settings.forget_user_values(client=client, session=session)     # picked a moment ago on the page
    values = s.settings.user_values(client=client, session=session)
    provider, _, model = str(values.get(s.CHAT_MODEL) or "").partition("/")
    level = str(values.get(s.CHAT_THINKING) or "")
    if not model or not llm_providers.get(provider):
        provider = model = ""
    return {"provider": provider, "model": model, "level": level if level in ORDER else ""}


def pick() -> dict:
    return _pick.get()


@contextlib.contextmanager
def picked(value: dict | None):
    token = _pick.set(value or {})
    try:
        yield
    finally:
        _pick.reset(token)


def bind(stream: Iterator, value: dict | None) -> Iterator:
    """The pick around every ``next()`` of a stream: it may be resumed from another context (see ``llm_bus.bind``)."""
    while True:
        with picked(value):
            try:
                item = next(stream)
            except StopIteration:
                return
        yield item


def first(use_case: str, steps: list[dict]) -> list[dict]:
    """The list of *use_case* with the model picked for this conversation in front; the others stay as they are."""
    chosen = pick()
    if not chosen.get("model") or use_case not in USES:
        return steps
    same = lambda s: (s["provider"], s["model"]) == (chosen["provider"], chosen["model"])   # noqa: E731
    return [next((s for s in steps if same(s)), {"provider": chosen["provider"], "model": chosen["model"]}),
            *[s for s in steps if not same(s)]]


def level_for(use_case: str, provider: str, model: str, own: str = "") -> str:
    """The level of one call as this model has it: the one picked for this conversation, else *own*, the one its list
    gives to the model ("" = automatic, or no levels)."""
    level = (pick().get("level") if use_case in USES else "") or own
    return nearest(level, levels(provider, model)) if level else ""


@contextlib.contextmanager
def using(level: str):
    """Around one model call: the level the provider must send."""
    token = _level.set(level or "")
    try:
        yield
    finally:
        _level.reset(token)


def wanted() -> str:
    return _level.get()


def call(use_case: str, provider: str, model: str, run, own: str = ""):
    """One model call with its level (``level_for``); refused by the service → once more without it."""
    level = level_for(use_case, provider, model, own)
    with using(level):
        try:
            return run()
        except Exception as exc:
            if not level or not _is_refusal(exc):
                raise
            refuse(provider, model, exc)
    return run()


def _is_refusal(exc: BaseException) -> bool:
    status = getattr(getattr(exc, "response", None), "status_code", None) or getattr(exc, "code", None)
    return status == 400 or bool(re.search(r"\b400\b|thinking|reasoning_effort", str(exc), re.IGNORECASE))


def refuse(provider: str, model: str, error: object) -> None:
    """The service does not take a level for this model: the call is made again without it."""
    _refused.add((provider, model))
    logger.warning("[🔄] event=thinking_level_refused provider=%s model=%s retry=without error=%s", provider, model,
                   str(error)[:160])


# ── what the page shows ──────────────────────────────────────────────────────

def view(client: str, session: str) -> dict:
    """The button «model and level»: who answers now, what was picked, the models already set up, each with its levels."""
    from hestia_common.i18n import t as tr
    from core.services import llm_chains, model_choice
    chosen = read_pick(client, session)
    seen: set[tuple[str, str]] = set()
    rows: list[dict] = []
    for chain in ("chat", "strong", "code"):
        for step in llm_chains.steps_of(chain):
            key = (step["provider"], step["model"])
            if key in seen:
                continue
            seen.add(key)
            rows.append(_row(model_choice._step(step)))
    if chosen["model"] and (chosen["provider"], chosen["model"]) not in seen:    # taken off the lists after the pick
        rows.append(_row(model_choice._step({"provider": chosen["provider"], "model": chosen["model"]})))
    with picked({}):
        auto = llm_chains.first_step("oracle.general")
    with picked(chosen):
        now = llm_chains.first_step("oracle.general")
    return {"models": rows, "pick": {**chosen, "id": f"{chosen['provider']}/{chosen['model']}" if chosen["model"] else ""},
            "automatic": f"{auto['provider']}/{auto['model']}" if auto else "",
            "now": f"{now['provider']}/{now['model']}" if now else "",
            "level_labels": {v: tr(f"level::{LABELS[v]}") for v in ORDER}}


def _row(step: dict) -> dict:
    return {"id": f"{step['provider']}/{step['model']}", "label": step["model_label"], "service": step["provider_label"],
            "available": step["available"] and not step["exhausted_until"], "detail": step["detail"],
            "until": step["exhausted_until"], "busy": step["busy"], "levels": levels(step["provider"], step["model"])}
