"""Give only this computer's Atlas to a central home (a Raspberry), with nothing else of Hestia running here
(dossier docs/work/2026-12-31-all-listing-data, step 4).

A whole satellite (``install.ps1 -Join``) needs Docker and stops the other Hestia services of the computer. This one is
the same link, pairing code and key included, but its small Hub runs beside Atlas without Docker, on ports of its own: a
whole Hestia on the same computer keeps working.

    python link.py hestia.local      ask for the pairing code (System → Machines on the central home) and link
    python host.py                   from then on starts Atlas and its small Hub together
    python link.py --remove          take it off again

``link.bat`` and ``unlink.bat`` do it with a double click. On Windows Atlas is then among the start-up apps, without a
window (``start_with_windows``), and Windows asks once to let the central home in: one firewall rule for this program,
this port and that address only.
"""
from __future__ import annotations

import getpass
import json
import os
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import host

HUB = host.ROOT.parent / "Hestia-Hub"
SHARED = host.ROOT.parent / "Hestia-Shared"
CENTRAL_PORT, LOCAL_PORT, LAN_PORT = 19031, 19041, 19042
RULE = "Hestia Atlas link"
NAME = "Hestia - Atlas"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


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
        print(f"Other accounts of this computer may still read {file}.")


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
        print(f"Windows or your antivirus did not let Atlas start by itself: {exc}")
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
        print("Windows did not add the firewall rule: the central home may not reach Atlas.")
    if old_shortcut().exists():
        print(f"The old start is still there, your antivirus may hold it: {old_shortcut()}")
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
    print("Atlas is off this computer. Take this machine off in System > Machines too, then you can delete its folder."
          if done else "The firewall rule is still there: try again and press Yes.")
    return 0 if done else 1


def own_python() -> Path | None:
    """Windows: Python copied beside Atlas, so an owner whose antivirus asks allows this folder only, never Python."""
    home = host.ROOT.parent / "python"
    if Path(sys.base_prefix) == home:
        return None
    if not (home / "python.exe").exists():
        shutil.copytree(sys.base_prefix, home, ignore=shutil.ignore_patterns("site-packages", "Doc", "tcl", "test", "__pycache__", "Scripts"))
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
    if len(argv) != 1:
        print(__doc__)
        return 1
    if host.WINDOWS and (python := own_python()):
        return subprocess.call([str(python), str(host.ROOT / "link.py"), *argv])
    with host.log_file() as log:
        if not host.prepare(log):
            print(f"Atlas could not be prepared: see {host.DATA / 'atlas.log'}")
            return 1
    if host.WINDOWS:
        own_program()
    code = input("Pairing code (6 digits, from System > Machines): ")
    try:
        link = join(argv[0], code)
    except urllib.error.HTTPError as exc:
        print("Wrong or expired code: ask for a new one." if exc.code == 403 else f"Refused: error {exc.code}.")
        return 1
    except OSError as exc:
        print(f"I cannot reach {argv[0]}: {exc}")
        return 1
    file = host.DATA / "link.json"
    file.touch(mode=0o600)              # before the key is in it: nobody else of this computer reads it
    file.chmod(0o600)
    if host.WINDOWS:
        only_mine(file)
    file.write_text(json.dumps(link), encoding="utf-8")
    if not host.WINDOWS:
        print("Linked. Now start Atlas: python host.py")
        return 0
    print("Now Windows asks once to let the central home reach Atlas: press Yes.")
    if not set_up(argv[0]):
        print("Linked, but not everything is set: open link.bat again and press Yes.")
        return 1
    print("Linked. Atlas is running and starts by itself with Windows, without a window (see data/atlas.log).")
    print("Your antivirus may stop it, because it opens your browser by itself: if it does, allow this folder only,")
    print(f"nothing wider: {host.ROOT.parent}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
