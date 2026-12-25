"""Small state files that survive a power cut (dossier ``docs/work/2026-12-25-from-zero-and-power-cut``).

``write_text`` puts the new content on the disk before it takes the place of the old one, so after the power goes the file
is whole: the old one or the new one, never empty or cut. Without the two ``fsync`` the new name can reach the
microSD before its content does.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


def write_text(path: str | os.PathLike, text: str, *, mode: int | None = None) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is None:
            mode = target.stat().st_mode & 0o777 if target.exists() else 0o644
        try:
            os.chmod(tmp, mode)
        except OSError:
            pass                               # a file system without permissions (Windows folders)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    settle(target.parent)


def write_json(path: str | os.PathLike, data: Any, *, indent: int | None = None, mode: int | None = None) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=indent), mode=mode)


def settle(path: str | os.PathLike) -> None:
    """The folder (a rename) or a finished file on the disk now. Where it cannot be asked, the system does it in seconds."""
    try:
        fd = os.open(str(path), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)
