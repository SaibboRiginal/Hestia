"""Setup mode: link the owner with the one-time code of the guided setup (docs/work/2026-10-30-one-click-setup §4.2).

While no owner is configured (``ALLOWED_USER_ID`` empty) the bot is private to nobody and answers only to a
six-digit code: it hands the code and the sender's id to Hephaestus, which checks the code shown on the setup
screen (single use, 10 minutes, 5 tries), saves the id and restarts the bot. Nobody needs to know their numeric
Telegram id. With an owner configured this does nothing.
"""
from __future__ import annotations

import logging
import re

import requests

from .. import core, ui
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_telegram.setup_link")

_CODE = re.compile(r"^\s*(\d{6})\s*$")


def try_claim(message) -> bool:
    """True when the message was a setup code (answered here, whatever the outcome)."""
    if str(core.ALLOWED_USER_ID or "").strip():
        return False
    match = _CODE.match(str(getattr(message, "text", "") or ""))
    if not match:
        return False
    user_id = str(message.from_user.id)
    try:
        resp = requests.post(f"{core.HUB_API_URL}/route/hephaestus/api/setup/telegram/claim",
                             json={"method": "POST", "headers": {}, "query": {},
                                   "body": {"code": match.group(1), "user_id": user_id}, "timeout_seconds": 10},
                             timeout=15)
        payload = (resp.json() or {}).get("payload") or {}
    except Exception as exc:  # noqa: BLE001
        logger.warning("[🔄] event=setup_claim_unreachable error=%s", exc)
        core.bot.reply_to(message, tr("I cannot talk to {assistant}. {0} Send me the code again when it is on.", ui.reason(exc)))
        return True
    if payload.get("ok"):
        logger.info("event=setup_owner_claimed")
        core.bot.reply_to(message, tr("Done, I recognise you! I restart in a few seconds and I'm all yours: write to me."))
    elif payload.get("reason") == "wrong_code":
        core.bot.reply_to(message, tr("The code is not right. Check the one on the setup screen."))
    else:
        core.bot.reply_to(message, tr("No active code: open the setup of {assistant} and ask for a new one."))
    return True
