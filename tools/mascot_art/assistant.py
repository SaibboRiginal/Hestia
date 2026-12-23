"""The built-in assistant: a small spirit of the hearth with a flame in the hair. She (or he) floats, so there are no
feet: the robe ends in a wisp. Drawn pixel by pixel on a 48x60 grid, three quarters to the right."""
from __future__ import annotations

import math

from .canvas import Canvas

W, H = 48, 60
HA, HD, HL, HT = "#7a4fc0", "#573391", "#9d78dd", "#f08fb8"      # hair: base, shade, light, tips
SK, SS, BL = "#ffdcc4", "#eeb79c", "#f79a9a"
RO, RD, RL, SA, SD = "#f7f1ff", "#cbbbe8", "#ffffff", "#ff9d4d", "#d9742b"
EY, EI, WH, MO = "#2f1c45", "#8a4fd0", "#ffffff", "#b8465c"
F1, F2, F3 = "#ff7a3d", "#ffb547", "#fff0a8"
LINE = "#2c1b42"
CX = 24


def _flame(c: Canvas, x: float, y: float, t: int, size: float = 1.0) -> None:
    sway = (0, 1, 0, -1)[t % 4]
    h = (8, 9, 7, 9)[t % 4] * size
    c.disc(x, y, 3 * size, F1)
    c.poly([(x - 3 * size, y), (x + sway, y - h), (x + 3 * size, y)], F1)
    c.disc(x, y, 1.9 * size, F2)
    c.poly([(x - 1.6 * size, y), (x + sway * .5, y - h * .6), (x + 1.6 * size, y)], F2)
    c.disc(x, y + .6, 1 * size, F3)


def _back_hair(c: Canvas, y: float, t: int, long: bool) -> None:
    if not long:
        c.ellipse(CX - 1, y + 1, 11, 10.5, HD)
        c.poly([(CX - 11, y + 4), (CX - 10, y + 12), (CX - 5, y + 9)], HD)
        return
    sway = (0, .6, 1, .6)[t % 4]
    c.ellipse(CX - 1, y + 1, 11.5, 11, HD)
    for i in range(24):                                  # one long mass that narrows and curls away
        k = i / 23
        x = CX - 5 - 7 * k * k - sway * 2 * k + 1.5 * math.sin(k * 5)
        c.ellipse(x, y + 6 + i, 6.4 - 4.6 * k, 2, HT if k > .86 else (HA if k > .62 else HD))
        if .15 < k < .8:
            c.px(x - 2, y + 6 + i, HA)
    for i in range(12):                                  # a lock in front, on the right
        k = i / 11
        c.disc(CX + 9 + math.sin(k * 3 + sway) * 1.2, y + 5 + i, 1.8 - k, HT if k > .8 else HA)


def _robe(c: Canvas, y: float, t: int, lean: float = 0) -> None:
    """The robe: narrow shoulders, a soft bell, then a tail of flame that curls away."""
    sway = (0, .8, 0, -.8)[t % 4]
    n = 29
    for i in range(n):
        k = i / (n - 1)
        bell = 4.4 + 3.6 * math.sin(min(1, k * 2.2) * math.pi / 2)
        w = bell if k < .5 else max(.5, bell * (1 - ((k - .5) / .5) ** .85))
        q = max(0, k - .45)
        x = CX + .5 - lean * k * 7 - (9 + 5 * sway) * q * q * 2.2 + 3.4 * math.sin(q * 5.2)
        left, right = round(x - w), round(x + w)
        for px in range(left, right + 1):
            u = (px - left) / max(1, right - left)
            edge = k + .05 * math.sin(px * 1.7 + t * 1.6)          # wavy bands: cloth turns into fire
            col = RO if u > .34 else RD
            if edge > .62:
                col = "#ffd3e4" if u > .34 else "#eeb0d0"
            if edge > .72:
                col = F1 if u < .3 or u > .86 else F2
            if edge > .84:
                col = F2 if u < .35 else F3
            c.px(px, y + i, col)
        if .3 < k < .62 and w > 4:
            c.px(x + w * .35, y + i, RD)
    c.rect(CX - 5, round(y + 7), 12, 3, SA); c.rect(CX - 5, round(y + 9), 12, 1, SD)
    c.rect(CX - 4, round(y + 9), 2, 5, SA); c.rect(CX - 2, round(y + 9), 2, 3, SD)
    c.poly([(CX - 3, y), (CX + 1, y + 5), (CX + 4, y)], SK)
    for i in range(5):
        c.px(CX - 3 + i, y + i, SA); c.px(CX + 5 - i, y + i, SA)


