"""The page «Models»: one row per job, each with its ordered list of models from any service or computer (dossier
``docs/work/2026-12-24-clear-model-choice`` part 2).

A row is a chain (``llm_chains``) under the name of its job; nothing else is stored. ``set: true`` on a chain = the
owner wrote this list here, so it alone decides who answers (the older «brain mode» no longer adds a model to it). A
single use can get a list of its own: a chain ``use.<use case>`` plus its override.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from hestia_common.i18n import t as tr  # fixed texts in the owner's language
from hestia_common.secret_hint import SAVED, saved_hint

logger = logging.getLogger("hestia_oracle.model_choice")

# chain → (label, help, icon, words the assistant's tool accepts)
JOBS: dict[str, tuple[str, str, str, str]] = {
    "chat": ("Talking with you", "The answers of every day", "chat", "talk"),
    "strong": ("Hard questions", "When I have to think it over", "clock", "thinking"),
    "code": ("Writing code", "When you ask me to add or fix a function", "code", "code"),
    "vision": ("Photos and documents", "Clothes, receipts, PDF", "camera", "photos"),
    "fast": ("What I do on my own", "Notices, evening recap, email, expenses", "zap", "background"),
    "embedding": ("Finding memories again", "A special model, made only to search", "bookmark", "memory"),
}
OWN = "use."
# Cloud services offered by «Connect» (the ones of ``DEFAULT_PROVIDERS`` first). Only names and public addresses.
PRESETS: dict[str, dict[str, str]] = {
    "claude": {"type": "claude_cli", "label": "Claude (subscription)", "url": ""},
    "gemini": {"type": "gemini", "label": "Gemini", "url": ""},
    "deepseek": {"type": "openai", "label": "DeepSeek", "url": "https://api.deepseek.com/v1"},
    "claude-api": {"type": "anthropic", "label": "Claude (API key)", "url": ""},
    "openai": {"type": "openai", "label": "OpenAI", "url": "https://api.openai.com/v1"},
    "openrouter": {"type": "openai", "label": "OpenRouter", "url": "https://openrouter.ai/api/v1"},
    "groq": {"type": "openai", "label": "Groq", "url": "https://api.groq.com/openai/v1"},
    "mistral": {"type": "openai", "label": "Mistral", "url": "https://api.mistral.ai/v1"},
}
FREE = ("gemini", "groq", "openrouter")          # a free part without a card: listed first, with the mark
KEY_LINKS = {"gemini": "https://aistudio.google.com/apikey", "deepseek": "https://platform.deepseek.com/api_keys",
             "claude-api": "https://console.anthropic.com/settings/keys", "openai": "https://platform.openai.com/api-keys",
             "openrouter": "https://openrouter.ai/keys", "groq": "https://console.groq.com/keys",
             "mistral": "https://console.mistral.ai/api-keys"}
ONCE = "Copy the key and paste it here: they show it only once."
FREE_SIGN_IN = "Sign in, also with your Google account: no card is needed."
# What to choose where the key is created, step by step (the same part of the voice services: Echo ``KEY_STEPS``).
KEY_STEPS: dict[str, tuple[str, ...]] = {
    "gemini": ("Sign in with your Google account: no card is needed.", "Press «Create API key» and choose your project, or let it create one: there is no permission to set.",
               "Copy the key and paste it here."),
    "groq": (FREE_SIGN_IN, "Press «Create API Key», give it any name, leave «No expiration».", ONCE),
    "openrouter": (FREE_SIGN_IN, "Press «New Key», give it any name: spending limit and expiry can stay empty.", ONCE),
    "deepseek": ("It is paid by use: first add some credit in «Top up».", "Create a new key and give it any name: there is no permission to set.", ONCE),
    "openai": ("It is paid by use: first add some credit in «Billing».", "Press «Create new secret key» and leave the permissions on «All».", ONCE),
    "claude-api": ("It is paid by use, apart from the subscription: first add some credit in «Billing».", "Press «Create Key», give it any name and leave the default workspace.", ONCE),
    "mistral": ("Sign in and choose a plan: the free one, «Experiment», asks for your phone number and no card.", "Press «New key», give it any name; the expiration can stay empty.", ONCE),
}


class ChoiceError(ValueError):
    """A refused choice: the message is shown as it is."""

    def __init__(self, text: str, status: int = 400):
        super().__init__(text)
        self.status = status


# ── reading ──────────────────────────────────────────────────────────────────

def _step(step: dict) -> dict:
    from datetime import datetime
    from core.services import llm_chains, service_rules, thinking_levels
    from core.services.model_names import model_label, provider_label
    provider, model = step["provider"], step["model"]
    ok, detail = state(provider, model)
    own = service_rules.block(provider, model, uses_card=False).get("until", 0.0)      # the limit he set himself
    until = max(llm_chains.exhausted_until(provider, model), own)
    offered = thinking_levels.levels(provider, model) if ok else []
    return {"provider": provider, "model": model, "thinking": _level(step, offered), "levels": offered,
            "model_label": model_label(provider, model), "provider_label": provider_label(provider),
            "available": ok, "detail": "" if ok else why_not(provider, detail),
            "exhausted_until": datetime.fromtimestamp(until).isoformat(timespec="minutes") if until else "",
            "own_limit": bool(own), "busy": service_rules.taken_by(provider) if ok else ""}


def _level(step: dict, offered: list[str]) -> str:
    """The thinking level a model of a list has, as the page shows it: lists written before the levels said only yes or no."""
    from core.services import thinking_levels
    raw = str(step.get("thinking") or "")
    if raw == "false":
        return "none"
    if raw == "true":
        return thinking_levels.nearest("high", offered)
    return raw


def state(provider: str, model: str = "") -> tuple[bool, str]:
    """Whether it can answer now; a program at home that is off cannot, whatever its settings say."""
    from core.services import llm_providers
    ok, detail = llm_providers.available(provider, model)
    if ok and llm_providers.type_of(provider) in ("ollama", "openai") and llm_providers.is_local(provider):
        if not llm_providers.awake(provider):
            return False, tr("The program is off.")
    if ok and llm_providers.silent(provider):
        return False, tr("It does not answer now: I try it again by myself.")
    if ok and llm_providers.refused(provider):
        subscription = llm_providers.type_of(provider) == "claude_cli"
        return False, tr("The key is not valid.") if subscription or llm_providers.api_key(provider) else tr("The key is missing.")
    return ok, detail


def why_not(provider: str, detail: str) -> str:
    """Why a service does not answer, in words a person reads."""
    from core.services import llm_providers
    ptype = llm_providers.type_of(provider)
    if not ptype:
        return tr("This service is no longer connected.")
    if llm_providers.refused(provider):
        return detail
    if ptype == "claude_cli":
        return tr("The code of the subscription is missing.")
    if ptype == "llamacpp":
        return tr("The program is off.")
    if not llm_providers.url(provider) and ptype == "openai":
        return tr("The address is missing.")
    if not llm_providers.is_local(provider) and not llm_providers.api_key(provider):
        return tr("The key is missing.")
    return detail


def _uses() -> dict[str, list[dict]]:
    """Chain → the declared uses it serves, each with the name people read."""
    from core.services import llm_chains
    from core.services.model_names import module_name, use_label
    out: dict[str, list[dict]] = {}
    for row in llm_chains.usecases_view():
        if row["id"].startswith("agent."):
            label = module_name(row["module"])
        else:
            label = use_label(row["id"])
        out.setdefault(row["effective_chain"], []).append({"id": row["id"], "label": label, "help": tr(row.get("help") or "")})
    return out


def rows() -> list[dict]:
    from core.services import llm_chains
    chains, uses, seen, out = llm_chains.chains(), _uses(), set(), []
    for name in [*JOBS, *[c for c in chains if c not in JOBS]]:
        chain = chains.get(name)
        if chain is None or name in seen:
            continue
        seen.add(name)
        served = uses.get(name, [])
        own = name.startswith(OWN)
        if name not in JOBS and not served:
            continue          # a list nobody uses says nothing to the owner
        steps = [_step(s) for s in llm_chains.steps_of(name)]
        if name in JOBS:
            label, help_, icon, _ = JOBS[name]
            label, help_ = tr(label), tr(help_)
        elif len(served) == 1:
            label, help_, icon = served[0]["label"], served[0]["help"], "settings"
        else:
            label, help_, icon = tr(chain["label"]), ", ".join(u["label"] for u in served), "settings"
        out.append({"id": name, "label": label, "help": help_, "icon": icon, "own": own, "job": name in JOBS,
                    "use": "embedding" if name == llm_chains.EMBEDDING_CHAIN else "chat", "uses": served,
                    "steps": steps, **({} if steps else {"advice": _advice(name)})})
    return out


def level_names() -> dict[str, str]:
    from core.services import thinking_levels
    return {v: tr(f"level::{thinking_levels.LABELS[v]}") for v in thinking_levels.ORDER}


def _advice(name: str) -> dict | None:
    """What would fill an empty list now: a model of a connected service (``here``: it only has to be added; else it is
    downloaded first). None = nothing connected can do this job."""
    from core.services import model_start
    from core.services.model_names import model_label, provider_label
    step = next(iter(model_start.advice(name)), None)
    return step and {**step, "model_label": model_label(step["provider"], step["model"]),
                     "provider_label": provider_label(step["provider"]), "here": state(step["provider"], step["model"])[0]}


def services() -> list[dict]:
    """Every connected or known service: what it is, whether it can answer, what can be configured. Never a key."""
    from core.services import llm_chains, llm_providers, service_rules
    from core.services.model_names import provider_label
    known, order = llm_providers.providers(), list(PRESETS)
    names = sorted([*known, *[p for p in PRESETS if p not in known]],
                   key=lambda n: (not llm_providers.is_local(n), order.index(n) if n in order else len(order)))
    in_lists: dict[str, list[str]] = {}
    for chain in llm_chains.chains().values():
        for step in chain["steps"]:
            in_lists.setdefault(step["provider"], []).append(step["model"])
    out = []
    for name in names:
        prov = known.get(name)
        ptype = (prov or PRESETS[name])["type"]
        ok, detail = state(name) if prov else (False, "")
        local = llm_providers.is_local(name) if prov else False
        if ptype == "llamacpp" and not ok and name not in in_lists:
            continue          # the program of who compiles Hestia with it: where it is not there, nothing can install it
        cloud = not local
        key_set = bool(prov) and (llm_providers.claude_token_set() if ptype == "claude_cli" else bool(llm_providers.api_key(name)))
        hint = "" if not key_set else SAVED if ptype == "claude_cli" else saved_hint(llm_providers.api_key(name))
        # a preset of the cloud without its key cannot answer; an address the owner added may need none
        ready = ok and (local or key_set or ptype == "claude_cli" or name not in PRESETS)
        out.append({"name": name, "label": provider_label(name) if prov else tr(PRESETS[name]["label"]), "type": ptype,
                    "local": local, "saved": bool(prov), "ready": ready, "key_set": key_set, "key_hint": hint,
                    "needs": "code" if ptype == "claude_cli" else "key" if cloud else "address",
                    "detail": "" if ready else why_not(name, detail) if prov else tr("The key is missing."),
                    "url": llm_providers.url(name) if prov and ptype in ("ollama", "openai", "llamacpp", "anthropic") else "",
                    "key_link": KEY_LINKS.get(name, ""), "key_steps": [tr(s) for s in KEY_STEPS.get(name, ())], "free": name in FREE, "lists": ptype == "claude_cli",
                    "paused": service_rules.paused(name, list(dict.fromkeys(in_lists.get(name, [])))) if ready else {}})
    return out


def view() -> dict:
    return {"rows": rows(), "services": services(), "level_labels": level_names()}


# ── writing ──────────────────────────────────────────────────────────────────

def _clean(steps: Any) -> list[dict]:
    from core.services import llm_providers, thinking_levels
    out: list[dict] = []
    for s in steps if isinstance(steps, list) else []:
        provider, model = str((s or {}).get("provider") or "").strip().lower(), str((s or {}).get("model") or "").strip()
        if not provider or not model or any(o["provider"] == provider and o["model"] == model for o in out):
            continue
        if not llm_providers.get(provider):
            raise ChoiceError(tr("This service is no longer connected."))
        step = {"provider": provider, "model": model}
        if str(s.get("thinking") or "") in (*thinking_levels.ORDER, "true", "false"):
            step["thinking"] = str(s["thinking"])
        out.append(step)
    if not out:
        raise ChoiceError(tr("At least one model is needed: add another one first."))
    return out


def with_steps(row: str, steps: Any) -> dict:
    """The whole value of ``oracle.chains`` with *row*'s list replaced (what is saved or proposed)."""
    from core.services import llm_chains
    chains = llm_chains.chains()
    if row not in chains:
        raise ChoiceError(tr("I don't know this list."), 404)
    return {**chains, row: {"label": chains[row]["label"], "steps": _clean(steps), "set": True}}


