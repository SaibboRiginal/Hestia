"""Tests — guided setup «Benvenuto»: secrets into .env, container re-create, Telegram one-time code
(docs/work/2026-10-30-one-click-setup §4.2). No Docker, no network."""
from __future__ import annotations

import logging
import time
from pathlib import Path

import pytest

from hestia_common import origin

from app.setup import secrets
from app.setup.service import SetupService

pytestmark = pytest.mark.unit

TOKEN = "123456789:AAH" + "x" * 32


def _repo(tmp_path: Path) -> Path:
    (tmp_path / "Hestia-Telegram/app").mkdir(parents=True)
    (tmp_path / "Hestia-Telegram/app/.env").write_text("# bot\nTELEGRAM_BOT_TOKEN=\nALLOWED_USER_ID=\nOTHER=keep me\n")
    (tmp_path / "Hestia-Oracle/app").mkdir(parents=True)
    (tmp_path / "Hestia-Oracle/app/.env").write_text("# ORACLE_KEY_GEMINI=\n")
    (tmp_path / ".env").write_text("HESTIA_DB_PASSWORD=abc\n")
    return tmp_path


def test_whitelist_refuses_other_keys():
    with pytest.raises(secrets.SecretRefused):
        secrets.target_for("HESTIA_DB_PASSWORD")
    with pytest.raises(secrets.SecretRefused):
        secrets.target_for("PATH")
    assert secrets.target_for("ORACLE_KEY_GEMINI").services == ("oracle",)


@pytest.mark.parametrize("key,value", [("ALLOWED_USER_ID", "abc"), ("TELEGRAM_BOT_TOKEN", "nope"),
                                       ("ORACLE_KEY_X", "two words"), ("ORACLE_KEY_X", "line\nbreak")])
def test_bad_values_refused(key, value):
    with pytest.raises(secrets.SecretRefused):
        secrets.validate(key, value)


def test_write_env_replaces_active_then_commented_then_appends(tmp_path):
    repo = _repo(tmp_path)
    secrets.set_secret(repo, "TELEGRAM_BOT_TOKEN", TOKEN)
    secrets.set_secret(repo, "ORACLE_KEY_GEMINI", "k1")
    secrets.set_secret(repo, "HESTIA_BACKUP_PASSPHRASE", "a-long-passphrase")
    tg = (repo / "Hestia-Telegram/app/.env").read_text()
    assert f"TELEGRAM_BOT_TOKEN={TOKEN}\n" in tg and "OTHER=keep me" in tg and tg.startswith("# bot\n")
    assert (repo / "Hestia-Oracle/app/.env").read_text() == "ORACLE_KEY_GEMINI=k1\n"
    assert (repo / ".env").read_text() == "HESTIA_DB_PASSWORD=abc\nHESTIA_BACKUP_PASSPHRASE=a-long-passphrase\n"
    assert secrets.is_set(repo, "TELEGRAM_BOT_TOKEN") and not secrets.is_set(repo, "ALLOWED_USER_ID")
    # its field shows the last four characters of a long token, and of a phrase only that it is there
    assert len(secrets.hint(repo, "TELEGRAM_BOT_TOKEN")) == 4 and secrets.hint(repo, "HESTIA_BACKUP_PASSPHRASE") == "•"
    assert secrets.hint(repo, "ALLOWED_USER_ID") == ""


def test_a_new_key_file_belongs_to_the_owner_of_the_folder(tmp_path, monkeypatch):
    """Linux, installer run again by a normal user: «Hestia-Hermes/src/.env: permission denied», the file was root's."""
    repo = _repo(tmp_path)
    given = []
    monkeypatch.setattr(secrets.os, "chown", lambda path, uid, gid: given.append((uid, gid)))
    secrets.set_connection_secret(repo, "hermes", "HERMES_KEY_VAPID_PRIVATE", "abc")
    folder = (repo / "Hestia-Hermes/src").stat()
    assert given == [(folder.st_uid, folder.st_gid)]
    assert (repo / "Hestia-Hermes/src/.env").read_text() == "HERMES_KEY_VAPID_PRIVATE=abc\n"


