"""Who is using this computer's graphics card (docs/work/2026-12-31-service-limits).

A program for local models says «ready» even when a game has taken the video memory, and a home on a Raspberry cannot
see the card of the PC: Atlas is already there and tells the facts, Oracle decides. No program is known by name here:
the name is the one of whatever holds the memory at that moment. The engine itself is recognised by the port it answers
on: with that process go the ones it started and the ones that started it, the programs it talks to on this computer, and
what runs from a folder with its name (an engine may outlive the process that started it).

NVIDIA cards only (``nvidia-smi``); without one the answer says ``known: false``.
"""
from __future__ import annotations

import json
import logging
import os
import re
import socket
import subprocess
import threading
import time
from pathlib import PureWindowsPath

logger = logging.getLogger("hestia_atlas.graphics")

WINDOWS = os.name == "nt"
KEEP_SEC = 5
# What starts programs without being one of them: the family of an engine stops here.
SHELLS = {"explorer.exe", "services.exe", "svchost.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "wininit.exe", "winlogon.exe",
          "userinit.exe", "sihost.exe", "windowsterminal.exe", "conhost.exe", "openconsole.exe", "wmiprvse.exe", "systemd", "init",
          "bash", "sh", "zsh", "login", "sshd"}
# The desktop itself: Windows counts there the windows of every program, more than the card has.
DESKTOP = {"dwm.exe", "csrss.exe", "explorer.exe", "xorg", "xwayland", "gnome-shell", "kwin_wayland", "kwin_x11"}
# Tools that work for another program: their own name says nothing to a person.
TOOLS = {"python", "pythonw", "python3", "node", "java", "javaw", "dotnet", "ffmpeg", "electron"}
PLAIN_SCRIPTS = {"main", "app", "server", "run", "start", "launch", "index", "webui", "cli", "__main__"}

# CIM classes keep their English names on every Windows; the performance counters do not.
_POWERSHELL = r"""
$ErrorActionPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8
$m=@{}
Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory | ForEach-Object {
  if($_.Name -match 'pid_(\d+)_'){ $m[$matches[1]] = [int64]$m[$matches[1]] + [int64]$_.DedicatedUsage } }
$p=@(Get-CimInstance Win32_Process | ForEach-Object {
  $d=''; if($m[[string]$_.ProcessId] -gt 100MB -and $_.ExecutablePath){ $d=(Get-Item -LiteralPath $_.ExecutablePath).VersionInfo.FileDescription }
  @{pid=$_.ProcessId;parent=$_.ParentProcessId;name=$_.Name;command=$_.CommandLine;path=$_.ExecutablePath;title=$d} })
$l=@(Get-NetTCPConnection -State Listen | ForEach-Object { @{port=$_.LocalPort;pid=$_.OwningProcess} })
$c=@(Get-NetTCPConnection -State Established | Where-Object { $_.RemoteAddress -eq $_.LocalAddress } | ForEach-Object { @{port=$_.RemotePort;pid=$_.OwningProcess} })
@{memory=$m;processes=$p;ports=$l;links=$c} | ConvertTo-Json -Compress -Depth 4
"""

_lock = threading.Lock()
_kept: tuple[float, dict] = (0.0, {})


def _run(cmd: list[str], timeout: int = 15) -> str:
    extra = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}
    done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                          stdin=subprocess.DEVNULL, **extra)
    if done.returncode != 0:
        raise RuntimeError(f"{cmd[0]} rc={done.returncode}")
    return done.stdout


def _card() -> tuple[int, int]:
    """(total, free) MB of the biggest card."""
    rows = [tuple(int(float(x)) for x in line.split(",")) for line in
            _run(["nvidia-smi", "--query-gpu=memory.total,memory.free", "--format=csv,noheader,nounits"]).splitlines() if line.strip()]
    return max(rows)