def _put(key: str, value: dict) -> None:
    from core.services import oracle_settings
    if not oracle_settings.settings.put(key, value, actor="user", reason=tr("Page Models")):
        raise ChoiceError(tr("The settings did not accept the choice."), 502)
    oracle_settings.settings.took(key, value)       # Themis pushes it back a moment later: the page reads it now


def save(row: str, steps: Any) -> None:
    from core.services import oracle_settings
    _put(oracle_settings.CHAINS_KEY, with_steps(row, steps))
    logger.info("event=models_row_saved row=%s steps=%d", row, len(steps))


def _overrides() -> dict:
    from core.services import oracle_settings
    value = oracle_settings.settings.get(oracle_settings.USECASES_KEY)
    return {k: dict(v) for k, v in value.items() if isinstance(v, dict)} if isinstance(value, dict) else {}


def give_own(use_case: str) -> str:
    """A list only for *use_case*, starting as a copy of the one it uses now. Returns the new row."""
    from core.services import llm_chains, oracle_settings
    use_case = str(use_case or "").strip().lower()
    if use_case not in llm_chains.declared_usecases() or use_case == "oracle.embedding":
        raise ChoiceError(tr("I don't know this use."), 404)
    row = OWN + use_case
    chains = llm_chains.chains()
    steps = llm_chains.steps_of(llm_chains.usecase_config(use_case)["chain"])
    _put(oracle_settings.CHAINS_KEY, {**chains, row: {"label": use_case, "steps": [dict(s) for s in steps], "set": True}})
    _put(oracle_settings.USECASES_KEY, {**(o := _overrides()), use_case: {**o.get(use_case, {}), "chain": row}})
    return row


