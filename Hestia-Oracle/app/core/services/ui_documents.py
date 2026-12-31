"""Documents page (Oracle WebUI plugin): the documents the assistant keeps for RAG — list, search, add, keep, delete.

Thin layer over what Oracle already does: documents live in Archive (reached through Hub), search is the same
semantic search the chat uses (``DocumentRAG``), adding a file runs the same archiving pipeline as a chat
attachment (``DocumentArchiver``: extract → chunk → embed → Archive), without a chat turn.
SPEC docs/work/2026-10-18-core-modules-and-external-mcp §A4.
"""
from __future__ import annotations

import base64
import binascii
import json
import logging
import threading
import uuid
from typing import Any
from hestia_common import failures
from hestia_common import file_kinds
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_oracle.ui_documents")

_FAILED_KEPT = 30
_failed: dict[str, str] = {}    # files added from the page that could not be read or kept: {document_id: name}
SESSION = "webui-documents"   # Archive needs a session id: documents added from the page share this one


class DocumentError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def _archive(engine, method: str, path: str, body: dict | None = None, query: dict | None = None,
             timeout: int = 10) -> Any:
    ok, payload = engine._hub.route_to_service("archive", path, method, body=body, query=query, timeout=timeout)
    if not ok:
        detail = payload.get("detail") if isinstance(payload, dict) else payload
        status = 404 if "not found" in str(detail).lower() else 502
        raise DocumentError(status, str(detail or tr("Archive not reachable")))
    return payload


def _row(d: dict) -> dict:
    tags = d.get("tags")
    if isinstance(tags, str):
        try:
            tags = json.loads(tags)
        except ValueError:
            tags = [tags]
    return {"document_id": d.get("document_id") or d.get("id"), "filename": d.get("filename"),
            "title": d.get("title"), "summary": d.get("summary"), "mime_type": d.get("mime_type"),
            "file_size_bytes": d.get("file_size_bytes"), "domain": d.get("domain") or "documents",
            "tags": tags if isinstance(tags, list) else [], "is_permanent": bool(d.get("is_permanent")),
            "chunk_count": d.get("chunk_count") or 0, "access_count": d.get("access_count") or 0,
            "created_at": d.get("created_at"), "last_accessed_at": d.get("last_accessed_at")}


def list_documents(engine, limit: int = 100, domain: str = "", permanent: bool | None = None) -> dict:
    query: dict = {"limit": str(max(1, min(int(limit or 100), 200)))}
    if domain:
        query["domain"] = domain
    if permanent is not None:
        query["is_permanent"] = "true" if permanent else "false"
    rows = _archive(engine, "GET", "api/documents", query=query) or []
    docs = [_row(d) for d in rows if isinstance(d, dict)]
    return {"status": "ok", "count": len(docs), "documents": docs,
            "failed": [{"document_id": i, "name": n} for i, n in list(_failed.items())],   # added here, not readable
            "domains": sorted({d["domain"] for d in docs})}


def search(engine, query: str, limit: int = 8) -> dict:
    q = (query or "").strip()
    if not q:
        raise DocumentError(400, "query required")
    try:
        chunks = engine._doc_rag.search_relevant_chunks(q, None, None, limit=max(1, min(int(limit or 8), 20)),
                                                        strict=True) or []
    except Exception as exc:
        raise DocumentError(502, failures.why(exc).text) from exc
    return {"status": "ok", "query": q, "count": len(chunks), "chunks": chunks}


def delete(engine, document_id: str) -> dict:
    _archive(engine, "DELETE", f"api/documents/{document_id}")
    logger.info("event=ui_document_deleted id=%s", document_id)
    return {"status": "deleted", "document_id": document_id}


def set_permanent(engine, document_id: str, permanent: bool) -> dict:
    out = _archive(engine, "PATCH", f"api/documents/{document_id}/permanent", body={"is_permanent": bool(permanent)})
    logger.info("event=ui_document_permanent id=%s permanent=%s", document_id, bool(permanent))
    return {"status": "ok", **(out if isinstance(out, dict) else {"document_id": document_id})}


def ingest(engine, name: str, mime: str, data_b64: str, max_bytes: int) -> dict:
    """Start archiving one file (background, like a chat attachment). The document appears in the list when done."""
    mime = file_kinds.mime_of(name, mime)
    if not file_kinds.readable(mime):
        raise DocumentError(415, tr("File type not supported: {0}", mime))
    raw = data_b64.split(",", 1)[1] if data_b64.startswith("data:") and "," in data_b64 else data_b64
    try:
        file_bytes = base64.b64decode(raw or "", validate=False)
    except (binascii.Error, ValueError):
        raise DocumentError(400, tr("data_b64 is not valid base64"))
    if not file_bytes:
        raise DocumentError(400, tr("empty file"))
    if len(file_bytes) > max_bytes:
        raise DocumentError(413, tr("File too large: maximum {0} MB", max_bytes // (1024 * 1024)))
    document_id = uuid.uuid4().hex
    model = getattr(getattr(engine, "_agents", None), "generic_model_name", "") or ""

    def run() -> None:
        try:
            kept = engine._archiver.archive(file_bytes, mime, "", document_id, SESSION, None, name or None, model)
        except Exception as exc:
            logger.warning("[🔄] event=ui_document_ingest_failed id=%s error=%s", document_id, str(exc)[:200])
            kept = False
        if kept is False:
            _failed[document_id] = name or mime
            for old in list(_failed)[:-_FAILED_KEPT]:
                _failed.pop(old, None)

    threading.Thread(target=run, daemon=True).start()
    logger.info("event=ui_document_ingest_started id=%s mime=%s size=%d", document_id, mime, len(file_bytes))
    return {"status": "ingesting", "document_id": document_id, "filename": name, "mime_type": mime,
            "file_size_bytes": len(file_bytes)}
