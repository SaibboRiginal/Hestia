"""Document archiving: text extraction, chunking, embedding, and persistence.

Single responsibility: given raw file bytes, orchestrate the full pipeline
(media-type branching → text/metadata extraction → chunking → embedding →
Archive upsert) in a background thread.

This class depends on:
  - HubClient: for Archive API access
  - embed_fn: callable (text → list[float])
  - analyst: use case chain (llm_chains.ChainAgent) for LLM-assisted extraction
  - Extractor module: pure static text extractors
  - LocalModels module: CLIP/YOLO inference; transcription: audio via Echo
  - Capabilities module: model capability flags
"""
import hashlib
import json
import logging
import os
import time
from typing import Callable

from core.services.hub_client import HubClient
from core.document import capabilities, extractor as file_extractor, local_models, transcription

logger = logging.getLogger(f"hestia_oracle.{__name__}")

# ── Chunking constants ────────────────────────────────────────────────────────
_CHUNK_SIZE = 900
_CHUNK_OVERLAP = 150
_MAX_CHUNKS_PER_DOC = 120
_MAX_EXTRACTED_TEXT_CHARS = 40_000


def _chunk_text(text: str) -> list[str]:
    """Split *text* into overlapping fixed-size chunks for RAG retrieval."""
    text = text.strip()
    if not text:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + _CHUNK_SIZE, len(text))
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - _CHUNK_OVERLAP
    return chunks[:_MAX_CHUNKS_PER_DOC]


def chunk_vector_text(title, filename, summary, chunk) -> str:
    """What the vector of a passage is made from: it says which document it comes from."""
    return f"Document: {title or filename or 'Attachment'}\n{summary or ''}\n\n{chunk or ''}"


def document_vector_text(title, filename, summary, text) -> str:
    """What the vector of a whole document is made from."""
    return f"{title or ''}\n{summary or ''}\n{str(text or '')[:400]}".strip()


