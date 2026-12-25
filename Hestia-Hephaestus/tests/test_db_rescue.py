"""A database ruined by a power cut is made again only for that reason (docs/work/2026-12-25-from-zero-and-power-cut)."""
from __future__ import annotations

import pytest

from app.setup import db_rescue

pytestmark = pytest.mark.unit


class Box:
    def __init__(self, name, status="running", log=b"", restarts=0):
        self.name, self.status, self._log, self.attrs, self.did = name, status, log, {"RestartCount": restarts}, []
        self.image = type("I", (), {"id": "img"})()

    def logs(self, tail=0):
        return self._log

    def stop(self, timeout=0):
        self.did.append("stop")

    def start(self):
        self.did.append("start")


class Client:
    def __init__(self, db, fails=False):
        self.boxes, self.ran, self.fails = {"hestia_db": db, "hestia_archive": Box("hestia_archive")}, [], fails
        self.containers = self

    def get(self, name):
        return self.boxes[name]

    def run(self, image, **kw):
        self.ran.append(kw)
        if self.fails:
            raise RuntimeError("no copy")


@pytest.mark.parametrize("log", [b"PANIC:  could not locate a valid checkpoint record",
                                 b"DETAIL: The database cluster was initialized with PG_CONTROL_VERSION 0, but",
                                 b"FATAL:  could not open file \"global/pg_filenode.map\": No such file or directory"])
def test_ruined_files_are_moved_and_everything_starts_again(log):
    client = Client(Box("hestia_db", "restarting", log))
    assert db_rescue.check(client) is True
    assert client.boxes["hestia_db"].did == client.boxes["hestia_archive"].did == ["stop", "start"]
    assert "damaged-db" in client.ran[0]["command"][1]


@pytest.mark.parametrize("db", [Box("hestia_db", "running", b"PANIC: an old line"),
                                Box("hestia_db", "restarting", b"FATAL: could not write lock file: No space left on device"),
                                Box("hestia_db", "restarting", b"database system was not properly shut down; automatic recovery in progress"),
                                Box("hestia_db", "exited", b"initialized with PG_CONTROL_VERSION 1500, but the server was compiled with 1300")])
def test_any_other_trouble_is_left_alone(db):
    client = Client(db)
    assert db_rescue.check(client) is False and not client.ran and not db.did


def test_without_a_copy_the_database_is_only_started_again():
    client = Client(Box("hestia_db", "restarting", b"PANIC: x"), fails=True)
    with pytest.raises(RuntimeError):
        db_rescue.check(client)
    assert client.boxes["hestia_db"].did == ["stop", "start"]
