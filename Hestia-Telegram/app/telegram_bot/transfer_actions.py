"""Export and import from Telegram (dossier docs/work/2026-10-24-whole-cindy-brainstorm F; format and module contract:
docs/work/2026-10-20-import-export).

Like the WebUI page, the client orchestrates: every module exports and imports only its own data through Hub
``/route/<svc>/api/transfer/*``; Telegram builds or reads the same ``.hestia`` file (gzip JSON).

- «Export data»: every module that has export, without photos (Telegram file limits) → sent as a document.
- «Import data»: asks for the ``.hestia`` file, shows the preview (dry run, always first), then «Import»
  (mode *merge*: adds and updates, never deletes). Before writing, the current data of the same modules is sent
  back as a document «before the import»: importing that file restores the previous state.
The file waits in memory for 30 minutes at most (personal data: never written to disk here).
- «Restore a backup» / «Undo restore»: the owner's own restore of a Google Drive backup (Archive
  ``/api/backup/restore`` · ``/undo``); there is deliberately no assistant tool for it.
"""
from __future__ import annotations

import base64
import gzip
import json
import logging
import time
import uuid
import zlib
from datetime import datetime, timezone

import requests

from telegram_bot import catalog, core, ui
from telegram_bot.inputs import human_datetime
from telegram_bot.render import Action, Rendered
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_telegram.transfer")

FORMAT = 1
_TTL = 1800
_pending: dict[str, dict] = {}


class TransferError(Exception):
    user_facing = True


def modules() -> dict[str, dict]:
    """Modules advertising the ``transfer`` capability on Hub."""
    try:
        resp = requests.get(f"{core.HUB_API_URL}/registry/services", timeout=10)
        services = (resp.json() or {}).get("services") or []
    except Exception as exc:  # noqa: BLE001
        logger.warning("event=transfer_registry_failed error=%s", exc)
        raise TransferError(ui.reason(exc)) from exc
    return {s["name"]: s["capabilities"]["transfer"] for s in services
            if isinstance(s, dict) and isinstance((s.get("capabilities") or {}).get("transfer"), dict)}


def build(owners: list[str]) -> dict:
    data = {"hestia": "transfer", "format": FORMAT, "exported_at": datetime.now(timezone.utc).isoformat(),
            "since": None, "include_files": False, "modules": {}, "files": {}}
    for owner in owners:
        ok, out = catalog.route(owner, "api/transfer/export", "POST",
                                body={"sections": None, "since": None, "include_files": False}, timeout=120)
        if ok and isinstance(out, dict):
            data["modules"][owner] = out
        else:
            logger.warning("[🔄] event=transfer_export_module_failed module=%s fallback=skip", owner)
    return data


def encode(data: dict) -> bytes:
    return gzip.compress(json.dumps(data, ensure_ascii=False).encode())


def decode(raw: bytes) -> dict:
    try:
        data = json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
    except (OSError, EOFError, zlib.error, ValueError) as exc:        # also a file cut short
        raise TransferError(tr("This file is not a Hestia file.")) from exc
    if not isinstance(data, dict) or data.get("hestia") != "transfer" or data.get("format", 1) not in range(1, FORMAT + 1) \
            or not isinstance(data.get("modules"), dict) or not all(isinstance(m, dict) for m in data["modules"].values()):
        raise TransferError(tr("This file is not from Hestia, or is from a newer version."))
    return data


def _count(data: dict) -> int:
    return sum(len(s.get("records") or []) for m in data["modules"].values() for s in (m.get("sections") or {}).values())


def run(data: dict, *, dry_run: bool, available: dict) -> dict[str, dict]:
    reports = {}
    for owner, block in data["modules"].items():
        if owner not in available:
            reports[owner] = {"missing": True}
            continue
        ok, rep = catalog.route(owner, "api/transfer/import", "POST", body={
            "data": block, "mode": "merge", "dry_run": dry_run, "sections": None, "files_map": {}}, timeout=120)
        reports[owner] = rep if ok and isinstance(rep, dict) else {"error": True}
    return reports


