"""User-facing document analysis: streaming response + background archiving.

Single responsibility: given raw file bytes, generate an NDJSON streaming
response answering the user's question, then asynchronously archive the
document for future RAG retrieval.

This module composes:
  - Extractor: local text extraction fallback
  - transcription: audio → text by the voice module Echo
  - DocumentArchiver: background persistence
  - stream_emitter: NDJSON event formatting
"""
import logging
import threading
import time
import uuid
from typing import Generator, Callable

from core.services import external_agent, stream_emitter
from core.document import capabilities, local_models, transcription
from core.document.archiver import DocumentArchiver
from core.document.extractor import extract_text
from core.document.filing import NOWHERE, Filing
from core.document.handoff import AttachmentHandoff
from core.services.hub_client import HubClient
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger(f"hestia_oracle.{__name__}")

def _max_archive_bytes() -> int:
    """Largest file archived for RAG: setting ``oracle.documents.max_archive_mb`` (live)."""
    from core.services import oracle_settings
    return oracle_settings.get_int(oracle_settings.DOC_MAX_ARCHIVE_MB, 1) * 1024 * 1024


class DocumentAnalyser:
    """Stream an answer about an uploaded file, then archive it for RAG."""

    def __init__(
        self,
        hub_client: HubClient,
        archiver: DocumentArchiver,
        analyst,
        style_contract_fn: Callable[[], str],
        model_name: Callable[[], str] = lambda: "",
    ) -> None:
        self._hub = hub_client
        self._archiver = archiver
        self._analyst = analyst
        self._style_contract = style_contract_fn
        self._handoff = AttachmentHandoff(hub_client)
        self.filing = Filing(hub_client, analyst, self._handoff, archiver, model_name)

    # ── Public API ────────────────────────────────────────────────────────────

    def analyse(
        self,
        file_bytes: bytes,
        mime_type: str,
        user_message: str,
        session_id: str,
        notify_target: str | None = None,
        client_instructions: str | None = None,
        filename: str | None = None,
        analyst_model_name: str = "",
        own_words: str | None = None,
    ) -> Generator[str, None, None]:
        """Yield NDJSON lines: status updates, a final answer, and a signal event. ``own_words`` = what the owner really
        wrote ("" = nothing: ``user_message`` is then the request written for them)."""
        words = user_message if own_words is None else own_words
        t0 = time.perf_counter()
        logger.info(
            "event=analyser_start session_id=%s mime=%s filename=%s size=%s model=%s",
            session_id, mime_type, filename, len(file_bytes), analyst_model_name,
        )
        is_audio = mime_type.startswith("audio/")
        is_video = mime_type.startswith("video/")
        model_has_audio = capabilities.model_supports_audio(analyst_model_name)
        needs_local_audio = (is_audio or is_video) and not model_has_audio

        # His message is saved now, not with the answer (docs/work/2026-11-27-chat-turn-survives).
        user_saved = self._save_user(session_id, filename or mime_type, words)
        if is_audio or is_video:
            yield stream_emitter.emit_status(tr("🎙️ Transcribing the audio..."))
        else:
            yield stream_emitter.emit_status(tr("📄 Analysing the document..."))

        full_prompt = (
            f"{self._style_contract()}\n\n"
            f"The user has attached a file and is asking the following:\n"
            f"{user_message}"
        )
        if client_instructions and str(client_instructions).strip():
            full_prompt += f"\n\nCLIENT_INSTRUCTIONS:\n{str(client_instructions).strip()}"

        final_answer = ""
        failed: list[str] = []       # why there is no answer about the file: that text never goes in the archive

        handed, unsure = (None, False) if (is_audio or is_video) else self._put_away(
            file_bytes, mime_type, words, session_id, filename)
        if handed:
            # A module took the file (e.g. bank statement → Expenses): its answer is the reply, the file is its data
            # (blob), so no copy in the RAG archive.
            self._save_history(session_id, filename or mime_type, words, handed["text"],
                               user_saved=user_saved)
            from hestia_common.areas import module_label
            yield stream_emitter.emit_signal(
                event="attachment_handled", message=tr("📎 Handed to «{0}».", tr(module_label(handed['service']))),
                data={k: handed.get(k) for k in ("service", "blob_id", "import_id") if handed.get(k)})
            logger.info("event=analyser_done session_id=%s total_ms=%s route=handoff service=%s", session_id,
                        int((time.perf_counter() - t0) * 1000), handed["service"])
            yield stream_emitter.emit_final(handed["text"], "document")
            change = self.filing.change(handed["filing"], handed.get("more")) if handed.get("filing") else {}
            if change.get("undo") or change.get("more"):       # already there: nothing was done, nothing to undo
                yield stream_emitter.emit_changes([change], session_id)
            return

        if needs_local_audio:
            final_answer = yield from self._answer_via_transcript(
                file_bytes, mime_type, user_message, client_instructions, failed
            )
        else:
            final_answer = self._answer_via_llm(
                file_bytes, mime_type, full_prompt, failed)

        # Persist chat turn
        self._save_history(session_id, filename or mime_type,
                           words, final_answer, user_saved=user_saved)

        # Archive document in background
        document_id = uuid.uuid4().hex
        max_bytes = _max_archive_bytes()
        # No model answered, but the words of the file can be read: it is kept, to be asked about later.
        kept_text = final_answer if not failed else ""
        if failed and not extract_text(file_bytes, mime_type).strip():
            logger.warning("[🔄] event=analyser_not_archived mime=%s reason=%s", mime_type, failed[0])
        elif len(file_bytes) <= max_bytes:
            threading.Thread(
                target=self._archiver.archive,
                args=(file_bytes, mime_type, kept_text, document_id,
                      session_id, notify_target, filename, analyst_model_name),
                daemon=True,
            ).start()
            yield stream_emitter.emit_signal(
                event="document_saved",
                message=tr("📎 Document saved in the archive."),
                data={
                    "document_id": document_id,
                    "filename": filename,
                    "mime_type": mime_type,
                    "file_size_bytes": len(file_bytes),
                },
            )
        else:
            logger.info(
                "event=analyser_file_too_large_archive [ANALYSER] File too large to archive (%s bytes > %s limit).",
                len(file_bytes), max_bytes,
            )
            document_id = None

        total_ms = int((time.perf_counter() - t0) * 1000)
        logger.info(
            "event=analyser_done session_id=%s total_ms=%s answer_len=%s mime=%s",
            session_id, total_ms, len(final_answer or ""), mime_type,
        )
        yield stream_emitter.emit_final(final_answer, "document")
        if unsure:                     # two places are possible: the owner chooses with a tap
            waiting = self.filing.waiting(file_bytes, mime_type, filename, session_id, document_id)
            if waiting:
                yield stream_emitter.emit_changes([self.filing.change(waiting)], session_id)

    # ── Private helpers ───────────────────────────────────────────────────────

    def _put_away(self, file_bytes: bytes, mime_type: str, words: str, session_id: str,
                  filename: str | None) -> tuple[dict | None, bool]:
        """``(what the module did, not sure)``. The module whose words are in the file or in the message comes first;
        otherwise one look at the file chooses the area."""
        try:
            text = extract_text(file_bytes, mime_type) if mime_type == "application/pdf" or mime_type.startswith("text/") else ""
        except Exception:
            text = ""
        what = {"file_bytes": file_bytes, "mime": mime_type, "filename": filename, "session_id": session_id}
        handler = self._handoff.pick(mime_type, text, words)
        if handler and not handler["about"]:
            return self._handoff.run(handler, message=words, **what), False
        if handler:
            return self.filing.put(handler, words=words, asked=True, **what), False
        verdict = self.filing.sort(file_bytes, mime_type, words)
        if verdict["place"] == NOWHERE:
            return None, False
        if not verdict["sure"]:
            return None, True
        return self.filing.put(self.filing.places(mime_type)[verdict["place"]], words=words, **what), False

    def _answer_via_transcript(
        self,
        file_bytes: bytes,
        mime_type: str,
        user_message: str,
        client_instructions: str | None,
        failed: list[str],
    ) -> Generator[str, None, str]:
        """Transcribe audio (voice module) then answer via text LLM. Yields status lines."""
        yield stream_emitter.emit_status(tr("🔊 Transcribing..."))
        transcript = transcription.transcribe_audio(file_bytes, mime_type)
        if not transcript:
            failed.append("no_transcript")
            return tr("⚠️ I can't transcribe the audio. Try sending a file in a supported format (mp3, wav, ogg, m4a).")

        text_prompt = (
            f"{self._style_contract()}\n\n"
            f"The user sent an audio/video file. Here is its transcript:\n"
            f"---\n{transcript[:6000]}\n---\n\n"
            f"User's question: {user_message}"
        )
        if client_instructions and str(client_instructions).strip():
            text_prompt += f"\n\nCLIENT_INSTRUCTIONS:\n{str(client_instructions).strip()}"

        yield stream_emitter.emit_status(tr("🤖 Analysing the transcript..."))
        try:
            return self._analyst.ask(text_prompt)
        except Exception:
            return tr("📝 Transcript:\n\n{0}", transcript[:2000])

    def _answer_via_llm(self, file_bytes: bytes, mime_type: str, full_prompt: str, failed: list[str]) -> str:
        """Send file to the analyst chain, then local-text last resort."""
        try:
            return self._analyst.ask_with_attachment(
                file_bytes=file_bytes, mime_type=mime_type, user_message=full_prompt
            )
        except Exception as exc1:
            logger.warning("[🔄] event=analyser_primary_analyst_failed [ANALYSER] Analyst chain failed: %s", exc1)

        # Last resort: extract text locally and ask text-only
        local_text = extract_text(file_bytes, mime_type)
        if local_text:
            fallback_prompt = (
                f"{self._style_contract()}\n\n"
                f"Document content:\n---\n{local_text[:6000]}\n---\n\n"
                f"User question: {full_prompt}"
            )
            try:
                return self._analyst.ask(fallback_prompt)
            except Exception:
                pass

        failed.append("no_answer")
        return tr("⚠️ I can't analyse the document right now.")

    def _save_user(self, session_id: str, file_label: str, user_message: str) -> bool:
        """The owner's message (with the file name) at the start; False when it failed (it goes with the answer)."""
        try:
            self._hub.post("/chat/history", {
                "session_id": session_id,
                "role": "user",
                "content": f"[File: {file_label}] {user_message}".strip(),
            })
            return True
        except Exception as exc:
            logger.warning("[🔄] event=analyser_failed_persist_user error=%s fallback=saved_with_answer", exc)
            return False

    def _save_history(self, session_id: str, file_label: str, user_message: str, answer: str,
                      user_saved: bool = False) -> None:
        external_agent.note_internal_turn(session_id)    # the external brain's own session did not see this turn
        try:
            if not user_saved:
                self._hub.post("/chat/history", {
                    "session_id": session_id,
                    "role": "user",
                    "content": f"[File: {file_label}] {user_message}".strip(),
                })
            self._hub.post("/chat/history", {
                "session_id": session_id,
                "role": "assistant",
                "content": answer,
            })
        except Exception as exc:
            logger.warning("event=analyser_failed_persist_history [ANALYSER] Failed to persist history: %s", exc)
