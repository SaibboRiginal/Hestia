"""Hestia-Apollo — images through a remote ComfyUI («Images», port 19022, dossier docs/work/2026-10-24-whole-cindy-brainstorm W5 A1).

The only module that talks to image generators: the remote ComfyUI is linked from the «ComfyUI» card (Connections,
``hestia_common.connections``: address = Themis ``apollo.comfyui.address``, key = ``APOLLO_KEY_COMFYUI``). Flows and
jobs in Archive (``/api/images-store``), images in Archive blobs, results pushed to the requester (``callback``) or
told through Hermes; tools for the assistant and Telegram over MCP.
"""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

from fastapi import Body
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

try:
    import hestia_common  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Hestia-Shared"))

from hestia_common.connections import AddressConnector, Connections
from hestia_common.display import display, file, item, page as place
from hestia_common.mcp_helpers import MCPTool
from hestia_common.module_kit import ModuleKit, NotFound
from hestia_common.plugin_client import page
from hestia_common.settings_client import setting
from hestia_common.transfer import StoreSection, Transfer

from .core.comfy import ComfyUI
from .core.service import MODEL, PURPOSES, Images

API = "/api/images"
kit = ModuleKit("apollo", port=19022, api=API, domain="images", title="Images", store="images-store",
                when_to_use="create images (portraits, backgrounds, mascots, icons, illustrations)",
                manual="image_create: describe the image in English in prompt, pick purpose; if ready soon you get it at once, otherwise a notice follows (image_status to see it). like = id of an image already made, to change it. A workflow uploaded by the user (image_flows) is used if there is one, else a ready-made one.")
app = kit.app
COMFY_ADDRESS = "apollo.comfyui.address"
kit.settings.declare([
    setting(COMFY_ADDRESS, "Image server address", "string", "", group="Images", editor="connection:apollo.comfyui",
            help="Where your ComfyUI answers (e.g. http://192.168.1.50:8188): set it in Connections → ComfyUI, which also tests it."),
    setting(MODEL, "Image model", "enum", "", group="Images", order=1, options_source=f"{API}/models",
            help="Which of the models installed in ComfyUI makes the images. Automatic takes the first good one. An uploaded workflow uses its own. "
                 "For the characters of the site a model made for cartoons or anime gives the best ones."),
])
connections = Connections("apollo", f"{API}/", env_file=Path(__file__).resolve().parent / ".env")
comfy = ComfyUI("", "")


class ComfyConnector(AddressConnector):
    id, label, icon, order = "comfyui", "ComfyUI", "camera", 10
    what = "Makes the images (portraits, backgrounds, the mascot) on your computer with a video card."
    keywords = ("comfy", "images", "image generator", "stable diffusion", "flux", "gpu", "apollo")
    address_placeholder = "http://192.168.1.50:8188"
    key_label = "Key"
    key_help = "The address where ComfyUI answers. The key only if you put a proxy with a password in front of it."
    guide = ("Start ComfyUI so it accepts the network: python main.py --listen 0.0.0.0 --port 8188",
             "On the same computer as Hestia the address is http://host.docker.internal:8188, otherwise the computer's IP.",
             "One model in ComfyUI's «checkpoints» folder is enough. If you have your own workflow, upload it in Images → Workflows.")


comfy_card = connections.register(ComfyConnector(
    connections, settings=kit.settings, setting_key=COMFY_ADDRESS,
    probe=lambda address, key: comfy.probe(address, key),
    apply=lambda address, key: (comfy.configure(address, key), images.wake())))      # what waited for it starts
images = Images(kit.store, comfy, kit.hub, kit.settings.get)
kit.health_extra = lambda: {"configured": comfy.configured}
kit.on_warm(comfy_card.apply_now)       # Themis values are there once the module is warm


