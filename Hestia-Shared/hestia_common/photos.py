"""Photos the owner gives to a module (a garment, a product): orientation fixed, metadata (GPS) stripped, two small sizes;
the bytes live in Archive blobs, the module keeps the three ids ``{original, medium, thumb}``.

Pillow is needed in the image of the module that uses it; without it the photo is kept as it came.
"""
from __future__ import annotations

import base64
import binascii
import io
import logging
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_common.photos")

SIZES = {"medium": 768, "thumb": 256}
ACCEPTED = {"image/jpeg", "image/jpg", "image/png", "image/webp", "image/heic", "image/heif", "image/gif", "image/bmp"}


class PhotoError(ValueError):
    pass


def decode(upload: dict, max_mb: float) -> tuple[bytes, str]:
    """``{name, mime, data_b64}`` (plugin contract upload) → raw bytes + mime."""
    if not isinstance(upload, dict):
        raise PhotoError(tr("missing photo"))
    mime = str(upload.get("mime") or upload.get("content_type") or "").split(";")[0].strip().lower()
    raw64 = str(upload.get("data_b64") or upload.get("data_base64") or "")
    if raw64.startswith("data:") and "," in raw64:
        header, raw64 = raw64.split(",", 1)
        mime = mime or header[5:].split(";")[0].lower()
    if mime and mime not in ACCEPTED:
        raise PhotoError(tr("format {0} not supported", mime))
    try:
        raw = base64.b64decode(raw64, validate=False)
    except (binascii.Error, ValueError):
        raise PhotoError(tr("photo not readable"))
    if not raw:
        raise PhotoError(tr("empty photo"))
    if len(raw) > max_mb * 1024 * 1024:
        raise PhotoError(tr("photo larger than {0:g} MB", max_mb))
    return raw, mime or "image/jpeg"


def frame(img):
    """A product photo on a plain background (a shop's picture) → the item in the middle of a square of that colour,
    so every tile shows it at the same size. Any other picture is returned as it is."""
    from PIL import Image, ImageChops
    w, h = img.size
    corners = [img.getpixel(p) for p in ((2, 2), (w - 3, 2), (2, h - 3), (w - 3, h - 3))]
    if min(w, h) < 40 or any(max(c[i] for c in corners) - min(c[i] for c in corners) > 8 for i in range(3)) or min(corners[0]) < 200:
        return img
    back = Image.new("RGB", img.size, corners[0])
    box = ImageChops.difference(img, back).convert("L").point(lambda v: 255 if v > 24 else 0).getbbox()
    if not box or (box[2] - box[0]) * (box[3] - box[1]) < w * h * 0.04:
        return img
    item = img.crop(box)
    side = int(max(item.size) * 1.14)
    out = Image.new("RGB", (side, side), corners[0])
    out.paste(item, ((side - item.width) // 2, (side - item.height) // 2))
    return out


def process(raw: bytes, trim: bool = False) -> dict:
    """Return ``{original: (bytes, mime), medium: …, thumb: …, width, height}``. Re-encoding drops EXIF/GPS.
    ``trim`` = an item's photo: the small sizes are framed (see ``frame``), the original stays whole."""
    try:
        from PIL import Image, ImageOps
    except ModuleNotFoundError:                      # tests / no Pillow: keep the bytes as they are
        logger.warning("[🔄] event=photo_pillow_missing fallback=original_only")
        return {"original": (raw, "image/jpeg"), "medium": (raw, "image/jpeg"), "thumb": (raw, "image/jpeg"),
                "width": None, "height": None}
    try:
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img)
    except Exception as exc:
        raise PhotoError(tr("invalid image: {0}", exc))
    has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
    img = img.convert("RGBA" if has_alpha else "RGB")
    out = {"width": img.width, "height": img.height}
    buf = io.BytesIO()
    if has_alpha:                                      # cut-outs (future outfit board) keep transparency
        img.save(buf, "WEBP", quality=90)
        out["original"] = (buf.getvalue(), "image/webp")
    else:
        img.save(buf, "JPEG", quality=90, optimize=True)
        out["original"] = (buf.getvalue(), "image/jpeg")
    small = frame(img) if trim and not has_alpha else img
    for name, side in SIZES.items():
        copy = small.copy()
        copy.thumbnail((side, side))
        b = io.BytesIO()
        copy.save(b, "WEBP", quality=80 if name == "medium" else 72)
        out[name] = (b.getvalue(), "image/webp")
    return out


def keep(hub, module: str, parts: dict, owner: str) -> dict:
    """The three sizes of ``process`` → Archive blobs: ``{original, medium, thumb}`` ids."""
    ids = {}
    for size in ("original", *SIZES):
        data, mime = parts[size]
        ids[size] = hub.ok("archive", "POST", "api/blobs", body={
            "owner_module": module, "content_type": mime, "data_base64": base64.b64encode(data).decode(),
            "meta": {"size": size, "owner": owner}}, timeout=30)["blob_id"]
    return ids
