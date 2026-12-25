"""``hestia_common.safe_file``: a small state file is whole after a power cut."""
import json
import os

import pytest

from hestia_common import safe_file

pytestmark = pytest.mark.unit


def test_the_old_file_stays_whole_when_writing_fails(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    safe_file.write_json(path, {"a": 1}, mode=0o600)
    assert json.loads(path.read_text()) == {"a": 1} and path.stat().st_mode & 0o777 == 0o600
    monkeypatch.setattr(os, "fsync", lambda fd: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(OSError):
        safe_file.write_json(path, {"a": 2})
    assert json.loads(path.read_text()) == {"a": 1} and [f.name for f in tmp_path.iterdir()] == ["state.json"]


def test_a_new_content_keeps_the_permissions(tmp_path):
    path = tmp_path / "token.json"
    safe_file.write_text(path, "x", mode=0o600)
    safe_file.write_text(path, "y")
    assert path.read_text() == "y" and path.stat().st_mode & 0o777 == 0o600
