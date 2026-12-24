"""Hestia-Calliope — real documents («Documents», port 19027, Cindy 21, dossier docs/work/2026-10-24-whole-cindy-brainstorm W5).

HTML draft → PDF / Word / Excel with three shared themes and a final check; files in Archive blobs, records in
``/api/office-store``; tool ``document_create`` for the assistant and Telegram (the file arrives under the card).
"""
from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import quote

from fastapi import Body
from fastapi.responses import Response
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

try:
    import hestia_common  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Hestia-Shared"))

from hestia_common.display import action, display, file, item
from hestia_common.mcp_helpers import MCPTool
from hestia_common.plugin_client import page
from hestia_common.module_kit import ModuleKit
from hestia_common.settings_client import setting
from hestia_common.transfer import StoreSection, Transfer

from .core import papers as chat_papers
from .core.render import FORMATS, THEMES
from .core.service import Documents

API = "/api/office"
kit = ModuleKit("calliope", port=19027, api=API, domain="office", title="Documents", store="office-store",
                when_to_use="create, read, change and file documents: PDF, Word, Excel (letters, reports, tables, summaries) and the owner's own files, in folders",
                manual="document_create: write the content in simple HTML (h1-h3, p, ul/ol, table with th/td, b, i) and pick format pdf|docx|xlsx (xlsx: each table becomes a sheet). must_contain = phrases or numbers that must be there: the file is checked again before delivery.")
app = kit.app
kit.settings.declare([
    setting("calliope.theme", "Document style", "enum", "modern", group="Documents", order=0,
            options=[(k, v["label"]) for k, v in THEMES.items()],
            help="The style used when you don't ask for one: Classic, Modern or Sober."),
])
docs = Documents(kit.store, kit.hub, kit.settings.get)
papers = chat_papers.Papers(docs, kit.hub)


@app.get(API)
def list_documents(limit: int = 30, trash: bool = False):
    """``trash=true`` adds what the page shows in the trash."""
    return {"items": docs.list(limit), "folders": docs.folders(), **({"trash": docs.trash()} if trash else {}),
            "themes": {k: v["label"] for k, v in THEMES.items()}, "formats": list(FORMATS)}


@app.post(API)
def create_document(body: dict = Body(...)):
    return docs.create(body.get("title", ""), body.get("html", ""), body.get("format", ""), body.get("theme", ""),
                       body.get("must_contain"), body.get("folder", ""), body.get("document", ""))


@app.post(f"{API}/upload")
def upload_file(body: dict = Body(...)):
    return docs.upload(body.get("name", ""), body.get("data_b64", ""), body.get("folder", ""))


# A photo or a PDF sent in chat that shows what ``about`` says comes here, with the ``fields`` Oracle read in it.
ATTACHMENT_HANDLERS = [{"mime": list(chat_papers.MIMES), "label": "Paper to keep", "path": f"{API}/attachments", "match": [],
                        "about": chat_papers.ABOUT, "fields": chat_papers.FIELDS, "keep": True}]
kit.capabilities(lambda: {"attachment_handlers": ATTACHMENT_HANDLERS})


@app.post(f"{API}/attachments")
def attachment(body: dict = Body(...)):
    return papers.add(str(body.get("blob_id") or ""), body.get("fields") if isinstance(body.get("fields"), dict) else {},
                      str(body.get("filename") or ""))


@app.post(f"{API}/folders")
def new_folder(body: dict = Body(...)):
    return docs.new_folder(body.get("name", ""), body.get("parent", ""))


# Documents and folders together: ``ids`` may hold both.
@app.post(f"{API}/entries/move")
def move_entries(body: dict = Body(...)):
    return docs.move(list(body.get("ids") or []), body.get("folder", ""))


@app.post(f"{API}/entries/trash")
def trash_entries(body: dict = Body(...)):
    return docs.throw(list(body.get("ids") or []))


@app.post(f"{API}/entries/restore")
def restore_entries(body: dict = Body(...)):
    return docs.restore(list(body.get("ids") or []))


@app.patch(f"{API}/entries/{{eid}}")
def rename_entry(eid: str, body: dict = Body(...)):
    return docs.rename(eid, body.get("name", ""))


