import os
import threading
from typing import Any
from pathlib import Path
import sys
import logging

import requests
import telebot
from telebot import apihelper

import message_format
import session_store
import telegram_settings as tg_settings
from telegram_settings import settings
from hestia_common.i18n import t as tr, word_set  # fixed texts in the owner's language

try:
    from hestia_common.logging_utils import setup_service_logging
except ModuleNotFoundError:
    _workspace_root = Path(__file__).resolve().parents[2]
    # Docker image layout: /code/hestia_common, app runs from /code/app.
    if str(_workspace_root) not in sys.path:
        sys.path.insert(0, str(_workspace_root))
    # Local workspace layout: <root>/Hestia-Shared/hestia_common.
    _shared_pkg = _workspace_root / "Hestia-Shared"
    if _shared_pkg.exists() and str(_shared_pkg) not in sys.path:
        sys.path.insert(0, str(_shared_pkg))
    from hestia_common.logging_utils import setup_service_logging

LOGGER, LOG_BUFFER = setup_service_logging("hestia_telegram")

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
if not TELEGRAM_TOKEN:
    raise ValueError("Missing TELEGRAM_BOT_TOKEN. Check your .env file!")

ALLOWED_USER_ID = os.getenv("ALLOWED_USER_ID")
# Comma-separated list also accepted. Fail closed: with no allowed id the bot
# answers nobody (it can command Forge to change Hestia's own code).
def is_allowed_user(user_id) -> bool:
    allowed = {x.strip() for x in str(ALLOWED_USER_ID or "").split(",") if x.strip()}
    return bool(allowed) and str(user_id) in allowed


# Notification alias: other services send target "owner" (or nothing) and only
# Telegram knows the real chat id (first ALLOWED_USER_ID). Keeps ids out of
# compose files and other services' config.
OWNER_TARGET_ALIAS = "owner"


def resolve_notify_target(target) -> str:
    value = str(target or "").strip()
    if value and value.lower() != OWNER_TARGET_ALIAS:
        return value
    allowed = [x.strip() for x in str(ALLOWED_USER_ID or "").split(",") if x.strip()]
    return allowed[0] if allowed else ""


# Infrastructure: a self-hosted Bot API server (or the stand-in of the test bench). Empty = Telegram's own.
if _api_url := os.getenv("TELEGRAM_API_URL", "").strip().rstrip("/"):
    apihelper.API_URL = _api_url + "/bot{0}/{1}"
    apihelper.FILE_URL = _api_url + "/file/bot{0}/{1}"

bot = telebot.TeleBot(TELEGRAM_TOKEN)

HUB_API_URL = os.getenv(
    "HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")

STATE_FILE = "data/telegram_state.json"
SESSION_SETTINGS_FILE = "data/session_settings.json"

TELEGRAM_CONTROL_PORT = int(os.getenv("TELEGRAM_CONTROL_PORT", "8010"))
TELEGRAM_BASE_URL = os.getenv(
    "TELEGRAM_BASE_URL", f"http://hestia_telegram:{TELEGRAM_CONTROL_PORT}"
).rstrip("/")

def client_instructions() -> str:
    """Base style/format instructions sent to Oracle (setting, live)."""
    return str(settings.get(tg_settings.CHAT_CLIENT_INSTRUCTIONS) or "")


# ── Feedback prompting ──────────────────────────────────────────────────────
FEEDBACK_ARCHIVE_URL = os.getenv(
    "FEEDBACK_ARCHIVE_URL",
    f"{HUB_API_URL}/route/archive/api/feedback",
)

_feedback_turn_counts: dict[str, int] = {}
_feedback_eligibility_lock = threading.Lock()


def _is_feedback_eligible(message_text: str, has_tools: bool = False) -> bool:
    """Check if this turn should get a feedback prompt."""
    text = str(message_text or "").strip().lower()
    if not text or len(text) < 10:
        return False
    # Skip greetings and trivial messages
    greetings = word_set("common.greeting")
    if text in greetings or any(text.startswith(g) for g in greetings if len(g) > 3):
        return False
    # Always skip commands
    if text.startswith("/"):
        return False
    return True


