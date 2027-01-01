"""Calliope — real documents («Documents», Cindy 21, dossier docs/work/2026-10-24-whole-cindy-brainstorm W5).

The assistant writes a small HTML draft; Calliope turns it into PDF, Word or Excel with one of three shared themes,
opens the result again to check it (pages/sheets, the title, every «must contain» text), keeps the file in Archive
blobs and the record in ``office-store``. A failed check is said plainly and nothing half-made is kept.

The page is a file explorer (docs/work/2026-12-22-pages-redesign §3.2): folders inside folders, the owner's own files next
to hers, a trash that nothing leaves by itself. Record kinds: ``document`` {title, format, name, mime, blob_id, size, by,
folder, trashed_at}, ``folder`` {name, parent, trashed_at}, ``text`` (the HTML a document was made from, same id).
"""
from __future__ import annotations

import base64
import binascii
import logging
import mimetypes
import re
from typing import Any

from hestia_common import failures
from hestia_common.search import named
from hestia_common.module_kit import Invalid, NotFound, new_id, now_iso

from .parse import parse
from .preview import Pictures, readable, to_html
from .render import FORMATS, THEMES, RenderError, check, render
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_calliope.service")
MAX_HTML = 200_000
MAX_FILE_MB = 15                                                 # the cap of an Archive blob
MAX_DEPTH = 8


def filename(title: str, ext: str) -> str:
    slug = re.sub(r"[^\w\- ]+", "", title, flags=re.U).strip().replace(" ", "-")[:60] or "document"
    return f"{slug}.{ext}"


