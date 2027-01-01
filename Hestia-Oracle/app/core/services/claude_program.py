"""The Claude program (`claude`, Claude Code) Oracle runs: which copy, which models it offers, how it stays new
(dossier ``docs/work/2026-12-24-clear-model-choice``).

With the subscription the list of models is known only to Anthropic's own program, which hands it over in the handshake
of its streaming protocol (the one its SDK uses): no message is sent, so nothing is consumed. A new model needs a new
version of the program, so a copy newer than the image's one is kept in ``data/claude-code`` and refreshed when the
owner opens the list (at most once a week by itself, at once when he asks): no Hestia release to wait for.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger("hestia_oracle.claude_program")

PACKAGE = "@anthropic-ai/claude-code"
_REGISTRY = "https://registry.npmjs.org/@anthropic-ai/claude-code/latest"
_VERSION = re.compile(r"\d+\.\d+\.\d+")
_CHECK_EVERY = 7 * 86400
_LIST_TTL = 3600
_FAILED_TTL = 60
_FREE_BYTES = 2 * 2**30     # a copy takes about 300 MB: never fill a small computer's card
# Short names every version of the program accepts: used only when it cannot say its list.
_SHORT = ("opus", "sonnet", "haiku")

_lock = threading.Lock()          # guards the caches
_install_lock = threading.Lock()  # one update at a time
_list: tuple[float, str, list[dict[str, Any]]] = (0.0, "", [])
_updating = False


def _dir() -> Path:
    return Path(os.getenv("ORACLE_DATA_DIR", "data")).resolve() / "claude-code"


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in version.split(".")) if _VERSION.fullmatch(version or "") else (0,)


def _state() -> dict[str, Any]:
    try:
        data = json.loads((_dir() / "state.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(**values: Any) -> None:
    folder = _dir()
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / "state.json.tmp"
    tmp.write_text(json.dumps({**_state(), **values}), encoding="utf-8")
    tmp.replace(folder / "state.json")


def _copy(version: str) -> Path:
    return _dir() / version / "node_modules" / ".bin" / "claude"


def _image_version() -> str:
    """Version of the program that came with the image ("" = not installed there)."""
    found = shutil.which("claude")
    if not found:
        return ""
    for folder in Path(found).resolve().parents:
        try:
            data = json.loads((folder / "package.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("name") == PACKAGE:
            return str(data.get("version") or "")
    return ""


def version() -> str:
    """Version in use ("" = unknown or not installed)."""
    own, image = str(_state().get("version") or ""), _image_version()
    return own if _number(own) > _number(image) and _copy(own).exists() else image


def path() -> str:
    """Command to run: ``ORACLE_CLAUDE_BIN`` when set, else the newest between Oracle's copy and the image's."""
    fixed = os.getenv("ORACLE_CLAUDE_BIN", "").strip()
    if fixed:
        return fixed
    own = str(_state().get("version") or "")
    return str(_copy(own)) if own and version() == own and _copy(own).exists() else "claude"


def installed() -> bool:
    return bool(shutil.which(path()))


# ── the models ───────────────────────────────────────────────────────────────

def _handshake(timeout: float = 25) -> list[dict]:
    """The rows the program gives for this login, as they are. Raises when it does not answer."""
    from agents.llm_config import cli_env
    cmd = [path(), "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
           "--tools", "", "--strict-mcp-config", "--no-session-persistence"]
    ask = json.dumps({"type": "control_request", "request_id": "models", "request": {"subtype": "initialize"}})
    with tempfile.TemporaryDirectory(prefix="oracle-claude-") as cwd:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, encoding="utf-8", errors="replace", cwd=cwd, env=cli_env())
        timer = threading.Timer(timeout, proc.kill)
        timer.start()
        try:
            proc.stdin.write(ask + "\n")
            proc.stdin.flush()
            for line in proc.stdout:
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if isinstance(data, dict) and data.get("type") == "control_response":
                    answer = data.get("response") or {}
                    return list((answer.get("response") or {}).get("models") or [])
        finally:
            timer.cancel()
            proc.kill()
            proc.wait()
            proc.stdin.close()
            proc.stdout.close()
    raise RuntimeError("no answer to the handshake")


def _rows(raw: list[dict]) -> list[dict[str, Any]]:
    """``[{value, id, efforts}]``: what to pass to ``--model``, the model it stands for today and the levels of
    reasoning it takes; each model once, the short name first (it follows the newest one by itself), without
    «default»."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in raw:
        value = str((row or {}).get("value") or "").strip()
        ident = str((row or {}).get("resolvedModel") or value).strip()
        if not value or value == "default" or ident in seen:
            continue
        seen.add(ident)
        efforts = row.get("supportedEffortLevels") if row.get("supportsEffort", True) else None
        out.append({"value": value, "id": ident, "efforts": [str(e) for e in efforts or []]})
    return out