def _arm(c: Canvas, shoulder, elbow, hand, front: bool = True) -> None:
    """A wide sleeve with its own edge, so it reads on the robe."""
    col, edge = (RO, "#9a83c4") if front else (RD, "#8a72b8")
    dx, dy = hand[0] - elbow[0], hand[1] - elbow[1]
    n = math.hypot(dx, dy) or 1
    ux, uy = dx / n, dy / n
    for r, k in ((1, edge), (0, col)):
        c.limb(*shoulder, *elbow, 1.6 + r, k)
        c.limb(*elbow, hand[0] - ux, hand[1] - uy, 2 + r, k)
    c.limb(hand[0] - ux * .5, hand[1] - uy * .5, hand[0], hand[1], 2.4, SA if front else SD)
    c.disc(hand[0] + ux * 2.4, hand[1] + uy * 2.4, 1.7, SK if front else SS)


def _face(c: Canvas, x: float, y: float, eyes: str, mouth: str, look, brow: str, blush: bool) -> None:
    lx, rx, ey = x - 5, x + 4, y
    gx, gy = look
    if eyes in ("open", "wide", "half"):
        for q in (lx, rx):
            top, h = ey - (1 if eyes == "wide" else 0), 6 if eyes == "wide" else 5
            c.rect(q - 1, top, 4, h, WH)
            ix = q + (1 if gx > 0 else -1 if gx < 0 else (0 if q == lx else 0))
            iy = top - (1 if gy < 0 else 0)
            for j in range(h - (1 if gy < 0 else 0)):
                c.rect(ix, max(top, iy + j), 3 if gx == 0 else 2, 1, EY if j < 2 else EI)
            c.px(ix + (0 if gx else 1) - (0 if gx else 1), top + 1, WH)
            c.px(ix + 1, top + h - 1 - (1 if gy < 0 else 0), HL)
            c.rect(q - 1, top - 1, 4, 1, EY); c.px(q - 2 if q == lx else q + 3, top, EY)
            if eyes == "half":
                c.rect(q - 1, top - 1, 4, 3, SK); c.rect(q - 2, top + 1, 6, 1, EY)
    elif eyes == "happy":
        for q in (lx, rx):
            c.px(q - 2, ey + 3, EY); c.px(q - 1, ey + 2, EY); c.rect(q, ey + 1, 2, 1, EY); c.px(q + 2, ey + 2, EY); c.px(q + 3, ey + 3, EY)
    else:
        for q in (lx, rx):
            c.px(q - 2, ey + 2, EY); c.rect(q - 1, ey + 3, 4, 1, EY); c.px(q + 3, ey + 2, EY)
    if brow == "raised":
        c.rect(lx - 2, ey - 3, 4, 1, HD); c.rect(rx - 1, ey - 5, 4, 1, HD)
    elif brow == "worried":
        c.rect(lx - 2, ey - 2, 2, 1, HD); c.rect(lx, ey - 3, 2, 1, HD); c.rect(rx + 2, ey - 2, 2, 1, HD); c.rect(rx, ey - 3, 2, 1, HD)
    elif brow == "flat":
        c.rect(lx - 2, ey - 1, 5, 1, HD); c.rect(rx - 1, ey - 1, 5, 1, HD)
    if blush:
        c.rect(lx - 2, ey + 6, 3, 1, BL); c.rect(rx + 1, ey + 6, 3, 1, BL)
    my = y + 7
    if mouth == "smile":
        c.px(x - 1, my - 1, MO); c.rect(x, my, 2, 1, MO); c.px(x + 2, my - 1, MO)
    elif mouth == "open":
        c.rect(x - 1, my - 1, 4, 1, MO); c.rect(x, my, 2, 1, MO)
    elif mouth == "wide":
        c.rect(x - 1, my - 1, 4, 2, MO); c.rect(x, my + 1, 2, 1, BL)
    elif mouth == "o":
        c.rect(x, my - 1, 2, 2, MO)
    elif mouth == "flat":
        c.rect(x - 1, my, 3, 1, MO)
    elif mouth == "side":
        c.rect(x, my, 2, 1, MO); c.px(x + 2, my - 1, MO)


