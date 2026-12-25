"""Names a person reads for models, services and uses (dossier ``docs/work/2026-12-24-clear-model-choice``).

The site never shows an id: ``claude-opus-5-6`` is «Opus 5.6», the block ``claude`` is «Claude (subscription)», the use
``athena.recap`` is «Thoughts · daily recap». Every page of the brain takes its names from here.
"""
from __future__ import annotations

import re

from hestia_common.i18n import t as tr  # fixed texts in the owner's language

_CLAUDE = re.compile(r"^(?:claude-)?(?P<family>[a-z]+)-(?P<major>\d{1,2})(?:-(?P<minor>\d{1,2}))?(?:-\d{8})?(?P<long>\[1m\])?$")
_CLAUDE_SHORT = re.compile(r"^(?P<family>opus|sonnet|haiku|fable)(?P<long>\[1m\])?$")
_GEMINI = re.compile(r"^gemini-(?P<rest>[a-z0-9.\-]+)$")
_CLAUDE_TYPES = ("claude_cli", "anthropic")


def _claude(model: str) -> str:
    low = model.lower()
    short = _CLAUDE_SHORT.match(low)
    if short:
        from core.services import claude_program
        known = claude_program.known_id(low)
        if known and known != low:
            return _claude(known)
        return short["family"].capitalize() + (" · 1M" if short["long"] else "")
    m = _CLAUDE.match(low)
    if not m:
        return ""
    number = m["major"] + (f".{m['minor']}" if m["minor"] else "")
    return f"{m['family'].capitalize()} {number}" + (" · 1M" if m["long"] else "")


def model_label(provider: str, model: str) -> str:
    """«Opus 5.6», «Gemini Flash», «Gemini 2.5 Pro»; a local model keeps the name it was downloaded with."""
    from core.services import llm_providers
    model = str(model or "")
    ptype = llm_providers.type_of(provider) if provider else ""
    if ptype in _CLAUDE_TYPES or model.lower().startswith("claude-"):
        name = _claude(model)
        if name:
            return name
    gem = _GEMINI.match(model.lower())
    if gem:
        words = [w for w in gem["rest"].split("-") if w != "latest"]
        return "Gemini " + " ".join(w if w[0].isdigit() else w.capitalize() for w in words)
    if ptype == "llamacpp" and model == "locale":
        return tr("The model it has open")
    return model


def model_note(provider: str, model: str) -> str:
    """One short line on what a model is good at ("" = nothing to say)."""
    from core.services import llm_providers
    if llm_providers.type_of(provider) not in _CLAUDE_TYPES:
        return ""
    low = str(model or "").lower()
    if "opus" in low:
        return tr("For complex work and every day")
    if "sonnet" in low:
        return tr("Faster, for simpler things")
    if "haiku" in low:
        return tr("The quickest, short answers")
    if "fable" in low:
        return tr("For the hardest challenges")
    return ""


def provider_label(name: str) -> str:
    """The name of a service block; the agents of the external brain are services too."""
    from core.services import llm_providers
    prov = llm_providers.providers().get(str(name or "").lower())
    if prov:
        return tr(prov["label"])
    if name == "codex":
        return tr("ChatGPT (subscription)")
    return tr(llm_providers.TYPES[name]) if name in llm_providers.TYPES else str(name or "")


def chain_label(name: str) -> str:
    from core.services import llm_chains
    chain = llm_chains.chains().get(str(name or ""))
    return tr(chain["label"]) if chain else ""


def use_label(use_case: str) -> str:
    """«Thoughts · daily recap»; a use nobody declared reads as the part of the assistant it belongs to."""
    from core.services import llm_chains
    from hestia_common.areas import MODULE_LABELS, module_label
    use = llm_chains.SLOTS.get(use_case, str(use_case or ""))
    if use in ("claude_code", "forge.code"):
        return tr("Development")
    entry = llm_chains.declared_usecases().get(use)
    if entry and not entry.get("undeclared"):
        return tr(entry["label"])
    module = use.split(".", 1)[0].lower()
    return tr(module_label(module)) if module in MODULE_LABELS else tr("Other")


def module_name(module: str) -> str:
    from hestia_common.areas import MODULE_LABELS
    module = str(module or "").lower()
    if module in ("forge", "code"):
        module = "hephaestus"
    if module == "agent":
        module = "oracle"
    return tr(MODULE_LABELS[module]) if module in MODULE_LABELS else tr("Other")


def named(row: dict) -> dict:
    """*row* plus the names of the ids it holds (``…_label``), for the pages; the ids stay for the calls back."""
    out = dict(row)
    provider = str(row.get("provider") or "")
    if row.get("model"):
        out["model_label"] = model_label(provider, str(row["model"]))
    if provider:
        out["provider_label"] = provider_label(provider)
    if row.get("chain"):
        out["chain_label"] = chain_label(str(row["chain"]))
    if row.get("use_case"):
        out["use_label"] = use_label(str(row["use_case"]))
    if row.get("module"):
        out["module_label"] = module_name(str(row["module"]))
    return out


def tool_label(tool: str) -> str:
    """What a tool does, in a few words; an unknown one reads as a plain action, never as its id."""
    from hestia_common import i18n
    text = i18n.tool_summary(tool, i18n.current()).split(". ")[0].strip(" .")
    if not text:
        return tr("An action")
    return text if len(text) <= 60 else text[:59].rsplit(" ", 1)[0] + "…"


def turn_named(turn: dict) -> dict:
    """A recent chat turn with the names of its model, areas and tools."""
    from hestia_common.areas import area
    out = named(turn)
    out["areas"] = list(dict.fromkeys(tr(area(d)["label"]) for d in turn.get("domains") or [] if area(d)["key"] != "other"))
    out["tools"] = [{**t, "label": tool_label(t.get("tool", ""))} for t in turn.get("tools") or []]
    return out