def _is_feedback_snoozed(chat_id: str) -> bool:
    """Check if feedback prompting is snoozed for this chat."""
    try:
        resp = requests.get(
            f"{HUB_API_URL}/route/archive/api/memory/active?domain=controls",
            json={
                "method": "GET", "headers": {}, "query": {
                    "domain": "controls",
                }, "body": None, "timeout_seconds": 5,
            },
            timeout=9,
        )
        if resp.status_code != 200:
            return False
        routed = resp.json() if resp.content else {}
        memories = (routed or {}).get("payload", [])
        if not isinstance(memories, list):
            return False
        for mem in memories:
            fact = str(mem.get("fact", "") or mem.get("content", ""))
            if "feedback_prompting_paused_until" in fact:
                # Extract ISO date
                import re as _re
                import datetime as _dt
                match = _re.search(
                    r"feedback_prompting_paused_until=(\S+)", fact)
                if match:
                    try:
                        until = _dt.datetime.fromisoformat(
                            match.group(1).replace("Z", "+00:00"))
                        if until > _dt.datetime.now(_dt.timezone.utc):
                            return True
                    except (ValueError, TypeError):
                        pass
        return False
    except Exception:
        return False


def should_show_feedback_prompt(chat_id: str, message_text: str, has_tools: bool = False) -> bool:
    """Decide whether to show feedback UI after this turn."""
    if not _is_feedback_eligible(message_text, has_tools):
        return False
    if _is_feedback_snoozed(chat_id):
        return False
    with _feedback_eligibility_lock:
        count = _feedback_turn_counts.get(chat_id, 0) + 1
        _feedback_turn_counts[chat_id] = count
    # Always prompt on first eligible turn; afterward at random rate
    if count == 1:
        return True
    import random
    return random.random() < float(settings.get(tg_settings.FEEDBACK_PROMPT_RATE))


def submit_feedback_to_archive(
    session_id: str,
    interaction_id: str = "",
    quality_label: str = "mixed",
    quality_score: int = None,
    feedback_text: str = "",
    tags: list = None,
) -> bool:
    """Submit a feedback grade to Archive via Hub routing."""
    try:
        body = {
            "session_id": session_id,
            "interaction_id": interaction_id,
            "quality_label": quality_label,
        }
        if quality_score is not None:
            body["quality_score"] = quality_score
        if feedback_text:
            body["feedback_text"] = feedback_text
        if tags:
            body["tags"] = tags
        envelope = {
            "method": "POST",
            "headers": {},
            "query": {},
            "body": body,
            "timeout_seconds": 6,
        }
        resp = requests.post(
            FEEDBACK_ARCHIVE_URL,
            json=envelope,
            timeout=10,
        )
        return resp.status_code < 400
    except Exception:
        return False


def snooze_feedback(chat_id: str, days: int | None = None) -> str:
    """Save a snooze preference to Archive. Returns until-ISO string."""
    if days is None:
        days = int(settings.get(tg_settings.FEEDBACK_SNOOZE_DAYS))
    import datetime as _dt
    until = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=days)
    until_iso = until.isoformat()
    fact = f"feedback_prompting_paused_until={until_iso}"
    try:
        resp = requests.post(
            f"{HUB_API_URL}/route/archive/api/memory",
            json={
                "method": "POST",
                "headers": {},
                "query": {},
                "body": {
                    "domain": "controls",
                    "fact": fact,
                    "memory_class": "durable_user_preference",
                    "owner": str(chat_id),
                },
                "timeout_seconds": 8,
            },
            timeout=12,
        )
        if resp.status_code < 400:
            LOGGER.info(
                "event=feedback_snoozed chat_id=%s until=%s", chat_id, until_iso)
            return until_iso
    except Exception as exc:
        LOGGER.warning("event=feedback_snooze_failed error=%s", exc)
    return ""


_oracle_base_url: str | None = None


def _discover_oracle_base() -> str:
    """Discover Oracle's base_url from Hub registry. Cached after first lookup.

    Documented exception to the Hub-only policy: chat responses are NDJSON
    streams (typing frames, tokens) and the Hub route buffers whole responses,
    so Telegram streams from Oracle directly after discovering it via Hub."""
    global _oracle_base_url
    if _oracle_base_url:
        return _oracle_base_url
    try:
        # /registry/services: instant. (/status health-checks every service
        # sequentially and could take tens of seconds.)
        resp = requests.get(f"{HUB_API_URL}/registry/services", timeout=5)
        if resp.ok:
            services = resp.json().get("services", [])
            for svc in services:
                if svc.get("name") == "oracle":
                    _oracle_base_url = svc["base_url"].rstrip("/")
                    return _oracle_base_url
    except Exception:
        pass
    _oracle_base_url = "http://hestia_oracle:19004"
    return _oracle_base_url


def resolve_oracle_chat_url() -> str:
    """Chat uses Hub-discovered Oracle URL directly (NDJSON streaming)."""
    return f"{_discover_oracle_base()}/api/chat"