def _lines(reports: dict, labels: dict) -> list[str]:
    lines = []
    for owner, rep in reports.items():
        name = labels.get(owner) or owner.title()
        if rep.get("missing"):
            lines.append(ui.item(name, [tr("not here, skipped")]))
            continue
        if rep.get("error"):
            lines.append(ui.item(name, [tr("does not answer")]))
            continue
        totals = {k: 0 for k in ("added", "updated", "unchanged", "skipped", "problems")}
        for r in (rep.get("sections") or {}).values():
            for k in totals:
                totals[k] += int(r.get(k) or 0)
        parts = [tr(label, totals[k]) for k, label in (("added", "{0} new"), ("updated", "{0} updated"),
                                                       ("skipped", "{0} ignored"), ("problems", "{0} problems"))
                 if totals[k]]
        lines.append(ui.item(name, parts or [tr("no changes")]))
    return lines


def _labels(available: dict) -> dict:
    return {k: str(v.get("label") or "") for k, v in available.items() if isinstance(v, dict)}


# ── tools ───────────────────────────────────────────────────────────────────
def export_data(chat_id, args):
    available = modules()
    if not available:
        raise TransferError(tr("No module has data to export right now."))
    data = build(sorted(available))
    name = f"hestia-{datetime.now().strftime('%Y-%m-%d')}.hestia"
    logger.info("event=telegram_transfer_export modules=%d records=%d", len(data["modules"]), _count(data))
    return Rendered(ui.card(tr("Data exported"), [
        tr("{0} items from {1} areas, without photos.", _count(data), len(data['modules'])),
        ui.note(tr("The file contains personal data: keep it to yourself. To bring it back: «Import data»."))]),
        document=(name, encode(data)))


def import_data(chat_id, args):
    f = args.get("file") or {}
    raw = base64.b64decode(f.get("data_b64") or "") if isinstance(f, dict) else b""
    if not raw:
        raise TransferError(tr("Send me the .hestia file."))
    data = decode(raw)
    available = modules()
    reports = run(data, dry_run=True, available=available)
    for token, p in list(_pending.items()):
        if p["at"] < time.time() - _TTL:
            _pending.pop(token, None)
    token = uuid.uuid4().hex[:10]
    _pending[token] = {"data": data, "chat_id": str(chat_id), "at": time.time()}
    logger.info("event=telegram_transfer_preview modules=%d records=%d", len(data["modules"]), _count(data))
    return Rendered(ui.card(tr("Import preview"), [
        *_lines(reports, _labels(available)),
        ui.note(tr("Merge: adds and updates, deletes nothing. First I send you a copy of how it is now."))],
        subtitle=tr("file of {0}", human_datetime(str(data.get('exported_at') or '')[:10]))),
        actions=[Action(tr("Import"), "import_confirm", {"token": token}, style="primary"),
                 Action(tr("Cancel"), "import_cancel", {"token": token})])


def import_confirm(chat_id, args):
    token = str(args.get("token") or "")
    p = _pending.pop(token, None)
    if not p or p["chat_id"] != str(chat_id):
        raise TransferError(tr("This preview has expired: send me the file again."))
    try:
        available = modules()
        owners = [o for o in p["data"]["modules"] if o in available]
        before = build(owners)
        if len(before["modules"]) < len(owners):          # the way back was promised: without it nothing is written
            raise TransferError(tr("I could not make a copy of how it is now, so I imported nothing: a part of {assistant} does not answer. Press «Import» again in a while."))
    except TransferError:
        _pending[token] = p
        raise
    reports = run(p["data"], dry_run=False, available=available)
    logger.info("event=telegram_transfer_import modules=%d", len(owners))
    return Rendered(ui.outcome(tr("Data imported")) + "\n" + "\n".join(_lines(reports, _labels(available))) + "\n"
                    + ui.note(tr("The file below is how it was before: import it to go back.")),
                    document=(f"hestia-before-{datetime.now().strftime('%Y-%m-%d-%H%M')}.hestia", encode(before)))


def import_cancel(chat_id, args):
    _pending.pop(str(args.get("token") or ""), None)
    return Rendered(ui.outcome(tr("Import cancelled")))


