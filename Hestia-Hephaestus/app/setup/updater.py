"""«Update Hestia» — Hestia updates itself to the next version (docs/work/2026-10-30-one-click-setup §4.4, P6).

Single responsibility: know the installed version, find a newer one, move ``/repo`` to it and apply it to the
running containers, with an automatic way back.

- Versions = git tags ``vX.Y.Z`` (the GitHub releases, `images.yml`). Channel (Themis ``hephaestus.update.channel``):
  ``stable`` = the newest tag · ``news`` = ``origin/main``.
- Check: ``git fetch`` + compare; what's new = the root ``CHANGELOG.md`` lines added between the two versions.
  Daily agenda job; a newer version → Hermes asks «Shall I install?» (the answer comes back to ``/api/setup/update/answer``).
- A version is offered (and started) only when the images of every module of it can be downloaded: the tag comes out
  first, the images some minutes later. An error the owner reads is a sentence of ours; the raw one stays in the log.
- Apply (background thread, state in ``data/update.json``): refuse when the repo has local changes or commits
  (Forge work is never overwritten), ``git checkout`` the target, then per service touched by the diff
  (``forge.deployer.plan``): code-only → restart (the code is mounted); something inside the image (pages, libraries,
  the WebUI: ``deployer.in_image``) → ready-made image of the new version when this install uses them, else a local build, then re-create the
  container on it. Only running containers are touched (a «central home» keeps voice/training off). Health check
  through the Hub; anything unhealthy → back to the previous version and the previous images, the same way.
- New container settings in the compose file, a new module, a new image of Hephaestus itself: on ready-made images they
  go through ``docker compose up`` of a throwaway container (it outlives Hephaestus, which goes last); a copy built from
  the code leaves them to the installer's ``--update`` (the final notice says so).
- «Back» uses the images still on the disk; after an update the older ones nobody uses are deleted.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from ..forge import deployer, git_ops
from . import secrets
from hestia_common import safe_file
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_hephaestus.setup.updater")

TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
IMAGES = "ghcr.io/saibboriginal/hestia"
COMPOSE = "docker-compose.global.yml"
COMPOSE_READY = "docker-compose.images.yml"
COMPOSE_PROGRAM = "docker:28-cli"      # the docker program with compose, for the throwaway container
OPTIONAL = {"echo", "metis", "dummy"}  # a new one of these starts only from the installer (role, graphics card)
NOTES_MAX = 12
ANSWER_PATH = "/api/setup/update/answer"


def parse(tag: str) -> tuple[int, int, int] | None:
    m = TAG_RE.match(tag or "")
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def changelog_notes(diff: str) -> list[str]:
    """Lines added to the root CHANGELOG between two versions → plain sentences (no dossier links, no tags)."""
    out = []
    for line in diff.splitlines():
        if not line.startswith("+- "):
            continue
        text = re.sub(r"\s*→\s*`[^`]*`.*$", "", line[3:]).strip()
        text = re.sub(r"\s*\[(ext-chat|ai|forge:[^\]]*)\]\s*$", "", text).strip()
        if text:
            out.append(text if len(text) <= 300 else text[:297].rstrip() + "…")
    return out


class Updater:
    def __init__(self, repo: Path, data_dir: Path, *, channel: Callable[[], str],
                 notify: Callable[[dict], None] | None = None,
                 translate: Callable[[list[str]], list[str] | None] | None = None,
                 unhealthy: Callable[[list[str]], list[str]] | None = None,
                 docker_client: Callable[[], Any] | None = None):
        self.repo = Path(repo)
        self.path = Path(data_dir) / "update.json"
        self.channel = channel
        self.notify = notify
        self.translate = translate
        self.unhealthy = unhealthy or (lambda services: [])
        self._docker = docker_client
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    # ── state ────────────────────────────────────────────────────────────────
    def _load(self) -> dict[str, Any]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except Exception as exc:
            logger.warning("[🔄] event=update_state_unreadable error=%s fallback=empty", exc)
            return {}

    def _save(self, data: dict[str, Any]) -> None:
        safe_file.write_json(self.path, data, indent=1)

    def _patch(self, **changes) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            data.update(changes)
            self._save(data)
            return data

    def _git(self, *args: str, timeout: int = 120, check: bool = True) -> str:
        return git_ops.git(self.repo, *args, timeout=timeout, check=check)

    # ── what is installed ────────────────────────────────────────────────────
    def installed(self) -> dict[str, Any]:
        commit = self._git("rev-parse", "--short=7", "HEAD", check=False)
        tag = self._git("describe", "--tags", "--exact-match", "--match", "v*.*.*", check=False)
        tag = tag if parse(tag) else ""
        return {"version": tag[1:] if tag else "", "tag": tag, "commit": commit,
                "label": tag[1:] if tag else tr("development {0}", commit)}

    def blocked(self) -> str:
        """Why an update cannot start now (empty = it can)."""
        if not git_ops.is_repo(self.repo):
            return tr("This installation has no Hestia git folder: update by running the installer again.")
        if self._git("status", "--porcelain", "--untracked-files=no", check=False):
            return tr("There are local changes to the code: I keep them, so I don't update by myself. Save or undo them, then try again.")
        if self.channel() == "news":
            ahead = self._git("rev-list", "--count", "origin/main..HEAD", check=False) or "0"
            if ahead.isdigit() and int(ahead):
                return (tr("The code has {0} changes made here (development) that are not on GitHub: publish or undo them, then try again.", ahead))
        elif not self.installed()["tag"]:
            head = self._git("rev-parse", "HEAD", check=False)
            if self._git("branch", "-r", "--contains", head, check=False) == "":
                return tr("The code has changes made here (development) that are not on GitHub: I won't overwrite them.")
        return ""

    # ── what is available ────────────────────────────────────────────────────
    def check(self, notify: bool = False) -> dict[str, Any]:
        channel = self.channel()
        try:
            self._git("fetch", "--tags", "--prune", "origin", timeout=180)
        except git_ops.GitError as exc:
            logger.warning("[🔄] event=update_fetch_failed error=%s", str(exc)[:200])
            return self._patch(checked_at=time.time(), available=None,
                               check_error=tr("I can't reach GitHub: I'll retry later."))
        current = self.installed()
        available = None
        if channel == "news":
            behind = self._git("rev-list", "--count", "HEAD..origin/main", check=False) or "0"
            if behind.isdigit() and int(behind):
                target = self._git("rev-parse", "--short=7", "origin/main")
                available = {"ref": "origin/main", "label": tr("development {0}", target), "commits": int(behind)}
        else:
            tags = [t for t in self._git("tag", "-l", "v*.*.*", "--sort=-v:refname").splitlines() if parse(t)]
            newest = tags[0] if tags else ""
            mine = parse(current["tag"]) or (0, 0, 0)
            # A copy newer than the last version (built from the code) has no tag of its own: the version is already in it.
            behind = "" if current["tag"] else self._git("merge-base", newest or "HEAD", "HEAD", check=False)
            inside = bool(newest and behind) and behind == self._git("rev-list", "-n1", newest, check=False)
            if newest and parse(newest) > mine and not inside:
                available = {"ref": newest, "label": newest[1:],
                             "major": bool(current["tag"]) and parse(newest)[0] > mine[0]}
        if available and not self._downloadable(available["ref"]):
            logger.info("event=update_checked channel=%s current=%s coming=%s", channel, current["label"], available["label"])
            return self._patch(checked_at=time.time(), available=None, check_error=tr(
                "Hestia {0} is coming out and is not ready to download yet: check again in a few minutes.", available["label"]))
        if available:
            diff = self._git("diff", "HEAD", available["ref"], "--", "CHANGELOG.md", check=False)
            notes = changelog_notes(diff)[:NOTES_MAX]
            same = self._load().get("available") or {}
            if same.get("ref") == available["ref"] and same.get("notes_source") == notes:
                available["notes"] = same.get("notes") or notes     # already rewritten: no new model call
            else:
                available["notes"] = self._for_owner(notes)
            available["notes_source"] = notes
        data = self._patch(checked_at=time.time(), available=available, check_error="")
        logger.info("event=update_checked channel=%s current=%s available=%s", channel, current["label"],
                    (available or {}).get("label", "-"))
        if available and notify and self.notify and data.get("notified") != available["label"]:
            self._ask(current, available)
            self._patch(notified=available["label"])
        return data

    def _downloadable(self, ref: str) -> bool:
        """Every ready-made image this home needs for ``ref`` is out. Only a clear «it does not exist» counts as no:
        with the registry out of reach the download itself will tell."""
        if not parse(ref):
            return True
        try:
            client = self._client()
            running = self._running(client)
            if not self._ready_made(client, "hephaestus"):
                return True                                   # built from the code: nothing to download
            listed = re.findall(r"image:.*:([a-z0-9_]+)-\$\{HESTIA_VERSION", self._git("show", f"{ref}:{COMPOSE_READY}", check=False))
            needed = [svc for svc in listed if svc in running or svc not in OPTIONAL]
            with ThreadPoolExecutor(max_workers=6) as pool:
                out = list(pool.map(lambda svc: self._image_out(client, f"{IMAGES}:{svc}-{ref[1:]}"), needed))
        except Exception as exc:
            logger.warning("[🔄] event=update_images_unknown ref=%s error=%s fallback=offered", ref, str(exc)[:200])
            return True
        missing = [svc for svc, ok in zip(needed, out) if not ok]
        if missing:
            logger.info("event=update_images_not_out ref=%s missing=%s", ref, ",".join(missing))
        return not missing

    @staticmethod
    def _image_out(client, image: str) -> bool:
        try:
            client.images.get_registry_data(image)
        except Exception as exc:
            if _not_found(exc):
                return False
            logger.warning("[🔄] event=update_image_unknown image=%s error=%s fallback=assumed_out", image, str(exc)[:120])
        return True

    def _for_owner(self, notes: list[str]) -> list[str]:
        """The CHANGELOG is written in English: the brain rewrites the lines in the owner's language (same count, same
        order); brain off or a wrong answer → the lines as they are."""
        if not notes or not self.translate:
            return notes
        try:
            out = self.translate(notes)
        except Exception as exc:
            logger.warning("[🔄] event=update_notes_translate_failed error=%s fallback=english", str(exc)[:120])
            return notes
        return out if out and len(out) == len(notes) else notes

    def _ask(self, current: dict, available: dict) -> None:
        notes = available.get("notes") or []
        text = (tr("Hestia {0} is out", available['label']) if available["ref"] != "origin/main"
                else tr("There are {0} development news", available.get('commits', 0)))
        text += tr(" (now you have {0}).", current['label'])
        if notes:
            text += tr(" News:\n") + "\n".join(f"• {n}" for n in notes[:5])
            if len(notes) > 5:
                text += tr("\n…and {0} more.", len(notes) - 5)
        if available.get("major"):
            text += tr("\nBig version: if something is needed on the computer afterwards, I'll tell you.")
        text += tr("\nInstall now? If something goes wrong, I go back to the previous version by myself.")
        try:
            self.notify({"key": "hephaestus.update", "title": tr("Update"), "text": text,
                         "question": {"kind": "confirm", "service": "hephaestus", "path": ANSWER_PATH}})
        except Exception as exc:
            logger.warning("[🔄] event=update_notice_failed error=%s", exc)

    # ── apply ────────────────────────────────────────────────────────────────
    def status(self) -> dict[str, Any]:
        data = self._load()
        return {"installed": self.installed(), "channel": self.channel(), "available": data.get("available"),
                "checked_at": data.get("checked_at"), "check_error": data.get("check_error", ""),
                "job": data.get("job") or {"state": "idle"}, "history": (data.get("history") or [])[-20:],
                "previous": data.get("previous") or "", "blocked": self.blocked()}

    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def apply(self, ref: str = "", *, back: bool = False) -> dict[str, Any]:
        if self.running():
            raise UpdateRefused(tr("An update is already running."))
        why = self.blocked()
        if why:
            raise UpdateRefused(why)
        data = self._load()
        ref = ref or (data.get("available") or {}).get("ref") or ""
        if back:
            ref = data.get("previous") or ""
        if not ref:
            raise UpdateRefused(tr("There is no version to install: you already have the latest."))
        self._patch(job={"state": "running", "step": tr("Preparing"), "target": ref, "started_at": time.time()})
        self._thread = threading.Thread(target=self._run, args=(ref, back), daemon=True, name="hestia-update")
        self._thread.start()
        return self.status()

    def _step(self, text: str) -> None:
        with self._lock:
            data = self._load()
            data.setdefault("job", {})["step"] = text
            self._save(data)
        logger.info("event=update_step step=%s", text)

    def finish_started(self) -> bool:
        """After a start: the version before (1.2.0) moved the code but left the pages of the modules, new container
        settings and new modules as they were. The rest of that same update is done now, once, with its way back."""
        data = self._load()
        last = (data.get("history") or [{}])[-1]
        since, tag = data.get("previous") or "", self.installed()["tag"]
        if (self.running() or not since or not tag or not last.get("ok") or last.get("back") or last.get("to") != tag[1:]
                or data.get("completed") == tag or self.blocked()):
            return False
        self._patch(completed=tag)   # before starting: if it fails it is not tried for ever
        since_tag = self._git("describe", "--tags", "--exact-match", "--match", "v*.*.*", since, check=False)
        client = self._client()
        running = self._running(client)
        changed, new = self._compose_changes(since)
        if not (parse(since_tag) and self._ready_made(client, "hephaestus")
                and (self._in_image(client, running, since) or changed & running or set(new) - running - OPTIONAL)):
            return False
        logger.info("[🔄] event=update_completing version=%s since=%s", tag, since_tag)
        self._patch(job={"state": "running", "step": tr("Preparing"), "target": tag, "started_at": time.time()})
        self._thread = threading.Thread(target=self._run, args=(tag, False, since_tag), daemon=True, name="hestia-update")
        self._thread.start()
        return True

    def _run(self, ref: str, back: bool, since: str = "") -> None:
        """``since`` = the rest of an update whose code is already here: the version it started from."""
        before = self._git("rev-list", "-n1", since) if since else self._git("rev-parse", "HEAD")
        before_label = since[1:] or self.installed()["label"]
        branch = "HEAD" if since else self._git("rev-parse", "--abbrev-ref", "HEAD")
        before_tag = since or self.installed()["tag"]
        kept = (self._load().get("previous_images") or {}) if back else {}
        images: dict[str, str] = {}
        touched: list[str] = []
        composed: list[str] = []
        added: list[str] = []
        restart_self = compose_self = False
        if not back and not since and not self._downloadable(ref):   # nothing has been touched yet
            self._finish(before, before_label, before_label, ok=False, back=False, detail=tr(
                "Hestia {0} is not ready to download yet: try again in a few minutes. I have not changed anything.", ref[1:]))
            return
        try:
            self._step(tr("Downloading the new code"))
            self._checkout(ref)
            after_label = self.installed()["label"]
            files = [f for f in self._git("diff", "--name-only", before, "HEAD").splitlines() if f]
            plan = deployer.plan(self.repo, files)
            client = self._client()
            running = self._running(client)
            in_image = self._in_image(client, running, before)
            tag = self.installed()["tag"]
            changed, new = self._compose_changes(before)
            added = [s for s in new if s not in running and s not in OPTIONAL]
            needs_compose = bool(changed & running or added or "hephaestus" in in_image)
            can_compose = needs_compose and bool(tag and before_tag) and self._ready_made(client, "hephaestus")
            note = (tr("Hestia itself has a change that needs the computer: run the installer again with --update.")
                    if needs_compose and not can_compose else "")
            if can_compose:
                compose_self = "hephaestus" in changed or "hephaestus" in in_image
                wanted = sorted((changed & running) - {"hephaestus"})
            else:
                added, wanted = [], []
            rebuild = sorted(in_image - {"hephaestus", *wanted})
            restart = [s for s in plan.restart if s in running and s not in wanted and s not in in_image and not since]
            touched = rebuild + restart + wanted + added
            for svc in wanted + added + (["hephaestus"] if compose_self else []):
                self._step(tr("Preparing the new version of {0}", svc))
                if svc not in added:
                    images[svc] = self._image_name(client.containers.get(f"hestia_{svc}"))
                self._ready_image(client, svc, tag[1:], kept.get(svc, ""))
            if wanted or added:
                composed = wanted + added
                self._step(tr("Restarting the changed parts"))
                self._compose_up(client, composed, tag[1:])
            for svc in rebuild:
                self._step(tr("Preparing the new version of {0}", svc))
                images[svc] = self._new_image(client, svc, tag, kept.get(svc, ""))
            if restart:
                self._step(tr("Restarting the changed parts"))
                self._restart(client, restart)
            self._step(tr("Checking that everything answers"))
            bad = self.unhealthy(touched) if touched else []
            if bad:
                raise UpdateFailed(tr("not answering: {0}", ', '.join(bad)))
            restart_self = plan.restart_self and "hephaestus" in running and not compose_self and not since
            self._patch(previous_images=images)
            self._drop_old_images(client, {*images.values(), *kept.values(), f"{IMAGES}:hephaestus-{tag[1:]}"})
            self._finish(before, before_label, after_label, ok=True, back=back, detail=note)
        except Exception as exc:
            logger.warning("[🔄] event=update_failed target=%s error=%s cause=%s — back to %s", ref, str(exc)[:300],
                           str(exc.__cause__ or "-")[:300], before[:8])
            reason = str(exc) if isinstance(exc, UpdateFailed) else tr("a step of the installation stopped")
            compose_self = False
            self._undo(before, branch, images, touched, composed, added, before_tag)
            self._finish(before, before_label, before_label, ok=False, back=back,
                         detail=tr("It didn't work ({0}): I went back to {1}.", reason, before_label))
        if compose_self:
            try:
                self._compose_up(self._client(), ["hephaestus"], tag[1:], wait=False)
            except Exception as exc:
                logger.warning("[🔄] event=update_self_compose_failed error=%s fallback=restart", str(exc)[:200])
                restart_self = True
        if restart_self:
            time.sleep(2)
            try:
                self._client().containers.get("hestia_hephaestus").restart(timeout=20)
            except Exception as exc:
                logger.warning("[🔄] event=update_self_restart_failed error=%s", exc)

    def _checkout(self, ref: str) -> None:
        if ref == "origin/main":
            if self._git("rev-parse", "--abbrev-ref", "HEAD") != "main":
                self._git("checkout", "--quiet", "main")
            self._git("merge", "--ff-only", "--quiet", "origin/main")
        else:
            self._git("-c", "advice.detachedHead=false", "checkout", "--quiet", ref)

    def _in_image(self, client, running: set[str], before: str) -> set[str]:
        """Running modules whose image must change. Each is compared with the version of the image it really runs, not
        with the code of before: a module left behind by an earlier update is brought up to date too."""
        diffs: dict[str, list[str]] = {}
        out = set()
        for svc in running:
            name = self._image_name(client.containers.get(f"hestia_{svc}"))
            m = re.search(r"-(\d+\.\d+\.\d+)$", name) if name.startswith(IMAGES) else None
            base = f"v{m[1]}" if m and self._git("tag", "-l", f"v{m[1]}", check=False) else before
            if base not in diffs:
                diffs[base] = self._git("diff", "--name-only", base, "HEAD").splitlines()
            if deployer.in_image(self.repo, svc, diffs[base]):
                out.add(svc)
        return out

    def _compose_changes(self, before: str) -> tuple[set[str], list[str]]:
        """Modules whose container settings (ports, folders, variables) differ between the two versions, comments
        aside, and modules that did not exist before: a restart keeps the old settings."""
        def blocks(ref: str) -> dict[str, list[str]]:
            out: dict[str, list[str]] = {}
            current: list[str] | None = None
            inside = False
            for line in self._git("show", f"{ref}:{COMPOSE}", check=False).splitlines():
                line = re.sub(r"(^|\s)#.*$", "", line).rstrip()
                if not line:
                    continue
                if not line.startswith(" "):
                    inside, current = line == "services:", None
                elif inside and (m := re.match(r"^  ([a-z0-9_-]+):$", line)):
                    current = out[m[1]] = []
                elif current is not None:
                    current.append(line)
            return out
        old, new = blocks(before), blocks("HEAD")
        return ({s for s in new if s in old and new[s] != old[s]}, [s for s in new if s not in old] if old else [])

    def _compose_up(self, client, services: list[str], version: str, *, wait: bool = True) -> None:
        """``docker compose up`` of these modules only, from a throwaway container that sees Hestia's folder at the same
        path it has on the computer (compose turns ``./x`` into that path)."""
        me = client.containers.get("hestia_hephaestus").attrs
        folder = next((m["Source"] for m in me.get("Mounts") or [] if m.get("Destination") == str(self.repo)), "")
        drive = re.match(r"^([A-Za-z]):[\\/](.*)$", folder)
        if drive:   # Docker Desktop on Windows: the same folder, as its Linux side calls it
            folder = f"/run/desktop/mnt/host/{drive[1].lower()}/" + drive[2].replace("\\", "/")
        project = ((me.get("Config") or {}).get("Labels") or {}).get("com.docker.compose.project", "")
        if not folder or not project:
            raise UpdateFailed(tr("I can't find Hestia's folder on the computer"))
        command = ["docker", "compose", "-p", project, "-f", COMPOSE, "-f", COMPOSE_READY, "up", "-d", "--no-deps",
                   "--no-build", *services]
        if not wait:   # the answer and the notice go out before Hephaestus is replaced
            command = ["sh", "-c", "sleep 3; exec " + " ".join(command)]
        try:
            client.containers.run(
                COMPOSE_PROGRAM, command, entrypoint="", working_dir=folder, environment={"HESTIA_VERSION": version},
                volumes={folder: {"bind": folder, "mode": "rw"},
                         "/var/run/docker.sock": {"bind": "/var/run/docker.sock", "mode": "rw"}},
                remove=True, detach=not wait, stdout=True, stderr=True)
        except Exception as exc:
            said = getattr(exc, "stderr", b"") or b""
            said = said.decode("utf-8", "replace") if isinstance(said, bytes) else str(said)
            logger.warning("event=update_compose_failed services=%s error=%s", ",".join(services), (said.strip() or str(exc))[-400:])
            raise UpdateFailed(tr("these parts did not start: {0}", ", ".join(services))) from exc

    def _undo(self, before: str, branch: str, images: dict[str, str], touched: list[str],
              composed: list[str], added: list[str], before_tag: str) -> None:
        try:
            if branch and branch != "HEAD":
                self._git("checkout", "--quiet", branch)
                self._git("reset", "--hard", "--quiet", before)
            else:
                self._git("-c", "advice.detachedHead=false", "checkout", "--quiet", before)
        except Exception as exc:
            logger.error("event=update_undo_git_failed error=%s", exc)
        try:
            client = self._client()
            for svc in added:
                if svc in composed and svc in self._running(client):
                    client.containers.get(f"hestia_{svc}").remove(force=True)
            again = [s for s in composed if s not in added]
            if again:
                self._compose_up(client, again, before_tag[1:])
            for svc, old in images.items():
                if svc not in composed and svc != "hephaestus":
                    secrets.recreate_with_env(svc, {}, client=client, image=old)
            self._restart(client, [s for s in touched if s not in images and s not in added])
        except Exception as exc:
            logger.error("event=update_undo_containers_failed error=%s", exc)

    def _finish(self, before: str, frm: str, to: str, *, ok: bool, back: bool, detail: str) -> None:
        with self._lock:
            data = self._load()
            data["job"] = {"state": "done" if ok else "error", "step": "", "detail": detail, "ended_at": time.time()}
            data.setdefault("history", []).append({"at": time.time(), "from": frm, "to": to, "ok": ok,
                                                  "back": back, "detail": detail})
            data["history"] = data["history"][-50:]
            if ok:
                data["previous"] = before
                data["completed"] = f"v{to}"
                data["available"] = None
            self._save(data)
        logger.info("event=update_done ok=%s from=%s to=%s", ok, frm, to)
        if self.notify:
            text = (tr("Hestia is updated to {0}.", to) if ok and not back else
                    tr("I went back to {0}.", to) if ok else detail)
            if ok and detail:
                text += " " + detail
            try:
                self.notify({"key": "hephaestus.update", "title": tr("Update"), "text": text,
                             "level": "info" if ok else "warning"})
            except Exception as exc:
                logger.warning("[🔄] event=update_notice_failed error=%s", exc)

    # ── containers ───────────────────────────────────────────────────────────
    def _client(self):
        if self._docker:
            return self._docker()
        import docker
        return docker.from_env()

    @staticmethod
    def _running(client) -> set[str]:
        return {c.name[len("hestia_"):] for c in client.containers.list(filters={"name": "hestia_"})
                if c.name.startswith("hestia_")}

    @staticmethod
    def _restart(client, services: list[str]) -> None:
        for svc in services:
            client.containers.get(f"hestia_{svc}").restart(timeout=30)

    @staticmethod
    def _image_name(box) -> str:
        """The ready-made image a container runs, by name; otherwise its id (a local build reuses the same name)."""
        name = (box.attrs.get("Config") or {}).get("Image") or ""
        if not name.startswith(IMAGES):
            name = next((t for t in box.image.tags or [] if t.startswith(IMAGES)), "")
        return name or box.image.id

    def _ready_made(self, client, svc: str) -> bool:
        try:
            return self._image_name(client.containers.get(f"hestia_{svc}")).startswith(IMAGES)
        except Exception as exc:
            logger.warning("[🔄] event=update_image_unknown service=%s error=%s fallback=installer", svc, str(exc)[:120])
            return False

    @staticmethod
    def _ready_image(client, svc: str, version: str, kept: str = "") -> str:
        """The ready-made image of ``svc`` on this computer: already here, downloaded, or the ``kept`` one of before
        (an older build is no longer on GitHub once an official version is out)."""
        image = f"{IMAGES}:{svc}-{version}"
        try:
            client.images.get(image)
            return image
        except Exception:
            pass
        try:
            client.images.pull(image)
        except Exception as exc:
            if not kept:
                logger.warning("[🔄] event=update_image_not_found image=%s error=%s", image, str(exc)[:200])
                raise UpdateFailed(tr("the new version is not ready to download yet, try again in a few minutes") if _not_found(exc)
                                   else tr("the new version of {0} did not download", svc)) from exc
            logger.warning("[🔄] event=update_image_not_found image=%s error=%s fallback=kept", image, str(exc)[:120])
            client.images.get(kept).tag(IMAGES, f"{svc}-{version}")
        return image

    def _new_image(self, client, svc: str, tag: str, kept: str = "") -> str:
        """The new image for ``svc``, the container re-created on it. Returns the previous image (for the way back)."""
        box = client.containers.get(f"hestia_{svc}")
        old = self._image_name(box)
        if old.startswith(IMAGES) and tag:
            image = self._ready_image(client, svc, tag[1:], kept)
        else:
            image = (box.attrs.get("Config") or {}).get("Image") or f"hestia-{svc}"
            if image.startswith((IMAGES, "sha256:")):   # a local build never takes the name of a ready-made image
                image = f"hestia-{svc}"
            build = _compose_build(self.repo, svc)
            if not build:
                raise UpdateFailed(tr("I don't know how to build {0}", svc))
            client.images.build(path=str(self.repo / build[0]), dockerfile=build[1], tag=image, rm=True)
        ok, detail = secrets.recreate_with_env(svc, {}, client=client, image=image)
        if not ok:
            logger.warning("event=update_recreate_failed service=%s error=%s", svc, str(detail)[:300])
            raise UpdateFailed(tr("these parts did not start: {0}", svc))
        return old

    @staticmethod
    def _drop_old_images(client, keep: set[str]) -> None:
        """A build after every change would fill the disk: of the ready-made images only those of a container (also a
        stopped one) and those of the version before stay. The others can be downloaded again."""
        try:
            used = {c.attrs.get("Image") for c in client.containers.list(all=True)}
            for image in client.images.list(name=IMAGES):
                names = [t for t in image.tags if re.search(r":[a-z0-9_]+-\d+\.\d+\.\d+$", t)]
                if image.id in used or not names or len(names) != len(image.tags) or keep & {image.id, *names}:
                    continue
                for name in names:
                    client.images.remove(name)
                logger.info("event=update_old_image_deleted image=%s", names[0])
        except Exception as exc:
            logger.warning("[🔄] event=update_old_images_kept error=%s", str(exc)[:200])


def _not_found(exc: Exception) -> bool:
    return getattr(exc, "status_code", None) == 404


def _compose_build(repo: Path, svc: str) -> tuple[str, str] | None:
    """``services.<svc>.build`` of the global compose → (context, dockerfile relative to it). Read as text (no YAML
    dependency): the file keeps one service per two-space block with ``context:`` / ``dockerfile:`` lines."""
    try:
        text = (repo / COMPOSE).read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(rf"^  {re.escape(svc)}:\n(.*?)(?=^  [a-z_][a-z0-9_]*:\n|^\S|\Z)", text, re.M | re.S)
    if not m or not re.search(r"^    build:", m[1], re.M):
        return None
    context = re.search(r"^      context:\s*(\S+)", m[1], re.M)
    dockerfile = re.search(r"^      dockerfile:\s*(\S+)", m[1], re.M)
    return (context[1] if context else "."), (dockerfile[1] if dockerfile else "Dockerfile")


class UpdateRefused(Exception):
    """The owner reads ``message``."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class UpdateFailed(Exception):
    pass
