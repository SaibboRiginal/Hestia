"""Wires the backup into Archive: settings (Themis), agenda rules (Chronos), notices (Hermes), the Backup panel
(plugin element shown in Archive's settings), the maintenance gate and the endpoints. All through Hub."""
from __future__ import annotations

import logging
import os
from pathlib import Path

import requests
from sqlalchemy import create_engine

from hestia_common import failures
from hestia_common.agenda_client import AgendaClient, job_rule
from hestia_common.plugin_client import PluginClient, settings_panel
from hestia_common.reminders import reminder_event
from hestia_common.settings_client import SettingsClient, setting

from .. import maintenance, schema
from ..routers.backup import build_router
from .pg import Pg
from .remote import DriveRemote
from .safety import SafetyCopies
from .service import BackupService
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_archive.backup")

HUB_API_URL = os.getenv("HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
TZ = os.getenv("TZ") or "Europe/Rome"
UI_DIST = os.getenv("ARCHIVE_UI_DIST", "/ui/dist")
SERVICE_VERSION = os.getenv("ARCHIVE_SERVICE_VERSION", "1.0.0")

settings = SettingsClient("archive").follow_personal()      # owner language for fixed texts (i18n)
settings.declare([
    setting("archive.backup.keep_daily", "Recent backups to keep", "int", 3, group="Backup", min=1, max=60,
            unit="days", help="One backup a day: how many of the latest stay on Google Drive."),
    setting("archive.backup.keep_monthly", "Monthly backups to keep", "int", 3, group="Backup", min=0, max=36,
            unit="months", help="Besides the recent ones, the first backup of each month for these months. 0 = none."),
])

agenda = AgendaClient("archive", HUB_API_URL)


def agenda_rules() -> list[dict]:
    return [
        job_rule("archive.backup", "Backup", service="archive", path="/api/backup/run",
                 recurrence="FREQ=DAILY", start_at="2026-01-01T03:30:00", tz=TZ,
                 description="Encrypted copy of all data on Google Drive (.hestia folder)."),
        job_rule("archive.safety_copy", "Copy on this computer", service="archive", path="/api/backup/safety",
                 recurrence="FREQ=MINUTELY;INTERVAL=8", start_at="2026-01-01T00:00:00", tz=TZ,
                 description="A copy of the data on this computer when something changed: if a power cut damages them, they come back from here."),
        job_rule("archive.backup_verify", "Backup check", service="archive", path="/api/backup/verify",
                 recurrence="FREQ=MONTHLY;BYMONTHDAY=1", start_at="2026-01-01T04:00:00", tz=TZ,
                 description="Restores the latest backup into a test database and checks it is complete."),
    ]


ui = PluginClient("archive", title="Archive", icon="memory", color="gray", kind="core", dist=UI_DIST,
                  description="Backup on Google Drive: history, check, restore.", version=SERVICE_VERSION)
ui.webui(entry="archive.js", api_prefix="/api/backup/",
         settings_panels=[settings_panel("backup", "Backup", element="archive-backup-panel", icon="history",
                                         help="Backup history on Google Drive, check and restore.")])


def _notify(ev: dict) -> None:
    """Problem notices for Marko via Hermes (generic texts; one live notice per key)."""
    if ev.get("closes"):
        body = {"event_type": "service.action_required", "domain": "system", "entity_id": f"{ev['key']}.ok",
                "payload": {"_message": ev["text"], "_title": ev["title"], "_level": "success", "_source": "archive",
                            "closes": ev["key"], "decision": "resolved", "outcome_text": ev["title"],
                            "service": "archive", "target": "owner"}}
    else:
        body = reminder_event(module="archive", domain="system", key=ev["key"], title=ev["title"], text=ev["text"],
                              actions=ev.get("actions") or [], level=ev.get("level", "warning"))
    try:
        requests.post(f"{HUB_API_URL}/route/hermes/api/events/ingest",
                      json={"method": "POST", "headers": {}, "query": {}, "body": body, "timeout_seconds": 8},
                      timeout=12)
    except Exception as exc:
        logger.warning("[🔄] event=backup_notify_failed key=%s error=%s", ev.get("key"), exc)


def _drive_connect() -> dict:
    """Google authorization link from the provider gateway (Hecate owns OAuth), for «Link Google Drive»."""
    try:
        resp = requests.post(f"{HUB_API_URL}/route/hecate/api/gateway/auth/initiate/google",
                             json={"method": "POST", "headers": {}, "query": {}, "body": {}, "timeout_seconds": 20},
                             timeout=25)
        routed = resp.json() or {}
        payload = routed.get("payload") or {}
        if int(routed.get("status_code", 500)) >= 400:
            why = payload.get("detail") if isinstance(payload, dict) else payload
            if isinstance(why, dict):
                why = why.get("message") or why.get("error")
            return {"ok": False, "message": str(why or failures.of_answer(int(routed.get("status_code", 500)), payload).text)[:300]}
        return {"ok": True, "auth_url": payload.get("auth_url") or payload.get("verification_url"),
                "user_code": payload.get("user_code"), "instructions": payload.get("instructions")}
    except Exception as exc:
        logger.warning("[🔄] event=backup_drive_connect_failed error=%s", exc)
        return {"ok": False, "message": failures.why(exc).text}


def setup(app, engine, database_url: str) -> BackupService | None:
    """Mount gate, endpoints, panel and settings. Not Postgres (tests on SQLite) → only the gate."""
    app.middleware("http")(maintenance.gate.middleware)
    app.include_router(ui.router())
    app.include_router(settings.router())
    try:
        pg = Pg(database_url)
    except Exception:
        logger.info("event=backup_disabled reason=not_postgres")
        return None

    def migrate(dbname: str) -> None:
        other = create_engine(engine.url.set(database=dbname))
        try:
            schema.migrate(other)
        finally:
            other.dispose()

    def before_swap() -> None:
        maintenance.gate.close()
        engine.dispose()

    def after_swap() -> None:
        try:
            engine.dispose()
            schema.migrate(engine)
            maintenance.new_epoch()
        finally:
            maintenance.gate.open()

    remote = DriveRemote(HUB_API_URL)
    service = BackupService(
        pg=pg, remote=remote, workdir=Path(maintenance.BACKUP_DIR),
        passphrase=lambda: os.getenv("HESTIA_BACKUP_PASSPHRASE", ""), setting=settings.get, notify=_notify,
        migrate=migrate, before_swap=before_swap, after_swap=after_swap, tz=TZ)
    safety = SafetyCopies(service)
    try:
        safety.rescue()                                  # the database was damaged and made again: the data go back in
    except Exception as exc:
        logger.error("event=safety_rescue_failed error=%s", exc)
    app.include_router(build_router(
        service, safety_copy=safety.run, passphrase_set=lambda: bool(os.getenv("HESTIA_BACKUP_PASSPHRASE", "").strip()),
        drive_status=remote.status, drive_connect=_drive_connect,
        settings_view=lambda: {"keep_daily": settings.get("archive.backup.keep_daily", 3),
                               "keep_monthly": settings.get("archive.backup.keep_monthly", 3)}))
    return service


def start() -> None:
    settings.start()
    agenda.register_async(agenda_rules)


def capabilities(base_url: str) -> dict:
    return ui.capabilities(base_url)