@app.get(f"{API}/status")
def status():
    up = comfy.ping() if comfy.configured else False
    flows_ = images.flows()
    if up and images.waiting():
        images.wake()                                    # jobs that waited for ComfyUI to be turned on
    return {"configured": comfy.configured, "reachable": up, "flows": len(flows_), "purposes": PURPOSES}


@app.get(f"{API}/models")
def models():
    """The models installed in ComfyUI: choices of the setting «Image model» (Themis ``options_source``)."""
    return {"options": [{"value": "", "label": tr("Automatic")}] + [
        {"value": m, "label": m.rsplit(".", 1)[0]} for m in (comfy.checkpoints() if comfy.configured else [])]}


@app.get(f"{API}/flows")
def flows():
    return {"items": images.flows(), "purposes": PURPOSES}


@app.post(f"{API}/flows")
def add_flow(body: dict = Body(...)):
    return images.save_flow(body)


@app.put(f"{API}/flows/{{fid}}")
def update_flow(fid: str, body: dict = Body(...)):
    return images.save_flow(body, fid)


@app.delete(f"{API}/flows/{{fid}}")
def delete_flow(fid: str):
    return images.delete_flow(fid)


@app.post(f"{API}/jobs")
def request_job(body: dict = Body(...)):
    """Other modules (e.g. the appearance one) ask an image here, with ``callback: {service, path}``; ``image`` (Archive blob) or
    ``image_b64`` = the picture to start from, ``strength`` 0–1 = how much it changes."""
    return images.request(body.get("prompt", ""), purpose=body.get("purpose", "generic"),
                          negative=body.get("negative", ""), width=body.get("width"), height=body.get("height"),
                          seed=body.get("seed"), callback=body.get("callback"), ref=body.get("ref", ""),
                          by=str(body.get("by") or "module"), notify=bool(body.get("notify")), image=body.get("image", ""),
                          image_b64=body.get("image_b64", ""), strength=body.get("strength"))


@app.get(f"{API}/jobs")
def jobs(limit: int = 30):
    return {"items": images.jobs(limit)}


@app.get(f"{API}/jobs/{{jid}}")
def job(jid: str):
    return images.job(jid)


@app.get(f"{API}/jobs/{{jid}}/image/{{n}}")
def job_image(jid: str, n: int):
    """One image of a finished job as ``{mime, data_b64}`` (WebUI ``host.image``)."""
    j = images.job(jid)
    blobs = j.get("blob_ids") or []
    if not 0 <= n < len(blobs):
        raise NotFound(tr("image not found"))
    blob = kit.hub.ok("archive", "GET", f"api/blobs/{blobs[n]}/base64", timeout=30) or {}
    return {"mime": blob.get("mime") or "image/png", "data_b64": blob.get("data_b64") or ""}


def _job_display(j: dict) -> dict:
    files = [file(b, f"image-{n + 1}.png", "image/png") for n, b in enumerate(j.get("blob_ids") or [])]
    if j["status"] == "done":
        return display(tr("Image ready"), subtitle=PURPOSES.get(j["purpose"], ""), lines=[j["prompt"][:200]],
                       files=files, open=place(f"job/{j['id']}"))
    if j["status"] == "failed":
        why = {"no_model": tr("ComfyUI has no model: put one in its «checkpoints» folder."),
               "not_configured": tr("the image generator is not connected yet.")}.get(j["error"], j["error"])
        return display(tr("Image failed"), lines=[why], tone="warning")
    return display(tr("Image in progress"), lines=[tr("I'll let you know when it's ready.")])


def _create(prompt: str, purpose: str = "generic", negative: str = "", width: int | None = None,
            height: int | None = None, like: str = "", strength: float | None = None) -> dict:
    start = (images.job(like).get("blob_ids") or [""])[0] if like else ""
    if like and not start:
        raise NotFound(tr("image not found"))
    j = images.request(prompt, purpose=purpose, negative=negative, width=width, height=height, by="user", notify=True, image=start,
                       strength=strength)
    if j["status"] in ("queued", "running"):
        j = images.wait(j["id"], 60)
    return {"id": j["id"], "status": j["status"], "error": j.get("error") or None, "display": _job_display(j)}


