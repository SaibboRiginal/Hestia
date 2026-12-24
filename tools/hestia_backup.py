"""Backup of Hestia from a terminal (host side). Runs the Archive container's backup CLI with ``docker exec``.

  python tools/hestia_backup.py list                     # backups on Google Drive
  python tools/hestia_backup.py status
  python tools/hestia_backup.py restore <name>           # roll back to a backup on Drive (asks RESTORE)
  python tools/hestia_backup.py restore --file <path>    # a .enc file downloaded by hand (copied in first)
  python tools/hestia_backup.py undo                     # back to the data just before the last restore
  python tools/hestia_backup.py decrypt <path>           # .enc → .dump next to it (needs the passphrase in .env)

The panel in the WebUI (Settings → System → Archive → Backup) does the same. SPEC:
docs/work/2026-10-20-backup-drive/SPEC.md §3.4.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _texts import tr  # noqa: E402  texts in the owner's language

CONTAINER = "hestia_archive"
IMPORT_DIR = "/code/backups/import"


def _docker(*args: str, interactive: bool = False) -> int:
    cmd = ["docker", *args]
    if interactive:                    # keep stdin (the RESTORE confirmation), a terminal only when there is one
        cmd = ["docker", args[0], "-it" if sys.stdin.isatty() else "-i", *args[1:]]
    return subprocess.call(cmd)


def _copy_in(path: str) -> str:
    src = Path(path)
    if not src.is_file():
        sys.exit(tr("{0} does not exist.", src))
    _docker("exec", CONTAINER, "mkdir", "-p", IMPORT_DIR)
    if _docker("cp", str(src), f"{CONTAINER}:{IMPORT_DIR}/{src.name}") != 0:
        sys.exit(tr("Copy into the container failed: is Hestia running?"))
    return src.name


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    args, copied = list(argv), ""
    if args[0] == "restore" and "--file" in args:
        i = args.index("--file")
        if i + 1 >= len(args):
            sys.exit(tr("restore --file: the path is missing"))
        copied = _copy_in(args[i + 1])
        args[i:i + 2] = ["--local", copied]
    if args[0] == "decrypt" and len(args) > 1:
        src = Path(args[1])
        name = _copy_in(args[1])
        rc = _docker("exec", CONTAINER, "python", "-m", "app.backup.cli", "decrypt", name)
        if rc == 0:
            out = src.with_name(src.name + ".dump")
            rc = _docker("cp", f"{CONTAINER}:{IMPORT_DIR}/{name}.dump", str(out))
            if rc == 0:
                out.chmod(0o600)               # everything the assistant knows, readable: for this user only
                print(tr("{0} written", out))
        _docker("exec", CONTAINER, "rm", "-f", f"{IMPORT_DIR}/{name}.dump", f"{IMPORT_DIR}/{name}")
        return rc
    rc = _docker("exec", CONTAINER, "python", "-m", "app.backup.cli", *args, interactive=True)
    if copied:                                 # only a copy: without this every restore left one in the volume for ever
        _docker("exec", CONTAINER, "rm", "-f", f"{IMPORT_DIR}/{copied}")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
