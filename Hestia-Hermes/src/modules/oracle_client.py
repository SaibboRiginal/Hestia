"""Oracle client for Hermes — narrate batched entity events via Oracle LLM."""
from __future__ import annotations

import json
import logging
import os
import re

import requests

logger = logging.getLogger("hestia_hermes.oracle")

_HUB_API_URL = os.getenv(
    "HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")
_SESSION_ID = "hermes-narration"


_KEPT_TAGS = {"a", "b", "strong", "i", "em", "u", "s", "code", "pre", "blockquote"}


def message_html(text: str) -> str:
    """The HTML a notification may hold: links and bold. Models also write pages (<p>, <ul>, <h2>) and code fences:
    blocks become lines, any other tag goes away and its words stay."""
    out = re.sub(r"^```(?:html)?\s*|```$", "", str(text or "").strip())
    out = re.sub(r"<br\s*/?>", "\n", out, flags=re.IGNORECASE)
    out = re.sub(r"<li\b[^>]*>", "\n• ", out, flags=re.IGNORECASE)
    out = re.sub(r"<h[1-6]\b[^>]*>(.*?)</h[1-6]\s*>", r"\n<b>\1</b>\n", out, flags=re.IGNORECASE | re.DOTALL)
    out = re.sub(r"</(?:p|div|ul|ol)\s*>", "\n\n", out, flags=re.IGNORECASE)
    out = re.sub(r"</?([a-z][a-z0-9-]*)\b[^>]*>",
                 lambda m: m.group(0) if m.group(1).lower() in _KEPT_TAGS else "", out, flags=re.IGNORECASE)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"(?<![ \t])[ \t]+\n", "\n", out)).strip()


def narrate(prompt: str) -> str:
    """Ask Oracle to write a message from *prompt*; "" if Oracle fails.

    ``voice: true``: the text is for the owner, so Oracle writes it as the assistant (name, she/he, style: its
    own system prompt). The prompt here carries only what to say, the data and the format Hermes delivers.

    Uses the plain generation endpoint: narration needs no classifier, tools
    or chat history (the full /api/chat pipeline was slow and burned context).
    """
    try:
        resp = requests.post(
            f"{_HUB_API_URL}/route/oracle/api/llm/generate",
            json={"method": "POST", "headers": {}, "query": {},
                  "body": {"prompt": prompt, "voice": True}, "timeout_seconds": 60},
            timeout=62,
        )
        if resp.status_code >= 400:
            logger.warning(
                "event=oracle_narration_returned_status Oracle narration returned status %s", resp.status_code)
            return ""
        routed = resp.json() if resp.content else {}
        if int((routed or {}).get("status_code", 500)) >= 400:
            logger.warning("event=oracle_narration_non_success status=%s", routed.get("status_code"))
            return ""
        payload = routed.get("payload") if isinstance(routed, dict) else {}
        if isinstance(payload, dict):
            return message_html(payload.get("response") or "")
        return message_html(payload or "")
    except Exception as exc:
        logger.warning("event=oracle_narration_failed Oracle narration failed: %s", exc)
        return ""
