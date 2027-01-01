"""Give only this computer's Atlas to a central home (a Raspberry), with nothing else of Hestia running here
(dossier docs/work/2026-12-31-all-listing-data, step 4).

A whole satellite (``install.ps1 -Join``) needs Docker and stops the other Hestia services of the computer. This one is
the same link, pairing code and key included, but its small Hub runs beside Atlas without Docker, on ports of its own: a
whole Hestia on the same computer keeps working.

    python link.py hestia.local [CODE]   link with the code of the page «Computers and phones» (asked when it is missing)
    python host.py                   from then on starts Atlas and its small Hub together
    python link.py --remove          take it off again

``link.bat`` and ``unlink.bat`` do it with a double click. On Windows Atlas is then among the start-up apps, without a
window (``start_with_windows``), and Windows asks once to let the central home in: one firewall rule for this program,
this port and that address only.
"""
from __future__ import annotations

import getpass
import json
import locale
import os
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import host

sys.path.insert(0, str(host.ROOT.parent / "Hestia-Shared"))
from hestia_common import i18n  # noqa: E402 - Python's own library is enough for it

HUB = host.ROOT.parent / "Hestia-Hub"
SHARED = host.ROOT.parent / "Hestia-Shared"
CENTRAL_PORT, LOCAL_PORT, LAN_PORT = 19031, 19041, 19042
RULE = "Hestia Atlas link"
NAME = "Hestia - Atlas"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def tr(text: str, *values) -> str:
    """In the language of the page that made the file (``HESTIA_LANG``), else of this computer."""
    lang = os.environ.get("HESTIA_LANG") or (locale.getlocale()[0] or "")
    code = "it" if lang.lower().startswith("ital") else lang[:2].lower()      # Windows says «Italian_Italy»
    return i18n.t(text, *values, lang=code or "en")


