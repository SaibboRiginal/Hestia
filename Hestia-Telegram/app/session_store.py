import json
import os
import threading
import uuid
from typing import Any

_lock = threading.RLock()        # the bot answers from several threads: one reads and writes the files at a time


def _write(path: str, content: dict) -> None:
    """Whole file or nothing: a half-written one read as «no conversations» would lose them all."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(f"{path}.tmp", "w") as handle:
        json.dump(content, handle, indent=4)
    os.replace(f"{path}.tmp", path)


def load_sessions(state_file: str) -> dict[str, str]:
    if os.path.exists(state_file):
        try:
            with open(state_file, "r") as handle:
                return json.load(handle)
        except json.JSONDecodeError:
            return {}
    return {}


def save_sessions(state_file: str, sessions: dict[str, str]):
    _write(state_file, sessions)


def get_session(state_file: str, chat_id: str) -> str:
    normalized_chat_id = str(chat_id)
    with _lock:
        sessions = load_sessions(state_file)
        if normalized_chat_id not in sessions:
            sessions[normalized_chat_id] = str(uuid.uuid4())
            save_sessions(state_file, sessions)
        return sessions[normalized_chat_id]


def reset_session(state_file: str, chat_id: str):
    normalized_chat_id = str(chat_id)
    with _lock:
        sessions = load_sessions(state_file)
        sessions[normalized_chat_id] = str(uuid.uuid4())
        save_sessions(state_file, sessions)


def load_session_settings(settings_file: str) -> dict[str, dict[str, Any]]:
    if os.path.exists(settings_file):
        try:
            with open(settings_file, "r") as handle:
                return json.load(handle)
        except json.JSONDecodeError:
            return {}
    return {}


def save_session_settings(settings_file: str, settings: dict[str, dict[str, Any]]):
    _write(settings_file, settings)


def get_session_settings(settings_file: str, chat_id: str) -> dict[str, Any]:
    all_settings = load_session_settings(settings_file)
    return all_settings.get(str(chat_id), {})


def set_session_setting(settings_file: str, chat_id: str, key: str, value: str):
    normalized_key = str(key or "").strip().lower()
    normalized_value = str(value or "").strip()
    if not normalized_key:
        return

    with _lock:
        all_settings = load_session_settings(settings_file)
        chat_settings = all_settings.get(str(chat_id), {})
        chat_settings[normalized_key] = normalized_value
        all_settings[str(chat_id)] = chat_settings
        save_session_settings(settings_file, all_settings)


def reset_session_settings(settings_file: str, chat_id: str):
    with _lock:
        all_settings = load_session_settings(settings_file)
        if str(chat_id) in all_settings:
            all_settings.pop(str(chat_id), None)
            save_session_settings(settings_file, all_settings)


def build_client_instructions_for_chat(settings_file: str, base_instructions: str, chat_id: str) -> str:
    """Telegram's presentation contract only. Tone and personal instructions are central
    settings (oracle.chat.*) that Oracle applies itself for client "telegram"; UI-only
    settings (reasoning display, notices…) are never sent."""
    return str(base_instructions or "").strip()
