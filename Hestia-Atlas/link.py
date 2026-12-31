"""Give only this computer's Atlas to a central home (a Raspberry), with nothing else of Hestia running here
(dossier docs/work/2026-12-31-all-listing-data, step 4).

A whole satellite (``install.ps1 -Join``) needs Docker and stops the other Hestia services of the computer. This one is
the same link, pairing code and key included, but its small Hub runs beside Atlas without Docker, on ports of its own: a
whole Hestia on the same computer keeps working.

    python link.py hestia.local      ask for the pairing code (System → Machines on the central home) and link
    python host.py                   from then on starts Atlas and its small Hub together

Windows asks the owner to let the central home in: one rule, for this program, this port and that address only.
"""
from __future__ import annotations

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
                            stdout=log, stderr=log, env=env)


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


def open_door(central: str) -> bool:
    """One rule of the Windows firewall; Windows itself asks the owner to confirm."""
    where = socket.gethostbyname(central)
    rule = (f"advfirewall firewall add rule name=\"{RULE}\" dir=in action=allow protocol=TCP localport={LAN_PORT} "
            f"remoteip={where} program=\"{relay_python()}\"")
    quoted = rule.replace("'", "''")    # a folder may have an apostrophe in its name
    ask = f"exit (Start-Process netsh -Verb RunAs -Wait -PassThru -ArgumentList '{quoted}').ExitCode"
    return subprocess.run(["powershell", "-NoProfile", "-Command", ask]).returncode == 0


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 1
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
    file.write_text(json.dumps(link), encoding="utf-8")
    if host.WINDOWS and not open_door(argv[0]):
        print("Linked, but Windows did not add the firewall rule: the central home cannot reach Atlas yet.")
        return 1
    print("Linked. Now start Atlas: python host.py")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
