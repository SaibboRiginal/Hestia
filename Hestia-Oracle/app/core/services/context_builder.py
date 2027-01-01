import json
import logging
from typing import Any

from core.services import prompt_config

logger = logging.getLogger(f"hestia_oracle.{__name__}")

# Limits and compaction thresholds are central settings (oracle.context.*), read at use time.


def _settings():
    from core.services import oracle_settings  # lazy: settings import the provider registry
    return oracle_settings

# ── Protected content classes (must NOT be lossy-summarised) ──────────────────
# These role+content patterns are extracted before compaction and preserved
# as structured state, not prose.
_PROTECTED_PREFIXES = (
    "[PREFERENCE]",
    "[SUBSCRIPTION]",
    "[COMMITMENT]",
    "[QUESTION]",
    "[CORRECTION]",
    "[PINNED]",
    "[PROTECTED_FACTS]",
)
# Rows written by the compaction (role «system»): they stand for the older part of the conversation.
SUMMARY_MARK = "[COMPACTED_MEMORY]"
PROTECTED_MARK = "[PROTECTED_FACTS]"
SUMMARY_CHARS = 4000    # a summary is short already: never cut like an old message


class ContextBuilder:
    """Builds prompts from history and module data.

    Limits passed to the constructor are fixed (tests); ``None`` = the live setting.
    """

    def __init__(
        self,
        max_history_messages: int | None = None,
        max_history_chars: int | None = None,
        max_entities_in_context: int | None = None,
        max_field_chars: int | None = None,
    ):
        self._fixed = {"max_history_messages": max_history_messages, "max_history_chars": max_history_chars,
                       "max_entities_in_context": max_entities_in_context, "max_field_chars": max_field_chars}
        # session -> id of the first message of its history window (see stable_window)
        self._window_start: dict[str, Any] = {}

    def _limit(self, name: str, key: str) -> int:
        fixed = self._fixed.get(name)
        return int(fixed) if fixed is not None else _settings().get_int(key, 1)

    @property
    def max_history_messages(self) -> int:
        return self._limit("max_history_messages", _settings().HISTORY_LIMIT)

    @property
    def max_history_chars(self) -> int:
        return self._limit("max_history_chars", _settings().HISTORY_CHAR_LIMIT)

    @property
    def max_entities_in_context(self) -> int:
        return self._limit("max_entities_in_context", _settings().ENTITIES_LIMIT)

    @property
    def max_field_chars(self) -> int:
        return self._limit("max_field_chars", _settings().FIELD_CHAR_LIMIT)

    @property
    def history_step(self) -> int:
        return max(1, self.max_history_messages // 2)

    @property
    def history_fetch_limit(self) -> int:
        """Messages to load for the hot path: the window plus room to grow before it moves."""
        return self.max_history_messages + self.history_step

    def stable_window(self, history_data: list, session_id: str | None) -> list:
        """History window that only grows between jumps, instead of sliding every turn.

        A sliding "last N" window changes the start of the history block each turn, so the model
        server can reuse nothing after the system prompt. Here the start stays on the same message
        until the window reaches N + N/2 messages, then jumps to the last N (prompt-cache friendly).
        """
        limit = self.max_history_messages
        if not session_id or not history_data or any(not isinstance(m, dict) or "id" not in m
                                                     for m in history_data):
            return history_data[-limit:] if limit else []
        ids = [m["id"] for m in history_data]
        start_id = self._window_start.get(session_id)
        if start_id in ids:
            idx = ids.index(start_id)
            if len(ids) - idx <= limit + self.history_step:
                return history_data[idx:]
        idx = max(0, len(ids) - limit)
        if len(self._window_start) > 500:  # bounded: forget the oldest sessions
            self._window_start.pop(next(iter(self._window_start)))
        self._window_start[session_id] = ids[idx]
        return history_data[idx:]

    def truncate(self, value: Any, max_len: int) -> str:
        clean = str(value).strip()
        if len(clean) <= max_len:
            return clean
        return clean[: max_len - 1] + "…"

    def compact_history(self, history_data: list, session_id: str | None = None) -> str:
        if not history_data:
            return ""

        # The summary of the older part stays on top whatever the window: outside of it nothing else remembers them.
        summaries = [m for m in history_data if self.is_summary(m)]
        history_data = [m for m in history_data if not self.is_summary(m)]
        trimmed = (self.stable_window(history_data, session_id) if session_id
                   else history_data[-self.max_history_messages:])
        lines = [f"(Earlier in this conversation) {self.truncate(m.get('content', ''), SUMMARY_CHARS)}"
                 for m in summaries]
        her = prompt_config.assistant_label()
        for message in trimmed:
            is_user = message.get("role") == "user"
            role = "User" if is_user else her
            content = self.truncate(message.get(
                "content", ""), self.max_history_chars)
            # Each message of the owner carries when it was written: «yesterday», «this morning», a gap of days
            # between two messages are then facts the model can see, not guesses.
            stamp = self.message_stamp(message.get("timestamp")) if is_user else ""
            lines.append(f"{role}{' ' + stamp if stamp else ''}: {content}")

        return "--- PREVIOUS CONVERSATION ---\n" + "\n".join(lines) + "\n\n"

    @staticmethod
    def is_summary(message) -> bool:
        return isinstance(message, dict) and message.get("role") == "system"

    @staticmethod
    def message_stamp(timestamp) -> str:
        """``[Thu 6 Nov 21:14]`` in the owner's time zone (empty when the message has no readable time). Fixed
        English names: the text is for the model and must not change with the machine's locale."""
        if not timestamp:
            return ""
        try:
            from datetime import datetime, timezone
            from core.services.awareness import _tz
            at = timestamp if isinstance(timestamp, datetime) else datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
            if at.tzinfo is None:
                at = at.replace(tzinfo=timezone.utc)
            at = at.astimezone(_tz())
            days = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
            months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
            return f"[{days[at.weekday()]} {at.day} {months[at.month - 1]} {at:%H:%M}]"
        except Exception:
            return ""

    def compact_entity(self, entity: dict) -> dict:
        compact = {}

        priority_keys = [
            "id",
            "entity_id",
            "url",
            "name",
            "title",
            "type",
            "category",
            "status",
            "score",
            "summary",
            "description",
        ]

        for key in priority_keys:
            if key in entity and entity[key] is not None:
                value = entity[key]
                compact[key] = self.truncate(
                    value, self.max_field_chars) if isinstance(value, str) else value

        primitive_count = 0
        for key, value in entity.items():
            if key in compact:
                continue
            if isinstance(value, (str, int, float, bool)) or value is None:
                compact[key] = self.truncate(
                    value, self.max_field_chars) if isinstance(value, str) else value
                primitive_count += 1
                if primitive_count >= 8:
                    break

        nested_count = 0
        for key, value in entity.items():
            if key in compact:
                continue
            if isinstance(value, dict):
                nested_obj = {}
                nested_field_count = 0
                for nested_key, nested_value in value.items():
                    if isinstance(nested_value, (str, int, float, bool)) or nested_value is None:
                        nested_obj[nested_key] = (
                            self.truncate(nested_value, self.max_field_chars)
                            if isinstance(nested_value, str)
                            else nested_value
                        )
                        nested_field_count += 1
                        if nested_field_count >= 8:
                            break
                if nested_obj:
                    compact[key] = nested_obj
                    nested_count += 1
                    if nested_count >= 2:
                        break

        return compact if compact else {"record": self.truncate(entity, self.max_field_chars)}

    def compact_entities_for_prompt(self, entities: list[dict]) -> str:
        if not entities:
            return "DATABASE_RESPONSE: No records found."
        compact_entities = [self.compact_entity(
            entity) for entity in entities[: self.max_entities_in_context]]
        return json.dumps(compact_entities, ensure_ascii=False, separators=(",", ":"))   # no indent: spaces are tokens

    def build_analysis_prompt(
        self,
        preference_facts: list[str],
        valid_domains: list[str],
        active_filters: dict,
        filters_gt: dict,
        filters_lt: dict,
        sort_by: str | None,
        sort_order: str,
        formatted_context: str,
        history_text: str,
        user_message: str,
        current_datetime_context: str | None = None,
    ) -> str:
        pref_text = "\n".join([f"- {fact}" for fact in preference_facts]
                              ) if preference_facts else "None."
        route_metadata = {
            "domains": valid_domains,
            "filters": active_filters,
            "filters_gt": filters_gt,
            "filters_lt": filters_lt,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }

        datetime_section = (
            f"CURRENT_DATETIME_CONTEXT:\n{str(current_datetime_context or '').strip()}\n\n"
            if str(current_datetime_context or "").strip()
            else ""
        )

        return (
            f"{datetime_section}"
            f"USER_PREFERENCES:\n{pref_text}\n\n"
            f"ROUTE_METADATA:\n{json.dumps(route_metadata, ensure_ascii=False)}\n\n"
            f"CONTEXT_DATA_RECORDS:\n{formatted_context}\n\n"
            f"{history_text}USER_QUESTION: {user_message}"
        )

    # ── Context compaction ────────────────────────────────────────────────────

    def needs_compaction(self, history_data: list) -> bool:
        """Return True when history is long enough to warrant background compaction."""
        return len(history_data) >= _settings().get_int(_settings().COMPACT_TRIGGER, 1)

    def extract_protected_messages(self, history_data: list) -> list[dict]:
        """Extract messages containing protected content (must not be lossy-summarised).

        Protected messages include anything tagged with a known prefix in their
        content (preferences, subscriptions, commitments, unresolved questions,
        corrections, pinned entities).
        """
        protected = []
        for msg in history_data:
            content = str(msg.get("content", ""))
            if any(content.startswith(pfx) for pfx in _PROTECTED_PREFIXES):
                protected.append(msg)
        return protected

    def build_compaction_prompt(self, history_to_compact: list) -> str:
        """Build the scribe prompt for summarising old history segments."""
        lines = []
        her = prompt_config.assistant_label()
        for msg in history_to_compact:
            role = "User" if msg.get("role") == "user" else "Earlier" if self.is_summary(msg) else her
            lines.append(f"{role}: {msg.get('content', '')}")
        history_text = "\n".join(lines)

        return prompt_config.prompt(
            "memory_compactor_template",
            history_text=history_text,
        )

    def run_background_compaction(
        self,
        session_id: str,
        history_data: list,
        scribe_agent,
        hub_client,
        force: bool = False,
    ) -> bool:
        """Put a summary in place of the old part of the conversation. True when done, False when skipped.

        The scribe model summarises everything but the last messages (protected ones are copied as they are), then
        Archive swaps them in one step: they leave the model's context but stay in the chat the owner reopens. When the
        model or Archive fails nothing changes, and the next turn tries again. ``force`` skips the length check.
        """
        if not force and not self.needs_compaction(history_data):
            return False
        keep = _settings().get_int(_settings().COMPACT_KEEP, 1)
        old_segment = [m for m in history_data[:-keep] if isinstance(m, dict) and m.get("id") is not None]
        if all(self.is_summary(m) for m in old_segment):   # nothing new to summarise
            return False

        protected = self.extract_protected_messages(old_segment)
        compactable = [m for m in old_segment if m not in protected]
        texts = []
        if protected:
            texts.append(PROTECTED_MARK + "\n" + "\n".join(
                str(m.get("content", "")).removeprefix(PROTECTED_MARK).strip() if self.is_summary(m)
                else f"{m.get('role', '?')}: {m.get('content', '')}" for m in protected))
        if compactable:
            try:
                from core.services import background_jobs
                with background_jobs.about("compaction"):
                    summary = str(scribe_agent.ask(self.build_compaction_prompt(compactable)) or "").strip()
            except Exception as exc:
                logger.warning("[🔄] event=compaction_scribe_call_failed session=%s error=%s fallback=unchanged",
                               session_id, exc)
                return False
            if not summary:
                logger.warning("[🔄] event=compaction_empty_summary session=%s fallback=unchanged", session_id)
                return False
            texts.append(f"{SUMMARY_MARK}\n{summary}")
        try:
            hub_client.post(f"/chat/history/{session_id}/compact",
                            {"ids": [m["id"] for m in old_segment], "texts": texts})
        except Exception as exc:
            logger.warning("[🔄] event=compaction_persistence_failed session=%s error=%s fallback=unchanged",
                           session_id, exc)
            return False
        logger.info("event=context_compacted session=%s old=%d protected=%d summary_len=%d recent=%d", session_id,
                    len(old_segment), len(protected), sum(map(len, texts)), len(history_data) - len(old_segment))
        return True
