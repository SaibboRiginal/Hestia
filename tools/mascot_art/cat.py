"""The built-in pet: a small tabby cat, side view, facing right. Every frame is drawn pixel by pixel on a 42x34 grid."""
from __future__ import annotations

import math

from .canvas import Canvas

W, H = 42, 34
AT = (3, 4)            # where the 36x30 drawing sits in the frame (room for ears, tail and paws)
GROUND = 28            # y of the last row the feet touch
FEET = 33               # rows of the frame above the ground line
O, OD, OL, CR, PK, EY, WH, NO = "#e8924a", "#bd6a2c", "#f6b473", "#fff0dc", "#f2a0a0", "#2d1f33", "#ffffff", "#c9565f"
LINE = "#3a2338"


def _tail(c: Canvas, x: int, y: int, bend: float, up: float = 1.0) -> None:
    """A curved tail from its root (x, y): bend = where the tip goes, up = how high."""
    pts = []
    for i in range(12):
        t = i / 11
        pts.append((x - 6.5 * t - 1.5 * math.sin(t * 3), y - 10 * up * t * t + bend * 3 * t * t))
    for i, (px, py) in enumerate(pts):
        col = OD if i in (4, 5, 8) else O
        c.disc(px, py, 1.35 if i < 9 else 1.1, CR if i > 9 else col)


def _leg(c: Canvas, x: float, top: float, foot_x: float, foot_y: float, far: bool = False) -> None:
    col = OD if far else O
    c.limb(x, top, foot_x, foot_y - 1, 1.5, col)
    c.rect(round(foot_x) - 1, round(foot_y) - 1, 4, 2, "#e3cdb4" if far else CR)


def _head(c: Canvas, x: int, y: int, eyes: str = "open", mouth: str = "smile", ears: int = 0, look: int = 0) -> None:
    """Head centred on (x, y), 15 wide: ears, stripes, cheeks, eyes."""
    for side in (-1, 1):
        ex = x + side * 5
        c.poly([(ex - 3, y - 3), (ex + side * 2, y - 10 + ears), (ex + 3, y - 3)], O if side > 0 else OD)
        c.poly([(ex - 1, y - 4), (ex + side, y - 8 + ears), (ex + 1, y - 4)], PK)
    c.ellipse(x, y, 7.6, 6.2, O)
    c.ellipse(x - 1, y - 3, 4.5, 2, OL)
    for dx in (-2, 0, 2):
        c.rect(x + dx, y - 6, 1, 3 if dx == 0 else 2, OD)
    c.rect(x - 8, y, 2, 1, OD); c.rect(x + 6, y, 2, 1, OD)
    c.ellipse(x + 1, y + 3, 4.2, 2.6, CR)
    lx, rx, ey = x - 4 + look, x + 3 + look, y - 1
    if eyes in ("open", "wide"):
        for q in (lx, rx):
            c.rect(q, ey - (1 if eyes == "wide" else 0), 3 if eyes == "wide" else 2, 4 if eyes == "wide" else 3, EY)
            c.px(q, ey - (1 if eyes == "wide" else 0), WH)
    elif eyes == "happy":
        for q in (lx, rx):
            c.px(q - 1, ey + 1, EY); c.px(q, ey, EY); c.px(q + 1, ey, EY); c.px(q + 2, ey + 1, EY)
    else:                                               # closed
        for q in (lx, rx):
            c.px(q - 1, ey + 1, EY); c.px(q, ey + 2, EY); c.px(q + 1, ey + 2, EY); c.px(q + 2, ey + 1, EY)
    c.rect(x, y + 2, 2, 1, NO)
    if mouth == "open":
        c.rect(x, y + 4, 2, 2, NO)
    else:
        c.px(x - 1, y + 3, EY); c.px(x, y + 4, EY); c.px(x + 1, y + 4, EY); c.px(x + 2, y + 3, EY)
    c.px(x - 6, y + 2, PK); c.px(x + 6, y + 2, PK)


def _body(c: Canvas, x: float, y: float, rx: float = 9, ry: float = 5) -> None:
    c.ellipse(x, y, rx, ry, O)
    c.ellipse(x - 1, y - ry * .5, rx * .7, ry * .35, OL)
    for dx in (-5, -2, 1):
        c.rect(round(x + dx), round(y - ry), 1, 4, OD)
    c.ellipse(x + 1, y + ry * .6, rx * .6, ry * .4, CR)


