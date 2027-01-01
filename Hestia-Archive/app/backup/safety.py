"""Safety copy: the whole database in one file on this computer, every few minutes, only when something changed
(dossier ``docs/work/2026-12-25-from-zero-and-power-cut``).

What the owner saves is on the disk at once (Postgres). This copy is for the rare day when a power cut ruins the
database's own files: Hephaestus sees that it cannot open, puts them aside and leaves ``rescue.json``; Archive finds an
empty database at start and fills it from here. No passphrase and no internet, unlike the backup on Google Drive.
"""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from hestia_common import safe_file
from hestia_common.i18n import t as tr

from .service import BackupService, JobBusy, _short, now_iso

logger = logging.getLogger("hestia_archive.backup")

#: They change by themselves all day: alone they are no reason to write a new copy (a microSD wears out by writing).
NOISY = ("llm_usage", "background_calls", "presence_changes", "presence_signals", "presence_snapshot",
         "outbound_events", "dispatch_logs")
KEEP = 3


class SafetyCopies:
    def __init__(self, service: BackupService):
        self.service = service
        self.folder = Path(service.workdir) / "safety"
        self._last_changes: int | None = None

    def files(self) -> list[Path]:
        return sorted(self.folder.glob("copy-*.dump"), reverse=True) if self.folder.is_dir() else []

    def run(self) -> dict:
        changes = self.service.pg.changes(NOISY)
        if changes == self._last_changes and self.files():
            return {"copied": False}
        try:
            return {"copied": True, **self.service.exclusive("safety_copy", self._copy, changes)}
        except JobBusy:
            return {"copied": False, "busy": True}            # a backup is running: next round

    def _copy(self, changes: int) -> dict:
        self.folder.mkdir(parents=True, exist_ok=True)
        part = self.folder / "copy.part"
        counts = self.service.pg.dump(part)
        safe_file.settle(part)
        target = self.folder / f"copy-{datetime.now():%Y%m%d-%H%M%S}.dump"
        part.replace(target)
        safe_file.settle(self.folder)
        for old in self.files()[KEEP:]:
            old.unlink(missing_ok=True)
        self._last_changes = changes
        logger.info("event=safety_copy_done bytes=%d rows=%d", target.stat().st_size, sum(counts.values()))
        return {"name": target.name, "size": target.stat().st_size, "rows": sum(counts.values())}

    # ── after a power cut that ruined the database ────────────────────────────
    @property
    def _asked(self) -> Path:
        return Path(self.service.workdir) / "rescue.json"

    def rescue(self) -> bool:
        """At start: the database was just made again (``rescue.json``) → the newest copy that opens goes back in."""
        if not self._asked.exists():
            return False
        for copy in self.files():
            try:
                self.service.restore_copy(copy)
            except Exception as exc:
                logger.warning("[🔄] event=safety_copy_unreadable name=%s error=%s fallback=older_copy", copy.name, _short(exc))
                continue
            when = datetime.strptime(copy.stem, "copy-%Y%m%d-%H%M%S")
            self._done({"ok": True, "copy": copy.name})
            self.service.notify({"key": "archive.rescue", "title": tr("Data repaired"), "level": "warning",
                                 "text": tr("A power cut had damaged the data. I put back the copy of {0:%d/%m/%Y %H:%M}: what came after is lost.", when)})
            return True
        self._done({"ok": False})
        logger.error("event=safety_rescue_failed reason=no_copy")
        self.service.notify({"key": "archive.rescue", "title": tr("Data damaged"), "level": "error",
                             "text": tr("A power cut damaged the data and no copy on this computer opens. If you have a backup on Google Drive, restore it from Settings.")})
        return False

    def _done(self, result: dict) -> None:
        safe_file.write_json(self._asked.with_name("rescue-last.json"), {**result, "at": now_iso()})
        self._asked.unlink(missing_ok=True)
        safe_file.settle(self._asked.parent)