def drop_own(row: str) -> None:
    """The use goes back to the list of its job."""
    from core.services import llm_chains, oracle_settings
    if not row.startswith(OWN):
        raise ChoiceError(tr("This list cannot be removed."))
    use_case, overrides = row[len(OWN):], _overrides()
    entry = {k: v for k, v in overrides.pop(use_case, {}).items() if k != "chain"}
    _put(oracle_settings.USECASES_KEY, {**overrides, **({use_case: entry} if entry else {})})
    _put(oracle_settings.CHAINS_KEY, {k: v for k, v in llm_chains.chains().items() if k != row})


def save_service(name: str, label: str = "", url: str = "", kind: str = "") -> str:
    """Add a service (a preset, a program found at home with its *kind*, or an address that speaks the usual standard) or
    change its name and address."""
    from core.services import llm_providers, oracle_settings
    name = re.sub(r"[^a-z0-9_-]+", "-", str(name or label or "").strip().lower()).strip("-")[:40]
    if not name:
        raise ChoiceError(tr("Give it a name."))
    provs = {n: {k: p[k] for k in ("type", "label", "url")} for n, p in llm_providers.providers().items()}
    born = provs.get(name) or PRESETS.get(name) or (llm_providers.DEFAULT_PROVIDERS.get(name) if name == kind else None)
    entry = dict(born or {"type": kind if kind in ("ollama", "openai") else "openai", "label": label or name, "url": ""})
    if label.strip():
        entry["label"] = label.strip()[:60]
    url = url.strip()
    if url and entry["type"] == "ollama" and url.rstrip("/") == llm_providers.ollama_host():
        url = ""              # the one of this computer: its address is the infrastructure's, never written down
    if url and not re.fullmatch(r"https?://[^\s]+", url):
        raise ChoiceError(tr("The address starts with http:// or https://"))
    if url or name in provs:
        entry["url"] = url if url != llm_providers.url(name) or entry.get("url") else entry.get("url", "")
    if entry["type"] == "openai" and not entry["url"]:
        raise ChoiceError(tr("The address is missing."))
    _put(oracle_settings.PROVIDERS_KEY, {**provs, name: entry})
    return name


