"""From a few drawings to a character that moves (docs/work/2026-12-22-mascot-game §3.4).

A drawing (made by the image module or by the owner) is cut out of its flat background, brought to one size and made
into a sprite sheet with every animation. A pose drawn as several pictures (or an animated GIF) plays them as they are;
one picture gets the motion here: breathing, steps, hops, tilts. Two styles: ``pixel`` = few colours, hard edges and a
dark outline, like the ready-made characters; ``drawn`` = the drawing as it is, only smaller.
"""
from __future__ import annotations

import io
import math
from typing import Callable

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageSequence, ImageStat

STYLES = ("pixel", "drawn")
KEEP = 640                  # px, long side of a cut-out drawing kept in the archive
WORK = 384                  # px, long side the background is searched at
MAX_FRAMES = 12             # pictures of one pose
TALL = {"pixel": {"pet": 34, "assistant": 56}, "drawn": {"pet": 104, "assistant": 176}}     # px of the still pose
PAGE = {"pet": 60, "assistant": 116}                    # px of the still pose on the page: every character of a role is as tall
COLOURS = 28


class Unreadable(ValueError):
    """Not a picture, or nothing left of it without the background."""


# ── one drawing ───────────────────────────────────────────────────────────────
def frames_of(data: bytes) -> list[Image.Image]:
    """The pictures of a file: one, or the frames of an animated GIF/WebP (evenly chosen, at most ``MAX_FRAMES``)."""
    try:
        im = Image.open(io.BytesIO(data))
        if im.width * im.height > 40_000_000:
            raise Unreadable("too large")
        n = getattr(im, "n_frames", 1)
        take = {round(i * n / min(n, MAX_FRAMES)) for i in range(min(n, MAX_FRAMES))}
        return [f.convert("RGBA") for i, f in enumerate(ImageSequence.Iterator(im)) if i in take]
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise Unreadable(str(exc)) from exc


def _border(im: Image.Image) -> Image.Image:
    """The pixels of the edge, in one row."""
    w, h = im.size
    out = Image.new(im.mode, (2 * (w + h), 1))
    out.paste(im.crop((0, 0, w, 1)), (0, 0))
    out.paste(im.crop((0, h - 1, w, h)), (w, 0))
    for x, at in ((0, 2 * w), (w - 1, 2 * w + h)):
        out.paste(im.crop((x, 0, x + 1, h)).transpose(Image.Transpose.ROTATE_90), (at, 0))
    return out


def _background(im: Image.Image) -> Image.Image:
    """255 where a pixel looks like the background of the edges (a mask ``L``)."""
    edge = _border(im)
    colour = tuple(int(v) for v in ImageStat.Stat(edge).median)
    top, low = max(colour), min(colour)
    if top - low > 90:                                    # a strong flat colour: by hue, so shades and shadows go too
        hue, sat, val = im.convert("HSV").split()
        h0 = Image.new("RGB", (1, 1), colour).convert("HSV").getpixel((0, 0))[0]
        near = hue.point([255 if min((h - h0) % 256, (h0 - h) % 256) < 17 else 0 for h in range(256)])
        return ImageChops.multiply(near, ImageChops.multiply(sat.point([255 if s > 95 else 0 for s in range(256)]),
                                                             val.point([255 if v > 45 else 0 for v in range(256)])))
    spread = sum(ImageStat.Stat(edge).stddev) / 3
    limit = min(46, max(18, int(14 + spread * 2)))
    near = _far(im, Image.new("RGB", im.size, colour)).point([255 if d < limit else 0 for d in range(256)])
    if spread > 8:
        # A shaded background: every row compared with its own two ends, where they are alike.
        w, h = im.size
        ends = Image.new("RGB", (2, h))
        ends.paste(im.crop((0, 0, 4, h)).resize((1, h), Image.Resampling.BOX), (0, 0))
        ends.paste(im.crop((w - 4, 0, w, h)).resize((1, h), Image.Resampling.BOX), (1, 0))
        px = ends.load()
        alike = Image.new("L", (1, h))
        alike.putdata([255 if max(abs(a - b) for a, b in zip(px[0, y], px[1, y])) < 40 else 0 for y in range(h)])
        rows = _far(im, ends.resize((w, h), Image.Resampling.BILINEAR)).point([255 if d < 20 else 0 for d in range(256)])
        near = ImageChops.lighter(near, ImageChops.multiply(rows, alike.resize((w, h), Image.Resampling.NEAREST)))
    return near


