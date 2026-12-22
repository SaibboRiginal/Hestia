#!/usr/bin/env python3
"""Makes the built-in characters: their sprite sheets in Hestia-Aphrodite/app/assets/characters/ (one row per animation,
one column per frame) with their description, characters.json. Needs Pillow, numpy and scipy (only here).

    python tools/mascot_art/build.py            # rebuild all (some minutes)
    python tools/mascot_art/build.py moss woman  # only these

The invented pets (``creature.py``) and the woman (``woman.py``) come from drawings; the pixel art ones are drawn by code
(``assistant.py``, ``cat.py``). ``guide`` = not a character to choose: the studio starts the poses of new ones from it.
"""
from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mascot_art import assistant, cat, creature, woman  # noqa: E402
from mascot_art.canvas import _rgb  # noqa: E402
from mascot_art.creature import CREATURES  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "Hestia-Aphrodite" / "app" / "assets" / "characters"
GREY = {cat.O: "#8d96ad", cat.OD: "#626b85", cat.OL: "#b3bace", cat.CR: "#f2f3f8", cat.PK: "#eba6b0"}
# name: (role, module, its arguments, other colours, guide)
PIXEL = {"spirit_he": ("assistant", assistant, ("he",), {}, False), "spirit_she": ("assistant", assistant, ("she",), {}, True),
         "cat_grey": ("pet", cat, (), GREY, True)}
NAMES = ["woman", *CREATURES, *PIXEL]


def pixel(mod, args, colours) -> tuple[Image.Image, dict]:
    anims = mod.animations(*args)
    im = Image.new("RGBA", (max(len(a["frames"]) for a in anims.values()) * mod.W, len(anims) * mod.H), (0, 0, 0, 0))
    out = {}
    for row, (name, a) in enumerate(anims.items()):
        for i, f in enumerate(a["frames"]):
            im.paste(f.im, (i * mod.W, row * mod.H))
        out[name] = {"row": row, "frames": len(a["frames"]), "fps": a["fps"], "loop": a.get("loop", True)}
    if colours:
        swap = {_rgb(a): _rgb(b) for a, b in colours.items()}
        im.putdata([swap.get(p, p) for p in im.getdata()])
    return im, {"frame": {"w": mod.W, "h": mod.H}, "scale": 2, "feet": getattr(mod, "FEET", mod.H), "animations": out}


def draw(name: str) -> tuple[str, dict]:
    """Writes the sheet of one character; ``(name, its description)``."""
    if name in PIXEL:
        role, mod, args, colours, guide = PIXEL[name]
        im, about = pixel(mod, args, colours)
        about = {**({"guide": True} if guide else {}), **about}
    else:
        role, (im, about) = ("assistant", woman.sheet()) if name == "woman" else ("pet", creature.sheet(CREATURES[name]))
    kind = "png" if name in PIXEL else "webp"
    path = OUT / f"{name}.{kind}"
    if kind == "png":
        im.quantize(64, method=Image.Quantize.FASTOCTREE).save(path, optimize=True)
    else:
        im.save(path, quality=88, alpha_quality=92, method=6)
    print(f"event=character_drawn key={name} size={im.size[0]}x{im.size[1]} bytes={path.stat().st_size}", flush=True)
    return name, {"role": role, "file": path.name, **about}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    listing = OUT / "characters.json"
    old = json.loads(listing.read_text(encoding="utf-8")) if listing.exists() else {}
    with ProcessPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        new = {**old, **dict(pool.map(draw, sys.argv[1:] or NAMES))}
    listing.write_text(json.dumps({k: new[k] for k in NAMES if k in new}, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
