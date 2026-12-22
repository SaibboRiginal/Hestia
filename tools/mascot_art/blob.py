"""The moss blob: one drawing (``drawings/blob.png``, made by an image model) and every frame made from it.

Nothing is drawn again: the body is bent like jelly (stretch, tilt, lean, feet lifted, the mushroom that swings late) and
only eyes and mouth are redrawn, so it is the same creature in every pose. Needs numpy and scipy (only here).
"""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

SOURCE = Path(__file__).parent / "drawings" / "blob.png"
N, PAD = 1024, 256                          # the drawing enlarged, and the room to move around it
SIDE, FOOT, MIDDLE = N + 2 * PAD, PAD + 972, PAD + 505
TALL, SCALE = 132, .62                      # px of the sheet, screen px per sheet px
INK, WHITE, MOUTH, TONGUE, GREEN = (22, 26, 20), (252, 250, 244), (120, 34, 44), (232, 120, 128), (20, 112, 62)
EYES = (((339, 495), (62, 90), 13), ((580, 500), (94, 106), 0))      # centre, half size, tilt: outline included
SKIN_AT = (462, 430)                        # a flat piece of the body between the eyes
TURN = 2 * math.pi


@lru_cache(maxsize=1)
def body() -> Image.Image:
    """The drawing without its background; the edge keeps the ink of the outline and gets its softness back."""
    a = np.array(Image.open(SOURCE).convert("RGB").resize((N, N), Image.Resampling.LANCZOS)).astype(float)
    back = np.median(np.concatenate([a[:30].reshape(-1, 3), a[-20:].reshape(-1, 3)]), 0)
    areas, _ = ndimage.label(np.abs(a - back).max(2) < 34)
    edge = set(np.unique(np.concatenate([areas[0], areas[-1], areas[:, 0], areas[:, -1]]))) - {0}
    out = np.isin(areas, list(edge))
    alpha, light = np.where(out, 0.0, 1.0), a.mean(2)
    ring = ndimage.binary_dilation(out, iterations=4) & ~out
    alpha[ring] = np.clip((back.mean() - light[ring]) / (back.mean() - 60), 0, 1)
    pieces, _ = ndimage.label(alpha > .3)
    alpha *= ndimage.binary_dilation(pieces == np.argmax(np.bincount(pieces.ravel())[1:]) + 1, iterations=2)
    a[ring & (alpha < .97)] = INK
    return Image.fromarray(np.dstack([a, alpha * 255]).astype("uint8"))


def _curve(cx: float, cy: float, w: float, h: float, n: int = 24) -> list[tuple[float, float]]:
    return [(cx + w * (t / n * 2 - 1), cy + h * (1 - (t / n * 2 - 1) ** 2)) for t in range(n + 1)]


def _stroke(d: ImageDraw.ImageDraw, points: list, width: int) -> None:
    d.line(points, fill=INK, width=width, joint="curve")
    for x, y in (points[0], points[-1]):
        d.ellipse((x - width / 2, y - width / 2, x + width / 2, y + width / 2), fill=INK)


def _oval(d: ImageDraw.ImageDraw, cx: float, cy: float, rx: float, ry: float, tilt: float, fill: tuple) -> None:
    c, s = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
    around = [(rx * math.cos(u), ry * math.sin(u)) for u in (i * math.pi / 48 for i in range(96))]
    d.polygon([(cx + x * c - y * s, cy + x * s + y * c) for x, y in around], fill=fill)