S, I = {"type": "string"}, {"type": "integer"}
G = "look"
kit.tools([
    MCPTool(name="image_create", description="Creates an image: prompt (better in English), purpose " +
            "|".join(PURPOSES) + ", negative, width, height. like = id of an image already made, to get a changed one "
            "(strength 0.2 = little, 0.8 = much).",
            parameters={"type": "object", "properties": {"prompt": S, "purpose": {"type": "string", "enum": list(
                PURPOSES)}, "negative": S, "width": I, "height": I, "like": S,
                "strength": {"type": "number"}}, "required": ["prompt"]},
            handler=_create, title="Create image", method="POST", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "Images", "primary": 1}),
    MCPTool(name="image_status", description="State of a requested image (and the image if ready).",
            parameters={"type": "object", "properties": {"job": S}, "required": ["job"]},
            handler=lambda job: (lambda j: {"id": j["id"], "status": j["status"], "display": _job_display(j)})(
                images.job(job)),
            title="Image status", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Images"}),
    MCPTool(name="image_list", description="The last images requested.",
            parameters={"type": "object", "properties": {}},
            handler=lambda: (lambda rows: {"items": [{"id": j["id"], "status": j["status"], "purpose": j["purpose"],
                                                      "prompt": j["prompt"][:80]} for j in rows],
                                           "display": display(tr("Images"), items=[
                                               item(j["prompt"][:60], [PURPOSES.get(j["purpose"], ""), j["status"]], open=place(f"job/{j['id']}"))
                                               for j in rows[:20]], lines=[] if rows else [tr("No images.")])})(
                images.jobs(20)),
            title="Recent images", clients=["telegram", "ui"], telegram_group=G,
            telegram={"section": "Images", "primary": 2}),
    MCPTool(name="image_flows", description="The loaded flows (one per purpose) and whether the generator is connected.",
            parameters={"type": "object", "properties": {}},
            handler=lambda: (lambda fl: {"configured": comfy.configured, "items": fl, "display": display(
                tr("Image workflows"), items=[item(f["name"], [PURPOSES.get(f["purpose"], f["purpose"])]) for f in fl],
                lines=([] if comfy.configured else [tr("Generator not linked.")]) +
                      ([] if fl else [tr("None uploaded: the ready-made ones are used.")]))})(images.flows()),
            title="Image workflows", clients=["telegram", "ui"], telegram_group=G, telegram={"section": "Images"}),
], prefix="image_")

transfer = Transfer("apollo", kit.hub, sections=[
    StoreSection("workflows", "Image workflows", kit.store, ["workflow"], icon="camera",
                 title=lambda r: r["data"].get("name", "")),
    StoreSection("images", "Created images", kit.store, ["job"], icon="camera",
                 title=lambda r: r["data"].get("prompt", "")[:60], file_fields=["blob_ids"]),
])
app.include_router(transfer.router())
kit.capabilities(transfer.capabilities)


def _start_worker() -> None:
    threading.Thread(target=images.work_forever, daemon=True, name="apollo-worker").start()
    images.wake()                                        # jobs left from before a restart


kit.on_warm(_start_worker)
app.include_router(connections.router())
kit.webui(icon="camera", color="purple", description="Images made with your ComfyUI: portraits, backgrounds, mascots.",
          pages=[page("images", "Images", element="apollo-images", icon="camera", order=210,
                      help="Create an image and see the ones made. You need your ComfyUI with a model."),
                 page("job/:id", "Image", element="apollo-job", detail=True, parent="images"),
                 page("workflows", "Workflows", element="apollo-flows", icon="upload", order=211, parent="images",
                      help="Optional: your own ComfyUI workflows saved in API format (Save → API Format), one per image type. Without them the ready-made ones are used.")])
kit.ui.connections(connections)
kit.finish()
