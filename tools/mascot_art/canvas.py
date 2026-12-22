"""A tiny pixel canvas: hard edges only (no antialiasing), plus the dark outline every sprite gets."""
from __future__ import annotations

import math

from PIL import Image


def _rgb(col: str) -> tuple[int, int, int, int]:
    return (int(col[1:3], 16), int(col[3:5], 16), int(col[5:7], 16), 255)


class Canvas:
    def __init__(self, w: int, h: int, at: tuple[int, int] = (0, 0)):
        self.w, self.h, self.at = w, h, at
        self.im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        self.p = self.im.load()

    def px(self, x, y, col: str) -> None:
        x, y = round(x) + self.at[0], round(y) + self.at[1]
        if 0 <= x < self.w and 0 <= y < self.h:
            self.p[x, y] = _rgb(col)

    def rect(self, x, y, w, h, col: str) -> None:
        for j in range(int(h)):
            for i in range(int(w)):
                self.px(x + i, y + j, col)

    def ellipse(self, cx, cy, rx, ry, col: str) -> None:
        for y in range(math.floor(cy - ry), math.ceil(cy + ry) + 1):
            for x in range(math.floor(cx - rx), math.ceil(cx + rx) + 1):
                if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1:
                    self.px(x, y, col)

    def disc(self, cx, cy, r, col: str) -> None:
        self.ellipse(cx, cy, r, r, col)

    def limb(self, x1, y1, x2, y2, r, col: str) -> None:
        n = max(2, int(math.hypot(x2 - x1, y2 - y1) * 2))
        for i in range(n + 1):
            t = i / n
            self.disc(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, col)

    def poly(self, pts, col: str) -> None:
        ys = [p[1] for p in pts]
        for y in range(math.floor(min(ys)), math.ceil(max(ys)) + 1):
            xs = []
            for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
                if (y1 <= y < y2) or (y2 <= y < y1):
                    xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for a, b in zip(xs[::2], xs[1::2]):
                for x in range(round(a), round(b) + 1):
                    self.px(x, y, col)

    def outline(self, col: str) -> "Canvas":
        src = self.im.copy().load()
        for y in range(self.h):
            for x in range(self.w):
                if src[x, y][3] == 0 and any(0 <= x + a < self.w and 0 <= y + b < self.h and src[x + a, y + b][3]
                                             for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    self.p[x, y] = _rgb(col)
        return self
