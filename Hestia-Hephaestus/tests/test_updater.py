"""Tests — «Aggiorna Hestia» (docs/work/2026-10-30-one-click-setup §4.4): versions from git tags, what's new from the
CHANGELOG, apply with health check and automatic way back. Real git in a temp dir, fake Docker, no network."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app.setup import updater as up

pytestmark = pytest.mark.unit


def sh(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def commit(repo: Path, files: dict[str, str], msg: str, tag: str = "") -> None:
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    sh(repo, "add", "-A")
    sh(repo, "commit", "-qm", msg)
    if tag:
        sh(repo, "tag", tag)


@pytest.fixture
def repos(tmp_path):
    """origin (with v1.0.0 and v1.1.0) and the install, a clone checked out at v1.0.0."""
    origin = tmp_path / "origin"
    origin.mkdir()
    sh(origin, "init", "-q", "-b", "main")
    commit(origin, {"CHANGELOG.md": "# CHANGELOG\n\n## 2026-11-01\n- First → `docs/work/a/` [ext-chat]\n",
                    "Hestia-Oracle/app/main.py": "v1\n", "Hestia-Hub/src/main.py": "v1\n"}, "one", "v1.0.0")
    commit(origin, {"CHANGELOG.md": "# CHANGELOG\n\n## 2026-11-05\n- Voice is faster → `docs/work/b/` [ext-chat]\n"
                                    "\n## 2026-11-01\n- First → `docs/work/a/` [ext-chat]\n",
                    "Hestia-Oracle/app/main.py": "v2\n"}, "two", "v1.1.0")
    install = tmp_path / "install"
    sh(tmp_path, "clone", "-q", str(origin), str(install))
    sh(install, "-c", "advice.detachedHead=false", "checkout", "-q", "v1.0.0")
    return origin, install


class FakeBox:
    def __init__(self, name):
        self.name = name
        self.restarts = 0
        self.attrs = {"Config": {"Image": name.replace("_", "-")}}
        self.image = type("Image", (), {"id": f"id:{name}", "tags": []})()

    def restart(self, timeout=30):
        self.restarts += 1


class FakeDocker:
    def __init__(self, names):
        self.boxes = {f"hestia_{n}": FakeBox(f"hestia_{n}") for n in names}
        self.containers = self

    def list(self, filters=None):
        return list(self.boxes.values())

    def get(self, name):
        return self.boxes[name]


def make(install, tmp_path, *, channel="stable", unhealthy=None, docker=None, notes=None):
    sent = notes if notes is not None else []
    return up.Updater(install, tmp_path / "data", channel=lambda: channel, notify=sent.append,
                      unhealthy=unhealthy or (lambda s: []), docker_client=lambda: docker)


def test_check_finds_newer_tag_with_plain_notes_and_asks_once(repos, tmp_path):
    _, install = repos
    sent = []
    u = make(install, tmp_path, notes=sent)
    assert u.installed()["label"] == "1.0.0"
    data = u.check(notify=True)
    assert data["available"]["label"] == "1.1.0" and data["available"]["notes"] == ["Voice is faster"]
    assert sent and sent[0]["question"]["path"] == up.ANSWER_PATH and "1.1.0" in sent[0]["text"]
    u.check(notify=True)
    assert len(sent) == 1                                   # the same version is asked once


def test_apply_restarts_only_running_touched_services_then_records(repos, tmp_path):
    _, install = repos
    dock = FakeDocker(["oracle", "hub"])
    u = make(install, tmp_path, docker=dock)
    u.check()
    u.apply()
    u._thread.join(10)
    st = u.status()
    assert st["installed"]["label"] == "1.1.0" and st["job"]["state"] == "done"
    assert dock.boxes["hestia_oracle"].restarts == 1 and dock.boxes["hestia_hub"].restarts == 0
    assert st["history"][-1]["ok"] and st["previous"]
    assert st["available"] is None


def test_new_container_settings_ask_for_the_installer_comments_do_not(repos, tmp_path):
    """v1.0.0 → next: the compose file gained time zone and address lines that a restart never applies."""
    origin, install = repos
    compose = "services:\n  oracle:\n    environment:\n      - A=1      # {0}\n"
    commit(origin, {"docker-compose.global.yml": compose.format("old words")}, "three", "v1.2.0")
    commit(origin, {"docker-compose.global.yml": compose.format("new words")}, "four", "v1.3.0")
    commit(origin, {"docker-compose.global.yml": compose.format("new words") + "      - TZ=x\n"}, "five", "v1.4.0")
    u = make(install, tmp_path, docker=FakeDocker(["oracle"]))
    details = {}
    u._git("fetch", "--tags", "origin")
    for ref in ("v1.2.0", "v1.3.0", "v1.4.0"):
        u.apply(ref)
        u._thread.join(10)
        details[ref] = u.status()["job"]["detail"]
    assert details["v1.3.0"] == "" and "--update" in details["v1.4.0"]


def test_unhealthy_goes_back_to_previous_version(repos, tmp_path):
    _, install = repos
    dock = FakeDocker(["oracle"])
    sent = []
    u = make(install, tmp_path, docker=dock, unhealthy=lambda s: ["oracle"], notes=sent)
    u.check()
    u.apply()
    u._thread.join(10)
    st = u.status()
    assert st["installed"]["label"] == "1.0.0" and st["job"]["state"] == "error"
    assert dock.boxes["hestia_oracle"].restarts == 2          # once for the update, once for the way back
    assert "1.0.0" in sent[-1]["text"]


def test_local_changes_block_the_update(repos, tmp_path):
    _, install = repos
    (install / "Hestia-Oracle/app/main.py").write_text("mine\n")
    u = make(install, tmp_path)
    u.check()
    assert "modifiche locali" in u.blocked()
    with pytest.raises(up.UpdateRefused):
        u.apply()


def test_novita_follows_main_and_refuses_local_commits(repos, tmp_path):
    origin, install = repos
    sh(install, "checkout", "-q", "main")
    commit(origin, {"Hestia-Hub/src/main.py": "v3\n"}, "three")
    u = make(install, tmp_path, channel="news")
    assert u.check()["available"]["commits"] == 1
    commit(install, {"local.txt": "forge\n"}, "forge work")
    assert "non sono su GitHub" in u.blocked()


def test_compose_build_read_without_yaml(tmp_path):
    (tmp_path / "docker-compose.global.yml").write_text(
        "services:\n  oracle:\n    build:\n      context: .\n      dockerfile: Hestia-Oracle/Dockerfile\n"
        "    container_name: hestia_oracle\n  db:\n    image: postgres\n")
    assert up._compose_build(tmp_path, "oracle") == (".", "Hestia-Oracle/Dockerfile")
    assert up._compose_build(tmp_path, "db") is None


def test_notes_in_italian_once_and_english_when_the_brain_is_off(repos, tmp_path):
    _, install = repos
    calls = []
    u = make(install, tmp_path)
    u.translate = lambda notes: calls.append(notes) or ["La voce è più veloce"]
    assert u.check()["available"]["notes"] == ["La voce è più veloce"]
    assert u.check()["available"]["notes"] == ["La voce è più veloce"] and len(calls) == 1
    off = make(install, tmp_path / "other")
    off.translate = lambda notes: (_ for _ in ()).throw(OSError("brain off"))
    assert off.check()["available"]["notes"] == ["Voice is faster"]


def test_a_copy_newer_than_the_last_version_is_not_taken_back(repos, tmp_path):
    """Built from the code after 1.1.0 (no tag of its own), it was offered 1.1.0 and went back to it (2026-12-24)."""
    origin, install = repos
    commit(origin, {"Hestia-Oracle/app/main.py": "v3\n"}, "three")
    sh(install, "fetch", "-q", "origin")
    sh(install, "checkout", "-q", "origin/main")
    u = make(install, tmp_path)
    assert u.check()["available"] is None
    commit(origin, {"Hestia-Oracle/app/main.py": "v4\n"}, "four", "v1.2.0")
    assert u.check()["available"]["ref"] == "v1.2.0"


def test_changed_and_new_modules_are_read_from_the_compose_file(repos, tmp_path):
    """Comments and the shared sections do not count; a module that was not there is «new»."""
    origin, install = repos
    head = "services:\n  oracle:\n    ports: [1]   # a\n  hub:\n    ports: [2]\n"
    commit(origin, {"docker-compose.global.yml": head + "volumes:\n  data:\n"}, "three", "v1.2.0")
    commit(origin, {"docker-compose.global.yml": head.replace("# a", "# b").replace("[2]", "[3]")
                    + "  fresh:\n    ports: [4]\nvolumes:\n  more:\n"}, "four", "v1.2.1")
    u = make(install, tmp_path)
    u._git("fetch", "--tags", "origin")
    u._git("checkout", "-q", "v1.2.1")
    assert u._compose_changes("v1.2.0") == ({"hub"}, ["fresh"])


class FakeImages:
    def __init__(self, names):
        self.all = {n: type("Image", (), {"id": f"id:{n}", "tags": [n]})() for n in names}

    def list(self, name=None):
        return list(self.all.values())

    def remove(self, name):
        del self.all[name]


def test_only_images_in_use_and_of_the_version_before_stay(tmp_path):
    names = [f"{up.IMAGES}:{n}" for n in ("hub-1.2.0", "webui-1.2.1", "webui-1.2.2", "webui-1.2.3", "ollama-cpu-arm64")]
    client = type("Docker", (), {})()
    client.images = FakeImages(names)
    boxes = [type("Box", (), {"attrs": {"Image": f"id:{n}"}})() for n in (names[0], names[3])]
    client.containers = type("Boxes", (), {"list": staticmethod(lambda all=False: boxes)})()
    up.Updater._drop_old_images(client, {names[2]})
    assert sorted(client.images.all) == sorted([names[0], names[2], names[3], names[4]])


def test_pages_and_libraries_are_in_the_image_the_code_is_not(tmp_path):
    """Updated by the button of 1.2.0, the modules kept their old pages: a restart does not bring them."""
    for name, lines in {"Hestia-Hub": "COPY Hestia-Shared/webui-sdk/src ./src\nCOPY Hestia-Hub/ui/ /ui/\n"
                                      "COPY --from=ui /x /ui\nCOPY Hestia-Hub/requirements.txt /code/r.txt\n"
                                      "COPY Hestia-Shared/hestia_common /c\nCOPY Hestia-Hub/src /code/src\n",
                        "Hestia-WebUI": "COPY Hestia-WebUI/app/ ./app/\nCOPY Hestia-Shared/hestia_common /c\n"}.items():
        (tmp_path / name).mkdir()
        (tmp_path / name / "Dockerfile").write_text("FROM x\n" + lines)
    inside = lambda svc, f: up.deployer.in_image(tmp_path, svc, [f])
    for f in ("Hestia-Hub/ui/src/a.ts", "Hestia-Shared/webui-sdk/src/a.ts", "Hestia-Hub/requirements.txt", "Hestia-Hub/Dockerfile"):
        assert inside("hub", f), f
    for f in ("Hestia-Hub/src/main.py", "Hestia-Shared/hestia_common/i18n.py", "Hestia-Hub/hestia-hub.md", "Hestia-Scout/ui/a.ts"):
        assert not inside("hub", f), f
    assert inside("webui", "Hestia-Shared/hestia_common/a.json") and inside("webui", "Hestia-WebUI/app/a.cs")


def test_a_module_left_behind_is_compared_with_its_own_image(repos, tmp_path):
    origin, install = repos
    commit(origin, {"Hestia-Hub/Dockerfile": "FROM x\nCOPY Hestia-Hub/ui/ /ui/\n"}, "three", "v1.2.0")
    commit(origin, {"Hestia-Hub/ui/a.ts": "new page\n"}, "four", "v1.2.1")
    commit(origin, {"Hestia-Oracle/app/main.py": "v9\n"}, "five", "v1.2.2")
    u = make(install, tmp_path)
    u._git("fetch", "--tags", "origin")
    u._git("checkout", "-q", "v1.2.2")
    dock = FakeDocker(["hub"])
    assert u._in_image(dock, {"hub"}, "v1.2.1") == set()
    dock.boxes["hestia_hub"].attrs["Config"]["Image"] = f"{up.IMAGES}:hub-1.2.0"
    assert u._in_image(dock, {"hub"}, "v1.2.1") == {"hub"}


def test_an_update_left_half_done_by_the_old_page_is_completed_once(repos, tmp_path, monkeypatch):
    """1.2.0 moved the code but restarted the modules only: their pages and the new settings stayed behind."""
    origin, install = repos
    docker_file = {"Hestia-Hub/Dockerfile": "FROM x\nCOPY Hestia-Hub/ui/ /ui/\n"}
    commit(origin, docker_file, "three", "v1.2.0")
    commit(origin, {"Hestia-Hub/ui/a.ts": "new page\n"}, "four", "v1.2.1")
    u = make(install, tmp_path, docker=(dock := FakeDocker(["hub", "hephaestus"])))
    u._git("fetch", "--tags", "origin")
    u._git("checkout", "-q", "v1.2.1")
    for name in ("hub", "hephaestus"):
        dock.boxes[f"hestia_{name}"].attrs["Config"]["Image"] = f"{up.IMAGES}:{name}-1.2.0"
    assert u.finish_started() is False                        # no update was made here
    since = u._git("rev-list", "-n1", "v1.2.0")
    u._patch(previous=since, history=[{"at": 1, "from": "1.2.0", "to": "1.2.1", "ok": True, "back": False, "detail": ""}])
    moved = []
    monkeypatch.setattr(u, "_new_image", lambda client, svc, tag, kept="": moved.append((svc, tag)) or "old")
    monkeypatch.setattr(u, "_drop_old_images", lambda *a: None)
    assert u.finish_started() is True
    u._thread.join(10)
    st = u.status()
    assert moved == [("hub", "v1.2.1")] and st["job"]["state"] == "done" and st["previous"] == since
    assert dock.boxes["hestia_hub"].restarts == 0 and u.finish_started() is False


class _Missing(Exception):
    status_code = 404


def test_a_version_waits_until_its_images_are_out(repos, tmp_path):
    """1.3.0 was offered while its images were still being made: a raw 404 and back to 1.2.0 (2027-01-02)."""
    origin, install = repos
    line = "  {0}:\n    image: ${{HESTIA_IMAGES:-x}}:{0}-${{HESTIA_VERSION:-latest}}\n"
    commit(origin, {up.COMPOSE_READY: "services:\n" + "".join(line.format(n) for n in ("hub", "webui", "hephaestus", "metis"))},
           "three", "v1.2.0")
    dock = FakeDocker(["hub", "webui", "hephaestus"])
    for name in ("hub", "webui", "hephaestus"):
        dock.boxes[f"hestia_{name}"].attrs["Config"]["Image"] = f"{up.IMAGES}:{name}-1.0.0"
    missing, asked = {"webui"}, []

    class Images:
        def get_registry_data(self, image):
            asked.append(image)
            if any(f":{n}-" in image for n in missing):
                raise _Missing("404 Client Error for http+docker://localhost")
    dock.images = Images()
    u = make(install, tmp_path, docker=dock)
    data = u.check()
    assert data["available"] is None and "1.2.0" in data["check_error"] and "404" not in data["check_error"]
    assert not any("metis" in i for i in asked)                 # not started here: not waited for
    u.apply("v1.2.0")
    u._thread.join(10)
    job = u.status()["job"]
    assert job["state"] == "error" and "404" not in job["detail"] and u.installed()["label"] == "1.0.0"
    assert all(b.restarts == 0 for b in dock.boxes.values())
    missing.clear()
    assert u.check()["available"]["label"] == "1.2.0" and not u.status()["check_error"]


def test_a_raw_error_never_reaches_the_owner(repos, tmp_path, monkeypatch):
    _, install = repos
    u = make(install, tmp_path, docker=FakeDocker(["oracle"]))
    u.check()
    monkeypatch.setattr(u, "_restart", lambda *a: (_ for _ in ()).throw(RuntimeError("500 http+docker://localhost")))
    u.apply()
    u._thread.join(10)
    detail = u.status()["job"]["detail"]
    assert "http" not in detail and "1.0.0" in detail


def test_going_back_to_a_hub_without_its_own_health_works(monkeypatch):
    """From 1.3.0 «Back» to 1.2.0 was undone: that Hub answers 404 to its own health, yet it is up."""
    from app.forge import service
    stub = type("Forge", (), {"cfg": type("Cfg", (), {"hub_api_url": "http://hub"})()})()
    monkeypatch.setattr(service, "wait_seconds", lambda s: None)
    monkeypatch.setattr(service.forge_settings, "get_int", lambda *a: 0)
    monkeypatch.setattr(service.requests, "post",
                        lambda url, **k: type("R", (), {"ok": False, "status_code": 404})())
    assert service.Forge._unhealthy(stub, ["hub", "oracle"]) == ["oracle"]
