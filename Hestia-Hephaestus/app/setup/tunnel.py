"""«Away from home» — the WebUI reachable from outside home through a Cloudflare quick tunnel (§4.2, P5b).

Single responsibility: start, stop and read the ``hestia_tunnel`` container. It is created here through the Docker API
(not in compose: ``up-all`` and the installer must never open Hestia to the internet by themselves), on ``hestia_net``,
``restart: unless-stopped`` (on after a reboot until the user turns it off). It carries the compose labels of
Hestia's own project (read from this container), so Docker Desktop shows it inside the «hestia» group with the
others (Marko 2026-11-06); compose itself only lists it as an extra container and never starts it. cloudflared needs no account: it gives a
random ``https://<words>.trycloudflare.com`` address, new at every start. The WebUI asks the tunnel for it (metrics
``/quicktunnel``) and, from that host, always requires the login token.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from pathlib import Path
from typing import Any

import requests
from hestia_common.errors import why
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_hephaestus.setup.tunnel")

NAME = "hestia_tunnel"
IMAGE = "cloudflare/cloudflared:2024.12.2"
NETWORK = "hestia_net"
METRICS = "http://hestia_tunnel:20241"
TARGET = "http://hestia_webui:19015"
COMMAND = ["tunnel", "--no-autoupdate", "--metrics", "0.0.0.0:20241", "--url", TARGET]
URL_RE = re.compile(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com")   # api. = where it asks for one, in its errors


def _client():
    import docker
    return docker.from_env()


def _container(client):
    try:
        return client.containers.get(NAME)
    except Exception:
        return None


def address(client=None, container=None) -> str:
    """The public address now (empty while starting or off): metrics first, the container's log as fallback."""
    try:
        resp = requests.get(f"{METRICS}/quicktunnel", timeout=3)
        host = (resp.json() or {}).get("hostname") if resp.ok else ""
        if host:
            return f"https://{host}"
    except Exception:
        pass
    try:
        box = container or _container(client or _client())
        found = URL_RE.findall((box.logs(tail=200) or b"").decode("utf-8", "replace")) if box else []
        return found[-1] if found else ""
    except Exception as exc:
        logger.warning("[🔄] event=setup_tunnel_address_unknown error=%s", str(exc)[:120])
        return ""


# ── Background start: the first time the cloudflared image is downloaded (a job on the Download page), then the
# container starts and the address arrives. The request answers at once; the screen polls ``status``.
_downloads = None
_starting: dict[str, Any] = {"phase": "", "error": "", "turn": 0}   # turn: «off» while it starts makes that start void
_slock = threading.Lock()


def init(data_dir: Path | str) -> None:
    """Hephaestus' download manager (source ``docker``: an image pulled with progress), state in ``data_dir``."""
    global _downloads
    from hestia_common.downloads import Downloads
    with _slock:
        if _downloads is None:
            _downloads = Downloads("hephaestus", state_path=Path(data_dir) / "downloads.json", page="")
            _downloads.source("docker", _pull_image)


def downloads():
    return _downloads


def _pull_image(job) -> None:
    """``docker pull`` with the bytes summed over the layers (Docker API stream)."""
    client = _client()
    layers: dict[str, tuple[int, int]] = {}
    repo, _, tag = job.params["image"].partition(":")
    for line in client.api.pull(repo, tag=tag or "latest", stream=True, decode=True):
        if line.get("error"):
            raise RuntimeError(str(line["error"]))
        detail = line.get("progressDetail") or {}
        if line.get("id") and detail.get("total"):
            layers[line["id"]] = (int(detail.get("current") or 0), int(detail["total"]))
            job.progress(sum(c for c, _ in layers.values()), sum(t for _, t in layers.values()))
        else:
            job.check()


FIRST_TIME = ("A device that opens the link for the first time must be approved, and never on itself: from the notice on Telegram "
              "(tap the number the new device shows), or on a device where the assistant is already open, page «{page}».")


def first_time() -> str:
    """With the name the page has on the owner's screen: the model repeats it as it is."""
    return FIRST_TIME.format(page=tr("Devices and access"))


def status(client=None) -> dict[str, Any]:
    with _slock:
        phase, error = _starting["phase"], _starting["error"]
    if error:
        return {"on": False, "url": "", "phase": "error", "detail": error}
    if phase:
        return {"on": True, "url": "", "phase": phase,
                "detail": tr("Downloading the Cloudflare program…") if phase == "download" else tr("Starting the link…")}
    try:
        client = client or _client()
        box = _container(client)
    except Exception as exc:
        return {"on": False, "url": "", "detail": tr("I can't read the state of the link: {0}", str(exc)[:80])}
    on = bool(box) and box.status == "running"
    url = address(client, box) if on else ""
    out = {"on": on, "url": url, "phase": "ready" if url else ("address" if on else "")}
    # The site's /connect opens the published app already pointing here (Hestia-WebUI WayFromOutside).
    return {**out, "app_link": f"{url.rstrip('/')}/connect", "first_time": first_time()} if url else out


