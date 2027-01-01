"""Athena Memory Consolidator — daily per-user memory analysis.

Runs once per day inside the agenda window "athena.consolidation" (Chronos). For each active user:
  1. Reads chat history since last consolidation from Archive
  2. Calls Oracle LLM to extract durable facts and detect patterns
  3. Cross-session consolidation: conflict detection, reinforcement, decay
  4. Writes consolidated memories to Archive
  5. Publishes insights as Athena hints to Oracle

Cindy 8 (dossier docs/work/2026-10-24-whole-cindy-brainstorm W3): no new message of the owner since the last
run → no model call; a new fact must cite the owner's exact words (``quote``, checked against the messages);
every change goes to the learning log with before/after so the owner can undo it (``learning.py``).
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from . import athena_settings as S
from .athena_settings import get_int
from .learning import Learning, _norm, quote_found
from hestia_common.i18n import t as tr  # fixed texts in the owner's language

logger = logging.getLogger("hestia_athena.consolidator")

DECAY_FLOOR = 0.2     # the least a preference can weigh: last in the list, still there

# ── Config ──────────────────────────────────────────────────────────────────

# Default agenda window (Chronos, key "athena.consolidation"): registered by the runtime,
# the user moves/skips it there. Used here only as fallback when Chronos is unreachable.
CONSOLIDATION_WINDOW_DEFAULT = (3, 5)   # 03:00–05:00
# Tunables are central settings (Themis): athena_settings MEMORY_* keys, read at use time.

def _after(value: Any, since: datetime) -> bool:
    """A message without a readable time counts as new."""
    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return True
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)) >= since


class MemoryConsolidator:
    """Daily per-user memory analysis and consolidation."""

    def __init__(self, hub_api_url: str):
        self._hub_url = hub_api_url.rstrip("/")
        # Archive endpoints live under /api (chat history, memory); the old
        # "/route/archive" base made every call 404.
        self._archive_route = f"{self._hub_url}/route/archive/api"
        self._oracle_route = f"{self._hub_url}/route/oracle"
        self._last_consolidation: dict[str, float] = {}  # session_id → timestamp
        self.learning = Learning(self._hub_url)
        self._session = ""

    # ── Scheduling ──────────────────────────────────────────────────────────

    def should_run(self) -> bool:
        """Return True if we're within the configured consolidation window."""
        now = datetime.now()
        start, end = CONSOLIDATION_WINDOW_DEFAULT
        return start <= now.hour < end

    def get_active_sessions(self) -> list[str] | None:
        """Session IDs with activity in the last N days (None = not readable now)."""
        try:
            since = (datetime.now() - timedelta(days=get_int(S.MEMORY_ACTIVE_DAYS))).isoformat()
            resp = requests.get(
                f"{self._archive_route}/chat/sessions",
                params={"since": since},
                timeout=10,
            )
            routed = resp.json() if resp.status_code == 200 else {}
            if resp.status_code != 200 or (isinstance(routed, dict) and int(routed.get("status_code", 200)) >= 400):
                return None
            payload = routed.get("payload", routed) if isinstance(routed, dict) else routed
            sessions = payload if isinstance(payload, list) else payload.get("sessions", [])
            return [s for s in sessions if isinstance(s, str)]
        except Exception as exc:
            logger.warning("event=consolidator_get_sessions_failed error=%s", exc)
            return None

    def needs_consolidation(self, session_id: str) -> bool:
        """Check if enough time has passed since last consolidation for this session."""
        last = self._last_consolidation.get(session_id, 0)
        return (time.time() - last) > (get_int(S.MEMORY_LOOKBACK_HOURS) * 3600)

    # ── Consolidation ───────────────────────────────────────────────────────

    def consolidate(self, session_id: str) -> dict[str, Any]:
        """Run full consolidation for one user session. Returns summary dict."""
        self._last_consolidation[session_id] = time.time()
        result = {
            "session_id": session_id,
            "timestamp": datetime.now().isoformat(),
            "facts_extracted": 0,
            "conflicts_detected": 0,
            "patterns_reinforced": 0,
            "preferences_decayed": 0,
        }

        try:
            # 1. Read chat history since last consolidation
            messages = self._fetch_chat_history(session_id)
            if not messages:
                return result
            since = datetime.now(timezone.utc) - timedelta(hours=get_int(S.MEMORY_LOOKBACK_HOURS))
            fresh = [m for m in messages if m.get("role") == "user" and _after(m.get("timestamp"), since)]
            if not fresh:
                logger.info("event=consolidator_skipped session=%s reason=no_new_user_turns", session_id)
                result["skipped"] = "no_new_user_turns"
                return result
            self._session = session_id
            user_texts = [str(m.get("content") or "") for m in messages if m.get("role") == "user"]

            # 2. Read existing active memories
            existing_memories = self._fetch_active_memories()

            # 3. Call Oracle LLM for extraction + analysis
            analysis = self._analyze_with_oracle(session_id, messages, existing_memories)
            if not isinstance(analysis, dict):
                result["failed"] = True          # model away or unreadable: tried again while the window is open
                return result

            # 4. Process extracted facts
            facts = analysis.get("facts", [])
            saved_facts: list[str] = []
            known = {_norm(m.get("fact")) for m in existing_memories}
            for fact in facts:
                if not isinstance(fact, dict) or not _norm(fact.get("fact")):
                    continue
                if _norm(fact.get("fact")) in known:      # the model sees only the latest memories
                    continue
                known.add(_norm(fact.get("fact")))
                if not quote_found(str(fact.get("quote") or ""), user_texts):
                    logger.info("event=consolidator_fact_dropped reason=no_exact_quote session=%s", session_id)
                    result["facts_unquoted"] = result.get("facts_unquoted", 0) + 1
                    continue
                if self._save_memory(session_id, fact):
                    result["facts_extracted"] += 1
                    saved_facts.append(str(fact.get("fact") or ""))

            # 5. Detect and resolve conflicts (only real memories, only for a new fact really saved)
            conflicts = analysis.get("conflicts", [])
            existing_ids = {str(m.get("id")) for m in existing_memories if m.get("id") is not None}
            for conflict in conflicts:
                if isinstance(conflict, dict) and self._resolve_conflict(conflict, existing_ids, saved_facts):
                    result["conflicts_detected"] += 1

            # 6. Reinforce repeated patterns (weight of the memory that already says it)
            patterns = analysis.get("patterns", [])
            for pattern in patterns:
                if isinstance(pattern, dict) and self._reinforce_pattern(pattern, existing_memories):
                    result["patterns_reinforced"] += 1

            # 7. Decay old unused preferences
            decayed = self._decay_old_preferences(existing_memories)
            result["preferences_decayed"] = decayed

            # 8. Publish hint to Oracle
            if result["facts_extracted"] > 0 or result["conflicts_detected"] > 0:
                self._publish_hint(session_id, analysis)

        except Exception as exc:
            logger.warning("event=consolidator_session_failed session=%s error=%s", session_id, exc)
            result["failed"] = True

        return result

    # ── Private helpers ─────────────────────────────────────────────────────

    def _read_archive(self, path: str, params: dict) -> list[dict]:
        """Raises when the archive does not answer: «nothing written» and «not readable now» are not the same, the
        session is tried again (``consolidate`` marks it failed)."""
        resp = requests.get(f"{self._archive_route}/{path}", params=params, timeout=10)
        payload = resp.json() if resp.content else {}
        if resp.status_code >= 400 or (isinstance(payload, dict) and int(payload.get("status_code") or 200) >= 400):
            raise RuntimeError(f"archive not readable: {path.split('/')[0]}")
        if isinstance(payload, dict):
            payload = payload.get("payload", payload.get("messages"))
        return [row for row in payload if isinstance(row, dict)] if isinstance(payload, list) else []

    def _fetch_chat_history(self, session_id: str) -> list[dict]:
        # full: the owner's own words, not a summary of them
        return self._read_archive(f"chat/history/{session_id}", {"limit": 200, "full": "true"})

    def _fetch_active_memories(self) -> list[dict]:
        return self._read_archive("memory/active", {"memory_class": "durable_user_preference"})

    def _analyze_with_oracle(self, session_id: str, messages: list[dict],
                             existing_memories: list[dict]) -> dict | None:
        """Call Oracle LLM to extract facts, detect conflicts, identify patterns."""
        history_text = "\n".join(
            f"{'User' if m.get('role') == 'user' else 'Assistant'}: {str(m.get('content', ''))[:300]}"
            for m in messages[-50:]  # Last 50 messages
        )
        existing_text = "\n".join(
            f"[ID:{m.get('id')}] {m.get('fact', '')}" for m in existing_memories[:30]
        ) or "(no existing memories)"

        prompt = (
            "You are the assistant's memory consolidator. Analyze the conversation and extract "
            "durable facts, detect conflicts with existing memories, and identify "
            "reinforced patterns. Output ONLY valid JSON.\n\n"
            "CONVERSATION:\n{history}\n\n"
            "EXISTING MEMORIES:\n{existing}\n\n"
            "Return JSON with:\n"
            '{{"facts": [{{"fact": "...", "quote": "the user\'s exact words", "domain": "general", "confidence": 0.8}}],\n'
            ' "conflicts": [{{"old_id": 1, "new_fact": "...", "resolution": "replace_new"}}],\n'
            ' "patterns": [{{"fact": "...", "occurrences": 3, "domains": ["scout"]}}],\n'
            ' "summary": "one-line summary of what changed"}}\n\n'
            "Rules:\n"
            "- facts: only durable, reusable facts (not temporary chat topics), each with 'quote' = the user's "
            "EXACT words it comes from, copied from a User line (no quote = no fact)\n"
            "- conflicts: when new info contradicts an existing memory ID\n"
            "- patterns: facts mentioned multiple times across sessions\n"
            "- write each fact in the language of the user's words\n"
            "- If nothing new, return empty arrays\n"
        ).format(history=history_text, existing=existing_text)

        timeout = get_int(S.MEMORY_ORACLE_TIMEOUT)
        try:
            resp = requests.post(
                f"{self._oracle_route}/api/llm/generate",
                # the envelope carries the wait: a bare body gets the Hub's 8 seconds, whatever the setting says
                json={"method": "POST", "headers": {}, "query": {}, "timeout_seconds": timeout,
                      "body": {"prompt": prompt, "use_case": "athena.strategy"}},  # chain chosen in Oracle → Models
                timeout=timeout + 4,
            )
            if resp.status_code == 200:
                payload = resp.json()
                raw = payload.get("payload", payload).get("response", "")
                return json.loads(self._extract_json(raw))
        except Exception as exc:
            logger.warning("event=consolidator_oracle_call_failed error=%s", exc)
        return None

    @staticmethod
    def _extract_json(raw: str) -> str:
        """Extract JSON object from LLM output that may have surrounding text."""
        raw = raw.strip()
        s, e = raw.find("{"), raw.rfind("}")
        if s != -1 and e != -1 and e > s:
            return raw[s:e + 1]
        return raw

    def _save_memory(self, session_id: str, fact: dict) -> bool:
        try:
            resp = requests.post(
                f"{self._archive_route}/memory",
                json={
                    "fact": fact.get("fact", ""),
                    "domain": fact.get("domain", "general"),
                    "weight": fact.get("confidence", 0.8),
                    "memory_class": "durable_user_preference",
                },
                timeout=8,
            )
            if resp.status_code >= 400:
                return False
            routed = resp.json() if resp.content else {}
            if int((routed or {}).get("status_code", 200)) >= 400:
                return False
            created = routed.get("payload", routed) if isinstance(routed, dict) else {}
            self.learning.record("add", (created or {}).get("id"), before={"is_active": False},
                                 after={"is_active": True}, quote=str(fact.get("quote") or ""),
                                 session_id=session_id, fact=str(fact.get("fact") or ""))
            return True
        except Exception as exc:
            logger.warning("[🔄] event=consolidator_save_memory_failed error=%s", exc)
            return False

    def _resolve_conflict(self, conflict: dict, existing_ids: set[str], saved_facts: list[str]) -> bool:
        """Retire the old memory a new fact replaces. Only an id the model was shown (a made-up id never retires
        another memory) and only when the new fact was saved in this run (it passed the exact-quote check):
        otherwise the old memory was lost with nothing in its place."""
        old_id = conflict.get("old_id")
        if conflict.get("resolution", "replace_new") != "replace_new" or old_id is None:
            return False
        if str(old_id) not in existing_ids:
            logger.info("event=consolidator_conflict_skipped reason=unknown_id old_id=%s", old_id)
            return False
        new_fact = _norm(conflict.get("new_fact"))
        if not new_fact or not any(new_fact == _norm(f) or new_fact in _norm(f) or _norm(f) in new_fact
                                   for f in saved_facts if _norm(f)):
            logger.info("event=consolidator_conflict_skipped reason=new_fact_not_saved old_id=%s", old_id)
            return False
        try:
            resp = requests.patch(f"{self._archive_route}/memory/{old_id}", json={"is_active": False}, timeout=8)
            routed = resp.json() if resp.content else {}
            if resp.status_code >= 400 or int((routed or {}).get("status_code", 200)) >= 400:
                return False
        except Exception as exc:  # noqa: BLE001
            logger.warning("[🔄] event=consolidator_conflict_failed old_id=%s error=%s", old_id, exc)
            return False
        self.learning.record("retire", old_id, before={"is_active": True}, after={"is_active": False},
                             session_id=self._session, fact=tr("replaced by: {0}", conflict.get('new_fact', '')))
        return True

    def _reinforce_pattern(self, pattern: dict, existing_memories: list[dict]) -> bool:
        """A fact the owner keeps repeating weighs more: the weight of the memory that already says it goes up
        (learning log, so it can be undone). It used to add a new «[REINFORCED xN] …» memory at every run, with no
        quote and no undo: the memory filled up with copies."""
        try:
            occurrences = int(pattern.get("occurrences", 0))
        except (TypeError, ValueError):
            return False
        if occurrences < get_int(S.MEMORY_REINFORCE_THRESHOLD):
            return False
        wanted = _norm(pattern.get("fact"))
        if not wanted:
            return False
        mem = next((m for m in existing_memories if _norm(m.get("fact")) == wanted), None)
        if not mem or mem.get("id") is None:
            return False
        before = float(mem.get("weight") or 0.5)
        after = round(min(1.0, max(before, 0.5 + occurrences * 0.1)), 2)
        if after <= before:
            return False
        try:
            resp = requests.patch(f"{self._archive_route}/memory/{mem['id']}", json={"weight": after}, timeout=8)
            routed = resp.json() if resp.content else {}
            if resp.status_code >= 400 or int((routed or {}).get("status_code", 200)) >= 400:
                return False
        except Exception as exc:  # noqa: BLE001
            logger.warning("[🔄] event=consolidator_reinforce_failed id=%s error=%s", mem.get("id"), exc)
            return False
        self.learning.record("reinforce", mem["id"], before={"weight": before}, after={"weight": after},
                             session_id=self._session, fact=str(mem.get("fact") or ""))
        mem["weight"] = after
        return True

    def _decay_old_preferences(self, existing_memories: list[dict]) -> int:
        """A preference not confirmed for a long time loses importance (it goes down the list Oracle reads), never below
        ``DECAY_FLOOR`` and never away by itself: an allergy said once is still true. Returns how many changed."""
        decayed = 0
        cutoff = (datetime.now() - timedelta(days=get_int(S.MEMORY_PREFERENCE_DECAY_DAYS))).isoformat()
        for mem in existing_memories:
            touched = mem.get("updated_at") or mem.get("created_at") or ""      # never changed = ``updated_at`` empty
            weight = mem.get("weight")
            current_weight = 1.0 if weight is None else float(weight)
            if touched and touched < cutoff and current_weight > DECAY_FLOOR:
                after = {"weight": max(DECAY_FLOOR, round(current_weight * 0.7, 2))}
                try:
                    resp = requests.patch(f"{self._archive_route}/memory/{mem.get('id')}", json=after, timeout=8)
                    routed = resp.json() if resp.content else {}
                    if resp.status_code >= 400 or int((routed or {}).get("status_code", 200)) >= 400:
                        continue
                except Exception as exc:  # noqa: BLE001
                    logger.warning("[🔄] event=consolidator_decay_failed id=%s error=%s", mem.get("id"), exc)
                    continue
                self.learning.record("decay", mem.get("id"), before={"weight": current_weight}, after=after,
                                     fact=str(mem.get("fact") or ""))
                decayed += 1
        return decayed

    def _publish_hint(self, session_id: str, analysis: dict) -> None:
        summary = analysis.get("summary", "Memory consolidation completed.")
        try:
            requests.post(
                f"{self._oracle_route}/api/athena/hints",
                json={
                    "hint_type": "memory_consolidation",
                    "session_id": session_id,
                    "summary": summary,
                    "priority": "low",
                    "domains": ["general"],
                    "brief": {
                        "facts_extracted": len(analysis.get("facts", [])),
                        "conflicts_resolved": len(analysis.get("conflicts", [])),
                        "patterns_reinforced": len(analysis.get("patterns", [])),
                    },
                    "ttl_seconds": 86400,
                },
                timeout=8,
            )
        except Exception as exc:
            logger.debug("event=consolidator_hint_publish_failed error=%s", exc)
