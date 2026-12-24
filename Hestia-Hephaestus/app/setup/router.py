"""HTTP door of the guided setup: ``/api/setup/*`` (called by the WebUI through the Hub, and by Telegram for the
one-time code). Values of secrets go in, never out: responses only say whether a key is set."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import secrets, tunnel
from .updater import UpdateRefused, Updater
from .service import STEPS, SetupService
from hestia_common.i18n import is_yes, t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_hephaestus.setup.router")


class Step(BaseModel):
    step: str


class BrainTest(BaseModel):
    provider: str
    model: str = ""
    key: str = ""


class BrainApply(BaseModel):
    recipe: str
    local_model: str = ""
    local_provider: str = "ollama"
    cloud: list[str] = Field(default_factory=list)
    cloud_models: dict[str, list[str] | str] = Field(default_factory=dict)
    embedding: dict[str, Any] = Field(default_factory=dict)   # {steps: [{provider, model, url?…}]} memory models in order
    local_runtime: dict[str, str] = Field(default_factory=dict)
    modes: dict[str, dict[str, Any]] = Field(default_factory=dict)   # per mode strong/code/vision: {steps: [{provider, model}]}
    order: list[dict[str, str]] = Field(default_factory=list)   # «Chosen» in the user's order: [{provider, model}]
    keys: dict[str, str] = Field(default_factory=dict)
    claude_token: str = ""


class VoiceTest(BaseModel):
    provider: str
    key: str = ""


class VoiceApply(BaseModel):
    # one step or several in order (a local engine, then cloud services as fallbacks)
    listen: dict | list = Field(default_factory=list)
    speak: dict | list = Field(default_factory=list)


class Model(BaseModel):
    model: str


class Token(BaseModel):
    token: str


class Claim(BaseModel):
    code: str
    user_id: str


class UpdateApply(BaseModel):
    ref: str = ""


class UpdateAnswer(BaseModel):
    answer: str = ""


class Tunnel(BaseModel):
    on: bool = True


class Machine(BaseModel):
    id: str = ""
    address: str = ""
    name: str = ""


class Passphrase(BaseModel):
    passphrase: str = Field(min_length=12)


def hub_caller(hub_api_url: str):
    def call(service: str, path: str, method: str = "GET", body: dict | None = None, query: dict | None = None,
             timeout: float = 30) -> dict:
        try:
            resp = requests.post(f"{hub_api_url}/route/{service}/{path.lstrip('/')}",
                                 json={"method": method, "headers": {}, "query": query or {}, "body": body,
                                       "timeout_seconds": timeout}, timeout=timeout + 5)
            resp.raise_for_status()
        except requests.RequestException as exc:
            logger.warning("[🔄] event=setup_call_failed service=%s path=%s error=%s", service, path, type(exc).__name__)
            raise HTTPException(status_code=502, detail=tr("It does not answer now: try again in a minute.")) from None
        routed = resp.json() or {}
        status = int(routed.get("status_code", 500))
        payload = routed.get("payload")
        if status >= 400:
            detail = payload.get("detail") if isinstance(payload, dict) else payload
            raise HTTPException(status_code=502 if status >= 500 else status, detail=str(detail or status))
        return payload if isinstance(payload, dict) else {"payload": payload}
    return call


def hermes_notifier(hub_api_url: str):
    """Update notices for the owner through Hermes (one live notice, key ``hephaestus.update``)."""
    from ..core.shared_imports import import_shared_symbol
    reminder_event = import_shared_symbol("hestia_common.reminders", "reminder_event")

    def send(ev: dict) -> None:
        body = reminder_event(module="hephaestus", domain="system", key=ev["key"], title=ev["title"], text=ev["text"],
                              actions=[], level=ev.get("level", "info"), question=ev.get("question"))
        requests.post(f"{hub_api_url}/route/hermes/api/events/ingest",
                      json={"method": "POST", "headers": {}, "query": {}, "body": body, "timeout_seconds": 10},
                      timeout=15)
    return send


NOTES_PROMPT = ("Rewrite each line of what is new in this update for the owner: plain short words, speak to them "
                "directly, no module names. One line per line, same order, no numbers or bullets, nothing else."
                "\n\n{lines}")


def notes_translator(hub_api_url: str):
    """What's new of an update, in the owner's language (Oracle use case ``hephaestus.updates``, ``voice``:
    Oracle adds who speaks and the language setting)."""
    def translate(notes: list[str]) -> list[str] | None:
        resp = requests.post(f"{hub_api_url}/route/oracle/api/llm/generate",
                             json={"method": "POST", "headers": {}, "query": {}, "timeout_seconds": 90,
                                   "body": {"prompt": NOTES_PROMPT.replace("{lines}", "\n".join(notes)),
                                            "use_case": "hephaestus.updates", "voice": True}}, timeout=95)
        routed = resp.json() if resp.content else {}
        if resp.status_code != 200 or int(routed.get("status_code", 500)) >= 400:
            return None
        payload = routed.get("payload")
        text = str(payload.get("response") or payload.get("text") or "") if isinstance(payload, dict) else str(payload)
        return [line.strip(" -•\t") for line in text.splitlines() if line.strip(" -•\t")]
    return translate


def create_setup_router(repo: Path, data_dir: Path, hub_api_url: str, *, channel=lambda: "stable",
                        unhealthy=None) -> tuple[APIRouter, SetupService]:
    service = SetupService(repo, data_dir, hub_call=hub_caller(hub_api_url))
    tunnel.init(data_dir)   # downloads of Hephaestus (the cloudflared image): /api/downloads, page Download
    router = APIRouter(prefix="/api/setup", tags=["setup"])
    updater = Updater(repo, data_dir, channel=channel, unhealthy=unhealthy, notify=hermes_notifier(hub_api_url),
                      translate=notes_translator(hub_api_url))
    router.updater = updater   # main.py registers the daily check in the agenda

    def refused(exc: secrets.SecretRefused):
        raise HTTPException(status_code=400, detail=str(exc))

    @router.get("/state")
    def state():
        return {"status": "ok", **service.state()}

    @router.post("/later")
    def later(req: Step):
        if req.step not in STEPS:
            raise HTTPException(status_code=400, detail=f"step must be one of {', '.join(STEPS)}")
        return {"status": "ok", **service.mark(req.step, later=True)}

    @router.post("/complete")
    def complete():
        return {"status": "ok", **service.mark(completed=True)}

    # ── Brain ──
    @router.get("/brain/catalog")
    def brain_catalog(hosts: str = ""):
        """``hosts``: other computers of the home network to look on too (comma separated)."""
        hw = service.hardware()
        return service.oracle("GET", "/api/llm/setup/catalog", timeout=40,
                              query={"vram_gb": hw.get("vram_gb") or 0, "ram_gb": hw.get("ram_gb") or 0, "hosts": hosts})

    @router.post("/brain/test")
    def brain_test(req: BrainTest):
        if req.key:
            try:
                done = service.set_secrets({f"ORACLE_KEY_{req.provider.upper().replace('-', '_')}": req.key})
            except secrets.SecretRefused as exc:
                refused(exc)
            oracle = done["services"].get("oracle", {})
            if not oracle.get("applied"):
                return {"status": "ok", "ok": False, "detail": tr("I couldn't save the key.")}
            if oracle.get("recreated"):
                service._wait_oracle()
        return service.oracle("POST", "/api/llm/setup/test", body={"provider": req.provider, "model": req.model},
                              timeout=60)

    # ── Connections (hestia_common.connections): a card of a module saves its own key ──
    @router.post("/connection-secret")
    def connection_secret(body: dict):
        """``{module, values: {<MODULE>_KEY_<NAME>: value}}`` → written into that module's .env (empty = cleared) and
        re-read by the module at once. Values never come back nor go to the log."""
        values = body.get("values") if isinstance(body.get("values"), dict) else {}
        try:
            return {"status": "ok", **service.set_connection_secrets(str(body.get("module") or ""),
                                                                    {str(k): str(v or "") for k, v in values.items()})}
        except secrets.SecretRefused as exc:
            refused(exc)

    # ── Voice (Echo owns the speech providers: /api/voice/setup/*) ──
    @router.get("/voice/catalog")
    def voice_catalog(hosts: str = ""):
        return service.echo("GET", "/api/voice/setup/catalog", timeout=30, query={"hosts": hosts} if hosts else None)

    @router.post("/voice/preview")
    def voice_preview(body: dict):
        """«Listen» on a voice of the setup (→ Echo, nothing saved)."""
        keep = {k: body.get(k) for k in ("provider", "model", "voice", "text") if body.get(k)}
        return service.echo("POST", "/api/voice/setup/preview", body=keep, timeout=90)

    @router.post("/voice/hear")
    def voice_hear(body: dict):
        """«Test» of listening in the setup: the recording heard by that provider (→ Echo, nothing saved)."""
        keep = {k: body.get(k) for k in ("provider", "model", "audio_b64", "mime_type") if body.get(k)}
        return service.echo("POST", "/api/voice/setup/hear", body=keep, timeout=120)

    @router.post("/voice/test")
    def voice_test(req: VoiceTest):
        if req.key:
            try:
                if not service.voice_key(req.provider, req.key):
                    return {"status": "ok", "ok": False, "detail": tr("I couldn't save the key.")}
            except secrets.SecretRefused as exc:
                refused(exc)
        return service.echo("POST", "/api/voice/setup/test", body={"provider": req.provider}, timeout=30)

    @router.post("/voice/apply")
    def voice_apply(req: VoiceApply):
        out = service.echo("POST", "/api/voice/setup/apply", body={"listen": req.listen or None,
                                                                   "speak": req.speak or None}, timeout=60)
        service.mark("voice", voice={"listen": req.listen, "speak": req.speak})
        return {"status": "ok", "ok": True, **{k: v for k, v in out.items() if k != "status"}}

    @router.post("/brain/apply")
    def brain_apply(req: BrainApply):
        try:
            result = service.apply_brain(req.recipe, req.local_model, req.cloud, req.keys, req.claude_token,
                                         local_provider=req.local_provider, cloud_models=req.cloud_models,
                                         embedding=req.embedding, local_runtime=req.local_runtime, modes=req.modes,
                                         order=req.order)
        except secrets.SecretRefused as exc:
            refused(exc)
        return {"status": "ok", **result}

    @router.post("/brain/pull")
    def brain_pull(req: Model):
        return service.oracle("POST", "/api/llm/setup/pull", body={"model": req.model})

    @router.post("/brain/hello")
    def brain_hello():
        return {"status": "ok", **service.brain_hello()}

    @router.get("/brain/pulls")
    def brain_pulls():
        return service.oracle("GET", "/api/llm/setup/pulls")

    # ── Telegram ──
    @router.post("/telegram/token")
    def telegram_token(req: Token):
        try:
            done = service.set_secrets({"TELEGRAM_BOT_TOKEN": req.token})
        except secrets.SecretRefused as exc:
            refused(exc)
        ok = done["services"].get("telegram", {}).get("recreated", False)
        return {"status": "ok", "ok": ok, **(service.new_code() if ok else {"detail": tr("The bot did not restart.")})}

    @router.post("/telegram/code")
    def telegram_code():
        if not secrets.is_set(repo, "TELEGRAM_BOT_TOKEN"):
            raise HTTPException(status_code=409, detail="bot token not set yet")
        return {"status": "ok", **service.new_code()}

    @router.post("/telegram/claim")
    def telegram_claim(req: Claim):
        try:
            return {"status": "ok", **service.claim(req.code, req.user_id)}
        except secrets.SecretRefused as exc:
            refused(exc)

    # ── Machines: central and satellites (Hub /api/nodes, §4.0) ──
    def hub_own(method: str, path: str) -> dict:
        try:
            resp = requests.request(method, f"{hub_api_url}/{path}", timeout=10)
        except requests.RequestException as exc:
            logger.warning("[🔄] event=setup_hub_unreachable path=%s error=%s", path, str(exc)[:120])
            raise HTTPException(status_code=502, detail=tr("service not reachable, try again shortly")) from exc
        if resp.status_code >= 400:
            detail = (resp.json() or {}).get("detail") if "json" in resp.headers.get("content-type", "") else ""
            raise HTTPException(status_code=resp.status_code, detail=str(detail or resp.status_code))
        return resp.json()

    @router.get("/machines")
    def machines():
        """This machine (role, hardware) and every satellite with its modules."""
        try:
            brain = service.oracle("GET", "/api/llm/setup/machine", timeout=8)
        except Exception as exc:                       # the brain off: the page still lists the machines
            logger.warning("[🔄] event=setup_machines_brain_unknown error=%s", str(exc)[:120])
            brain = {}
        return {"status": "ok", "this": {"role": service.role(), "hardware": service.hardware()},
                "nodes": hub_own("GET", "nodes").get("nodes", []), "brain_on": (brain or {}).get("address", "")}

    @router.post("/machines/pair")
    def machines_pair():
        """A pairing code for a new satellite, with the command to run on it."""
        out = hub_own("POST", "nodes/pair")
        return {"status": "ok", "code": out["code"], "expires_in": out["expires_in"],
                "central": service.hardware().get("lan_ip", "")}

    @router.post("/machines/revoke")
    def machines_revoke(req: Machine):
        if not req.id.isalnum():
            raise HTTPException(status_code=400, detail="id required")
        return {"status": "ok", **hub_own("DELETE", f"nodes/{req.id}")}

    @router.post("/machines/brain")
    def machines_brain(req: Machine):
        """Local models on that satellite's video card (empty address = back on this machine)."""
        return service.oracle("POST", "/api/llm/setup/machine", body={"address": req.address, "name": req.name})

    # ── Update Hestia (setup/updater.py) ──
    def refused_update(exc: UpdateRefused):
        raise HTTPException(status_code=409, detail=exc.message)

    @router.get("/update")
    def update_status():
        """Installed version, channel, the newer one (with what's new), the job running, history."""
        return {"status": "ok", **updater.status()}

    @router.post("/update/check")
    def update_check():
        updater.check(notify=False)
        return {"status": "ok", **updater.status()}

    @router.post("/update/daily")
    def update_daily():
        """Agenda job ``hephaestus.update_check``: look for a newer version; if there is one, ask once."""
        updater.check(notify=True)
        return {"status": "ok"}

    @router.post("/update/apply")
    def update_apply(req: UpdateApply):
        try:
            return {"status": "ok", **updater.apply(req.ref)}
        except UpdateRefused as exc:
            refused_update(exc)

    @router.post("/update/back")
    def update_back():
        """«Back to the previous version» (the one before the last update)."""
        try:
            return {"status": "ok", **updater.apply(back=True)}
        except UpdateRefused as exc:
            refused_update(exc)

    @router.post("/update/answer")
    def update_answer(req: UpdateAnswer):
        """The answer to the «Shall I install?» notification (Hermes question)."""
        if not (is_yes(req.answer) or req.answer.strip().lower() == "ok"):
            return {"status": "ok", "message": tr("All right, I won't install. You find it in System → Updates.")}
        try:
            updater.apply()
        except UpdateRefused as exc:
            return {"status": "ok", "message": exc.message}
        return {"status": "ok", "message": tr("I'm installing the update: I'll write when I'm done.")}

    # ── Away from home (Cloudflare quick tunnel, setup/tunnel.py) ──
    @router.get("/tunnel")
    def tunnel_status():
        """Whether the WebUI is reachable from outside home, and at which address."""
        return {"status": "ok", **tunnel.status()}

    @router.post("/tunnel")
    def tunnel_switch(req: Tunnel):
        """Turn the outside address on (waits up to 40 s for it) or off; the WebUI then asks the login token there."""
        try:
            # Up to 15 s for the address (a chat/Telegram answer can then give it); a first start still downloading
            # answers with its phase, and the setup page follows it.
            out = tunnel.start(wait=15) if req.on else tunnel.stop()
        except Exception as exc:
            logger.warning("[🔄] event=setup_tunnel_failed on=%s error=%s", req.on, str(exc)[:200])
            raise HTTPException(status_code=502, detail=tr("I couldn't change the link from outside home: check that Docker is on and try again."))
        service.mark("away")
        return {"status": "ok", **out}

    # ── Backup ──
    @router.post("/backup")
    def backup(req: Passphrase):
        try:
            done = service.set_secrets({"HESTIA_BACKUP_PASSPHRASE": req.passphrase})
        except secrets.SecretRefused as exc:
            refused(exc)
        service.mark("backup")
        return {"status": "ok", "ok": done["services"].get("archive", {}).get("recreated", False)}

    return router, service
