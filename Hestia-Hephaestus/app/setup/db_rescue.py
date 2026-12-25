"""The database that does not open any more after a power cut (dossier ``docs/work/2026-12-25-from-zero-and-power-cut``).

Postgres repairs itself after a normal power cut. When the disk lost its own files it stops at every start, saying why:
only then its folder is moved aside (never deleted: ``damaged-db`` in the volume of the backups), a new empty database
starts and Archive, which finds ``rescue.json``, fills it from the newest safety copy.
"""
from __future__ import annotations

import logging
import re
import threading
import time

logger = logging.getLogger("hestia_hephaestus.db_rescue")

DB, ARCHIVE = "hestia_db", "hestia_archive"
DATA_DIR, BACKUPS_DIR = "/var/lib/postgresql/data", "/code/backups"
#: What Postgres writes when its files are ruined; a full disk or a wrong password is none of these.
RUINED = re.compile(r"PANIC:|PG_CONTROL_VERSION 0\b|could not locate a valid checkpoint record|invalid checkpoint record|incorrect checksum in control file"
                    r"|control file appears to be corrupt|could not read from control file|could not read file \"global/pg_"
                    r"|could not open file \"(?:/var/lib/postgresql/data/)?(?:global|base)/|is not a valid data directory", re.I)
MOVE = (f"set -e; ls {BACKUPS_DIR}/safety/copy-*.dump >/dev/null; "
        f"rm -rf {BACKUPS_DIR}/damaged-db; mkdir -p {BACKUPS_DIR}/damaged-db; cp -a {DATA_DIR}/. {BACKUPS_DIR}/damaged-db/; "
        f"echo '{{}}' > {BACKUPS_DIR}/rescue.json; sync; find {DATA_DIR} -mindepth 1 -delete; sync")


def _client():
    import docker
    return docker.from_env()


def ruined(db) -> bool:
    """Stopping again and again, and its own last words say that the files are ruined."""
    if db.status not in ("restarting", "exited") and int(db.attrs.get("RestartCount") or 0) < 3:
        return False
    return bool(RUINED.search(db.logs(tail=15).decode("utf-8", "replace")))


def check(client=None) -> bool:
    """One look; True = the database was made again. Without a safety copy nothing is touched."""
    client = client or _client()
    db = client.containers.get(DB)
    if not ruined(db):
        return False
    logger.error("event=db_files_ruined action=rescue")
    archive = client.containers.get(ARCHIVE)
    archive.stop(timeout=10)
    db.stop(timeout=10)
    try:
        client.containers.run(db.image.id, command=["-c", MOVE], entrypoint=["bash"], user="0", remove=True,
                              network_mode="none", volumes_from=[DB, ARCHIVE])
    finally:
        db.start()
        archive.start()
    logger.warning("[🔄] event=db_made_again next=archive_restores_safety_copy")
    return True


def watch(every: float = 30, looks: int = 20) -> threading.Thread:
    """The first ten minutes after a start: a power cut shows itself there."""
    def body() -> None:
        for _ in range(looks):
            time.sleep(every)
            try:
                if check():
                    return
            except Exception as exc:
                logger.warning("[🔄] event=db_rescue_look_failed error=%s", exc)
    thread = threading.Thread(target=body, name="db-rescue", daemon=True)
    thread.start()
    return thread