def _head(c: Canvas, y: float, t: int, long: bool, *, dx=0, eyes="open", mouth="smile", look=(0, 0), brow="", blush=True) -> None:
    x = CX + dx
    c.rect(x - 1, y + 8, 4, 3, SS)
    c.ellipse(x, y + 1, 9.6, 9, SK)
    c.rect(x - 9, y + 2, 2, 3, SS)
    # fringe: a cap and pointed locks
    for yy in range(-10, -2):
        half = math.sqrt(max(0, 1 - (yy / 10.4) ** 2)) * 11
        c.rect(round(x - half), y + yy, round(half * 2), 1, HA)
    for a, b, tip in ((-11, -6, 5), (-7, -2, 0), (-3, 4, -.5), (3, 8, 0), (7, 11, 5)):
        c.poly([(x + a, y - 4), ((x + a + x + b) / 2 - 1, y + tip), (x + b, y - 4)], HA)
    for a in (-7, -2, 3):
        c.px(x + a, y - 3, HD); c.px(x + a, y - 4, HD)
    c.rect(x - 11, y - 1, 2, 9 if long else 6, HA); c.rect(x + 9, y - 1, 2, 7 if long else 5, HA)
    for i, (hx, w) in enumerate(((-5, 4), (0, 6), (6, 2))):
        c.rect(x + hx, y - 6 - (i == 1), w, 1, HL)
    c.rect(x - 7, y - 4, 2, 1, HL)
    if not long:
        for a in (-7, -1, 5):
            c.poly([(x + a - 2, y - 8), (x + a + 2, y - 13), (x + a + 3, y - 7)], HA)
    _face(c, x + 1, y, eyes, mouth, look, brow, blush)
    _flame(c, x + 6, y - 10, t, .8)


REST_L, REST_R = ((17, 33), (14, 38), (17, 42)), ((30, 33), (33, 38), (30, 42))


def figure(t: int = 0, *, long: bool = True, left=REST_L, right=REST_R, over: bool = False, nod: int = 0, lean: float = 0, dy: int = 0, **face) -> Canvas:
    """left/right = shoulder, elbow, hand (left is the far arm); over = the near arm passes in front of the face."""
    c = Canvas(W, H, (0, dy))
    top = 19
    _back_hair(c, top, t, long)
    _arm(c, *left, front=False)
    _robe(c, 30, t, lean)
    if not over:
        _arm(c, *right)
    _head(c, top + nod, t, long, **face)
    if over:
        _arm(c, *right)
    return c.outline(LINE)