def _far(a: Image.Image, b: Image.Image) -> Image.Image:
    """How far two pictures are, pixel by pixel: the channel that differs most."""
    r, g, b_ = ImageChops.difference(a, b).split()
    return ImageChops.lighter(ImageChops.lighter(r, g), b_)


def _pieces(mask: Image.Image, keep: float = .04, least: int = 0) -> Image.Image:
    """Only the large pieces of a mask: specks and leftovers of the background go. With ``keep`` also what lies flat under
    the largest one without touching it: the ground of who floats."""
    w, h = mask.size
    px, seen, out, found = mask.load(), bytearray(w * h), Image.new("L", mask.size, 0), []
    for y0 in range(h):
        for x0 in range(w):
            if seen[y0 * w + x0] or not px[x0, y0]:
                continue
            seen[y0 * w + x0] = 1
            todo, piece = [(x0, y0)], []
            while todo:
                x, y = todo.pop()
                piece.append((x, y))
                for a, b in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= a < w and 0 <= b < h and not seen[b * w + a] and px[a, b]:
                        seen[b * w + a] = 1
                        todo.append((a, b))
            found.append(piece)
    main = max(found, key=len, default=[])
    foot = max((y for _, y in main), default=0)
    d = ImageDraw.Draw(out)
    for p in found:
        if len(p) < max(least, len(main) * keep):
            continue
        xs, ys = [x for x, _ in p], [y for _, y in p]
        if keep and min(ys) > foot - 3 and max(xs) - min(xs) > 2.5 * (max(ys) - min(ys)):
            continue
        d.point(p, 255)
    return out