def drop_service(name: str) -> None:
    """Remove a service and its models from every list. A list it held alone stays empty and untouched: what is
    connected, now or later, fills it (``model_start.fill``)."""
    from core.services import llm_chains, llm_providers, oracle_settings
    provs = {n: {k: p[k] for k in ("type", "label", "url")} for n, p in llm_providers.providers().items()}
    if name not in provs or len(provs) < 2:
        raise ChoiceError(tr("This service is no longer connected."), 404)
    chains, changed = llm_chains.chains(), False
    for chain in chains.values():
        kept = [s for s in chain["steps"] if s["provider"] != name]
        if len(kept) == len(chain["steps"]):
            continue
        chain["steps"], changed = kept, True
        if not kept:
            chain.update(set=True, auto=True)
    if changed:
        _put(oracle_settings.CHAINS_KEY, chains)
    _put(oracle_settings.PROVIDERS_KEY, {n: p for n, p in provs.items() if n != name})


# ── asked in words (tool ``models_choose``) ──────────────────────────────────

CHOOSE = ("Choose which AI model does a kind of work, from any connected service, local or cloud (e.g. «for the code use "
          "Opus, then Gemini»). It only proposes: the owner confirms on the card.")
CHOOSE_PARAMETERS = {
    "type": "object",
    "properties": {
        "job": {"type": "string", "enum": [j[3] for j in JOBS.values()],
                "description": "talk = the conversation; background = notices, recap, email; memory = finding memories"},
        "models": {"type": "array", "items": {"type": "string"},
                   "description": "The models as the owner calls them, in order: the first answers, the others replace it"}},
    "required": ["job", "models"]}
