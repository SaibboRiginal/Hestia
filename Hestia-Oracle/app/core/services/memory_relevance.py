"""Which memories a turn uses (dossier docs/work/2026-12-24-memory-by-meaning).

All the owner's memories count, whatever their number. Two groups reach the prompt: the «general» ones (how to treat the
owner, who they are), always, and those that fit what they just asked. Fitting is decided by meaning, on the
similarity of the question to every memory; the bar is measured on the model in use, because each model has its own scale
(unrelated texts are 0.17 alike for one, 0.77 for another). With no model answering: by words, then the most important.
"""
from __future__ import annotations

import logging
import statistics
from dataclasses import dataclass, field
from typing import Callable, Iterable

from core.services.embedding_phrases import DOCUMENT, QUERY
from core.services.memory_intent import _fact_tokens

logger = logging.getLogger(f"hestia_oracle.{__name__}")

GENERAL = "general"
GENERAL_MAX = 15            # always in the prompt, in its fixed part
_DEVIATIONS = 1.5           # above the similarity of unrelated texts
_GAP = 0.5                  # half way between the typical memory and the best one
_SHORT_QUESTION = 4         # words: «and for tomorrow?» means nothing without the message before
_NO_TOPIC = {GENERAL, "system"}
_MOST_NAMED = 3             # more areas than these = the message was not understood

#: Question ↔ memory pairs: each question goes with its own memory and has nothing to do with the other nine.
_PAIRS = [
    ("What do I like to drink in the morning?", "Likes green tea at breakfast"),
    ("When is my brother's birthday?", "The user's brother was born on 3 June"),
    ("How much do I weigh?", "Weighs 78 kg"),
    ("Which bank do I use?", "Has an account at the city savings bank"),
    ("What is my cat called?", "The cat's name is Leo"),
    ("Where did I go on holiday?", "Spent the summer holiday in Greece"),
    ("What shoes should I buy?", "Wears size 41 shoes"),
    ("Who is my boss?", "The manager at work is Sara"),
    ("Which films do I enjoy?", "Enjoys science fiction films"),
    ("When does the rent have to be paid?", "Pays the rent on the fifth of the month"),
]


@dataclass
class Chosen:
    """Memories for one turn: ``general`` for the fixed part of the prompt, ``fitting`` for this question only."""
    general: list[str] = field(default_factory=list)
    fitting: list[str] = field(default_factory=list)
    others: int = 0                     # saved, not in the prompt

    def all(self) -> list[str]:
        return self.general + self.fitting

    def note(self) -> str:
        """Block for this turn (it changes with the question: never in the cached part of the prompt)."""
        lines = [f"- {f}" for f in self.fitting]
        if self.others:
            lines.append(f"({self.others} more memories not shown because they do not seem to fit this message: "
                         "memory.search finds them.)")
        return ("WHAT YOU REMEMBER ABOUT THIS\n" + "\n".join(lines)) if lines else ""


@dataclass(frozen=True)
class Scale:
    """How alike unrelated texts are for one model."""
    unrelated: float
    deviation: float

    @property
    def bar(self) -> float:
        return self.unrelated + _DEVIATIONS * self.deviation


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _unit(v: list[float]) -> list[float]:
    norm = _dot(v, v) ** 0.5
    return [x / norm for x in v] if norm else []


class Scales:
    """The scale of each model, measured once per process with the built-in pairs (by the keeper, in background)."""

    def __init__(self, embed_with: Callable[[str, str, str], list[float]]) -> None:
        self._embed_with = embed_with
        self._known: dict[str, Scale] = {}

    def known(self, tag: str) -> Scale | None:
        """Measured already, or None: an answer never waits for the measure (20 texts to read)."""
        return self._known.get(tag)

    def measure(self, tag: str) -> Scale | None:
        """None = the model does not answer now."""
        if tag in self._known:
            return self._known[tag]
        questions, texts = [], []
        for question, text in _PAIRS:
            q, t = _unit(self._embed_with(tag, question, QUERY)), _unit(self._embed_with(tag, text, DOCUMENT))
            if not q or not t:
                return None
            questions.append(q)
            texts.append(t)
        unrelated = [_dot(q, t) for i, q in enumerate(questions) for j, t in enumerate(texts) if i != j]
        scale = Scale(statistics.fmean(unrelated), statistics.pstdev(unrelated))
        self._known[tag] = scale
        logger.info("event=memory_scale_measured model=%s unrelated=%.3f deviation=%.3f bar=%.3f",
                    tag, scale.unrelated, scale.deviation, scale.bar)
        return scale