@lru_cache(maxsize=None)
def face(eyes: str, mouth: str) -> Image.Image:
    im = body().copy()
    d, skin = ImageDraw.Draw(im), body().getpixel(SKIN_AT)[:3]
    for (cx, cy), (rx, ry), tilt in EYES if eyes != "open" else ():
        if eyes in ("closed", "happy"):
            _oval(d, cx, cy, rx + 9, ry + 11, tilt, skin)
            _stroke(d, _curve(cx, cy + 18, rx * .8, 26) if eyes == "closed" else _curve(cx, cy + 22, rx * .78, -52), 14)
            continue
        dx, dy, k = {"up": (10, -34, 1), "wide": (0, 0, .62)}[eyes]
        _oval(d, cx, cy, rx - 14, ry - 14, tilt, WHITE)
        w, h = min(rx, 60) * .62 * k + 4, ry * .62 * k
        x, y = cx + dx + (12 if cx < 400 else -8), cy + dy
        d.ellipse((x - w, y - h, x + w, y + h), fill=INK)
        d.ellipse((x - w * .62, y + h * .12, x + w * .62, y + h * .86), fill=GREEN)
        d.ellipse((x - w * .75, y - h * .7, x + w * .1, y - h * .7 + w * .85), fill=(255, 255, 255))
    if mouth != "smile":
        x, y = 420, 578
        d.rectangle((362, 562, 474, 614), fill=skin)
        if mouth == "laugh":
            lips = _curve(x, y, 40, 46)
            d.polygon(lips, fill=MOUTH)
            d.ellipse((x - 20, y + 20, x + 20, y + 50), fill=TONGUE)
            _stroke(d, lips, 9)
            _stroke(d, [lips[0], lips[-1]], 9)
        elif mouth == "oh":
            d.ellipse((x - 15, y + 2, x + 15, y + 38), fill=MOUTH, outline=INK, width=8)
        else:                                                            # asleep
            _stroke(d, _curve(x, y + 12, 18, 8), 8)
    return im


def frame(eyes: str = "open", mouth: str = "smile", sx: float = 1, sy: float = 1, a: float = 0, up: float = 0, feet: tuple = (0, 0),
          cap: float = 0, lean: float = 0, spread: float = 0, air: bool = False) -> Image.Image:
    """One frame, looking right. ``sx``/``sy`` stretch from the feet, ``a`` = degrees towards where it looks (around the middle
    with ``air``), ``up`` = off the ground, ``feet`` = lift of the front and the back one, ``cap`` = swing of the mushroom,
    ``lean`` = the top goes that way, ``spread`` = wide below and narrow above."""
    drawn = np.array(face(eyes, mouth)).astype(float)
    drawn[..., :3] *= drawn[..., 3:] / 255
    big = np.zeros((SIDE, SIDE, 4))
    big[PAD:PAD + N, PAD:PAD + N] = drawn
    # From each point of the frame back to the point of the drawing it shows.
    y, x = np.mgrid[:SIDE, :SIDE].astype(float)
    turn, cy = math.radians(-a), FOOT - (430 if air else 0)
    dx, dy = x - MIDDLE, y + up - cy
    x, y = MIDDLE + dx * math.cos(turn) + dy * math.sin(turn), cy - dx * math.sin(turn) + dy * math.cos(turn)
    high = np.clip((FOOT - y) / sy / 880, 0, 1.4)
    x, y = MIDDLE + (x - MIDDLE) / (sx * (1 + spread * (.5 - high))) + lean * high ** 1.6, FOOT + (y - FOOT) / sy
    x += cap / (1 + np.exp((y - (PAD + 262)) / 9)) * ((PAD + 300 - y) / 230).clip(0, 1.3)
    for lift, at, wide in zip(feet, (300, 540), (95, 120)):
        if lift:
            y += lift * np.exp(-((x - PAD - at) / wide) ** 2) / (1 + np.exp((PAD + 880 - y) / 18))
    out = np.stack([ndimage.map_coordinates(big[..., i], [y, x], order=1) for i in range(4)], -1)
    out[..., :3] = np.where(out[..., 3:] > 1, out[..., :3] * 255 / np.maximum(out[..., 3:], 1), 0)
    return Image.fromarray(out.clip(0, 255).astype("uint8")).transpose(Image.Transpose.FLIP_LEFT_RIGHT)


def _wave(n: int, make) -> list[dict]:
    return [make(i / n) for i in range(n)]


def _s(t: float) -> float:
    return math.sin(TURN * t)


def _breath(t: float) -> float:
    return (1 - math.cos(TURN * t)) / 2