IN_USE = "Which AI models do each kind of work now, in order, and the ones that could be chosen from the connected services."


def names() -> dict[str, list[str]]:
    """Service → the names of its models, of the services that answer (what can be chosen)."""
    from core.services import llm_providers
    return {s["label"]: [o["label"] for o in llm_providers.model_options(s["name"], "")][:40]
            for s in services() if s["ready"]}


def in_use() -> dict:
    return {"jobs": [{"job": r["label"], "models": [f"{s['model_label']} ({s['provider_label']})"
                                                    + ("" if s["available"] else " · not available") for s in r["steps"]]}
                     for r in rows()], "can_choose": names()}


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+|\d+", str(text or "").lower()))


def find(text: str, use: str = "chat") -> dict | None:
    """The model somebody names in words («Opus», «gemini flash», «qwen3 14b on the pc») among the ready services."""
    from core.services import llm_providers
    from core.services.model_names import provider_label
    want, best = _words(text), (0.0, None)
    for svc in services():
        if not svc["ready"]:
            continue
        for opt in llm_providers.model_options(svc["name"], use):
            name = _words(opt["label"]) | _words(opt["value"])
            hit = want & name
            if not hit:
                continue
            score = len(hit) + 0.5 * len(want & _words(provider_label(svc["name"])) - hit) - 0.01 * len(name)
            if score > best[0]:
                best = (score, {"provider": svc["name"], "model": opt["value"], "label": opt["label"]})
    return best[1]


def wish(job: str, models: list[str]) -> tuple[dict, str]:
    """``(new oracle.chains, the change in words)`` for «for the code use Opus, then Gemini»: the named models go first,
    in that order, the ones already there stay after them."""
    from core.services import llm_chains
    low = str(job or "").strip().lower()
    row = next((c for c, j in JOBS.items() if low in (c, j[3])), "")
    if not row:
        raise ChoiceError(f"unknown job, one of: {', '.join(j[3] for j in JOBS.values())}")
    use = "embedding" if row == llm_chains.EMBEDDING_CHAIN else "chat"
    found = []
    for text in models:
        hit = find(text, use)
        if hit is None:
            raise ChoiceError(tr("I don't find «{0}» among the connected services.", text), 404)
        found.append(hit)
    if not found:
        raise ChoiceError("models: name at least one")
    steps = [{"provider": f["provider"], "model": f["model"]} for f in found]
    rest = [s for s in llm_chains.steps_of(row) if not any(s["provider"] == n["provider"] and s["model"] == n["model"] for n in steps)]
    return with_steps(row, steps + rest), tr("{0}: {1}", tr(JOBS[row][0]), ", ".join(f["label"] for f in found))