# ── restore a Drive backup (owner only: no assistant tool restores) ───────────
def restore_backup(chat_id, args):
    ok, hist = catalog.route("archive", "api/backup/list", timeout=30)
    items = (hist or {}).get("items") or [] if ok and isinstance(hist, dict) else []
    if not ok:
        raise TransferError(tr("I cannot read the backups. {0}", ui.reason(hist)))
    if not items:
        return Rendered(ui.card(tr("Restore a backup"), [ui.note(tr("No backup on Google Drive."))]))
    lines, actions = [], []
    for b in items[:6]:
        when = human_datetime(str(b.get("created_at") or ""))
        meta = [f"{int(b.get('size') or 0) / 1048576:.0f} MB"] + ([tr("verified")] if b.get("verified_at") else [])
        lines.append(ui.item(when, meta))
        actions.append(Action(tr("Restore {0}", when), "restore_confirm", {"file_id": str(b["id"])},
                              style="danger"))
    return Rendered(ui.card(tr("Restore a backup"), [*lines, ui.note(
        tr("All data goes back to how it was at that moment; today's can be brought back with «Undo restore»."))]),
        actions=actions)


def restore_confirm(chat_id, args):
    ok, out = catalog.route("archive", "api/backup/restore", "POST",
                            body={"file_id": str(args.get("file_id") or ""), "confirm": True}, timeout=30)
    if not ok:
        detail = (out or {}).get("detail") if isinstance(out, dict) else None
        message = detail.get("message") if isinstance(detail, dict) else None
        raise TransferError(tr("Restore not started: {0}.", message) if message else tr("Restore not started. {0}", ui.reason(out)))
    logger.info("event=telegram_backup_restore_started")
    return Rendered(ui.outcome(tr("Restore started")) + "\n" + ui.note(
        tr("It takes a few minutes: I'll tell you when it's done.")),
        actions=[Action(tr("Backup status"), "backup_status"), Action(tr("Undo restore"), "restore_cancel",
                                                                     style="danger")])


def restore_cancel(chat_id, args):
    ok, out = catalog.route("archive", "api/backup/undo", "POST", body={"confirm": True}, timeout=30)
    if not ok:
        raise TransferError(tr("There is no restore to undo.") if "nothing_to_undo" in str(out)
                            else tr("Not undone. {0}", ui.reason(out)))
    return Rendered(ui.outcome(tr("Going back to the data before the restore")))


def tools() -> list[catalog.Tool]:
    T = catalog.Tool
    return [
        T("export", "Export the data", "A file with your data and settings, to take to another Hestia",
          group="system", hints={"section": "Data and backups"}, handler=export_data),
        T("import", "Import data", "Brings data back from a .hestia file (you see a preview first)", group="system",
          hints={"section": "Data and backups"},
          schema={"type": "object", "required": ["file"], "properties": {"file": {
              "type": "string", "contentMediaType": "application/octet-stream", "title": "The .hestia file"}}},
          handler=import_data),
        T("import_confirm", "Confirm import", "", group="system", hints={"section": "internal"},
          schema={"type": "object", "properties": {"token": {"type": "string"}}, "required": ["token"]},
          writes=True, handler=import_confirm),
        T("import_cancel", "Cancel import", "", group="system", hints={"section": "internal"},
          schema={"type": "object", "properties": {"token": {"type": "string"}}, "required": ["token"]},
          handler=import_cancel),
        T("restore", "Restore a backup", "Brings all data back to a backup on Google Drive", group="system",
          hints={"section": "Data and backups"}, handler=restore_backup),
        T("restore_confirm", "f::Restore", "", group="system", hints={"section": "internal"},
          schema={"type": "object", "properties": {"file_id": {"type": "string"}}, "required": ["file_id"]},
          writes=True, destructive=True, handler=restore_confirm),
        T("restore_cancel", "Undo restore", "Back to the data before the last restore",
          group="system", hints={"section": "Data and backups"}, writes=True, destructive=True,
          handler=restore_cancel),
    ]
