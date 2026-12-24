"""Apollo — images through a remote ComfyUI («Images», dossier docs/work/2026-10-24-whole-cindy-brainstorm W5 A1).

Apollo queues **jobs** one at a time (a worker woken by new jobs, no timer) and fills the prompt/size/seed inputs of a
ComfyUI workflow: the **flow** the owner uploaded for that purpose (``portrait``, ``background``, ``mascot``…), else a
ready-made one (``ready.py``) with a model installed in ComfyUI. A job can start from a picture (``image``, ``strength``
= how much it may change). Finished images go to Archive blobs; the requester is told by push (``callback`` =
``{service, path}``, e.g. the appearance module) and/or by a Hermes notice. While ComfyUI is off the jobs wait.
"""
from __future__ import annotations

import base64
import copy
import logging
import random
import threading
from typing import Any, Callable

from hestia_common.module_kit import Invalid, NotFound, StoreUnavailable, new_id, now_iso, number

from . import ready
from .comfy import ComfyError
from hestia_common.errors import why
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_apollo.service")

PURPOSES = {"generic": "Generic image", "portrait": "Portrait", "background": "Background", "mascot": "Mascot",
            "icon": "Icon", "illustration": "Illustration"}
INPUTS = ("prompt", "negative", "width", "height", "seed", "image", "strength")
MODEL = "apollo.comfyui.model"
TRIES = 3                     # a job interrupted because ComfyUI went away starts again, not for ever
MAX_IMAGE = 10_000_000        # bytes of a picture to start from


def detect_inputs(graph: dict) -> dict:
    """Where prompt/negative/size/seed go when the flow does not say: the usual nodes of a text or picture graph."""
    found: dict[str, str] = {}
    texts = [nid for nid, n in graph.items() if n.get("class_type") in ("CLIPTextEncode", "CLIPTextEncodeSDXL")
             and isinstance((n.get("inputs") or {}).get("text"), str)]
    if texts:
        found["prompt"] = f"{texts[0]}.inputs.text"
    if len(texts) > 1:
        found["negative"] = f"{texts[1]}.inputs.text"
    for nid, n in graph.items():
        ins = n.get("inputs") or {}
        if n.get("class_type", "").startswith("Empty") and "width" in ins and "width" not in found:
            found["width"], found["height"] = f"{nid}.inputs.width", f"{nid}.inputs.height"
        if n.get("class_type", "").startswith("KSampler") and "seed" in ins and "seed" not in found:
            found["seed"] = f"{nid}.inputs.seed"
        elif n.get("class_type", "").startswith("KSampler") and "noise_seed" in ins and "seed" not in found:
            found["seed"] = f"{nid}.inputs.noise_seed"
        if n.get("class_type") == "LoadImage" and "image" not in found:
            found["image"] = f"{nid}.inputs.image"
        if n.get("class_type", "").startswith("KSampler") and "denoise" in ins and "strength" not in found:
            found["strength"] = f"{nid}.inputs.denoise"
    if "image" not in found:
        found.pop("strength", None)                      # without a picture to start from it must stay 1
    return found


def fill(graph: dict, inputs: dict, values: dict) -> dict:
    g = copy.deepcopy(graph)
    for name, where in inputs.items():
        if values.get(name) in (None, ""):
            continue
        node, _, field = where.partition(".inputs.")
        if node not in g:
            raise Invalid(tr("the workflow has no node {0}", node))
        g[node].setdefault("inputs", {})[field] = values[name]
    return g


