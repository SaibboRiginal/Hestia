"""Secrets the guided setup may write (docs/work/2026-10-30-one-click-setup §4.2).

Secrets stay where the rules want them, in the ``.env`` files of the repo (mounted at ``/repo``), so a later
``docker compose up`` keeps them. Only the keys of ``WHITELIST`` (and ``ORACLE_KEY_<NAME>``, ``ECHO_KEY_<NAME>``) are accepted, a value is
never logged nor returned, and the affected containers get the new value without a whole-stack restart:
``env_file`` values are read only when a container is *created*, so a plain restart would not see them —
``recreate_with_env`` re-creates the container through the Docker socket with the same image, mounts, ports and
networks and only the changed variables (the old one is kept until the new one runs: on failure it comes back).
"""
from __future__ import annotations

import logging
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from hestia_common import safe_file
from hestia_common.i18n import t as tr  # fixed texts in the owner's language
from hestia_common.secret_hint import SAVED, saved_hint

logger = logging.getLogger("hestia_hephaestus.setup.secrets")


@dataclass(frozen=True)
class Target:
    env_file: str              # relative to the repo
    services: tuple[str, ...]  # containers hestia_<svc> that read it


WHITELIST: dict[str, Target] = {
    "TELEGRAM_BOT_TOKEN": Target("Hestia-Telegram/app/.env", ("telegram",)),
    "ALLOWED_USER_ID": Target("Hestia-Telegram/app/.env", ("telegram",)),
    "CLAUDE_CODE_OAUTH_TOKEN": Target("Hestia-Oracle/app/.env", ("oracle",)),
    "HESTIA_BACKUP_PASSPHRASE": Target(".env", ("archive",)),
    "HF_TOKEN": Target("Hestia-Oracle/app/.env", ("oracle",)),
}
# Modules whose connection cards save a key (hestia_common.connections: «<MODULE>_KEY_<NAME>» in their own .env).
CONNECTION_MODULES: dict[str, str] = {"apollo": "Hestia-Apollo/app/.env", "lares": "Hestia-Lares/app/.env",
                                      "hecate": "Hestia-Hecate/app/.env", "hermes": "Hestia-Hermes/src/.env",
                                      # the providers of models and voice: their key is typed on their own page
                                      "oracle": "Hestia-Oracle/app/.env", "echo": "Hestia-Echo/app/.env"}
_CONNECTION_KEY = re.compile(r"^(" + "|".join(m.upper() for m in CONNECTION_MODULES) + r")_KEY_[A-Z0-9_]{1,40}$")
# Old lines written by hand before a card existed: only emptied, once their value moved into the card.
LEGACY_CLEARABLE: dict[str, re.Pattern] = {
    "hecate": re.compile(r"^(HECATE_MCP_[A-Z0-9_]{1,40}_(URL|KEY)|GARMIN_EMAIL|GARMIN_PASSWORD|GOOGLE_REFRESH_TOKEN|"
                         r"GOOGLE_TOKEN_JSON|GOOGLE_CREDENTIALS_JSON|GOOGLE_SERVICE_ACCOUNT_JSON)$"),
}
_ORACLE_KEY = re.compile(r"^ORACLE_KEY_[A-Z0-9_]{1,40}$")
_ECHO_KEY = re.compile(r"^ECHO_KEY_[A-Z0-9_]{1,40}$")     # speech services' keys (setup «Voice»)
_VALUE_OK = re.compile(r"^[\x21-\x7e]{1,4096}$")          # printable ASCII, no spaces, no newlines, no quotes issues
PASSPHRASE = "HESTIA_BACKUP_PASSPHRASE"
_USER_IDS = re.compile(r"^\d{1,20}(,\d{1,20}){0,9}$")


class SecretRefused(ValueError):
    pass


def target_for(key: str) -> Target:
    key = str(key or "").strip()
    if key in WHITELIST:
        return WHITELIST[key]
    if _ORACLE_KEY.match(key):
        return Target("Hestia-Oracle/app/.env", ("oracle",))
    if _ECHO_KEY.match(key):
        return Target("Hestia-Echo/app/.env", ("echo",))
    if _CONNECTION_KEY.match(key):
        module = key.split("_KEY_", 1)[0].lower()
        return Target(CONNECTION_MODULES[module], (module,))
    raise SecretRefused(f"key not allowed: {key[:60]}")


def validate(key: str, value: str) -> str:
    value = str(value or "").strip()
    if key == PASSPHRASE:                       # a phrase of the owner: spaces, accents and signs are fine
        if not value.isprintable() or "\\" in value or len(value) > 500:
            raise SecretRefused(tr("The phrase must be on one line and without the sign \\."))
        return value
    if not _VALUE_OK.match(value) or "#" in value[:1]:
        raise SecretRefused(tr("Paste it on one line, without spaces."))
    if key == "ALLOWED_USER_ID" and not _USER_IDS.match(value):
        raise SecretRefused("ALLOWED_USER_ID must be numeric ids separated by commas")
    if key == "TELEGRAM_BOT_TOKEN" and not re.match(r"^\d{5,20}:[A-Za-z0-9_-]{20,}$", value):
        raise SecretRefused(tr("This is not the code BotFather gives: copy it again, all of it."))
    return value