def fitting_ids(similarities: dict[str, float], scale: Scale | None, limit: int) -> list[str]:
    """Ids over the bar and in the upper part between the typical memory and the best one, best first. Without a
    *scale* (not measured yet) only the second rule."""
    if not similarities:
        return []
    best = max(similarities.values())
    typical = statistics.median(similarities.values())
    bar = best - _GAP * (best - typical)
    if scale is not None:
        bar = max(bar, scale.bar)
    ranked = sorted(similarities.items(), key=lambda kv: kv[1], reverse=True)
    return [i for i, s in ranked if s >= bar][:limit]


def question_of(message: str, previous: str = "", areas: Iterable[str] = ()) -> str:
    """What to compare: the message with the areas Oracle saw in it (a small model does not know that the Italian for
    «what do I put on» is about clothes); a few words («and for tomorrow?») are read with the owner's message before."""
    clean = " ".join(str(message or "").split())
    if previous and len(clean.split()) <= _SHORT_QUESTION:
        clean = f"{' '.join(str(previous).split())[:300]} {clean}".strip()
    named = [a.replace("_", " ") for a in dict.fromkeys(areas) if a not in _NO_TOPIC]
    return f"{clean} ({', '.join(named)})" if clean and 0 < len(named) <= _MOST_NAMED else clean


def areas_of(row: dict) -> list[str]:
    areas = row.get("domains")
    if isinstance(areas, list) and areas:
        return [str(a) for a in areas]
    return [str(row.get("domain") or GENERAL)]


def is_general(row: dict) -> bool:
    """A memory about how to treat the owner, or who they are: it counts in every answer."""
    return areas_of(row)[0] == GENERAL


def by_words(question: str, rows: list[dict]) -> list[dict]:
    """Memories that share words with *question*, the most shared first (stemmed: «working» finds «works»)."""
    clean = str(question or "").strip().lower()
    tokens = _fact_tokens(clean)
    scored = []
    for row in rows:
        fact = str(row.get("fact") or "").strip().lower()
        score = sum(1 for word in clean.split() if word in fact) + len(tokens & _fact_tokens(fact)) if fact else 0
        if score > 0:
            scored.append((score, row))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [row for _, row in scored]


def choose(rows: list[dict], question: str, *, similar: list[dict], tag: str, scale: Scale | None,
           limit: int) -> Chosen:
    """*rows*: every active memory, the most important first. *similar*: Archive's ranking of *question* (rows with
    ``_similarity`` and ``embedding_model``), empty when no model answers. *tag*: the model that read the question."""
    general = [r for r in rows if is_general(r)][:GENERAL_MAX]
    taken = {str(r.get("id")) for r in general}
    rest = {str(r.get("id")): r for r in rows if str(r.get("id")) not in taken}
    # The scale is measured on every memory, the general ones too: with few memories the typical one says more.
    alike = {str(r.get("id")): float(r.get("_similarity") or 0) for r in similar if r.get("embedding_model") == tag}
    if alike:
        wanted = [i for i in fitting_ids(alike, scale, limit + len(taken)) if i in rest]
        # A memory without a vector of this model (saved while it was not answering) still counts, by its words.
        blind = [r for i, r in rest.items() if i not in alike]
        wanted += [str(r.get("id")) for r in by_words(_meaningful(question), blind)]
    else:
        # By words, then the most important ones: how it worked before the vectors.
        wanted = [str(r.get("id")) for r in by_words(_meaningful(question), list(rest.values()))]
        wanted += [i for i in rest if i not in set(wanted)]
    fitting = [rest[i] for i in wanted[:limit]]
    text = lambda chosen: [str(r.get("fact") or "").strip() for r in chosen]  # noqa: E731
    return Chosen(text(general), text(fitting), len(rows) - len(general) - len(fitting))


def _meaningful(question: str) -> str:
    """Without the little words, that are inside every memory."""
    return " ".join(w for w in str(question or "").split() if len(w.strip(".,;:!?'\"")) > 3)