def saved() -> dict:
    """The link of this computer: ``{central, address, token}``, or nothing."""
    try:
        return json.loads((host.DATA / "link.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def relay_python() -> Path:
    return host.ROOT / ".venv" / ("Scripts/hestia-relay.exe" if host.WINDOWS else "bin/python")


def own_program() -> None:
    """Windows: a copy of Python with its own name, so the firewall rule opens this program and not every Python one."""
    base = Path(subprocess.run([str(host.venv_python()), "-c", "import sys; print(sys.base_prefix)"],
                               capture_output=True, text=True, check=True).stdout.strip())
    target = relay_python()
    shutil.copy2(base / "python.exe", target)
    for dll in [*base.glob("python3*.dll"), *base.glob("vcruntime*.dll")]:
        shutil.copy2(dll, target.parent / dll.name)


def atlas_env() -> dict[str, str]:
    if not saved():
        return {}
    return {"HUB_API_URL": f"http://127.0.0.1:{LOCAL_PORT}/api", "SERVICE_BASE_URL": f"http://127.0.0.1:{host.PORT}"}


def relay_env(link: dict) -> dict[str, str]:
    return {"HUB_UPSTREAM_URL": f"http://{link['central']}:{CENTRAL_PORT}/api", "HUB_NODE_TOKEN": link["token"],
            "HUB_NODE_ADDRESS": link["address"], "HUB_HOST_MODULES": f"atlas:{host.PORT}",
            "HUB_PORT": str(LOCAL_PORT), "HUB_LAN_PORT": str(LAN_PORT), "HUB_LOCAL_ADDRESS": "127.0.0.1",
            "HUB_DATA_DIR": str(host.DATA / "hub")}


def start_relay(log):
    link = saved()
    if not link:
        return None
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONPATH": str(SHARED), **relay_env(link)}
    return subprocess.Popen([str(relay_python()), "-m", "src.serve"], cwd=HUB, stdin=subprocess.DEVNULL,
                            stdout=log, stderr=log, env=env, **host.hidden())


def my_address(central: str) -> str:
    """This computer's address on the network of the central home."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect((central, CENTRAL_PORT))      # UDP: nothing is sent
        return s.getsockname()[0]


def join(central: str, code: str) -> dict:
    address = my_address(central)
    body = json.dumps({"code": "".join(c for c in code if c.isdigit()), "name": socket.gethostname()[:40],
                       "address": address}).encode()
    asked = urllib.request.Request(f"http://{central}:{CENTRAL_PORT}/api/nodes/join", body,
                                   {"Content-Type": "application/json"})
    with urllib.request.urlopen(asked, timeout=15) as answer:
        return {"central": central, "address": address, "token": json.loads(answer.read())["token"]}


def only_mine(file: Path) -> None:
    """Windows: ``chmod`` does nothing there, so the other accounts of the computer are taken off the file."""
    done = subprocess.run(["icacls", str(file), "/inheritance:r", "/grant:r", f"{getpass.getuser()}:F"],
                          capture_output=True)
    if done.returncode:
        print(tr("Other accounts of this computer may still read {0}.", file))


def firewall_rule(central: str) -> str:
    """One rule: that program, that port, that address."""
    return (f"netsh advfirewall firewall add rule name=\"{RULE}\" dir=in action=allow protocol=TCP localport={LAN_PORT} "
            f"remoteip={socket.gethostbyname(central)} program=\"{relay_python()}\"")


def program() -> Path:
    """``Hestia - Atlas.exe`` beside Atlas: the small starter pip makes for every Python program with a window of its own
    (no console). With it the owner reads «Hestia - Atlas» in the Task Manager, not «Python»."""
    from pip._vendor.distlib.scripts import ScriptMaker
    maker = ScriptMaker(None, str(host.ROOT.parent))
    maker.executable, maker.variants, maker.clobber = sys.executable, {""}, True
    maker.script_template = (f"import sys\nsys.path.insert(0, {str(host.ROOT)!r})\n"
                             "from %(module)s import %(import_name)s\nsys.exit(%(func)s([]))\n")
    made = Path(maker.make("hestia-atlas = host:main", {"gui": True})[0])      # its names have no spaces
    return made.replace(made.with_name(f"{NAME}.exe"))


def start_with_windows() -> bool:
    """Among the start-up apps of this person: the Task Manager lists it there and can switch it off (Marko 2026-12-31).
    Not a service: those have no desktop, and could not open the owner's Edge nor show them its check."""
    import winreg
    exe = program()
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as key:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, f'"{exe}"')
            kept = winreg.QueryValueEx(key, NAME)[0] == f'"{exe}"'
    except OSError as exc:
        print(tr("Windows or your antivirus did not let it start by itself: {0}", exc))
        return False
    subprocess.Popen([str(exe)], cwd=host.ROOT, close_fds=True)
    return kept


def old_shortcut() -> Path:
    """Where the start was before the task."""
    return Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup/Hestia - Atlas.lnk"


def as_administrator(command: str) -> bool:
    """One command line; Windows itself asks the owner to confirm."""
    quoted = f"/c {command}".replace("'", "''")    # a folder may have an apostrophe in its name
    ask = f"exit (Start-Process cmd -Verb RunAs -WindowStyle Hidden -Wait -PassThru -ArgumentList '{quoted}').ExitCode"
    return subprocess.run(["powershell", "-NoProfile", "-Command", ask]).returncode == 0


def set_up(central: str) -> bool:
    """The firewall rule, with the one confirmation of the administrator, and the start with Windows."""
    host.stop()                         # one started by hand, or with an older link
    door = as_administrator(f"del /q \"{old_shortcut()}\" & netsh advfirewall firewall delete rule name=\"{RULE}\" & "
                            f"{firewall_rule(central)}")
    if not door:
        print(tr("The Yes of Windows is missing: {assistant} cannot reach this computer yet."))
    if old_shortcut().exists():
        print(tr("The old start is still there, your antivirus may hold it: {0}", old_shortcut()))
    return start_with_windows() and door


def remove() -> int:
    """Take Atlas off this computer's start and firewall, and forget the link."""
    import winreg
    host.stop()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, NAME)
    except FileNotFoundError:
        pass
    old_shortcut().unlink(missing_ok=True)
    done = not saved() or as_administrator(f"netsh advfirewall firewall delete rule name=\"{RULE}\"")
    if done:                            # kept otherwise: it is how the next try knows there is a rule to take away
        (host.DATA / "link.json").unlink(missing_ok=True)
    print(tr("Done: this computer no longer helps {assistant}. Unlink it in the page «Computers and phones» too, then you can delete this folder.")
          if done else tr("The Yes of Windows is missing: try again and press Yes."))
    return 0 if done else 1


