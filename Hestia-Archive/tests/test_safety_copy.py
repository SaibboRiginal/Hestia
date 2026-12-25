"""The copy on this computer and the repair after a power cut (docs/work/2026-12-25-from-zero-and-power-cut)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from app.backup.safety import KEEP, SafetyCopies
from app.backup.service import BackupService

from .test_backup_service import FakePg

pytestmark = pytest.mark.unit


@pytest.fixture
def desk(tmp_path):
    pg, notes = FakePg(), []
    pg.moved = 1
    pg.changes = lambda without=(): pg.moved
    service = BackupService(pg=pg, remote=None, workdir=tmp_path, passphrase=lambda: "", setting=lambda k, d: d,
                            notify=notes.append, migrate=lambda db: None, before_swap=lambda: None,
                            after_swap=lambda: None, tz="Europe/Rome")
    return SafetyCopies(service), pg, notes, tmp_path


def test_a_copy_only_when_something_changed_and_no_passphrase(desk):
    safety, pg, _, _ = desk
    assert safety.run()["copied"] is True
    assert safety.run() == {"copied": False}
    pg.moved = 2
    assert safety.run()["copied"] is True


def test_only_the_last_ones_stay(desk):
    safety, pg, _, tmp = desk
    (tmp / "safety").mkdir()
    for n in range(5):
        (tmp / "safety" / f"copy-2026010{n + 1}-100000.dump").write_bytes(b"old")
    safety.run()
    names = [f.name for f in safety.files()]
    assert len(names) == KEEP and names[0].startswith(f"copy-{datetime.now():%Y}") and "copy-20260105-100000.dump" in names


def test_the_data_come_back_from_the_newest_copy_that_opens(desk):
    safety, pg, notes, tmp = desk
    safety.run()
    good = safety.files()[0].rename(tmp / "safety" / "copy-20260101-100000.dump")
    (tmp / "safety" / "copy-20260101-100800.dump").write_bytes(b"cut")          # the power went while the disk wrote it
    pg.counts_live = {}                                                          # the database made again: empty
    assert safety.rescue() is False                                              # nobody asked
    (tmp / "rescue.json").write_text("{}")
    assert safety.rescue() is True
    assert pg.counts_live == {"diary": 3, "blobs": 1}
    assert not (tmp / "rescue.json").exists() and good.exists()
    assert "01/01/2026 10:00" in notes[-1]["text"]


def test_without_a_copy_it_is_said_once(desk):
    safety, _, notes, tmp = desk
    (tmp / "rescue.json").write_text("{}")
    assert safety.rescue() is False and notes[-1]["level"] == "error"
    assert safety.rescue() is False and len(notes) == 1