def standing(legs, *, lift=0, head=(0, 0), tail=(0.0, 1.0), **face) -> Canvas:
    """legs = four (dx, up) for far back, far front, near back, near front."""
    c = Canvas(W, H, AT)
    by = 19 - lift
    _tail(c, 9, by - 1, *tail)
    hips = ((11, 1), (20, 1), (9, 0), (18, 0))
    for (hx, far), (dx, up) in list(zip(hips, legs))[:2]:
        _leg(c, hx, by + 2, hx + dx, GROUND - up, bool(far))
    _body(c, 15, by)
    for (hx, far), (dx, up) in list(zip(hips, legs))[2:]:
        _leg(c, hx, by + 2, hx + dx, GROUND - up, bool(far))
    _head(c, 25 + head[0], 13 - lift + head[1], **face)
    return c.outline(LINE)


def sitting(*, tail=0, head=(0, 0), paw=None, **face) -> Canvas:
    c = Canvas(W, H, AT)
    for i in range(9):                                   # tail around the feet
        c.disc(8 - i * .55 + (tail if i > 5 else 0), 26 - (i * i) * .09 * (1 if tail >= 0 else 1.5), 1.3, CR if i > 7 else (OD if i in (3, 4) else O))
    c.ellipse(14, 21, 7, 7, O)
    c.ellipse(12, 18, 4, 3, OL)
    c.rect(8, 20, 3, 1, OD); c.rect(8, 23, 3, 1, OD)
    c.ellipse(18, 21, 3.2, 5, CR)
    c.rect(13, 27, 5, 2, CR)
    if paw:
        c.limb(18, 20, paw[0], paw[1], 1.5, O); c.disc(paw[0], paw[1], 1.5, CR)
    else:
        c.limb(19, 21, 19, 26, 1.5, O)
    c.rect(18, 27, 4, 2, CR)
    _head(c, 19 + head[0], 11 + head[1], **face)
    return c.outline(LINE)


def sleeping(breath: int) -> Canvas:
    c = Canvas(W, H, AT)
    c.ellipse(16, 23 - breath * .5, 11, 5.5 + breath * .5, O)
    c.ellipse(14, 20 - breath, 6.5, 2, OL)
    for dx in (9, 13, 17):
        c.rect(dx, 18 - breath, 1, 4, OD)
    _head(c, 24, 22, eyes="closed", ears=2)
    for i in range(12):
        c.disc(5 + i * 1.25, 27 - (1 if i < 2 else 0), 1.4, CR if i > 9 else (OD if i in (3, 7) else O))
    return c.outline(LINE)


def stretched(up: bool) -> Canvas:
    """In the air: up = leaping, else coming down with the paws ready."""
    c = Canvas(W, H, AT)
    dy = -1 if up else 2
    _tail(c, 8, 17 - dy, 1.5 if up else -1.5, .3 if up else 1.2)
    _leg(c, 10, 18, 5 if up else 9, 25, True); _leg(c, 20, 16, 27 if up else 24, 19 if up else 25, True)
    _body(c, 15, 17, 10, 4.6)
    _leg(c, 9, 19, 3 if up else 7, 24 if up else 26); _leg(c, 19, 17, 29 if up else 26, 21 if up else 27)
    _head(c, 25, 10 if up else 14, eyes="wide" if not up else "open", mouth="open")
    return c.outline(LINE)


def crouched(head=0, tail=0.0) -> Canvas:
    c = Canvas(W, H, AT)
    _tail(c, 8, 21, tail, .9)
    _leg(c, 11, 24, 10, 28, True); _leg(c, 21, 24, 24, 28, True)
    _body(c, 15, 22, 10, 4.5)
    _leg(c, 8, 24, 8, 28); _leg(c, 19, 24, 21, 28)
    _head(c, 25, 18 + head, eyes="wide", ears=1)
    return c.outline(LINE)


