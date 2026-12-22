"""The characters of the site in the chat (docs/work/2026-12-22-mascot-game §3.5).

Telegram has no page where they can move, so an order of the assistant is a sticker: its figure or the pet in a pose. With
a message the bot tells Oracle who can appear (``stage`` with ``stickers``); Oracle's ``mascot.stage`` signal becomes the
sticker, made by the look module from the character chosen for the site. Never more often than the minimum gap: until then
Oracle is not told, so it cannot send one.
"""
import base64
import io
import logging
import time

from hestia_common.stage import EVENT, STICKERS

from telegram_bot import catalog, core

logger = logging.getLogger("hestia_telegram.stickers")

LOOK_AGAIN_S = 600.0                    # who lives on the site is read again after this long
_last: dict[str, float] = {}            # chat → when the last sticker was sent
_who: tuple[float, list[str]] = (-LOOK_AGAIN_S, [])


def _present() -> list[str]:
    """Who lives on the site; nobody while the look module does not answer."""
    global _who
    now = time.monotonic()
    if now - _who[0] >= LOOK_AGAIN_S:
        ok, out = catalog.route("aphrodite", "api/appearance/now", "GET", query={"client": "webui"}, timeout=4)
        _who = (now, [w for w in STICKERS if isinstance(out, dict) and out.get(w)] if ok else [])
    return _who[1]


def stage(chat_id) -> dict | None:
    """What Oracle is told with a message, None when it is too early for another sticker."""
    gap = 60 * float(core.settings.get(core.tg_settings.STICKERS_GAP))
    if time.monotonic() - _last.get(str(chat_id), -gap) < gap:
        return None
    who = _present()
    return {"who": who, "stickers": True} if who else None


def send(chat_id, signals: list[dict] | None) -> bool:
    """The sticker of an answer, after its text."""
    order = next((s.get("data") for s in signals or [] if s.get("event") == EVENT and isinstance(s.get("data"), dict)), None)
    if not order:
        return False
    ok, out = catalog.route("aphrodite", "api/appearance/sticker", "GET",
                            query={"who": str(order.get("who")), "act": str(order.get("act"))}, timeout=15)
    try:
        if not ok:
            raise ValueError(str(out)[:200])
        picture = io.BytesIO(base64.b64decode(out["data_b64"]))
        picture.name = "sticker.webp"
        core.bot.send_sticker(chat_id, picture, disable_notification=True)
    except Exception as exc:  # noqa: BLE001 - a sticker is an extra, the answer is already there
        logger.warning("[🔄] event=telegram_sticker_failed chat_id=%s error=%s fallback=none", chat_id, exc)
        return False
    _last[str(chat_id)] = time.monotonic()
    logger.info("event=telegram_sticker_sent chat_id=%s who=%s act=%s", chat_id, order.get("who"), order.get("act"))
    return True