def models() -> list[dict[str, Any]]:
    """The models of the subscription, read from the program and kept for an hour. When it does not answer: the last
    list read, else the short names."""
    global _list
    now, using = time.monotonic(), path()
    with _lock:
        until, known_path, rows = _list
        if rows and known_path == using and now < until:
            return [dict(r) for r in rows]
    try:
        fresh = _rows(_handshake())
        if not fresh:
            raise RuntimeError("empty list")
        ttl = _LIST_TTL
        logger.info("event=claude_models_read version=%s models=%d", version(), len(fresh))
    except Exception as exc:
        fresh = rows or [{"value": m, "id": m, "efforts": []} for m in _SHORT]
        ttl = _FAILED_TTL
        logger.warning("[🔄] event=claude_models_unread error=%s using=%s", str(exc)[:160], "last" if rows else "short")
    with _lock:
        _list = (now + ttl, using, fresh)
    return [dict(r) for r in fresh]


def known_id(value: str) -> str:
    """The model a short name stands for, from the last list read ("" = not read yet). Never starts the program."""
    with _lock:
        return next((r["id"] for r in _list[2] if r["value"] == value), "")


def efforts(model: str) -> list[str]:
    """Levels of reasoning *model* (short name or whole id) takes, as the program tells them; [] = none or unknown."""
    name = str(model or "").lower()
    return next((list(r.get("efforts") or []) for r in models() if name in (r["value"].lower(), r["id"].lower())), [])


def forget() -> None:
    global _list
    with _lock:
        _list = (0.0, "", [])


# ── staying new ──────────────────────────────────────────────────────────────

def updating() -> bool:
    return _updating


def refresh(force: bool = False) -> bool:
    """Look for a newer program in the background. *force* = the owner asked; else at most once a week.
    Returns True when a check started (or is running)."""
    global _updating
    if os.getenv("ORACLE_CLAUDE_BIN", "").strip() or not _image_version() or not shutil.which("npm"):
        return False
    if not force and time.time() - float(_state().get("checked_at") or 0) < _CHECK_EVERY:
        return _updating
    with _lock:
        if _updating:
            return True
        _updating = True
    threading.Thread(target=_background, daemon=True, name="claude-program").start()
    return True


def _background() -> None:
    global _updating
    try:
        update()
    except Exception as exc:
        logger.warning("[🔄] event=claude_program_update_failed error=%s keeping=%s", str(exc)[:200], version())
    finally:
        _updating = False


def update() -> str:
    """Install the newest version in Oracle's data folder when it is newer than the one in use. The new copy counts
    only once it has started and told its version; the older copies are then removed. Returns the version in use."""
    import requests
    from agents.llm_config import cli_env
    with _install_lock:
        resp = requests.get(_REGISTRY, timeout=15)
        resp.raise_for_status()
        latest = str((resp.json() or {}).get("version") or "")
        _save_state(checked_at=time.time())
        if not _VERSION.fullmatch(latest) or _number(latest) <= _number(version()):
            forget()     # nothing newer: the list is read again anyway
            return version()
        free = shutil.disk_usage(_dir()).free
        if free < _FREE_BYTES:
            raise RuntimeError(f"only {free // 2**20} MB free")
        target = _dir() / latest
        shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True)
        try:
            with tempfile.TemporaryDirectory(prefix="oracle-npm-") as cache:
                done = subprocess.run(["npm", "install", "--prefix", str(target), "--cache", cache, "--no-audit",
                                       "--no-fund", "--loglevel", "error", f"{PACKAGE}@{latest}"],
                                      capture_output=True, text=True, errors="replace", timeout=1200, env=cli_env())
            if done.returncode != 0:
                raise RuntimeError(f"npm rc={done.returncode}: {(done.stderr or done.stdout)[-200:]}")
            told = subprocess.run([str(_copy(latest)), "--version"], capture_output=True, text=True, errors="replace",
                                  timeout=60, env=cli_env())
            if told.returncode != 0 or latest not in told.stdout:
                raise RuntimeError(f"the new copy does not start: {(told.stderr or told.stdout)[:200]}")
        except Exception:
            shutil.rmtree(target, ignore_errors=True)
            raise
        _save_state(version=latest)
        for old in _dir().iterdir():
            if old.is_dir() and old.name != latest:
                shutil.rmtree(old, ignore_errors=True)
        forget()
        logger.info("event=claude_program_updated version=%s", latest)
        return latest