class Images:
    def __init__(self, store, comfy, hub, get: Callable[[str, Any], Any] = lambda k, d=None: d):
        self.store = store
        self.comfy = comfy
        self.hub = hub
        self.get = get
        self._wake = threading.Event()
        self._busy = threading.Lock()

    # ── flows ───────────────────────────────────────────────────────────────
    def flows(self) -> list[dict]:
        self.store.refresh()
        return sorted(({k: v for k, v in f.items() if k != "graph"} for f in self.store.items("workflow")),
                      key=lambda f: (f["purpose"], f["name"]))

    def save_flow(self, body: dict, fid: str | None = None) -> dict:
        graph = body.get("graph")
        if isinstance(graph, dict) and "prompt" in graph and isinstance(graph["prompt"], dict):
            graph = graph["prompt"]
        if not isinstance(graph, dict) or not graph or not all(isinstance(n, dict) and n.get("class_type")
                                                               for n in graph.values()):
            raise Invalid(tr("the workflow is needed in ComfyUI API format (Save → API Format)"))
        purpose = body.get("purpose") or "generic"
        if purpose not in PURPOSES:
            raise Invalid(tr("purpose: ") + ", ".join(PURPOSES))
        inputs = {**detect_inputs(graph), **{k: v for k, v in (body.get("inputs") or {}).items() if k in INPUTS}}
        if "prompt" not in inputs:
            raise Invalid(tr("I can't find where the text goes: point to inputs.prompt (e.g. «6.inputs.text»)"))
        fill(graph, inputs, {k: 1 for k in inputs})                     # every target node exists
        data = {"name": str(body.get("name") or PURPOSES[purpose])[:60], "purpose": purpose,
                "description": str(body.get("description") or "")[:300], "inputs": inputs, "graph": graph,
                "default": bool(body.get("default", True)), "updated_at": now_iso()}
        fid = fid or new_id("wf")
        if data["default"]:
            for other in self.store.items("workflow"):       # one for texts and one for pictures to start from
                if (other["purpose"] == purpose and other["id"] != fid and other.get("default")
                        and ("image" in other["inputs"]) == ("image" in inputs)):
                    self.store.upsert("workflow", other["id"], {**{k: v for k, v in other.items() if k != "id"},
                                                                "default": False})
        self.store.upsert("workflow", fid, data, ref_id=purpose)
        logger.info("event=apollo_flow_saved purpose=%s nodes=%d", purpose, len(graph))
        return {k: v for k, v in data.items() if k != "graph"} | {"id": fid}

    def delete_flow(self, fid: str) -> dict:
        if not self.store.delete("workflow", fid):
            raise NotFound(tr("workflow not found"))
        return {"deleted": True}

    def flow_for(self, purpose: str, image: bool = False) -> dict | None:
        """The uploaded workflow for this image; None = the ready-made one. With a picture to start from only a
        workflow that takes one is good."""
        every = self.store.items("workflow")
        for wanted in (purpose, "generic"):
            rows = [f for f in every if f["purpose"] == wanted and ("image" in f["inputs"] or not image)]
            rows.sort(key=lambda f: (("image" in f["inputs"]) != image, not f.get("default")))
            if rows:
                return rows[0]
        return None

    def _workflow(self, job: dict) -> tuple[str, dict, dict]:
        """``(id, graph, inputs)`` for a job."""
        flow = self.flow_for(job["purpose"], bool(job.get("image")))
        if flow:
            return flow["id"], flow["graph"], flow["inputs"]
        model = ready.choose(self.comfy.checkpoints(), str(self.get(MODEL, "") or ""))
        if not model:
            raise ComfyError("no_model")
        return f"ready:{model}", *ready.workflow(model, image=bool(job.get("image")), width=job["width"], height=job["height"])

    # ── jobs ────────────────────────────────────────────────────────────────
    def request(self, prompt: str, *, purpose: str = "generic", negative: str = "", width: int | None = None,
                height: int | None = None, seed: int | None = None, callback: dict | None = None,
                ref: str = "", by: str = "user", notify: bool = False, image: str = "", image_b64: str = "",
                strength: float | None = None) -> dict:
        """``image`` (an Archive blob) or ``image_b64``: the picture to start from; ``strength`` 0–1: how much changes."""
        prompt = str(prompt or "").strip()[:2000]
        if not prompt:
            raise Invalid(tr("describe the image"))
        purpose = purpose if purpose in PURPOSES else "generic"
        width, height = (number(v, tr("width and height"), whole=True, low=64, high=2048) for v in (width, height))
        seed = number(seed, "seed", whole=True, low=0, high=2 ** 53)
        strength = number(strength, tr("strength"), low=0, high=1)
        jid = new_id("job")
        if image_b64:
            image = self._start_from(image_b64, jid)
        job = {"prompt": prompt, "negative": str(negative or "")[:1000], "purpose": purpose, "width": width,
               "height": height, "seed": seed, "status": "queued", "blob_ids": [], "error": "", "by": by,
               "image": str(image or ""), "strength": max(.05, .6 if strength is None else strength) if image else None,
               "ref": str(ref or "")[:120], "notify": bool(notify), "created_at": now_iso(),
               "callback": callback if isinstance(callback, dict) and callback.get("service") and callback.get("path")
               else None}
        self.store.upsert("job", jid, job)
        if not self.comfy.configured:
            return self._finish(jid, job, error="not_configured")
        self._wake.set()
        return {**job, "id": jid}

    def _start_from(self, image_b64: str, jid: str) -> str:
        try:
            data = base64.b64decode(str(image_b64).rpartition(",")[2], validate=True)
        except ValueError:
            data = b""
        mime = "image/png" if data[:4] == b"\x89PNG" else "image/jpeg" if data[:2] == b"\xff\xd8" else \
            "image/webp" if data[8:12] == b"WEBP" else ""
        if not mime or len(data) > MAX_IMAGE:
            raise Invalid(tr("the picture to start from must be PNG, JPEG or WebP, at most 10 MB"))
        return self._blob(data, mime, jid, 0, kind="start")

    def waiting(self) -> bool:
        return any(j["status"] in ("queued", "running") for j in self.store.items("job"))

    def wake(self) -> None:
        self._wake.set()

    def job(self, jid: str) -> dict:
        self.store.refresh()
        j = self.store.data("job", jid)
        if not j:
            raise NotFound(tr("job not found"))
        return j

    def jobs(self, limit: int = 30) -> list[dict]:
        self.store.refresh()
        return sorted(self.store.items("job"), key=lambda j: j.get("created_at") or "", reverse=True)[:limit]

    def wait(self, jid: str, seconds: float) -> dict:
        end = threading.Event()
        for _ in range(int(seconds * 2)):
            j = self.job(jid)
            if j["status"] in ("done", "failed"):
                return j
            end.wait(0.5)
        return self.job(jid)

    def work_forever(self, stop: threading.Event | None = None) -> None:
        """The worker: runs queued jobs one by one, sleeps until a new job wakes it (and checks once an hour)."""
        stop = stop or threading.Event()
        while not stop.is_set():
            self._wake.wait(3600)
            self._wake.clear()
            try:
                while self.run_next():
                    pass
            except Exception as exc:
                logger.warning("[🔄] event=apollo_worker_error error=%s fallback=next_wake", exc)

    def run_next(self) -> bool:
        with self._busy:
            self.store.refresh()
            queued = sorted((j for j in self.store.items("job") if j["status"] in ("queued", "running")),
                            key=lambda j: j["created_at"])
            if not queued:
                return False
            if self.comfy.configured and not self.comfy.ping():
                logger.warning("[🔄] event=apollo_generator_off queued=%d fallback=wait_in_queue", len(queued))
                return False
            j = queued[0]
            jid = j.pop("id")
            values = {"prompt": j["prompt"], "negative": j["negative"], "width": j["width"], "height": j["height"],
                      "seed": j["seed"] if j["seed"] is not None else random.randint(1, 2 ** 31)}
            try:
                j["workflow_id"], graph, inputs = self._workflow(j)
                j["tries"] = int(j.get("tries") or 0) + 1
                self.store.upsert("job", jid, {**j, "status": "running"})
                if j.get("image"):
                    values.update(image=self._upload(j["image"]), strength=j["strength"])
                images = self.comfy.run(fill(graph, inputs, values))
                blob_ids = [self._blob(data, mime, jid, n) for n, (data, mime) in enumerate(images)]
                self._finish(jid, j, blob_ids=blob_ids)
            except StoreUnavailable:
                raise
            except (ComfyError, Invalid) as exc:
                if isinstance(exc, ComfyError) and not exc.status and j.get("tries", 0) < TRIES and not self.comfy.ping():
                    logger.warning("[🔄] event=apollo_generator_gone job=%s tries=%d fallback=wait_in_queue", jid, j["tries"])
                    self.store.upsert("job", jid, {**j, "status": "queued"})
                    return False
                self._finish(jid, j, error=str(exc))
            except Exception as exc:
                logger.warning("[🔄] event=apollo_job_failed error=%s", exc)
                self._finish(jid, j, error=tr("unexpected error: {0}", why(exc)))
            return True

    def _upload(self, blob_id: str) -> str:
        blob = self.hub.ok("archive", "GET", f"api/blobs/{blob_id}/base64", timeout=30) or {}
        mime = blob.get("mime") or "image/png"
        return self.comfy.upload(base64.b64decode(blob.get("data_b64") or ""), mime, f"hestia-{blob_id[:16]}.{mime.split('/')[-1]}")

    def _blob(self, data: bytes, mime: str, jid: str, n: int, kind: str = "image") -> str:
        meta = self.hub.ok("archive", "POST", "api/blobs", body={
            "owner_module": "apollo", "content_type": mime or "image/png", "data_base64": base64.b64encode(data).decode(),
            "meta": {"name": f"{jid}-{n + 1}.png", "kind": kind, "job": jid}}, timeout=30) or {}
        if not meta.get("blob_id"):
            raise ComfyError(tr("I can't save the image"))
        return meta["blob_id"]

    def _finish(self, jid: str, job: dict, *, blob_ids: list[str] | None = None, error: str = "") -> dict:
        job = {**{k: v for k, v in job.items() if k != "id"}, "status": "failed" if error else "done",
               "blob_ids": blob_ids or [], "error": error, "finished_at": now_iso()}
        self.store.upsert("job", jid, job)
        logger.info("event=apollo_job_%s purpose=%s images=%d", job["status"], job["purpose"], len(job["blob_ids"]))
        cb = job.get("callback")
        if cb:
            try:
                self.hub.ok(cb["service"], "POST", cb["path"], body={
                    "job_id": jid, "status": job["status"], "blob_ids": job["blob_ids"], "purpose": job["purpose"],
                    "ref": job.get("ref"), "error": error}, timeout=15)
            except Exception as exc:
                logger.warning("[🔄] event=apollo_callback_failed service=%s error=%s fallback=job_record",
                               cb.get("service"), exc)
        if error in ("no_model", "not_configured"):
            self._missing_notice(error)
        elif job.get("notify"):
            self.hub.notify({"event_type": "service.action_required", "domain": "images", "entity_id": f"apollo-{jid}",
                             "payload": {"kind": "apollo.job", "service": "apollo", "_source": tr("Images"),
                                         "_title": tr("Image ready") if not error else tr("Image failed"),
                                         "_message": job["prompt"][:120] if not error else error,
                                         "level": "info" if not error else "warning", "target": "owner",
                                         "icon": "camera", "_link": {"module": "apollo", "page": f"job/{jid}"}}})
        return {**job, "id": jid}

    def _missing_notice(self, error: str) -> None:
        link = {"module": "apollo", "page": "images"}
        title, msg = ((tr("ComfyUI is not linked"), tr("To create images link ComfyUI in Connections."))
                      if error == "not_configured" else
                      (tr("ComfyUI has no model"), tr("Put a model in ComfyUI's «checkpoints» folder, then ask for the image again.")))
        self.hub.notify({"event_type": "service.action_required", "domain": "images", "entity_id": f"apollo-missing-{error}",
                         "payload": {"kind": "apollo.missing", "service": "apollo", "_source": tr("Images"), "_title": title,
                                     "_message": msg, "level": "warning", "target": "owner", "icon": "camera",
                                     "replaces": f"apollo.missing.{error}", "_link": link}})