class DocumentArchiver:
    """Orchestrate the full document ingestion pipeline."""

    def __init__(
        self,
        hub_client: HubClient,
        embed_fn: Callable[[str], list[float]],
        analyst,
    ) -> None:
        self._hub = hub_client
        self._embed = embed_fn
        self._analyst = analyst

    # ── Public API ────────────────────────────────────────────────────────────

    def archive(
        self,
        file_bytes: bytes,
        mime_type: str,
        final_answer: str,
        document_id: str,
        session_id: str,
        chat_id: str | None,
        filename: str | None,
        analyst_model_name: str,
    ) -> bool:
        """Extract, chunk, embed, and persist a document to Archive. False = not kept: no word of it could be read, or
        the store refused it.

        Intended to run in a daemon thread — logs failures but never raises.
        """
        t0 = time.perf_counter()
        file_hash = hashlib.sha256(file_bytes).hexdigest()
        logger.info(
            "event=archiver_start doc_id=%s mime=%s filename=%s size=%s model=%s",
            document_id, mime_type, filename, len(file_bytes), analyst_model_name,
        )
        model_has_vision = capabilities.model_supports_vision(
            analyst_model_name)
        model_has_audio = capabilities.model_supports_audio(analyst_model_name)

        available_domains: list[str] = []
        try:
            available_domains = self._hub.get("/domains") or []
        except Exception:
            pass
        domains_hint = ", ".join(
            available_domains) if available_domains else "documents, general"

        # State collected during extraction
        extracted_text = ""
        title: str | None = None
        summary: str | None = None
        domain = "documents"
        tags: list[str] = []

        # ── Extraction routing ────────────────────────────────────────────────
        is_audio = mime_type.startswith("audio/")
        is_video = mime_type.startswith("video/")

        if is_audio or is_video:
            extracted_text, title, summary, domain, tags = self._extract_audio_video(
                file_bytes, mime_type, model_has_audio, domains_hint,
            )
        elif mime_type.startswith("image/"):
            extracted_text, title, summary, domain, tags = self._extract_image(
                file_bytes, mime_type, model_has_vision, domains_hint,
            )
        elif mime_type == "application/pdf":
            extracted_text, title, summary, domain, tags = self._extract_pdf(
                file_bytes, mime_type, model_has_vision, domains_hint,
            )
        else:
            # Office / text / unknown
            extracted_text = file_extractor.extract_text(file_bytes, mime_type)
            if extracted_text and not title:
                title, summary, domain, tags = self._enrich_metadata(
                    extracted_text, domains_hint,
                )

        # ── Fallback defaults ─────────────────────────────────────────────────
        if not extracted_text:
            extracted_text = final_answer
        if not (extracted_text or title or summary):
            logger.warning("[🔄] event=archiver_nothing_read doc_id=%s mime=%s fallback=not_archived", document_id, mime_type)
            return False
        if not summary:
            summary = (extracted_text[:400]
                       or final_answer[:400]).strip() or None
        if available_domains and domain not in available_domains:
            domain = "documents"

        # ── Chunking + embedding ──────────────────────────────────────────────
        extracted_text = extracted_text[:_MAX_EXTRACTED_TEXT_CHARS]
        chunks = _chunk_text(extracted_text)
        embedded_chunks = []
        for i, chunk_text in enumerate(chunks):
            emb = self._embed(chunk_vector_text(title, filename, summary, chunk_text))
            embedded_chunks.append({
                "chunk_index": i,
                "chunk_text": chunk_text,
                "embedding": emb or None,
                "embedding_model": getattr(emb, "model", "") or None,   # the model that made it (E2)
            })

        doc_emb_text = document_vector_text(title, filename, summary, extracted_text)
        doc_embedding = self._embed(doc_emb_text) if doc_emb_text else []

        body = {
            "document_id": document_id,
            "session_id": session_id,
            "chat_id": chat_id,
            "filename": filename,
            "mime_type": mime_type,
            "file_size_bytes": len(file_bytes),
            "file_hash": file_hash,
            "title": title,
            "summary": summary,
            "extracted_text": extracted_text,
            "embedding": doc_embedding or None,
            "embedding_model": getattr(doc_embedding, "model", "") or None,
            "is_permanent": False,
            "domain": domain,
            "tags": json.dumps(tags) if tags else None,
            "chunks": embedded_chunks,
        }
        try:
            self._hub.post("/documents", body, timeout=60)
            total_ms = int((time.perf_counter() - t0) * 1000)
            logger.info(
                "event=archiver_saved doc_id=%s chunks=%s title=%r domain=%s tags=%s ms=%s",
                document_id, len(embedded_chunks), title, domain, tags, total_ms,
            )
            return True
        except Exception as exc:
            logger.warning("event=archiver_save_failed [ARCHIVER] Save failed: %s", exc)
            return False

    # ── Extraction branches ───────────────────────────────────────────────────

    def _extract_audio_video(
        self,
        file_bytes: bytes,
        mime_type: str,
        model_has_audio: bool,
        domains_hint: str,
    ) -> tuple[str, str | None, str | None, str, list[str]]:
        extracted_text = title = summary = None
        domain = "documents"
        tags: list[str] = []

        # Voice module first (its listening chain), then a model that hears audio natively
        transcribed = transcription.transcribe_audio(file_bytes, mime_type)

        if not transcribed and model_has_audio:
            prompt = self._extraction_prompt(
                "complete verbatim transcription of the audio/video", domains_hint
            )
            raw = self._llm_with_attachment(file_bytes, mime_type, prompt)
            if raw:
                data = self._parse_json(raw)
                if data:
                    extracted_text = data.get("text", "")
                    title = data.get("title")
                    summary = data.get("summary")
                    domain = str(data.get("domain", domain)).strip().lower()
                    tags = [str(t)
                            for t in (data.get("tags") or []) if str(t).strip()]

        if transcribed and not extracted_text:
            extracted_text = transcribed

        if extracted_text and not title:
            meta = self._enrich_metadata(extracted_text, domains_hint)
            title, summary, domain, tags = meta

        return extracted_text or "", title, summary, domain, tags

    def _extract_image(
        self,
        file_bytes: bytes,
        mime_type: str,
        model_has_vision: bool,
        domains_hint: str,
    ) -> tuple[str, str | None, str | None, str, list[str]]:
        extracted_text = title = summary = None
        domain = "documents"
        tags: list[str] = []

        try:
            local = local_models.analyze_image(file_bytes)
            tags = local["tags"]
            extracted_text = local["description"]
        except Exception as exc:
            logger.warning("event=archiver_local_image_analysis_error [ARCHIVER] Local image analysis error: %s", exc)

        if model_has_vision:
            prompt = self._extraction_prompt(
                "complete visual description of the image", domains_hint)
            raw = self._llm_with_attachment(file_bytes, mime_type, prompt)
            if raw:
                data = self._parse_json(raw)
                if data:
                    llm_tags = [str(t) for t in (
                        data.get("tags") or []) if str(t).strip()]
                    merged = list(dict.fromkeys(llm_tags + tags))[:10]
                    data["tags"] = merged
                    extracted_text = data.get("text") or extracted_text
                    title = data.get("title")
                    summary = data.get("summary")
                    domain = str(data.get("domain", domain)).strip().lower()
                    tags = merged

        if not extracted_text and tags:
            extracted_text = "Image content: " + ", ".join(tags)

        return extracted_text or "", title, summary, domain, tags

    def _extract_pdf(
        self,
        file_bytes: bytes,
        mime_type: str,
        model_has_vision: bool,
        domains_hint: str,
    ) -> tuple[str, str | None, str | None, str, list[str]]:
        extracted_text = title = summary = None
        domain = "documents"
        tags: list[str] = []

        if model_has_vision:
            prompt = self._extraction_prompt(
                "complete verbatim text content of the PDF", domains_hint)
            raw = self._llm_with_attachment(file_bytes, mime_type, prompt)
            if raw:
                data = self._parse_json(raw)
                if data:
                    extracted_text = data.get("text")
                    title = data.get("title")
                    summary = data.get("summary")
                    domain = str(data.get("domain", domain)).strip().lower()
                    tags = [str(t)
                            for t in (data.get("tags") or []) if str(t).strip()]

        if not extracted_text:
            extracted_text = file_extractor.extract_text(
                file_bytes, "application/pdf")

        if extracted_text and not title:
            title, summary, domain, tags = self._enrich_metadata(
                extracted_text, domains_hint)

        return extracted_text or "", title, summary, domain, tags

    # ── LLM helpers ──────────────────────────────────────────────────────────

    @staticmethod
    def _extraction_prompt(text_field_hint: str, domains_hint: str) -> str:
        return (
            "Analyze this content thoroughly.\n"
            "Output ONLY valid JSON with exactly these keys:\n"
            '{"title": "<concise title, max 120 chars>", '
            '"summary": "<2-3 sentence summary, max 400 chars>", '
            f'"text": "<{text_field_hint}>", '
            f'"domain": "<best match from: {domains_hint}>", '
            '"tags": ["<kw1>", "<kw2>", "<kw3>"]}\n'
            "tags: 3-8 short keywords. No commentary. No markdown fences. Only JSON."
        )

    @staticmethod
    def _parse_json(raw: str) -> dict:
        s, e = raw.find("{"), raw.rfind("}") + 1
        if s >= 0 and e > s:
            try:
                return json.loads(raw[s:e])
            except Exception:
                pass
        return {}

    def _llm_with_attachment(self, file_bytes: bytes, mime_type: str, prompt: str) -> str:
        """Call the analyst chain with a file attachment. Returns raw text ("" when every step failed)."""
        try:
            return self._analyst.ask_with_attachment(
                file_bytes=file_bytes, mime_type=mime_type, user_message=prompt
            )
        except Exception as exc1:
            logger.warning(
                "event=archiver_primary_llm_attachment_call [ARCHIVER] Analyst chain attachment call failed: %s", exc1)
        return ""

    def _enrich_metadata(
        self, extracted_text: str, domains_hint: str
    ) -> tuple[str | None, str | None, str, list[str]]:
        """Ask a text-only LLM to produce title/summary/domain/tags for *extracted_text*."""
        meta_prompt = (
            "Given the following document content, produce only valid JSON:\n"
            f'{{"title": "...", "summary": "...", "domain": "<best match from: {domains_hint}>", "tags": [...]}}\n'
            "tags: 3-8 short keywords.\n"
            f"Content (first 2000 chars):\n{extracted_text[:2000]}"
        )
        try:
            raw = self._analyst.ask(meta_prompt)
            data = self._parse_json(raw)
            title = data.get("title") or None
            summary = data.get("summary") or None
            domain = str(data.get("domain", "documents")).strip().lower()
            tags = [str(t) for t in (data.get("tags") or []) if str(t).strip()]
            return title, summary, domain, tags
        except Exception as exc:
            logger.debug("event=archiver_metadata_enrichment_failed [ARCHIVER] Metadata enrichment failed: %s", exc)
            return None, None, "documents", []