def test_merged_env_updates_and_adds():
    assert secrets.merged_env(["A=1", "B=2"], {"A": "9", "C": "3"}) == ["A=9", "B=2", "C=3"]


def test_the_backup_phrase_is_any_phrase_and_comes_back_the_same(tmp_path):
    """A phrase has spaces, accents, signs: refused before, and ``$`` or ``#`` changed at the next start of compose."""
    repo = _repo(tmp_path)
    secrets.set_secret(repo, "HESTIA_BACKUP_PASSPHRASE", "café $io #1 it's all")
    assert "HESTIA_BACKUP_PASSPHRASE='café $io #1 it\\'s all'\n" in (repo / ".env").read_text(encoding="utf-8")
    assert secrets.is_set(repo, "HESTIA_BACKUP_PASSPHRASE")
    for bad in ("two\nlines of it", "with a \\ sign"):
        with pytest.raises(secrets.SecretRefused):
            secrets.validate("HESTIA_BACKUP_PASSPHRASE", bad)


def test_the_next_page_waits_for_the_module_started_again():
    """The backup password starts Archive again: whoever read the settings in the meantime got a 503."""
    from fastapi import HTTPException
    from app.setup.router import answers_again
    asked = []

    def call(service, path, timeout=0):
        asked.append((service, path))
        if len(asked) < 3:
            raise HTTPException(status_code=502)
        return {}
    assert answers_again(call, pause=0)("archive") and asked == [("archive", "/health")] * 3
    assert answers_again(call, pause=0)("telegram") and len(asked) == 3
    def never(*a, **k):
        raise HTTPException(status_code=502)
    assert answers_again(never, seconds=0)("archive") is False


def test_set_secrets_recreates_each_service_once_and_never_logs_values(tmp_path, caplog):
    calls = []
    service = SetupService(_repo(tmp_path), tmp_path / "data",
                           recreate=lambda svc, updates, **kw: calls.append((svc, dict(updates))) or (True, "ok"))
    with caplog.at_level(logging.INFO):
        out = service.set_secrets({"ORACLE_KEY_GEMINI": "secret-one", "ORACLE_KEY_DEEPSEEK": "secret-two"})
    assert calls == [("oracle", {"ORACLE_KEY_GEMINI": "secret-one", "ORACLE_KEY_DEEPSEEK": "secret-two"})]
    assert out["services"]["oracle"]["recreated"] is True
    assert "secret-one" not in caplog.text and "secret-two" not in caplog.text
    assert "secret" not in str(service.state())


def test_set_secrets_live_reload_skips_the_recreate(tmp_path):
    """Round 6: a key is tried in seconds — Oracle re-reads its .env, no container re-create, no 90s wait."""
    hub, recreated = [], []
    def hub_call(svc, path, method="GET", body=None, query=None, timeout=30):
        hub.append((svc, path))
        return {"keys": ["ORACLE_KEY_GEMINI"]}
    service = SetupService(_repo(tmp_path), tmp_path / "data", hub_call=hub_call,
                           recreate=lambda svc, updates, **kw: recreated.append(svc) or (True, "ok"))
    out = service.set_secrets({"ORACLE_KEY_GEMINI": "k"})
    assert hub == [("oracle", "/api/llm/setup/reload-keys")] and recreated == []
    assert out["services"]["oracle"]["reloaded"] and out["services"]["oracle"]["applied"]


def test_set_secrets_falls_back_to_recreate_when_reload_misses(tmp_path):
    recreated = []
    service = SetupService(_repo(tmp_path), tmp_path / "data", hub_call=lambda *a, **k: {"keys": []},
                           recreate=lambda svc, updates, **kw: recreated.append(svc) or (True, "ok"))
    out = service.set_secrets({"ORACLE_KEY_GEMINI": "k"})
    assert recreated == ["oracle"] and out["services"]["oracle"]["recreated"]
    # not a provider key → always re-created (Claude token), never re-read
    out = service.set_secrets({"CLAUDE_CODE_OAUTH_TOKEN": "tok"})
    assert recreated == ["oracle", "oracle"]