@app.delete(f"{API}/trash")
def empty_trash():
    return docs.empty_trash()


@app.get(f"{API}/{{did}}")
def get_document(did: str):
    return docs.find(did)


@app.get(f"{API}/{{did}}/file")
def download(did: str):
    d, data = docs.file(did)
    return Response(content=data, media_type=d["mime"],
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(d['name'])}"})


@app.get(f"{API}/{{did}}/b64")
def download_b64(did: str):
    """The file as base64 for the WebUI plugin (its calls go through Hub as JSON)."""
    import base64
    d, data = docs.file(did)
    return {"name": d["name"], "mime": d["mime"], "data_b64": base64.b64encode(data).decode()}


@app.get(f"{API}/{{did}}/pages")
def document_pages(did: str):
    """How many pages can be looked at in the site (0 = only download)."""
    return {"pages": docs.pages(did)}


@app.get(f"{API}/{{did}}/picture")
def document_picture(did: str, page: int = 0, width: int = 900):
    """A page as a JPEG {mime, data_b64} (plugin image contract)."""
    import base64
    return {"mime": "image/jpeg", "data_b64": base64.b64encode(docs.picture(did, page, width)).decode()}


@app.post(f"{API}/{{did}}/copy")
def copy_document(did: str):
    return docs.copy(did)


@app.post(f"{API}/{{did}}/send")
def send_document(did: str):
    return docs.send(did)


@app.delete(f"{API}/{{did}}")
def delete_document(did: str):
    """For good, a folder too with what it holds; ``/entries/trash`` is the way back."""
    return docs.delete(did)