def _saved(repo: Path, key: str) -> str:
    try:
        path = repo / target_for(key).env_file
    except SecretRefused:
        return ""
    if not path.exists():
        return ""
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, sep, value = line.partition("=")
        if sep and name.strip() == key and value.strip():
            return value.strip()
    return ""


def is_set(repo: Path, key: str) -> bool:
    """Whether the key has a value in its .env (the value itself is never read out)."""
    return bool(_saved(repo, key))


def hint(repo: Path, key: str) -> str:
    """What its field may show of a saved secret: a phrase of the owner tells nothing of itself."""
    value = _saved(repo, key)
    return (SAVED if value else "") if key == PASSPHRASE else saved_hint(value)


def write_env(path: Path, key: str, value: str) -> None:
    """Set ``key=value`` in an env file: replace the active line, else a commented ``# key=`` line, else append.
    Atomic (temp file + replace); the other lines are kept byte for byte."""
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    active = re.compile(rf"^\s*{re.escape(key)}\s*=")
    commented = re.compile(rf"^\s*#\s*{re.escape(key)}\s*=")
    index = next((i for i in reversed(range(len(lines))) if active.match(lines[i])), None)   # written twice: the last one counts
    if index is None:
        index = next((i for i, line in enumerate(lines) if commented.match(line)), None)
    if index is None:
        lines.append(f"{key}={value}")
    else:
        lines[index] = f"{key}={value}"
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".env.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
        handle.flush()
        os.fsync(handle.fileno())              # on the disk before it replaces the old one: a power cut never empties it
    if path.exists():
        os.chmod(tmp, path.stat().st_mode & 0o777)
    _give_to_owner(tmp, path.parent)
    os.replace(tmp, path)
    safe_file.settle(path.parent)


def _give_to_owner(tmp: str, folder: Path) -> None:
    """On Linux this container writes as root: a file left to root cannot be read by the person who installed Hestia,
    and their next ``docker compose up`` (the installer) stops on it. It goes to whoever owns the folder."""
    if not hasattr(os, "chown"):
        return
    try:
        who = folder.stat()
        os.chown(tmp, who.st_uid, who.st_gid)
    except OSError as exc:
        logger.warning("[🔄] event=setup_env_owner_failed folder=%s error=%s", folder.name, exc)


def set_connection_secret(repo: Path, module: str, key: str, value: str) -> Target:
    """A key a connection card of ``module`` saves: only ``<MODULE>_KEY_<NAME>`` of that module; empty = cleared."""
    module = str(module or "").strip().lower()
    value = str(value or "").strip()
    legacy = LEGACY_CLEARABLE.get(module)
    if module in CONNECTION_MODULES and legacy is not None and legacy.match(str(key or "")):
        if value:
            raise SecretRefused(f"old key can only be emptied: {key[:60]}")
        write_env(repo / CONNECTION_MODULES[module], key, "")
        logger.info("event=setup_legacy_key_cleared key=%s file=%s", key, CONNECTION_MODULES[module])
        return Target(CONNECTION_MODULES[module], (module,))
    if module not in CONNECTION_MODULES or not key.startswith(f"{module.upper()}_KEY_"):
        raise SecretRefused(f"key not allowed for {module[:30]}: {key[:60]}")
    target = target_for(key)
    if value:
        value = validate(key, value)
    write_env(repo / target.env_file, key, value)
    logger.info("event=setup_connection_secret_set key=%s file=%s cleared=%s", key, target.env_file, not value)
    return target


def _quoted(value: str) -> str:
    """As compose reads it back unchanged: without the quotes ``$`` is a variable and `` #`` starts a comment, so the next
    start would have another phrase and the backups made with this one would not open."""
    return value if re.fullmatch(r"[A-Za-z0-9_-]+", value) else "'" + value.replace("'", "\\'") + "'"


def set_secret(repo: Path, key: str, value: str) -> Target:
    target = target_for(key)
    value = validate(key, value)
    write_env(repo / target.env_file, key, _quoted(value) if key == PASSPHRASE else value)
    logger.info("event=setup_secret_set key=%s file=%s services=%s", key, target.env_file, ",".join(target.services))
    return target


# ── Re-create a container with changed environment variables ──────────────────

_CONFIG_KEEP = ("Hostname", "Domainname", "User", "ExposedPorts", "Tty", "OpenStdin", "Cmd", "Image", "WorkingDir",
                "Entrypoint", "Labels", "StopSignal", "Healthcheck")