def dangling(sway: int) -> Canvas:
    c = Canvas(W, H, AT)
    for i in range(9):
        c.disc(18 - sway * i * .35, 21 + i * .8, 1.2, CR if i > 7 else O)
    c.ellipse(18, 16, 5, 6.5, O)
    c.ellipse(18, 17, 3, 5, CR)
    for x, s in ((14, -1), (21, 1)):
        c.limb(x, 13, x + s * 2 + sway, 17, 1.4, O); c.disc(x + s * 2 + sway, 18, 1.3, CR)
        c.limb(x + 1, 20, x + sway, 25, 1.4, O); c.disc(x + sway, 26, 1.4, CR)
    _head(c, 18, 9, eyes="wide", mouth="smile", ears=2)
    return c.outline(LINE)


STAND = ((0, 0), (0, 0), (0, 0), (0, 0))
_WALK = [(3, 0), (1, 0), (-2, 0), (-3, 1), (0, 3), (2, 2)]
_RUN = [(5, 1), (0, 0), (-5, 1), (0, 4)]


def _cycle(table, i, phases):
    return tuple(table[(i + p) % len(table)] for p in phases)


def animations() -> dict:
    walk = [standing(_cycle(_WALK, i, (3, 0, 0, 3)), lift=i % 3 == 1, head=(0, i % 3 == 1), tail=((-1, 0, 1, 1, 0, -1)[i], 1)) for i in range(6)]
    run = [standing(_cycle(_RUN, i, (1, 3, 0, 2)), lift=(1, 0, 2, 3)[i], head=(1, 0), tail=(2, .45), mouth="open") for i in range(4)]
    return {
        "idle": {"fps": 4, "frames": [standing(STAND, tail=(0, 1)), standing(STAND, tail=(.6, 1)), standing(STAND, tail=(1, 1), head=(0, 1)),
                                      standing(STAND, tail=(.6, 1), head=(0, 1)), standing(STAND, tail=(0, 1)), standing(STAND, tail=(-.5, 1), eyes="closed")]},
        "walk": {"fps": 10, "frames": walk},
        "run": {"fps": 14, "frames": run},
        "jump": {"fps": 6, "frames": [stretched(True)]},
        "fall": {"fps": 6, "frames": [stretched(False)]},
        "land": {"fps": 8, "loop": False, "frames": [crouched(2), crouched(1)]},
        "sit": {"fps": 3, "frames": [sitting(), sitting(tail=-1), sitting(tail=-2), sitting(tail=-1), sitting(), sitting(eyes="closed")]},
        "look": {"fps": 2, "frames": [sitting(head=(1, -1), eyes="wide", look=1), sitting(head=(1, -1), eyes="wide", look=0)]},
        "sleep": {"fps": 1.5, "frames": [sleeping(0), sleeping(1)]},
        "play": {"fps": 8, "frames": [crouched(0, -1), crouched(1, 1), crouched(0, -1), crouched(1, 1), sitting(paw=(27, 14), eyes="wide", mouth="open"),
                                      sitting(paw=(28, 20), eyes="wide", mouth="open"), sitting(paw=(27, 14), eyes="wide"), sitting(paw=(28, 20), eyes="wide")]},
        "groom": {"fps": 5, "frames": [sitting(paw=(24, 16), head=(0, 1), eyes="closed"), sitting(paw=(24, 13), head=(0, 2), eyes="closed", mouth="open")]},
        "happy": {"fps": 6, "frames": [sitting(eyes="happy", mouth="open"), sitting(eyes="happy", mouth="open", head=(0, 1), tail=-1),
                                       sitting(eyes="happy", head=(0, 0), tail=-2), sitting(eyes="happy", head=(0, 1), tail=-1)]},
        "held": {"fps": 4, "frames": [dangling(0), dangling(1), dangling(0), dangling(-1)]},
        "surprised": {"fps": 8, "loop": False, "frames": [crouched(1), sitting(head=(0, -2), eyes="wide", mouth="open"), sitting(head=(0, -1), eyes="wide", mouth="open")]},
        "dizzy": {"fps": 6, "frames": [sitting(head=(x, 1), eyes="closed", mouth="open") for x in (0, 1, 0, -1)]},
        "sulk": {"fps": 2, "frames": [sitting(head=(-1, 1), eyes="closed"), sitting(head=(-1, 2), eyes="closed")]},
    }
