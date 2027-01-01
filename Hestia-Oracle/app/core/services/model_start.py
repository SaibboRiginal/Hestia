"""The lists of models before the owner touches them (dossier ``docs/work/2026-12-24-clear-model-choice`` part 3).

Connecting a service is all a new home has to do: every list still untouched is filled with the models of what is
connected, a suited one for each job. ``auto: true`` on a chain = written here, so the next service connected can
change it again; the first edit on the page (``model_choice.save``) takes the mark away and the list is the owner's.
A list chosen before (an older home, the older «brain mode») is never touched.
"""
from __future__ import annotations

import logging
from typing import Any

from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_oracle.model_start")

# Which of Claude's sizes suits a job, «sonnet» where it is not written: a word of the model's name, never a whole name (the list is Anthropic's).
# The biggest one is never chosen in the owner's place: it uses up the subscription (his words, 25/12/2026).
CLAUDE_FOR = {"fast": "haiku"}
EYES = "gemma4:e4b"          # the light local model that also sees pictures (it is in ``llm_setup.CATALOG``)
LOCAL_FIRST_VRAM = 8         # from here the graphics card does the background work by itself, without using quotas


def _untouched(name: str, chain: dict) -> bool:
    """Nobody chose this list: filled here, or still the one Hestia is born with."""
    from core.services import external_agent, llm_chains
    if chain.get("auto"):
        return True
    if chain.get("set") or external_agent.settings_now()["mode"] == "external":
        return False
    return chain["steps"] == llm_chains.DEFAULT_CHAINS.get(name, {}).get("steps")


def _local_chat(service: dict, job: str, cloud: bool) -> list[str]:
    """The model of a program at home for *job*: one already there that suits the computer, else the one to download."""
    from core.services import llm_providers, llm_setup, model_library
    name = service["name"]
    if service["type"] != "ollama":
        return llm_providers.list_models(name, "chat")[:1]
    base, hw = llm_providers.url(name), model_library.hardware(name)      # {} on another computer: never measured
    here = llm_setup._ollama_models(base, hw.get("vram_gb") or 0) or []
    if job == "vision":
        here = [m for m in here if "vision" in (llm_providers.ollama_caps(base, m["model"]) or ())]
    fits = {word: [m["model"] for m in here if model_library.fit(m["size_gb"], hw) == word] for word in ("ok", "slow", "")}
    good = fits["ok"] or fits["slow"] or fits[""]
    if good:
        return good[:1]
    if cloud and (job == "vision" or name != "ollama"):
        return []                                         # the cloud does it: nothing heavy to download for this
    if job == "vision":
        size = next(m["size_gb"] for tier in llm_setup.CATALOG for m in tier["chat"] if m["model"] == EYES)
        return [] if model_library.fit(size, hw) in ("heavy", "disk") else [EYES]
    advice = llm_setup.recommend(hw.get("vram_gb") or 0, hw.get("ram_gb") or 0)["model"]
    return [advice] if advice else []


def _cloud_chat(service: dict, job: str) -> list[str]:
    """One or two models of a cloud service for *job*, among the ones it lists now."""
    from core.services import llm_chains, llm_providers, llm_setup
    listed = llm_providers.list_models(service["name"], "chat")
    if service["type"] in ("claude_cli", "anthropic"):
        return ([m for m in listed if CLAUDE_FOR.get(job, "sonnet") in m] or listed)[:1]
    born = [s["model"] for s in llm_chains.DEFAULT_CHAINS.get(job, {}).get("steps", []) if s["provider"] == service["name"]]
    return [m for m in born if m in listed] or llm_setup.recommended(service["name"], listed)


def _memory(ready: list[dict], hw: dict) -> list[dict]:
    """One model only: vectors of two models are not comparable."""
    from core.services import llm_providers, model_library
    ollama = next((s for s in ready if s["name"] == "ollama"), None)
    advice = [m["model"] for m in model_library.recommended_memory(hw)]
    for service in ([ollama] if ollama else []) + [s for s in ready if s is not ollama]:
        listed = llm_providers.list_models(service["name"], "embedding")
        model = next((m for m in advice if m in listed), listed[0] if listed else advice[0] if service is ollama else "")
        if model:
            return [{"provider": service["name"], "model": model}]
    return []