def test_telegram_code_claim(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr("app.setup.service.threading.Timer",
                        lambda delay, fn: type("T", (), {"start": lambda self: fn()})())
    service = SetupService(_repo(tmp_path), tmp_path / "data",
                           recreate=lambda svc, updates, **kw: calls.append((svc, updates)) or (True, "ok"))
    assert service.claim("123456", "42")["reason"] == "no_code"
    code = service.new_code()["code"]
    assert service.state()["telegram"]["code_active"]
    assert service.claim("000000" if code != "000000" else "111111", "42") == {"ok": False, "reason": "wrong_code"}
    assert service.claim(code, "42") == {"ok": True}
    assert calls == [("telegram", {"ALLOWED_USER_ID": "42"})]
    assert service.claim(code, "43")["reason"] == "no_code"   # one use only
    assert secrets.is_set(service.repo, "ALLOWED_USER_ID")


def test_code_burned_after_too_many_tries(tmp_path):
    service = SetupService(_repo(tmp_path), tmp_path / "data", recreate=lambda *a, **k: (True, "ok"))
    code = service.new_code()["code"]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        service.claim(wrong, "42")
    assert service.claim(code, "42")["reason"] == "no_code"


def test_state_later_and_complete(tmp_path):
    service = SetupService(_repo(tmp_path), tmp_path / "data")
    assert service.state()["completed"] is False
    assert service.mark("backup", later=True)["later"] == ["backup"]
    state = service.mark(completed=True)
    assert state["completed"] and state["later"] == ["backup"]


def test_a_small_home_without_the_voice_says_so(tmp_path):
    """Raspberry 2026-12-24: Listening and Voice were asked where the voice is not installed («try again in a minute»)."""
    repo = _repo(tmp_path)
    assert SetupService(repo, tmp_path / "data").state()["voice_available"] is True
    (repo / ".hestia-install").mkdir()
    (repo / ".hestia-install/hardware.json").write_text('{"os": "linux", "role": "central"}')

    def off(*a, **k):
        raise RuntimeError("503")
    assert SetupService(repo, tmp_path / "data", hub_call=off).state()["voice_available"] is False
    other_pc = SetupService(repo, tmp_path / "data", hub_call=lambda *a, **k: {"status": "ok"})
    assert other_pc.state()["voice_available"] is True
    other_pc.hub_call = off
    assert other_pc.state()["voice_available"] is True      # restarting: the steps stay


def test_hardware_from_installer_file(tmp_path):
    repo = _repo(tmp_path)
    (repo / ".hestia-install").mkdir()
    (repo / ".hestia-install/hardware.json").write_text('{"os": "windows", "ram_gb": 64, "gpu": "RTX", "vram_gb": 16}')
    assert SetupService(repo, tmp_path / "data").hardware()["vram_gb"] == 16


def test_what_is_still_arriving(tmp_path):
    repo = _repo(tmp_path)
    service = SetupService(repo, tmp_path / "data")
    assert service.arriving() == {"arriving": False}
    (repo / ".hestia-install").mkdir()
    file = repo / ".hestia-install/arriving.json"
    file.write_text('{"done": 12, "total": 32, "at": %d}' % time.time())
    assert service.arriving() == {"arriving": True, "done": 12, "total": 32}
    file.write_text('{"done": 12, "total": 32, "at": %d}' % (time.time() - 3600))       # interrupted long ago
    assert service.arriving() == {"arriving": False}


def test_free_disk_and_exact_memory_are_read_now(tmp_path):
    """The installer writes 3 for the 3.7 GB of a Raspberry Pi and the disk of that day (2026-12-24-any-local-model)."""
    (tmp_path / ".hestia-install").mkdir()
    file = tmp_path / ".hestia-install" / "hardware.json"
    file.write_text('{"os": "linux", "ram_gb": 1, "free_gb": 999999}', encoding="utf-8")
    now = SetupService(tmp_path, tmp_path / "data").hardware()
    assert 0 < now["free_gb"] < 999999
    if Path("/proc/meminfo").exists():
        assert now["ram_gb"] != 1
    file.write_text('{"os": "windows", "ram_gb": 64}', encoding="utf-8")     # Docker's own Linux has less: the file counts
    assert SetupService(tmp_path, tmp_path / "data").hardware()["ram_gb"] == 64


def test_role_and_lan_ip_from_installer(tmp_path):
    (tmp_path / ".hestia-install").mkdir()
    (tmp_path / ".hestia-install" / "hardware.json").write_text(
        '{"role": "centrale", "lan_ip": "192.168.1.10", "ram_gb": 8}', encoding="utf-8")
    svc = SetupService(tmp_path, tmp_path / "data")
    assert svc.role() == "centrale"
    assert svc.hardware()["lan_ip"] == "192.168.1.10"
    assert SetupService(tmp_path / "none", tmp_path / "data").role() == "all"


class _Box:
    def __init__(self):
        self.status = "created"
        self.stopped = False

    def start(self):
        self.status = "running"

    def stop(self, timeout=10):
        self.status = "exited"
        self.stopped = True

    def reload(self):
        pass

    def logs(self, tail=200):
        return b"INF |  https://quiet-river-blue.trycloudflare.com  |\n"


class _Docker:
    def __init__(self):
        self.box = None
        self.created = {}
        self.containers = self
        self.images = self

    def get(self, name):                      # containers.get and images.get
        if name == "hestia_tunnel":
            if self.box is None:
                raise LookupError(name)
            return self.box
        return object()

    def create(self, image, **kw):
        self.created = {"image": image, **kw}
        self.box = _Box()
        return self.box


def test_tunnel_created_off_compose_started_then_stopped(monkeypatch):
    from app.setup import tunnel
    monkeypatch.setattr(tunnel.requests, "get", lambda *a, **kw: (_ for _ in ()).throw(OSError("no metrics")))
    monkeypatch.setattr(tunnel.time, "sleep", lambda s: None)
    dock = _Docker()
    assert tunnel.status(dock) == {"on": False, "url": "", "phase": ""}
    out = tunnel.start(dock, wait=5)        # the request does not wait for it: here the test waits
    assert out == {"on": True, "url": "https://quiet-river-blue.trycloudflare.com", "phase": "ready",
                   "app_link": "https://quiet-river-blue.trycloudflare.com/connect", "first_time": tunnel.first_time()}   # from the log
    assert dock.created["network"] == "hestia_net" and dock.created["restart_policy"]["Name"] == "unless-stopped"
    assert "http://hestia_webui:19015" in dock.created["command"]
    assert tunnel.stop(dock)["on"] is False and dock.box.stopped


def test_tunnel_first_start_downloads_the_image_as_a_tracked_job(monkeypatch, tmp_path):
    """Marko 2026-11-06: the Cloudflare download was not in Download and the screen timed out after 30 s."""
    from app.setup import tunnel

    class _NoImage(_Docker):
        def __init__(self):
            super().__init__()
            self.pulled = False

        def get(self, name):
            if name == tunnel.IMAGE and not self.pulled:
                raise LookupError(name)
            return super().get(name)
    dock = _NoImage()
    monkeypatch.setattr(tunnel.requests, "get", lambda *a, **kw: (_ for _ in ()).throw(OSError("no metrics")))
    monkeypatch.setattr(tunnel, "_client", lambda: dock)

    def pull(job):
        job.progress(10, 20)
        dock.pulled = True
    tunnel.init(tmp_path)
    tunnel.downloads()._sources["docker"] = pull
    out = tunnel.start(dock, wait=10)
    assert out["phase"] == "ready" and out["url"].endswith(".trycloudflare.com")
    job = next(j for j in tunnel.downloads().list() if j["source"] == "docker")
    assert job["state"] == "done" and job["module"] == "hephaestus"
    tunnel.stop(dock)


def test_tunnel_joins_the_compose_group_of_the_stack(monkeypatch):
    """Marko 2026-11-06: the tunnel showed outside the «hestia» group in Docker; it now carries the stack's labels."""
    from app.setup import tunnel
    monkeypatch.setattr(tunnel.requests, "get", lambda *a, **kw: (_ for _ in ()).throw(OSError("no metrics")))

    class _Own:
        labels = {"com.docker.compose.project": "hestia", "com.docker.compose.service": "hephaestus"}

    class _Grouped(_Docker):
        def get(self, name):
            return super().get(name) if name == "hestia_tunnel" or name == tunnel.IMAGE else _Own()

    dock = _Grouped()
    tunnel.start(dock, wait=5)
    labels = dock.created["labels"]
    assert labels["com.docker.compose.project"] == "hestia" and labels["com.docker.compose.service"] == "tunnel"
    tunnel.stop(dock)


def test_the_models_step_is_done_only_when_somebody_can_answer(tmp_path):
    """The lists are Oracle's: here only «done» with the sentence of who answers, kept for the summary of the setup."""
    answer = {"ok": False, "detail": "connect one"}
    calls = []

    def hub_call(svc, path, method="GET", body=None, query=None, timeout=30):
        calls.append((svc, path, method))
        return answer
    service = SetupService(_repo(tmp_path), tmp_path / "data", hub_call=hub_call)
    assert service.apply_brain() == {"ok": False, "detail": "connect one"} and not service.state()["brain"]
    answer = {"ok": True, "detail": "Sonnet answers you."}
    assert service.apply_brain()["ok"] and calls[-1] == ("oracle", "/api/llm/setup/apply", "POST")
    assert service.state()["brain"] == {"done": True, "summary": "Sonnet answers you."}


def test_brain_hello_says_when_the_limit_comes_back(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    step = {"available": True, "exhausted_until": "2026-12-25T16:20"}

    def hub_call(service, path, **kw):
        if path.endswith("/generate"):
            raise RuntimeError("503")
        return {"rows": [{"id": "chat", "steps": [step]}]}
    out = SetupService(repo, tmp_path / "data", hub_call=hub_call).brain_hello()
    assert out["ok"] is False and "16:20" in out["detail"]


def test_brain_hello_is_written_by_the_chosen_models(tmp_path):
    """Round 7: «I modelli sono pronti» shows the assistant's own first message (Oracle, use case hephaestus.setup)."""
    seen = []
    def hub_call(svc, path, method="GET", body=None, query=None, timeout=30, headers=None):
        seen.append((svc, path, body.get("use_case"), origin.parse(headers)["level"]))
        return {"response": "Ciao, sono pronta.", "model": "gemini-flash-latest", "model_label": "Gemini Flash", "provider": "gemini"}
    repo = _repo(tmp_path)
    out = SetupService(repo, tmp_path / "data", hub_call=hub_call).brain_hello()
    assert out == {"ok": True, "text": "Ciao, sono pronta.", "model": "Gemini Flash", "provider": "gemini"}
    assert seen == [("oracle", "/api/llm/generate", "hephaestus.setup", "user")]      # the owner waits: before the background work
    def down(*a, **k):
        raise RuntimeError("503")
    assert SetupService(repo, tmp_path / "data", hub_call=down).brain_hello()["ok"] is False


def test_connection_secret_only_for_its_module_and_empty_clears(tmp_path):
    """A connection card saves only <MODULE>_KEY_* of its own module (docs/work/2026-11-19-unified-connections)."""
    repo = _repo(tmp_path)
    (repo / "Hestia-Apollo/app").mkdir(parents=True)
    with pytest.raises(secrets.SecretRefused):
        secrets.set_connection_secret(repo, "apollo", "LARES_KEY_HOME_ASSISTANT", "x")
    with pytest.raises(secrets.SecretRefused):
        secrets.set_connection_secret(repo, "themis", "THEMIS_KEY_X", "x")
    with pytest.raises(secrets.SecretRefused):
        secrets.set_connection_secret(repo, "apollo", "APOLLO_KEY_COMFYUI", "two words")
    secrets.set_connection_secret(repo, "apollo", "APOLLO_KEY_COMFYUI", "abc")
    assert (repo / "Hestia-Apollo/app/.env").read_text() == "APOLLO_KEY_COMFYUI=abc\n"
    secrets.set_connection_secret(repo, "apollo", "APOLLO_KEY_COMFYUI", "")
    assert (repo / "Hestia-Apollo/app/.env").read_text() == "APOLLO_KEY_COMFYUI=\n"


def test_connection_secrets_reload_live_else_recreate(tmp_path):
    repo = _repo(tmp_path)
    (repo / "Hestia-Lares/app").mkdir(parents=True)
    hub, recreated = [], []
    def hub_call(svc, path, method="GET", body=None, query=None, timeout=30):
        hub.append((svc, path))
        return {"keys": ["LARES_KEY_HOME_ASSISTANT"]}
    service = SetupService(repo, tmp_path / "data", hub_call=hub_call,
                           recreate=lambda svc, updates, **kw: recreated.append(svc) or (True, "ok"))
    out = service.set_connection_secrets("lares", {"LARES_KEY_HOME_ASSISTANT": "tok"})
    assert hub == [("lares", "/api/connections/reload-keys")] and recreated == [] and out["applied"]
    service.hub_call = lambda *a, **k: {"keys": []}
    out = service.set_connection_secrets("lares", {"LARES_KEY_HOME_ASSISTANT": "tok2"})
    assert recreated == ["lares"] and out["applied"] and not out["reloaded"]


def test_old_hand_written_lines_can_only_be_emptied(tmp_path):
    """2026-11-27: HECATE_MCP_<NAME>_URL/_KEY and GARMIN_EMAIL/PASSWORD moved into cards → Hephaestus may empty them."""
    repo = _repo(tmp_path)
    (repo / "Hestia-Hecate/app").mkdir(parents=True)
    (repo / "Hestia-Hecate/app/.env").write_text("HECATE_MCP_NOTION_URL=https://x/mcp\nGARMIN_PASSWORD=pw\nGOOGLE_REFRESH_TOKEN=rt\n")
    with pytest.raises(secrets.SecretRefused):
        secrets.set_connection_secret(repo, "hecate", "HECATE_MCP_NOTION_URL", "https://other")
    with pytest.raises(secrets.SecretRefused):
        secrets.set_connection_secret(repo, "apollo", "GARMIN_PASSWORD", "")
    secrets.set_connection_secret(repo, "hecate", "HECATE_MCP_NOTION_URL", "")
    secrets.set_connection_secret(repo, "hecate", "GARMIN_PASSWORD", "")
    secrets.set_connection_secret(repo, "hecate", "GOOGLE_REFRESH_TOKEN", "")   # 2026-12-22: old Google lines too
    with pytest.raises(secrets.SecretRefused):
        secrets.set_connection_secret(repo, "hecate", "GOOGLE_REFRESH_TOKEN", "new")
    assert (repo / "Hestia-Hecate/app/.env").read_text() == "HECATE_MCP_NOTION_URL=\nGARMIN_PASSWORD=\nGOOGLE_REFRESH_TOKEN=\n"


def test_switching_off_also_stops_a_tunnel_that_keeps_restarting():
    """Daily use 2026-12-22: «off» answered off, but the container went on trying and would have opened later."""
    from unittest.mock import MagicMock
    from app.setup import tunnel
    box = MagicMock(status="restarting")
    client = MagicMock()
    client.containers.get.return_value = box
    assert tunnel.stop(client)["on"] is False
    box.stop.assert_called_once()
    assert not tunnel.URL_RE.search("failed to request quick tunnel: https://api.trycloudflare.com/tunnel")
    assert tunnel.URL_RE.search("https://quiet-river.trycloudflare.com")


def test_provider_keys_of_models_and_voice_are_saved_and_removed_from_their_page(tmp_path):
    """2026-12-22: Oracle and Echo save the key typed on a provider's card; the live re-read is their own route."""
    from app.setup import service as svc
    repo = _repo(tmp_path)
    assert svc.LIVE["oracle"][0] == "/api/llm/setup/reload-keys" and svc.LIVE["echo"][0] == "/api/voice/setup/reload-keys"
    secrets.set_connection_secret(repo, "oracle", "ORACLE_KEY_GROQ", "k1")
    assert secrets.is_set(repo, "ORACLE_KEY_GROQ")
    secrets.set_connection_secret(repo, "oracle", "ORACLE_KEY_GROQ", "")
    assert not secrets.is_set(repo, "ORACLE_KEY_GROQ")
    with pytest.raises(secrets.SecretRefused):
        secrets.set_connection_secret(repo, "echo", "ORACLE_KEY_GROQ", "k")


def test_off_while_the_link_is_still_starting_keeps_the_door_closed(monkeypatch):
    """Review 2026-12-23: «off» during the first download answered off, then the download ended and the link opened."""
    import threading

    from app.setup import tunnel
    begun, go = threading.Event(), threading.Event()

    class _Slow(_Docker):
        def get(self, name):
            if name == tunnel.IMAGE:
                begun.set()
                go.wait(5)
            return super().get(name)
    dock = _Slow()
    monkeypatch.setattr(tunnel.requests, "get", lambda *a, **kw: (_ for _ in ()).throw(OSError("no metrics")))
    tunnel.start(dock)
    assert begun.wait(5)
    assert tunnel.stop(dock)["on"] is False
    go.set()
    for t in threading.enumerate():
        if t.name == "tunnel-start":
            t.join(5)
    assert dock.box is None and tunnel.status(dock) == {"on": False, "url": "", "phase": ""}


def test_a_key_written_twice_changes_the_line_that_counts(tmp_path):
    env = tmp_path / ".env"
    env.write_text("K=old\nA=1\nK=newer\n")
    secrets.write_env(env, "K", "x")
    assert env.read_text() == "K=old\nA=1\nK=x\n"


def test_a_new_image_brings_its_own_start_command():
    """Review 2026-12-23: an update kept the old image's command, folder and variables on the new one."""
    from unittest.mock import MagicMock
    api = MagicMock()
    api.inspect_image.return_value = {"Config": {"Cmd": ["old"], "WorkingDir": "/code", "Env": ["PATH=/a", "V=1"]}}
    config = {"Cmd": ["old"], "WorkingDir": "/mine", "Env": ["PATH=/a", "V=1", "HUB_API_URL=x"], "Image": "i"}
    secrets._leave_to_image(api, {"Image": "sha256:1"}, config)
    assert config == {"WorkingDir": "/mine", "Env": ["HUB_API_URL=x"], "Image": "i"}


def test_hub_away_is_said_in_words(monkeypatch):
    from fastapi import HTTPException

    from app.setup import router as r
    monkeypatch.setattr(r.requests, "post", lambda *a, **k: (_ for _ in ()).throw(r.requests.ConnectionError("x")))
    with pytest.raises(HTTPException) as err:
        r.hub_caller("http://hub/api")("oracle", "/x")
    assert err.value.status_code == 502 and "hub" not in str(err.value.detail).lower()


def test_the_link_from_outside_is_found_by_whoever_asks_for_it():
    """Asked for the tunnel's link the assistant gave a code to link a computer: nothing in the tools said «tunnel»."""
    import app.main as main
    said = {t.name: t.description.lower() for t in main._hephaestus_mcp_tools}
    assert all(w in said["away_status"] for w in ("tunnel", "cloudflare", "link", "url", "phone", "app_link"))
    assert "tunnel" in said["away_enable"]
    assert all("away_status" in said[t] for t in ("machines_code", "machines_list"))


def test_a_wrong_bot_token_is_told_and_no_network_does_not_stop(monkeypatch, caplog):
    """It said «The bot did not restart», after having replaced the token (docs/work/2026-12-31-faults-of-1-2-0)."""
    import requests as http
    from types import SimpleNamespace
    from app.setup import router

    monkeypatch.setattr(router.requests, "get", lambda *a, **k: SimpleNamespace(status_code=401))
    assert "@BotFather" in router.bot_refusal(TOKEN)
    monkeypatch.setattr(router.requests, "get", lambda *a, **k: SimpleNamespace(status_code=200))
    assert router.bot_refusal(TOKEN) == ""

    def off(url, **k):
        raise http.ConnectionError(url)
    monkeypatch.setattr(router.requests, "get", off)
    assert router.bot_refusal(TOKEN) == "" and TOKEN not in caplog.text
