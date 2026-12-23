"""The assistant as a woman: few drawings (``drawings/woman*.webp``, made by an image model) and every frame made from them.

One full figure and one face for each expression, put on the same head: she is always the same person. The motion is made
here: she breathes, tilts her head, her ponytail follows. Needs numpy and scipy (only here).
"""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

DRAWINGS = Path(__file__).parent / "drawings"
W, H = 832, 1216
FACE = (250, 30, 280)                       # where the square of a face is on the figure
NECK, FOOT = (375, 226), 1196
PAD, TALL, SCALE = 90, 340, round(116 / 340, 4)      # room to move; px of the sheet; on the page every assistant is 116 px tall
TURN = 2 * math.pi


@lru_cache(maxsize=None)
def figure(face: str) -> np.ndarray:
    """The figure with an expression; ``rest`` = the one it was drawn with."""
    im = Image.open(DRAWINGS / "woman.webp").convert("RGBA")
    if face != "rest":
        x, y, side = FACE
        patch = Image.open(DRAWINGS / f"woman_face_{face}.webp").convert("RGB").resize((side, side), Image.Resampling.LANCZOS)
        soft = Image.new("L", (side, side))
        ImageDraw.Draw(soft).ellipse((side * .30, side * .33, side * .655, side * .705), fill=255)
        whole = im.getchannel("A")
        im.paste(patch, (x, y), soft.filter(ImageFilter.GaussianBlur(5)))
        im.putalpha(whole)
    a = np.array(im).astype(float)
    a[..., :3] *= a[..., 3:] / 255
    return np.pad(a, ((PAD, PAD), (PAD, PAD), (0, 0)))


def _step(v: np.ndarray) -> np.ndarray:
    v = np.clip(v, 0, 1)
    return v * v * (3 - 2 * v)


def frame(face: str = "rest", nod: float = 0, head: float = 0, tail: float = 0, breath: float = 0, a: float = 0,
          up: float = 0, sway: float = 0) -> Image.Image:
    """One frame. ``head`` = degrees her head tilts, ``nod`` = px it goes down, ``tail`` = px the ponytail swings, ``breath`` = px
    the chest rises, ``a`` = degrees of the whole body, ``up`` = off the ground, ``sway`` = px the shoulders go to the side."""
    src = figure(face)
    y, x = np.mgrid[:H + 2 * PAD, :W + 2 * PAD].astype(float)
    x, y = x - PAD, y - PAD
    turn, cx, cy = math.radians(a), 370, FOOT - 560
    dx, dy = x - cx, y + up - cy
    x, y = cx + dx * math.cos(turn) + dy * math.sin(turn), cy - dx * math.sin(turn) + dy * math.cos(turn)
    x = x - sway * _step((FOOT - y) / 950)
    y = y + breath * _step((640 - y) / 330)
    above = _step((NECK[1] + 22 - y) / 48)                                # 1 on the head, 0 under the collar
    turn = math.radians(head)
    dx, dy = x - NECK[0], y - NECK[1]
    x, y = x + above * (NECK[0] + dx * math.cos(turn) + dy * math.sin(turn) - x), y + above * (NECK[1] - dx * math.sin(turn) + dy * math.cos(turn) - nod - y)
    x = x - tail * _step((x - 436) / 30) * _step((y - 95) / 130) * _step((268 - y) / 14)
    out = np.stack([ndimage.map_coordinates(src[..., i], [y + PAD, x + PAD], order=1) for i in range(4)], -1)
    out[..., :3] = np.where(out[..., 3:] > 1, out[..., :3] * 255 / np.maximum(out[..., 3:], 1), 0)
    return Image.fromarray(out.clip(0, 255).astype("uint8"))


def _s(t: float) -> float:
    return math.sin(TURN * t)


def _live(n: int, make=lambda t: {}, tail: float = 4, breath: float = 5) -> list[dict]:
    """Nobody is ever still: breath and hair go on under every gesture."""
    return [{"breath": breath * (1 - math.cos(TURN * i / n)) / 2, "tail": tail * _s(i / n - .15), **make(i / n)} for i in range(n)]


def _faces(*names: str):
    return lambda t: names[int(t * len(names) + 1e-6) % len(names)]