def _create(title: str = "", html: str = "", format: str = "", theme: str = "", must_contain: list | None = None,
            folder: str = "", document: str = "") -> dict:
    out = docs.create(title, html, format, theme, must_contain, folder, document)
    if not out.get("created"):
        return out
    return {**{k: out[k] for k in ("id", "title", "format", "name", "pages", "size", "changed")}, "created": True,
            "display": display(out["title"], subtitle=f"{out['format'].upper()} · {THEMES[out['theme']]['label']}",
                               lines=[tr("{0} pages, {1} KB · checked", out['pages'], max(1, out['size'] // 1024)) if out['format'] == 'pdf'
                                     else tr("{0} parts, {1} KB · checked", out['pages'], max(1, out['size'] // 1024))],
                               files=[file(out["blob_id"], out["name"], out["mime"])],
                               actions=[action(tr("Delete"), "document_created_delete", {"document": out["id"]})])}


def _list(folder: str = "") -> dict:
    folders = docs.folders()
    paths = {f["id"]: f["path"] for f in folders}
    want = folder.strip().casefold()
    rows = [d for d in docs.list(200) if not want or want in paths.get(d["folder"], "").casefold()]
    return {"items": [{"id": d["id"], "title": d["title"], "format": d["format"], "folder": paths.get(d["folder"], ""), "by": d["by"], **({"facts": d["facts"]} if d.get("facts") else {}),
                       "updated_at": d["updated_at"]} for d in rows[:60]],
            "folders": [f["path"] for f in folders],
            "display": display(tr("Documents"), items=[item(d["title"], [d["format"].upper(), paths.get(d["folder"]), (d["updated_at"] or "")[:10]])
                                                       for d in rows[:20]],
                               lines=[] if rows else [tr("No document here yet.")])}


def _send(document: str) -> dict:
    d = docs.pick(document)
    return {"id": d["id"], "title": d["title"],
            "display": display(d["title"], subtitle=d["format"].upper(), files=[file(d["blob_id"], d["name"], d["mime"])])}


def _read(document: str) -> dict:
    out = docs.text(document)
    return {**out, "html": out["html"][:40_000], "cut": len(out["html"]) > 40_000,
            **({} if out["html"] or out.get("facts") else {"error": tr("I can't read any text in this file.")})}


def _move(documents: list, folder: str = "") -> dict:
    rows = [docs.pick(d) for d in ([documents] if isinstance(documents, str) else documents)]
    out = docs.move([d["id"] for d in rows], docs.folder_by_path(folder))
    return {**out, "folder": folder, "display": display(folder or tr("Documents"), items=[item(d["title"], [d["format"].upper()]) for d in rows])}


def _rename(document: str, title: str) -> dict:
    d = docs.pick(document)
    docs.rename(d["id"], title)
    return {"id": d["id"], "title": title, "before": d["title"]}


def _trash(document: str) -> dict:
    d = docs.pick(document)
    docs.throw([d["id"]])
    return {"deleted": True, "title": d["title"], "where": tr("in the trash of Documents")}


S = {"type": "string"}
G = "documents"
kit.tools([
    MCPTool(name="document_create", description=("Create a PDF, Word or Excel file: title, html (h1-h3, p, ul/ol/li, table/tr/th/td, b, i), "
                                                "format pdf|docx|xlsx, theme classic|modern|sober, must_contain (texts that must appear, "
                                                "checked again), folder (path, made when missing). To change a document that exists: "
                                                "document_read first, then this with document = its id and the whole new html."),
            parameters={"type": "object", "properties": {
                "title": S, "html": {"type": "string", "description": "content in simple HTML"},
                "format": {"type": "string", "enum": list(FORMATS)}, "theme": {"type": "string", "enum": list(THEMES)},
                "must_contain": {"type": "array", "items": S}, "folder": {"type": "string", "description": "e.g. House / Visits"},
                "document": {"type": "string", "description": "id or title of the document to replace"}}, "required": ["title", "html"]},
            handler=_create, title="Create document", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "Documents", "primary": 1}),
    MCPTool(name="document_created_list", description="The documents and files kept, newest first, and the folders; folder = only that one.",
            parameters={"type": "object", "properties": {"folder": S}}, handler=_list, title="Your documents",
            clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Documents", "primary": 2}),
    MCPTool(name="document_created_send", description="Send the file of a document (id or title).",
            parameters={"type": "object", "properties": {"document": S}, "required": ["document"]}, handler=_send,
            title="Send document", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Documents"}),
    MCPTool(name="document_created_delete", description="Put a document in the trash (id or title); the owner can take it back.",
            parameters={"type": "object", "properties": {"document": S}, "required": ["document"]},
            handler=_trash, title="Delete document", method="POST",
            clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Documents"}),
    MCPTool(name="document_read", description="The content of a document or file (id or title) as simple HTML: to answer about it or to change it.",
            parameters={"type": "object", "properties": {"document": S}, "required": ["document"]}, handler=_read, title="Read document",
            clients=["ui"], telegram_group=G),
    MCPTool(name="document_move", description="Move documents (ids or titles) into a folder (path like House / Visits, made when missing; empty = no folder).",
            parameters={"type": "object", "properties": {"documents": {"type": "array", "items": S}, "folder": S}, "required": ["documents"]},
            handler=_move, title="Move documents", method="POST", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Documents"}),
    MCPTool(name="document_rename", description="Give a document (id or title) another title.",
            parameters={"type": "object", "properties": {"document": S, "title": S}, "required": ["document", "title"]}, handler=_rename,
            title="Rename document", method="POST", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Documents"}),
], prefix="document_")

transfer = Transfer("calliope", kit.hub, sections=[
    StoreSection("documents", "Documents", kit.store, ["document", "folder", "text"], item_kinds=["document", "folder"], icon="file",
                 title=lambda r: r["data"].get("title") or r["data"].get("name", ""), file_fields=["blob_id"]),
])
app.include_router(transfer.router())
kit.capabilities(transfer.capabilities)
kit.search("Documents", rows=lambda: docs.list(1000), title=lambda d: d.get("title"), icon="file", order=80,
           hint=lambda d: f"{str(d.get('format') or '').upper()} · {str(d.get('updated_at') or '')[:10]}", link=lambda d: f"documents?file={d['id']}",
           more=lambda d: [d.get("name"), *(str((d.get("facts") or {}).get(k) or "") for k in ("from", "summary"))])
kit.webui(icon="file", color="indigo", description="Your files and the ones the assistant makes, in folders.",
          pages=[page("documents", "Documents", element="calliope-docs", icon="file", order=200,
                      help="Your files and the ones the assistant made for you (PDF, Word, Excel), in folders. You can also ask in chat: «make me a PDF with…».")])
kit.finish()
