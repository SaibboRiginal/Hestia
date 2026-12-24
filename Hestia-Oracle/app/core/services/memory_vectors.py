"""Keeps every vector in step with the memory model in use (dossier docs/work/2026-12-24-memory-by-meaning).

Memories saved by other modules or while the model was off have no vector, and a new memory model cannot read the
vectors of the old one: here they are made again, in background, with the areas they give. Event driven: the start of
Oracle, a chat turn or a save calls ``kick``; when the model does not answer the work stops and the next event goes on.
"""
from __future__ import annotations

import logging
import threading
from typing import Callable

from core.document.archiver import chunk_vector_text, document_vector_text
from core.services.embedding_phrases import DOCUMENT

logger = logging.getLogger(f"hestia_oracle.{__name__}")

_BATCH = 16


class ModelAway(RuntimeError):
    """The memory model does not answer now."""


class VectorKeeper:
    """*chain*: the embedding chain (``current_tag``, ``embed_with``). *archive(method, path, body, query)*: a call to
    Archive, None when it fails. *memories()*: the active memories. *areas(text, vector)*: areas of a memory."""

    def __init__(self, *, chain, archive: Callable, memories: Callable[[], list[dict]],
                 areas: Callable[[str, list[float]], list[str]], scales, tagged: Callable) -> None:
        self._chain, self._archive, self._memories = chain, archive, memories
        self._areas, self._scales, self._tagged = areas, scales, tagged
        self._lock = threading.Lock()
        self._running = False
        self._again = False
        self._refused: set[tuple] = set()      # texts this model cannot read: left alone, they do not stop the others
        self._documents_done = ""        # model for which no old document vector is left

    # ── Start ─────────────────────────────────────────────────────────────
    def look(self, rows: list[dict]) -> None:
        """A turn read the memories: start only when something is missing."""
        tag = self._chain.current_tag()
        if tag and (tag != self._documents_done or self._scales.known(tag) is None or self._stale(rows, tag)):
            self.kick()

    def kick(self) -> None:
        with self._lock:
            if self._running:
                self._again = True
                return
            self._running = True
        threading.Thread(target=self._work, daemon=True, name="memory-vectors").start()

    def _work(self) -> None:
        while True:
            try:
                self.run()
            except ModelAway:
                logger.warning("[🔄] event=memory_vectors_paused reason=model_away fallback=next_turn")
            except Exception as exc:  # noqa: BLE001
                logger.warning("[🔄] event=memory_vectors_failed error=%s fallback=next_turn", exc)
            with self._lock:
                if not self._again:
                    self._running = False
                    return
                self._again = False

    # ── Work ──────────────────────────────────────────────────────────────
    def run(self) -> int:
        """Everything missing, memories first. How many vectors were made."""
        tag = self._chain.current_tag()
        if not tag:
            return 0
        if self._scales.measure(tag) is None:
            raise ModelAway(tag)
        made = self._run_memories(tag)
        if tag != self._documents_done:
            documents = self._run_documents(tag, "chunk") + self._run_documents(tag, "document")
            made += documents
            self._documents_done = tag
        if made:
            logger.info("event=memory_vectors_made model=%s count=%d", tag, made)
        return made

    def _stale(self, rows: list[dict], tag: str) -> list[dict]:
        return [r for r in rows if r.get("embedding_model") != tag and str(r.get("fact") or "").strip()
                and (tag, "memory", r.get("id")) not in self._refused]

    def _run_memories(self, tag: str) -> int:
        stale, made = self._stale(self._memories(), tag), 0
        for start in range(0, len(stale), _BATCH):
            items = []
            for row in stale[start:start + _BATCH]:
                fact = str(row["fact"]).strip()
                vector = self._vector(tag, "memory", row.get("id"), fact)
                if vector:
                    items.append({"id": row["id"], "embedding": list(vector), "embedding_model": tag,
                                  "domains": self._areas(fact, vector)})
            made += self._store("/memory/vectors", {"items": items}, tag, "memory")
        return made

    def _run_documents(self, tag: str, kind: str) -> int:
        after, made = 0, 0
        while True:
            rows = self._archive("GET", "/documents/vectors/stale",
                                 query={"model": tag, "kind": kind, "after": after, "limit": _BATCH})
            if not isinstance(rows, list):
                raise RuntimeError("Archive did not answer")
            if not rows:
                return made
            items = []
            for row in rows:
                after = max(after, int(row["id"]))
                if (tag, kind, row["id"]) in self._refused:
                    continue
                text = (chunk_vector_text if kind == "chunk" else document_vector_text)(
                    row.get("title"), row.get("filename"), row.get("summary"), row.get("text"))
                vector = self._vector(tag, kind, row["id"], text) if text.strip() else None
                if vector:
                    items.append({"id": row["id"], "embedding": list(vector), "embedding_model": tag})
            made += self._store("/documents/vectors", {"kind": kind, "items": items}, tag, kind)

    def _vector(self, tag: str, kind: str, row_id, text: str) -> list[float]:
        vector = self._chain.embed_with(tag, text, DOCUMENT)
        if not vector:
            if not self._chain.embed_with(tag, "ok", DOCUMENT):
                raise ModelAway(tag)
            self._refused.add((tag, kind, row_id))
            logger.warning("[🔄] event=memory_vector_refused model=%s kind=%s id=%s", tag, kind, row_id)
            return []
        return self._tagged(vector, tag)

    def _store(self, path: str, body: dict, tag: str, kind: str) -> int:
        items = body["items"]
        if not items:
            return 0
        answer = self._archive("PUT", path, body=body)
        if not isinstance(answer, dict):
            raise RuntimeError("Archive did not answer")
        updated = int(answer.get("updated") or 0)
        if updated < len(items):       # refused (a size Archive does not keep): not tried at every turn
            self._refused.update((tag, kind, item["id"]) for item in items)
            logger.warning("[🔄] event=memory_vectors_refused model=%s kind=%s sent=%d kept=%d", tag, kind, len(items),
                           updated)
        return updated