_TALK = _faces("talk", "rest", "talk2", "talk", "talk2", "rest", "talk", "talk2")
# animation: (fps, loop, its frames)
MOTION: dict[str, tuple[float, bool, list[dict]]] = {
    "idle": (4, True, _live(8, lambda t: {"sway": 3 * _s(t), "head": 1.2 * _s(t), "face": "closed" if t == .75 else "rest"})),
    "look": (3, True, _live(6, lambda t: {"head": -4 + 1.5 * _s(t), "face": "up"})),
    "fly": (6, True, _live(4, lambda t: {"a": 5, "up": 10 + 8 * _s(t), "head": -3, "tail": -12 + 4 * _s(t)})),
    "think": (3, True, _live(6, lambda t: {"face": "up", "head": -5 + 2 * _s(t), "nod": -3, "sway": 3 * _s(t)})),
    "talk": (7, True, _live(8, lambda t: {"face": _TALK(t), "head": 2.4 * _s(t), "nod": 3 * abs(_s(t)), "sway": 4 * _s(t)})),
    "listen": (3, True, _live(6, lambda t: {"head": 6 + 1.2 * _s(t), "nod": 2 * abs(_s(t))})),
    "sleep": (2.5, True, _live(8, lambda t: {"face": "closed", "head": 9 + 1.5 * _s(t), "nod": 9 + 2 * _s(t)}, tail=2, breath=9)),
    "happy": (8, True, _live(8, lambda t: {"face": "happy", "up": 26 * abs(_s(t)), "head": 4 * _s(t), "tail": 14 * _s(t - .15)})),
    "wave": (6, True, _live(6, lambda t: {"face": _faces("talk", "rest", "happy")(t), "head": 5 * _s(t), "sway": 6 * _s(t), "nod": 4 * abs(_s(t))})),
    "point": (4, True, _live(6, lambda t: {"face": _faces("talk", "rest", "talk2")(t), "head": 5 + 2 * _s(t), "sway": -10 + 3 * _s(t)})),
    "judge": (3, True, _live(8, lambda t: {"face": "judge", "head": -4 + _s(t)}, tail=2)),
    "eyeroll": (4, False, [{"face": "judge", "head": -2}, {"face": "up", "head": -6, "nod": -4}, {"face": "closed", "head": -8, "nod": -5}, {"face": "judge", "head": -4}]),
    "sigh": (3, False, [{"face": "judge", "breath": 12}, {"face": "closed", "breath": 6, "nod": 3}, {"face": "closed", "breath": -5, "nod": 9, "head": 3},
                        {"face": "judge", "breath": -2, "nod": 6, "head": 2}]),
    "facepalm": (3, True, _live(4, lambda t: {"face": "judge", "head": 7 + 3 * _s(t), "nod": 8})),
    "comfort": (3, True, _live(6, lambda t: {"face": "closed" if t < .5 else "rest", "head": 6 + 2 * _s(t), "sway": 6})),
    "held": (6, True, _live(6, lambda t: {"face": "wide", "a": 6 * _s(t), "tail": 16 * _s(t - .2), "head": -4 * _s(t)})),
    "surprised": (8, False, [{"face": "wide", "nod": 6}, {"face": "wide", "up": 34, "nod": -5, "tail": 16}, {"face": "wide", "up": 18, "nod": -4, "tail": -10},
                             {"face": "wide", "head": -3, "tail": 6}, {"face": "wide", "head": -4}]),
}


def sheet() -> tuple[Image.Image, dict]:
    """``(sheet, description)``: one row per animation, one column per frame, cut to what is used."""
    k = TALL / (FOOT - 50)
    size = round((W + 2 * PAD) * k), round((H + 2 * PAD) * k)
    rows = {name: [frame(**f).convert("RGBa").resize(size, Image.Resampling.LANCZOS).convert("RGBA") for f in frames] for name, (_, _, frames) in MOTION.items()}
    boxes = [f.getchannel("A").point([255 if v > 10 else 0 for v in range(256)]).getbbox() for fs in rows.values() for f in fs]
    middle = round((372 + PAD) * k)
    half = max(max(middle - b[0], b[2] - middle) for b in boxes)
    top, low = min(b[1] for b in boxes), max(b[3] for b in boxes)
    w, h = 2 * half, low - top
    out, animations = Image.new("RGBA", (w * max(map(len, rows.values())), h * len(rows))), {}
    for row, (name, frames) in enumerate(rows.items()):
        for i, f in enumerate(frames):
            out.paste(f.crop((middle - half, top, middle + half, low)), (i * w, row * h))
        animations[name] = {"row": row, "frames": len(frames), "fps": MOTION[name][0], "loop": MOTION[name][1]}
    return out, {"frame": {"w": w, "h": h}, "scale": SCALE, "feet": h, "animations": animations}
