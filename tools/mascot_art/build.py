#!/usr/bin/env python3
"""Draws the built-in characters and writes their sprite sheets into Hestia-Aphrodite/app/assets/characters/
(one row per animation, one column per frame) with their description, characters.json. Needs Pillow (only here).

    python tools/mascot_art/build.py            # rebuild after a change of the drawings
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mascot_art import assistant, cat  # noqa: E402
from mascot_art.canvas import _rgb  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "Hestia-Aphrodite" / "app" / "assets" / "characters"
CAT = [cat.O, cat.OD, cat.OL, cat.CR, cat.PK]
# Same drawing, other fur: base, stripes, light, belly, inner ear.
FURS = {"cat_tabby": CAT, "cat_grey": ["#8d96ad", "#626b85", "#b3bace", "#f2f3f8", "#eba6b0"],
        "cat_black": ["#4a4560", "#332f47", "#6a6485", "#d9d3ea", "#d98ca4"], "cat_white": ["#f3ece4", "#d3c3b6", "#ffffff", "#ffffff", "#f4a9b2"]}
CHARACTERS = [
    ("spirit_she", "assistant", assistant, ("she",), None),
    ("spirit_he", "assistant", assistant, ("he",), None),
    *[(k, "pet", cat, (), fur) for k, fur in FURS.items()],
]


def sheet(mod, args, fur) -> tuple[Image.Image, dict]:
    anims = mod.animations(*args)
    cols = max(len(a["frames"]) for a in anims.values())
    im = Image.new("RGBA", (cols * mod.W, len(anims) * mod.H), (0, 0, 0, 0))
    out = {}
    for row, (name, a) in enumerate(anims.items()):
        for i, f in enumerate(a["frames"]):
            im.paste(f.im, (i * mod.W, row * mod.H))
        out[name] = {"row": row, "frames": len(a["frames"]), "fps": a["fps"], "loop": a.get("loop", True)}
    if fur and fur is not CAT:
        swap = {_rgb(a): _rgb(b) for a, b in zip(CAT, fur)}
        im.putdata([swap.get(p, p) for p in im.getdata()])
    return im, out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    meta = {}
    for key, role, mod, args, fur in CHARACTERS:
        im, anims = sheet(mod, args, fur)
        im.quantize(64, method=Image.Quantize.FASTOCTREE).save(OUT / f"{key}.png", optimize=True)
        meta[key] = {"role": role, "frame": {"w": mod.W, "h": mod.H}, "scale": 2, "feet": getattr(mod, "FEET", mod.H), "animations": anims}
        print(f"event=character_drawn key={key} size={im.size[0]}x{im.size[1]}")
    (OUT / "characters.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