def _windows() -> dict:
    data = json.loads(_run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _POWERSHELL]))
    return {"memory": {int(k): int(v) // 1_048_576 for k, v in (data.get("memory") or {}).items()},
            "processes": {int(p["pid"]): p for p in data.get("processes") or []},
            "ports": {int(p["port"]): int(p["pid"]) for p in data.get("ports") or []},
            "links": [(int(p["pid"]), int(p["port"])) for p in data.get("links") or []]}


def _sockets() -> tuple[dict[int, int], list[tuple[int, int]]]:
    """Port → the process that listens there, and (process, port on this computer it talks to), from the system itself
    (the programs of other users stay unknown)."""
    listening: dict[str, int] = {}
    talking: dict[str, int] = {}
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(table, encoding="ascii") as rows:
                for row in (line.split() for line in rows):
                    if len(row) > 9 and row[3] == "0A":          # listening
                        listening[f"socket:[{row[9]}]"] = int(row[1].rsplit(":", 1)[1], 16)
                    elif len(row) > 9 and row[3] == "01" and row[1].split(":")[0] == row[2].split(":")[0]:
                        talking[f"socket:[{row[9]}]"] = int(row[2].rsplit(":", 1)[1], 16)
        except OSError:
            continue
    ports: dict[int, int] = {}
    links: list[tuple[int, int]] = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            for fd in os.scandir(f"/proc/{pid}/fd"):
                name = os.readlink(fd.path)
                if name in listening:
                    ports.setdefault(listening[name], int(pid))
                elif name in talking:
                    links.append((int(pid), talking[name]))
        except OSError:
            continue
    return ports, links


def _linux() -> dict:
    memory: dict[int, int] = {}
    for line in _run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"]).splitlines():
        pid, _, used = line.partition(",")
        if used.strip().isdigit():
            memory[int(pid)] = memory.get(int(pid), 0) + int(used)
    processes = {}
    for line in _run(["ps", "-eo", "pid=,ppid=,comm=,args=", "-ww"]).splitlines():
        parts = line.split(None, 3)
        if len(parts) >= 3:
            processes[int(parts[0])] = {"pid": int(parts[0]), "parent": int(parts[1]), "name": parts[2],
                                        "command": parts[3] if len(parts) > 3 else "", "title": ""}
    ports, links = _sockets()
    return {"memory": memory, "processes": processes, "ports": ports, "links": links}


def family(processes: dict[int, dict], pid: int) -> set[int]:
    """*pid*, the programs that started it (up to the desktop) and everything they started."""
    top, seen = pid, {pid}
    while True:
        parent = int((processes.get(top) or {}).get("parent") or 0)
        row = processes.get(parent)
        if not row or parent in seen or str(row.get("name") or "").lower() in SHELLS or parent <= 4:
            break
        top = parent
        seen.add(parent)
    out, more = {top}, True
    while more:
        new = {p for p, row in processes.items() if int(row.get("parent") or 0) in out and p not in out}
        out |= new
        more = bool(new)
    return out


def engine(now: dict, port: int) -> set[int]:
    """Every process of the program that answers on *port* (empty = nobody listens there)."""
    processes, ports = now["processes"], now["ports"]
    if port not in ports:
        return set()
    own = family(processes, ports[port])
    for pid, other in list(now.get("links") or []):      # its window asks its engine, each a program of its own
        if pid in own and other in ports and ports[other] not in own:
            own |= family(processes, ports[other])
    words = {re.split(r"[^a-z0-9]", _stem(processes[p]["name"]).lower())[0] for p in own if p in processes}
    words = {w for w in words if len(w) > 3 and w not in TOOLS}
    for pid, row in processes.items():
        folders = {part.lower() for part in PureWindowsPath(str(row.get("path") or "")).parts[1:-1]}
        if pid not in own and folders & words:
            own |= {pid}
    return own


def _stem(name: str) -> str:
    return re.sub(r"\.exe$", "", str(name or ""), flags=re.IGNORECASE)


def _script(command: str) -> str:
    """The program a tool such as Python is running: its script, or the folder of a script called «main»."""
    for word in re.findall(r'"([^"]+)"|(\S+)', str(command or ""))[1:]:
        path = PureWindowsPath(word[0] or word[1])          # reads both kinds of slashes
        if path.suffix.lower() in (".py", ".pyw", ".js", ".jar"):
            return path.parent.name if path.stem.lower() in PLAIN_SCRIPTS and path.parent.name else path.stem
    return ""


def name_of(processes: dict[int, dict], pid: int) -> str:
    """The name a person knows the program by."""
    seen: set[int] = set()
    first = _stem((processes.get(pid) or {}).get("name") or "")
    while pid in processes and pid not in seen:
        seen.add(pid)
        row = processes[pid]
        name = str(row.get("name") or "")
        if name.lower() in SHELLS:
            break
        if _stem(name).lower() not in TOOLS:
            return str(row.get("title") or "").strip() or _stem(name)
        script = _script(row.get("command") or "")
        if script:
            return script
        pid = int(row.get("parent") or 0)
    return first


def _addresses() -> list[str]:
    out = {"localhost", "127.0.0.1", socket.gethostname().lower()}
    try:
        out |= {str(i[4][0]) for i in socket.getaddrinfo(socket.gethostname(), None)}
    except OSError:
        pass
    return sorted(out)


def _look() -> dict:
    global _kept
    with _lock:
        if time.monotonic() - _kept[0] < KEEP_SEC and _kept[1]:
            return _kept[1]
        total, free = _card()
        _kept = (time.monotonic(), {"total_mb": total, "free_mb": free, **(_windows() if WINDOWS else _linux())})
        return _kept[1]


def state(port: int = 0) -> dict:
    """``{known, total_mb, free_mb, addresses, programs: [{name, mb, engine}]}``, the biggest first. *port* = where the
    program for the models answers: its own memory is marked ``engine``."""
    try:
        now = _look()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        logger.info("[🔄] event=graphics_unknown error=%s fallback=known_false", type(exc).__name__)
        return {"known": False, "addresses": _addresses(), "programs": []}
    own = engine(now, port)
    used: dict[tuple[str, bool], int] = {}
    for pid, mb in now["memory"].items():
        if mb > 0 and str((now["processes"].get(pid) or {}).get("name") or "").lower() not in DESKTOP:
            key = (name_of(now["processes"], pid) or "?", pid in own)
            used[key] = used.get(key, 0) + mb
    programs = [{"name": n, "mb": mb, "engine": e} for (n, e), mb in sorted(used.items(), key=lambda x: -x[1])]
    return {"known": True, "total_mb": now["total_mb"], "free_mb": now["free_mb"], "addresses": _addresses(),
            "engine_found": bool(own), "programs": programs[:12]}