class Documents:
    def __init__(self, store, hub, get=lambda k, d=None: d):
        self.store = store
        self.hub = hub
        self.get = get
        self.pictures = Pictures()

    # ── writing ──────────────────────────────────────────────────────────
    def _save_blob(self, data: bytes, mime: str, name: str) -> str:
        meta = self.hub.ok("archive", "POST", "api/blobs", body={
            "owner_module": "calliope", "content_type": mime, "data_base64": base64.b64encode(data).decode(),
            "meta": {"name": name, "kind": "document"}}, timeout=30) or {}
        if not meta.get("blob_id"):
            raise Invalid(tr("The file was not saved. {0}", failures.say("off", archive=True)))
        return meta["blob_id"]

    def _drop_blob(self, blob_id: str) -> None:
        """Its record is already gone or points elsewhere; the same bytes are one file in Archive (a copy, the same
        upload twice), so it goes only with the last document that holds it."""
        if any(d.get("blob_id") == blob_id for d in self.store.items("document")):
            return
        try:
            self.hub.ok("archive", "DELETE", f"api/blobs/{blob_id}", timeout=10)
        except Exception as exc:
            logger.warning("[🔄] event=calliope_blob_delete_failed error=%s fallback=orphan_blob", exc)

    def create(self, title: str, html: str, fmt: str = "", theme: str = "", must_contain: Any = None,
               folder: str = "", document: str = "") -> dict:
        """A new document, or a new content for ``document`` (same place, same id)."""
        old = self.pick(document) if document else {}
        title = str(title or old.get("title") or "").strip()[:120]
        if not title:
            raise Invalid(tr("a title is needed"))
        fmt = str(fmt or (old.get("format") if old.get("format") in FORMATS else "") or "pdf").lower().lstrip(".")
        if fmt not in FORMATS:
            raise Invalid(tr("format: pdf, docx or xlsx"))
        if len(html or "") > MAX_HTML:
            raise Invalid(tr("text too long"))
        theme = theme if theme in THEMES else old.get("theme") or self.get("calliope.theme", "modern") or "modern"
        must = [must_contain] if isinstance(must_contain, str) else list(must_contain or [])
        blocks = parse(html)
        if not blocks:
            raise Invalid(tr("the text of the document is empty"))
        try:
            data = render(fmt, blocks, title, theme)
        except RenderError as exc:
            raise Invalid(str(exc)) from None
        except Exception as exc:                                 # noqa: BLE001 — a layout the format cannot hold
            logger.warning("[🔄] event=calliope_render_failed format=%s error=%s", fmt, exc)
            raise Invalid(tr("I can't lay out this document: make the tables and the words simpler")) from None
        verdict = check(fmt, data, title, [str(m)[:200] for m in must][:20])
        if not verdict["ok"]:
            logger.warning("event=calliope_check_failed format=%s missing=%d", fmt, len(verdict["missing"]))
            return {"created": False, "check": verdict,
                    "error": tr("the document did not pass the check: missing ") + "; ".join(verdict["missing"][:5])}
        mime, ext = FORMATS[fmt]
        name = filename(title, ext)
        blob_id = self._save_blob(data, mime, name)
        did, now = old.get("id") or new_id("doc"), now_iso()
        rec = {"title": title, "format": fmt, "theme": theme, "name": name, "mime": mime, "blob_id": blob_id,
               "size": len(data), "pages": verdict["pages"], "check": verdict, "created_at": old.get("created_at") or now,
               "updated_at": now, "by": "assistant",
               "folder": self.folder_by_path(folder) if folder else old.get("folder") or ""}
        self.store.upsert("document", did, rec, ref_id=blob_id)
        self.store.upsert("text", did, {"html": html}, parent_id=did)
        if old:
            self._drop_blob(old["blob_id"])
        logger.info("event=calliope_document_created format=%s theme=%s pages=%d size=%d changed=%s", fmt, theme,
                    verdict["pages"], len(data), bool(old))
        return {"created": True, "changed": bool(old), **rec, "id": did}

    def upload(self, name: str, data_b64: str, folder: str = "") -> dict:
        """One of the owner's own files, kept as it is."""
        name = re.sub(r"[\\/\x00-\x1f]+", " ", str(name or "")).strip()[-120:]
        stem, _, ext = name.rpartition(".")
        if not stem:
            stem, ext = name, ""
        if not stem:
            raise Invalid(tr("a name is needed"))
        try:
            data = base64.b64decode(str(data_b64 or "").split(",", 1)[-1], validate=True)
        except (binascii.Error, ValueError):
            raise Invalid(tr("the file did not arrive whole, try again")) from None
        if not data:
            raise Invalid(tr("the file is empty"))
        if len(data) > MAX_FILE_MB * 1024 * 1024:
            raise Invalid(tr("the file is too big, at most {0} MB", MAX_FILE_MB))
        mime = FORMATS[ext.lower()][0] if ext.lower() in FORMATS else mimetypes.guess_type(name)[0] or "application/octet-stream"
        did, now = new_id("doc"), now_iso()
        blob_id = self._save_blob(data, mime, name)
        rec = {"title": stem, "format": ext.lower(), "name": name, "mime": mime, "blob_id": blob_id, "size": len(data),
               "created_at": now, "updated_at": now, "by": "owner", "folder": self._live_folder(folder)}
        self.store.upsert("document", did, rec, ref_id=blob_id)
        logger.info("event=calliope_file_uploaded format=%s size=%d", ext.lower() or "-", len(data))
        return {**rec, "id": did}

    def paper(self, title: str, data_b64: str, ext: str, mime: str, folder: str, facts: dict) -> tuple[dict, bool]:
        """A paper that came from the chat, as it is, with its ``facts``. False = the very same file is already here."""
        data = base64.b64decode(data_b64)
        if not data:
            raise Invalid(tr("the file is empty"))
        self.store.refresh()
        name, now = filename(title, ext), now_iso()
        blob_id = self._save_blob(data, mime, name)
        same = next((d for d in self.store.items("document") if d.get("blob_id") == blob_id and not d.get("trashed_at")), None)
        if same:
            return self._shown(same), False
        did = new_id("doc")
        rec = {"title": title, "format": ext, "name": name, "mime": mime, "blob_id": blob_id, "size": len(data), "created_at": now,
               "updated_at": now, "by": "owner", "folder": self.folder_by_path(folder), "facts": facts}
        self.store.upsert("document", did, rec, ref_id=blob_id)
        return {**rec, "id": did}, True

    # ── reading ──────────────────────────────────────────────────────────
    @staticmethod
    def _shown(d: dict) -> dict:
        return {"by": "assistant", "folder": "", **d, "updated_at": d.get("updated_at") or d.get("created_at"),
                "readable": readable(d.get("format") or "")}

    def _hidden(self) -> set[str]:
        """Folders in the trash, with everything inside them."""
        rows = {f["id"]: f for f in self.store.items("folder")}
        out = {k for k, f in rows.items() if f.get("trashed_at")}
        grew = True
        while grew:
            more = {k for k, f in rows.items() if f.get("parent") in out} - out
            out |= more
            grew = bool(more)
        return out

    def list(self, limit: int = 30) -> list[dict]:
        self.store.refresh()
        hidden = self._hidden()
        rows = [self._shown(d) for d in self.store.items("document") if not d.get("trashed_at") and d.get("folder") not in hidden]
        return sorted(rows, key=lambda d: d["updated_at"] or "", reverse=True)[:limit]

    def folders(self) -> list[dict]:
        """Live folders by name, with ``path`` («House / Visits») and how many things are inside."""
        self.store.refresh()
        hidden = self._hidden()
        rows = {f["id"]: f for f in self.store.items("folder") if f["id"] not in hidden}
        docs = self.list(10_000)
        def path(f: dict) -> str:
            names, seen = [], set()
            while f and f["id"] not in seen:
                seen.add(f["id"])
                names.append(f["name"])
                f = rows.get(f.get("parent") or "")
            return " / ".join(reversed(names))
        out = [{**f, "parent": f.get("parent") if f.get("parent") in rows else "", "path": path(f),
                "files": sum(d["folder"] == f["id"] for d in docs), "folders": sum(x.get("parent") == f["id"] for x in rows.values())}
               for f in rows.values()]
        return sorted(out, key=lambda f: f["path"].casefold())

    def trash(self) -> dict:
        """What was thrown away: a folder counts once, its content comes back with it."""
        self.store.refresh()
        docs, dirs = list(self.store.items("document")), list(self.store.items("folder"))
        inside = lambda f: {"files": sum(d.get("folder") == f["id"] for d in docs), "folders": sum(x.get("parent") == f["id"] for x in dirs)}
        return {"items": sorted((self._shown(d) for d in docs if d.get("trashed_at")), key=lambda d: d["trashed_at"], reverse=True),
                "folders": sorted(({**f, **inside(f)} for f in dirs if f.get("trashed_at")), key=lambda f: f["trashed_at"], reverse=True)}

    def find(self, did: str) -> dict:
        self.store.refresh()
        d = self.store.data("document", did)
        if not d:
            raise NotFound(tr("document not found"))
        return self._shown(d)

    def pick(self, ref: str) -> dict:
        """A document by id or by what the owner calls it (the title, then a part of it)."""
        ref = str(ref or "").strip()
        self.store.refresh()
        if self.store.data("document", ref):
            return self.find(ref)
        rows = self.list(10_000)
        hit = next((d for d in rows if ref.casefold() == d["name"].casefold()), None) \
            or next(iter(named(ref, rows, lambda d: d["title"])), None)
        if not hit:
            raise NotFound(tr("document not found"))
        return hit

    def file(self, did: str) -> tuple[dict, bytes]:
        d = self.find(did)
        blob = self.hub.ok("archive", "GET", f"api/blobs/{d['blob_id']}/base64", timeout=30) or {}
        return d, base64.b64decode(blob.get("data_b64") or "")

    def text(self, ref: str) -> dict:
        """The content as simple HTML: the one it was made from, else what can be read in the file."""
        d = self.pick(ref)
        html = (self.store.data("text", d["id"]) or {}).get("html") or ""
        if not html:
            try:
                html = to_html(d["format"], self.file(d["id"])[1])
            except Exception as exc:
                logger.warning("[🔄] event=calliope_text_unreadable format=%s error=%s", d["format"], exc)
        return {**{k: d.get(k) for k in ("id", "title", "format", "folder", "by")}, "html": html, **({"facts": d["facts"]} if d.get("facts") else {})}

    def _view(self, did: str) -> tuple:
        d = self.find(did)
        return d["blob_id"], d["format"], lambda: self.file(did)[1], d["title"], d.get("theme") or "modern"

    def pages(self, did: str) -> int:
        try:
            return self.pictures.count(*self._view(did))
        except NotFound:
            raise
        except Exception as exc:                                 # a broken or locked file: downloaded, not shown
            logger.warning("[🔄] event=calliope_preview_failed error=%s fallback=no_preview", exc)
            return 0

    def picture(self, did: str, n: int = 0, width: int = 900) -> bytes:
        try:
            out = self.pictures.page(*self._view(did), n, width)
        except NotFound:
            raise
        except Exception as exc:
            logger.warning("[🔄] event=calliope_preview_failed error=%s fallback=no_preview", exc)
            out = None
        if not out:
            raise NotFound(tr("no preview for this file"))
        return out

    # ── folders, moving, trash (ids of documents and of folders together) ─
    def _live_folder(self, fid: str | None) -> str:
        fid = str(fid or "")
        if fid and (not self.store.data("folder", fid) or fid in self._hidden()):
            raise NotFound(tr("folder not found"))
        return fid

    @staticmethod
    def _folder_name(name: str) -> str:
        name = re.sub(r"[/\\\s]+", " ", str(name or "")).strip()[:60]
        if not name:
            raise Invalid(tr("a name is needed"))
        return name

    def new_folder(self, name: str, parent: str = "") -> dict:
        self.store.refresh()
        name, parent = self._folder_name(name), self._live_folder(parent)
        rows = {f["id"]: f for f in self.folders()}
        same = next((f for f in rows.values() if f["parent"] == parent and f["name"].casefold() == name.casefold()), None)
        if same:
            return same
        if parent and rows[parent]["path"].count(" / ") + 2 > MAX_DEPTH:
            raise Invalid(tr("too many folders one inside the other"))
        fid = new_id("fld")
        rec = {"name": name, "parent": parent, "created_at": now_iso(), "updated_at": now_iso()}
        self.store.upsert("folder", fid, rec)
        return {**rec, "id": fid}

    def folder_by_path(self, path: str) -> str:
        """«House / Visits» → its id, made when missing; an id is fine too, '' or «/» = no folder."""
        self.store.refresh()
        if self.store.data("folder", str(path or "")):
            return self._live_folder(path)
        fid = ""
        for part in [x.strip() for x in re.split(r"[/›>]", str(path or "")) if x.strip()]:
            fid = self.new_folder(part, fid)["id"]
        return fid

    def _entry(self, eid: str) -> tuple[str, dict]:
        for kind in ("document", "folder"):
            d = self.store.data(kind, eid)
            if d:
                return kind, {k: v for k, v in d.items() if k != "id"}
        raise NotFound(tr("document not found"))

    def _write(self, kind: str, eid: str, rec: dict) -> None:
        self.store.upsert(kind, eid, rec, ref_id=rec.get("blob_id"))

    def rename(self, eid: str, name: str) -> dict:
        self.store.refresh()
        kind, rec = self._entry(eid)
        if kind == "folder":
            rec["name"] = self._folder_name(name)
        else:
            title = str(name or "").strip()[:120]
            if not title:
                raise Invalid(tr("a name is needed"))
            ext = rec["name"].rpartition(".")[2] if "." in rec["name"] else ""
            rec.update(title=title, name=filename(title, ext) if ext else title)
        rec["updated_at"] = now_iso()
        self._write(kind, eid, rec)
        return {"id": eid, "name": name}

    def move(self, ids: list[str], folder: str = "") -> dict:
        self.store.refresh()
        folder = self._live_folder(folder)
        above, cur = set(), folder
        while cur and cur not in above:                          # a folder never goes inside itself
            above.add(cur)
            cur = (self.store.data("folder", cur) or {}).get("parent") or ""
        n = 0
        for eid in ids:
            kind, rec = self._entry(eid)
            if kind == "folder" and eid in above:
                raise Invalid(tr("a folder can't go inside itself"))
            rec["parent" if kind == "folder" else "folder"] = folder
            self._write(kind, eid, rec)
            n += 1
        return {"moved": n, "folder": folder}

    def copy(self, did: str) -> dict:
        d, data = self.file(did)
        rec = {k: v for k, v in d.items() if k not in ("id", "readable", "trashed_at")}
        rec.update(title=tr("{0} (copy)", d["title"])[:120], blob_id=self._save_blob(data, d["mime"], d["name"]), created_at=now_iso(), updated_at=now_iso())
        new = new_id("doc")
        self._write("document", new, rec)
        html = (self.store.data("text", did) or {}).get("html")
        if html:
            self.store.upsert("text", new, {"html": html}, parent_id=new)
        return {**rec, "id": new}

    def throw(self, ids: list[str]) -> dict:
        self.store.refresh()
        for eid in ids:
            kind, rec = self._entry(eid)
            self._write(kind, eid, {**rec, "trashed_at": now_iso()})
        return {"trashed": len(ids)}

    def restore(self, ids: list[str]) -> dict:
        """Back where it was, or at the top when that folder is gone."""
        self.store.refresh()
        for eid in ids:
            kind, rec = self._entry(eid)
            rec.pop("trashed_at", None)
            place = "parent" if kind == "folder" else "folder"
            if rec.get(place) and (rec[place] in self._hidden() or not self.store.data("folder", rec[place])):
                rec[place] = ""
            self._write(kind, eid, rec)
        return {"restored": len(ids)}

    def delete(self, eid: str) -> dict:
        """For good: the file too, and all that a folder holds."""
        self.store.refresh()
        kind, rec = self._entry(eid)
        if kind == "folder":
            for f in [f["id"] for f in self.store.items("folder") if f.get("parent") == eid]:
                self.delete(f)
            for d in [d["id"] for d in self.store.items("document") if d.get("folder") == eid]:
                self.delete(d)
        else:
            self.store.delete("text", eid)
        self.store.delete(kind, eid)
        if kind == "document":
            self._drop_blob(rec["blob_id"])
        return {"deleted": True, "title": rec.get("title") or rec.get("name")}

    def empty_trash(self) -> dict:
        t = self.trash()
        rows = [*t["folders"], *t["items"]]
        for r in rows:
            if self.store.data("document", r["id"]) or self.store.data("folder", r["id"]):   # a folder may have taken it along
                self.delete(r["id"])
        return {"deleted": len(rows)}

    def send(self, did: str) -> dict:
        """To the owner's Telegram, as a file, through Hermes (the only one that writes to the owner)."""
        d = self.find(did)
        ok = self.hub.notify({"event_type": "service.action_required", "domain": "documents", "entity_id": f"calliope-send-{new_id()}",
                              "payload": {"kind": "calliope.file", "service": "calliope", "_source": tr("Documents"), "_title": d["title"],
                                          "_message": tr("Here is the file you asked me for."), "level": "info", "target": "owner", "icon": "file",
                                          "_origin": {"client": "telegram"},
                                          "files": [{"blob_id": d["blob_id"], "name": d["name"], "mime": d["mime"]}]}})
        if not ok:
            raise Invalid(tr("It was not sent: Telegram is not linked, or the part that sends does not answer."))
        return {"sent": True, "title": d["title"]}
