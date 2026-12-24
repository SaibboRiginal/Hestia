"""Apollo (Immagini): flows, input detection, job queue, blobs, callback push, missing flow notice, endpoints.
No network: a fake ComfyUI. Markers: unit, api"""
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).parents[1]
for _p in (str(_ROOT), str(_ROOT.parent / "Hestia-Shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from hestia_common.module_kit import FakeArchive, Invalid, Store

from app.core import ready
from app.core.comfy import ComfyError, ComfyUI
from app.core.service import Images, detect_inputs, fill

pytestmark = pytest.mark.unit

GRAPH = {"3": {"class_type": "KSampler", "inputs": {"seed": 1, "steps": 20}},
         "5": {"class_type": "EmptyLatentImage", "inputs": {"width": 512, "height": 512}},
         "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "positive"}},
         "7": {"class_type": "CLIPTextEncode", "inputs": {"text": "negative"}},
         "9": {"class_type": "SaveImage", "inputs": {}}}


class FakeComfy(ComfyUI):
    def __init__(self, fail=False):
        super().__init__("http://gpu.local:8188")
        self.graphs, self.fail, self.up, self.models, self.uploads = [], fail, True, [], []

    def ping(self):
        return self.up

    def checkpoints(self):
        return self.models

    def upload(self, data, mime, name):
        self.uploads.append((data, mime))
        return name

    def run(self, graph, timeout=600):
        self.graphs.append(graph)
        if self.fail:
            raise ComfyError("errore nel flusso: OOM")
        return [(b"\x89PNG fake", "image/png")]


@pytest.fixture
def ai():
    hub, comfy = FakeArchive(), FakeComfy()
    return Images(Store(hub, "images-store", min_refresh_seconds=0), comfy, hub), hub, comfy


def test_detect_and_fill():
    inputs = detect_inputs(GRAPH)
    assert inputs == {"prompt": "6.inputs.text", "negative": "7.inputs.text", "width": "5.inputs.width",
                      "height": "5.inputs.height", "seed": "3.inputs.seed"}
    g = fill(GRAPH, inputs, {"prompt": "a cat", "width": 768, "negative": ""})
    assert g["6"]["inputs"]["text"] == "a cat" and g["5"]["inputs"]["width"] == 768
    assert g["7"]["inputs"]["text"] == "negative" and GRAPH["6"]["inputs"]["text"] == "positive"
    assert ComfyUI("https://x.io", "k").ws_url("c") == "wss://x.io/ws?clientId=c&token=k"


def test_job_runs_saves_blob_and_pushes_callback(ai):
    images, hub, comfy = ai
    with pytest.raises(Invalid):
        images.save_flow({"graph": {"1": {"inputs": {}}}})
    images.save_flow({"name": "SDXL", "purpose": "generic", "graph": {"prompt": GRAPH}})   # whole /prompt body too
    j = images.request("a cozy house", purpose="background", width=1024, height=576, seed=7,
                       callback={"service": "aphrodite", "path": "/api/appearance/images/done"}, ref="halloween")
    assert j["status"] == "queued"
    assert images.run_next() is True and images.run_next() is False
    done = images.job(j["id"])
    assert done["status"] == "done" and done["blob_ids"] == ["b1"] and hub.blobs["b1"]["mime"] == "image/png"
    assert comfy.graphs[0]["3"]["inputs"]["seed"] == 7 and comfy.graphs[0]["5"]["inputs"]["height"] == 576
    assert ("aphrodite", "POST", "/api/appearance/images/done") in hub.calls


def test_what_is_missing_is_told(ai):
    images, hub, comfy = ai
    j = images.request("a logo", purpose="icon")
    images.run_next()
    assert images.job(j["id"])["error"] == "no_model" and ("hermes", "POST", "apollo-missing-no_model") in hub.calls
    images.save_flow({"purpose": "icon", "graph": GRAPH})
    comfy.fail = True
    j = images.request("a logo", purpose="icon", notify=True)
    images.run_next()
    assert images.job(j["id"])["error"].startswith("errore nel flusso")
    off = Images(Store(FakeArchive(), "images-store"), ComfyUI(""), FakeArchive()).request("x")
    assert off["error"] == "not_configured"


def test_ready_made_workflow_with_the_model_installed(ai):
    """Without an uploaded workflow: basic nodes, steps by the family of the model (dossier 2026-12-22-mascot-game)."""
    images, _, comfy = ai
    comfy.models = ["sd_xl_refiner_1.0.safetensors", "dreamshaperXL_lightning.safetensors", "v1-5-pruned.ckpt"]
    images.request("a cat", width=1536, height=864, negative="text")
    images.run_next()
    g = comfy.graphs[-1]
    assert g["1"]["inputs"]["ckpt_name"] == "dreamshaperXL_lightning.safetensors" and g["5"]["inputs"]["steps"] == 8
    assert g["4"]["inputs"]["width"] == 1536 and g["2"]["inputs"]["text"] == "a cat" and g["5"]["inputs"]["denoise"] == 1.0
    images.get = lambda k, d=None: "v1-5-pruned.ckpt"
    images.request("a cat", width=1024, height=1024)
    images.run_next()
    assert comfy.graphs[-1]["1"]["inputs"]["ckpt_name"] == "v1-5-pruned.ckpt" and comfy.graphs[-1]["4"]["inputs"]["width"] < 700     # made for 512 px
    graph, _ = ready.workflow("flux1-dev-fp8.safetensors")
    assert graph["5"]["inputs"]["cfg"] == 1.0 and graph["5"]["inputs"]["positive"] == ["10", 0]
    ids = set(graph)
    assert all(v[0] in ids for n in graph.values() for v in n["inputs"].values() if isinstance(v, list))


def test_start_from_a_picture(ai):
    images, hub, comfy = ai
    comfy.models = ["sdxl.safetensors"]
    images.save_flow({"purpose": "generic", "graph": GRAPH})               # takes no picture: not used for this
    with pytest.raises(Invalid):
        images.request("same, running", image_b64="aGVsbG8=")
    import base64
    j = images.request("same, running", image_b64="data:image/png;base64," + base64.b64encode(b"\x89PNG start").decode(), strength=0.5)
    images.run_next()
    g = comfy.graphs[-1]
    assert comfy.uploads == [(b"\x89PNG start", "image/png")] and g["8"]["inputs"]["image"].endswith(".png")
    assert g["5"]["inputs"]["denoise"] == 0.5 and images.job(j["id"])["workflow_id"] == "ready:sdxl.safetensors"
    own = {**GRAPH, "3": {"class_type": "KSampler", "inputs": {"seed": 1, "denoise": 0.7}}, "2": {"class_type": "LoadImage", "inputs": {"image": "a.png"}}}
    images.save_flow({"purpose": "generic", "graph": own, "name": "from picture"})
    assert [f["default"] for f in images.flows()] == [True, True]           # one for texts, one for pictures
    images.request("again", image=j["image"])
    images.run_next()
    assert comfy.graphs[-1]["2"]["inputs"]["image"].startswith("hestia-") and comfy.graphs[-1]["3"]["inputs"]["denoise"] == 0.6
    images.request("only text")
    images.run_next()
    assert "2" not in comfy.graphs[-1]


def test_jobs_wait_while_comfyui_is_off(ai):
    images, _, comfy = ai
    comfy.models, comfy.up = ["sdxl.safetensors"], False
    j = images.request("a cat")
    assert images.run_next() is False and images.job(j["id"])["status"] == "queued" and images.waiting()
    comfy.up = True
    assert images.run_next() is True and images.job(j["id"])["status"] == "done"


def test_upload_goes_to_comfyui():
    class Http:
        def post(self, url, **kw):
            self.sent = (url, kw)
            return type("R", (), {"status_code": 200, "json": lambda s: {"name": "x.png", "subfolder": "in"}})()
    http = Http()
    assert ComfyUI("http://gpu:8188", session=http).upload(b"1", "image/png", "x.png") == "in/x.png"
    assert http.sent[0].endswith("/upload/image") and http.sent[1]["files"]["image"][2] == "image/png"


@pytest.mark.api
def test_endpoints_and_tools(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    hub, comfy = FakeArchive(), FakeComfy()
    imgs = Images(Store(hub, "images-store", min_refresh_seconds=0), comfy, hub)
    monkeypatch.setattr(main, "images", imgs)
    monkeypatch.setattr(main, "comfy", comfy)
    monkeypatch.setattr(imgs, "wait", lambda jid, s: (imgs.run_next(), imgs.job(jid))[1])
    c = TestClient(main.app)
    assert c.post("/api/images/flows", json={"purpose": "portrait", "graph": GRAPH}).json()["inputs"]["prompt"]
    out = c.post("/api/images/tools/create", json={"prompt": "portrait", "purpose": "portrait"}).json()
    assert out["status"] == "done" and out["display"]["files"][0]["blob_id"] == "b1"
    assert c.get("/api/images/flows").json()["items"][0]["purpose"] == "portrait"
    assert "graph" not in c.get("/api/images/flows").json()["items"][0]
    comfy.models = ["sdxl.safetensors"]
    assert c.get("/api/images/models").json()["options"][1] == {"value": "sdxl.safetensors", "label": "sdxl"}
    again = c.post("/api/images/tools/create", json={"prompt": "bluer", "like": out["id"], "strength": 0.3}).json()
    assert again["status"] == "done" and len(comfy.uploads) == 1


# ── three review rounds (docs/work/2026-12-23-three-review-rounds) ───────────
def test_a_job_waits_again_when_the_generator_goes_away(ai):
    images, _, comfy = ai
    images.save_flow({"purpose": "generic", "graph": GRAPH})
    j = images.request("a cat")

    def gone(graph, timeout=600):
        comfy.up = False
        raise ComfyError("spento")
    comfy.run, run = gone, comfy.run
    assert images.run_next() is False and images.job(j["id"])["status"] == "queued"
    comfy.run, comfy.up = run, True
    assert images.run_next() is True and images.job(j["id"])["status"] == "done"
    j = images.request("a dog")
    for _ in range(3):                                                # not for ever: the job itself may be what stops it
        comfy.run, comfy.up = gone, True
        images.run_next()
    assert images.job(j["id"])["status"] == "failed"


def test_wrong_numbers_are_told(ai):
    images, _, _ = ai
    for bad in ({"width": "boh"}, {"width": 10}, {"seed": "x"}, {"strength": 7}):
        with pytest.raises(Invalid):
            images.request("a cat", **bad)
    assert images.request("a cat", image="b9", strength=0)["strength"] == .05


def test_a_line_that_falls_is_the_generator_not_answering():
    comfy = ComfyUI("http://127.0.0.1:9")
    with pytest.raises(ComfyError) as told:
        comfy.run(GRAPH, timeout=1)
    assert told.value.status == 0 and "refused" not in str(told.value)
