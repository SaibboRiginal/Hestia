"""Forge deploy planner + built-in deployer (docker SDK, no compose needed).

Most services mount their code as a volume (``./Hestia-X/app:/code``), so after a
merge a container *restart* activates the change. Some changes need an image
rebuild instead (Dockerfile / requirements, the compiled WebUI): those cannot be
done from inside a container safely, so the user is told what to run.

``HEPHAESTUS_FORGE_DEPLOY_CMD``:
- ``builtin`` (default in docker-compose.global.yml): restart ``hestia_<svc>``
  containers through the Docker socket (``/var/run/docker.sock`` mounted).
- any shell command with ``{services}`` → run as before (custom setups).
- empty → no deploy, the user restarts manually.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from hestia_common.errors import why
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_hephaestus.forge.deployer")

# Image-built services: a restart does NOT pick up code changes.
IMAGE_ONLY = {"webui"}
NO_CONTAINER = {"shared", "swagger", "atlas"}   # atlas runs on the host
REBUILD_FILES = ("Dockerfile", "requirements.txt", "package.json", "package-lock.json", ".csproj")


@dataclass
class DeployPlan:
    restart: list[str] = field(default_factory=list)
    rebuild: list[str] = field(default_factory=list)
    restart_self: bool = False

    def summary(self) -> str:
        parts = []
        if self.restart or self.restart_self:
            parts.append(tr("restart: ") + ", ".join(self.restart + (["hephaestus"] if self.restart_self else [])))
        if self.rebuild:
            parts.append(tr("to rebuild by hand: ") + ", ".join(self.rebuild))
        return "; ".join(parts) or tr("no service to restart")


def all_services(repo: Path) -> list[str]:
    return sorted(p.name[len("Hestia-"):].lower() for p in repo.glob("Hestia-*")
                  if p.is_dir() and p.name[len("Hestia-"):].lower() not in NO_CONTAINER | {"dummy"})


def plan(repo: Path, changed_files: list[str]) -> DeployPlan:
    touched: set[str] = set()
    rebuild: set[str] = set()
    shared = False
    for path in changed_files:
        top = path.split("/", 1)[0]
        if not top.startswith("Hestia-"):
            continue
        name = top[len("Hestia-"):].lower()
        if name == "shared":
            shared = True
            continue
        if name in NO_CONTAINER:
            continue
        touched.add(name)
        if name in IMAGE_ONLY or path.endswith(REBUILD_FILES):
            rebuild.add(name)
    if shared:   # hestia_common is mounted in every Python service
        touched |= set(all_services(repo)) - IMAGE_ONLY
    restart = sorted(touched - rebuild)
    p = DeployPlan(restart=[s for s in restart if s != "hephaestus"], rebuild=sorted(rebuild))
    p.restart_self = "hephaestus" in restart
    return p


def in_image(repo: Path, service: str, changed_files: list[str]) -> bool:
    """A changed file lives inside the image of ``service`` (its pages, its libraries), so a restart does not bring it:
    what its Dockerfile copies, minus the folders that compose mounts from the repository."""
    folder = next((p for p in repo.glob("Hestia-*") if p.name.lower() == f"hestia-{service}"), None)
    try:
        text = (folder / "Dockerfile").read_text(encoding="utf-8") if folder else ""
    except OSError:
        text = ""
    mounted = () if service in IMAGE_ONLY else tuple(
        f"{path}/" for path in (f"{folder and folder.name}/app", f"{folder and folder.name}/src", "Hestia-Shared/hestia_common"))
    sources = [f"{folder.name}/Dockerfile"] if text else []
    for line in text.replace("\\\n", " ").splitlines():
        words = line.split()
        if words and words[0].upper() in ("COPY", "ADD") and "--from=" not in line:
            sources += [w.rstrip("*") for w in words[1:-1] if not w.startswith("--")]
    return any((f == src or f.startswith(src.rstrip("/") + "/")) and not f.startswith(mounted or "\0")
               for f in changed_files for src in sources)


def has_container(service: str) -> bool:
    """False only when Docker says there is none: a program that runs on the computer itself, or a module taken away."""
    try:
        import docker  # type: ignore
        docker.from_env().containers.get(f"hestia_{service}")
    except Exception as exc:
        return getattr(exc, "status_code", None) != 404
    return True


def restart_containers(services: list[str], timeout: int = 30) -> tuple[bool, str]:
    """Restart ``hestia_<svc>`` containers via the Docker socket."""
    try:
        import docker  # type: ignore
        client = docker.from_env()
    except Exception as exc:
        logger.warning("[🔄] event=forge_restart_no_docker error=%s fallback=none", exc)
        return False, "docker unavailable (mount /var/run/docker.sock)"
    ok, lines = True, []
    for name in services:
        try:
            client.containers.get(f"hestia_{name}").restart(timeout=timeout)
            lines.append(f"restarted hestia_{name}")
        except Exception as exc:
            ok = False
            lines.append(f"hestia_{name}: {why(exc)}")
            logger.warning("[🔄] event=forge_restart_failed service=%s error=%s", name, exc)
    return ok, "\n".join(lines)
