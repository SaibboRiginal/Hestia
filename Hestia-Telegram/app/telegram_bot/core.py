import os
import threading
import time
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
from telegram_bot import store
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
    return not stopped() and bool(allowed) and str(user_id) in allowed


# Lost phone or stolen account (dossier 2026-12-24-app-on-phone-and-tablet): the site stops this client, the bot obeys
# and tells nobody anything until the owner lets it back in from a recognised device. A file, so a restart keeps it.
STOPPED_FILE = os.getenv("TELEGRAM_STOPPED_FILE", "data/stopped")


_bot_name = ""


def bot_name() -> str:
    """The bot's @name without the @, asked once; "" while Telegram does not answer."""
    global _bot_name
    if not _bot_name and bot is not None:
        try:
            _bot_name = str(bot.get_me().username or "")
        except Exception as exc:  # noqa: BLE001
            logger.warning("[🔄] event=telegram_name_unknown error=%s", type(exc).__name__)
    return _bot_name


def stopped() -> bool:
    return os.path.exists(STOPPED_FILE)


def set_stopped(value: bool) -> None:
    if value:
        os.makedirs(os.path.dirname(STOPPED_FILE) or ".", exist_ok=True)
        with open(STOPPED_FILE, "w", encoding="utf-8"):
            pass
    elif os.path.exists(STOPPED_FILE):
        os.remove(STOPPED_FILE)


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

# An answer keeps its thread until it ends: with the library's two, a long one and an action would freeze every button.
logger = logging.getLogger("hestia_telegram.core")


class Bot(telebot.TeleBot):
    def get_updates(self, offset=None, limit=None, timeout=20, allowed_updates=None, long_polling_timeout=20):
        """Like the library's, but one update it cannot read (a new kind of Telegram message) does not stop the others:
        read all together, that one would come back at every call and the bot would never answer again."""
        out = []
        for raw in apihelper.get_updates(self.token, offset=offset, limit=limit, timeout=timeout, allowed_updates=allowed_updates,
                                         long_polling_timeout=long_polling_timeout):
            try:
                out.append(telebot.types.Update.de_json(raw))
            except Exception as exc:  # noqa: BLE001 - whatever is inside, its number still has to go forward
                logger.warning("[🔄] event=telegram_update_unreadable kinds=%s error=%s fallback=say_so",
                               ",".join(k for k in raw if k != "update_id"), exc)
                out.append(telebot.types.Update.de_json({"update_id": raw["update_id"]}))
                self._say_unreadable(raw.get("message") or {})
        return out

    def _say_unreadable(self, message: dict) -> None:
        chat, sender = (message.get("chat") or {}).get("id"), (message.get("from") or {}).get("id")
        if chat and is_allowed_user(sender):
            try:
                self.send_message(chat, tr(UNREADABLE_TEXT))
            except Exception as exc:  # noqa: BLE001
                logger.warning("event=telegram_unreadable_notice_failed error=%s", exc)


UNREADABLE_TEXT = "I can't open this kind of message: write me what you need, or send me a photo of it."
bot = Bot(TELEGRAM_TOKEN, num_threads=8)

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
    """Whether the owner asked not to be asked for a rating for some days (state of this client, not a memory)."""
    import datetime as _dt
    try:
        until = _dt.datetime.fromisoformat(store.quiet_until(chat_id))
    except ValueError:
        return False
    return until > _dt.datetime.now(_dt.timezone.utc)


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
        return resp.status_code < 400 and int((resp.json() or {}).get("status_code") or 500) < 400
    except Exception:
        return False


def snooze_feedback(chat_id: str, days: int | None = None) -> str:
    """No rating asked for some days. Returns until-ISO string."""
    if days is None:
        days = int(settings.get(tg_settings.FEEDBACK_SNOOZE_DAYS))
    import datetime as _dt
    until = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=days)
    until_iso = until.isoformat()
    store.set_quiet_until(chat_id, until_iso)
    LOGGER.info("event=feedback_snoozed chat_id=%s until=%s", chat_id, until_iso)
    return until_iso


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


def set_session_setting(chat_id: str, key: str, value: str) -> bool:
    """False when it was not saved (a personal setting lives in the central ones, which may not answer)."""
    from telegram_bot.services import personal_settings
    if key in personal_settings.KEYS:
        return personal_settings.set_value(key, value)
    session_store.set_session_setting(
        SESSION_SETTINGS_FILE, str(chat_id), key, value)
    return True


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


def _send(chat_id, text: str, **kwargs):
    """``send_message``, waiting as long as Telegram says when it asks to slow down (a list of many messages)."""
    for attempt in range(3):
        try:
            return bot.send_message(chat_id, text, **kwargs)
        except apihelper.ApiTelegramException as exc:
            if exc.error_code != 429 or attempt == 2:
                raise
            wait = ((exc.result_json or {}).get("parameters") or {}).get("retry_after") or 2
            LOGGER.info("[🔄] event=telegram_slow_down chat_id=%s wait_s=%s", chat_id, wait)
            time.sleep(min(float(wait), 30) + 0.5)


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
    messages = [part for part in messages if str(part).strip()]    # the last one carries the buttons
    if not messages:
        return sent

    LOGGER.debug(
        "event=send_user_message_chat_id_parts_parse_mode send_user_message | chat_id=%s parts=%d parse_mode=%s",
        chat_id,
        len(messages),
        normalized_parse_mode,
    )
    for i, part in enumerate(messages):
        # Only attach reply_markup to the LAST message part
        _markup = reply_markup if i == len(messages) - 1 else None
        try:
            if normalized_parse_mode:
                msg = _send(
                    chat_id,
                    part,
                    parse_mode=normalized_parse_mode,
                    disable_web_page_preview=disable_web_page_preview,
                    reply_markup=_markup,
                )
            else:
                msg = _send(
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
            msg = _send(
                chat_id,
                fallback_text,
                disable_web_page_preview=disable_web_page_preview,
                reply_markup=_markup,
            )
        sent.append(msg)
    return sent