# animation: (fps, loop, its frames). The mushroom always follows a little late.
MOTION: dict[str, tuple[float, bool, list[dict]]] = {
    "idle": (5, True, _wave(10, lambda t: {"sy": 1 - .022 * _breath(t), "sx": 1 + .018 * _breath(t), "cap": 10 * _s(t),
                                           "eyes": "closed" if .75 < t < .85 else "open"})),
    "walk": (10, True, _wave(8, lambda t: {"feet": (46 * max(0, _s(t)), 46 * max(0, -_s(t))), "a": 3.5 * _s(t), "up": 14 * abs(_s(t)),
                                           "cap": -20 * _s(t - .12), "sy": 1 + .02 * math.cos(2 * TURN * t)})),
    "run": (14, True, _wave(6, lambda t: {"up": 95 * _s(t / 2), "a": 7 - 9 * _s(t), "sx": 1 + .09 * math.cos(TURN * t), "sy": 1 - .09 * math.cos(TURN * t),
                                          "cap": 46 * _s(t - .1), "feet": (30 * _s(t / 2), 30 * _s(t / 2)), "mouth": "laugh"})),
    "jump": (6, True, [{"sy": 1.12, "sx": .93, "a": -10, "air": True, "cap": 26, "eyes": "up", "mouth": "laugh"}]),
    "fall": (6, True, [{"sy": 1.09, "sx": .95, "a": 9, "air": True, "cap": -34, "eyes": "wide", "mouth": "oh"}]),
    "land": (9, False, [{"sy": .74, "sx": 1.2, "cap": 20, "eyes": "closed", "mouth": "asleep"}, {"sy": .9, "sx": 1.07, "cap": -14}, {"sy": 1.04, "sx": .98}]),
    "sit": (3, True, _wave(8, lambda t: {"sy": .93 - .018 * _breath(t), "sx": 1.045, "spread": .06, "cap": 7 * _s(t),
                                         "eyes": "closed" if t == .75 else "open"})),
    "look": (2, True, [{"eyes": "up", "lean": -14, "cap": 10}, {"eyes": "up", "lean": -20, "cap": -6}, {"eyes": "up", "lean": -14, "cap": 4},
                       {"eyes": "closed", "lean": -14}]),
    "sleep": (3, True, _wave(10, lambda t: {"sy": .76 + .035 * _breath(t), "sx": 1.12 - .015 * _breath(t), "spread": .16, "cap": -14 - 8 * _s(t),
                                            "eyes": "closed", "mouth": "oh" if .25 < t < .65 else "asleep"})),
    "play": (10, True, _wave(10, lambda t: {"up": 120 * abs(_s(t)), "a": 11 * _s(t), "sx": 1.05 - .06 * abs(_s(t)), "sy": .95 + .07 * abs(_s(t)),
                                            "cap": 40 * _s(t - .1), "eyes": "happy", "mouth": "laugh"})),
    "groom": (7, True, _wave(6, lambda t: {"a": 3 * _s(t), "lean": 16 * _s(t), "cap": 50 * _s(t - .15), "feet": (26 * max(0, _s(t)), 0), "eyes": "closed"})),
    "happy": (10, True, _wave(8, lambda t: {"up": 80 * _s(t / 2), "sy": .94 + .1 * _s(t / 2), "sx": 1.05 - .08 * _s(t / 2), "cap": 20 * _s(t),
                                            "eyes": "happy", "mouth": "laugh"})),
    "held": (7, True, _wave(8, lambda t: {"sy": 1.13, "sx": .92, "a": 9 * _s(t), "lean": 22 * _s(t - .15), "cap": 36 * _s(t - .25), "air": True,
                                          "feet": (-14, -22), "eyes": "wide", "mouth": "oh"})),
}


def sheet() -> tuple[Image.Image, dict]:
    """``(sheet, description)``: one row per animation, one column per frame, cut to what is used."""
    k = TALL / 900
    side, foot = round(SIDE * k), round(FOOT * k)
    rows = {name: [frame(**f).convert("RGBa").resize((side, side), Image.Resampling.LANCZOS).convert("RGBA") for f in frames]
            for name, (_, _, frames) in MOTION.items()}
    boxes = [f.getchannel("A").point([255 if v > 10 else 0 for v in range(256)]).getbbox() for fs in rows.values() for f in fs]
    middle = side // 2
    half = max(max(middle - b[0], b[2] - middle) for b in boxes)
    top, low = min(b[1] for b in boxes), max(b[3] for b in boxes)
    w, h = 2 * half, low - top
    out, animations = Image.new("RGBA", (w * max(map(len, rows.values())), h * len(rows))), {}
    for row, (name, frames) in enumerate(rows.items()):
        for i, f in enumerate(frames):
            out.paste(f.crop((middle - half, top, middle + half, low)), (i * w, row * h))
        animations[name] = {"row": row, "frames": len(frames), "fps": MOTION[name][0], "loop": MOTION[name][1]}
    return out, {"frame": {"w": w, "h": h}, "scale": SCALE, "feet": min(h, foot - top), "animations": animations}
