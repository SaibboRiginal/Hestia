"""Opening phrases of the memory (embedding) models: most are trained to read a question and a text with a different
first line, and find much less without it (dossier docs/work/2026-12-24-memory-by-meaning).

``QUERY`` = what is asked, ``DOCUMENT`` = what is kept. A model not listed here gets the plain text. The phrases are the
ones its authors publish."""
from __future__ import annotations

QUERY, DOCUMENT = "query", "document"

#: Part of the model's name → (question, text). First match wins.
_PHRASES: list[tuple[str, str, str]] = [
    ("embeddinggemma", "task: search result | query: ", "title: none | text: "),
    ("qwen3-embedding", "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:", ""),
    ("jina-embeddings-v5", "Query: ", "Document: "),
    ("nomic-embed-text", "search_query: ", "search_document: "),
    ("multilingual-e5", "query: ", "passage: "),
]
#: Changes with the phrases above: vectors made with other phrases are made again.
_MARK = "#p1"


def _of(step: dict) -> tuple[str, str] | None:
    name = str(step.get("model") or "").lower().replace("_", "-")
    if "instruct" in name:      # an instruct variant wants another phrase
        return None
    return next(((q, d) for part, q, d in _PHRASES if part in name), None)


def apply(step: dict, text: str, side: str = DOCUMENT) -> str:
    """*text* as the model of *step* expects it on that *side*."""
    pair = _of(step)
    return text if pair is None else (pair[0] if side == QUERY else pair[1]) + text


def mark(step: dict) -> str:
    """What the tag of a vector adds when the model has phrases, "" otherwise."""
    return _MARK if _of(step) else ""