def resolve_oracle_document_url() -> str:
    """Document upload uses Hub-discovered Oracle URL directly (NDJSON streaming)."""
    return f"{_discover_oracle_base()}/api/chat/document"


def oracle_post(path: str, body: dict, timeout: float = 15, trace_id: str | None = None) -> tuple[int, dict]:
    """Non-streaming Oracle call via Hub route (Communication Policy).
    Returns (status_code, payload_dict); (0, {}) when Hub/Oracle unreachable."""
    headers = {"X-Trace-Id": str(trace_id).strip()} if str(trace_id or "").strip() else {}
    try:
        resp = requests.post(
            f"{HUB_API_URL}/route/oracle/{path.lstrip('/')}",
            json={"method": "POST", "headers": headers, "query": {}, "body": body,
                  "timeout_seconds": timeout},
            timeout=timeout + 5,
        )
        if resp.status_code != 200:
            return resp.status_code, {}
        routed = resp.json() or {}
        payload = routed.get("payload")
        return int(routed.get("status_code", 500)), payload if isinstance(payload, dict) else {}
    except Exception as exc:
        logging.getLogger("hestia_telegram").warning("event=oracle_post_failed path=%s error=%s", path, exc)
        return 0, {}


def get_session(chat_id: str) -> str:
    return session_store.get_session(STATE_FILE, str(chat_id))


def reset_session(chat_id: str):
    session_store.reset_session(STATE_FILE, str(chat_id))


def get_session_settings(chat_id: str) -> dict[str, Any]:
    """Local presentation settings + shared personal ones (tone, instructions: Themis)."""
    from telegram_bot.services import personal_settings
    return personal_settings.overlay(session_store.get_session_settings(SESSION_SETTINGS_FILE, str(chat_id)))


def set_session_setting(chat_id: str, key: str, value: str):
    from telegram_bot.services import personal_settings
    if key in personal_settings.KEYS:
        personal_settings.set_value(key, value)
        return
    session_store.set_session_setting(
        SESSION_SETTINGS_FILE, str(chat_id), key, value)


def reset_session_settings(chat_id: str):
    from telegram_bot.services import personal_settings
    session_store.reset_session_settings(SESSION_SETTINGS_FILE, str(chat_id))
    personal_settings.reset()


def build_client_instructions_for_chat(chat_id: str) -> str:
    return session_store.build_client_instructions_for_chat(
        SESSION_SETTINGS_FILE,
        client_instructions(),
        str(chat_id),
    )


def format_for_telegram(text: str) -> str:
    return message_format.format_for_telegram(text)


def build_delivery_messages(text: str, parse_mode: str = "HTML") -> tuple[list[str], str | None]:
    return message_format.build_delivery_messages(text, parse_mode)


def send_user_message(
    chat_id: str | int,
    text: str,
    parse_mode: str = "HTML",
    disable_web_page_preview: bool = True,
    reply_markup=None,
):
    """Send (split if long); returns the sent Message objects (last one carries reply_markup)."""
    messages, normalized_parse_mode = build_delivery_messages(text, parse_mode)
    sent: list = []
    if not messages:
        return sent

    LOGGER.debug(
        "event=send_user_message_chat_id_parts_parse_mode send_user_message | chat_id=%s parts=%d parse_mode=%s",
        chat_id,
        len(messages),
        normalized_parse_mode,
    )
    for i, part in enumerate(messages):
        if not str(part).strip():
            continue
        # Only attach reply_markup to the LAST message part
        _markup = reply_markup if i == len(messages) - 1 else None
        try:
            if normalized_parse_mode:
                msg = bot.send_message(
                    chat_id,
                    part,
                    parse_mode=normalized_parse_mode,
                    disable_web_page_preview=disable_web_page_preview,
                    reply_markup=_markup,
                )
            else:
                msg = bot.send_message(
                    chat_id,
                    part,
                    disable_web_page_preview=disable_web_page_preview,
                    reply_markup=_markup,
                )
        except Exception as exc:
            err_text = str(exc or "")
            is_parse_error = "can't parse entities" in err_text.lower()
            if not (normalized_parse_mode == "HTML" and is_parse_error):
                raise

            LOGGER.warning(
                "event=send_user_message_html_parse_error_fallback Parse error while sending HTML, retrying as plain text | chat_id=%s error=%s",
                chat_id,
                err_text,
            )
            fallback_text = message_format.html_to_plain_text(
                part) or tr("[content that can't be shown]")
            msg = bot.send_message(
                chat_id,
                fallback_text,
                disable_web_page_preview=disable_web_page_preview,
                reply_markup=_markup,
            )
        sent.append(msg)
    return sent