def _suited(name: str, ready: list[dict], hw: dict) -> list[dict]:
    """The steps the connected services give to the list *name*."""
    from core.services import llm_chains, model_choice
    if name == llm_chains.EMBEDDING_CHAIN:
        return _memory(ready, hw)
    home, cloud = [s for s in ready if s["local"]], [s for s in ready if not s["local"]]
    job = "strong" if name == "cloud" else name if name in model_choice.JOBS else "fast"
    far = [{"provider": s["name"], "model": m} for s in cloud for m in _cloud_chat(s, job)]
    if job == "fast":                                     # it runs all day: the services with a free part first
        far.sort(key=lambda s: s["provider"] not in model_choice.FREE)
    near = [] if name == "cloud" else [{"provider": s["name"], "model": m} for s in home for m in _local_chat(s, job, bool(far))]
    return near + far if job == "fast" and (hw.get("vram_gb") or 0) >= LOCAL_FIRST_VRAM else far + near


def advice(name: str) -> list[dict]:
    """What would answer for a list left empty, among the services that are ready now."""
    from core.services import model_choice, model_library
    ready = [s for s in model_choice.services() if s["ready"]]
    return _suited(name, ready, model_library.hardware()) if ready else []


def fill() -> bool:
    """Write the untouched lists from the services that answer now. True when something changed."""
    from core.services import llm_chains, model_choice, model_library, oracle_settings
    chains = llm_chains.chains()
    names = [n for n in [*model_choice.JOBS, "cloud"] if n in chains and _untouched(n, chains[n])]
    ready = [s for s in model_choice.services() if s["ready"]] if names else []
    if not ready:
        return False
    hw = model_library.hardware()
    new = {}
    for name in names:
        chain = chains[name]
        if name == llm_chains.EMBEDDING_CHAIN and chain["steps"] \
                and model_choice.state(chain["steps"][0]["provider"], chain["steps"][0]["model"])[0]:
            continue                                      # it works: another model would read every memory again
        steps = _suited(name, ready, hw)
        # A job nothing here can do stays without a model: the list Hestia is born with would download gigabytes that a
        # small computer cannot run.
        if (steps or name in model_choice.JOBS and name != llm_chains.EMBEDDING_CHAIN) and steps != chain["steps"]:
            new[name] = {"label": chain["label"], "steps": steps, "set": True, "auto": True}
    if not new:
        return False
    model_choice._put(oracle_settings.CHAINS_KEY, {**chains, **new})
    logger.info("event=models_lists_filled lists=%s services=%s", ",".join(new), ",".join(s["name"] for s in ready))
    return True


def confirm() -> dict[str, Any]:
    """«Next» of the guided setup: the lists stay as they are, the local models chosen and not here yet start to
    download. ``ok`` false when nobody could answer the owner."""
    from core.services import llm_chains, llm_setup, model_choice
    ready = {s["name"]: s for s in model_choice.services() if s["ready"]}
    coming: set[tuple[str, str]] = set()
    for row in model_choice.JOBS:
        use = "embedding" if row == llm_chains.EMBEDDING_CHAIN else "chat"
        for step in llm_chains.steps_of(row):
            pair = (step["provider"], step["model"])
            if pair in coming or ready.get(pair[0], {}).get("type") != "ollama" or model_choice.state(*pair)[0]:
                continue
            if llm_setup.pull(step["model"], step["provider"], use=use).get("ok"):
                coming.add(pair)
    talk = llm_chains.steps_of("chat")
    if not any((s["provider"], s["model"]) in coming or (s["provider"] in ready and model_choice.state(s["provider"], s["model"])[0])
               for s in talk):
        return {"ok": False, "detail": tr("Connect at least one service, or a program on your computer: without a model I can't answer you.")}
    return {"ok": True, "detail": llm_setup.summary({"chat": {"steps": talk}}), "downloads": len(coming)}