def animations(variant: str = "she") -> dict:
    long = variant != "he"

    def f(t=0, **k):
        return figure(t, long=long, **k)
    up_l, up_r = ((17, 33), (11, 31), (8, 25)), ((30, 33), (37, 31), (40, 25))
    chin = ((30, 33), (34, 39), (29, 32))
    hips_l, hips_r = ((17, 33), (11, 37), (16, 41)), ((30, 33), (37, 37), (32, 41))
    ear = ((30, 33), (38, 32), (36, 24))
    return {
        "idle": {"fps": 4, "frames": [f(0), f(1), f(2), f(3), f(0), f(1), f(2, eyes="closed"), f(3)]},
        "look": {"fps": 4, "frames": [f(i, look=(1, 0), dx=1) for i in range(4)]},
        "fly": {"fps": 6, "frames": [f(i, lean=1, left=((17, 33), (13, 38), (9, 41)), right=((30, 33), (26, 39), (21, 42)), look=(1, 0), dx=1) for i in range(4)]},
        "think": {"fps": 4, "frames": [f(i, right=chin, look=(0, -1), mouth="side", brow="raised", over=True) for i in range(4)]},
        "talk": {"fps": 7, "frames": [f(0, mouth="open"), f(1, mouth="smile", right=((30, 33), (36, 36), (40, 32))), f(2, mouth="wide", right=((30, 33), (36, 35), (40, 30))),
                                      f(3, mouth="flat", right=((30, 33), (36, 36), (40, 32)))]},
        "listen": {"fps": 4, "frames": [f(i, right=ear, dx=1, mouth="smile", brow="raised", look=(1, 0)) for i in range(4)]},
        "sleep": {"fps": 2, "frames": [f(i, eyes="closed", mouth=("o" if i in (1, 2) else "flat"), nod=(1, 2, 2, 1)[i], left=((17, 33), (16, 38), (21, 40)), right=((30, 33), (31, 38), (26, 41))) for i in range(4)]},
        "happy": {"fps": 7, "frames": [f(i, eyes="happy", mouth="wide", left=up_l, right=up_r, nod=-(i % 2)) for i in range(4)]},
        "wave": {"fps": 7, "frames": [f(i, mouth="open", right=((30, 33), (38, 31), ((41, 37, 41, 38)[i], 22))) for i in range(4)]},
        "point": {"fps": 4, "frames": [f(i, mouth="open", look=(1, 0), dx=1, right=((30, 33), (36, 33), (42 - i % 2, 32))) for i in range(4)]},
        "judge": {"fps": 3, "frames": [f(i, eyes="half", mouth="flat", brow="flat", left=hips_l, right=hips_r, look=(1, 0), blush=False) for i in range(4)]},
        "eyeroll": {"fps": 4, "loop": False, "frames": [f(0, eyes="half", mouth="flat", left=hips_l, right=hips_r, blush=False), f(1, look=(0, -1), mouth="flat", brow="raised", left=hips_l, right=hips_r, blush=False),
                                                       f(2, look=(1, -1), mouth="side", brow="raised", left=hips_l, right=hips_r, blush=False), f(3, eyes="closed", mouth="side", left=hips_l, right=hips_r, blush=False)]},
        "sigh": {"fps": 3, "loop": False, "frames": [f(0, eyes="closed", mouth="flat", nod=-1, brow="worried"), f(1, eyes="closed", mouth="o", nod=1, brow="worried"), f(2, eyes="closed", mouth="o", nod=2, brow="worried"), f(3, eyes="half", mouth="flat", nod=1)]},
        "facepalm": {"fps": 3, "frames": [f(i, eyes="closed", mouth="flat", right=((30, 33), (36, 32), (27, 20)), over=True, nod=1 + i % 2, blush=False) for i in range(2)]},
        "comfort": {"fps": 3, "frames": [f(i, eyes="open" if i % 4 else "happy", mouth="smile", brow="worried", left=((17, 33), (17, 38), (22, 37)), right=((30, 33), (31, 38), (27, 37))) for i in range(4)]},
        "held": {"fps": 5, "frames": [f(i, eyes="wide", mouth="o", left=up_l, right=up_r, blush=True) for i in range(4)]},
        "surprised": {"fps": 8, "loop": False, "frames": [f(0, eyes="wide", mouth="o", nod=1), f(1, eyes="wide", mouth="o", left=up_l, right=up_r, dy=-2, nod=-1), f(2, eyes="wide", mouth="o", left=up_l, right=up_r, dy=-1),
                                                         f(3, eyes="wide", mouth="o")]},
    }
