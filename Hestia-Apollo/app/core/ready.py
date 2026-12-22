"""Ready-made ComfyUI workflows, used when the owner has not uploaded one for the kind of image asked.

Two graphs of basic nodes every ComfyUI has: from a text, and from a text plus a picture to start from. Steps, guidance
and size follow the family of the model, read from its file name.
"""
from __future__ import annotations

import math
import re

# (words in the file name, steps, guidance, sampler, scheduler); the first that matches wins.
FAMILIES = (
    (r"schnell", 4, 1.0, "euler", "simple"),
    (r"flux", 20, 1.0, "euler", "simple"),
    (r"lcm", 8, 1.5, "lcm", "sgm_uniform"),
    (r"lightning|hyper", 8, 1.5, "euler", "sgm_uniform"),
    (r"turbo", 6, 1.5, "euler", "sgm_uniform"),
    (r"sd[-_]?3", 28, 4.5, "dpmpp_2m", "sgm_uniform"),
    (r"", 28, 6.5, "dpmpp_2m", "karras"),
)
LARGE = re.compile(r"xl|pony|illustrious|noob|flux|sd[-_]?3|cascade|playground|kolors", re.I)     # made for 1024 px; the others repeat the subject there
NOT_FOR_THIS = re.compile(r"refiner|inpaint|upscale|video|svd", re.I)     # files that cannot make an image alone


def choose(models: list[str], wanted: str = "") -> str:
    """The owner's choice if installed, else the first model that makes whole images; "" = none installed."""
    if wanted in models:
        return wanted
    return next((m for m in models if not NOT_FOR_THIS.search(m)), models[0] if models else "")


def size(model: str, width: int | None, height: int | None) -> tuple[int, int]:
    side = 1024 if LARGE.search(model) else 512
    w, h = int(width or side), int(height or side)
    shrink = min(1.0, math.sqrt((side * 1.3) ** 2 / (w * h)))
    return max(64, round(w * shrink / 64) * 64), max(64, round(h * shrink / 64) * 64)


def workflow(model: str, *, image: bool = False, width: int | None = None, height: int | None = None) -> tuple[dict, dict]:
    """``(graph, inputs)`` as an uploaded workflow has them."""
    _, steps, guidance, sampler, scheduler = next(f for f in FAMILIES if re.search(f[0], model, re.I))
    w, h = size(model, width, height)
    graph = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": model}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": ""}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": ""}},
        "5": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0], "seed": 1, "steps": steps,
            "cfg": guidance, "sampler_name": sampler, "scheduler": scheduler, "denoise": 1.0}},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": "hestia"}},
    }
    inputs = {"prompt": "2.inputs.text", "negative": "3.inputs.text", "seed": "5.inputs.seed"}
    if image:
        graph["8"] = {"class_type": "LoadImage", "inputs": {"image": ""}}
        graph["9"] = {"class_type": "ImageScale", "inputs": {"image": ["8", 0], "upscale_method": "lanczos", "width": w, "height": h,
                                                             "crop": "center"}}
        graph["4"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["9", 0], "vae": ["1", 2]}}
        inputs.update(image="8.inputs.image", strength="5.inputs.denoise")
    else:
        graph["4"] = {"class_type": "EmptyLatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}}
    if re.search(r"flux", model, re.I) and not re.search(r"schnell", model, re.I):
        graph["10"] = {"class_type": "FluxGuidance", "inputs": {"conditioning": ["2", 0], "guidance": 3.5}}
        graph["5"]["inputs"]["positive"] = ["10", 0]
    return graph, inputs