def left_out(folder: str, names: list[str]) -> set[str]:
    """What the copy of Python does without."""
    unused = {"site-packages", "test", "__pycache__"} | ({"doc", "tcl", "scripts"} if Path(folder) == Path(sys.base_prefix) else set())
    return {n for n in names if n.lower() in unused}


def own_python() -> Path | None:
    """Windows: Python copied beside Atlas, so an owner whose antivirus asks allows this folder only, never Python."""
    home = host.ROOT.parent / "python"
    if Path(sys.base_prefix) == home:
        return None
    # ``Lib/venv/scripts`` makes the module's environment: only the ``Scripts`` at the top is left out (Windows tells no capitals apart).
    if not (home / "python.exe").exists() or not (home / "Lib/venv/scripts").exists():
        shutil.copytree(sys.base_prefix, home, ignore=left_out, dirs_exist_ok=True)
    python = home / "python.exe"
    # Without the packages of this computer it has no pip, that ``program`` needs: Python brings its own, nothing is downloaded.
    clean = {**os.environ, "PYTHONNOUSERSITE": "1"}
    if subprocess.run([str(python), "-c", "import pip"], env=clean, capture_output=True).returncode:
        subprocess.run([str(python), "-m", "ensurepip"], env=clean, capture_output=True, check=True)
    return python


def main(argv: list[str]) -> int:
    if argv == ["--start"]:                             # the installer of a whole Hestia: the start only
        host.stop()
        return 0 if start_with_windows() else 1
    if argv == ["--remove"]:
        return remove()
    if len(argv) not in (1, 2):
        print(__doc__)
        return 1
    if host.WINDOWS and (python := own_python()):
        return subprocess.call([str(python), str(host.ROOT / "link.py"), *argv])
    with host.log_file() as log:
        if not host.prepare(log):
            print(tr("Something did not download: check the internet connection and open the file again. Details: {0}", host.DATA / "atlas.log"))
            return 1
    if host.WINDOWS:
        own_program()
    code = argv[1] if len(argv) == 2 else input(tr("Code (6 digits, from the page «Computers and phones»): "))
    try:
        link = join(argv[0], code)
    except urllib.error.HTTPError as exc:
        print(tr("The code is wrong, used or expired: take a new one in the page.") if exc.code == 403 else tr("{assistant} refused the link (error {0}).", exc.code))
        return 1
    except OSError as exc:
        print(tr("I cannot reach {0}: check that it is on and on the same network.", argv[0]))
        return 1
    file = host.DATA / "link.json"
    file.touch(mode=0o600)              # before the key is in it: nobody else of this computer reads it
    file.chmod(0o600)
    if host.WINDOWS:
        only_mine(file)
    file.write_text(json.dumps(link), encoding="utf-8")
    if not host.WINDOWS:
        print(tr("Linked. To start: python host.py"))
        return 0
    print(tr("Windows now asks to let {assistant} reach this computer: press Yes."))
    if not set_up(argv[0]):
        print(tr("Linked, but something is missing: open link.bat and press Yes."))
        return 1
    print(tr("Linked. It is on, and it starts by itself with Windows, without a window."))
    print(tr("If your antivirus stops it, allow only this folder: {0}", host.ROOT.parent))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
