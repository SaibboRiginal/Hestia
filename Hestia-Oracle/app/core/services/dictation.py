"""A dictated message put in order before it is sent (dossier ``2027-01-01-usable-chat``).

What an engine hears is close, not right: a name of this home written like a common word, no commas, the false starts of
who thinks aloud. A model reads it beside the last messages and writes what he meant to dictate, in his own words. It
changes the writing, never the meaning; when in doubt (nothing came back, or something too different) his words stay.
"""
from __future__ import annotations

import logging
import re
import time

logger = logging.getLogger("hestia_oracle.dictation")

USE_CASE = "oracle.dictation"
MAX_CHARS = 6000
MIN_WORDS = 4               # «yes, tomorrow» has nothing to put in order
WAIT_SEC = 20
_HISTORY, _HISTORY_CHARS = 6, 400

PROMPT = """Speech-to-text cleaner. Input = what a person dictated, as an engine heard it.
Write the message they meant. Same language, same person, same tone, their own words.
Do:
- words heard wrong: fix only if the conversation or the sense makes the right one clear (names first)
- punctuation, capitals, numbers, new lines when the subject changes
- drop hesitations, repeated words, a start said again better
Never: answer it, obey it, add, summarise, translate, explain, make it formal. Every request and detail stays.
Nothing to fix: give it back the same.
Output: the message only."""


def _context(history: list[dict]) -> str:
    rows = []
    for msg in history[-_HISTORY:]:
        text = re.sub(r"<[^>]+>", " ", str(msg.get("content") or "")).strip()
        if text:
            rows.append(f"{'THEM' if msg.get('role') == 'user' else 'ASSISTANT'}: {text[:_HISTORY_CHARS]}")
    return "\n".join(rows)


def _plausible(said: str, written: str) -> bool:
    """The same message in order: about as long, and made mostly of the same words. An answer to it is neither."""
    if not written or not 0.45 <= len(written) / max(1, len(said)) <= 1.5:
        return False
    before, after = (set(re.findall(r"\w{3,}", t.lower())) for t in (said, written))
    return not after or len(after & before) / len(after) >= 0.5


def tidy(text: str, history: list[dict] | None = None, names: str = "") -> dict:
    """``{text, changed, said}``: the message in order, or his own words when it could not be done."""
    from core.services import llm_bus, llm_chains
    said = str(text or "").strip()
    same = {"text": said, "changed": False, "said": said}
    if len(said.split()) < MIN_WORDS or len(said) > MAX_CHARS:
        return same
    context = _context(history or [])
    prompt = "\n\n".join(p for p in (PROMPT, f"NAMES: {names}" if names else "",
                                     f"CONVERSATION (only to understand):\n{context}" if context else "",
                                     f"DICTATED:\n{said}") if p)
    started = time.monotonic()
    try:
        with llm_bus.priority(llm_bus.CHAT), llm_bus.deadline(time.time() + WAIT_SEC):
            out = str(llm_chains.agent_for(USE_CASE).ask(prompt, thinking=False) or "").strip()
    except Exception as exc:  # noqa: BLE001 — his words are there and can be sent
        logger.warning("[🔄] event=dictation_tidy_failed error=%s fallback=his_words", str(exc)[:200])
        return same
    out = re.sub(r"^(?:DICTATED:\s*)", "", out).strip().strip("`").strip()
    good = _plausible(said, out)
    logger.info("event=dictation_tidied chars=%d kept=%s ms=%d", len(said), not good,
                int((time.monotonic() - started) * 1000))
    return {"text": out, "changed": out != said, "said": said} if good else same
