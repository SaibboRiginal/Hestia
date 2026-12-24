"""Areas of a memory (food, clothing, work…) — by meaning, no LLM.

The areas are the setting ``oracle.memory.preference_domains`` (Settings → Oracle → Memory). A memory goes in the area
whose description is nearest to it, and in those as near as that one: no fixed number, because each memory model has
its own scale (dossier docs/work/2026-12-24-memory-by-meaning). «general» = how to treat the owner and who they are.
"""
from __future__ import annotations

import logging
import statistics
from typing import Callable

logger = logging.getLogger(f"hestia_oracle.{__name__}")

GENERAL = "general"

def _settings():
    from core.services import oracle_settings  # lazy: settings import the provider registry
    return oracle_settings


def _parse_domains() -> dict[str, str]:
    """Current preference domains (setting; default = ``oracle_settings.DEFAULT_PREFERENCE_DOMAINS``)."""
    return _settings().preference_domains()


# ── Cosine similarity (pure Python, no numpy dependency) ────────────────────

def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _norm(v: list[float]) -> float:
    return sum(x * x for x in v) ** 0.5


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    na, nb = _norm(a), _norm(b)
    if na == 0.0 or nb == 0.0:
        return 0.0
    return _dot(a, b) / (na * nb)


# ── Domain classifier ───────────────────────────────────────────────────────

_AS_NEAR = 0.5       # deviations of the similarities: an area this close to the nearest one counts too
_CLEARLY = 0.25       # «general» goes with every answer: it must be nearer than the others by this
_MOST_AREAS = 3


class PreferenceDomainClassifier:
    """Areas of a memory. The vectors of the descriptions are kept, one set per model, and made again when the areas
    or the model change."""

    def __init__(self, embed_fn: Callable[[str], list[float]],
                 embed_with_fn: Callable[[str, str], list[float]] | None = None) -> None:
        self._embed = embed_fn
        # The areas must be read by the model that read the memory (the embedding chain can fall back to another one).
        self._embed_with = embed_with_fn
        self._domain_embeddings: dict[str, list[list[float]]] = {}      # one vector per description
        self._warmed_for: dict[str, str] = {}
        self._warmed_model = ""

    def _warm(self, model: str = "") -> None:
        """Vectors of the descriptions made by *model*."""
        domains = _parse_domains()
        if domains == self._warmed_for and model == self._warmed_model:
            return
        made: dict[str, list[list[float]]] = {}
        for key in sorted(domains):
            parts = [p.strip() for p in str(domains.get(key) or key).split(";") if p.strip()]
            try:
                made[key] = [self._embed_with(model, p) if model and self._embed_with else self._embed(p) for p in parts]
            except Exception as exc:
                logger.warning("[🔄] event=pref_domain_embedding_failed domain=%s error=%s", key, exc)
                made[key] = []
        self._domain_embeddings = made
        self._warmed_model = model
        # An area without a vector matches nothing now, and the next memory makes the vectors again.
        self._warmed_for = dict(domains) if all(all(v) for v in made.values()) else {}

    def classify(self, text: str, vector: list[float] | None = None) -> list[str]:
        """Areas of *text*, the nearest first (*vector*: already made, with its ``model``). «general» when no model
        answers."""
        clean = str(text or "").strip()
        if not clean:
            return [GENERAL]
        if vector is None:
            try:
                vector = self._embed(clean)
            except Exception as exc:
                logger.warning("[🔄] event=pref_embedding_failed error=%s fallback=general", exc)
                return [GENERAL]
        if not vector:
            return [GENERAL]
        self._warm(getattr(vector, "model", "") if self._embed_with else "")
        alike = {key: max(cosine_similarity(vector, v) for v in made)
                 for key, made in self._domain_embeddings.items() if any(made)}
        if not alike:
            return [GENERAL]
        deviation = statistics.pstdev(alike.values())
        if GENERAL in alike:
            alike[GENERAL] -= _CLEARLY * deviation
        ranked = sorted(alike.items(), key=lambda kv: (-kv[1], kv[0]))
        bar = ranked[0][1] - _AS_NEAR * deviation
        areas = [key for key, sim in ranked if sim >= bar][:_MOST_AREAS]
        logger.debug("event=pref_domains_assigned text_len=%d domains=%s", len(clean), areas)
        return areas
