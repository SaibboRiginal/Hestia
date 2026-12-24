"""The characters that live on the clients: the assistant made visible and a pet (dossier 2026-12-22-mascot-game).

One format for all: a sprite sheet (one row per animation, one column per frame) and its description. The built-in
ones are files of this module (``assets/characters``, made by ``tools/mascot_art``); the owner's are rows of
kind ``character`` with the sheet in Archive blobs, made by ``studio.py`` from a sentence or from drawings (one without
a sheet is still being drawn). Clients move them: here there is only how they look.
"""
from __future__ import annotations

import base64
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from hestia_common.i18n import identity_now, t as tr
from hestia_common.module_kit import Invalid, NotFound, new_id, now_iso

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "characters"
ROLES = ("assistant", "pet")
NONE = "none"
PREFIX = "builtin:"
# What an animation is for, by role. Only ``idle`` is needed: a client falls back to the nearest one it finds.
ANIMATIONS: dict[str, tuple[str, ...]] = {
    "assistant": ("idle", "look", "fly", "think", "talk", "listen", "sleep", "happy", "wave", "point", "judge", "eyeroll",
                  "sigh", "facepalm", "comfort", "held", "surprised"),
    "pet": ("idle", "walk", "run", "jump", "fall", "land", "sit", "look", "sleep", "play", "groom", "happy", "held",
            "surprised", "dizzy", "sulk"),
}
NAMES = {"woman": "Woman with white hair", "spirit_he": "Spirit with short hair", "moss": "Moss", "snow": "Snow", "drop": "Drop", "sprout": "Sprout",
         "ember": "Ember", "fluff": "Fluff", "mochi": "Mochi", "soot": "Soot"}
DEFAULT_PET = PREFIX + "moss"
MAX_SHEET = 4_000_000        # bytes of a sheet
MAX_SIDE = 640               # px of a frame


@lru_cache(maxsize=1)
def _meta() -> dict[str, dict]:
    return json.loads((ASSETS / "characters.json").read_text(encoding="utf-8"))


def builtin() -> list[dict]:
    """Those to choose from; a ``guide`` is only what the studio starts from."""
    return [{"id": PREFIX + k, "name": tr(NAMES[k]), "builtin": True, "sheet": PREFIX + k, **{f: v for f, v in m.items() if f != "file"}}
            for k, m in _meta().items() if not m.get("guide")]


def builtin_sheet(ref: str) -> dict | None:
    """``{mime, data_b64}`` of a built-in sheet, None when the id is not one of them."""
    key = ref[len(PREFIX):] if ref.startswith(PREFIX) else ""
    if key not in _meta():
        return None
    path = ASSETS / _meta()[key]["file"]
    return {"mime": f"image/{path.suffix[1:]}", "data_b64": base64.b64encode(path.read_bytes()).decode()}


def default(role: str) -> str:
    """The built-in assistant follows the gender the owner chose for it."""
    return PREFIX + ("spirit_he" if identity_now().get("gender") == "he" else "woman") if role == "assistant" else DEFAULT_PET


def check_sheet(role: str, body: dict) -> dict:
    """The description of a sheet as stored; Invalid when a client could not play it."""
    frame = body.get("frame") if isinstance(body.get("frame"), dict) else {}
    try:
        w, h = int(frame.get("w") or 0), int(frame.get("h") or 0)
        scale = min(8.0, max(.25, float(body.get("scale") or 2)))
        feet = min(h, max(1, int(body.get("feet") or h)))
        if not (8 <= w <= MAX_SIDE and 8 <= h <= MAX_SIDE):
            raise ValueError
        anims: dict[str, dict] = {}
        for name, a in (body.get("animations") or {}).items():
            if name in ANIMATIONS[role]:
                anims[name] = {"row": max(0, int(a["row"])), "frames": min(24, max(1, int(a["frames"]))),
                               "fps": min(30.0, max(.5, float(a.get("fps") or 6))), "loop": bool(a.get("loop", True))}
    except (TypeError, ValueError, KeyError, AttributeError, OverflowError):
        raise Invalid(tr("the pictures of the character are not readable")) from None
    if "idle" not in anims:
        raise Invalid(tr("at least the still pose is needed"))
    return {"frame": {"w": w, "h": h}, "scale": scale, "feet": feet, "animations": anims}


class Characters:
    def __init__(self, store):
        self.store = store

    def all(self, role: str | None = None) -> list[dict]:
        self.store.refresh()
        own = sorted(self.store.items("character"), key=lambda c: c["name"].casefold())
        return [c for c in builtin() + [{**c, "builtin": False} for c in own] if role in (None, c["role"])]

    def get(self, ref: str, role: str | None = None) -> dict:
        ref = str(ref or "").strip()
        rows, word = self.all(role), ref.casefold()
        # By id, by name as shown, or by the English name of a built-in one.
        c = next((c for c in rows if ref == c["id"]), None) or next((c for c in rows if word and word in (
            c["name"].casefold(), NAMES.get(c["id"][len(PREFIX):], "").casefold())), None)
        if not c:
            raise NotFound(tr("no character «{0}»", ref))
        return c

    def shown(self, ref: str, role: str) -> dict | None:
        """The chosen character of a role; never chosen or deleted since = the built-in one; ``none`` = nobody."""
        if ref == NONE:
            return None
        try:
            c = self.get(ref or default(role), role)
        except NotFound:
            c = None
        return c if c and c.get("sheet") else self.get(default(role), role)

    @staticmethod
    def new_id() -> str:
        return new_id("ch")

    def save(self, body: dict, cid: str | None = None) -> dict:
        old = self.get(cid) if cid else {}
        if old.get("builtin"):
            raise Invalid(tr("the ready-made characters cannot be changed"))
        role = old.get("role") or str(body.get("role") or "pet")
        if role not in ROLES:
            raise Invalid("role: " + ", ".join(ROLES))
        name = str(body.get("name") or old.get("name") or "").strip()[:30]
        if not name:
            raise Invalid(tr("what is its name?"))
        data: dict[str, Any] = {k: v for k, v in old.items() if k not in ("id", "builtin")}
        data.update({"name": name, "role": role, "look": str(body.get("look", old.get("look") or ""))[:300], "updated_at": now_iso()})
        if body.get("sheet"):
            # A ready sheet takes the place of the drawings: the next change must not build the old one again.
            data.update(check_sheet(role, body), sheet=str(body["sheet"]), poses={}, pictures=[], mirror=[])
        if not data.get("sheet"):
            raise Invalid(tr("at least the still pose is needed"))
        cid = old.get("id") or self.new_id()
        self.store.upsert("character", cid, data, ref_id=name.casefold())
        return {**data, "id": cid, "builtin": False}

    def delete(self, ref: str) -> dict:
        """The deleted row: its files are the caller's to clean."""
        c = self.get(ref)
        if c["builtin"]:
            raise Invalid(tr("the ready-made characters cannot be deleted"))
        self.store.delete("character", c["id"])
        return c