def merged_env(env: list[str], updates: dict[str, str]) -> list[str]:
    out, seen = [], set()
    for item in env or []:
        name = item.split("=", 1)[0]
        if name in updates:
            out.append(f"{name}={updates[name]}")
            seen.add(name)
        else:
            out.append(item)
    out.extend(f"{k}={v}" for k, v in updates.items() if k not in seen)
    return out


def recreate_with_env(service: str, updates: dict[str, str], start: bool = True, client=None,
                      image: str = "") -> tuple[bool, str]:
    """Re-create ``hestia_<service>`` with ``updates`` applied to its environment (and on ``image`` when given:
    «Update Hestia»). Returns (ok, detail)."""
    import docker
    name = f"hestia_{service}"
    api = (client or docker.from_env()).api
    try:
        attrs = api.inspect_container(name)
    except Exception as exc:
        return False, f"container {name} not found: {exc}"
    config = {k: attrs["Config"].get(k) for k in _CONFIG_KEEP if attrs["Config"].get(k) is not None}
    config["Env"] = merged_env(attrs["Config"].get("Env") or [], updates)
    if image:
        _leave_to_image(api, attrs, config)
        config["Image"] = image
    networks = attrs.get("NetworkSettings", {}).get("Networks", {}) or {}
    endpoints = {net: {"Aliases": [a for a in (cfg.get("Aliases") or []) if a != attrs["Id"][:12]]}
                 for net, cfg in networks.items()}
    was_running = bool(attrs.get("State", {}).get("Running"))
    old_name = f"{name}_old_{os.getpid()}"
    try:
        if was_running:
            api.stop(name, timeout=15)
        api.rename(name, old_name)
        created = api.create_container(name=name, host_config=attrs["HostConfig"],
                                       networking_config={"EndpointsConfig": endpoints}, **_create_kwargs(config))
        if start:
            api.start(created["Id"])
    except Exception as exc:
        logger.warning("[🔄] event=setup_recreate_failed service=%s error=%s — restoring the old container",
                       service, str(exc)[:200])
        _restore(api, name, old_name, was_running)
        return False, str(exc)[:300]
    try:
        api.remove_container(old_name, force=True)
    except Exception as exc:
        logger.warning("[🔄] event=setup_old_container_left service=%s error=%s", service, exc)
    logger.info("event=setup_recreated service=%s keys=%s started=%s", service, ",".join(sorted(updates)), start)
    return True, "ok"


def _leave_to_image(api, attrs: dict, config: dict) -> None:
    """Moving to another image: what the container only had from its old image (start command, folder, health check,
    variables) is left out, so the new image says its own. What compose had set stays."""
    try:
        old = api.inspect_image(attrs["Image"]).get("Config") or {}
    except Exception as exc:
        logger.warning("[🔄] event=setup_old_image_unknown error=%s fallback=keep_settings", str(exc)[:120])
        return
    for key in ("Cmd", "Entrypoint", "WorkingDir", "Healthcheck", "User", "StopSignal"):
        if key in config and config[key] == old.get(key):
            config.pop(key)
    given = set(old.get("Env") or [])
    config["Env"] = [line for line in config["Env"] if line not in given]


def _create_kwargs(config: dict) -> dict:
    """Docker Engine config keys → docker-py ``create_container`` keyword arguments."""
    mapping = {"Image": "image", "Cmd": "command", "Hostname": "hostname", "User": "user", "Env": "environment",
               "WorkingDir": "working_dir", "Entrypoint": "entrypoint", "Labels": "labels", "Tty": "tty",
               "OpenStdin": "stdin_open", "StopSignal": "stop_signal", "Domainname": "domainname",
               "Healthcheck": "healthcheck"}
    out = {mapping[k]: v for k, v in config.items() if k in mapping}
    if isinstance(out.get("healthcheck"), dict):   # Engine keys (Test, StartPeriod) → docker-py's (test, start_period)
        out["healthcheck"] = {re.sub(r"(?<!^)(?=[A-Z])", "_", k).lower(): v for k, v in out["healthcheck"].items()}
    out["use_config_proxy"] = False   # keep the environment exactly as it was, plus the updates
    if config.get("ExposedPorts"):
        out["ports"] = [tuple(p.split("/")) if "/" in p else p for p in config["ExposedPorts"]]
        out["ports"] = [(int(p[0]), p[1]) if isinstance(p, tuple) else int(p) for p in out["ports"]]
    return out


def _restore(api, name: str, old_name: str, was_running: bool) -> None:
    try:
        api.remove_container(name, force=True)
    except Exception:
        pass
    try:
        api.rename(old_name, name)
        if was_running:
            api.start(name)
    except Exception as exc:
        logger.error("event=setup_restore_failed container=%s error=%s", name, exc)