def start(client=None, wait: float = 0) -> dict[str, Any]:
    """Turn it on without making the caller wait: a thread downloads the image if needed, creates and starts the
    container; ``status`` tells where it is (download → start → address → ready)."""
    with _slock:
        if _starting["phase"]:
            return status(client)
        _starting.update(phase="start", error="", turn=_starting["turn"] + 1)
        turn = _starting["turn"]
    threading.Thread(target=_start_now, args=(client, turn), name="tunnel-start", daemon=True).start()
    if wait:
        deadline = time.time() + wait
        while time.time() < deadline and status(client).get("phase") not in ("ready", "error"):
            time.sleep(0.2)
    return status(client)


def compose_labels(client) -> dict[str, str]:
    """The compose project of the stack this Hephaestus runs in (its own container's label), as labels for the
    tunnel: same group in Docker Desktop, service «tunnel». Empty when not run by compose."""
    import socket
    try:
        own = client.containers.get(socket.gethostname())
    except Exception:
        try:
            own = client.containers.get("hestia_hephaestus")
        except Exception:
            return {}
    try:
        labels = getattr(own, "labels", None) or (own.attrs.get("Config") or {}).get("Labels") or {}
    except Exception:
        return {}
    project = labels.get("com.docker.compose.project", "")
    if not project:
        return {}
    out = {"com.docker.compose.project": project, "com.docker.compose.service": "tunnel",
           "com.docker.compose.oneoff": "False", "com.docker.compose.container-number": "1"}
    for key in ("com.docker.compose.project.working_dir", "com.docker.compose.project.config_files"):
        if labels.get(key):
            out[key] = labels[key]
    return out


class _TurnedOff(Exception):
    """The owner turned it off while it was starting."""


def _start_now(client=None, turn: int | None = None) -> None:
    def phase(name: str) -> None:
        """Next step, unless it was turned off meanwhile: a door to the outside never opens after «off»."""
        with _slock:
            if turn is not None and _starting["turn"] != turn:
                raise _TurnedOff()
            _starting["phase"] = name
    try:
        client = client or _client()
        box = _container(client)
        group = compose_labels(client)
        if box is not None and group and (getattr(box, "labels", None) or {}).get("com.docker.compose.project") != group["com.docker.compose.project"]:
            # made before it joined the group: labels cannot change, so it is made again (same image, new address)
            box.remove(force=True)
            box = None
            logger.info("event=setup_tunnel_regrouped project=%s", group["com.docker.compose.project"])
        if box is None:
            try:
                client.images.get(IMAGE)
            except Exception:
                logger.info("event=setup_tunnel_pull image=%s", IMAGE)
                phase("download")
                if _downloads is not None:
                    _downloads.add(f"docker:{IMAGE}", tr("Link from outside home (Cloudflare)"), "docker",
                                   {"image": IMAGE}, size_hint=25_000_000)
                    job = _downloads.wait(f"docker:{IMAGE}", timeout=900)
                    if job.get("state") != "done":
                        raise RuntimeError(job.get("error") or tr("download failed"))
                else:
                    client.images.pull(IMAGE)
            phase("start")
            box = client.containers.create(IMAGE, command=COMMAND, name=NAME, network=NETWORK, detach=True,
                                           restart_policy={"Name": "unless-stopped"},
                                           labels={"hestia.role": "tunnel", **group})
        phase("start")
        if box.status != "running":
            box.start()
        with _slock:
            late = turn is not None and _starting["turn"] != turn
        if late:                       # «off» arrived in the instant of the start
            box.stop(timeout=10)
            raise _TurnedOff()
        logger.info("event=setup_tunnel_started")
        with _slock:
            _starting.update(phase="", error="")
    except _TurnedOff:
        logger.info("event=setup_tunnel_start_dropped reason=turned_off")
    except Exception as exc:
        logger.warning("[🔄] event=setup_tunnel_start_failed error=%s", str(exc)[:200])
        with _slock:
            if turn is None or _starting["turn"] == turn:
                _starting.update(phase="", error=tr("I couldn't start it: ") + why(exc)[:120])


def stop(client=None) -> dict[str, Any]:
    with _slock:
        _starting.update(phase="", error="", turn=_starting["turn"] + 1)
    client = client or _client()
    box = _container(client)
    if box is not None and box.status not in ("exited", "created", "dead"):
        # «restarting» too: a tunnel that keeps failing would open by itself as soon as it can
        box.stop(timeout=10)       # unless-stopped: stays off after a reboot too
    logger.info("event=setup_tunnel_stopped")
    return {"on": False, "url": ""}