def _no_shadow(im: Image.Image, body: Image.Image, back: tuple[int, ...], shoes: bool = False) -> Image.Image:
    """Without the shadow on the ground: a flat, dark, even patch that sticks out at the feet. With ``shoes`` (dark ones look
    the same) they stay, and what is dark beside the legs goes."""
    box = body.getbbox()
    if not box:
        return body
    band = max(4, round((box[3] - box[1] + box[2] - box[0]) * .11))
    top, whole, body, px = box[3] - band, body, body.copy(), im.load()
    for side in (min, max, min, max):
        m = body.load()
        row = [(x, y) for y in range(top, box[3]) for x in range(box[0], box[2]) if m[x, y]]
        if not row:
            break
        x0, y0 = side(row)
        # The colour a little inside: the very edge is mixed with the background, and a long shadow fades out.
        inside = [min(box[2] - 1, max(box[0], x0 + (k if side is min else -k))) for k in range(3, max(4, (box[2] - box[0]) // 6))]
        x0 = next((x for x in inside if m[x, y0] and sum(px[x, y0]) <= sum(back) - 45), None)
        if x0 is None:
            continue
        c = px[x0, y0]
        seen, todo = {(x0, y0)}, [(x0, y0)]
        while todo:
            x, y = todo.pop()
            for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if q not in seen and box[0] <= q[0] < box[2] and top <= q[1] < box[3] and m[q] and max(abs(a - b) for a, b in zip(px[q], c)) < 26:
                    seen.add(q)
                    todo.append(q)
        xs, ys = [q[0] for q in seen], [q[1] for q in seen]
        wide, high = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        if min(ys) <= top or wide < high * 1.8 or len(seen) < 12:             # goes on above: it is the body
            continue
        without = body.copy()
        ImageDraw.Draw(without).point(list(seen), 0)
        # The soft rim of the patch, too thin to be a paw.
        without = without.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
        if shoes and (without.getbbox() or box)[3] < box[3] - band // 5:       # they were the shoes, not a shadow
            body = whole.copy()
            break
        body = without
    if shoes:
        legs = body.crop((box[0], max(box[1], top - band // 2), box[2], top)).getbbox() or (0, 0, box[2] - box[0], 0)
        left, right, m = box[0] + legs[0] - band // 7, box[0] + legs[2] + band // 7, body.load()
        ImageDraw.Draw(body).point([(x, y) for y in range(top, box[3]) for x in (*range(box[0], max(box[0], left)), *range(right, box[2]))
                                    if m[x, y] and sum(px[x, y]) < sum(back)], 0)
    return body


def _mask(im: Image.Image, shoes: bool = False) -> Image.Image:
    """The character of a drawing: its own transparency if it has one, else all but the background around it."""
    alpha = im.getchannel("A")
    if alpha.histogram()[0] > im.width * im.height * .03:
        return alpha
    small = im.convert("RGB")
    small.thumbnail((WORK, WORK), Image.Resampling.BOX)
    small = small.filter(ImageFilter.MedianFilter(3))
    back = _background(small)
    around = Image.new("L", (small.width + 2, small.height + 2), 255)       # a frame of background: one fill reaches all the edges
    around.paste(back, (1, 1))
    ImageDraw.floodfill(around, (0, 0), 128)
    around = around.crop((1, 1, small.width + 1, small.height + 1))
    if ImageStat.Stat(_border(around).point([0 if v == 128 else 1 for v in range(256)])).mean[0] > .45:
        raise Unreadable("no background")                                   # a photo: what is behind is not flat
    colour = ImageStat.Stat(_border(small)).median
    strong = max(colour) - min(colour) > 90               # a strong colour is background also between arms and legs
    body = around.point([0 if v == 128 or (strong and v == 255) else 255 for v in range(256)])
    tinted = max(colour) - min(colour) > 12
    if not strong and (tinted or 40 < sum(colour) / 3 < 170):
        # A quiet colour: only what is really that one (on white a white belly stays).
        same = _far(small, Image.new("RGB", small.size, tuple(int(v) for v in colour))).point([255 if d < (15 if tinted else 9) else 0 for d in range(256)])
        body = ImageChops.subtract(body, _pieces(same.filter(ImageFilter.MinFilter(3)), 0, 25).filter(ImageFilter.MaxFilter(5)))
    body = _pieces(_no_shadow(small, _pieces(body), colour, shoes)).filter(ImageFilter.MinFilter(3))                   # the edge carries the background's tint
    return body.resize(im.size, Image.Resampling.BILINEAR).point([0 if v < 90 else min(255, int((v - 90) * 2.2)) for v in range(256)])


def cut_out(pictures: list[Image.Image], mirror: bool = False, shoes: bool = False) -> list[Image.Image]:
    """The character alone, the pictures of one pose cropped together so that their motion stays."""
    out = []
    for im in pictures:
        im = im.convert("RGBA")
        im.thumbnail((KEEP * 2, KEEP * 2), Image.Resampling.LANCZOS)
        im.putalpha(_mask(im, shoes))
        out.append(im)
    boxes = [b for b in (im.getchannel("A").point([0 if v < 40 else 255 for v in range(256)]).getbbox() for im in out) if b]
    if not boxes:
        raise Unreadable("empty")
    box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    w, h = box[2] - box[0], box[3] - box[1]
    if w < 8 or h < 8:
        raise Unreadable("empty")
    done = []
    for im in out:
        im = im.crop(box)
        im.thumbnail((KEEP, KEEP), Image.Resampling.LANCZOS)
        done.append(im.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if mirror else im)
    return done


def same_colours(im: Image.Image, like: Image.Image, share: float = .6) -> Image.Image:
    """A model never uses the same colours twice: bring those of a pose near the ones of the still pose."""
    a, b = (ImageStat.Stat(x.convert("RGB"), x.getchannel("A").point([255 if v > 128 else 0 for v in range(256)])) for x in (im, like))
    r, g, b_, alpha = im.split()
    out = []
    for i, band in enumerate((r, g, b_)):
        k = 1 + (min(1.35, max(.75, (b.stddev[i] + 1) / (a.stddev[i] + 1))) - 1) * share
        to = a.mean[i] + (b.mean[i] - a.mean[i]) * share
        out.append(band.point([min(255, max(0, round((v - a.mean[i]) * k + to))) for v in range(256)]))
    return Image.merge("RGBA", (*out, alpha))


def png(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def sticker(im: Image.Image, soft: bool) -> bytes:
    """A character as a chat sticker: WebP, long side 512 px, a white line around so that it reads on any background."""
    im = im.crop(im.getchannel("A").point([0 if v < 40 else 255 for v in range(256)]).getbbox())
    edge = max(1, round(max(im.size) / 60))
    if soft:
        k = (512 - 16) / max(im.size)
        im, edge = _resize(im, round(im.width * k), round(im.height * k)), 7
    out = Image.new("RGBA", (im.width + 2 * edge, im.height + 2 * edge))
    out.paste(im, (edge, edge))
    line = Image.new("RGBA", out.size, (255, 255, 255, 255))
    line.putalpha(out.getchannel("A").filter(ImageFilter.MaxFilter(2 * edge + 1)))
    line.alpha_composite(out)
    k = 512 / max(line.size)
    line = line.resize((max(1, round(line.width * k)), max(1, round(line.height * k))),
                       Image.Resampling.LANCZOS if soft else Image.Resampling.NEAREST)
    buf = io.BytesIO()
    line.save(buf, "WEBP", quality=88, method=4)
    return buf.getvalue()


# ── the motion of one drawing ─────────────────────────────────────────────────
# A step: a = degrees (+ = nose down for who looks right), x/y = shift and sx/sy = stretch as shares of the height,
# b = how much the upper body sinks (breath). Around the feet, or the middle with ``mid``.
Step = dict
TURN = 2 * math.pi


def _wave(n: int, make: Callable[[float], Step]) -> list[Step]:
    return [make(i / n) for i in range(n)]


def _breath(n: int, deep: float = .025, **more) -> list[Step]:
    return _wave(n, lambda t: {"b": deep * (1 - math.cos(TURN * t)) / 2, **more})


def _hop(n: int, high: float, lean: float = 0) -> list[Step]:
    return _wave(n, lambda t: {"y": -high * abs(math.sin(math.pi * t)), "a": lean * math.sin(TURN * t),
                               "sy": 1 + .06 * (abs(math.sin(math.pi * t)) - .5), "sx": 1 - .05 * (abs(math.sin(math.pi * t)) - .5)})


def _float(n: int, high: float = .012, **more) -> list[Step]:
    return _wave(n, lambda t: {"y": -high * (1 + math.sin(TURN * t)), "b": .012 * (1 - math.cos(TURN * t)) / 2, **more})


def _swing(n: int, wide: float, **more) -> list[Step]:
    return _wave(n, lambda t: {"a": wide * math.sin(TURN * t), "mid": 1, **more})


# animation: (poses it can be made from, best first; its steps; fps; loop). Only poses that were drawn are used.
MOTION: dict[str, dict[str, tuple[tuple[str, ...], list[Step], float, bool]]] = {
    "pet": {
        "idle": (("idle",), _breath(6), 4, True),
        "walk": (("walk", "run", "idle"), _wave(6, lambda t: {"y": -.035 * abs(math.sin(TURN * t)), "a": 3.5 * math.sin(TURN * t)}), 10, True),
        "run": (("run", "walk", "idle"), _wave(4, lambda t: {"y": -.12 * abs(math.sin(math.pi * t)), "a": 9 * math.sin(TURN * t), "mid": 1,
                                                             "sx": 1 + .07 * math.sin(math.pi * t)}), 14, True),
        "jump": (("jump", "run", "idle"), [{"a": -16, "mid": 1, "sy": 1.05, "sx": .97}], 6, True),
        "fall": (("fall", "jump", "run", "idle"), [{"a": 13, "mid": 1, "sy": 1.03}], 6, True),
        "land": (("land", "sit", "idle"), [{"sy": .78, "sx": 1.14}, {"sy": .92, "sx": 1.05}], 8, False),
        "sit": (("sit", "idle"), _breath(6, .02), 3, True),
        "look": (("look", "sit", "idle"), [{"a": -3}, {"a": 3}], 1.5, True),
        "sleep": (("sleep", "sit", "idle"), _wave(6, lambda t: {"sy": 1 - .03 * (1 - math.cos(TURN * t)) / 2}), 2, True),
        "play": (("play", "happy", "jump", "idle"), _hop(6, .16, 10), 9, True),
        "groom": (("groom", "sit", "idle"), _wave(4, lambda t: {"a": 5 + 4 * math.sin(TURN * t)}), 6, True),
        "happy": (("happy", "play", "idle"), _hop(6, .13), 9, True),
        "held": (("held", "jump", "idle"), _swing(6, 9), 6, True),
        "surprised": (("surprised", "look", "sit", "idle"), [{"sy": .9, "sx": 1.06}, {"y": -.09, "sy": 1.07}, {"y": -.04, "sy": 1.03}, {}], 9, False),
        "dizzy": (("dizzy", "held", "idle"), _swing(6, 10), 8, True),
        "sulk": (("sulk", "sit", "idle"), _breath(4, .02), 2, True),
    },
    "assistant": {
        "idle": (("idle",), _float(8), 5, True),
        "look": (("look", "idle"), _float(4, a=2.5), 3, True),
        "fly": (("fly", "idle"), _float(4, .02, a=8, mid=1), 6, True),
        "think": (("think", "idle"), _wave(6, lambda t: {"a": 2 * math.sin(TURN * t), "y": -.01 * (1 + math.cos(TURN * t))}), 3, True),
        "talk": (("talk", "idle"), _wave(4, lambda t: {"y": -.02 * abs(math.sin(TURN * t)), "a": 1.6 * math.sin(TURN * t)}), 7, True),
        "listen": (("listen", "idle"), _float(4, a=-4), 3, True),
        "sleep": (("sleep", "idle"), _float(6, .008, a=6), 2, True),
        "happy": (("happy", "idle"), _hop(6, .06), 9, True),
        "wave": (("wave", "happy", "idle"), _wave(4, lambda t: {"a": 5 * math.sin(TURN * t)}), 7, True),
        "point": (("point", "talk", "idle"), _float(4, a=4), 4, True),
        "judge": (("judge", "think", "idle"), _float(4, .006, a=-3), 3, True),
        "eyeroll": (("eyeroll", "judge", "think", "idle"), [{"a": -2}, {"a": -5, "y": -.01}, {"a": -5, "y": -.015}, {"a": -2}], 4, False),
        "sigh": (("sigh", "judge", "idle"), [{"sy": 1.02}, {"sy": .97}, {"sy": .94}, {"sy": .96}], 3, False),
        "facepalm": (("facepalm", "judge", "idle"), [{"a": 5}, {"a": 7}], 3, True),
        "comfort": (("comfort", "happy", "idle"), _float(4, .01, a=5), 3, True),
        "held": (("held", "happy", "idle"), _swing(6, 7), 6, True),
        "surprised": (("surprised", "held", "idle"), [{"sy": .98}, {"y": -.04, "sy": 1.02}, {"y": -.02}, {}], 8, False),
    },
}
# Who sleeps or sits without a drawing of it: at least it is lower.
LOWER = {("sleep", "idle"): .62, ("sleep", "sit"): .8, ("sit", "idle"): .84}


def _solid(im: Image.Image) -> int:
    """How many pixels the body has: poses of any shape are brought to the same bulk."""
    return max(1, sum(im.getchannel("A").histogram()[128:]))


def _resize(im: Image.Image, w: int, h: int) -> Image.Image:
    """With the colours weighted by the transparency: no halo of the background."""
    return im.convert("RGBa").resize((max(1, w), max(1, h)), Image.Resampling.BOX if w < im.width else Image.Resampling.BICUBIC).convert("RGBA")


def _place(im: Image.Image, step: Step, tall: float, side: int, foot: int) -> Image.Image:
    """One frame on a square canvas, the feet's middle at ``(side/2, foot)``."""
    a = math.radians(step.get("a", 0))
    sx, sy = step.get("sx", 1), step.get("sy", 1)
    cx, cy = side / 2 + step.get("x", 0) * tall, foot + step.get("y", 0) * tall
    px, py = im.width / 2, im.height / 2 if step.get("mid") else im.height
    if step.get("mid"):
        cy -= im.height / 2
    # From a point of the canvas to the drawing: turn back, then undo the stretch.
    cos, sin = math.cos(a), math.sin(a)
    k = (cos / sx, sin / sx, px - (cos * cx + sin * cy) / sx, -sin / sy, cos / sy, py - (cos * cy - sin * cx) / sy)
    return im.convert("RGBa").transform((side, side), Image.Transform.AFFINE, k, Image.Resampling.BILINEAR).convert("RGBA")


def _sink(im: Image.Image, foot: int, tall: float, share: float) -> Image.Image:
    """Breath in whole pixels: the upper body goes down over the lower one."""
    n = round(share * tall)
    if n < 1:
        return im
    waist = round(foot - tall * .32)
    out = im.copy()
    out.paste(Image.new("RGBA", (im.width, waist)), (0, 0))
    upper = im.crop((0, 0, im.width, waist))
    out.paste(upper, (0, n), upper)
    return out


def _few_colours(frames: list[Image.Image]) -> list[Image.Image]:
    """One palette for the whole character, hard edges, a dark outline."""
    w, h = frames[0].size
    strip = Image.new("RGB", (w * len(frames), h))
    fill = ImageStat.Stat(frames[0].convert("RGB"), frames[0].getchannel("A")).median
    strip.paste(tuple(int(v) for v in fill), (0, 0, *strip.size))
    masks = [f.getchannel("A").point([255 if v > 120 else 0 for v in range(256)]) for f in frames]
    for i, f in enumerate(frames):
        strip.paste(f.convert("RGB"), (i * w, 0), masks[i])
    strip = ImageEnhance.Contrast(ImageEnhance.Color(strip).enhance(1.12)).enhance(1.08)
    few = strip.quantize(COLOURS, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert("RGB")
    ink = tuple(int(v * .32) for v in fill)
    out = []
    for i, mask in enumerate(masks):
        im = few.crop((i * w, 0, (i + 1) * w, h)).convert("RGBA")
        im.putalpha(mask)
        around = mask
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            around = ImageChops.lighter(around, ImageChops.offset(mask, dx, dy))
        line = Image.new("RGBA", (w, h), (*ink, 255))
        line.putalpha(around)
        line.paste(im, (0, 0), mask)
        out.append(line)
    return out


def sheet(role: str, style: str, poses: dict[str, list[Image.Image]]) -> tuple[Image.Image, dict]:
    """``(sheet, description)`` from cut-out drawings; ``poses`` has at least ``idle``."""
    tall, fine = TALL[style][role], 3 if style == "pixel" else 1
    big = tall * fine
    bulk = _solid(poses["idle"][0]) * (big / poses["idle"][0].height) ** 2
    ready: dict[str, list[Image.Image]] = {}
    for name, pictures in poses.items():
        k = math.sqrt(bulk / _solid(pictures[0]))
        k = min(k, 1.25 * big / pictures[0].height, 1.9 * big / pictures[0].width)
        ready[name] = [_resize(p, round(p.width * k), round(p.height * k)) for p in pictures]
    side, foot = big * 4, big * 3
    rows: list[tuple[str, list[Image.Image], float, bool]] = []
    for name, (sources, steps, fps, loop) in MOTION[role].items():
        pose = next(p for p in sources if p in ready)
        pictures, lower = ready[pose], LOWER.get((name, pose), 1)
        own = len(pictures) > 1 and pose == name
        frames = []
        for i, step in enumerate([{}] * len(pictures) if own else steps):
            im = pictures[i % len(pictures)]
            step = {**step, "sy": step.get("sy", 1) * lower, "sx": step.get("sx", 1) * (1 + (1 - lower) * .3)}
            f = _place(im, step, im.height, side, foot)
            f = _resize(f, side // fine, side // fine) if fine > 1 else f
            frames.append(_sink(f, foot // fine, im.height * lower / fine, step.get("b", 0)))
        rows.append((name, frames, min(12.0, max(4.0, len(pictures) * 1.5)) if own else fps, loop))
    flat = [f for _, fs, _, _ in rows for f in fs]
    if style == "pixel":
        flat = _few_colours(flat)
    box = None
    for f in flat:
        b = f.getchannel("A").point([0 if v < 12 else 255 for v in range(256)]).getbbox()
        box = b if not box else box if not b else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
    middle, base = side // fine // 2, foot // fine
    half = max(middle - box[0], box[2] - middle)
    top, low = box[1], max(box[3], base + 1)
    w, h = half * 2, low - top
    out = Image.new("RGBA", (w * max(len(fs) for _, fs, _, _ in rows), h * len(rows)))
    animations, at = {}, 0
    for row, (name, fs, fps, loop) in enumerate(rows):
        for i in range(len(fs)):
            out.paste(flat[at].crop((middle - half, top, middle + half, low)), (i * w, row * h))
            at += 1
        animations[name] = {"row": row, "frames": len(fs), "fps": fps, "loop": loop}
    # The outline is drawn under the feet too: they stand on it.
    feet = h if role == "assistant" else min(h, base - top + (1 if style == "pixel" else 0))
    return out, {"frame": {"w": w, "h": h}, "scale": 2.0 if style == "pixel" else round(PAGE[role] / TALL[style][role], 4), "feet": feet, "animations": animations}
