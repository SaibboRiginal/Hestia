"""Turn guards: fixed rules in code around the write tools of one chat turn, whatever the model decides.

The prompt asks the model to behave; a small model (or a big one on a bad day) does not always do it. These rules
do not depend on the model (bench with real and small models, 2026-10-30, docs/work/2026-10-30-real-ai-gemini):

1. A question or a request for advice changes nothing: write tools are refused (settings_propose and
   forge_develop excepted: they only propose, the user confirms).
2. One thing, one place: once a module stored what the user said, memory.save does not copy it (unless the user
   said «remember»).
3. Deleting or cancelling needs the user's own words for it (delete, remove, cancel… in any language), or their yes
   to a question of the assistant about it. A tool that asks the owner by itself, or behind a confirmation card
   (``confirmations.gate``), is not refused: the owner decides on the card, whatever words they used.
4. forge_develop starts only when the user asked to build something or said yes to the proposal.
5. At most ``MAX_WRITES`` writes per turn: more is a runaway loop, the model asks first.

A refused call returns ``(False, "BLOCKED: …")``: the model reads why and answers the user. The tool log marks
it ``refused``: no «failed» notice to the user, nothing was tried. On a question a write tool called with no
values passes: on read-or-write tools (food_diet) that is a read.
"""
from __future__ import annotations

import logging
import re

from hestia_common.i18n import word_regex

from core.services.memory_intent import asks_to_remember, has_deprecate_intent, has_write_intent

logger = logging.getLogger(f"hestia_oracle.{__name__}")

MAX_WRITES = 6
PROPOSE_ONLY = frozenset({"settings_propose", "models_choose", "forge_develop", "ask_user"})
MEMORY_TOOLS = frozenset({"memory.save", "memory.forget"})

# Words of the owner in every language with a words file (hestia_common.i18n.words, docs/LANGUAGES.md).
_ADVICE = word_regex(r"\b(?:{0})\w*", "oracle.advice")
_DESTRUCTIVE_NAME = re.compile(r"(delete|remove|cancel|unsubscribe|unlink|forget)", re.IGNORECASE)  # tool names
_DESTRUCTIVE_ASK = word_regex(r"\b(?:{0})\w*", "oracle.delete_ask")
_BUILD_ASK = word_regex(r"\b(?:{0})\w*", "oracle.build_ask")
_YES = word_regex(r"^\s*(?:{0})\b[\s!.]*", "common.yes")


def is_question_or_advice(message: str) -> bool:
    """A question or a request for advice, with no word asking to change something."""
    text = str(message or "").strip()
    if not text or has_write_intent(text):
        return False
    return text.endswith("?") or bool(_ADVICE.search(text))


def _has_values(params: dict | None) -> bool:
    return any(v not in (None, "", [], {}) for v in (params or {}).values())


class TurnGuards:
    """State of one turn; ``check(tool)`` → None (go on) or the reason the call is refused."""

    def __init__(self, user_message: str, asked: str = ""):
        """*asked*: the assistant's previous message; a «yes» to its question about deleting is the user's word."""
        self.message = str(user_message or "")
        self.question = is_question_or_advice(self.message)
        self.remember = asks_to_remember(self.message)
        self.delete_ok = (bool(_DESTRUCTIVE_ASK.search(self.message)) or has_deprecate_intent(self.message)
                          or bool(_YES.match(self.message) and _DESTRUCTIVE_ASK.search(str(asked or ""))))
        self.build_ok = bool(_BUILD_ASK.search(self.message)) or bool(_YES.match(self.message))
        self.module_writes = 0
        self.writes = 0

    def check(self, tool, params: dict | None = None) -> str | None:
        name = str(getattr(tool, "name", "") or "")
        if not getattr(tool, "writes", False) and name != "forge_develop":
            return None
        if name == "forge_develop" and not self.build_ok:
            return ("BLOCKED: first ask the user if they really want this feature built (ask_user, "
                    "confirm) and call forge_develop only after yes.")
        if name in PROPOSE_ONLY:
            return None
        if self.question and _has_values(params):   # a write tool with no values only reads (food_diet)
            return ("BLOCKED: the user asked a question or advice, not to save or change "
                    "anything. Answer without writing.")
        if _DESTRUCTIVE_NAME.search(name) and name != "memory.forget" and not self.delete_ok \
                and not getattr(tool, "asks_owner", False):
            return "BLOCKED: the user did not ask to delete or cancel anything. Don't."
        if name == "memory.save" and self.module_writes and not self.remember:
            return ("ALREADY DONE if it is what this turn's action saved: no copy in memory. If it is another thing they asked "
                    "(shopping, expense, calendar…), it is NOT saved yet: call its own tool now. Otherwise answer.")
        if self.writes >= MAX_WRITES:
            return (f"BLOCKED: already {MAX_WRITES} changes this turn. Stop and ask the user whether "
                    "to go on.")
        return None

    def done(self, tool, ok: bool) -> None:
        name = str(getattr(tool, "name", "") or "")
        if not ok or not getattr(tool, "writes", False):
            return
        self.writes += 1
        if name not in MEMORY_TOOLS:
            self.module_writes += 1

    def wrap(self, tools: list) -> None:
        """Put the guard in front of every tool handler of the turn."""
        for t in tools:
            t.handler = self._guarded(t, t.handler)

    def _guarded(self, tool, handler):
        def run(**kw):
            reason = self.check(tool, kw)
            if reason:
                logger.info("[🔄] event=turn_guard_refused tool=%s reason=%s", tool.name, reason[:60])
                if reason.startswith("ALREADY"):   # nothing to do, not a failure: no «Done», no «failed»
                    return True, {"already_known": True, "note": reason}
                return False, reason
            ok, out = handler(**kw)
            self.done(tool, bool(ok))
            return ok, out
        return run

