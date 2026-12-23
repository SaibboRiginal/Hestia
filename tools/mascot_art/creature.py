"""The invented pets: one drawing each (``drawings/<name>.webp``, made by an image model) and every frame made from it.

Nothing is drawn again: the body is bent like jelly (stretch, tilt, lean, feet lifted, what it has on its head swings late)
and only eyes and mouth are redrawn, so it is the same creature in every pose. Needs numpy and scipy (only here).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

DRAWINGS = Path(__file__).parent / "drawings"
N, PAD = 1024, 256                          # the drawing enlarged, and the room to move around it
SIDE = N + 2 * PAD
TALL, SCALE = 132, round(60 / 132, 4)       # px of the sheet; on the page every pet is 60 px tall
MOUTH, TONGUE = (120, 34, 44), (232, 120, 128)
TURN = 2 * math.pi


@dataclass(frozen=True)
class Creature:
    """Where things are in the drawing, in px of a 512 px side."""
    name: str
    eyes: tuple                             # (x, y, half width, half height, tilt) of the left and the right one
    mouth: tuple                            # x, y, half width; the nose is above it and stays
    neck: float                             # above here it swings: ears, leaves, mushroom
    feet: tuple                             # x of the two feet
    ink: tuple = (40, 24, 28)               # closed eyes and lips
    looks_left: bool = True                 # the sheet looks right


CREATURES = {c.name: c for c in (
    Creature("moss", ((169, 247, 34, 48, 13), (290, 250, 49, 55, 0)), (210, 295, 27), 131, (150, 270), (22, 26, 20)),
    Creature("snow", ((171, 189, 16, 30, 0), (263, 193, 31, 34, 0)), (202, 228, 25), 95, (185, 265), (60, 10, 16)),
    Creature("drop", ((137, 158, 18, 22, 20), (296, 170, 25, 25, 0)), (189, 297, 29), 70, (150, 303), (34, 40, 84)),
    Creature("sprout", ((215, 259, 24, 30, 0), (296, 259, 24, 30, 0)), (256, 286, 25), 180, (200, 315), (62, 14, 130)),
    Creature("ember", ((140, 267, 34, 38, 15), (258, 281, 38, 40, 0)), (192, 296, 22), 135, (150, 285), (16, 16, 24)),
    Creature("fluff", ((268, 211, 31, 32, 0), (379, 199, 21, 30, -10)), (334, 250, 26), 140, (215, 345), (90, 22, 22), False),
    Creature("mochi", ((154, 272, 22, 25, 0), (268, 273, 24, 25, 0)), (208, 295, 24), 130, (165, 290), (92, 14, 18)),
    Creature("soot", ((161, 251, 26, 34, 15), (263, 259, 33, 34, 0)), (201, 294, 24), 170, (175, 290), (14, 14, 20)),
)}


@lru_cache(maxsize=None)
def body(who: Creature) -> Image.Image:
    return Image.open(DRAWINGS / f"{who.name}.webp").convert("RGBA").resize((N, N), Image.Resampling.LANCZOS)


@lru_cache(maxsize=None)
def stands(who: Creature) -> tuple[int, int, int]:
    """(middle, feet, height) of the drawing on the frame."""
    x1, y1, x2, y2 = body(who).getchannel("A").point([255 if v > 60 else 0 for v in range(256)]).getbbox()
    return PAD + sum(who.feet), PAD + y2, y2 - y1


def _curve(cx: float, cy: float, w: float, h: float, n: int = 24) -> list[tuple[float, float]]:
    return [(cx + w * (t / n * 2 - 1), cy + h * (1 - (t / n * 2 - 1) ** 2)) for t in range(n + 1)]


def _stroke(d: ImageDraw.ImageDraw, points: list, width: float, ink: tuple) -> None:
    d.line(points, fill=ink, width=round(width), joint="curve")
    for x, y in (points[0], points[-1]):
        d.ellipse((x - width / 2, y - width / 2, x + width / 2, y + width / 2), fill=ink)


def _oval(cx: float, cy: float, rx: float, ry: float, tilt: float) -> np.ndarray:
    y, x = np.mgrid[:N, :N].astype(float)
    c, s = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
    return (((x - cx) * c + (y - cy) * s) / rx) ** 2 + ((-(x - cx) * s + (y - cy) * c) / ry) ** 2


def _without(a: np.ndarray, hole: np.ndarray) -> np.ndarray:
    """The skin goes on where something was: the colours around it, spread softly over the hole."""
    ys, xs = np.where(hole)
    part = np.s_[max(0, ys.min() - 70):ys.max() + 70, max(0, xs.min() - 70):xs.max() + 70]
    piece, gap = a[part], hole[part]
    light = piece.mean(2)
    around = ndimage.binary_dilation(gap, iterations=16) & ~gap
    skip = gap | (around & (light < np.median(light[around]) - 45))        # a dark line next to it is not skin
    near = ndimage.distance_transform_edt(skip, return_distances=False, return_indices=True)
    skin = out = piece[tuple(near)]
    for blur in (24, 12, 12, 6, 6, 3):
        out = np.where(skip[..., None], np.stack([ndimage.gaussian_filter(out[..., i], blur) for i in range(3)], -1), skin)
    whole = a.copy()
    whole[part] = np.where(gap[..., None], out, piece)
    return whole


@lru_cache(maxsize=None)
def face(who: Creature, eyes: str, mouth: str) -> Image.Image:
    im = np.array(body(who)).astype(float)
    rgb, drawn = im[..., :3], im[..., :3].copy()
    spots = [tuple(2 * v for v in e[:4]) + (e[4],) for e in who.eyes]
    if eyes != "open":
        for x, y, rx, ry, tilt in spots:
            rgb = _without(rgb, _oval(x, y, rx + 3, ry + 4, tilt) < 1)
        for x, y, rx, ry, tilt in spots if eyes in ("up", "wide") else ():
            # The same eye: a little higher (it looks up) or larger (surprised).
            k, dy = (1, -.24 * ry) if eyes == "up" else (1.16, 0)
            at = np.mgrid[:N, :N].astype(float)
            at = [y + (at[0] - y - dy) / k, x + (at[1] - x) / k]
            moved = np.stack([ndimage.map_coordinates(drawn[..., i], at, order=1, mode="nearest") for i in range(3)], -1)
            soft = np.clip((1.06 - _oval(x, y + dy, (rx + 2) * k, (ry + 2) * k, tilt)) / .12, 0, 1)[..., None]
            rgb = rgb * (1 - soft) + moved * soft
    x, y, w = (2 * v for v in who.mouth)
    if mouth != "smile":
        rgb = _without(rgb, _oval(x, y, w * 1.15, 20, 0) < 1)
    out = Image.fromarray(np.dstack([rgb, im[..., 3]]).clip(0, 255).astype("uint8"))
    d, line = ImageDraw.Draw(out), max(7, w * .17)
    if eyes in ("closed", "happy"):
        for cx, cy, rx, ry, _ in spots:
            _stroke(d, _curve(cx, cy + ry * .2, rx * .85, ry * .3) if eyes == "closed" else _curve(cx, cy + ry * .25, rx * .85, -ry * .62), line * 1.35, who.ink)
    if mouth == "laugh":
        lips = _curve(x, y - 10, w * .72, w * .86)
        d.polygon(lips, fill=MOUTH)
        d.ellipse((x - w * .36, y - 10 + w * .38, x + w * .36, y - 10 + w * .82), fill=TONGUE)
        _stroke(d, lips, line * .85, who.ink)
        _stroke(d, [lips[0], lips[-1]], line * .85, who.ink)
    elif mouth == "oh":
        d.ellipse((x - w * .28, y - 8, x + w * .28, y - 8 + w * .7), fill=MOUTH, outline=who.ink, width=round(line * .8))
    elif mouth == "asleep":
        _stroke(d, _curve(x, y, w * .36, w * .15), line * .8, who.ink)
    return out


def frame(who: Creature, eyes: str = "open", mouth: str = "smile", sx: float = 1, sy: float = 1, a: float = 0, up: float = 0, feet: tuple = (0, 0),
          cap: float = 0, lean: float = 0, spread: float = 0, air: bool = False) -> Image.Image:
    """One frame, looking right. ``sx``/``sy`` stretch from the feet, ``a`` = degrees towards where it looks (around the middle
    with ``air``), ``up`` = off the ground, ``feet`` = lift of the front and the back one, ``cap`` = swing of what is on the head,
    ``lean`` = the top goes that way, ``spread`` = wide below and narrow above."""
    middle, foot, tall = stands(who)
    drawn = face(who, eyes, mouth)
    if not who.looks_left:                                               # everything below thinks of one that looks left
        drawn, middle = drawn.transpose(Image.Transpose.FLIP_LEFT_RIGHT), SIDE - middle
    at_feet = [2 * f if who.looks_left else N - 2 * f for f in sorted(who.feet, reverse=not who.looks_left)]
    drawn = np.array(drawn).astype(float)
    drawn[..., :3] *= drawn[..., 3:] / 255
    big = np.zeros((SIDE, SIDE, 4))
    big[PAD:PAD + N, PAD:PAD + N] = drawn
    # From each point of the frame back to the point of the drawing it shows.
    y, x = np.mgrid[:SIDE, :SIDE].astype(float)
    turn, cy = math.radians(-a), foot - (tall * .48 if air else 0)
    dx, dy = x - middle, y + up - cy
    x, y = middle + dx * math.cos(turn) + dy * math.sin(turn), cy - dx * math.sin(turn) + dy * math.cos(turn)
    high = np.clip((foot - y) / sy / tall, 0, 1.4)
    x, y = middle + (x - middle) / (sx * (1 + spread * (.5 - high))) + lean * high ** 1.6, foot + (y - foot) / sy
    neck = PAD + 2 * who.neck
    x += cap * np.clip((neck + 20 - y) / 200, 0, 1.2) ** 1.3 * 1.3
    for lift, at in zip(feet, at_feet):
        if lift:
            y += lift * np.exp(-((x - PAD - at) / 105) ** 2) / (1 + np.exp((foot - 92 - y) / 18))
    out = np.stack([ndimage.map_coordinates(big[..., i], [y, x], order=1) for i in range(4)], -1)
    out[..., :3] = np.where(out[..., 3:] > 1, out[..., :3] * 255 / np.maximum(out[..., 3:], 1), 0)
    im = Image.fromarray(out.clip(0, 255).astype("uint8"))
    # Feet in the middle of the frame, at the same height for all.
    im = im.transform(im.size, Image.Transform.AFFINE, (1, 0, middle - SIDE / 2, 0, 1, foot - FOOT))
    return im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)


FOOT = PAD + 972


def _wave(n: int, make) -> list[dict]:
    return [make(i / n) for i in range(n)]


def _s(t: float) -> float:
    return math.sin(TURN * t)


def _breath(t: float) -> float:
    return (1 - math.cos(TURN * t)) / 2


# animation: (fps, loop, its frames). What is on the head always follows a little late.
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
    "surprised": (9, False, [{"sy": .86, "sx": 1.09, "eyes": "wide", "mouth": "oh"}, {"sy": 1.12, "sx": .93, "up": 70, "cap": 40, "eyes": "wide", "mouth": "oh"},
                             {"sy": 1.06, "sx": .96, "up": 40, "cap": -30, "eyes": "wide", "mouth": "oh"}, {"cap": 16, "eyes": "wide", "mouth": "oh"},
                             {"cap": -8, "eyes": "wide", "mouth": "oh"}]),
    "dizzy": (8, True, _wave(8, lambda t: {"a": 10 * _s(t), "lean": 34 * _s(t - .12), "cap": 60 * _s(t - .25), "sy": .95, "eyes": "closed", "mouth": "oh"})),
    "sulk": (3, True, _wave(6, lambda t: {"sy": .86 + .02 * _breath(t), "sx": 1.07, "spread": .08, "lean": -10, "cap": -26 + 4 * _s(t), "eyes": "closed", "mouth": "asleep"})),
}


def sheet(who: Creature) -> tuple[Image.Image, dict]:
    """``(sheet, description)``: one row per animation, one column per frame, cut to what is used."""
    k = TALL / stands(who)[2]
    side, foot = round(SIDE * k), round(FOOT * k)
    rows = {name: [frame(who, **f).convert("RGBa").resize((side, side), Image.Resampling.LANCZOS).convert("RGBA") for f in frames]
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
